from sqlalchemy.orm import Session

from app.models import Message, User
from app.routes.conversations import _get_conversation_or_404, _require_membership
from app.schemas import MessageAuthorRead, MessageDetailRead


def to_message_detail(message: Message) -> MessageDetailRead:
    return MessageDetailRead(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        sender=MessageAuthorRead(
            user_id=message.sender.id,
            username=message.sender.username,
        ),
        content=message.content,
        created_at=message.created_at,
    )


def persist_message(
    db: Session, conversation_id: int, sender_id: int, content: str
) -> MessageDetailRead:
    _get_conversation_or_404(db, conversation_id)
    _require_membership(db, conversation_id, sender_id)

    sender = db.get(User, sender_id)
    message = Message(
        conversation_id=conversation_id,
        sender_id=sender_id,
        content=content,
    )
    db.add(message)
    db.commit()
    db.refresh(message)
    message.sender = sender
    return to_message_detail(message)
