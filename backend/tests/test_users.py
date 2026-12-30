from fastapi.testclient import TestClient

from tests.conftest import auth_headers, login_user, register_user


def test_list_users_requires_auth(client: TestClient) -> None:
    response = client.get("/users")
    assert response.status_code == 401

    response = client.get("/users", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401


def test_list_users_excludes_current_user_and_hides_sensitive_fields(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens

    response = client.get("/users", headers=auth_headers(alice_token))
    assert response.status_code == 200
    assert response.json() == [
        {"id": bob["id"], "username": "bob"},
        {"id": carol["id"], "username": "carol"},
    ]

    for item in response.json():
        assert set(item.keys()) == {"id", "username"}
        assert "email" not in item
        assert "password_hash" not in item
        assert "created_at" not in item


def test_list_users_empty_when_only_current_user(client: TestClient) -> None:
    register_user(client, "solo", "solo@example.com")
    token = login_user(client, "solo@example.com")

    response = client.get("/users", headers=auth_headers(token))
    assert response.status_code == 200
    assert response.json() == []


def test_list_users_is_deterministic(client: TestClient) -> None:
    register_user(client, "zoe", "zoe@example.com")
    alice = register_user(client, "alice", "alice2@example.com")
    register_user(client, "mike", "mike@example.com")
    token = login_user(client, alice["email"])

    response = client.get("/users", headers=auth_headers(token))
    assert response.status_code == 200
    assert [user["username"] for user in response.json()] == ["mike", "zoe"]
