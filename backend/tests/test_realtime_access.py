"""An open socket stops as soon as the session or the ownership is gone."""
import asyncio
import time

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import auth as auth_api
from app.database import Base, get_db
from app.main import create_app
from app.security import SESSION_COOKIE, issue_session, pairing_code


@pytest.fixture
def store():
    auth_api._FAILURES.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    app = create_app(start_background_services=False)
    app.state.session_factory = sessions

    def connection():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = connection
    with TestClient(app) as client:
        client.post("/api/v1/auth/register",
                    json={"username": "hoa", "display_name": "Hoa", "password": "matkhau-123"})
        tank = client.post("/api/v1/tanks", json={"name": "A", "device_id": "tank-a",
                                                  "pairing_code": pairing_code("tank-a")}).json()
        yield app, client, tank
    engine.dispose()


def close_code_after(store, revoke):
    app, client, tank = store
    with client.websocket_connect("/ws?device_id=tank-a") as socket:
        socket.receive_json()
        socket.send_text("ping")
        assert socket.receive_json() == {"type": "pong"}
        revoke(client, tank)
        socket.send_text("ping")
        message = socket.receive()
        assert app.state.realtime_hub._connections == {}
    assert message["type"] == "websocket.close"
    return message["code"]


def test_logout_closes_the_socket_as_expired(store):
    assert close_code_after(store, lambda client, _: client.post("/api/v1/auth/logout")) == 4401


def change_password(http):
    reply = http.post("/api/v1/auth/password",
                      json={"current_password": "matkhau-123", "new_password": "matkhau-456"})
    assert reply.status_code < 300, reply.text


def test_password_change_on_another_device_closes_as_expired(store):
    app, client, _ = store
    user_id = client.get("/api/v1/auth/me").json()["id"]
    elsewhere = TestClient(app, cookies={SESSION_COOKIE: issue_session(user_id, 0, now=time.time() - 100)})
    assert close_code_after(store, lambda *_: change_password(elsewhere)) == 4401


def test_password_change_in_this_browser_only_reconnects(store):
    # The browser already holds the new cookie; 4401 would log it out.
    assert close_code_after(store, lambda client, _: change_password(client)) == 1012


def test_unpaired_tank_closes_with_its_own_code(store):
    code = close_code_after(store, lambda client, tank: client.delete(f"/api/v1/tanks/{tank['id']}"))
    assert code == 4404


@pytest.mark.parametrize("logged_in, expected", [(True, 4404), (False, 4401)])
def test_refused_at_connect(store, logged_in, expected):
    app, client, _ = store
    visitor = client if logged_in else TestClient(app)
    with pytest.raises(WebSocketDisconnect) as refused:
        with visitor.websocket_connect("/ws?device_id=someone-else"):
            pass
    assert refused.value.code == expected


def test_hub_forgets_the_socket_after_any_error(store):
    app, client, _ = store
    from app.api.realtime import websocket_endpoint

    class Broken:
        cookies = client.cookies

        def __init__(self):
            self.app = app

        async def accept(self):
            pass

        async def send_json(self, event):
            pass

        async def receive_text(self):
            raise RuntimeError("connection reset")

    with pytest.raises(RuntimeError):
        asyncio.run(websocket_endpoint(Broken(), "tank-a"))
    assert app.state.realtime_hub._connections == {}
