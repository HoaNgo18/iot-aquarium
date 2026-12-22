from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.config import get_settings
from app.database import get_db
from app.models import TelegramLink, User
from app.schemas import UTCResponse
from app.services import telegram
from app.services.sensor_errors import utc


router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"])


class TelegramStatus(BaseModel):
    enabled: bool
    linked: bool
    blocked: bool
    notify_forecast: bool
    notify_recovery: bool


class TelegramOptions(BaseModel):
    notify_forecast: bool
    notify_recovery: bool


class LinkResponse(UTCResponse):
    url: str
    expires_at: datetime


def _status(link: TelegramLink | None) -> TelegramStatus:
    settings = get_settings()
    return TelegramStatus(
        enabled=bool(settings.telegram_bot_token and settings.telegram_bot_username),
        linked=link is not None and link.chat_id is not None, blocked=link is not None and link.blocked,
        notify_forecast=link is None or link.notify_forecast, notify_recovery=link is None or link.notify_recovery)


def _linked(db: Session, user: User) -> TelegramLink:
    link = db.get(TelegramLink, user.id)
    if link is None or link.chat_id is None:
        raise HTTPException(404, "Tài khoản chưa kết nối Telegram")
    return link


@router.get("", response_model=TelegramStatus)
def read_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _status(db.get(TelegramLink, user.id))


@router.post("/link", response_model=LinkResponse)
def create_link(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not _status(None).enabled:
        raise HTTPException(503, "Thông báo Telegram chưa được bật trên máy chủ")
    link = db.get(TelegramLink, user.id)
    if link is None:
        link = TelegramLink(user_id=user.id)
        db.add(link)
    link.link_code = token_urlsafe(24)
    link.link_code_expires_at = datetime.now(timezone.utc) + timedelta(minutes=telegram.LINK_MINUTES)
    db.commit()
    return LinkResponse(url=f"https://t.me/{get_settings().telegram_bot_username.lstrip('@')}?start={link.link_code}",
                        expires_at=link.link_code_expires_at)


@router.put("", response_model=TelegramStatus)
def update_options(body: TelegramOptions, user: User = Depends(current_user), db: Session = Depends(get_db)):
    link = _linked(db, user)
    link.notify_forecast, link.notify_recovery = body.notify_forecast, body.notify_recovery
    db.commit()
    return _status(link)


@router.delete("", status_code=204)
def unlink(user: User = Depends(current_user), db: Session = Depends(get_db)):
    link = db.get(TelegramLink, user.id)
    if link is not None:
        db.delete(link)
        db.commit()


@router.post("/test", status_code=204)
def send_test(user: User = Depends(current_user), db: Session = Depends(get_db)):
    link, now = _linked(db, user), datetime.now(timezone.utc)
    if link.last_test_at and now - utc(link.last_test_at) < timedelta(seconds=30):
        raise HTTPException(429, "Chờ 30 giây rồi gửi thử lại")
    link.last_test_at = now
    chat_id, text = link.chat_id, "Tin thử từ AquaSense.\n\n" + telegram.status_text(db, user.id)
    db.commit()
    reply = telegram.send_message(chat_id, text)
    if reply.status == 403:
        link.blocked = True
        db.commit()
    if reply.status != 200:
        raise HTTPException(502, "Chưa gửi được tin. Mở bot trong Telegram, bấm Bắt đầu rồi thử lại")
