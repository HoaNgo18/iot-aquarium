"""Telegram delivery: an outbox written with the alert, a sender loop, and a long-polling listener.

Run one backend process only. Telegram rejects two processes polling the same bot (HTTP 409).
"""
import asyncio
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
from statistics import median

from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.advice import NAMES, amount, decimal, duration
from app.domain.incidents import EARLY, category, excursion, metric_for, notify_delay_seconds, water_metric
from app.domain.sensor_health import SENSOR_LABELS
from app.models import Alert, Tank, TelegramLink, TelegramMessage, Telemetry
from app.services.device_settings import effective_settings
from app.services.insights import build_insights, explain_incident
from app.services.sensor_errors import OFFLINE_SENSOR_MESSAGE, utc
from app.services.sudden_change import SUDDEN, cause_of

VN = timezone(timedelta(hours=7))
POLL_SECONDS = 5  # Short enough for a clean shutdown
MAX_ATTEMPTS = 5
NETWORK_RETRY_HOURS = 24
LINK_MINUTES = 10

WORSE_STEP = {"temperature": 2.0, "ph": 0.5, "clarity": 15.0}  # Further from the limit than last told
WORSE_GAP = timedelta(minutes=10)
WORSE_CHECK_SECONDS = 30
TOGETHER = timedelta(minutes=10)
RED, YELLOW, GREEN, WHITE = "🔴", "🟡", "🟢", "⚪"  # Past a limit, look soon, fine again, not known


@dataclass(frozen=True)
class Reply:
    status: int  # HTTP status, 0 when the network failed
    result: object = None
    retry_after: int = 0


def call(method: str, payload: dict, timeout: float = 10) -> Reply:
    # Never log the request or the exception: the URL contains the bot token.
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{get_settings().telegram_bot_token}/{method}",
        json.dumps(payload).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return Reply(response.status, json.load(response).get("result"))
    except urllib.error.HTTPError as error:
        try:
            retry = int(json.load(error).get("parameters", {}).get("retry_after", 0))
        except (ValueError, AttributeError):
            retry = 0
        return Reply(error.code, retry_after=retry)
    except Exception:
        return Reply(0)


def send_message(chat_id: int, text: str, url: str | None = None) -> Reply:
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if url:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": "Xem chi tiết", "url": url}]]}
    return call("sendMessage", payload)


@event.listens_for(Session, "after_flush")
def queue_alert_changes(session, _context):
    """Catch every way an alert opens or closes, inside the same transaction."""
    if not get_settings().telegram_bot_token:
        return
    for alert in [row for row in session.new if isinstance(row, Alert)]:
        _queue(session, alert, "opened")
    for alert in [row for row in session.dirty if isinstance(row, Alert)]:
        if alert.ended_at is not None and inspect(alert).attrs.ended_at.history.has_changes():
            _queue(session, alert, "closed")


def _queue(session, alert, kind):
    now = datetime.now(timezone.utc)
    connection = session.connection()
    users = connection.execute(select(TelegramLink.user_id).join(Tank, Tank.owner_id == TelegramLink.user_id).where(
        Tank.device_id == alert.device_id, TelegramLink.chat_id.is_not(None), TelegramLink.blocked.is_(False))).scalars().all()
    delay = (notify_delay_seconds(alert.alert_type, get_settings().notify_offline_delay_seconds)
             if kind == "opened" else 0)
    for user_id in users:
        exists = connection.scalar(select(TelegramMessage.alert_id).where(
            TelegramMessage.alert_id == alert.id, TelegramMessage.user_id == user_id, TelegramMessage.kind == kind))
        if exists is None:
            connection.execute(TelegramMessage.__table__.insert().values(
                alert_id=alert.id, user_id=user_id, kind=kind, status="pending", attempts=0,
                created_at=now, due_at=now + timedelta(seconds=delay)))


def _start(session: Session, alert: Alert) -> tuple[float | None, float | None, float | None]:
    """First reading and limits of an alert. Alerts older than migration 0010 did not store them."""
    if alert.value_at_start is not None and (alert.threshold_low is not None or alert.threshold_high is not None):
        return alert.value_at_start, alert.threshold_low, alert.threshold_high
    settings, _ = effective_settings(session, alert.device_id)
    low, high = {"temperature": (settings.temperature_min_c, settings.temperature_max_c),
                 "ph": (settings.ph_min, settings.ph_max), "clarity": (settings.cloudy_below_pct, None)}[alert.alert_type]
    column = getattr(Telemetry, metric_for(alert.alert_type))
    first = session.scalar(select(column).where(
        Telemetry.device_id == alert.device_id, Telemetry.measured_at >= alert.started_at,
        column.is_not(None)).order_by(Telemetry.measured_at, Telemetry.id).limit(1))
    return first, low, high


