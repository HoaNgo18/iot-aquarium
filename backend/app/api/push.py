"""Authenticated browser subscriptions. No endpoints in URLs, logs or responses."""
from datetime import datetime, timedelta, timezone
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.config import get_settings
from app.database import get_db
from app.models import PushSubscription, User
from app.services.push import BROWSER_COOKIE, info, remove_browser, send_push, signing_key

router = APIRouter(prefix="/api/v1/push", tags=["push"])

# Only push provider endpoints, never arbitrary URLs supplied by a client.
PROVIDER = re.compile(
    r"https://(?:fcm\.googleapis\.com/(?:fcm/send|wp)/"
    r"|(?:[a-z0-9-]+\.)?push\.apple\.com/"
    r"|updates\.push\.services\.mozilla\.com/wpush/"
    r"|(?:[a-z0-9-]+\.)?notify\.windows\.com/)"
    r"[a-zA-Z0-9_~.:/?=&%+\-]+"
)


class Browser(BaseModel):
    endpoint: str = Field(max_length=2048)

    @field_validator("endpoint")
    @classmethod
    def provider(cls, value: str) -> str:
        if not PROVIDER.fullmatch(value):
            raise ValueError("Địa chỉ nhận thông báo chưa được hỗ trợ.")
        return value


class Keys(BaseModel):
    p256dh: str = Field(pattern=r"^B[A-Za-z0-9_-]{86}$")
    auth: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")


class Subscription(Browser):
    keys: Keys


def owned(db: Session, user: User, body: Browser):
    return db.scalar(select(PushSubscription).where(
        PushSubscription.owner_id == user.id, PushSubscription.endpoint == body.endpoint))


def public_key(db: Session):
    try:
        return signing_key(db).public_key
    except RuntimeError as exc:
        raise HTTPException(503, "Máy chủ chưa sẵn sàng gửi thông báo.") from exc


@router.post("/status")
def status(body: Browser | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"public_key": public_key(db), "enabled": bool(body and owned(db, user, body))}


@router.post("/subscribe", status_code=204)
def subscribe(body: Subscription, request: Request, response: Response,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    public_key(db)
    sub = owned(db, user, body)
    previous = request.cookies.get(BROWSER_COOKIE)
    if previous and (not sub or previous != sub.browser_token):
        remove_browser(db, previous)
    if not sub:
        count = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.owner_id == user.id))
        if count >= 12:
            raise HTTPException(409, "Đã đạt giới hạn 12 thiết bị. Hãy tắt thông báo trên thiết bị cũ.")
        sub = PushSubscription(owner_id=user.id, endpoint=body.endpoint)
        db.add(sub)
    sub.p256dh, sub.auth = body.keys.p256dh, body.keys.auth
    try:
        db.commit()
        response.set_cookie(BROWSER_COOKIE, sub.browser_token, path="/api/v1", httponly=True,
                            secure=get_settings().cookie_secure, samesite="lax", max_age=31536000)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Hãy tắt thông báo trên tài khoản cũ trước khi bật lại.") from None


@router.post("/unsubscribe", status_code=204)
def unsubscribe(body: Browser, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = owned(db, user, body)
    if sub:
        db.delete(sub)
        db.commit()


@router.post("/test", status_code=204)
def test_delivery(body: Browser, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = owned(db, user, body)
    if not sub:
        raise HTTPException(404, "Hãy bật thông báo trên thiết bị này trước.")
    now = datetime.now(timezone.utc)
    subscription, private = info(sub), signing_key(db).private_key
    last = PushSubscription.last_test_at
    result = db.execute(update(PushSubscription).where(
        PushSubscription.id == sub.id, last.is_(None) | (last < now - timedelta(seconds=15))
    ).values(last_test_at=now).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise HTTPException(429, "Chờ 15 giây trước khi gửi thử lại.")
    db.commit()
    code = send_push(subscription, private, {
        "title": "AquaSense", "body": "Thông báo thử đã đến. Bạn sẽ nhận tin khi bể có sự cố mới.",
    })
    if code in (404, 410):
        db.delete(sub)
        db.commit()
        raise HTTPException(410, "Đăng ký đã hết hạn. Hãy bật lại thông báo.")
    if not 200 <= code < 300:
        raise HTTPException(502, "Chưa gửi được thông báo thử. Vui lòng thử lại sau.")
