from datetime import datetime, timedelta, timezone
import random
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base
from app.domain.sudden_change import detect
from app.evaluation import cause_eval
from app.ingest import ingest_message
from app.models import Alert, CareLog, ClarityBaseline, Device, Tank, TelegramLink, TelegramMessage, Telemetry, User
from app.services import rhythm
from app.services.insights import build_insights, check_forecasts, explain_incident
from app.services.telegram import YELLOW, Reply, deliver_one, message_text

START = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=3)


def series(value, seconds=1200, noise=0.0, seed=1):
    rng = random.Random(seed)
    return [(float(t), value(t) + rng.gauss(0, noise)) for t in range(0, seconds + 1, 5)]


def test_step_and_ramp_are_found_and_slow_drift_is_not():
    step = detect("temperature", series(lambda t: 26 if t < 1140 else 24.5, noise=0.03), 1200)
    assert step.direction == "down" and step.seconds == 180 and not step.gradual and step.seconds_to(22) is None
    ramp = detect("temperature", series(lambda t: 26 - t / 600, noise=0.03), 1200)
    assert ramp.gradual and ramp.seconds_to(22) == pytest.approx(1200, rel=0.15)
    assert detect("temperature", series(lambda t: 26 - 0.5 * t / 3600, 3700, 0.05), 3700) is None
    # 1.5 °C per hour is too slow for the short lags, and still found within the hour.
    assert detect("temperature", series(lambda t: 26 - 1.5 * t / 3600, 3700, 0.03), 3700).seconds == 3600


def test_bubble_noise_new_probe_and_clearer_water_stay_quiet():
    assert detect("ph", series(lambda t: 7 if t < 1185 else 5), 1200) is None  # 15 seconds
    assert detect("ph", series(lambda t: 7, noise=0.25), 1200) is None
    assert detect("temperature", series(lambda t: 20 + t / 60, 300), 300) is None  # Just plugged in
    assert detect("clarity", series(lambda t: 60 if t < 1100 else 95), 1200) is None
    assert detect("clarity", series(lambda t: 95 if t < 1100 else 60), 1200).direction == "down"
    # Out of the water for three minutes, then back at the old value.
    assert detect("temperature", series(lambda t: 21 if 960 <= t < 1140 else 26), 1200) is None


@pytest.fixture
def sessions():
    rhythm._weeks.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    maker = sessionmaker(engine, expire_on_commit=False)
    with maker.begin() as db:
        db.add_all([User(id=1, username="1", password_hash="unused", display_name="Test"), Device(id="one", connectivity="online")])
        db.flush()
        db.add_all([Tank(id=1, owner_id=1, device_id="one", name="Bể khách"), TelegramLink(user_id=1, chat_id=9),
                    ClarityBaseline(device_id="one", reference_mv=2000, created_at=START - timedelta(days=1))])
    settings = Settings(_env_file=None, telegram_bot_token="secret-token")
    with patch("app.services.telegram.get_settings", return_value=settings):
        yield maker
    engine.dispose()


