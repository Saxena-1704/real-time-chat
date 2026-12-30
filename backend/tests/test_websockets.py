import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading
import time

from anyio import ClosedResourceError
import jwt
import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import config
from app.auth.security import create_access_token, decode_access_token, decode_ws_ticket
from app.database import get_db
from app.main import app
from app.models import Message
from app.websockets.manager import manager
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
def _clear_manager() -> None:
    asyncio.run(manager.close_all())
    yield
    asyncio.run(manager.close_all())


def _ticket(client: TestClient, token: str) -> str:
    response = client.post("/auth/ws-ticket", headers=auth_headers(token))
    assert response.status_code == 200
    body = response.json()
    assert body["expires_in"] == 60
    return body["ticket"]


def _url(conversation_id: int, ticket: str) -> str:
    return f"/ws/conversations/{conversation_id}?ticket={ticket}"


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


def _assert_connected(ws, conversation_id: int, user_id: int) -> None:
    assert ws.receive_json() == {
        "type": "connected",
        "conversation_id": conversation_id,
        "user_id": user_id,
    }


def _assert_message_event(
    event: dict, conversation_id: int, sender: dict, content: str
) -> dict:
    assert event["type"] == "message"
    message = event["message"]
    assert message["id"] > 0
    assert message["conversation_id"] == conversation_id
    assert message["sender_id"] == sender["id"]
    assert message["sender"] == {"user_id": sender["id"], "username": sender["username"]}
    assert message["content"] == content
    assert "created_at" in message
    assert "email" not in message["sender"]
    assert "password_hash" not in message["sender"]
    return message


def test_ws_ticket_scope_and_rest_isolation(
    client: TestClient, users_and_tokens: tuple
) -> None:
    _, alice_token, _, _, _, _ = users_and_tokens
    response = client.post("/auth/ws-ticket", headers=auth_headers(alice_token))
    assert response.status_code == 200
    ticket = response.json()["ticket"]

    assert decode_ws_ticket(ticket) == 1
    assert decode_access_token(ticket) is None
    assert decode_ws_ticket(alice_token) is None
    assert decode_access_token(alice_token) == 1
    assert jwt.decode(
        ticket,
        config.auth_settings.secret_key,
        algorithms=[config.auth_settings.algorithm],
    )["scope"] == "ws"

    assert client.get("/auth/me", headers=auth_headers(ticket)).status_code == 401
    assert client.post("/auth/ws-ticket").status_code == 401


