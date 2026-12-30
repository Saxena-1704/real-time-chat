from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import CurrentUser
from app.database import get_db
from app.models import (
    Conversation,
    ConversationMember,
    User,
    direct_conversation_key,
)
from app.schemas import (
    ConversationDetailRead,
    ConversationListItemRead,
    ConversationMemberDetailRead,
    DirectConversationCreateRequest,
    GroupConversationCreateRequest,
    MemberAddRequest,
    MessageResponse,
)
from app.websockets.manager import (
    close_conversation_from_thread,
    disconnect_user_from_conversation_from_thread,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _get_conversation_or_404(db: Session, conversation_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    return conversation


def _get_membership(
    db: Session, conversation_id: int, user_id: int
) -> ConversationMember | None:
    return db.scalar(
        select(ConversationMember).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id,
        )
    )


def _require_membership(db: Session, conversation_id: int, user_id: int) -> ConversationMember:
    membership = _get_membership(db, conversation_id, user_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    return membership


def _require_group_admin(
    db: Session, conversation: Conversation, user_id: int
) -> ConversationMember:
    membership = _require_membership(db, conversation.id, user_id)
    if conversation.type != "group":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Direct conversation membership cannot be modified",
        )
    if membership.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )
    return membership


def _load_conversation_detail(db: Session, conversation_id: int) -> Conversation:
    conversation = db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(selectinload(Conversation.memberships).selectinload(ConversationMember.user))
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    return conversation


def _conversation_detail_response(
    db: Session, conversation_id: int
) -> ConversationDetailRead:
    conversation = _load_conversation_detail(db, conversation_id)
    members = sorted(conversation.memberships, key=lambda member: (member.joined_at, member.id))
    return ConversationDetailRead(
        id=conversation.id,
        name=conversation.name,
        type=conversation.type,
        created_by=conversation.created_by,
        direct_key=conversation.direct_key,
        created_at=conversation.created_at,
        members=[
            ConversationMemberDetailRead(
                user_id=member.user_id,
                username=member.user.username,
                role=member.role,
                joined_at=member.joined_at,
            )
            for member in members
        ],
    )


