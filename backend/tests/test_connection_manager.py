import asyncio

import pytest

from app.websockets import manager as manager_module
from app.websockets.manager import ConnectionManager, TooManyConnectionsError


class DummyWebSocket:
    def __init__(self, *, fail_send: bool = False, delay: float = 0.0) -> None:
        self.sent: list[dict] = []
        self.closed: list[tuple[int, str | None]] = []
        self.fail_send = fail_send
        self.delay = delay

    async def send_json(self, data: dict) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail_send:
            raise RuntimeError("socket is dead")
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed.append((code, reason))


def test_connect_tracks_multiple_users_and_sockets() -> None:
    manager = ConnectionManager()
    alice_1, alice_2, bob = DummyWebSocket(), DummyWebSocket(), DummyWebSocket()

    asyncio.run(manager.connect(alice_1, 1, 10))
    asyncio.run(manager.connect(alice_2, 1, 10))
    asyncio.run(manager.connect(bob, 2, 10))

    assert manager.user_sockets == {1: {alice_1, alice_2}, 2: {bob}}
    assert manager.conversation_sockets == {10: {alice_1, alice_2, bob}}
    assert manager.socket_meta == {
        alice_1: (1, 10),
        alice_2: (1, 10),
        bob: (2, 10),
    }

    asyncio.run(manager.disconnect(alice_1))
    assert manager.user_sockets == {1: {alice_2}, 2: {bob}}
    assert manager.conversation_sockets == {10: {alice_2, bob}}

    asyncio.run(manager.disconnect(alice_2))
    asyncio.run(manager.disconnect(bob))
    assert manager.user_sockets == {}
    assert manager.conversation_sockets == {}
    assert manager.socket_meta == {}


def test_connect_enforces_per_user_limit() -> None:
    manager = ConnectionManager()
    sockets = [DummyWebSocket() for _ in range(manager_module.MAX_SOCKETS_PER_USER)]
    for index, socket in enumerate(sockets):
        asyncio.run(manager.connect(socket, 1, 10))

    with pytest.raises(TooManyConnectionsError):
        asyncio.run(manager.connect(DummyWebSocket(), 1, 10))


def test_broadcast_isolates_conversations_and_prunes_failed_sockets() -> None:
    manager = ConnectionManager()
    good, stale, other_room = DummyWebSocket(), DummyWebSocket(fail_send=True), DummyWebSocket()
    asyncio.run(manager.connect(good, 1, 10))
    asyncio.run(manager.connect(stale, 2, 10))
    asyncio.run(manager.connect(other_room, 3, 20))

    asyncio.run(manager.broadcast_to_conversation(10, {"type": "message", "id": 1}))

    assert good.sent == [{"type": "message", "id": 1}]
    assert other_room.sent == []
    assert stale not in manager.conversation_sockets[10]
    assert 2 not in manager.user_sockets


def test_slow_client_does_not_block_others(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(manager_module, "SEND_TIMEOUT_SECONDS", 0.05)
    manager = ConnectionManager()
    slow = DummyWebSocket(delay=10.0)
    fast = DummyWebSocket()
    asyncio.run(manager.connect(slow, 1, 10))
    asyncio.run(manager.connect(fast, 2, 10))

    asyncio.run(manager.broadcast_to_conversation(10, {"type": "message", "id": 7}))

    assert fast.sent == [{"type": "message", "id": 7}]
    assert slow.sent == []
    assert slow not in manager.conversation_sockets[10]


def test_targeted_disconnect_only_affects_selected_user_in_conversation() -> None:
    manager = ConnectionManager()
    bob_1, bob_2, alice = DummyWebSocket(), DummyWebSocket(), DummyWebSocket()
    asyncio.run(manager.connect(bob_1, 2, 10))
    asyncio.run(manager.connect(bob_2, 2, 20))
    asyncio.run(manager.connect(alice, 1, 10))

    asyncio.run(manager.disconnect_user_from_conversation(10, 2, reason="Member removed"))

    assert bob_1.closed == [(1008, "Member removed")]
    assert bob_2.closed == []
    assert alice.closed == []
    assert manager.conversation_sockets == {10: {alice}, 20: {bob_2}}
    assert manager.user_sockets == {1: {alice}, 2: {bob_2}}


def test_close_conversation_and_close_all() -> None:
    manager = ConnectionManager()
    alice, bob = DummyWebSocket(), DummyWebSocket()
    asyncio.run(manager.connect(alice, 1, 10))
    asyncio.run(manager.connect(bob, 2, 10))

    asyncio.run(manager.close_conversation(10, reason="Conversation deleted"))
    assert alice.closed == [(1001, "Conversation deleted")]
    assert bob.closed == [(1001, "Conversation deleted")]
    assert manager.socket_meta == {}

    carol = DummyWebSocket()
    asyncio.run(manager.connect(carol, 3, 20))
    asyncio.run(manager.close_all())
    assert carol.closed == [(1001, "Server shutting down")]
    assert manager.socket_meta == {}


def test_rate_limit_window() -> None:
    manager = ConnectionManager()
    limit = manager_module.RATE_LIMIT_MAX_MESSAGES
    assert all(manager.check_rate_limit(1) for _ in range(limit))
    assert manager.check_rate_limit(1) is False
    assert manager.check_rate_limit(2) is True
