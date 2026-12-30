from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash, exceptions
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import config
from app.models import User

password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash("dummy-password-for-timing-equalization")
WS_TICKET_LIFETIME_SECONDS = 60
WS_TICKET_SCOPE = "ws"


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return password_hasher.verify(password, stored_hash)
    except (exceptions.PwdlibError, TypeError, ValueError):
        return False


def create_access_token(
    data: dict[str, Any], expires_delta: timedelta | None = None
) -> str:
    settings = config.auth_settings
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    payload = data.copy()
    payload.update({"iat": now, "exp": expire})
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_ws_ticket(user_id: int) -> str:
    return create_access_token(
        data={"sub": str(user_id), "scope": WS_TICKET_SCOPE},
        expires_delta=timedelta(seconds=WS_TICKET_LIFETIME_SECONDS),
    )


def _extract_user_id(payload: dict[str, Any]) -> int | None:
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.isdigit():
        return None
    return int(subject)


def decode_access_token(token: str) -> int | None:
    settings = config.auth_settings
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.algorithm]
        )
    except InvalidTokenError:
        return None

    if payload.get("scope") == WS_TICKET_SCOPE:
        return None
    return _extract_user_id(payload)


def decode_ws_ticket(token: str) -> int | None:
    settings = config.auth_settings
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.algorithm]
        )
    except InvalidTokenError:
        return None

    if payload.get("scope") != WS_TICKET_SCOPE:
        return None
    return _extract_user_id(payload)


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
