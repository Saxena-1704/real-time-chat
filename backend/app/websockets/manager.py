import asyncio
from collections import deque
import time
from typing import Any

from anyio import from_thread
from fastapi import WebSocket, status

MAX_SOCKETS_PER_USER = 10
SEND_TIMEOUT_SECONDS = 5.0
RATE_LIMIT_MAX_MESSAGES = 10
RATE_LIMIT_WINDOW_SECONDS = 5.0


class TooManyConnectionsError(Exception):
    pass


class ConnectionManager:
    def __init__(self) -> None:
        self.user_sockets: dict[int, set[WebSocket]] = {}
        self.conversation_sockets: dict[int, set[WebSocket]] = {}
        self.socket_meta: dict[WebSocket, tuple[int, int]] = {}
        self._lock = asyncio.Lock()
        self._rate_limits: dict[int, deque[float]] = {}

    async def connect(
        self, websocket: WebSocket, user_id: int, conversation_id: int
    ) -> None:
        async with self._lock:
            sockets = self.user_sockets.setdefault(user_id, set())
            if len(sockets) >= MAX_SOCKETS_PER_USER:
                raise TooManyConnectionsError("Too many active connections")
            sockets.add(websocket)
            self.conversation_sockets.setdefault(conversation_id, set()).add(websocket)
            self.socket_meta[websocket] = (user_id, conversation_id)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            meta = self.socket_meta.pop(websocket, None)
            if meta is None:
                return
            user_id, conversation_id = meta
            user_set = self.user_sockets.get(user_id)
            if user_set is not None:
                user_set.discard(websocket)
                if not user_set:
                    del self.user_sockets[user_id]
                    self._rate_limits.pop(user_id, None)
            conversation_set = self.conversation_sockets.get(conversation_id)
            if conversation_set is not None:
                conversation_set.discard(websocket)
                if not conversation_set:
                    del self.conversation_sockets[conversation_id]

    def check_rate_limit(self, user_id: int) -> bool:
        now = time.monotonic()
        timestamps = self._rate_limits.setdefault(user_id, deque())
        while timestamps and now - timestamps[0] > RATE_LIMIT_WINDOW_SECONDS:
            timestamps.popleft()
        if len(timestamps) >= RATE_LIMIT_MAX_MESSAGES:
            return False
        timestamps.append(now)
        return True

    async def _send_safe(self, websocket: WebSocket, event: dict[str, Any]) -> bool:
        try:
            await asyncio.wait_for(
                websocket.send_json(event), timeout=SEND_TIMEOUT_SECONDS
            )
            return True
        except Exception:
            return False

    async def _close_safe(
        self, websocket: WebSocket, code: int, reason: str | None
    ) -> None:
        try:
            await asyncio.wait_for(
                websocket.close(code=code, reason=reason), timeout=SEND_TIMEOUT_SECONDS
            )
        except Exception:
            pass

    async def broadcast_to_conversation(
        self, conversation_id: int, event: dict[str, Any]
    ) -> None:
        async with self._lock:
            targets = list(self.conversation_sockets.get(conversation_id, ()))
        if not targets:
            return
        results = await asyncio.gather(
            *(self._send_safe(websocket, event) for websocket in targets),
            return_exceptions=True,
        )
        for websocket, result in zip(targets, results):
            if result is not True:
                await self.disconnect(websocket)

    async def disconnect_user_from_conversation(
        self,
        conversation_id: int,
        user_id: int,
        code: int = status.WS_1008_POLICY_VIOLATION,
        reason: str = "Membership revoked",
    ) -> None:
        async with self._lock:
            targets = [
                websocket
                for websocket in self.user_sockets.get(user_id, ())
                if self.socket_meta.get(websocket, (None, None))[1] == conversation_id
            ]
        if not targets:
            return
        await asyncio.gather(
            *(self._close_safe(websocket, code, reason) for websocket in targets),
            return_exceptions=True,
        )
        for websocket in targets:
            await self.disconnect(websocket)

    async def close_conversation(
        self,
        conversation_id: int,
        code: int = status.WS_1001_GOING_AWAY,
        reason: str = "Conversation deleted",
    ) -> None:
        async with self._lock:
            targets = list(self.conversation_sockets.get(conversation_id, ()))
        if not targets:
            return
        await asyncio.gather(
            *(self._close_safe(websocket, code, reason) for websocket in targets),
            return_exceptions=True,
        )
        for websocket in targets:
            await self.disconnect(websocket)

    async def close_all(self) -> None:
        async with self._lock:
            targets = list(self.socket_meta)
        if not targets:
            return
        await asyncio.gather(
            *(
                self._close_safe(
                    websocket, status.WS_1001_GOING_AWAY, "Server shutting down"
                )
                for websocket in targets
            ),
            return_exceptions=True,
        )
        for websocket in targets:
            await self.disconnect(websocket)


manager = ConnectionManager()


def broadcast_from_thread(conversation_id: int, event: dict[str, Any]) -> None:
    from_thread.run(manager.broadcast_to_conversation, conversation_id, event)


def disconnect_user_from_conversation_from_thread(
    conversation_id: int,
    user_id: int,
    code: int = status.WS_1008_POLICY_VIOLATION,
    reason: str = "Membership revoked",
) -> None:
    from_thread.run(
        manager.disconnect_user_from_conversation,
        conversation_id,
        user_id,
        code,
        reason,
    )


def close_conversation_from_thread(conversation_id: int) -> None:
    from_thread.run(manager.close_conversation, conversation_id)
