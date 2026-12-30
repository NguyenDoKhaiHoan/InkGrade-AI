"""Run from backend with python -m scripts.create_teacher."""
from argparse import ArgumentParser
from getpass import getpass

from sqlalchemy import select

from app.database.models import Teacher
from app.database.session import Sessions
from app.modules.auth.router import passwords


def main():
    parser = ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("name")
    args = parser.parse_args()
    email = args.email.strip().casefold()
    if "@" not in email or len(email) > 320 or not args.name.strip():
        parser.error("Cần nhập email và tên giáo viên.")
    with Sessions() as db:
        if db.scalar(select(Teacher.id).filter_by(email=email)):
            parser.error("Email đã tồn tại.")
        password = getpass("Mật khẩu mới (12–1024 ký tự): ")
        if not 12 <= len(password) <= 1024 or password != getpass("Nhập lại mật khẩu: "):
            parser.error("Mật khẩu không hợp lệ hoặc không khớp.")
        db.add(Teacher(name=args.name.strip(), email=email, password_hash=passwords.hash(password)))
        db.commit()
        print("Đã tạo tài khoản.")


if __name__ == "__main__":
    main()
