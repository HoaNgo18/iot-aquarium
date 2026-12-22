"""One sample from a wrong clock must not stop monitoring."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.ingest import IngestResult, ingest_message
from app.models import Alert, AlertCondition, Device, Telemetry
from app.mqtt_consumer import MqttConsumer
from app.services.sensor_errors import check_sensor_timeouts

TOPIC = "aquarium-monitoring/devices/node-test/"


@pytest.fixture
def sessions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


def telemetry(at, sequence=1, temperature=26.0):
    return json.dumps({"schema_version": 2, "device_id": "node-test", "timestamp": at.isoformat(), "sequence": sequence,
                       "temperature_c": temperature, "ph": 7.0, "turbidity_pct": 20.0, "signal_strength_dbm": -55,
                       "sensor_status": "normal"}).encode()


def status(at):
    return json.dumps({"schema_version": 2, "device_id": "node-test", "timestamp": at.isoformat(),
                       "connectivity": "online"}).encode()


def utc(value):
    return value.replace(tzinfo=timezone.utc)


def test_future_sample_is_rejected_before_anything_is_stored(sessions):
    with pytest.raises(ValueError):
        ingest_message(TOPIC + "telemetry", telemetry(datetime.now(timezone.utc) + timedelta(seconds=180)), sessions)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Telemetry)) == 0
        assert db.get(Device, "node-test") is None
    soon = datetime.now(timezone.utc) + timedelta(seconds=60)  # A little clock skew is normal.
    assert ingest_message(TOPIC + "telemetry", telemetry(soon), sessions) == IngestResult.STORED


def test_consumer_logs_and_drops_a_future_sample(sessions, monkeypatch, caplog):
    from types import SimpleNamespace
    from app import mqtt_consumer
    from app.config import get_settings
    published = []
    monkeypatch.setattr(mqtt_consumer, "SessionLocal", sessions)
    consumer = MqttConsumer(get_settings(), published.append)
    consumer._on_message(None, None, SimpleNamespace(
        topic=TOPIC + "telemetry", payload=telemetry(datetime.now(timezone.utc) + timedelta(days=30))))
    assert "không hợp lệ" in caplog.text
    assert published == []


def test_future_status_does_not_move_last_seen(sessions):
    now = datetime.now(timezone.utc)
    ingest_message(TOPIC + "status", status(now), sessions)
    ingest_message(TOPIC + "status", status(now + timedelta(days=30)), sessions)
    with sessions() as db:
        assert utc(db.get(Device, "node-test").last_seen_at) == now


def test_rows_already_stored_in_the_future_do_not_block(sessions):
    now = datetime.now(timezone.utc)
    later = now + timedelta(days=30)
    ingest_message(TOPIC + "telemetry", telemetry(now - timedelta(seconds=10)), sessions)
    with sessions.begin() as db:  # What the old code left behind after one future sample.
        db.add(Telemetry(device_id="node-test", sequence=2, measured_at=later, temperature_c=26, ph=7,
                         signal_strength_dbm=-50, sensor_status="normal"))
        db.get(Device, "node-test").last_seen_at = later
        db.get(AlertCondition, ("node-test", "temperature")).last_sample_at = later

    assert ingest_message(TOPIC + "telemetry", telemetry(now, 3, 12.0), sessions) == IngestResult.STORED
    with sessions() as db:
        assert utc(db.get(Device, "node-test").last_seen_at) == now
        condition = db.get(AlertCondition, ("node-test", "temperature"))
        assert utc(condition.last_sample_at) == now and utc(condition.pending_since) == now


def test_future_last_seen_still_goes_offline(sessions):
    now = datetime.now(timezone.utc)
    ingest_message(TOPIC + "telemetry", telemetry(now), sessions)
    with sessions.begin() as db:
        db.get(Device, "node-test").last_seen_at = now + timedelta(days=30)
    check_sensor_timeouts(sessions, now + timedelta(minutes=10))
    with sessions() as db:
        assert db.get(Device, "node-test").connectivity == "offline"
        assert db.scalar(select(Alert.alert_type).where(Alert.ended_at.is_(None))) == "offline"


def test_dashboard_reads_skip_rows_stored_in_the_future(sessions):
    from app.api.telemetry import last_valid_telemetry, latest_telemetry
    now = datetime.now(timezone.utc)
    ingest_message(TOPIC + "telemetry", telemetry(now), sessions)
    with sessions.begin() as db:
        db.add(Telemetry(device_id="node-test", sequence=2, measured_at=now + timedelta(days=30), temperature_c=12,
                         ph=7, signal_strength_dbm=-50, sensor_status="normal"))
    with sessions() as db:
        assert latest_telemetry("node-test", db).sequence == 1
        assert last_valid_telemetry("node-test", db)["temperature"].sequence == 1