def _find_direct_conversation(db: Session, direct_key: str) -> Conversation | None:
    return db.scalar(select(Conversation).where(Conversation.direct_key == direct_key))


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.post(
    "/direct",
    response_model=ConversationDetailRead,
    status_code=status.HTTP_201_CREATED,
)
def create_direct_conversation(
    payload: DirectConversationCreateRequest,
    current_user: CurrentUser,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> ConversationDetailRead:
    if payload.user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot create a direct conversation with yourself",
        )

    _get_user_or_404(db, payload.user_id)
    direct_key = direct_conversation_key(current_user.id, payload.user_id)

    existing = _find_direct_conversation(db, direct_key)
    if existing is not None:
        _require_membership(db, existing.id, current_user.id)
        if response is not None:
            response.status_code = status.HTTP_200_OK
        return _conversation_detail_response(db, existing.id)

    conversation = Conversation(
        name=None,
        type="direct",
        created_by=current_user.id,
        direct_key=direct_key,
    )
    db.add(conversation)
    try:
        db.flush()
        db.add_all(
            [
                ConversationMember(
                    conversation_id=conversation.id,
                    user_id=current_user.id,
                    role="member",
                ),
                ConversationMember(
                    conversation_id=conversation.id,
                    user_id=payload.user_id,
                    role="member",
                ),
            ]
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_direct_conversation(db, direct_key)
        if existing is None:
            raise
        _require_membership(db, existing.id, current_user.id)
        if response is not None:
            response.status_code = status.HTTP_200_OK
        return _conversation_detail_response(db, existing.id)

    return _conversation_detail_response(db, conversation.id)


@router.post(
    "/group",
    response_model=ConversationDetailRead,
    status_code=status.HTTP_201_CREATED,
)
def create_group_conversation(
    payload: GroupConversationCreateRequest,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> ConversationDetailRead:
    member_ids = [user_id for user_id in payload.member_ids if user_id != current_user.id]
    if member_ids:
        users = list(db.scalars(select(User).where(User.id.in_(member_ids))).all())
        found_ids = {user.id for user in users}
        missing = [user_id for user_id in member_ids if user_id not in found_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User(s) not found: {missing}",
            )

    conversation = Conversation(
        name=payload.name,
        type="group",
        created_by=current_user.id,
        direct_key=None,
    )
    db.add(conversation)
    db.flush()
    db.add(
        ConversationMember(
            conversation_id=conversation.id,
            user_id=current_user.id,
            role="admin",
        )
    )
    db.add_all(
        [
            ConversationMember(
                conversation_id=conversation.id,
                user_id=user_id,
                role="member",
            )
            for user_id in member_ids
        ]
    )
    db.commit()
    return _conversation_detail_response(db, conversation.id)


@router.get("", response_model=list[ConversationListItemRead])
def list_conversations(
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> list[ConversationListItemRead]:
    rows = db.execute(
        select(Conversation, func.count(ConversationMember.id).label("member_count"))
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .where(
            Conversation.id.in_(
                select(ConversationMember.conversation_id).where(
                    ConversationMember.user_id == current_user.id
                )
            )
        )
        .group_by(Conversation.id)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
    ).all()

    return [
        ConversationListItemRead(
            id=conversation.id,
            name=conversation.name,
            type=conversation.type,
            created_by=conversation.created_by,
            direct_key=conversation.direct_key,
            created_at=conversation.created_at,
            member_count=member_count,
        )
        for conversation, member_count in rows
    ]


@router.get("/{conversation_id}", response_model=ConversationDetailRead)
def get_conversation(
    conversation_id: int,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> ConversationDetailRead:
    _get_conversation_or_404(db, conversation_id)
    _require_membership(db, conversation_id, current_user.id)
    return _conversation_detail_response(db, conversation_id)


@router.post(
    "/{conversation_id}/members",
    response_model=ConversationMemberDetailRead,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    conversation_id: int,
    payload: MemberAddRequest,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> ConversationMemberDetailRead:
    conversation = _get_conversation_or_404(db, conversation_id)
    _require_group_admin(db, conversation, current_user.id)

    target_user = _get_user_or_404(db, payload.user_id)
    existing = _get_membership(db, conversation_id, payload.user_id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this conversation",
        )

    membership = ConversationMember(
        conversation_id=conversation_id,
        user_id=target_user.id,
        role="member",
    )
    db.add(membership)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this conversation",
        ) from None
    db.refresh(membership)
    return ConversationMemberDetailRead(
        user_id=target_user.id,
        username=target_user.username,
        role=membership.role,
        joined_at=membership.joined_at,
    )


@router.delete("/{conversation_id}/members/{user_id}", response_model=MessageResponse)
def remove_member(
    conversation_id: int,
    user_id: int,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    conversation = _get_conversation_or_404(db, conversation_id)
    _require_group_admin(db, conversation, current_user.id)

    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use the leave endpoint to remove yourself from a group",
        )

    membership = _get_membership(db, conversation_id, user_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Member not found"
        )

    db.delete(membership)
    db.commit()
    disconnect_user_from_conversation_from_thread(
        conversation_id, user_id, reason="Member removed"
    )
    return MessageResponse(detail="Member removed")


@router.post("/{conversation_id}/leave", response_model=MessageResponse)
def leave_conversation(
    conversation_id: int,
    current_user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    conversation = _get_conversation_or_404(db, conversation_id)
    membership = _require_membership(db, conversation_id, current_user.id)

    if conversation.type != "group":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Direct conversation membership cannot be modified",
        )

    if membership.role == "admin":
        other_admins = db.scalar(
            select(func.count(ConversationMember.id)).where(
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id != current_user.id,
                ConversationMember.role == "admin",
            )
        )
        member_count = db.scalar(
            select(func.count(ConversationMember.id)).where(
                ConversationMember.conversation_id == conversation_id
            )
        )
        if (other_admins or 0) == 0 and (member_count or 0) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Last admin cannot leave while other members remain",
            )

    db.delete(membership)
    db.flush()

    remaining = db.scalar(
        select(func.count(ConversationMember.id)).where(
            ConversationMember.conversation_id == conversation_id
        )
    )
    conversation_deleted = (remaining or 0) == 0
    if conversation_deleted:
        db.delete(conversation)

    db.commit()
    if conversation_deleted:
        close_conversation_from_thread(conversation_id)
    else:
        disconnect_user_from_conversation_from_thread(
            conversation_id, current_user.id, reason="Left conversation"
        )
    return MessageResponse(detail="Left conversation")
