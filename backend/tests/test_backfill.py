from datetime import datetime, timedelta, timezone
import json
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base
from app.ingest import IngestResult, ingest_message
from app.models import Alert, Device, Tank, TelegramLink, TelegramMessage, Telemetry, User
from app.services.backfill import BackfillState, check_backfills
from app.services.telegram import Reply, deliver_one

NOW = datetime.now(timezone.utc).replace(microsecond=0)
BACK = NOW - timedelta(minutes=5)  # Network returned
LOST = BACK - timedelta(hours=6)


@pytest.fixture
def sessions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    maker = sessionmaker(engine, expire_on_commit=False)
    with maker.begin() as db:
        db.add_all([User(id=1, username="1", password_hash="unused", display_name="Test"), Device(id="one")])
        db.flush()
        db.add_all([Tank(id=1, owner_id=1, device_id="one", name="Bể khách"), TelegramLink(user_id=1, chat_id=9)])
    settings = Settings(_env_file=None, telegram_bot_token="secret-token")
    with patch("app.services.telegram.get_settings", return_value=settings):
        yield maker
    engine.dispose()


sequence = 0


def send(sessions, at, received, temperature=26.0, ph=7.2, clarity=95.0):
    global sequence
    sequence += 1
    body = dict(schema_version=2, device_id="one", timestamp=at.isoformat(), sequence=sequence, temperature_c=temperature,
                ph=ph, turbidity_pct=None, turbidity_mv=clarity * 20, turbidity_reference_mv=2000,
                signal_strength_dbm=-127, sensor_status="error")
    result = ingest_message("aquarium-monitoring/devices/one/telemetry", json.dumps(body).encode(), sessions)
    with sessions.begin() as db:
        db.scalar(select(Telemetry).order_by(Telemetry.id.desc()).limit(1)).received_at = received
    return result


def outage(sessions, values, live=None, before=None):
    """Live until LOST, reconnect at BACK with the live sample first, then one stored sample a minute."""
    for i in range(24):
        send(sessions, LOST - timedelta(seconds=5 * (23 - i)), LOST, **(before or {}))
    for i in range(24):
        assert send(sessions, BACK + timedelta(seconds=5 * i), BACK + timedelta(seconds=5 * i), **(live or {})) == IngestResult.STORED
    for minute in range(1, 360):
        assert send(sessions, LOST + timedelta(minutes=minute), BACK + timedelta(seconds=60), **values(minute)) == IngestResult.LATE


def alerts(sessions):
    with sessions() as db:
        return list(db.scalars(select(Alert).where(Alert.alert_type != "offline").order_by(Alert.id)))


def close(stored, expected):
    return abs((stored.replace(tzinfo=timezone.utc) - expected).total_seconds()) < 1


def test_past_incident_is_stored_with_real_times_and_reported_once(sessions):
    outage(sessions, lambda m: {"temperature": 31.5 if m == 100 else 31 if 90 <= m < 150 else 26})
    assert alerts(sessions) == []  # Late samples alone raise nothing.
    state = BackfillState()
    assert check_backfills(sessions, state, NOW - timedelta(minutes=4)) == []  # Batch may still be arriving.
    assert check_backfills(sessions, state, NOW) == ["one"]
    [alert] = alerts(sessions)
    assert (alert.alert_type, alert.value_at_start, alert.peak_value) == ("temperature", 31, 31.5)
    assert close(alert.started_at, LOST + timedelta(minutes=90)) and close(alert.ended_at, LOST + timedelta(minutes=150))
    assert "31,5 °C" in alert.message

    sent = []
    while deliver_one(sessions, lambda chat, text, url: sent.append(text) or Reply(200)):
        pass
    assert len(sent) == 1 and "Trong lúc thiết bị mất kết nối" in sent[0] and "31,5 °C" in sent[0]
    # Same process and a restarted one.
    assert check_backfills(sessions, state, NOW) == [] and state.pending == {}
    assert check_backfills(sessions, BackfillState(), NOW) == []
    assert len(alerts(sessions)) == 1


def test_calm_outage_and_single_spike_report_nothing(sessions):
    outage(sessions, lambda m: {"ph": 9.5 if m == 60 else 7.2})
    assert check_backfills(sessions, BackfillState(), NOW) == []
    assert alerts(sessions) == []


