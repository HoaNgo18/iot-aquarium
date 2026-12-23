"""Open and close sudden_* alerts while samples arrive."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.advice import NAMES, amount, duration
from app.domain.alert_rules import AlertDecision
from app.domain.cause import Verdict, decide, observe
from app.domain.sudden_change import DEFAULT_SUDDEN, SPAN_S, Change, detect, is_settled, level_now
from app.domain.water_analysis import METRICS
from app.models import Alert, CareLog, Tank, Telemetry
from app.repositories.alerts import apply_decision, get_active_alert
from app.services.device_settings import effective_settings
from app.services.rhythm import EXPLAINING
from app.services.sensor_errors import utc

SUDDEN = "sudden_"
EXPLAINED_FOR = timedelta(hours=1)  # The owner just logged a water change: a jump is expected.
RETURNS_WITHIN = timedelta(hours=6)
ETA_MAX_S = 3600
LOOK_AFTER = timedelta(minutes=30)  # Later readings say little about what caused the change.


def limits_of(session: Session, device_id: str, metric: str) -> tuple[float | None, float | None]:
    settings, _ = effective_settings(session, device_id)
    return {"temperature": (settings.temperature_min_c, settings.temperature_max_c),
            "ph": (settings.ph_min, settings.ph_max), "clarity": (settings.cloudy_below_pct, None)}[metric]


def sudden_text(metric: str, change: Change, low: float | None, high: float | None) -> str:
    up = change.direction == "up"
    text = (f"{NAMES[metric]} {'tăng' if up else 'giảm'} nhanh từ {amount(metric, change.before)} "
            f"{'lên' if up else 'xuống'} {amount(metric, change.after)} trong khoảng {change.seconds // 60} phút.")
    limit = high if up else low
    if limit is None:
        return text
    if (change.after - limit) * (1 if up else -1) >= 0:
        return f"{text} Đã qua ngưỡng {amount(metric, limit)}."
    eta = change.seconds_to(limit)
    if eta is not None and eta <= ETA_MAX_S:
        return f"{text} Chưa tới ngưỡng {amount(metric, limit)}, nhưng cứ đà này thì còn khoảng {duration(eta)}."
    return f"{text} Chưa tới ngưỡng {amount(metric, limit)}."


def _series(session: Session, device_id: str, since: datetime, at: datetime, keep_missing: bool = False) -> dict[str, list]:
    rows = session.execute(select(
        Telemetry.measured_at, Telemetry.temperature_c, Telemetry.ph, Telemetry.turbidity_mv, Telemetry.turbidity_reference_mv)
        .where(Telemetry.device_id == device_id, Telemetry.measured_at >= since,
               Telemetry.measured_at <= at).order_by(Telemetry.measured_at, Telemetry.id)).all()
    # One reference for all rows, so saving a new clear-water mark is not seen as a jump.
    reference = next((r.turbidity_reference_mv for r in reversed(rows) if r.turbidity_reference_mv), None)
    series = {metric: [] for metric in METRICS}
    for row in rows:
        t = utc(row.measured_at).timestamp()
        clarity = 100 * row.turbidity_mv / reference if reference and row.turbidity_mv is not None else None
        for metric, value in zip(METRICS, (row.temperature_c, row.ph, clarity)):
            if value is not None or keep_missing:
                series[metric].append((t, value))
    return series


def watch_sudden_changes(session: Session, device_id: str, at: datetime) -> None:
    """Called for each live sample, inside the ingest transaction."""
    if not get_settings().early_warning_enabled:
        return
    at, t = utc(at), utc(at).timestamp()
    explained = None
    for metric, points in _series(session, device_id, at - timedelta(seconds=SPAN_S), at).items():
        alert_type = SUDDEN + metric
        current = get_active_alert(session, device_id, alert_type)
        if get_active_alert(session, device_id, metric) is not None:  # The threshold alert takes over.
            if current is not None:
                apply_decision(session, device_id, AlertDecision(alert_type, False, "warning", current.message), at)
            continue
        if current is not None:
            level = level_now(points, t)
            if is_settled(metric, points, t, current.value_at_start):
                apply_decision(session, device_id, AlertDecision(alert_type, False, "warning", current.message), at)
            elif level is not None and abs(level - current.value_at_start) > abs(current.peak_value - current.value_at_start):
                current.peak_value = level
            continue
        change = detect(metric, points, t)
        if change is None:
            continue
        # A change that was already told, or the way back from it, is not news.
        told = list(session.scalars(select(Alert).where(
            Alert.device_id == device_id, Alert.alert_type.in_((alert_type, metric)), Alert.ended_at > at - RETURNS_WITHIN)))
        near = DEFAULT_SUDDEN.agree * DEFAULT_SUDDEN.change[metric]
        if any(a.alert_type == alert_type and abs(change.after - a.value_at_start) <= near for a in told):
            continue
        if told:
            since = max(utc(a.ended_at) for a in told).timestamp() - 60
            change = detect(metric, [p for p in points if p[0] >= since], t)
            if change is None:
                continue
        if explained is None:
            explained = session.scalar(select(CareLog.id).join(Tank, Tank.id == CareLog.tank_id).where(
                Tank.device_id == device_id, CareLog.action.in_(EXPLAINING),
                CareLog.performed_at >= at - EXPLAINED_FOR).limit(1)) is not None
        if explained:
            continue
        message = sudden_text(metric, change, *limits_of(session, device_id, metric))
        apply_decision(session, device_id, AlertDecision(alert_type, True, "warning", message),
                       at - timedelta(seconds=change.seconds), detected_at=datetime.now(timezone.utc))
        session.flush()
        alert = get_active_alert(session, device_id, alert_type)
        alert.value_at_start, alert.peak_value = change.before, change.after


def cause_of(session: Session, alert: Alert, now: datetime) -> Verdict:
    """Water or probe? Asked again whenever it is shown, because the next minutes tell more."""
    metric, began = alert.alert_type.removeprefix(SUDDEN), utc(alert.started_at)
    limits = (now, alert.ended_at, utc(alert.detected_at or alert.started_at) + LOOK_AFTER)
    until = min(utc(value) for value in limits if value is not None)
    series = _series(session, alert.device_id, began - timedelta(minutes=10), until, keep_missing=True)
    # A metric this board never sends says nothing about a loose wire.
    series = {m: points for m, points in series.items() if m == metric or any(v is not None for _, v in points)}
    latest = max((points[-1][0] for points in series.values() if points), default=until.timestamp())
    return decide(metric, observe(metric, series, DEFAULT_SUDDEN.change, began.timestamp(), latest))


def related_change(session: Session, alert: Alert) -> Alert | None:
    """The fast change that led to this limit alert, if there was one."""
    metric = {"turbidity": "clarity"}.get(alert.alert_type, alert.alert_type)
    started = utc(alert.started_at)
    return session.scalar(select(Alert).where(
        Alert.device_id == alert.device_id, Alert.alert_type == SUDDEN + metric, Alert.started_at <= utc(alert.detected_at or started),
        Alert.ended_at >= started - timedelta(minutes=10)).order_by(Alert.started_at.desc()).limit(1))


def close_silent(session: Session, device_id: str, metrics: list[str], now: datetime) -> bool:
    """No recent reading: nobody can say that the change is still going on."""
    alerts = [a for a in (get_active_alert(session, device_id, SUDDEN + m) for m in metrics) if a is not None]
    for alert in alerts:
        alert.ended_at = now
    return bool(alerts)


def active_sudden(session: Session, device_id: str) -> list[Alert]:
    return list(session.scalars(select(Alert).where(
        Alert.device_id == device_id, Alert.alert_type.like(f"{SUDDEN}%"), Alert.ended_at.is_(None)).order_by(Alert.id)))
