from datetime import datetime, timedelta, timezone
import math
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base
from app.domain.rhythm import slot_medians, usual_now
from app.models import Alert, CareLog, Device, Tank, TelegramLink, Telemetry, User
from app.services import rhythm
from app.services.insights import build_insights, check_forecasts
from app.services.telegram import Reply, deliver_one

NOW = datetime.now(timezone.utc).replace(microsecond=0)
DAY = 86400


def wave(t):
    return 26 + math.cos(2 * math.pi * t / DAY)


def points(value, days, until, step=300):
    return [(t, value(t)) for t in range(int(until - days * DAY), int(until), step)]


def usual(value, days=8, until=30 * DAY, **options):
    data = points(value, days, until)
    return usual_now("temperature", slot_medians(data), data[-12:], until, **options)


def test_same_value_is_usual_by_day_and_unusual_by_night():
    noon, midnight = 30 * DAY, 30 * DAY + DAY // 2
    assert usual(wave, until=noon).direction is None and usual(wave, until=midnight).direction is None
    held = lambda t: 26.9 if t > midnight - 7200 else wave(t)
    result = usual(held, until=midnight)
    assert result.direction == "up" and result.expected == pytest.approx(25, abs=0.05)
    assert usual(lambda t: 26.9 if t > noon - 7200 else wave(t), until=noon).direction is None


def test_needs_enough_days_a_full_hour_and_ignores_one_odd_day():
    assert usual(wave, days=3).ready is False and usual(wave, days=3).days <= 3
    until = 30 * DAY
    assert usual(lambda t: wave(t) - (2 if t > until - 1500 else 0), until=until).direction is None
    odd = lambda t: wave(t) - (3 if until - 4 * DAY < t <= until - 3 * DAY else 0)
    result = usual(odd, until=until)
    assert result.expected == pytest.approx(27, abs=0.05) and result.high - result.expected == pytest.approx(0.8)


@pytest.fixture
def sessions():
    rhythm._weeks.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    maker = sessionmaker(engine, expire_on_commit=False)
    with maker.begin() as db:
        db.add_all([User(id=1, username="1", password_hash="unused", display_name="Test"), Device(id="one", connectivity="online")])
        db.flush()
        db.add_all([Tank(id=1, owner_id=1, device_id="one", name="Bể khách"), TelegramLink(user_id=1, chat_id=9)])
    settings = Settings(_env_file=None, telegram_bot_token="secret-token")
    with patch("app.services.telegram.get_settings", return_value=settings):
        yield maker
    engine.dispose()
    rhythm._weeks.clear()


def fill(sessions, temperature, days=8):
    """temperature(hours before now). Changes slowly enough that no step or forecast explains it."""
    with sessions.begin() as db:
        for i in range(days * 288, -1, -1):
            hours = i / 12
            db.add(Telemetry(device_id="one", sequence=i + 1, measured_at=NOW - timedelta(minutes=5 * i),
                             temperature_c=temperature(hours) + 0.05 * (-1) ** i, ph=7.2 + 0.01 * (-1) ** i,
                             turbidity_mv=1900 + i % 3, turbidity_reference_mv=2000,
                             signal_strength_dbm=-50, sensor_status="normal"))


def insights(sessions):
    with sessions() as db:
        return build_insights(db, db.get(Tank, 1), NOW)


cooler = lambda hours: 26 - 1.6 * min(1, max(0, 12 - hours) / 4)  # Down 1.6 °C, steady for the last eight hours


def test_unusual_level_inside_the_limits_is_reported_once(sessions):
    fill(sessions, cooler)
    data = insights(sessions)
    assert data["level"] == "watch" and data["headline"] == "Nhiệt độ đang thấp hơn thường lệ 1,6 °C"
    assert data["metrics"]["temperature"]["usual"]["direction"] == "down" and data["metrics"]["ph"]["usual"]["direction"] is None
    assert "26,0 °C" in data["advice"][0]["evidence"]
    assert check_forecasts(sessions, NOW) == []  # Confirmed by the next run
    assert check_forecasts(sessions, NOW + timedelta(minutes=5)) == ["one"]
    assert check_forecasts(sessions, NOW + timedelta(minutes=10)) == []
    with sessions() as db:
        [alert] = db.scalars(select(Alert))
        assert alert.alert_type == "unusual_temperature" and alert.threshold_low == pytest.approx(25.2, abs=0.1)
    sent = []
    while deliver_one(sessions, lambda chat, text, url: sent.append(text) or Reply(200)):
        pass
    assert len(sent) == 1 and "thấp hơn thường lệ" in sent[0] and "Nên làm" in sent[0]


def test_stays_quiet_while_learning_or_after_care(sessions):
    fill(sessions, cooler, days=3)
    data = insights(sessions)
    assert data["level"] == "ok" and data["metrics"]["temperature"]["usual"]["ready"] is False
    with sessions.begin() as db:
        db.query(Telemetry).delete()
    rhythm._weeks.clear()
    fill(sessions, cooler)
    with sessions.begin() as db:
        db.add(CareLog(tank_id=1, owner_id=1, action="water_change", performed_at=NOW - timedelta(hours=11)))
    assert insights(sessions)["level"] == "ok"
    # Changing the heater means the old level is no longer the usual one.
    with sessions.begin() as db:
        db.query(CareLog).delete()
        db.add(CareLog(tank_id=1, owner_id=1, action="heater_adjust", performed_at=NOW - timedelta(hours=13)))
    assert insights(sessions)["metrics"]["temperature"]["usual"]["ready"] is False
    assert insights(sessions)["metrics"]["ph"]["usual"]["ready"] is True


def test_warning_closes_when_a_limit_alert_takes_over(sessions):
    fill(sessions, cooler)
    check_forecasts(sessions, NOW), check_forecasts(sessions, NOW + timedelta(minutes=5))
    with sessions.begin() as db:
        db.add(Alert(device_id="one", alert_type="temperature", severity="warning", message="x", started_at=NOW))
    assert check_forecasts(sessions, NOW + timedelta(minutes=10)) == ["one"]
    with sessions() as db:
        assert db.scalar(select(Alert).where(Alert.alert_type == "unusual_temperature")).ended_at is not None