def test_live_incident_gets_its_real_start(sessions):
    outage(sessions, lambda m: {"ph": 9.2 if m == 330 else 9.0 if m >= 300 else 7.2}, live={"ph": 9.0})
    [alert] = alerts(sessions)
    assert close(alert.started_at, BACK)
    assert check_backfills(sessions, BackfillState(), NOW) == ["one"]
    [alert] = alerts(sessions)
    assert close(alert.started_at, LOST + timedelta(minutes=300))
    assert alert.ended_at is None and alert.peak_value == 9.2
    with sessions() as db:
        assert len(list(db.scalars(select(TelegramMessage).join(Alert).where(Alert.alert_type == "ph")))) == 1


def test_incident_open_at_the_cut_gets_its_real_end(sessions):
    outage(sessions, lambda m: {"ph": 6.0 if m < 8 or 100 <= m < 110 else 7.5}, before={"ph": 6.25}, live={"ph": 7.5})
    state = BackfillState()
    assert check_backfills(sessions, state, NOW) == ["one"]
    first, second = alerts(sessions)
    assert close(first.started_at, LOST - timedelta(seconds=115)) and close(first.ended_at, LOST + timedelta(minutes=8))
    assert first.peak_value == 6.0
    assert close(second.started_at, LOST + timedelta(minutes=100)) and close(second.ended_at, LOST + timedelta(minutes=110))
    assert check_backfills(sessions, BackfillState(), NOW) == [] and len(alerts(sessions)) == 2


def test_clarity_uses_its_own_thirty_minute_rule_and_is_charted(sessions):
    outage(sessions, lambda m: {"clarity": 60 if 60 <= m < 80 or 200 <= m < 260 else 95})
    check_backfills(sessions, BackfillState(), NOW)
    [alert] = alerts(sessions)
    assert alert.alert_type == "clarity" and close(alert.started_at, LOST + timedelta(minutes=200))
    with sessions() as db:
        assert db.scalar(select(Telemetry.clarity_pct).where(Telemetry.measured_at == LOST + timedelta(minutes=70))) == 60


def test_resent_sample_is_ignored_and_does_not_reach_the_live_view(sessions):
    from app.config import get_settings
    from app.mqtt_consumer import MqttConsumer
    from types import SimpleNamespace
    send(sessions, BACK, BACK)
    published = []
    consumer = MqttConsumer(get_settings(), published.append)
    body = dict(schema_version=2, device_id="one", timestamp=LOST.isoformat(), sequence=77, temperature_c=20, ph=7,
                turbidity_pct=10, signal_strength_dbm=-127, sensor_status="normal")
    message = SimpleNamespace(topic="aquarium-monitoring/devices/one/telemetry", payload=json.dumps(body).encode())
    with patch("app.mqtt_consumer.SessionLocal", sessions):
        consumer._on_message(None, None, message)
        consumer._on_message(None, None, message)
    assert published == []
    with sessions() as db:
        assert len(list(db.scalars(select(Telemetry).where(Telemetry.sequence == 77)))) == 1


def test_message_survives_a_long_server_outage(sessions):
    outage(sessions, lambda m: {"ph": 6.0 if 100 <= m < 110 else 7.2})
    check_backfills(sessions, BackfillState(), NOW)
    sent = []
    for reply in [Reply(0)] * 20 + [Reply(200)]:
        with sessions.begin() as db:
            for message in db.scalars(select(TelegramMessage).where(TelegramMessage.status == "pending")):
                message.due_at = NOW
        while deliver_one(sessions, lambda chat, text, url: sent.append(reply.status) or reply):
            pass
    assert sent.count(0) == 20 and sent[-1] == 200
    with sessions() as db:
        assert {m.status for m in db.scalars(select(TelegramMessage))} <= {"sent", "skipped"}


def test_brief_probe_dropout_is_not_messaged(sessions):
    for seconds, temperature in ((0, 26), (5, None), (10, 26)):
        send(sessions, BACK + timedelta(seconds=seconds), BACK, temperature=temperature)
    with sessions.begin() as db:
        [message] = [m for m in db.scalars(select(TelegramMessage)) if m.kind == "opened"]
        assert (message.due_at - message.created_at).total_seconds() == 60
        message.due_at = NOW
    sent = []
    while deliver_one(sessions, lambda chat, text, url: sent.append(text) or Reply(200)):
        pass
    assert sent == []
