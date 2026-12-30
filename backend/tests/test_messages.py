from datetime import datetime, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import config
from app.models import Message
from tests.conftest import auth_headers


def _direct(client: TestClient, alice_token: str, user_id: int) -> int:
    response = client.post(
        "/conversations/direct",
        json={"user_id": user_id},
        headers=auth_headers(alice_token),
    )
    assert response.status_code in (200, 201)
    return response.json()["id"]


def _group(client: TestClient, admin_token: str, member_ids: list[int]) -> int:
    response = client.post(
        "/conversations/group",
        json={"name": "Study Group", "member_ids": member_ids},
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 201
    return response.json()["id"]


def _send(client: TestClient, conversation_id: int, token: str, content: str):
    return client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": content},
        headers=auth_headers(token),
    )


def test_send_message_in_direct_conversation(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])

    response = _send(client, conversation_id, alice_token, "Hello Bob!")
    assert response.status_code == 201
    body = response.json()
    assert body["conversation_id"] == conversation_id
    assert body["sender_id"] == alice["id"]
    assert body["sender"] == {"user_id": alice["id"], "username": "alice"}
    assert body["content"] == "Hello Bob!"
    assert body["id"] > 0
    assert "created_at" in body
    assert "email" not in body["sender"]
    assert "password_hash" not in body["sender"]


