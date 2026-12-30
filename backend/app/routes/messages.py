from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import CurrentUser
from app.database import get_db
from app.models import Message
from app.routes.conversations import _get_conversation_or_404, _require_membership
from app.schemas import (
    MessageCreateRequest,
    MessageDetailRead,
    MessageListRead,
)
from app.services.messages import persist_message, to_message_detail
from app.websockets.manager import broadcast_from_thread

router = APIRouter(prefix="/conversations", tags=["messages"])


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageDetailRead,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    conversation_id: int,
    payload: MessageCreateRequest,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> MessageDetailRead:
    detail = persist_message(db, conversation_id, current_user.id, payload.content)
    broadcast_from_thread(
        conversation_id, {"type": "message", "message": detail.model_dump(mode="json")}
    )
    return detail


@router.get(
    "/{conversation_id}/messages",
    response_model=MessageListRead,
)
def get_messages(
    conversation_id: int,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[int | None, Query(ge=1)] = None,
) -> MessageListRead:
    _get_conversation_or_404(db, conversation_id)
    _require_membership(db, conversation_id, current_user.id)

    statement = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .options(selectinload(Message.sender))
        .order_by(Message.id.asc())
        .limit(limit + 1)
    )
    if cursor is not None:
        statement = statement.where(Message.id > cursor)

    rows = list(db.scalars(statement).all())
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = page[-1].id if has_more and page else None

    return MessageListRead(
        messages=[to_message_detail(message) for message in page],
        next_cursor=next_cursor,
    )
