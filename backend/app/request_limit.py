"""Giới hạn số request HTTP chạy cùng lúc để không nghẽn pool kết nối CSDL.

`get_db` lấy kết nối trong một luồng rồi trả luồng lại. Khi quá nhiều request cùng chạy, mọi luồng
đều đứng chờ kết nối, còn request đang giữ kết nối lại không có luồng để chạy tiếp và trả kết nối.
Pool có 5 + 10 kết nối; phần ngoài 12 để cho các việc chạy nền và WebSocket.
"""
import asyncio

MAX_REQUESTS = 12


class RequestLimit:
    def __init__(self, app, limit: int = MAX_REQUESTS):
        self.app, self.limit = app, limit
        self._slots: asyncio.Semaphore | None = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if self._slots is None:  # Created inside the running event loop.
            self._slots = asyncio.Semaphore(self.limit)
        async with self._slots:  # Released on errors and cancellation too.
            await self.app(scope, receive, send)
