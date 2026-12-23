from datetime import datetime

from sqlalchemy.orm import Session
from sqlalchemy import select
from app.domain.incidents import metric_for, excursion

from app.domain.alert_rules import ThresholdValues, evaluate_connectivity, evaluate_telemetry
from app.repositories.alerts import apply_decision, get_or_create_threshold
from app.schemas import StatusPayload, TelemetryPayload
from app.models import Telemetry, AlertCondition
from app.config import get_settings
from app.domain.alert_policy import AlertPolicy, ConditionState, advance
from app.domain.alert_rules import AlertDecision
from app.domain.clock import latest_believable
from app.repositories.alerts import get_active_alert
from app.services.sudden_change import watch_sudden_changes
from app.services.sensor_errors import observe_sensor_health, suspend_sensor_errors, utc


def evaluate_status_alerts(session: Session, payload: StatusPayload, *, observed_at: datetime) -> None:
    if payload.connectivity == "offline":
        suspend_sensor_errors(session, payload.device_id, observed_at)
    for decision in evaluate_connectivity(payload.connectivity):
        apply_decision(session, payload.device_id, decision, observed_at)


def evaluate_telemetry_alerts(session: Session, payload: TelemetryPayload, *, observed_at: datetime, row: Telemetry | None = None) -> None:
    threshold = get_or_create_threshold(session, payload.device_id)
    thresholds = ThresholdValues(
        temperature_min_c=threshold.temperature_min_c,
        temperature_max_c=threshold.temperature_max_c,
        ph_min=threshold.ph_min,
        ph_max=threshold.ph_max,
        turbidity_warning_pct=threshold.turbidity_warning_pct,
        turbidity_critical_pct=threshold.turbidity_critical_pct,
    )
    for decision in evaluate_telemetry(
        temperature_c=payload.temperature_c,
        ph=payload.ph,
        turbidity_pct=payload.turbidity_pct,
        sensor_status=payload.sensor_status,
        thresholds=thresholds,
        turbidity_mv=row.turbidity_mv if row is not None else payload.turbidity_mv,
        turbidity_reference_mv=row.turbidity_reference_mv if row is not None else payload.turbidity_reference_mv,
    ):
        if decision.alert_type.startswith("sensor_error_"):
            continue
        occurred_at = observed_at if decision.alert_type == "offline" else payload.timestamp
        if decision.alert_type in ("temperature", "ph", "turbidity"):
            apply_water_policy(session, payload, decision.alert_type, thresholds)
        else:
            apply_decision(session, payload.device_id, decision, occurred_at)
    for metric, value in (("temperature", payload.temperature_c), ("ph", payload.ph), ("turbidity", payload.turbidity_pct)):
        if value is None:
            apply_water_policy(session, payload, metric, thresholds)
    if row is not None:
        observe_sensor_health(session, row, observed_at)
        watch_sudden_changes(session, payload.device_id, payload.timestamp)
    # Retire the old aggregate record, without pretending all probes recovered.
    legacy = get_active_alert(session, payload.device_id, "sensor_error")
    if legacy is not None:
        legacy.message = "Đã chuyển sang theo dõi lỗi riêng cho từng cảm biến."
        apply_decision(session, payload.device_id,
                       AlertDecision("sensor_error", False, "critical", legacy.message), observed_at)


def apply_water_policy(session, payload, metric, thresholds):
    config = get_settings()
    policy = AlertPolicy(
        config.alert_confirm_seconds, config.alert_clear_seconds,
        {"temperature": config.alert_temperature_hysteresis,
         "ph": config.alert_ph_hysteresis, "turbidity": config.alert_turbidity_hysteresis},
    )
    condition = session.get(AlertCondition, (payload.device_id, metric))
    if condition is None:
        condition = AlertCondition(device_id=payload.device_id, alert_type=metric)
        session.add(condition)
    current = get_active_alert(session, payload.device_id, metric)
    # Timers left by a future sample would ignore every real one until that time.
    if condition.last_sample_at and utc(condition.last_sample_at) > latest_believable():
        condition.pending_since = condition.clearing_since = condition.last_sample_at = None
    previous = ConditionState(condition.pending_since and utc(condition.pending_since), current is not None,
                              condition.clearing_since and utc(condition.clearing_since),
                              condition.last_sample_at and utc(condition.last_sample_at))
    value = getattr(payload, {"temperature":"temperature_c", "ph":"ph", "turbidity":"turbidity_pct"}[metric])
    result = advance(previous, metric=metric, measured_at=payload.timestamp, value=value,
                     thresholds=thresholds, policy=policy, sample_s=config.alert_sample_seconds)
    condition.pending_since = result.state.pending_since
    condition.clearing_since = result.state.clearing_since
    condition.last_sample_at = result.state.last_sample_at
    if result.event:
        apply_decision(session, payload.device_id,
                       AlertDecision(metric, result.event != "closed", result.severity, result.message),
                       result.occurred_at, detected_at=result.detected_at if result.event == "opened" else None)

    # Snapshot thresholds and the real first/most extreme values, including confirmation samples.
    session.flush()
    alert = get_active_alert(session, payload.device_id, metric)
    if result.event == "opened" and alert is not None:
        low, high = ((thresholds.temperature_min_c, thresholds.temperature_max_c) if metric == "temperature"
                     else (thresholds.ph_min, thresholds.ph_max) if metric == "ph"
                     else (None, thresholds.turbidity_warning_pct))
        alert.threshold_low, alert.threshold_high = low, high
        column = getattr(Telemetry, metric_for(metric))
        values = list(session.scalars(select(column).where(Telemetry.device_id == payload.device_id,
            Telemetry.measured_at >= result.occurred_at, Telemetry.measured_at <= payload.timestamp,
            column.is_not(None)).order_by(Telemetry.measured_at, Telemetry.id))) or [value]
        alert.value_at_start = values[0]
        alert.peak_value = max(values, key=lambda v: excursion(v, low, high))
    elif previous.active and value is not None:
        # Closing row is no longer active; do not extend the peak beyond recovery.
        if alert is not None and (alert.threshold_low is not None or alert.threshold_high is not None):
            if alert.peak_value is None or excursion(value, alert.threshold_low, alert.threshold_high) > excursion(alert.peak_value, alert.threshold_low, alert.threshold_high):
                alert.peak_value = value
