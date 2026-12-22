"""Load recent samples, run the water analysis, and open forecast warnings."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.advice import (ISSUES, NAMES, CareAction, event_text, forecast_text, rate, suggestions)
from app.domain.alert_rules import AlertDecision
from app.domain.early_warning import WarningState, advance_warning
from app.domain.water_analysis import DEFAULT_CONFIG, METRICS, Analysis, Limits, MetricAnalysis, Sample, analyze
from app.models import Alert, AlertCondition, CareLog, Device, Tank, Telemetry
from app.repositories.alerts import apply_decision, get_active_alert
from app.services.device_settings import effective_settings
from app.services.sensor_errors import utc

HISTORY = timedelta(seconds=max(w.length_s for w in DEFAULT_CONFIG.windows))


def load_samples(session: Session, device_id: str, until: datetime) -> list[Sample]:
    rows = session.execute(select(
        Telemetry.measured_at, Telemetry.temperature_c, Telemetry.ph, Telemetry.ph_mv,
        Telemetry.turbidity_mv, Telemetry.turbidity_reference_mv, Telemetry.clarity_pct)
        .where(Telemetry.device_id == device_id, Telemetry.measured_at > until - HISTORY, Telemetry.measured_at <= until)
        .order_by(Telemetry.measured_at)).all()
    # One reference for the whole window, so saving a new clear-water mark is not seen as a jump.
    reference = next((r.turbidity_reference_mv for r in reversed(rows) if r.turbidity_reference_mv), None)
    return [Sample(utc(r.measured_at), r.temperature_c, r.ph,
                   100 * r.turbidity_mv / reference if reference and r.turbidity_mv is not None else r.clarity_pct,
                   r.ph_mv, r.turbidity_mv) for r in rows]


def analyze_device(session: Session, device_id: str, until: datetime) -> Analysis:
    settings, _ = effective_settings(session, device_id)
    limits = Limits((settings.temperature_min_c, settings.temperature_max_c), (settings.ph_min, settings.ph_max),
                    (settings.cloudy_below_pct, None))
    return analyze(load_samples(session, device_id, until), limits)


def recent_care(session: Session, tank: Tank, since: datetime, until: datetime) -> list[CareAction]:
    rows = session.scalars(select(CareLog).where(CareLog.tank_id == tank.id, CareLog.performed_at >= since,
                                                 CareLog.performed_at <= until))
    return [CareAction(r.action, utc(r.performed_at)) for r in rows]


def metric_summary(metric: str, item: MetricAnalysis) -> str:
    if item.current is None:
        return "Chưa có số đo mới."
    if item.issues:
        return ISSUES[item.issues[0]]
    if item.forecast:
        return forecast_text(metric, item)
    if item.outside:
        return "Đang ngoài ngưỡng."
    if item.trend == "unknown":
        return "Đang thu thập thêm số đo để tính xu hướng."
    if item.trend == "stable":
        return "Ổn định."
    return f"Đang {rate(metric, item.slope_per_hour)}, chưa có dấu hiệu chạm ngưỡng trong 2 giờ tới."


def build_insights(session: Session, tank: Tank, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    analysis = analyze_device(session, tank.device_id, now)
    care = recent_care(session, tank, now - HISTORY - timedelta(hours=1), now)
    stale = analysis.at is None or (now - analysis.at).total_seconds() > DEFAULT_CONFIG.fresh_s
    metrics = analysis.metrics
    outside = [m for m in METRICS if metrics[m].outside and metrics[m].reliable]
    predicted = [m for m in METRICS if metrics[m].forecast]
    doubtful = [m for m in METRICS if metrics[m].issues]
    if stale:
        level, headline = "unknown", "Chưa có số đo mới để đánh giá bể"
    elif outside:
        level, headline = "act", f"{' và '.join(NAMES[m] for m in outside)} đang ngoài ngưỡng"
    elif predicted:
        first = min(predicted, key=lambda m: metrics[m].forecast.eta_s)
        level, headline = "watch", forecast_text(first, metrics[first]).rstrip(".")
    elif doubtful:
        level, headline = "watch", f"Nên kiểm tra đầu dò {' và '.join(NAMES[m] if m == 'ph' else NAMES[m].lower() for m in doubtful)}"
    elif all(metrics[m].trend == "unknown" for m in METRICS):
        level, headline = "unknown", "Đang thu thập số đo để nhận biết xu hướng"
    else:
        level, headline = "ok", "Chưa có dấu hiệu bất thường"
    advice = []
    if not stale:
        for metric in dict.fromkeys(outside + predicted + doubtful):
            item = metrics[metric]
            direction = item.forecast.direction if item.forecast else _side(session, tank.device_id, metric, item)
            advice += [{"metric": metric, "cause": s.cause, "evidence": s.evidence, "check": s.check}
                       for s in suggestions(metric, direction, analysis, care)[:2]]
    return {
        "at": analysis.at, "level": level, "headline": headline, "coverage_pct": round(100 * analysis.coverage),
        "metrics": {m: _metric(m, metrics[m], analysis.at, stale) for m in METRICS},
        "events": [{"at": e.at, "kind": e.kind, "text": event_text(e, care)} for e in reversed(analysis.events)],
        "advice": advice,
    }


def _side(session: Session, device_id: str, metric: str, item: MetricAnalysis) -> str:
    if metric == "clarity" or item.current is None:
        return "down"
    settings, _ = effective_settings(session, device_id)
    low, high = ((settings.temperature_min_c, settings.temperature_max_c) if metric == "temperature"
                 else (settings.ph_min, settings.ph_max))
    return "up" if item.current > (low + high) / 2 else "down"


def _metric(metric: str, item: MetricAnalysis, at: datetime | None, stale: bool) -> dict:
    forecast = None if stale else item.forecast
    return {
        "current": None if stale else item.current, "trend": "unknown" if stale else item.trend,
        "slope_per_hour": None if stale else item.slope_per_hour, "reliable": item.reliable,
        "issues": list(item.issues), "summary": "Chưa có số đo mới." if stale else metric_summary(metric, item),
        "forecast": forecast and {
            "limit": forecast.limit, "direction": forecast.direction, "at": at + timedelta(seconds=forecast.eta_s),
            "earliest_at": at + timedelta(seconds=forecast.eta_low_s), "latest_at": at + timedelta(seconds=forecast.eta_high_s)},
    }


def explain_incident(session: Session, tank: Tank, alert: Alert) -> list[dict]:
    """Suggestions from the hours before the alert, not from what the tank looks like now."""
    metric = {"turbidity": "clarity"}.get(alert.alert_type.removeprefix("forecast_"), alert.alert_type.removeprefix("forecast_"))
    if metric not in METRICS:
        return []
    until = utc(alert.detected_at or alert.started_at)
    analysis = analyze_device(session, tank.device_id, until)
    care = recent_care(session, tank, until - HISTORY - timedelta(hours=1), until)
    value, high = alert.value_at_start, alert.threshold_high
    if metric == "clarity":
        direction = "down"
    elif alert.alert_type.startswith("forecast_"):
        direction = "up" if high is not None else "down"
    elif value is not None and high is not None:
        direction = "up" if value > high else "down"
    else:
        direction = _side(session, tank.device_id, metric, analysis.metrics[metric])
    return [{"metric": metric, "cause": s.cause, "evidence": s.evidence, "check": s.check}
            for s in suggestions(metric, direction, analysis, care)]


def update_forecast_alerts(session: Session, device_id: str, analysis: Analysis, now: datetime) -> bool:
    """Open or close forecast_* alerts. Returns True when the set of open alerts changed."""
    changed = False
    for metric in METRICS:
        alert_type = f"forecast_{metric}"
        current = get_active_alert(session, device_id, alert_type)
        condition = session.get(AlertCondition, (device_id, alert_type))
        if condition is None:
            condition = AlertCondition(device_id=device_id, alert_type=alert_type)
            session.add(condition)
        item = analysis.metrics[metric]
        # The threshold alert takes over once the limit is really crossed.
        crossed = item.outside or get_active_alert(session, device_id, metric) is not None
        at = analysis.at or now
        state = WarningState(current is not None, condition.pending_since and utc(condition.pending_since),
                             condition.clearing_since and utc(condition.clearing_since))
        if now - at > timedelta(seconds=DEFAULT_CONFIG.fresh_s) or crossed:
            state, event, at = WarningState(), "closed" if current else None, now
        else:
            state, event = advance_warning(state, item.forecast is not None, at)
        condition.pending_since, condition.clearing_since, condition.last_sample_at = state.pending_since, state.clearing_since, at
        if event == "closed":
            apply_decision(session, device_id, AlertDecision(alert_type, False, "warning", current.message), at)
            changed = True
        elif item.forecast and (current or event == "opened"):
            message = f"Báo sớm: {forecast_text(metric, item)}"
            apply_decision(session, device_id, AlertDecision(alert_type, True, "warning", message), at, detected_at=now)
            if event == "opened":
                session.flush()
                alert = get_active_alert(session, device_id, alert_type)
                up = item.forecast.direction == "up"
                alert.threshold_high, alert.threshold_low = (item.forecast.limit, None) if up else (None, item.forecast.limit)
                alert.value_at_start = alert.peak_value = item.current
                changed = True
    return changed


def check_forecasts(session_factory, now: datetime | None = None) -> list[str]:
    if not get_settings().early_warning_enabled:
        return []
    now = now or datetime.now(timezone.utc)
    changed = []
    with session_factory() as lookup:
        devices = list(lookup.scalars(select(Tank.device_id)))
    for device_id in devices:
        try:
            with session_factory() as session:
                analysis = analyze_device(session, device_id, now)
                # Same device lock as ingest, taken only after the slow part.
                session.scalar(select(Device).where(Device.id == device_id).with_for_update())
                if update_forecast_alerts(session, device_id, analysis, now):
                    changed.append(device_id)
                session.commit()
        except Exception:
            logging.exception("Không thể dự báo cho thiết bị %s", device_id)
    return changed
