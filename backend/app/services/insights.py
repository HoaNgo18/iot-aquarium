"""Load recent samples, run the water analysis, and open forecast warnings."""
import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.advice import (ISSUES, NAMES, CareAction, event_text, forecast_text, matching_care, rate,
                               suggestions)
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


def stale_after_seconds() -> float:
    return max(60, 3 * get_settings().alert_sample_seconds)


def _explained_moves_removed(analysis: Analysis, care: list[CareAction]) -> Analysis:
    """A jump the owner already logged (cleaning, recalibration) is not a probe fault."""
    unexplained = {e.steps[0].metric for e in analysis.events if e.kind == "single" and not matching_care(e, care)}
    metrics = {m: replace(item, issues=tuple(i for i in item.issues if i != "moved" or m in unexplained))
               for m, item in analysis.metrics.items()}
    return replace(analysis, metrics=metrics)


def _outside_text(session: Session, device_id: str, metric: str, value: float) -> str:
    settings, _ = effective_settings(session, device_id)
    low, high = {"temperature": (settings.temperature_min_c, settings.temperature_max_c),
                 "ph": (settings.ph_min, settings.ph_max), "clarity": (settings.cloudy_below_pct, None)}[metric]
    side, limit = ("cao hơn", high) if high is not None and value > high else ("thấp hơn", low)
    unit = {"temperature": " °C", "ph": "", "clarity": "%"}[metric]
    return f"{NAMES[metric]} đang {side} ngưỡng {f'{limit:g}'.replace('.', ',')}{unit}"


def _names(metrics: list[str]) -> str:
    return " và ".join(NAMES[m] if m == "ph" else NAMES[m].lower() for m in metrics)


def build_insights(session: Session, tank: Tank, now: datetime | None = None) -> dict:
    """One verdict for the web and Telegram. Open alerts come first, so it never contradicts them."""
    now = now or datetime.now(timezone.utc)
    analysis = analyze_device(session, tank.device_id, now)
    device = session.get(Device, tank.device_id)
    if analysis.at is None or device is None or device.connectivity != "online":
        connection = "offline"
    else:
        connection = "stale" if (now - analysis.at).total_seconds() > stale_after_seconds() else "live"
    if connection != "live":
        headline = ("Chưa nhận được số đo nào" if analysis.at is None else
                    "Thiết bị mất kết nối, chưa đánh giá được nước" if connection == "offline" else
                    "Chưa có số đo mới để đánh giá bể")
        return {
            "at": analysis.at, "connection": connection, "level": "unknown", "headline": headline, "focus": None,
            "alert_id": None, "coverage_pct": round(100 * analysis.coverage), "events": [], "advice": [],
            "metrics": {m: {"current": None, "trend": "unknown", "slope_per_hour": None, "outside": False, "reliable": True,
                            "issues": [], "summary": "Chưa có số đo mới.", "forecast": None} for m in METRICS},
        }

    care = recent_care(session, tank, now - HISTORY - timedelta(hours=1), now)
    analysis = _explained_moves_removed(analysis, care)
    metrics = analysis.metrics
    alerts = {{"turbidity": "clarity"}.get(a.alert_type, a.alert_type): a.id for a in session.scalars(
        select(Alert).where(Alert.device_id == tank.device_id, Alert.ended_at.is_(None)))}
    confirmed = [m for m in METRICS if m in alerts and metrics[m].outside]
    recovering = [m for m in METRICS if m in alerts and not metrics[m].outside]
    silent = [m for m in METRICS if f"sensor_error_{m}" in alerts]
    predicted = sorted((m for m in METRICS if metrics[m].forecast), key=lambda m: metrics[m].forecast.eta_s)
    doubtful = [m for m in METRICS if metrics[m].issues]
    crossing = [m for m in METRICS if metrics[m].outside and m not in alerts]
    missing = [m for m in METRICS if metrics[m].current is None]

    focus, alert_id = [], None
    if confirmed:
        focus, level = confirmed, "act"
        headline = ". ".join(_outside_text(session, tank.device_id, m, metrics[m].current) for m in confirmed)
        alert_id = alerts[confirmed[0]]
    elif silent:
        focus, level, headline = silent, "watch", f"Đầu dò {_names(silent)} không gửi số đo hợp lệ"
        alert_id = alerts[f"sensor_error_{silent[0]}"]
    elif predicted:
        focus, level = predicted, "watch"
        headline = forecast_text(predicted[0], metrics[predicted[0]]).rstrip(".")
        alert_id = alerts.get(f"forecast_{predicted[0]}")
    elif doubtful:
        focus, level, headline = doubtful, "watch", f"Nên kiểm tra đầu dò {_names(doubtful)}"
    elif crossing:
        focus, level = crossing, "watch"
        headline = f"{_outside_text(session, tank.device_id, crossing[0], metrics[crossing[0]].current)}. Đang đo thêm để xác nhận"
    elif recovering:
        focus, level, alert_id = recovering, "watch", alerts[recovering[0]]
        headline = (f"Cảnh báo {_names(recovering[:1])} chưa kết thúc" +
                    (", đang chờ số đo mới" if metrics[recovering[0]].current is None else ", số đo đang trở lại ngưỡng"))
    elif missing:
        level, headline = "unknown", f"Chưa có số đo {_names(missing)}"
    elif all(metrics[m].trend == "unknown" for m in METRICS):
        level, headline = "unknown", "Đang thu thập số đo để nhận biết xu hướng"
    else:
        level, headline = "ok", "Chưa có dấu hiệu bất thường"

    advice = []
    for metric in focus:
        item = metrics[metric]
        if metric in silent:
            advice.append({"metric": metric, "cause": "Đầu dò tuột dây, bám bẩn hoặc hỏng",
                           "evidence": "Thiết bị vẫn kết nối nhưng đầu dò này không có số đo hợp lệ.",
                           "check": "Cắm chặt lại dây, lau nhẹ đầu dò rồi xem số đo có trở lại không."})
            continue
        if item.current is None or not (item.outside or item.forecast or item.issues):
            continue
        direction = item.forecast.direction if item.forecast else _side(session, tank.device_id, metric, item)
        advice += [{"metric": metric, "cause": s.cause, "evidence": s.evidence, "check": s.check}
                   for s in suggestions(metric, direction, analysis, care, common_cause=False)[:2]]
    return {
        "at": analysis.at, "connection": connection, "level": level, "headline": headline,
        "focus": focus[0] if focus else None, "alert_id": alert_id,
        "coverage_pct": round(100 * analysis.coverage),
        "metrics": {m: _metric(m, metrics[m], analysis.at) for m in METRICS},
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


def _metric(metric: str, item: MetricAnalysis, at: datetime) -> dict:
    forecast = item.forecast
    return {
        "current": item.current, "trend": item.trend, "slope_per_hour": item.slope_per_hour,
        "outside": item.outside, "reliable": item.reliable,
        "issues": list(item.issues), "summary": metric_summary(metric, item),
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
