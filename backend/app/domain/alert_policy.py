"""Measured-time water alert state machine, shared by ingest and offline replay.

DEFAULT keeps 60s confirmation and 120s recovery after the 30-seed replay.
Compared with 30s at the same margins, 60s reduces time spent in false alarms.
120s and 300s reduce false alarms further but add 60s and 240s of detection latency.
Margin sweep at 60s (30 seeds): 0.3C removes reopening but 4/30 recoveries settling
just below the limit never close; 0.2C/0.07pH/2 points also removes reopening and
closes 30/30. Smaller margins (0.1C) reopen again. Validate with field logs.
"""
from dataclasses import dataclass, replace
from datetime import datetime
from math import isfinite
from app.domain.alert_rules import ThresholdValues, evaluate_telemetry
from app.domain.clarity_config import CLARITY_CONFIG

METRICS = ("temperature", "ph", "turbidity")
SAMPLE_SECONDS = 5.0  # firmware/include/config.example.h SAMPLE_INTERVAL_MS=5000

@dataclass(frozen=True)
class AlertPolicy:
    confirm_s: float
    clear_s: float
    hysteresis: dict[str, float]

    def __post_init__(self):
        if any(not isfinite(v) or v < 0 for v in (self.confirm_s, self.clear_s, *self.hysteresis.values())):
            raise ValueError("Policy durations and margins must be finite and nonnegative")

IMMEDIATE = AlertPolicy(0, 0, dict.fromkeys(METRICS, 0.0))
DEFAULT = AlertPolicy(60, 120, {"temperature": .2, "ph": .07, "turbidity": 2.0})

@dataclass(frozen=True)
class ConditionState:
    pending_since: datetime | None = None
    active: bool = False
    clearing_since: datetime | None = None
    last_sample_at: datetime | None = None

@dataclass(frozen=True)
class Transition:
    state: ConditionState
    event: str | None = None
    occurred_at: datetime | None = None
    detected_at: datetime | None = None
    severity: str = "warning"
    message: str = ""

def advance(state: ConditionState, *, metric: str, measured_at: datetime,
            value: float | None, thresholds: ThresholdValues, policy: AlertPolicy = DEFAULT,
            sample_s: float = SAMPLE_SECONDS) -> Transition:
    if (metric not in METRICS and metric != "clarity") or not isfinite(sample_s) or sample_s <= 0:
        raise ValueError("Unknown metric or invalid sampling interval")
    if state.last_sample_at is not None and measured_at <= state.last_sample_at:
        return Transition(state)  # Duplicate/out-of-order observations cannot advance timers.
    if state.last_sample_at is not None and (measured_at-state.last_sample_at).total_seconds() > 3*sample_s:
        state = replace(state, pending_since=None, clearing_since=None)
    state = replace(state, last_sample_at=measured_at)
    if value is None or not isfinite(value):
        return Transition(state)
    if metric == "clarity":
        # Replay a candidate policy on the exported, already filtered clarity percentage.
        # Live clarity alerts still use their independent, per-device settings.
        limit = CLARITY_CONFIG.cloudy_below_pct
        outside = value < limit
        safe = value >= limit + policy.hysteresis.get("turbidity", 0)
        result = dict(severity="warning", message="Độ trong dưới ngưỡng.")
    else:
        args = dict(temperature_c=None, ph=None, turbidity_pct=None, sensor_status="normal", thresholds=thresholds)
        args[{"temperature":"temperature_c", "ph":"ph", "turbidity":"turbidity_pct"}[metric]] = value
        decision = next(d for d in evaluate_telemetry(**args) if d.alert_type == metric)
        outside = decision.active
        margin = policy.hysteresis.get(metric, 0)
        if metric == "turbidity":
            safe = value < thresholds.turbidity_warning_pct if margin == 0 else value <= thresholds.turbidity_warning_pct-margin
        else:
            low, high = ((thresholds.temperature_min_c, thresholds.temperature_max_c) if metric == "temperature" else (thresholds.ph_min, thresholds.ph_max))
            margin = min(margin, (high-low)/4)  # A narrow range must keep room to recover in.
            safe = low+margin <= value <= high-margin
        result = dict(severity=decision.severity, message=decision.message)
    if not state.active:
        if not outside:
            return Transition(replace(state, pending_since=None, clearing_since=None), **result)
        since = state.pending_since or measured_at
        state = replace(state, pending_since=since, clearing_since=None)
        if (measured_at-since).total_seconds() >= policy.confirm_s:
            return Transition(replace(state, active=True, pending_since=None), "opened", since, measured_at, **result)
        return Transition(state, **result)
    if not safe:
        return Transition(replace(state, clearing_since=None), "updated", measured_at, **result)
    since = state.clearing_since or measured_at
    state = replace(state, clearing_since=since, pending_since=None)
    if (measured_at-since).total_seconds() >= policy.clear_s:
        return Transition(replace(state, active=False, clearing_since=None), "closed", since, measured_at, **result)
    return Transition(state, **result)
