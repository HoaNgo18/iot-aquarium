import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.deps import owns_device, user_from_token
from app.database import SessionLocal
from app.security import SESSION_COOKIE


router = APIRouter()


def _authorized(websocket: WebSocket, device_id: str | None) -> bool:
    if not device_id:
        return False
    session_factory = getattr(websocket.app.state, "session_factory", SessionLocal)
    with session_factory() as db:
        user = user_from_token(db, websocket.cookies.get(SESSION_COOKIE))
        return user is not None and owns_device(db, user, device_id)


def _refusal_code(websocket: WebSocket) -> int:
    """4401 makes the web client log out, so keep it for a session that is really over."""
    session_factory = getattr(websocket.app.state, "session_factory", SessionLocal)
    with session_factory() as db:
        return 4401 if user_from_token(db, websocket.cookies.get(SESSION_COOKIE)) is None else 4404


async def _refused(websocket: WebSocket, device_id: str | None) -> int | None:
    # In a thread: waiting for a DB connection must not stop the event loop.
    if await asyncio.to_thread(_authorized, websocket, device_id):
        return None
    return await asyncio.to_thread(_refusal_code, websocket)


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, device_id: str | None = None) -> None:
    if (code := await _refused(websocket, device_id)) is not None:
        await websocket.close(code=code)
        return
    hub = websocket.app.state.realtime_hub
    try:
        await hub.connect(websocket, device_id)
        while True:
            message = await websocket.receive_text()
            if message == 'ping':
                # Logout, password change or unpairing may have happened since connecting.
                if (code := hub.ended_code(websocket) or await _refused(websocket, device_id)) is not None:
                    hub.disconnect(websocket)
                    await websocket.close(code=code)
                    return
                await websocket.send_json({'type': 'pong'})
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(websocket)