def test_authenticated_connection_and_cleanup(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    ticket = _ticket(client, alice_token)

    with client.websocket_connect(_url(cid, ticket)) as ws:
        _assert_connected(ws, cid, alice["id"])
        assert len(manager.user_sockets[alice["id"]]) == 1
        assert len(manager.conversation_sockets[cid]) == 1

    assert manager.user_sockets == {}
    assert manager.conversation_sockets == {}
    assert manager.socket_meta == {}


def test_missing_invalid_expired_and_normal_token_rejected(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    expired_ticket = create_access_token(
        {"sub": str(alice["id"]), "scope": "ws"}, expires_delta=timedelta(seconds=-1)
    )
    tampered = _ticket(client, alice_token) + "tampered"

    for bad in (None, "not-a-jwt", alice_token, expired_ticket, tampered):
        url = f"/ws/conversations/{cid}" if bad is None else _url(cid, bad)
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(url):
                pass
        assert exc_info.value.code == 1008

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(_url(9999, _ticket(client, alice_token))):
            pass


def test_direct_conversation_delivery(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        alice_ws.send_json({"type": "message", "content": "Hello Bob!"})

        alice_event = alice_ws.receive_json()
        bob_event = bob_ws.receive_json()
        assert alice_event == bob_event
        _assert_message_event(alice_event, cid, alice, "Hello Bob!")
        _assert_message_event(bob_event, cid, alice, "Hello Bob!")


def test_group_conversation_broadcast(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, carol, carol_token = users_and_tokens
    cid = _group(client, alice_token, [bob["id"], carol["id"]])
    tickets = {
        alice["id"]: _ticket(client, alice_token),
        bob["id"]: _ticket(client, bob_token),
        carol["id"]: _ticket(client, carol_token),
    }

    with client.websocket_connect(_url(cid, tickets[alice["id"]])) as alice_ws, \
         client.websocket_connect(_url(cid, tickets[bob["id"]])) as bob_ws, \
         client.websocket_connect(_url(cid, tickets[carol["id"]])) as carol_ws:
        for ws, user in ((alice_ws, alice), (bob_ws, bob), (carol_ws, carol)):
            _assert_connected(ws, cid, user["id"])

        bob_ws.send_json({"type": "message", "content": "Hi group"})

        events = [alice_ws.receive_json(), bob_ws.receive_json(), carol_ws.receive_json()]
        assert events[0] == events[1] == events[2]
        _assert_message_event(events[0], cid, bob, "Hi group")


def test_multiple_sockets_per_user_and_multiple_users(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, bob_ticket)) as bob_ws, \
         client.websocket_connect(_url(cid, alice_ticket)) as alice_ws_1, \
         client.websocket_connect(_url(cid, alice_ticket)) as alice_ws_2:
        _assert_connected(bob_ws, cid, bob["id"])
        _assert_connected(alice_ws_1, cid, alice["id"])
        _assert_connected(alice_ws_2, cid, alice["id"])
        assert len(manager.user_sockets[alice["id"]]) == 2

        bob_ws.send_json({"type": "message", "content": "fan out"})

        events = [bob_ws.receive_json(), alice_ws_1.receive_json(), alice_ws_2.receive_json()]
        assert events[0] == events[1] == events[2]
        _assert_message_event(events[0], cid, bob, "fan out")


def test_non_member_connection_rejected(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, _, carol, carol_token = users_and_tokens
    direct_id = _direct(client, alice_token, bob["id"])
    group_id = _group(client, alice_token, [bob["id"]])
    carol_ticket = _ticket(client, carol_token)

    for cid in (direct_id, group_id):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(_url(cid, carol_ticket)):
                pass
        assert exc_info.value.code == 1008
    assert manager.user_sockets == {}


def test_disconnect_cleanup_and_remaining_sockets(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        with client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
            _assert_connected(bob_ws, cid, bob["id"])
            assert len(manager.conversation_sockets[cid]) == 2
        assert bob["id"] not in manager.user_sockets
        assert len(manager.conversation_sockets[cid]) == 1

        alice_ws.send_json({"type": "message", "content": "after bob left"})
        _assert_message_event(alice_ws.receive_json(), cid, alice, "after bob left")

        with pytest.raises((WebSocketDisconnect, ClosedResourceError)):
            bob_ws.receive_json()

    assert manager.socket_meta == {}


def test_removed_member_revocation_and_no_more_messages(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _group(client, alice_token, [bob["id"]])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        response = client.delete(
            f"/conversations/{cid}/members/{bob['id']}",
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 200

        with pytest.raises(WebSocketDisconnect) as exc_info:
            bob_ws.receive_json()
        assert exc_info.value.code == 1008
        assert bob["id"] not in manager.user_sockets

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(_url(cid, bob_ticket)):
                pass

        alice_ws.send_json({"type": "message", "content": "private now"})
        _assert_message_event(alice_ws.receive_json(), cid, alice, "private now")

    assert manager.socket_meta == {}


def test_leave_conversation_closes_socket_and_last_leave_closes_room(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _group(client, alice_token, [bob["id"]])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        assert client.post(
            f"/conversations/{cid}/leave", headers=auth_headers(bob_token)
        ).status_code == 200
        with pytest.raises(WebSocketDisconnect) as exc_info:
            bob_ws.receive_json()
        assert exc_info.value.code == 1008

        response = client.post(
            f"/conversations/{cid}/messages",
            json={"content": "still here"},
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 201
        assert alice_ws.receive_json() == {
            "type": "message",
            "message": response.json(),
        }

        assert client.post(
            f"/conversations/{cid}/leave", headers=auth_headers(alice_token)
        ).status_code == 200
        with pytest.raises(WebSocketDisconnect):
            alice_ws.receive_json()
    assert manager.socket_meta == {}


def test_message_persisted_before_broadcast(
    client: TestClient,
    db_session: Session,
    users_and_tokens: tuple,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        import app.websockets.routes as ws_routes

        original = ws_routes._persist_message

        def _fail(*args, **kwargs):
            raise RuntimeError("commit failed")

        monkeypatch.setattr(ws_routes, "_persist_message", _fail)
        alice_ws.send_json({"type": "message", "content": "should not broadcast"})
        failure = alice_ws.receive_json()
        assert failure["type"] == "error"
        assert failure["code"] == "persistence_failed"
        assert db_session.scalars(select(Message)).all() == []

        monkeypatch.setattr(ws_routes, "_persist_message", original)
        alice_ws.send_json({"type": "message", "content": "persist first"})
        event = alice_ws.receive_json()
        assert event["type"] == "message"
        assert event["message"]["content"] == "persist first"
        assert bob_ws.receive_json() == event

        db_session.expire_all()
        stored = db_session.get(Message, event["message"]["id"])
        assert stored is not None
        assert stored.content == "persist first"
        assert stored.conversation_id == cid
        assert stored.sender_id == alice["id"]


def test_invalid_payloads_do_not_terminate_valid_connection(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        alice_ws.send_text("{not-json")
        assert alice_ws.receive_json()["code"] == "invalid_json"

        for bad in (
            {"type": "ping"},
            {"content": "no type"},
            {"type": "message", "content": ""},
            {"type": "message", "content": "   \t "},
            {"type": "message", "content": "x" * 4001},
            {"type": "message", "content": "hi", "sender_id": bob["id"]},
            {"type": "message", "content": "hi", "conversation_id": 999},
            {"type": "message", "content": "hi", "extra": "nope"},
        ):
            alice_ws.send_json(bad)
            event = alice_ws.receive_json()
            assert event["type"] == "error"
            assert event["code"] == "invalid_payload", bad

        alice_ws.send_json({"type": "message", "content": "valid after errors"})
        assert _assert_message_event(
            alice_ws.receive_json(), cid, alice, "valid after errors"
        )
        assert _assert_message_event(
            bob_ws.receive_json(), cid, alice, "valid after errors"
        )

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        alice_ws.send_text("x" * (64 * 1024 + 1))
        assert alice_ws.receive_json()["code"] == "message_too_large"
        with pytest.raises(WebSocketDisconnect) as exc_info:
            alice_ws.receive_json()
        assert exc_info.value.code == 1009


def test_rate_limiting(client: TestClient, users_and_tokens: tuple) -> None:
    alice, alice_token, bob, _, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    ticket = _ticket(client, alice_token)

    with client.websocket_connect(_url(cid, ticket)) as ws:
        _assert_connected(ws, cid, alice["id"])
        for i in range(10):
            ws.send_json({"type": "message", "content": f"msg {i}"})
            assert ws.receive_json()["type"] == "message"
        ws.send_json({"type": "message", "content": "too many"})
        assert ws.receive_json()["code"] == "rate_limited"


def test_rest_post_broadcasts_to_websocket_clients(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        response = client.post(
            f"/conversations/{cid}/messages",
            json={"content": "from REST"},
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 201
        canonical = response.json()

        alice_event = alice_ws.receive_json()
        bob_event = bob_ws.receive_json()
        assert alice_event == bob_event == {"type": "message", "message": canonical}
        _assert_message_event(alice_event, cid, alice, "from REST")


def test_concurrent_rest_and_ws_messages(
    client: TestClient, db_session: Session, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _group(client, alice_token, [bob["id"]])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)
    app.dependency_overrides[get_db] = get_db

    def _post_rest(index: int) -> dict:
        response = client.post(
            f"/conversations/{cid}/messages",
            json={"content": f"rest {index}"},
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 201
        return response.json()

    def _send_ws(index: int, sent_event: threading.Event) -> None:
        with client.websocket_connect(_url(cid, alice_ticket)) as ws:
            _assert_connected(ws, cid, alice["id"])
            ws.send_json({"type": "message", "content": f"ws {index}"})
            sent_event.set()
            for _ in range(10):
                event = ws.receive_json()
                if (
                    event["type"] == "message"
                    and event["message"]["content"] == f"ws {index}"
                ):
                    break

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        sent_events = [threading.Event() for _ in range(4)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            rest_futures = [pool.submit(_post_rest, i) for i in range(6)]
            ws_futures = [
                pool.submit(_send_ws, i, sent_event)
                for i, sent_event in enumerate(sent_events)
            ]
            expected = [future.result(timeout=30) for future in rest_futures]
            for sent_event in sent_events:
                assert sent_event.wait(timeout=20)

            received_alice: list[int] = []
            received_bob: list[int] = []
            for _ in range(10):
                a = alice_ws.receive_json()
                b = bob_ws.receive_json()
                assert a == b
                assert a["type"] == "message"
                received_alice.append(a["message"]["id"])
                received_bob.append(b["message"]["id"])

            for future in ws_futures:
                future.result(timeout=20)

        db_session.expire_all()
        persisted_ids = set(
            db_session.scalars(
                select(Message.id).where(Message.conversation_id == cid)
            ).all()
        )
        assert len(persisted_ids) == 10
        assert {m["id"] for m in expected}.issubset(persisted_ids)
        assert set(received_alice) == persisted_ids
        assert len(received_alice) == len(set(received_alice))
        assert received_bob == received_alice


def test_rest_history_still_works_after_ws_messages(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    alice_ticket = _ticket(client, alice_token)
    bob_ticket = _ticket(client, bob_token)

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])
        for i in range(3):
            alice_ws.send_json({"type": "message", "content": f"ws {i}"})
            a = alice_ws.receive_json()["message"]
            b = bob_ws.receive_json()["message"]
            assert a == b

    page1 = client.get(
        f"/conversations/{cid}/messages",
        params={"limit": 2},
        headers=auth_headers(bob_token),
    )
    assert page1.status_code == 200
    body1 = page1.json()
    assert [m["content"] for m in body1["messages"]] == ["ws 0", "ws 1"]
    assert body1["next_cursor"] == body1["messages"][-1]["id"]

    page2 = client.get(
        f"/conversations/{cid}/messages",
        params={"limit": 2, "cursor": body1["next_cursor"]},
        headers=auth_headers(bob_token),
    )
    assert page2.status_code == 200
    assert [m["content"] for m in page2.json()["messages"]] == ["ws 2"]
    assert page2.json()["next_cursor"] is None


def test_connection_remains_usable_after_ticket_expiry(
    client: TestClient, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _direct(client, alice_token, bob["id"])
    bob_ticket = _ticket(client, bob_token)
    short_ticket = create_access_token(
        {"sub": str(alice["id"]), "scope": "ws"},
        expires_delta=timedelta(seconds=3),
    )

    with client.websocket_connect(_url(cid, short_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, bob_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])
        assert decode_ws_ticket(short_ticket) == alice["id"]

        time.sleep(3.2)
        assert decode_ws_ticket(short_ticket) is None

        alice_ws.send_json({"type": "message", "content": "after expiry"})
        event = alice_ws.receive_json()
        assert event == bob_ws.receive_json()
        _assert_message_event(event, cid, alice, "after expiry")

        alice_ws.send_json({"type": "message", "content": "still connected"})
        event2 = alice_ws.receive_json()
        assert event2 == bob_ws.receive_json()
        _assert_message_event(event2, cid, alice, "still connected")

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(_url(cid, short_ticket)):
            pass
    assert exc_info.value.code == 1008


def test_revocation_still_enforced_after_ticket_expiry(
    client: TestClient, db_session: Session, users_and_tokens: tuple
) -> None:
    alice, alice_token, bob, bob_token, _, _ = users_and_tokens
    cid = _group(client, alice_token, [bob["id"]])
    alice_ticket = _ticket(client, alice_token)
    short_ticket = create_access_token(
        {"sub": str(bob["id"]), "scope": "ws"},
        expires_delta=timedelta(seconds=3),
    )

    with client.websocket_connect(_url(cid, alice_ticket)) as alice_ws, \
         client.websocket_connect(_url(cid, short_ticket)) as bob_ws:
        _assert_connected(alice_ws, cid, alice["id"])
        _assert_connected(bob_ws, cid, bob["id"])

        time.sleep(3.2)
        assert decode_ws_ticket(short_ticket) is None

        alice_ws.send_json({"type": "message", "content": "before removal"})
        event = alice_ws.receive_json()
        assert event == bob_ws.receive_json()
        _assert_message_event(event, cid, alice, "before removal")

        response = client.delete(
            f"/conversations/{cid}/members/{bob['id']}",
            headers=auth_headers(alice_token),
        )
        assert response.status_code == 200

        with pytest.raises(WebSocketDisconnect) as exc_info:
            bob_ws.receive_json()
        assert exc_info.value.code == 1008

        alice_ws.send_json({"type": "message", "content": "after removal"})
        _assert_message_event(alice_ws.receive_json(), cid, alice, "after removal")

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(_url(cid, short_ticket)):
                pass

    db_session.expire_all()
    rows = db_session.scalars(
        select(Message).where(
            Message.conversation_id == cid, Message.sender_id == bob["id"]
        )
    ).all()
    assert rows == []
