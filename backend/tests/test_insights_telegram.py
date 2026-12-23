from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.database import Base, get_db
from app.domain.alert_rules import AlertDecision
from app.main import create_app
from app.models import Alert, CareLog, Device, Tank, TelegramLink, TelegramMessage, Telemetry, User
from app.repositories.alerts import apply_decision
from app.security import SESSION_COOKIE, issue_session
from app.services.insights import check_forecasts
from app.services.sensor_errors import suspend_sensor_errors
from app.services.telegram import Reply, call, deliver_one, process_updates, queue_worse

API = "/api/v1/telegram"
NOW = datetime.now(timezone.utc)


@pytest.fixture
def store():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(engine, "connect", lambda conn, _: conn.execute("pragma foreign_keys=on"))
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    with sessions.begin() as db:
        db.add_all([User(id=n, username=str(n), password_hash="unused", display_name="Test") for n in [1, 2]])
        db.add_all([Device(id="one", connectivity="online"), Device(id="two")])
        db.flush()
        db.add_all([Tank(id=1, owner_id=1, device_id="one", name="Bể khách"), Tank(id=2, owner_id=2, device_id="two", name="Bể hai")])
    app = create_app(start_background_services=False)

    def connection():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = connection
    settings = Settings(_env_file=None, telegram_bot_token="secret-token", telegram_bot_username="aqua_bot")
    with patch("app.services.telegram.get_settings", return_value=settings), \
            patch("app.api.telegram.get_settings", return_value=settings), TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, issue_session(1, 0))
        yield client, sessions
    engine.dispose()


def fill(sessions, ph, hours=6.5, until=None, step=30, **values):
    until = until or datetime.now(timezone.utc)
    count = int(hours * 3600 / step)
    with sessions.begin() as db:
        for i in range(count):
            at = until - timedelta(seconds=(count - 1 - i) * step)
            value = ph((count - 1 - i) * step / 3600) + 0.02 * (-1) ** i
            db.add(Telemetry(**{**dict(device_id="one", sequence=i + 1, measured_at=at, temperature_c=27 + 0.06 * (i % 2), ph=value,
                                       ph_mv=1200 + 170 * value + i % 3, turbidity_mv=1400 + i % 5, turbidity_reference_mv=1500,
                                       signal_strength_dbm=-50, sensor_status="normal"), **values}))


def link(client, sessions, chat=77):
    url = client.post(API + "/link").json()["url"]
    assert url.startswith("https://t.me/aqua_bot?start=")
    sent = []
    process_updates(sessions, [update(chat, "/start " + url.split("=")[1])], lambda *a: sent.append(a))
    return sent


def update(chat, message, kind="private", number=1):
    return {"update_id": number, "message": {"chat": {"id": chat, "type": kind}, "text": message}}


def alert(db, kind="ph", active=True):
    apply_decision(db, "one", AlertDecision(kind, active, "warning", "pH 6,3, thấp hơn mức 6,5"), datetime.now(timezone.utc))


def deliver(sessions, reply=Reply(200)):
    sent = []
    while deliver_one(sessions, lambda chat, message, url: sent.append((chat, message, url)) or reply):
        pass
    return sent


def test_insights_predict_and_open_one_forecast_alert(store):
    client, sessions = store
    fill(sessions, lambda ago: 6.6 + 0.1 * ago)
    data = client.get("/api/v1/tanks/1/insights").json()
    assert data["level"] == "watch" and "pH có thể xuống dưới 6,50" in data["headline"]
    assert (data["connection"], data["focus"], data["alert_id"]) == ("live", "ph", None)  # The web needs these.
    assert data["metrics"]["ph"]["forecast"]["limit"] == 6.5
    assert data["metrics"]["temperature"]["trend"] == "stable"
    assert data["advice"][0]["metric"] == "ph" and "giảm" in data["advice"][0]["evidence"]
    assert client.get("/api/v1/tanks/2/insights").status_code == 404

    now = datetime.now(timezone.utc)
    assert check_forecasts(sessions, now - timedelta(minutes=5)) == []
    assert check_forecasts(sessions, now) == ["one"]
    assert check_forecasts(sessions, now + timedelta(seconds=10)) == []
    with sessions() as db:
        row = db.scalar(select(Alert))
        assert row.alert_type == "forecast_ph" and row.threshold_low == 6.5 and row.threshold_high is None
    advice = client.get(f"/api/v1/tanks/1/alerts/{row.id}/advice").json()
    assert advice and advice[0]["metric"] == "ph"
    assert client.get("/api/v1/tanks/1/insights").json()["alert_id"] == row.id
    detail = client.get(f"/api/v1/devices/one/alerts/{row.id}").json()
    assert detail["metric"] == "ph" and detail["category"] == "water"
    with sessions.begin() as db:  # The real crossing replaces the prediction.
        alert(db)
    assert check_forecasts(sessions, now + timedelta(seconds=20)) == ["one"]
    with sessions() as db:
        assert db.get(Alert, row.id).ended_at is not None


