import base64
import binascii
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.config import get_settings
from app.database import get_db
from app.models import PushSubscription, Tank, User
from app.repositories.devices import get_or_create_device
from app.services.push import BROWSER_COOKIE, remove_browser
from app.security import SESSION_COOKIE, check_pairing_code, hash_password, issue_session, verify_password


router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

USERNAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{2,31}$"
_FAILURES: dict[str, deque[float]] = defaultdict(deque)
MAX_FAILURES, WINDOW_SECONDS = 5, 300


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.strip().lower()


class Registration(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    display_name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    # Chế độ "device": người mua thiết bị nhập mã trên nhãn; tài khoản và bể được tạo cùng lúc.
    device_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    pairing_code: str | None = Field(default=None, min_length=8, max_length=12)
    tank_name: str | None = Field(default=None, max_length=64)

    @field_validator("username", mode="before")
    @classmethod
    def normalize(cls, value: str) -> str:
        return str(value).strip().lower()

    @field_validator("display_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Tên hiển thị không được trống")
        return value


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=64)


AVATAR_PREFIX, AVATAR_MAX_BYTES = "data:image/jpeg;base64,", 100_000


class AvatarUpdate(BaseModel):
    image: str = Field(max_length=140_000)

    @field_validator("image")
    @classmethod
    def small_jpeg(cls, value: str) -> str:
        # The browser crops and resizes the picture before sending it.
        try:
            data = base64.b64decode(value.removeprefix(AVATAR_PREFIX), validate=True)
        except (binascii.Error, ValueError):
            data = b""
        if not value.startswith(AVATAR_PREFIX) or not data.startswith(b"\xff\xd8\xff") or len(data) > AVATAR_MAX_BYTES:
            raise ValueError("Ảnh đại diện phải là ảnh JPEG nhỏ hơn 100 KB")
        return value


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str
    avatar: str | None = None

    model_config = {"from_attributes": True}


def _set_session(response: Response, user: User) -> None:
    settings = get_settings()
    response.set_cookie(SESSION_COOKIE, issue_session(user.id, user.session_version),
                        max_age=settings.session_days * 86400, httponly=True, samesite="lax",
                        secure=settings.cookie_secure, path="/")


def _too_many(key: str) -> bool:
    now = time.monotonic()
    attempts = _FAILURES[key]
    while attempts and now - attempts[0] > WINDOW_SECONDS:
        attempts.popleft()
    return len(attempts) >= MAX_FAILURES


@router.get("/config")
def auth_config() -> dict[str, str]:
    return {"registration_mode": get_settings().registration_mode}


@router.post("/register", response_model=UserResponse, status_code=201)
def register(body: Registration, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    mode = get_settings().registration_mode
    if mode == "closed":
        raise HTTPException(status_code=403, detail="Đăng ký tài khoản mới đang tắt. Liên hệ quản trị để được cấp tài khoản.")
    with_device = bool(body.device_id or body.pairing_code)
    if mode == "device" and not (body.device_id and body.pairing_code):
        raise HTTPException(status_code=422, detail="Nhập mã thiết bị và mã ghép nối in trên nhãn thiết bị.")
    if with_device:
        key = f"pair:{body.device_id}"
        if _too_many(key):
            raise HTTPException(status_code=429, detail="Nhập sai mã quá nhiều lần. Thử lại sau 5 phút.")
        if not (body.device_id and body.pairing_code and check_pairing_code(body.device_id, body.pairing_code)):
            _FAILURES[key].append(time.monotonic())
            raise HTTPException(status_code=400, detail="Mã thiết bị hoặc mã ghép nối không đúng")
        if db.scalar(select(Tank.id).where(Tank.device_id == body.device_id)) is not None:
            raise HTTPException(status_code=409, detail="Thiết bị đã được ghép nối. Nếu đây là thiết bị của bạn, hãy đăng nhập.")
    if db.scalar(select(User.id).where(func.lower(User.username) == body.username)) is not None:
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã được dùng")
    user = User(username=body.username, display_name=body.display_name, password_hash=hash_password(body.password))
    remove_browser(db, request.cookies.get(BROWSER_COOKIE))
    db.add(user)
    if with_device:
        db.flush()
        get_or_create_device(db, body.device_id)
        db.add(Tank(owner_id=user.id, device_id=body.device_id, name=(body.tank_name or "").strip() or "Bể của tôi"))
    db.commit()
    db.refresh(user)
    _set_session(response, user)
    return user


@router.post("/login", response_model=UserResponse)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    if _too_many(body.username):
        raise HTTPException(status_code=429, detail="Đăng nhập sai quá nhiều lần. Thử lại sau 5 phút.")
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not verify_password(body.password, user.password_hash):
        _FAILURES[body.username].append(time.monotonic())
        raise HTTPException(status_code=401, detail="Sai tên đăng nhập hoặc mật khẩu")
    _FAILURES.pop(body.username, None)
    if token := request.cookies.get(BROWSER_COOKIE):
        remove_browser(db, token, keep_owner=user.id)
        db.commit()
    _set_session(response, user)
    return user


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> Response:
    if token := request.cookies.get(BROWSER_COOKIE):
        remove_browser(db, token)
        db.commit()
    request.app.state.realtime_hub.end_session(request.cookies.get(SESSION_COOKIE), 4401)
    response.delete_cookie(BROWSER_COOKIE, path="/api/v1")
    response.status_code = 204
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.patch("/me", response_model=UserResponse)
def update_me(body: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    name = body.display_name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Tên hiển thị không được trống")
    user.display_name = name
    db.commit()
    return user


@router.put("/avatar", response_model=UserResponse)
def update_avatar(body: AvatarUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    user.avatar = body.image
    db.commit()
    return user


@router.delete("/avatar", response_model=UserResponse)
def delete_avatar(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    user.avatar = None
    db.commit()
    return user


@router.post("/password", response_model=UserResponse)
def change_password(body: PasswordChange, request: Request, response: Response, user: User = Depends(current_user),
                    db: Session = Depends(get_db)) -> User:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Mật khẩu hiện tại không đúng")
    user.password_hash = hash_password(body.new_password)
    db.execute(delete(PushSubscription).where(PushSubscription.owner_id == user.id))
    user.session_version += 1  # Đăng xuất mọi phiên cũ trên thiết bị khác.
    # This browser gets a new cookie below, so its sockets only need to reconnect (1012).
    request.app.state.realtime_hub.end_session(request.cookies.get(SESSION_COOKIE), 1012)
    db.commit()
    _set_session(response, user)
    return user
