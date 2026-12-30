from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def test_create_group_assigns_creator_admin_and_members(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens
    response = client.post(
        "/conversations/group",
        json={"name": "  Study Group  ", "member_ids": [bob["id"], carol["id"]]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Study Group"
    assert body["type"] == "group"
    assert body["direct_key"] is None
    assert body["created_by"] == alice["id"]
    assert len(body["members"]) == 3
    roles = {m["user_id"]: m["role"] for m in body["members"]}
    assert roles == {
        alice["id"]: "admin",
        bob["id"]: "member",
        carol["id"]: "member",
    }


def test_create_group_dedupes_and_strips_creator_from_member_ids(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/group",
        json={
            "name": "Club",
            "member_ids": [alice["id"], bob["id"], bob["id"], alice["id"]],
        },
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    members = response.json()["members"]
    assert len(members) == 2
    roles = {m["user_id"]: m["role"] for m in members}
    assert roles == {alice["id"]: "admin", bob["id"]: "member"}


def test_create_group_with_no_initial_members(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/group",
        json={"name": "Solo", "member_ids": []},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    assert len(response.json()["members"]) == 1
    assert response.json()["members"][0]["role"] == "admin"


def test_create_group_rejects_invalid_name_and_ids(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    for payload in [
        {"name": "   ", "member_ids": []},
        {"name": "", "member_ids": []},
        {"name": "x" * 101, "member_ids": []},
        {"name": "Valid", "member_ids": [-1]},
    ]:
        response = client.post(
            "/conversations/group",
            json=payload,
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 422, payload


def test_create_group_rejects_unknown_member(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/group",
        json={"name": "Study", "member_ids": [9999]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 404


def test_create_group_ignores_client_supplied_created_by(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    response = client.post(
        "/conversations/group",
        json={
            "name": "Study",
            "member_ids": [bob["id"]],
            "created_by": bob["id"],
        },
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    assert response.json()["created_by"] == alice["id"]


def test_list_conversations_only_own(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    group = client.post(
        "/conversations/group",
        json={"name": "Study", "member_ids": [bob["id"]]},
        headers=auth_headers(alice_token),
    ).json()
    other = client.post(
        "/conversations/group",
        json={"name": "Private", "member_ids": []},
        headers=auth_headers(bob_token),
    ).json()

    alice_list = client.get("/conversations", headers=auth_headers(alice_token)).json()
    assert len(alice_list) == 1
    assert alice_list[0]["id"] == group["id"]
    assert alice_list[0]["member_count"] == 2

    bob_list = client.get("/conversations", headers=auth_headers(bob_token)).json()
    assert {item["id"] for item in bob_list} == {group["id"], other["id"]}


def test_get_conversation_details_and_non_member_404(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, carol, carol_token = users_and_tokens
    group = client.post(
        "/conversations/group",
        json={"name": "Study", "member_ids": [bob["id"]]},
        headers=auth_headers(alice_token),
    ).json()

    detail = client.get(
        f"/conversations/{group['id']}", headers=auth_headers(bob_token)
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == group["id"]
    assert len(detail.json()["members"]) == 2

    assert (
        client.get(
            f"/conversations/{group['id']}", headers=auth_headers(carol_token)
        ).status_code
        == 404
    )
    assert client.get("/conversations/9999", headers=auth_headers(alice_token)).status_code == 404