def test_insights_stale_empty_and_care_match(store):
    client, sessions = store
    assert client.get("/api/v1/tanks/1/insights").json()["level"] == "unknown"
    fill(sessions, lambda ago: 7.6 if ago < 2 else 7.0)
    assert "Chỉ một chỉ số" in client.get("/api/v1/tanks/1/insights").json()["events"][0]["text"]
    with sessions.begin() as db:
        db.add(CareLog(owner_id=1, tank_id=1, action="recalibrate", performed_at=NOW - timedelta(hours=2)))
    assert "hiệu chuẩn lại bạn đã ghi" in client.get("/api/v1/tanks/1/insights").json()["events"][0]["text"]


def insights(client):
    return client.get("/api/v1/tanks/1/insights").json()


def test_offline_device_gets_no_verdict(store):
    client, sessions = store
    fill(sessions, lambda ago: 9.1)
    with sessions.begin() as db:
        alert(db)
    data = insights(client)
    assert data["level"] == "act" and "cao hơn ngưỡng 8,5" in data["headline"]
    assert data["focus"] == "ph" and data["alert_id"] and data["metrics"]["ph"]["outside"]
    with sessions.begin() as db:
        db.get(Device, "one").connectivity = "offline"
    data = insights(client)
    assert (data["level"], data["connection"]) == ("unknown", "offline") and "mất kết nối" in data["headline"]
    assert not data["advice"] and not data["events"] and all(m["current"] is None for m in data["metrics"].values())


def test_probe_settling_in_a_glass_is_not_explained_as_water_chemistry(store):
    client, sessions = store
    fill(sessions, lambda ago: 9.2 - 7 * ago, hours=0.75)
    with sessions.begin() as db:
        alert(db)
    data = insights(client)
    assert data["metrics"]["ph"]["issues"] == ["unsettled"] and data["metrics"]["ph"]["forecast"] is None
    assert [a["cause"] for a in data["advice"]] == ["Đầu dò chưa ổn định"]


def test_few_samples_wait_for_confirmation_and_name_no_cause(store):
    client, sessions = store
    fill(sessions, lambda ago: 9.1, hours=0.05)
    data = insights(client)
    assert data["level"] == "watch" and "Đang đo thêm" in data["headline"] and data["advice"] == []


def test_dead_probe_is_never_reported_as_fine(store):
    client, sessions = store
    fill(sessions, lambda ago: 7.3, temperature_c=None)
    data = insights(client)
    assert data["level"] == "unknown" and "nhiệt độ" in data["headline"]
    with sessions.begin() as db:
        alert(db, "sensor_error_temperature")
    data = insights(client)
    assert data["level"] == "watch" and data["focus"] == "temperature" and "dây" in data["advice"][0]["check"]


def test_logged_recalibration_is_not_a_probe_fault(store):
    client, sessions = store
    fill(sessions, lambda ago: 7.6 if ago < 0.6 else 7.0)
    assert "pH vừa nhảy từ 7,00 lên 7,60" in insights(client)["headline"]
    with sessions.begin() as db:
        db.add(CareLog(owner_id=1, tank_id=1, action="recalibrate", performed_at=datetime.now(timezone.utc) - timedelta(minutes=35)))
    assert insights(client)["level"] == "ok"