def queue_worse(sessions) -> None:
    """An alert is told once when it opens, so tell again when the water moves much further away."""
    now = datetime.now(timezone.utc)
    with sessions.begin() as db:
        rows = db.execute(select(Alert, TelegramLink).join(Tank, Tank.device_id == Alert.device_id).join(
            TelegramLink, TelegramLink.user_id == Tank.owner_id).where(
            Alert.ended_at.is_(None), Alert.alert_type.in_(WORSE_STEP),
            TelegramLink.chat_id.is_not(None), TelegramLink.blocked.is_(False))).all()
        for alert, link in rows:
            opened = db.get(TelegramMessage, (alert.id, link.user_id, "opened"))
            if opened is not None and opened.status == "pending":
                continue
            worse = db.get(TelegramMessage, (alert.id, link.user_id, "worse"))
            if worse is not None and (worse.status == "pending" or now - utc(worse.sent_at or worse.created_at) < WORSE_GAP):
                continue
            # The middle of three readings, so that one bad sample never sends a message.
            column = getattr(Telemetry, metric_for(alert.alert_type))
            latest = list(db.scalars(select(column).where(
                Telemetry.device_id == alert.device_id, Telemetry.measured_at >= now - timedelta(minutes=5),
                column.is_not(None)).order_by(Telemetry.measured_at.desc(), Telemetry.id.desc()).limit(3)))
            if len(latest) < 3:
                continue
            value = median(latest)
            first, *limits = _start(db, alert)
            told = worse.value if worse is not None and worse.status == "sent" else first
            if excursion(value, *limits) - excursion(told, *limits) < WORSE_STEP[alert.alert_type]:
                continue
            if worse is None:
                worse = TelegramMessage(alert_id=alert.id, user_id=link.user_id, kind="worse")
                db.add(worse)
            worse.status, worse.attempts, worse.value = "pending", 0, value
            worse.created_at = worse.due_at = now


def clock(at: datetime) -> str:
    return utc(at).astimezone(VN).strftime("%H:%M %d/%m")


def message_text(dot: str, tank_name: str, title: str, problem: str, cause: str = "", check: str = "") -> str:
    """Every alert reads the same way: what is wrong, why it may be, what to do."""
    steps = [step.strip().rstrip(".") + "." for step in check.split(". ") if step.strip()]
    todo = steps[0] if len(steps) == 1 else "\n".join(f"{i}. {step}" for i, step in enumerate(steps, 1))
    parts = [("Vấn đề", problem), ("Nguyên nhân có thể", cause and cause.rstrip(".") + "."), ("Nên làm", todo)]
    return "\n\n".join([f"{dot} <b>{escape(tank_name)} · {title}</b>", *(f"<b>{name}</b>\n{escape(body)}" for name, body in parts if body)])


def worse_text(tank_name: str, alert: Alert, value: float, start: tuple, advice: list[dict] = ()) -> str:
    metric = alert.alert_type
    first, minimum, maximum = start
    low = minimum is not None and value < minimum
    limit = minimum if low else maximum
    problem = (f"Hiện {amount(metric, value)}, mức {'tối thiểu' if low else 'tối đa'} là {amount(metric, limit)}. "
               f"Lúc bắt đầu, {clock(alert.started_at)}: {amount(metric, first)}.")
    tips = advice[0] if advice else {"cause": "", "check": ""}
    return message_text(RED, tank_name, f"{NAMES[metric]} vẫn đang {'giảm' if low else 'tăng'}", problem, tips["cause"], tips["check"])


def _title(alert: Alert, together: tuple[Alert, ...] = ()) -> str:
    if together:
        return f"{len(together) + 1} chỉ số đổi nhanh cùng lúc"
    metric = water_metric(alert.alert_type)
    name, up = NAMES[metric], alert.threshold_high is not None
    if alert.alert_type.startswith(SUDDEN):
        return f"{name} {'tăng' if (alert.peak_value or 0) > (alert.value_at_start or 0) else 'giảm'} nhanh"
    if alert.alert_type.startswith("forecast_"):
        return f"{name} sắp {'vượt' if up else 'xuống dưới'} ngưỡng"
    if alert.alert_type.startswith(EARLY):
        return f"{name} khác thường lệ"
    if metric == "clarity":
        return "Nước đục"
    value, low, high = alert.value_at_start, alert.threshold_low, alert.threshold_high
    side = "quá thấp" if None not in (value, low) and value < low else "quá cao" if None not in (value, high) and value > high else "ngoài ngưỡng"
    return f"{name} {side}"


