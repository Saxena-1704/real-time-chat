from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser
from app.database import get_db
from app.models import User
from app.schemas import UserPublicRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublicRead])
def list_users(
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> list[UserPublicRead]:
    rows = db.execute(
        select(User.id, User.username)
        .where(User.id != current_user.id)
        .order_by(User.username.asc(), User.id.asc())
    ).all()
    return [UserPublicRead(id=user_id, username=username) for user_id, username in rows]
