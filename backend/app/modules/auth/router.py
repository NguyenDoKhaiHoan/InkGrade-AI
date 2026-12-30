import hashlib
import secrets
from time import time
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select

from app.common.errors import ApiError
from app.database.models import LoginSession, Teacher
from app.database.session import Db

router = APIRouter(prefix="/api/auth", tags=["auth"])
passwords = PasswordHasher()
dummy_hash = passwords.hash(secrets.token_hex(24))


class Login(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=1024)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session(db: Db, bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]):
    row = bearer and db.scalar(select(LoginSession).filter_by(digest=digest(bearer.credentials)))
    if not row or row.expires <= time():
        raise ApiError(401, "SESSION_EXPIRED", "Vui lòng đăng nhập lại.")
    return row


Auth = Annotated[LoginSession, Depends(session)]


@router.post("/login")
def login(body: Login, db: Db, response: Response):
    teacher = db.scalar(select(Teacher).filter_by(email=body.email.strip().casefold()))
    try:
        passwords.verify(teacher.password_hash if teacher else dummy_hash, body.password.get_secret_value())
    except VerifyMismatchError:
        teacher = None
    if not teacher:
        raise ApiError(401, "INVALID_CREDENTIALS", "Email hoặc mật khẩu không đúng.")
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires <= int(time())))
    db.add(LoginSession(teacher_id=teacher.id, digest=digest(token), expires=int(time()) + 43200))
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"access_token": token, "token_type": "bearer",
            "teacher": {"id": teacher.id, "email": teacher.email, "name": teacher.name}}


@router.post("/logout", status_code=204)
def logout(auth: Auth, db: Db):
    db.delete(auth)
    db.commit()
