"""Load a week of samples as half-hour medians and tell what is usual for a tank right now."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.advice import NAMES, amount
from app.domain.rhythm import DEFAULT_RHYTHM, SLOT_S, Usual, slot_medians, usual_now
from app.domain.water_analysis import METRICS, Analysis
from app.models import CareLog, Tank, Telemetry
from app.services.sensor_errors import utc

SPAN = timedelta(days=DEFAULT_RHYTHM.days + 1, hours=1)
# After these the old level no longer describes the tank, so learning starts again.
RESETS = {"heater_adjust": ("temperature",), "recalibrate": ("ph", "clarity")}
# The owner just did something: a deviation needs no message.
EXPLAINS = timedelta(hours=12)
EXPLAINING = {"water_change", "heater_adjust", "clean_probe", "recalibrate", "filter_clean"}

# A week is over 100,000 rows, and it changes little within the hour. One process, small dictionary.
_weeks: dict[str, tuple[int, dict[str, dict[int, float]]]] = {}


def _points(session: Session, device_id: str, since: datetime, until: datetime) -> dict[str, list[tuple[float, float]]]:
    """Clarity stays in millivolts here; the reference is applied last because it can change."""
    points = {metric: [] for metric in METRICS}
    rows = session.execute(select(Telemetry.measured_at, Telemetry.temperature_c, Telemetry.ph, Telemetry.turbidity_mv)
                           .where(Telemetry.device_id == device_id, Telemetry.measured_at > since,
                                  Telemetry.measured_at <= until).execution_options(yield_per=5000))
    for at, *values in rows:
        t = utc(at).timestamp()
        for metric, value in zip(METRICS, values):
            if value is not None:
                points[metric].append((t, value))
    return points


def _week(session: Session, device_id: str, now: datetime) -> dict[str, dict[int, float]]:
    hour = int(now.timestamp() // 3600)
    cached = _weeks.get(device_id)
    if cached is None or cached[0] != hour:
        slots = {m: slot_medians(p) for m, p in _points(session, device_id, now - SPAN, now).items()}
        cached = _weeks[device_id] = (hour, slots)
    return cached[1]


def usual_levels(session: Session, tank: Tank, analysis: Analysis, now: datetime) -> dict[str, Usual]:
    week = _week(session, tank.device_id, now)
    recent = _points(session, tank.device_id, now - timedelta(hours=1), now)
    reference = session.scalar(select(Telemetry.turbidity_reference_mv).where(
        Telemetry.device_id == tank.device_id, Telemetry.turbidity_reference_mv.is_not(None))
        .order_by(Telemetry.measured_at.desc()).limit(1))
    care = session.execute(select(CareLog.action, CareLog.performed_at).where(
        CareLog.tank_id == tank.id, CareLog.performed_at > now - SPAN, CareLog.performed_at <= now)).all()
    explained = (any(action in EXPLAINING and now - utc(at) <= EXPLAINS for action, at in care)
                 or any(event.kind == "multi" for event in analysis.events))
    result = {}
    for metric in METRICS:
        since = max((utc(at).timestamp() for action, at in care if metric in RESETS.get(action, ())), default=0)
        slots, points = {n: v for n, v in week[metric].items() if n * SLOT_S >= since}, recent[metric]
        if metric == "clarity":
            if not reference:
                result[metric] = Usual(0, False)
                continue
            slots = {n: 100 * v / reference for n, v in slots.items()}
            points = [(t, 100 * v / reference) for t, v in points]
        usual, item = usual_now(metric, slots, points, now.timestamp()), analysis.metrics[metric]
        # A limit, a forecast or an untrusted probe says more than "different from usual".
        if usual.direction and (explained or item.current is None or item.outside or item.forecast or item.issues):
            usual = Usual(usual.days, usual.ready, usual.expected, usual.low, usual.high)
        result[metric] = usual
    return result


def unusual_text(metric: str, current: float, usual: Usual) -> str:
    gap = abs(current - usual.expected)
    size = amount(metric, gap)
    return f"{NAMES[metric]} đang {'cao' if usual.direction == 'up' else 'thấp'} hơn thường lệ {size}"


def usual_text(metric: str, usual: Usual) -> str:
    return f"{usual.days} ngày gần đây, vào giờ này thường khoảng {amount(metric, usual.expected)}."
