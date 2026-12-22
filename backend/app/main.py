from contextlib import asynccontextmanager
import logging
import asyncio
from contextlib import suppress

from fastapi import FastAPI

from app.api.router import api_router
from app.config import get_settings
from app.mqtt_consumer import MqttConsumer
from app.realtime import RealtimeHub
from app.request_limit import RequestLimit
from app.database import SessionLocal
from app.services import telegram
from app.services.backfill import BackfillState, check_backfills
from app.services.insights import check_forecasts
from app.services.push import dispatch
from app.services.sensor_errors import check_sensor_timeouts


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def create_app(start_background_services: bool = True) -> FastAPI:
    settings = get_settings()
    realtime_hub = RealtimeHub()
    consumer = MqttConsumer(settings, realtime_hub.publish_from_thread)

    async def monitor_sensors():
        while True:
            await asyncio.sleep(5)
            try:
                devices = await asyncio.to_thread(check_sensor_timeouts, SessionLocal)
                for device_id in devices:
                    await realtime_hub.broadcast({"type": "alerts", "device_id": device_id, "data": []})
            except Exception:
                logging.exception("Không thể kiểm tra thời gian mất dữ liệu cảm biến")

    async def forecast_limits():
        while True:
            await asyncio.sleep(300)
            try:
                for device_id in await asyncio.to_thread(check_forecasts, SessionLocal):
                    await realtime_hub.broadcast({"type": "alerts", "device_id": device_id, "data": []})
            except Exception:
                logging.exception("Không thể chạy dự báo chạm ngưỡng")

    async def replay_outages():
        state = BackfillState()
        while True:
            await asyncio.sleep(30)
            try:
                for device_id in await asyncio.to_thread(check_backfills, SessionLocal, state):
                    await realtime_hub.broadcast({"type": "alerts", "device_id": device_id, "data": []})
            except Exception:
                logging.exception("Không thể phân tích số đo gửi bù")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        realtime_hub.bind_running_loop()
        if start_background_services:
            consumer.start()
        jobs = []
        if start_background_services:
            jobs = [dispatch(SessionLocal), monitor_sensors(), forecast_limits(), replay_outages()]
            if settings.telegram_bot_token:
                jobs += [telegram.dispatch(SessionLocal), telegram.listen(SessionLocal)]
        tasks = [asyncio.create_task(job) for job in jobs]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task
            if start_background_services:
                consumer.stop()
            realtime_hub.unbind_loop()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )
    application.state.mqtt_consumer = consumer
    application.state.realtime_hub = realtime_hub
    application.add_middleware(RequestLimit)
    application.include_router(api_router)
    return application


app = create_app()
