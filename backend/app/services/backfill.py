"""Find incidents that happened while a device was offline, from samples it sent afterwards.

Late samples never drive the live alert timers (see app.ingest). Once a batch has arrived, the
outage is replayed through the same policy as live data. An incident found this way is stored with
its real start and end, and detected_at later than ended_at, so it is never raised as a current alarm.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import func, select

from app.config import get_settings
from app.domain.advice import decimal
from app.domain.alert_policy import AlertPolicy, ConditionState, advance
from app.domain.alert_rules import ThresholdValues
from app.domain.clarity_config import CLARITY_CONFIG
from app.domain.incidents import excursion
from app.models import Alert, Device, Telemetry
from app.repositories.alerts import get_or_create_threshold
from app.services.clarity import utc
from app.services.device_settings import effective_settings

LATE_SECONDS = 120  # Received this long after measurement: stored offline, not network jitter.
SETTLE_SECONDS = 60  # No late sample for this long: the batch is complete.
OFFLINE_SAMPLE_SECONDS = 60.0  # firmware config::OFFLINE_SAMPLE_INTERVAL_MS
GIVE_UP_SECONDS = 3600
CONTEXT = timedelta(minutes=10)
RESTART_ROWS = 5000  # Look back this far after a restart; repeating a batch changes nothing.

LABELS = {"temperature": ("Nhiệt độ nước", " °C", 1), "ph": ("pH", "", 2), "clarity": ("Độ trong", "%", 0)}


@dataclass
class Batch:
    first: datetime
    last: datetime
    received: datetime


@dataclass
class BackfillState:
    cursor: int | None = None
    pending: dict[str, Batch] = field(default_factory=dict)


@dataclass
class Span:
    started_at: datetime
    ended_at: datetime | None
    first_value: float
    peak: float


def find_spans(points, *, metric, thresholds, policy, sample_s, low, high, offset=0.0) -> list[Span]:
    """Replay (time, value) pairs; a span keeps ended_at=None when it is still open at the end."""
    state, spans, since_values = ConditionState(), [], []
    for at, value in points:
        result = advance(state, metric=metric, measured_at=at, value=None if value is None else value + offset,
                         thresholds=thresholds, policy=policy, sample_s=sample_s)
        state = result.state
        if value is None:
            continue
        since_values.append((at, value))
        if result.event == "opened":
            values = [v for t, v in since_values if t >= result.occurred_at]
            spans.append(Span(result.occurred_at, None, values[0], max(values, key=lambda v: excursion(v, low, high))))
        elif result.event == "closed":
            spans[-1].ended_at = result.occurred_at
        elif state.active and excursion(value, low, high) > excursion(spans[-1].peak, low, high):
            spans[-1].peak = value
        if state.pending_since is None:
            since_values = []
    return spans


def describe(metric, peak, low, high) -> str:
    name, unit, digits = LABELS[metric]
    direction = "xuống tới" if low is not None and peak < low else "lên tới"
    limits = (f"khoảng an toàn {decimal(low, digits)}–{decimal(high, digits)}{unit}" if None not in (low, high)
              else f"ngưỡng {decimal(low if low is not None else high, digits)}{unit}")
    return f"{name} {direction} {decimal(peak, digits)}{unit} ({limits})."


def replay_outage(session, device_id: str, batch: Batch, now: datetime) -> tuple[bool, bool]:
    """Return (settled, changed). Not settled means an incident may still be continuing."""
    config, (rules, _) = get_settings(), effective_settings(session, device_id)
    row = get_or_create_threshold(session, device_id)
    limits = ThresholdValues(row.temperature_min_c, row.temperature_max_c, row.ph_min, row.ph_max,
                             row.turbidity_warning_pct, row.turbidity_critical_pct)
    rows = session.execute(select(
        Telemetry.measured_at, Telemetry.received_at, Telemetry.temperature_c, Telemetry.ph,
        Telemetry.turbidity_mv, Telemetry.turbidity_reference_mv).where(
        Telemetry.device_id == device_id, Telemetry.measured_at >= batch.first - CONTEXT,
        Telemetry.measured_at <= batch.last + CONTEXT).order_by(Telemetry.measured_at, Telemetry.id)).all()
    times = [utc(r.measured_at) for r in rows if (utc(r.received_at) - utc(r.measured_at)).total_seconds() > LATE_SECONDS]
    gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
    sample_s = max(config.alert_sample_seconds, OFFLINE_SAMPLE_SECONDS, min(median(gaps), 600) if gaps else 0)

    water = AlertPolicy(config.alert_confirm_seconds, config.alert_clear_seconds,
                        {"temperature": config.alert_temperature_hysteresis, "ph": config.alert_ph_hysteresis})
    clarity = AlertPolicy(rules.alert_after_seconds, 0,
                          {"turbidity": rules.cloudy_recovery_above_pct - rules.cloudy_below_pct})
    plans = (
        ("temperature", water, limits.temperature_min_c, limits.temperature_max_c, 0.0, lambda r: r.temperature_c),
        ("ph", water, limits.ph_min, limits.ph_max, 0.0, lambda r: r.ph),
        # The replay policy compares clarity with the default limit; shift values for a custom one.
        ("clarity", clarity, rules.cloudy_below_pct, None, CLARITY_CONFIG.cloudy_below_pct - rules.cloudy_below_pct,
         lambda r: 100 * r.turbidity_mv / r.turbidity_reference_mv
         if r.turbidity_mv is not None and r.turbidity_reference_mv else None),
    )
    settled, changed = True, False
    for metric, policy, low, high, offset, value in plans:
        points = [(utc(r.measured_at), value(r)) for r in rows]
        for span in find_spans(points, metric=metric, thresholds=limits, policy=policy, sample_s=sample_s,
                               low=low, high=high, offset=offset):
            if span.started_at > batch.last or (span.ended_at is not None and span.ended_at < batch.first):
                continue  # Entirely in live data, where the live rules already decided.
            known = session.scalar(select(Alert).where(
                Alert.device_id == device_id, Alert.alert_type == metric,
                Alert.started_at <= (span.ended_at or now),
                (Alert.ended_at.is_(None)) | (Alert.ended_at >= span.started_at)).order_by(Alert.started_at).limit(1))
            if known is not None:
                ended = utc(known.ended_at) if known.ended_at else None
                if (utc(known.started_at) <= span.started_at and span.ended_at is not None
                        and batch.first <= span.ended_at <= batch.last and (ended is None or ended > span.ended_at)):
                    # Open when the network dropped and over before it returned: use the real end.
                    # Later spans of the same outage are then separate incidents.
                    known.ended_at = span.ended_at
                    if known.peak_value is None or excursion(span.peak, low, high) > excursion(known.peak_value, low, high):
                        known.peak_value = span.peak
                    changed = True
                if utc(known.started_at) > span.started_at:  # It really began while the device was offline.
                    known.started_at, known.value_at_start = span.started_at, span.first_value
                    if known.peak_value is None or excursion(span.peak, low, high) > excursion(known.peak_value, low, high):
                        known.peak_value = span.peak
                    changed = True
            elif span.ended_at is None:
                settled = False
            else:
                session.add(Alert(device_id=device_id, alert_type=metric, severity="warning",
                                  message=describe(metric, span.peak, low, high),
                                  started_at=span.started_at, ended_at=span.ended_at, detected_at=now,
                                  threshold_low=low, threshold_high=high,
                                  value_at_start=span.first_value, peak_value=span.peak))
                changed = True
            session.flush()
    return settled, changed


def check_backfills(session_factory, state: BackfillState, now: datetime | None = None) -> list[str]:
    """Collect newly received late samples and replay each finished batch. Returns changed devices."""
    now = now or datetime.now(timezone.utc)
    with session_factory() as session:
        if state.cursor is None:
            state.cursor = max(0, (session.scalar(select(func.max(Telemetry.id))) or 0) - RESTART_ROWS)
        rows = session.execute(select(Telemetry.id, Telemetry.device_id, Telemetry.measured_at, Telemetry.received_at)
                               .where(Telemetry.id > state.cursor).order_by(Telemetry.id)).all()
    for row in rows:
        state.cursor = row.id
        measured, received = utc(row.measured_at), utc(row.received_at)
        if (received - measured).total_seconds() <= LATE_SECONDS or (now - received).total_seconds() > GIVE_UP_SECONDS:
            continue
        batch = state.pending.setdefault(row.device_id, Batch(measured, measured, received))
        batch.first, batch.last = min(batch.first, measured), max(batch.last, measured)
        batch.received = max(batch.received, received)
    changed_devices = []
    for device_id, batch in list(state.pending.items()):
        waited = (now - batch.received).total_seconds()
        if waited < SETTLE_SECONDS:
            continue
        with session_factory() as session:
            # Same lock as ingest, so a live alert cannot open between the lookup and the insert.
            session.scalar(select(Device).where(Device.id == device_id).with_for_update())
            settled, changed = replay_outage(session, device_id, batch, now)
            session.commit()
        if changed:
            changed_devices.append(device_id)
        if settled or waited > GIVE_UP_SECONDS:
            del state.pending[device_id]
    return changed_devices