def store(sessions, start, stop, temperature=lambda t: 26):
    """Calm hours straight into the table: only the interesting minutes go through ingest."""
    with sessions.begin() as db:
        db.add_all([Telemetry(device_id="one", sequence=t // 5 + 1, measured_at=START + timedelta(seconds=t),
                              temperature_c=round(temperature(t) + 0.03 * (-1) ** (t // 5), 2), ph=7.2, turbidity_mv=1900,
                              turbidity_reference_mv=2000, clarity_mv=1900, clarity_pct=95, clarity_state="clear",
                              signal_strength_dbm=-50, sensor_status="normal") for t in range(start, stop, 5)])


def feed(sessions, start, stop, temperature=lambda t: 26, ph=lambda t: 7.2, mv=lambda t: 1900):
    import json
    for t in range(start, stop, 5):
        body = {"schema_version": 2, "turbidity_pct": None, "device_id": "one", "sequence": t // 5 + 1, "timestamp": (START + timedelta(seconds=t)).isoformat(),
                "temperature_c": round(temperature(t) + 0.03 * (-1) ** (t // 5), 2), "ph": ph(t), "turbidity_mv": mv(t),
                "signal_strength_dbm": -50, "sensor_status": "normal"}
        ingest_message("aquarium-monitoring/devices/one/telemetry", json.dumps(body).encode(), sessions)


def alerts(sessions):
    with sessions() as db:
        return {(a.alert_type, a.ended_at is None) for a in db.scalars(select(Alert))}


def deliver(sessions):
    with sessions.begin() as db:
        for row in db.scalars(select(TelegramMessage)):
            row.due_at = START
    sent = []
    while deliver_one(sessions, lambda chat, text, url: sent.append(text) or Reply(200)):
        pass
    return sent


def test_cold_water_inside_the_limits_sends_one_message_and_ends_quietly(sessions):
    cold = lambda t: 26 if t < 900 else 24.2
    store(sessions, 0, 880, cold)
    feed(sessions, 880, 905, cold)
    assert alerts(sessions) == set()
    feed(sessions, 905, 945, cold)
    assert alerts(sessions) == {("sudden_temperature", True)}  # Within 45 seconds
    [text] = deliver(sessions)
    assert "🟡 <b>Bể khách · Nhiệt độ giảm nhanh</b>" in text and "Từ 26,0 °C xuống 24,2 °C trong khoảng 3 phút" in text
    assert "Chưa tới ngưỡng" in text and "Nên làm" in text
    with sessions() as db:
        data = build_insights(db, db.get(Tank, 1), START + timedelta(seconds=945))
        assert data["level"] == "watch" and data["headline"].startswith("Nhiệt độ giảm nhanh") and data["alert_id"]
        assert len(data["advice"]) == 1 and data["focus"] == "temperature"
    feed(sessions, 945, 1500, cold)
    assert alerts(sessions) == {("sudden_temperature", False)}
    store(sessions, 1500, 4000, cold)
    feed(sessions, 4000, 4060, cold)  # An hour later the old level is still in view.
    with sessions() as db:
        assert len(list(db.scalars(select(Alert)))) == 1
    assert deliver(sessions) == []


def test_probe_lifted_out_is_one_message_for_all_probes_and_not_repeated_when_put_back(sessions):
    out = lambda t: 900 <= t < 2400
    args = (lambda t: 24 if out(t) else 26, lambda t: 6.8 if out(t) else 7.2, lambda t: 1500 if out(t) else 1900)
    store(sessions, 0, 880)
    feed(sessions, 880, 955, *args)
    [text] = deliver(sessions)
    assert all(name in text for name in ("Nhiệt độ", "pH", "Độ trong", "nhấc khỏi nước"))
    feed(sessions, 955, 2900, *args)
    with sessions() as db:
        rows = list(db.scalars(select(Alert)))
    assert len(rows) == 3 and all(row.ended_at for row in rows) and deliver(sessions) == []


def test_logged_care_explains_a_change_and_the_limit_alert_takes_over(sessions):
    with sessions.begin() as db:
        db.add(CareLog(tank_id=1, owner_id=1, action="water_change", performed_at=START + timedelta(seconds=800)))
    store(sessions, 0, 880)
    feed(sessions, 880, 1000, lambda t: 26 if t < 900 else 24.2)
    assert alerts(sessions) == set()
    with sessions.begin() as db:
        db.query(CareLog).delete()
    feed(sessions, 1000, 1300, lambda t: 24.2 if t < 1100 else 15)
    assert alerts(sessions) == {("sudden_temperature", False), ("temperature", True)}
    # Warming up again after the limit alert is a recovery, not a new fast change.
    feed(sessions, 1300, 2000, lambda t: 26)
    assert alerts(sessions) == {("sudden_temperature", False), ("temperature", False)}


def test_closes_when_readings_stop(sessions):
    store(sessions, 0, 880)
    feed(sessions, 880, 945, lambda t: 26 if t < 900 else 24.2)
    assert check_forecasts(sessions, START + timedelta(seconds=950)) == []
    assert check_forecasts(sessions, START + timedelta(hours=1)) == ["one"]
    assert alerts(sessions) == {("sudden_temperature", False)}


def test_names_from_people_cannot_break_the_message():
    text = message_text(YELLOW, "Bể <b> & cá", "pH quá thấp", "pH 6,3.", "Nước ít đệm", "Hút cặn. Đo lại sau 1 giờ.")
    assert "Bể &lt;b&gt; &amp; cá · pH quá thấp" in text and "1. Hút cặn.\n2. Đo lại sau 1 giờ." in text


def test_short_lift_is_called_a_probe_and_told_when_it_is_over(sessions):
    out = lambda t: 900 <= t < 1200
    args = (lambda t: 24 if out(t) else 26, lambda t: 6.6 + 0.1 * (-1) ** (t // 5) if out(t) else 7.2, lambda t: 1500 if out(t) else 1900)
    store(sessions, 0, 880)
    feed(sessions, 880, 1000, *args)
    assert len(deliver(sessions)) == 1
    feed(sessions, 1000, 1500, *args)
    [text] = deliver(sessions)  # Three alerts closed, one message
    assert "🟢" in text and "Số đo đã về như cũ" in text and "đầu dò" in text
    with sessions() as db:
        alert = db.scalar(select(Alert))
        [advice] = explain_incident(db, db.get(Tank, 1), alert)
    assert advice["cause"] == "Nhiều khả năng đầu dò bị nhấc khỏi nước hoặc bị chạm vào"
    assert "trở về như cũ" in advice["evidence"] and "Chưa cần xử lý nước" in advice["check"]


def test_cold_water_that_stays_is_not_blamed_on_a_probe(sessions):
    def slow(start, end, before, after):
        return lambda t: before + (after - before) * min(1, max(0, t - start) / (end - start))
    args = (slow(900, 1080, 26, 24), slow(900, 1080, 7.2, 6.8), slow(900, 1080, 1900, 1800))
    store(sessions, 0, 880)
    feed(sessions, 880, 1300, *args)
    [text] = deliver(sessions)
    assert "Nhiều khả năng vừa thay hoặc thêm nước" in text and "đổi từ từ" in text


@pytest.mark.parametrize("cause", ["water_change", "lifted", "loose"])
def test_cause_is_found_in_most_simulated_trials(cause):
    answers = [answer for _, answer in (cause_eval.run((cause, seed)) for seed in range(20)) if answer]
    assert len(answers) >= 12 and sum(a[-1].cause == cause for a in answers) >= 0.8 * len(answers)
