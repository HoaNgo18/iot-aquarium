"""At most 12 HTTP requests may run at once, so the DB pool (5 + 10) cannot deadlock."""
import asyncio

import httpx2

from app.main import create_app


def build():
    app = create_app(start_background_services=False)
    state = {"running": 0, "peak": 0}

    @app.get("/probe")
    async def probe(fail: bool = False):
        state["running"] += 1
        state["peak"] = max(state["peak"], state["running"])
        try:
            await asyncio.sleep(0.01)
            if fail:
                raise RuntimeError("boom")
            return {}
        finally:
            state["running"] -= 1

    return app, state


def client(app):
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app, raise_app_exceptions=False), base_url="http://test")


def run(scenario):
    asyncio.run(asyncio.wait_for(scenario, 5))


def test_no_more_than_twelve_requests_run_at_once():
    app, state = build()

    async def scenario():
        async with client(app) as http:
            replies = await asyncio.gather(*(http.get("/probe") for _ in range(60)))
        assert {reply.status_code for reply in replies} == {200}

    run(scenario())
    assert state["peak"] == 12


def test_failed_and_cancelled_requests_give_their_slot_back():
    app, state = build()

    async def scenario():
        async with client(app) as http:
            failed = await asyncio.gather(*(http.get("/probe?fail=true") for _ in range(30)))
            assert {reply.status_code for reply in failed} == {500}
            waiting = [asyncio.create_task(http.get("/probe")) for _ in range(30)]
            await asyncio.sleep(0.005)
            for task in waiting:  # The client went away while running or still waiting.
                task.cancel()
            await asyncio.gather(*waiting, return_exceptions=True)
            state["peak"] = 0
            replies = await asyncio.gather(*(http.get("/probe") for _ in range(24)))
            assert {reply.status_code for reply in replies} == {200}

    run(scenario())
    assert state["peak"] == 12


def test_websocket_and_lifespan_are_not_limited():
    from app.request_limit import RequestLimit
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    async def scenario():
        limit = RequestLimit(inner, limit=0)
        for kind in ("websocket", "lifespan"):
            await limit({"type": kind}, None, None)

    run(scenario())
    assert seen == ["websocket", "lifespan"]
