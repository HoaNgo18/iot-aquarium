from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.domain.alert_rules import AlertDecision
from app.main import create_app
from app.models import Alert, Device, PushKey, PushJob, PushSubscription, Tank, User
from app.repositories.alerts import apply_decision
from app.security import SESSION_COOKIE, issue_session
from app.services.push import deliver_one, signing_key

PUSH = "/api/v1/push/"
SUB = {"endpoint": "https://web.push.apple.com/abc-123",
       "keys": {"p256dh": "B" + "a" * 86, "auth": "a" * 22}}


@pytest.fixture
def store():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(engine, "connect", lambda conn, _: conn.execute("pragma foreign_keys=on"))
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    with sessions.begin() as db:
        db.add_all([User(id=n, username=str(n), password_hash="unused", display_name="Test") for n in [1, 2]])
        db.add(Device(id="tank-a"))
        db.add(PushKey(id=1, public_key="public", private_key="private"))
        db.flush()
        db.add(Tank(owner_id=1, device_id="tank-a", name="Bể A"))
    app = create_app(start_background_services=False)

    def connection():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = connection
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, issue_session(1, 0))
        yield client, sessions
    engine.dispose()


def incident(db, active=True):
    apply_decision(db, "tank-a", AlertDecision("temperature", active, "warning", "Nhiệt độ cao"),
                   datetime.now(timezone.utc))


def test_registration_and_privacy(store):
    client, sessions = store
    assert client.post(PUSH + "status").json() == {"enabled": False, "public_key": "public"}
    for endpoint in ["https://localhost/test", "http://web.push.apple.com/p", "https://web.push.apple.com@bad.test/x"]:
        assert client.post(PUSH + "subscribe", json=dict(SUB, endpoint=endpoint)).status_code == 422
    for provider in ["https://fcm.googleapis.com/fcm/send/Y:xyz-1", "https://updates.push.services.mozilla.com/wpush/v2/abc"]:
        client.cookies.delete("aquasense_push")
        assert client.post(PUSH + "subscribe", json=dict(SUB, endpoint=provider)).status_code == 204
    client.cookies.delete("aquasense_push")
    for _ in range(2):
        assert client.post(PUSH + "subscribe", json=SUB).status_code == 204
    assert client.post(PUSH + "status", json=SUB).json()["enabled"]
    with patch("app.api.push.send_push", return_value=201) as send:
        assert client.post(PUSH + "test", json=SUB).status_code == 204
        assert client.post(PUSH + "test", json=SUB).status_code == 429
        send.assert_called_once()
    client.cookies.delete("aquasense_push")
    client.cookies.set(SESSION_COOKIE, issue_session(2, 0))
    assert not client.post(PUSH + "status", json=SUB).json()["enabled"]
    assert client.post(PUSH + "test", json=SUB).status_code == 404
    assert client.post(PUSH + "subscribe", json=SUB).status_code == 409
    assert client.post(PUSH + "unsubscribe", json=SUB).status_code == 204
    with sessions() as db:
        assert len(db.scalars(select(PushSubscription)).all()) == 3
    client.cookies.clear()
    assert client.post(PUSH + "subscribe", json=SUB).status_code == 401


def test_only_new_committed_incidents_for_owner(store):
    client, sessions = store
    assert client.post(PUSH + "subscribe", json=SUB).status_code == 204
    with sessions() as db:
        incident(db)
        db.rollback()
    assert not deliver_one(sessions)
    with sessions.begin() as db:
        db.add(PushSubscription(owner_id=2, endpoint="other", **SUB["keys"]))
        incident(db)
        incident(db)
    with patch("app.services.push.send_push", return_value=201) as send:
        assert deliver_one(sessions)
        assert not deliver_one(sessions)
        send.assert_called_once()
        assert send.call_args.args[0] == SUB
        assert send.call_args.args[2]["device"] == "tank-a"
        assert send.call_args.args[2]["alert"] == 1


@pytest.mark.parametrize("stop", ["resolved", "ack", "unsubscribed", "unpaired"])
def test_cancel_before_dispatch(store, stop):
    client, sessions = store
    client.post(PUSH + "subscribe", json=SUB)
    with sessions.begin() as db:
        incident(db)
        if stop == "resolved":
            incident(db, False)
        if stop == "ack":
            db.scalar(select(Alert)).acknowledged_at = datetime.now(timezone.utc)
        if stop == "unpaired":
            db.delete(db.scalar(select(Tank)))
    if stop == "unsubscribed":
        client.post(PUSH + "unsubscribe", json=SUB)
    with patch("app.services.push.send_push") as send:
        deliver_one(sessions)
        send.assert_not_called()
    with sessions() as db:
        assert not db.scalar(select(PushJob))


