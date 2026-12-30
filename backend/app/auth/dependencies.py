from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token, decode_ws_ticket
from app.database import get_db
from app.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_user_id_from_token(token: str) -> int:
    user_id = decode_access_token(token)
    if user_id is None:
        raise CREDENTIALS_EXCEPTION
    return user_id


def get_user_from_token(token: str, db: Session) -> User:
    user_id = get_user_id_from_token(token)
    user = db.get(User, user_id)
    if user is None:
        raise CREDENTIALS_EXCEPTION
    return user


def get_user_id_from_ws_ticket(ticket: str) -> int:
    user_id = decode_ws_ticket(ticket)
    if user_id is None:
        raise CREDENTIALS_EXCEPTION
    return user_id


def get_user_from_ws_ticket(ticket: str, db: Session) -> User:
    user_id = get_user_id_from_ws_ticket(ticket)
    user = db.get(User, user_id)
    if user is None:
        raise CREDENTIALS_EXCEPTION
    return user


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    return get_user_from_token(token, db)


CurrentUser = Annotated[User, Depends(get_current_user)]