def test_link_status_options_and_privacy(store):
    client, sessions = store
    assert client.get(API).json() == {"enabled": True, "linked": False, "blocked": False, "notify_forecast": True, "notify_recovery": True}
    url = client.post(API + "/link").json()["url"]
    sent = []
    send = lambda *a: sent.append(a)
    process_updates(sessions, [update(9, "/start wrong"), update(9, "hello"), update(-5, "/start x", "group")], send)
    assert len(sent) == 2 and not client.get(API).json()["linked"]
    code = url.split("=")[1]
    assert process_updates(sessions, [update(77, "/start " + code, number=8)], send) == 9
    assert "Đã kết nối" in sent[-1][1] and client.get(API).json()["linked"]
    process_updates(sessions, [update(88, "/start " + code)], send)
    assert "hết hạn" in sent[-1][1]
    process_updates(sessions, [update(77, "tình trạng")], send)
    assert "Bể khách" in sent[-1][1] and "Bể hai" not in sent[-1][1]
    options = {"notify_forecast": False, "notify_recovery": False}
    assert client.put(API, json=options).json()["notify_forecast"] is False
    assert client.delete(API).status_code == 204 and client.put(API, json=options).status_code == 404


def test_expired_code(store):
    client, sessions = store
    code = client.post(API + "/link").json()["url"].split("=")[1]
    with sessions.begin() as db:
        db.get(TelegramLink, 1).link_code_expires_at = NOW - timedelta(minutes=1)
    sent = []
    process_updates(sessions, [update(77, "/start " + code)], lambda *a: sent.append(a))
    assert "hết hạn" in sent[0][1] and not client.get(API).json()["linked"]


def test_open_and_recovery_are_sent_once_to_the_owner(store):
    client, sessions = store
    link(client, sessions)
    with sessions.begin() as db:
        alert(db)
        alert(db)
        db.add(Alert(device_id="two", alert_type="ph", severity="warning", message="x", started_at=NOW))
    sent = deliver(sessions)
    assert len(sent) == 1 and sent[0][0] == 77
    assert "Bể khách" in sent[0][1] and "Nên làm" in sent[0][1] and sent[0][2].endswith("/#/incidents/one/1")
    with sessions.begin() as db:
        alert(db, active=False)
    assert "trở lại bình thường" in deliver(sessions)[0][1]
    assert deliver(sessions) == []


def test_short_outage_and_direct_close_send_nothing_misleading(store):
    client, sessions = store
    link(client, sessions)
    with sessions.begin() as db:
        alert(db, "offline")
        alert(db, "sensor_error_ph")
    assert deliver(sessions) == []  # Offline waits five minutes, a probe one minute.
    with sessions.begin() as db:
        db.scalar(select(TelegramMessage).join(Alert).where(Alert.alert_type == "sensor_error_ph")).due_at = NOW
    sent = deliver(sessions)
    assert len(sent) == 1 and "Đầu dò pH" in sent[0][1]
    with sessions.begin() as db:
        alert(db, "offline", False)
        suspend_sensor_errors(db, "one", datetime.now(timezone.utc))
    assert ["đã đo lại được" in item[1] for item in deliver(sessions)] == []  # The probe did not recover
    with sessions.begin() as db:
        db.scalar(select(TelegramMessage).where(TelegramMessage.status == "pending")).due_at = NOW - timedelta(minutes=1)
    assert deliver(sessions) == []


@pytest.mark.parametrize("stored", [True, False])
def test_an_alert_that_gets_much_worse_is_told_again(store, stored):
    client, sessions = store

    def measure(ago, *values):
        now = datetime.now(timezone.utc) - timedelta(seconds=ago)
        with sessions.begin() as db:
            for i, value in enumerate(values):
                db.add(Telemetry(device_id="one", sequence=0, measured_at=now - timedelta(seconds=len(values) - i),
                                 temperature_c=value, signal_strength_dbm=-50, sensor_status="normal"))
        queue_worse(sessions)

    with sessions.begin() as db:  # Opened before the account was linked, so it was never told
        alert(db, "temperature")
        row = db.scalar(select(Alert))
        row.started_at = NOW - timedelta(hours=7)
        if stored:
            row.threshold_low, row.threshold_high, row.value_at_start, row.peak_value = 22, 30, 20.6, 20.6
    link(client, sessions)
    measure(3600, 20.6)
    measure(60, 20.5, 20.4, 3.0)  # One odd sample
    assert deliver(sessions) == []
    measure(30, 9.0, 8.0, 7.0)
    sent = deliver(sessions)
    assert len(sent) == 1 and "8,0 °C" in sent[0][1] and "22,0 °C" in sent[0][1] and "20,6 °C" in sent[0][1]
    measure(0, 1.0, 1.0, 1.0)  # Too soon after the last message
    assert deliver(sessions) == []
    with sessions.begin() as db:
        db.scalar(select(TelegramMessage)).sent_at = NOW - timedelta(minutes=11)
    queue_worse(sessions)
    assert "1,0 °C" in deliver(sessions)[0][1]
    with sessions.begin() as db:
        alert(db, "temperature", False)
    assert "trở lại bình thường" in deliver(sessions)[0][1]