def test_transient_error_and_expired_browser(store):
    client, sessions = store
    client.post(PUSH + "subscribe", json=SUB)
    with sessions.begin() as db:
        incident(db)
    with patch("app.services.push.send_push", side_effect=[503, 410]):
        assert deliver_one(sessions)
        assert not deliver_one(sessions)
        with sessions.begin() as db:
            db.scalar(select(PushJob)).due_at = datetime.now(timezone.utc) - timedelta(seconds=2)
        assert deliver_one(sessions)
    assert not client.post(PUSH + "status", json=SUB).json()["enabled"]


def test_overview_keeps_older_open_incidents(store):
    client, sessions = store
    now = datetime.now(timezone.utc)
    with sessions.begin() as db:
        incident(db)
        db.add_all(Alert(device_id="tank-a", alert_type="ph", severity="warning", message="pH",
                         started_at=now, ended_at=now) for _ in range(50))
    tank = client.get("/api/v1/tanks").json()[0]
    assert tank["open_alerts"] == 1
    assert [row["id"] for row in tank["active_alerts"]] == [1]


def test_vapid_format_and_encryption_without_network(store):
    pytest.importorskip("pywebpush")
    from base64 import urlsafe_b64encode
    from secrets import token_bytes
    from app.services.push import send_push
    _, sessions = store
    with sessions.begin() as db:
        db.delete(db.get(PushKey, 1))
    with sessions() as db:
        key = signing_key(db)
        assert len(key.public_key) == 87
        assert signing_key(db).private_key == key.private_key
        recipient = dict(SUB, keys={"p256dh": key.public_key, "auth": urlsafe_b64encode(token_bytes(16)).decode().rstrip("=")})
        from requests import Response
        response = Response()
        response.status_code = 201
        with patch("requests.sessions.Session.send", return_value=response) as send:
            assert send_push(recipient, key.private_key, {"body": "Hello"}) == 201
            request = send.call_args.args[0]
            assert request.headers["Authorization"].lower().startswith("vapid ")
            assert b"Hello" not in request.body


def test_logout_revokes_browser_and_queued_alert(store):
    client, sessions = store
    client.post(PUSH + "subscribe", json=SUB)
    with sessions.begin() as db:
        incident(db)
    assert client.post("/api/v1/auth/logout").status_code == 204
    with sessions() as db:
        assert db.scalar(select(PushSubscription)) is None
        assert db.scalar(select(PushJob)) is None


def test_switching_user_does_not_keep_the_previous_subscription(store):
    client, sessions = store
    client.post(PUSH + "subscribe", json=SUB)
    result = client.post("/api/v1/auth/register", json={
        "username": "other", "password": "other-1234", "display_name": "Other"})
    assert result.status_code == 201
    with sessions() as db:
        assert db.scalar(select(PushSubscription)) is None


def test_sender_handles_service_responses_without_real_network():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.services.push import send_push

    class ServiceError(Exception):
        response = SimpleNamespace(status_code=410)

    transport = MagicMock(side_effect=[SimpleNamespace(status_code=201), ServiceError()])
    module = SimpleNamespace(webpush=transport, WebPushException=ServiceError)
    with patch.dict("sys.modules", {"pywebpush": module}):
        assert send_push(SUB, "private", {"alert": 9}) == 201
        assert send_push(SUB, "private", {"alert": 9}) == 410
    kwargs = transport.call_args.kwargs
    assert kwargs["requests_session"].max_redirects == 0
    assert kwargs["ttl"] == 300
    assert kwargs["subscription_info"] == SUB


@pytest.mark.parametrize("alert_type, wait", [("sensor_error_ph", 60), ("temperature", 0)])
def test_sensor_alerts_wait_like_telegram(store, alert_type, wait):
    client, sessions = store
    assert client.post(PUSH + "subscribe", json=SUB).status_code == 204
    before = datetime.now(timezone.utc)
    with sessions.begin() as db:
        apply_decision(db, "tank-a", AlertDecision(alert_type, True, "critical", "x"), before)
    with sessions() as db:
        due = db.scalar(select(PushJob.due_at)).replace(tzinfo=timezone.utc)
    assert timedelta(seconds=wait) <= due - before < timedelta(seconds=wait + 10)
