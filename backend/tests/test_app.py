import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import engine
from app.models import (
    Conversation,
    ConversationMember,
    Message,
    User,
    direct_conversation_key,
)


def make_user(db: Session, username: str, email: str) -> User:
    user = User(username=username, email=email, password_hash="hashed-password")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_conversation(
    db: Session,
    created_by: int,
    conversation_type: str = "group",
    name: str | None = "Study Group",
    direct_key: str | None = None,
) -> Conversation:
    conversation = Conversation(
        name=name,
        type=conversation_type,
        created_by=created_by,
        direct_key=direct_key,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def test_app_starts_and_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_all_four_tables_created(client: TestClient) -> None:
    tables = set(inspect(engine).get_table_names())
    assert {"users", "conversations", "conversation_members", "messages"}.issubset(tables)


def test_user_and_conversation_relationships(db_session: Session) -> None:
    alice = make_user(db_session, "alice", "alice@example.com")
    bob = make_user(db_session, "bob", "bob@example.com")

    group = make_conversation(db_session, alice.id, name="Study Circle")
    project = make_conversation(db_session, alice.id, name="Project Team")

    db_session.add_all(
        [
            ConversationMember(conversation_id=group.id, user_id=alice.id, role="admin"),
            ConversationMember(conversation_id=group.id, user_id=bob.id, role="member"),
            ConversationMember(conversation_id=project.id, user_id=alice.id, role="admin"),
            Message(conversation_id=group.id, sender_id=alice.id, content="Hello!"),
            Message(conversation_id=group.id, sender_id=bob.id, content="Hi there!"),
        ]
    )
    db_session.commit()
    db_session.expire_all()

    assert group.creator.id == alice.id
    assert len(alice.created_conversations) == 2
    assert len(alice.memberships) == 2
    assert {m.conversation_id for m in bob.memberships} == {group.id}
    assert {m.user_id for m in group.memberships} == {alice.id, bob.id}
    assert {m.role for m in group.memberships} == {"admin", "member"}
    assert len(group.messages) == 2
    assert group.messages[0].sender.username == "alice"
    assert bob.messages[0].content == "Hi there!"


def test_duplicate_memberships_rejected(db_session: Session) -> None:
    alice = make_user(db_session, "alice", "alice@example.com")
    group = make_conversation(db_session, alice.id)

    db_session.add(
        ConversationMember(conversation_id=group.id, user_id=alice.id, role="admin")
    )
    db_session.commit()

    db_session.add(
        ConversationMember(conversation_id=group.id, user_id=alice.id, role="member")
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_message_foreign_keys_enforced(db_session: Session) -> None:
    with engine.connect() as connection:
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
    assert foreign_keys == 1

    alice = make_user(db_session, "alice", "alice@example.com")
    group = make_conversation(db_session, alice.id)

    db_session.add(
        Message(conversation_id=group.id, sender_id=alice.id, content="Valid message")
    )
    db_session.commit()

    db_session.add(
        Message(conversation_id=9999, sender_id=alice.id, content="Bad conversation")
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        Message(conversation_id=group.id, sender_id=9999, content="Bad sender")
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_direct_conversation_uniqueness(db_session: Session) -> None:
    alice = make_user(db_session, "alice", "alice@example.com")
    bob = make_user(db_session, "bob", "bob@example.com")

    key = direct_conversation_key(alice.id, bob.id)
    assert key == direct_conversation_key(bob.id, alice.id)
    assert key == f"{min(alice.id, bob.id)}:{max(alice.id, bob.id)}"

    make_conversation(
        db_session,
        created_by=alice.id,
        conversation_type="direct",
        name=None,
        direct_key=key,
    )

    db_session.add(
        Conversation(
            name=None,
            type="direct",
            created_by=bob.id,
            direct_key=key,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