def opened_text(tank_name: str, alert: Alert, advice: list[dict], together: tuple[Alert, ...] = ()) -> str:
    kind, since = category(alert.alert_type), f"Từ {clock(alert.started_at)}."
    if kind == "connectivity":
        return message_text(WHITE, tank_name, "Mất kết nối", f"Không nhận được số đo nên chưa biết tình trạng nước. {since}",
                            "Thiết bị mất điện, Wi-Fi yếu hoặc router khởi động lại", "Kiểm tra nguồn điện của thiết bị. Kiểm tra Wi-Fi.")
    if kind == "sensor":
        label = SENSOR_LABELS.get(alert.alert_type.removeprefix("sensor_error_"), "cảm biến")
        return message_text(YELLOW, tank_name, f"Đầu dò {label} không có số đo", f"Đây không phải dấu hiệu nước có vấn đề. {since}",
                            "Dây lỏng, đầu dò bẩn hoặc hỏng", "Cắm chặt lại dây. Lau nhẹ đầu dò.")
    problem = "\n".join(row.message for row in (alert, *together)).removeprefix("Báo sớm: ")
    if alert.alert_type.startswith(SUDDEN) and not together:  # The title already names the metric.
        problem = "Từ " + problem.partition(" từ ")[2]
    if not alert.alert_type.startswith(EARLY):
        problem = f"{problem.rstrip('.')}. {since}"
    tips = advice[0] if advice else {"cause": "", "check": ""}
    if alert.alert_type.startswith(SUDDEN) and tips["cause"].startswith("Nhiều khả năng"):
        tips = {**tips, "cause": f"{tips['cause']}. {tips['evidence']}"}
    dot = YELLOW if alert.alert_type.startswith(EARLY) else RED
    return message_text(dot, tank_name, _title(alert, together), problem, tips["cause"], tips["check"])


def found_later(alert: Alert) -> bool:
    """Over before anyone could know: found in samples the device sent after an outage."""
    return alert.ended_at is not None and alert.detected_at is not None and utc(alert.detected_at) > utc(alert.ended_at)


def past_text(tank_name: str, alert: Alert) -> str:
    start, end = (utc(value).astimezone(VN) for value in (alert.started_at, alert.ended_at))
    until = end.strftime("%H:%M" if start.date() == end.date() else "%H:%M %d/%m")
    return message_text(WHITE, tank_name, "Có sự cố trong lúc mất kết nối",
                        f"{alert.message} Từ {start.strftime('%H:%M %d/%m')} đến {until}, đã kết thúc trước khi có mạng lại.")


def closed_text(tank_name: str, alert: Alert) -> str:
    if alert.alert_type.startswith(SUDDEN):
        return (f"{GREEN} <b>{escape(tank_name)} · Số đo đã về như cũ</b>\n"
                "Nhiều khả năng đầu dò bị chạm hoặc nhấc ra, không phải nước có vấn đề.")
    kind = category(alert.alert_type)
    title = ("Đã kết nối lại" if kind == "connectivity"
             else f"Đầu dò {SENSOR_LABELS.get(alert.alert_type.removeprefix('sensor_error_'), 'cảm biến')} đã đo lại được" if kind == "sensor"
             else f"{NAMES[water_metric(alert.alert_type)]} đã trở lại bình thường")
    lasted = duration((utc(alert.ended_at) - utc(alert.started_at)).total_seconds())
    return f"{GREEN} <b>{escape(tank_name)} · {title}</b>\nKéo dài khoảng {lasted}."


def waiting_together(session: Session, message: TelegramMessage, alert: Alert) -> list[Alert]:
    """Other fast changes in the same tank that are about to be told: one water change is one message."""
    if message.kind != "opened" or not alert.alert_type.startswith(SUDDEN):
        return []
    return list(session.scalars(select(Alert).join(TelegramMessage, TelegramMessage.alert_id == Alert.id).where(
        Alert.device_id == alert.device_id, Alert.id != alert.id, Alert.alert_type.like(f"{SUDDEN}%"),
        Alert.ended_at.is_(None), Alert.acknowledged_at.is_(None), TelegramMessage.user_id == message.user_id,
        TelegramMessage.kind == "opened", TelegramMessage.status == "pending").order_by(Alert.id)))