def test_retry_block_and_preferences(store):
    client, sessions = store
    link(client, sessions)
    client.put(API, json={"notify_forecast": False, "notify_recovery": True})
    with sessions.begin() as db:
        alert(db, "forecast_ph")
    assert deliver(sessions) == []
    with sessions.begin() as db:
        alert(db)
    assert len(deliver(sessions, Reply(429, retry_after=40))) == 1
    with sessions.begin() as db:
        row = db.scalar(select(TelegramMessage).where(TelegramMessage.status == "pending"))
        due = row.due_at if row.due_at.tzinfo else row.due_at.replace(tzinfo=timezone.utc)
        assert due > datetime.now(timezone.utc) + timedelta(seconds=30)
        row.due_at = NOW - timedelta(minutes=1)
    assert len(deliver(sessions, Reply(403))) == 1
    assert client.get(API).json()["blocked"]


def test_test_message_rate_limit(store):
    client, sessions = store
    assert client.post(API + "/test").status_code == 404
    link(client, sessions)
    with patch("app.services.telegram.send_message", return_value=Reply(200)) as send:
        assert client.post(API + "/test").status_code == 204
        assert client.post(API + "/test").status_code == 429
        send.assert_called_once()


def test_disabled_server_queues_nothing(store):
    client, sessions = store
    link(client, sessions)
    off = Settings(_env_file=None, telegram_bot_token="")
    with patch("app.services.telegram.get_settings", return_value=off), patch("app.api.telegram.get_settings", return_value=off):
        assert not client.get(API).json()["enabled"] and client.post(API + "/link").status_code == 503
        with sessions.begin() as db:
            alert(db)
    with sessions() as db:
        assert db.scalar(select(TelegramMessage)) is None


def test_network_failure_never_logs_the_token(store, caplog):
    with patch("urllib.request.urlopen", side_effect=OSError("https://api.telegram.org/botsecret-token/x")):
        assert call("sendMessage", {}).status == 0
    assert "secret-token" not in caplog.text


def test_migration_matches_models():
    modules = []
    for name in ("0012_telegram", "0014_telegram_worse"):
        path = Path(__file__).resolve().parents[1] / f"alembic/versions/{name}.py"
        spec = importlib.util.spec_from_file_location(name, path)
        modules.append(importlib.util.module_from_spec(spec))
        spec.loader.exec_module(modules[-1])
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE aquarium_alerts (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            for module in modules:
                module.upgrade()
            for table in ("telegram_links", "telegram_messages"):
                expected = {c.name: c.nullable for c in Base.metadata.tables[table].columns}
                assert {c["name"]: c["nullable"] for c in inspect(connection).get_columns(table)} == expected
            for module in reversed(modules):
                module.downgrade()
    engine.dispose()


@pytest.mark.parametrize("ago, told", [(0.6, True), (2, False)])
def test_probe_jump_names_its_numbers_and_is_forgotten_after_an_hour(store, ago, told):
    client, sessions = store
    fill(sessions, lambda h: 7.6 if h > ago else 7.0)
    data = insights(client)
    assert data["alert_id"] is None and not data["metrics"]["ph"]["outside"]
    if told:
        assert (data["level"], data["focus"]) == ("watch", "ph")
        assert data["headline"] == "pH vừa nhảy từ 7,60 xuống 7,00, nên xem lại đầu dò"
    else:
        assert data["level"] == "ok" and data["metrics"]["ph"]["issues"] == []