def test_send_messages_in_group_from_multiple_users(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, carol, carol_token = users_and_tokens
    conversation_id = _group(client, alice_token, [bob["id"], carol["id"]])

    r1 = _send(client, conversation_id, alice_token, "From Alice")
    r2 = _send(client, conversation_id, bob_token, "From Bob")
    r3 = _send(client, conversation_id, carol_token, "From Carol")
    assert r1.status_code == r2.status_code == r3.status_code == 201
    assert [r.json()["sender"]["username"] for r in (r1, r2, r3)] == [
        "alice",
        "bob",
        "carol",
    ]
    assert r1.json()["sender_id"] == alice["id"]
    assert r2.json()["sender_id"] == bob["id"]
    assert r3.json()["sender_id"] == carol["id"]


def test_message_persisted_in_db(
    client: TestClient, db_session: Session, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    created = _send(client, conversation_id, alice_token, "Persist me").json()

    stored = db_session.get(Message, created["id"])
    assert stored is not None
    assert stored.conversation_id == conversation_id
    assert stored.sender_id == alice["id"]
    assert stored.content == "Persist me"

    history = client.get(
        f"/conversations/{conversation_id}/messages",
        headers=auth_headers(alice_token),
    ).json()
    assert [m["id"] for m in history["messages"]] == [created["id"]]


def test_empty_message_history(client: TestClient, users_and_tokens: tuple) -> None:
    _, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    response = client.get(
        f"/conversations/{conversation_id}/messages",
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 200
    assert response.json() == {"messages": [], "next_cursor": None}


def test_history_order_and_no_private_sender_fields(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    ids = [
        _send(client, conversation_id, alice_token, "first").json()["id"],
        _send(client, conversation_id, bob_token, "second").json()["id"],
        _send(client, conversation_id, alice_token, "third").json()["id"],
    ]
    assert ids == sorted(ids)

    response = client.get(
        f"/conversations/{conversation_id}/messages",
        headers=auth_headers(bob_token),
    )
    assert response.status_code == 200
    body = response.json()
    assert [m["id"] for m in body["messages"]] == ids
    assert [m["content"] for m in body["messages"]] == ["first", "second", "third"]
    assert [m["sender"]["username"] for m in body["messages"]] == [
        "alice",
        "bob",
        "alice",
    ]
    for message in body["messages"]:
        assert set(message["sender"]) == {"user_id", "username"}


def test_pagination_by_cursor_without_overlap_or_gaps(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    created_ids = [
        _send(client, conversation_id, alice_token, f"message {i}").json()["id"]
        for i in range(5)
    ]

    seen: list[int] = []
    cursor = None
    for _ in range(5):
        params = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        response = client.get(
            f"/conversations/{conversation_id}/messages",
            params=params,
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 200
        body = response.json()
        seen.extend(m["id"] for m in body["messages"])
        assert len(body["messages"]) <= 2
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert seen == created_ids
    assert cursor is None


def test_pagination_with_identical_timestamps(
    client: TestClient, db_session: Session, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    fixed_time = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    db_session.add_all(
        [
            Message(
                conversation_id=conversation_id,
                sender_id=alice["id"],
                content=f"tie {i}",
                created_at=fixed_time,
            )
            for i in range(4)
        ]
    )
    db_session.commit()

    page1 = client.get(
        f"/conversations/{conversation_id}/messages",
        params={"limit": 2},
        headers=auth_headers(alice_token),
    ).json()
    page2 = client.get(
        f"/conversations/{conversation_id}/messages",
        params={"limit": 2, "cursor": page1["next_cursor"]},
        headers=auth_headers(alice_token),
    ).json()
    assert page1["next_cursor"] is not None
    assert page2["next_cursor"] is None
    assert [m["content"] for m in page1["messages"] + page2["messages"]] == [
        "tie 0",
        "tie 1",
        "tie 2",
        "tie 3",
    ]


def test_invalid_pagination_parameters(
    client: TestClient, users_and_tokens: tuple
) -> None:
    _, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    for params in [
        {"limit": 0},
        {"limit": -1},
        {"limit": 201},
        {"cursor": 0},
        {"cursor": -5},
        {"cursor": "abc"},
        {"limit": "abc"},
    ]:
        response = client.get(
            f"/conversations/{conversation_id}/messages",
            params=params,
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 422, params

    beyond = client.get(
        f"/conversations/{conversation_id}/messages",
        params={"cursor": 999999},
        headers=auth_headers(alice_token),
    )
    assert beyond.status_code == 200
    assert beyond.json() == {"messages": [], "next_cursor": None}


def test_non_member_cannot_send_or_read_messages(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, carol_token = users_and_tokens
    direct_id = _direct(client, alice_token, bob["id"])
    group_id = _group(client, alice_token, [bob["id"]])

    for conversation_id in (direct_id, group_id):
        assert _send(client, conversation_id, carol_token, "sneak").status_code == 404
        assert (
            client.get(
                f"/conversations/{conversation_id}/messages",
                headers=auth_headers(carol_token),
            ).status_code
            == 404
        )


def test_unauthenticated_and_expired_token_rejected(
    client: TestClient, users_and_tokens: tuple
) -> None:
    _, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    expired = jwt.encode(
        {"sub": "1", "exp": 1},
        config.auth_settings.secret_key,
        algorithm=config.auth_settings.algorithm,
    )

    for token in (None, expired):
        headers = auth_headers(token) if token else {}
        assert (
            client.post(
                f"/conversations/{conversation_id}/messages",
                json={"content": "hi"},
                headers=headers,
            ).status_code
            == 401
        )
        assert (
            client.get(
                f"/conversations/{conversation_id}/messages", headers=headers
            ).status_code
            == 401
        )


def test_invalid_content_rejected(
    client: TestClient, users_and_tokens: tuple
) -> None:
    _, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])
    for payload in [
        {"content": ""},
        {"content": "   \t\n "},
        {"content": "x" * 4001},
        {},
    ]:
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json=payload,
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 422, payload


def test_sender_and_conversation_id_spoofing_rejected(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    conversation_id = _direct(client, alice_token, bob["id"])

    spoofed = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "pretend", "sender_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    assert spoofed.status_code == 422

    spoofed_conv = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "pretend", "conversation_id": 9999},
        headers=auth_headers(alice_token),
    )
    assert spoofed_conv.status_code == 422

    sent = _send(client, conversation_id, alice_token, "honest")
    assert sent.status_code == 201
    assert sent.json()["sender_id"] == alice["id"]


def test_nonexistent_and_deleted_conversation_return_404(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    assert _send(client, 9999, alice_token, "hi").status_code == 404
    assert (
        client.get(
            "/conversations/9999/messages", headers=auth_headers(alice_token)
        ).status_code
        == 404
    )

    group_id = _group(client, alice_token, [])
    assert (
        client.post(
            f"/conversations/{group_id}/leave", headers=auth_headers(alice_token)
        ).status_code
        == 200
    )
    assert _send(client, group_id, alice_token, "hi").status_code == 404
    assert (
        client.get(
            f"/conversations/{group_id}/messages", headers=auth_headers(alice_token)
        ).status_code
        == 404
    )


def test_removed_member_cannot_send_or_read_history(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    group_id = _group(client, alice_token, [bob["id"]])
    assert _send(client, group_id, bob_token, "before removal").status_code == 201

    assert (
        client.delete(
            f"/conversations/{group_id}/members/{bob['id']}",
            headers=auth_headers(alice_token),
        ).status_code
        == 200
    )
    assert _send(client, group_id, bob_token, "after removal").status_code == 404
    assert (
        client.get(
            f"/conversations/{group_id}/messages", headers=auth_headers(bob_token)
        ).status_code
        == 404
    )
