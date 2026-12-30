import json
from typing import Annotated

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    WebSocketException,
    status,
)
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from app.auth.dependencies import get_user_from_ws_ticket
from app.database import SessionLocal
from app.routes.conversations import _get_conversation_or_404, _require_membership
from app.schemas import WSConnected, WSMessageSend, WSError
from app.services.messages import persist_message
from app.websockets.manager import (
    MAX_SOCKETS_PER_USER,
    TooManyConnectionsError,
    manager,
)

router = APIRouter(prefix="/ws", tags=["websockets"])

MAX_FRAME_BYTES = 64 * 1024


async def _authorize_connection(conversation_id: int, ticket: str) -> int:
    def _check() -> int:
        with SessionLocal() as db:
            try:
                user = get_user_from_ws_ticket(ticket, db)
            except HTTPException:
                raise WebSocketException(
                    code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized"
                ) from None
            try:
                _get_conversation_or_404(db, conversation_id)
                _require_membership(db, conversation_id, user.id)
            except HTTPException:
                raise WebSocketException(
                    code=status.WS_1008_POLICY_VIOLATION, reason="Conversation not found"
                ) from None
            return user.id

    return await run_in_threadpool(_check)


def _persist_message(conversation_id: int, user_id: int, content: str) -> dict:
    with SessionLocal() as db:
        detail = persist_message(db, conversation_id, user_id, content)
        return detail.model_dump(mode="json")


async def _send_error(websocket: WebSocket, code: str, detail: str) -> None:
    try:
        await websocket.send_json(WSError(code=code, detail=detail).model_dump())
    except Exception:
        pass


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    try:
        await websocket.close(code=code, reason=reason)
    except Exception:
        pass


@router.websocket("/conversations/{conversation_id}")
async def conversation_websocket(
    websocket: WebSocket,
    conversation_id: int,
    ticket: Annotated[str | None, Query()] = None,
) -> None:
    if conversation_id <= 0 or not ticket:
        raise WebSocketException(
            code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized"
        )

    user_id = await _authorize_connection(conversation_id, ticket)
    await websocket.accept()

    try:
        await manager.connect(websocket, user_id, conversation_id)
    except TooManyConnectionsError:
        await _send_error(
            websocket,
            "too_many_connections",
            f"At most {MAX_SOCKETS_PER_USER} connections per user are allowed",
        )
        await _close(
            websocket,
            code=status.WS_1008_POLICY_VIOLATION,
            reason="Too many connections",
        )
        return

    await websocket.send_json(
        WSConnected(conversation_id=conversation_id, user_id=user_id).model_dump()
    )

    try:
        while True:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                return

            if len(raw.encode("utf-8")) > MAX_FRAME_BYTES:
                await _send_error(
                    websocket, "message_too_large", "Message exceeds maximum size"
                )
                await _close(
                    websocket,
                    code=status.WS_1009_MESSAGE_TOO_BIG,
                    reason="Message too large",
                )
                return

            try:
                payload = json.loads(raw)
            except (ValueError, TypeError):
                await _send_error(websocket, "invalid_json", "Expected valid JSON")
                continue

            try:
                event = WSMessageSend.model_validate(payload)
            except ValidationError as exc:
                await _send_error(websocket, "invalid_payload", str(exc))
                continue

            if not manager.check_rate_limit(user_id):
                await _send_error(websocket, "rate_limited", "Too many messages")
                continue

            try:
                message = await run_in_threadpool(
                    _persist_message, conversation_id, user_id, event.content
                )
            except HTTPException:
                await _send_error(
                    websocket, "not_member", "Conversation not found"
                )
                await _close(
                    websocket,
                    code=status.WS_1008_POLICY_VIOLATION,
                    reason="Membership revoked",
                )
                return
            except Exception:
                await _send_error(
                    websocket, "persistence_failed", "Could not save message"
                )
                continue

            await manager.broadcast_to_conversation(
                conversation_id, {"type": "message", "message": message}
            )
    finally:
        await manager.disconnect(websocket)
