"""Queue once in the incident transaction. Never send from the MQTT thread."""
import asyncio
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
import json
import logging

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.incidents import notify_delay_seconds
from app.models import Alert, PushJob, PushKey, PushSubscription, Tank


BROWSER_COOKIE = "aquasense_push"


def remove_browser(db: Session, token: str | None, keep_owner: int | None = None):
    if not token:
        return
    statement = delete(PushSubscription).where(PushSubscription.browser_token == token)
    if keep_owner is not None:
        statement = statement.where(PushSubscription.owner_id != keep_owner)
    db.execute(statement)


def signing_key(db: Session) -> PushKey:
    key = db.get(PushKey, 1)
    if key:
        return key
    try:
        from cryptography.hazmat.primitives import serialization as fmt
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError as exc:
        raise RuntimeError("Web Push dependencies missing") from exc

    private = ec.generate_private_key(ec.SECP256R1())
    public_bytes = private.public_key().public_bytes(fmt.Encoding.X962, fmt.PublicFormat.UncompressedPoint)
    private_bytes = private.private_bytes(fmt.Encoding.DER, fmt.PrivateFormat.PKCS8, fmt.NoEncryption())
    key = PushKey(id=1, public_key=urlsafe_b64encode(public_bytes).decode().rstrip("="),
                  private_key=urlsafe_b64encode(private_bytes).decode().rstrip("="))
    db.add(key)
    try:
        db.commit()
    except IntegrityError:  # A concurrent first visit may already have created it.
        db.rollback()
        return db.get_one(PushKey, 1)
    return key


def enqueue_incident(db: Session, alert: Alert):
    db.flush()
    # Same wait as Telegram, so a short drop or a loose probe does not flood the phone.
    delay = notify_delay_seconds(alert.alert_type, get_settings().notify_offline_delay_seconds)
    recipients = db.execute(
        select(PushSubscription.id, Tank.id)
        .join(Tank, Tank.owner_id == PushSubscription.owner_id)
        .where(Tank.device_id == alert.device_id)
    )
    for sub_id, tank_id in recipients:
        db.add(PushJob(subscription_id=sub_id, tank_id=tank_id, alert_id=alert.id,
                       due_at=datetime.now(timezone.utc) + timedelta(seconds=delay)))


def send_push(subscription: dict, private_key: str, payload: dict) -> int:
    try:
        from pywebpush import webpush, WebPushException
        try:
            from requests import Session as HttpSession
            with HttpSession() as http:
                http.max_redirects = 0
                response = webpush(
                    subscription_info=subscription, data=json.dumps(payload, ensure_ascii=False),
                    vapid_private_key=private_key, vapid_claims={"sub": get_settings().push_contact},
                    timeout=6, ttl=300, headers={"Urgency": "high"}, requests_session=http,
                )
                return response.status_code
        except WebPushException as exc:
            return getattr(exc.response, "status_code", None) or 503
    except Exception:
        # Exceptions from HTTP clients can include the subscription capability URL.
        logging.warning("Web Push delivery failed")
        return 503


def info(sub: PushSubscription) -> dict:
    return {"endpoint": sub.endpoint, "keys": {"auth": sub.auth, "p256dh": sub.p256dh}}


def deliver_one(sessions) -> bool:
    now = datetime.now(timezone.utc)
    with sessions() as db:
        job = db.scalar(select(PushJob).where(PushJob.due_at <= now)
                        .order_by(PushJob.due_at).limit(1).with_for_update(skip_locked=True))
        if not job:
            return False
        ids = (job.subscription_id, job.alert_id)
        sub = db.get(PushSubscription, job.subscription_id)
        tank = db.get(Tank, job.tank_id)
        alert = db.get(Alert, job.alert_id)
        key = db.get(PushKey, 1)
        if (not sub or not tank or not alert or not key or sub.owner_id != tank.owner_id
                or tank.device_id != alert.device_id or alert.ended_at or alert.acknowledged_at
                or job.attempts >= 4):
            db.delete(job)
            db.commit()
            return True
        payload = {"title": f"AquaSense · {tank.name}", "body": alert.message,
                   "device": tank.device_id, "alert": alert.id}
        subscription, private = info(sub), key.private_key
        job.attempts += 1
        job.due_at = now + timedelta(seconds=60)  # lease, recover on crash
        db.commit()

    status = send_push(subscription, private, payload)
    with sessions() as db:
        job = db.get(PushJob, ids)
        if not job:
            return True
        if status in (404, 410):
            sub = db.get(PushSubscription, ids[0])
            if sub and info(sub) == subscription:
                db.delete(sub)
        if (status in (408, 429) or status >= 500) and job.attempts < 4:
            job.due_at = datetime.now(timezone.utc) + timedelta(seconds=10 * 3 ** (job.attempts - 1))
        else:
            if status >= 300:
                logging.warning("Web Push stopped after %s attempt(s), HTTP %s", job.attempts, status)
            db.delete(job)
        db.commit()
    return True


async def dispatch(sessions):
    while True:
        try:
            if await asyncio.to_thread(deliver_one, sessions):
                continue
        except Exception:
            logging.warning("Cannot process Web Push queue")
        await asyncio.sleep(3)
