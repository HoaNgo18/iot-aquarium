"""Lệnh quản trị.

  python -m app.cli pairing-code <device_id>                  In mã ghép nối để dán nhãn thiết bị
  python -m app.cli create-user <username> "<Tên hiển thị>"   Tạo tài khoản (hỏi mật khẩu, không hiện ra màn hình)
"""
import getpass
import sys

from app.security import hash_password, pairing_code

USAGE = __doc__


def create_user(username: str, display_name: str) -> int:
    from pydantic import ValidationError
    from sqlalchemy import func, select

    from app.api.auth import Registration
    from app.database import SessionLocal
    from app.models import User

    password = getpass.getpass("Mật khẩu (≥ 8 ký tự): ")
    if password != getpass.getpass("Nhập lại mật khẩu: "):
        print("Hai lần nhập mật khẩu không khớp.", file=sys.stderr)
        return 1
    try:
        body = Registration(username=username, display_name=display_name, password=password)
    except ValidationError as error:
        print(f"Dữ liệu không hợp lệ: {error.errors()[0]['msg']}", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(func.lower(User.username) == body.username)) is not None:
            print("Tên đăng nhập đã được dùng.", file=sys.stderr)
            return 1
        db.add(User(username=body.username, display_name=body.display_name, password_hash=hash_password(body.password)))
        db.commit()
    print(f"Đã tạo tài khoản {body.username}.")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "pairing-code":
        print(f"{argv[2]}  {pairing_code(argv[2])}")
        return 0
    if len(argv) == 4 and argv[1] == "create-user":
        return create_user(argv[2], argv[3])
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