def status_text(session: Session, user_id: int) -> str:
    tanks = list(session.scalars(select(Tank).where(Tank.owner_id == user_id).order_by(Tank.id)))
    if not tanks:
        return "Bạn chưa có bể nào trong AquaSense."
    dots = {"ok": GREEN, "watch": YELLOW, "act": RED, "unknown": WHITE}
    blocks = []
    for tank in tanks:
        data = build_insights(session, tank)
        metrics = data["metrics"]
        values = [text for text in (
            f"{decimal(metrics['temperature']['current'], 1)} °C" if metrics["temperature"]["current"] is not None else "",
            f"pH {decimal(metrics['ph']['current'], 2)}" if metrics["ph"]["current"] is not None else "",
            f"độ trong {decimal(metrics['clarity']['current'], 0)}%" if metrics["clarity"]["current"] is not None else "") if text]
        blocks.append("\n".join(filter(None, [f"{dots[data['level']]} <b>{escape(tank.name)}</b>", f"{data['headline']}.", " · ".join(values)])))
    return "\n\n".join(blocks)


def _wanted(session: Session, message: TelegramMessage, alert: Alert, link: TelegramLink) -> bool:
    early = alert.alert_type.startswith(EARLY)
    if message.kind == "opened" and found_later(alert):
        return True
    if message.kind == "opened":
        return alert.ended_at is None and alert.acknowledged_at is None and (link.notify_forecast or not early)
    if message.kind == "worse":
        return alert.ended_at is None
    if alert.message == OFFLINE_SENSOR_MESSAGE:
        return False  # Closed because the device went offline, the probe did not recover.
    if alert.alert_type.startswith(SUDDEN):  # Worth telling when it was a probe: nothing to worry about.
        first = session.get(TelegramMessage, (alert.id, message.user_id, "opened"))
        if not link.notify_recovery or first is None or first.status != "sent":
            return False
        began = utc(alert.detected_at or alert.started_at)
        earlier = session.scalar(select(Alert.id).where(
            Alert.device_id == alert.device_id, Alert.id < alert.id, Alert.alert_type.like(f"{SUDDEN}%"),
            Alert.detected_at >= began - TOGETHER).limit(1))
        if earlier is not None:
            return False  # One lifted holder moves every probe, and is told once.
        verdict = cause_of(session, alert, datetime.now(timezone.utc))
        return verdict.sure and verdict.is_probe and verdict.seen.get("returned", False)
    # Only report recovery for incidents the person was told about. An early warning has no recovery.
    told = [session.get(TelegramMessage, (alert.id, message.user_id, kind)) for kind in ("opened", "worse")]
    return link.notify_recovery and not early and any(row is not None and row.status == "sent" for row in told)


def deliver_one(sessions, send=send_message) -> bool:
    now = datetime.now(timezone.utc)
    with sessions() as db:
        message = db.scalar(select(TelegramMessage).where(TelegramMessage.status == "pending", TelegramMessage.due_at <= now)
                            .order_by(TelegramMessage.due_at, TelegramMessage.kind.desc()).limit(1).with_for_update(skip_locked=True))
        if message is None:
            return False
        key = (message.alert_id, message.user_id, message.kind)
        alert, link = db.get(Alert, message.alert_id), db.get(TelegramLink, message.user_id)
        tank = db.scalar(select(Tank).where(Tank.device_id == alert.device_id, Tank.owner_id == message.user_id))
        if tank is None or link is None or link.chat_id is None or link.blocked or not _wanted(db, message, alert, link):
            message.status = "skipped"
            db.commit()
            return True
        together = waiting_together(db, message, alert)
        text = (past_text(tank.name, alert) if message.kind == "opened" and found_later(alert)
                else opened_text(tank.name, alert, explain_incident(db, tank, alert), tuple(together)) if message.kind == "opened"
                else worse_text(tank.name, alert, message.value, _start(db, alert), explain_incident(db, tank, alert)) if message.kind == "worse"
                else closed_text(tank.name, alert))
        url = f"{get_settings().app_public_url.rstrip('/')}/#/incidents/{alert.device_id}/{alert.id}"
        chat_id, others = link.chat_id, [(row.id, link.user_id, "opened") for row in together]
        message.attempts += 1
        message.due_at = now + timedelta(seconds=60)  # Lease: retried if the process dies while sending.
        db.commit()
    reply = send(chat_id, text, url)
    with sessions() as db:
        message = db.get(TelegramMessage, key)
        if message is None:
            return True
        if reply.status == 200:
            for row in filter(None, [message, *(db.get(TelegramMessage, other) for other in others)]):
                row.status, row.sent_at = "sent", datetime.now(timezone.utc)
        elif reply.status == 0:
            # The server itself may be offline, often on the same router as the device. This is not a
            # refused message: keep it, and let _wanted drop it once it no longer matters.
            waited = datetime.now(timezone.utc) - utc(message.created_at)
            if waited > timedelta(hours=NETWORK_RETRY_HOURS):
                message.status = "failed"
            else:
                message.attempts -= 1
                message.due_at = datetime.now(timezone.utc) + timedelta(seconds=30)
        elif reply.status == 429 or reply.status >= 500:
            if message.attempts >= MAX_ATTEMPTS:
                message.status = "failed"
            else:
                wait = max(reply.retry_after, 5 * 3 ** (message.attempts - 1))
                message.due_at = datetime.now(timezone.utc) + timedelta(seconds=wait)
        else:
            message.status = "failed"
            if reply.status == 403:
                db.execute(update(TelegramLink).where(TelegramLink.user_id == key[1], TelegramLink.chat_id == chat_id).values(blocked=True))
        db.commit()
    return True


