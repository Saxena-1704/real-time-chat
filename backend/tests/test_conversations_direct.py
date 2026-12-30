import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import config
from app.models import Conversation, ConversationMember, User, direct_conversation_key
from tests.conftest import auth_headers, login_user, register_user


def test_create_direct_conversation_success(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/direct",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["type"] == "direct"
    assert body["name"] is None
    assert body["created_by"] == alice["id"]
    assert body["direct_key"] == direct_conversation_key(alice["id"], bob["id"])
    assert {m["user_id"] for m in body["members"]} == {alice["id"], bob["id"]}
    assert {m["role"] for m in body["members"]} == {"member"}
    assert {m["username"] for m in body["members"]} == {"alice", "bob"}


def test_direct_conversation_is_idempotent_for_both_directions(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    first = client.post(
        "/conversations/direct",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    assert first.status_code == 201

    repeat = client.post(
        "/conversations/direct",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    reversed_pair = client.post(
        "/conversations/direct",
        json={"user_id": alice["id"]},
        headers=auth_headers(bob_token),
    )
    assert repeat.status_code == 200
    assert reversed_pair.status_code == 200
    assert repeat.json()["id"] == first.json()["id"]
    assert reversed_pair.json()["id"] == first.json()["id"]

    conversations = client.get("/conversations", headers=auth_headers(alice_token)).json()
    assert len(conversations) == 1


def test_direct_conversation_rejects_self(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/direct",
        json={"user_id": alice["id"]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 400


def test_direct_conversation_rejects_unknown_user(
    client: TestClient, users_and_tokens: tuple
) -> None:
    _, alice_token, _, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/direct",
        json={"user_id": 9999},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 404


def test_direct_conversation_concurrent_duplicate_handled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    first = client.post(
        "/conversations/direct",
        json={"user_id": alice["id"]},
        headers=auth_headers(bob_token),
    )
    assert first.status_code == 201

    import app.routes.conversations as conv_routes

    original_find = conv_routes._find_direct_conversation
    calls = {"count": 0}

    def flaky_find(db: Session, direct_key: str) -> Conversation | None:
        if calls["count"] == 0:
            calls["count"] += 1
            return None
        return original_find(db, direct_key)

    monkeypatch.setattr(conv_routes, "_find_direct_conversation", flaky_find)

    response = client.post(
        "/conversations/direct",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 200
    assert response.json()["id"] == first.json()["id"]
    assert response.json()["direct_key"] == direct_conversation_key(alice["id"], bob["id"])


def test_direct_conversation_membership_cannot_be_modified(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens
    direct = client.post(
        "/conversations/direct",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    ).json()

    assert (
        client.post(
            f"/conversations/{direct['id']}/members",
            json={"user_id": carol["id"]},
            headers=auth_headers(alice_token),
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/conversations/{direct['id']}/members/{bob['id']}",
            headers=auth_headers(alice_token),
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/conversations/{direct['id']}/leave",
            headers=auth_headers(alice_token),
        ).status_code
        == 400
    )


def test_direct_conversation_requires_auth(client: TestClient, users_and_tokens: tuple) -> None:
    _, _, bob, _, _, _ = users_and_tokens
    assert (
        client.post("/conversations/direct", json={"user_id": bob["id"]}).status_code
        == 401
    )


def test_direct_conversation_invalid_payload(client: TestClient, users_and_tokens: tuple) -> None:
    _, alice_token, _, _, _, _ = users_and_tokens
    assert (
        client.post(
            "/conversations/direct", json={"user_id": 0}, headers=auth_headers(alice_token)
        ).status_code
        == 422
    )


def test_expired_token_cannot_create_conversation(client: TestClient) -> None:
    token = jwt.encode(
        {"sub": "1", "exp": 1},
        config.auth_settings.secret_key,
        algorithm=config.auth_settings.algorithm,
    )
    response = client.post(
        "/conversations/direct", json={"user_id": 2}, headers=auth_headers(token)
    )
    assert response.status_code == 401
