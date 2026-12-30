from fastapi.testclient import TestClient
from sqlalchemy import select

from tests.conftest import auth_headers


def _create_group(client: TestClient, admin_token: str, member_ids: list[int]) -> int:
    response = client.post(
        "/conversations/group",
        json={"name": "Study Group", "member_ids": member_ids},
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_admin_can_add_member(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    response = client.post(
        f"/conversations/{group_id}/members",
        json={"user_id": carol["id"]},
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] == carol["id"]
    assert body["username"] == "carol"
    assert body["role"] == "member"

    detail = client.get(f"/conversations/{group_id}", headers=auth_headers(alice_token)).json()
    assert {m["user_id"] for m in detail["members"]} == {
        alice["id"],
        bob["id"],
        carol["id"],
    }


def test_add_member_rejects_duplicate_and_unknown_user(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    duplicate = client.post(
        f"/conversations/{group_id}/members",
        json={"user_id": bob["id"]},
        headers=auth_headers(alice_token),
    )
    assert duplicate.status_code == 409

    unknown = client.post(
        f"/conversations/{group_id}/members",
        json={"user_id": 9999},
        headers=auth_headers(alice_token),
    )
    assert unknown.status_code == 404
    assert carol is not None


def test_non_admin_cannot_add_member(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, bob_token, carol, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    response = client.post(
        f"/conversations/{group_id}/members",
        json={"user_id": carol["id"]},
        headers=auth_headers(bob_token),
    )
    assert response.status_code == 403


def test_non_member_gets_404_on_add_member(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, carol, carol_token = users_and_tokens
    group_id = _create_group(client, alice_token, [])

    response = client.post(
        f"/conversations/{group_id}/members",
        json={"user_id": carol["id"]},
        headers=auth_headers(carol_token),
    )
    assert response.status_code == 404


def test_admin_can_remove_member(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    response = client.delete(
        f"/conversations/{group_id}/members/{bob['id']}",
        headers=auth_headers(alice_token),
    )
    assert response.status_code == 200
    assert response.json() == {"detail": "Member removed"}

    assert (
        client.get(f"/conversations/{group_id}", headers=auth_headers(bob_token)).status_code
        == 404
    )
    assert client.get("/conversations", headers=auth_headers(bob_token)).json() == []


def test_remove_member_authorization_and_edge_cases(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, carol, carol_token = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    assert (
        client.delete(
            f"/conversations/{group_id}/members/{carol['id']}",
            headers=auth_headers(bob_token),
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/conversations/{group_id}/members/{alice['id']}",
            headers=auth_headers(carol_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/conversations/{group_id}/members/{alice['id']}",
            headers=auth_headers(alice_token),
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/conversations/{group_id}/members/{carol['id']}",
            headers=auth_headers(alice_token),
        ).status_code
        == 404
    )


def test_member_can_leave_group(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    response = client.post(
        f"/conversations/{group_id}/leave", headers=auth_headers(bob_token)
    )
    assert response.status_code == 200
    assert response.json() == {"detail": "Left conversation"}
    assert client.get("/conversations", headers=auth_headers(bob_token)).json() == []


def test_last_admin_cannot_leave_while_members_remain(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    response = client.post(
        f"/conversations/{group_id}/leave", headers=auth_headers(alice_token)
    )
    assert response.status_code == 409
    assert len(
        client.get(f"/conversations/{group_id}", headers=auth_headers(alice_token)).json()[
            "members"
        ]
    ) == 2


def test_admin_can_leave_when_another_admin_exists(
    client: TestClient, db_session, users_and_tokens: tuple
) -> None:
    from app.models import ConversationMember

    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])
    membership = db_session.scalar(
        select(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.user_id == bob["id"],
        )
    )
    assert membership is not None
    membership.role = "admin"
    db_session.commit()

    response = client.post(
        f"/conversations/{group_id}/leave", headers=auth_headers(alice_token)
    )
    assert response.status_code == 200
    detail = client.get(f"/conversations/{group_id}", headers=auth_headers(bob_token)).json()
    assert [m["user_id"] for m in detail["members"]] == [bob["id"]]


def test_last_member_leaving_deletes_group(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, _, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [])

    response = client.post(
        f"/conversations/{group_id}/leave", headers=auth_headers(alice_token)
    )
    assert response.status_code == 200
    assert client.get("/conversations", headers=auth_headers(alice_token)).json() == []
    assert (
        client.get(f"/conversations/{group_id}", headers=auth_headers(alice_token)).status_code
        == 404
    )


def test_leave_by_non_member_gets_404(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, _, _, carol, carol_token = users_and_tokens
    group_id = _create_group(client, alice_token, [])

    assert (
        client.post(
            f"/conversations/{group_id}/leave", headers=auth_headers(carol_token)
        ).status_code
        == 404
    )


def test_mutations_require_auth(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, _, carol, _ = users_and_tokens
    group_id = _create_group(client, alice_token, [bob["id"]])

    assert client.get("/conversations").status_code == 401
    assert (
        client.post(
            f"/conversations/{group_id}/members", json={"user_id": carol["id"]}
        ).status_code
        == 401
    )
    assert (
        client.delete(f"/conversations/{group_id}/members/{bob['id']}").status_code == 401
    )
    assert client.post(f"/conversations/{group_id}/leave").status_code == 401