def handle_text(session: Session, chat_id: int, text: str) -> str:
    """Answer one private message. Commits a new link when the code is valid."""
    now = datetime.now(timezone.utc)
    command, _, code = text.strip().partition(" ")
    if command == "/start" and code:
        link = session.scalar(select(TelegramLink).where(TelegramLink.link_code == code.strip()).with_for_update())
        if link is None or link.link_code_expires_at is None or utc(link.link_code_expires_at) < now:
            return "Liên kết đã hết hạn. Vào AquaSense, mở Cài đặt và bấm Kết nối Telegram để lấy liên kết mới."
        link.chat_id, link.blocked, link.link_code, link.link_code_expires_at = chat_id, False, None, None
        session.commit()
        return ("Đã kết nối với AquaSense. Bạn sẽ nhận tin khi bể có dấu hiệu bất thường.\n\n"
                "Nhắn bất kỳ lúc nào để xem tình trạng bể.\n\n" + status_text(session, link.user_id))
    link = session.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id).limit(1))
    if link is None:
        return "Vào AquaSense, mở Cài đặt và bấm Kết nối Telegram để bắt đầu."
    if link.blocked:  # Writing again means the person unblocked the bot.
        link.blocked = False
        session.commit()
    return status_text(session, link.user_id)


def process_updates(sessions, updates: list[dict], send=send_message) -> int | None:
    offset = None
    for item in updates:
        offset = item["update_id"] + 1
        message = item.get("message") or {}
        chat = message.get("chat") or {}
        # Group chats are ignored so that tank data stays private.
        if chat.get("type") != "private" or not isinstance(message.get("text"), str):
            continue
        try:
            with sessions() as db:
                answer = handle_text(db, chat["id"], message["text"])
            send(chat["id"], answer)
        except Exception:
            logging.exception("Không thể trả lời tin nhắn Telegram")
    return offset


async def dispatch(sessions):
    checked = 0.0
    while True:
        try:
            if time.monotonic() - checked >= WORSE_CHECK_SECONDS:
                checked = time.monotonic()
                await asyncio.to_thread(queue_worse, sessions)
            if await asyncio.to_thread(deliver_one, sessions):
                continue
        except Exception:
            logging.exception("Không thể xử lý hàng đợi Telegram")
        await asyncio.sleep(3)


async def listen(sessions):
    offset = None
    while True:
        try:
            payload = {"timeout": POLL_SECONDS, "allowed_updates": ["message"]}
            if offset is not None:
                payload["offset"] = offset
            reply = await asyncio.to_thread(call, "getUpdates", payload, POLL_SECONDS + 5)
            if reply.status == 200:
                offset = await asyncio.to_thread(process_updates, sessions, reply.result or []) or offset
                continue
            logging.warning("Telegram getUpdates trả về HTTP %s", reply.status)
            await asyncio.sleep(max(10, reply.retry_after))
        except Exception:
            logging.exception("Không thể nhận tin nhắn Telegram")
            await asyncio.sleep(10)
