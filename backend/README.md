# StudyCircle Backend

FastAPI + SQLite backend for the StudyCircle real-time chat application.
Authentication, conversation management, REST message APIs, and real-time WebSocket message delivery are implemented.

## Project structure

```
backend/
  app/
    __init__.py
    main.py          # FastAPI app, lifespan startup, /health endpoint
    database.py      # Engine, session factory, get_db(), init_db()
    models.py        # SQLAlchemy 2.0 typed ORM models
    schemas.py       # Pydantic v2 schemas for future endpoints
    auth/
      __init__.py
      config.py      # JWT settings loaded from environment
      security.py    # Argon2id hashing, JWT create/decode, user authentication
      dependencies.py # OAuth2PasswordBearer and reusable token/user lookup
      routes.py      # /auth/register, /auth/login, /auth/me
    routes/
      __init__.py          # Root APIRouter mounting auth, conversations, messages
      conversations.py     # Conversation and membership endpoints/authorization
      messages.py          # Message send + paginated history endpoints
      users.py             # Authenticated public user listing endpoint
    services/
      messages.py          # Shared message persistence and response builder
    websockets/
      manager.py           # In-memory ConnectionManager and broadcast helpers
      routes.py            # /ws/conversations/{conversation_id} endpoint
  tests/             # Pytest suite using a temporary SQLite database (includes `test_users.py`)
  requirements.txt
  .env.example
  README.md
.gitignore
```

## Database relationships

- **User** has many `ConversationMember` rows, many `Message` rows, and can create many `Conversation` rows (`created_by`).
- **Conversation** belongs to a creator (`created_by` -> `users.id`), has many `ConversationMember` rows, and has many `Message` rows.
- **ConversationMember** links a `Conversation` and a `User` with a per-conversation `role` (`admin` or `member`). A unique constraint on `(conversation_id, user_id)` prevents duplicate memberships.
- **Message** belongs to a `Conversation` and a `sender_id` (`users.id`).
- Direct conversations use `direct_key`, built from sorted user IDs (`direct_conversation_key` in `app/models.py`), plus a unique constraint to prevent duplicate direct chats regardless of user order.
- SQLite foreign key enforcement is enabled on every connection via `PRAGMA foreign_keys=ON`.

## Install and run

From the repository root (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

Copy the example environment file and generate a JWT secret:

```powershell
Copy-Item backend\.env.example backend\.env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put that value into `backend\.env` as `JWT_SECRET_KEY` (at least 32 characters; the app refuses to start without it).
`DATABASE_URL` defaults to `sqlite:///./chat.db` (relative to the current working directory); `JWT_ALGORITHM` defaults to `HS256`; `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` defaults to `30`.
The backend reads these from the process environment; pass `--env-file .env` to Uvicorn from the `backend/` directory to load `backend\.env`.

Run the backend:

```powershell
cd backend
uvicorn app.main:app --env-file .env --reload
```

Visit `http://127.0.0.1:8000/health` -> `{"status": "ok"}`.
Tables are created automatically on startup with `Base.metadata.create_all()`.

## Authentication API

- `POST /auth/register` — JSON `{"username", "email", "password"}` -> `201 {"id", "username", "email", "created_at"}`; duplicate email -> `409`; invalid input -> `422`. Passwords are hashed with Argon2id (`pwdlib[argon2]`) and never returned.
- `POST /auth/login` — JSON `{"email", "password"}` -> `200 {"access_token", "token_type": "bearer", "expires_in"}`; invalid credentials -> `401` with a generic message.
- `GET /auth/me` — requires `Authorization: Bearer <access_token>` -> `200 {"id", "username", "email", "created_at"}`; missing/invalid/expired token -> `401`.

JWTs are signed with `HS256`, carry the user ID in `sub` and an `exp` claim, and are stateless (no refresh tokens, logout, or revocation yet).

- `POST /auth/ws-ticket` — requires `Authorization: Bearer <access_token>` -> `200 {"ticket", "expires_in": 60}`. Issues a short-lived, `scope="ws"` JWT used only for WebSocket handshakes. WebSocket tickets are rejected on REST endpoints, and normal access tokens are rejected as WebSocket tickets.

## Users API

- `GET /users` — requires `Authorization: Bearer <access_token>` -> `200 [{"id", "username"}, ...]` listing all registered users except the currently authenticated user, ordered by `username` then `id`. Only public fields are returned; email, password hash, and other sensitive fields are never exposed.

```powershell
$headers = @{ Authorization = "Bearer $TOKEN" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/users" -Headers $headers
```

## Conversation API

All endpoints require `Authorization: Bearer <access_token>`; the acting user always comes from the JWT (client-supplied creator/user IDs are ignored). Non-existent or non-member conversations return `404`; existing members lacking admin permission return `403`.

- `POST /conversations/direct` — JSON `{"user_id": 2}` -> `201` on first creation, `200` if the pair already has a direct chat (canonical `direct_key` from sorted IDs, unique constraint + race-safe fallback). Both users are `member`s.
- `POST /conversations/group` — JSON `{"name": "Study Group", "member_ids": [2, 3]}` -> `201`. Creator is `admin`, other members are `member`; duplicate IDs and the creator in `member_ids` are normalized away.
- `GET /conversations` -> `200` list of the caller's conversations with `member_count`.
- `GET /conversations/{conversation_id}` -> `200` conversation details including `members` (`user_id`, `username`, `role`, `joined_at`).
- `POST /conversations/{conversation_id}/members` — admin only, group only; JSON `{"user_id": 4}` -> `201`.
- `DELETE /conversations/{conversation_id}/members/{user_id}` — admin only, group only -> `200 {"detail": "Member removed"}`.
- `POST /conversations/{conversation_id}/leave` — group only -> `200 {"detail": "Left conversation"}`. Last admin cannot leave while other members remain (`409`); last member leaving deletes the group.

Example requests (with `$TOKEN` from `/auth/login`):

```powershell
$headers = @{ Authorization = "Bearer $TOKEN" }

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/conversations/direct" `
  -Headers $headers -ContentType "application/json" -Body '{"user_id": 2}'

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/conversations/group" `
  -Headers $headers -ContentType "application/json" -Body '{"name":"Study Group","member_ids":[2,3]}'

Invoke-RestMethod -Uri "http://127.0.0.1:8000/conversations" -Headers $headers
```

## Message API

Requires `Authorization: Bearer <access_token>` and membership in the target conversation (`404` for nonexistent/inaccessible conversations). The sender is always taken from the JWT; any client-supplied `sender_id` or `conversation_id` is rejected with `422`.

- `POST /conversations/{conversation_id}/messages` — JSON `{"content": "Hello!"}` (1–4000 chars, non-blank) -> `201 {"id", "conversation_id", "sender_id", "sender": {"user_id", "username"}, "content", "created_at"}`.
- `GET /conversations/{conversation_id}/messages` — query `limit` (default `50`, `1..200`) and `cursor` (optional message `id`, `>= 1`; returns messages with `id > cursor`) -> `200 {"messages": [...], "next_cursor": <int|null>}`. Ordered chronologically by ascending `id` (unique, stable even when timestamps tie); pass `next_cursor` on the next request to continue.

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/conversations/1/messages" `
  -Headers $headers -ContentType "application/json" -Body '{"content":"Hello!"}'

$page = Invoke-RestMethod -Uri "http://127.0.0.1:8000/conversations/1/messages?limit=20" -Headers $headers
if ($page.next_cursor) {
  $next = Invoke-RestMethod -Uri "http://127.0.0.1:8000/conversations/1/messages?limit=20&cursor=$($page.next_cursor)" -Headers $headers
}
```

## WebSocket API (real-time message delivery)

**Ticket creation flow:** call `POST /auth/ws-ticket` with the normal bearer token, then connect to `ws://127.0.0.1:8000/ws/conversations/{conversation_id}?ticket=<ticket>`. The ticket expires after 60 seconds and is validated only during the initial handshake; once accepted, the connection's authenticated `user_id` is bound server-side and does not expire with the ticket. Browsers cannot set custom `Authorization` headers on WebSocket handshakes, so the short-lived scoped ticket is passed in the query string.

Authentication and conversation membership (direct or group) are verified **before** the connection is accepted. The user is always derived from the ticket `sub`; never send `user_id` or `sender_id`. Missing, malformed, expired, or non-WS tokens and non-member connections are rejected with close code `1008` (`WS_1008_POLICY_VIOLATION`).

**Server -> client events:**

```json
{"type": "connected", "conversation_id": 12, "user_id": 1}
```

```json
{
  "type": "message",
  "message": {
    "id": 42,
    "conversation_id": 12,
    "sender_id": 1,
    "sender": {"user_id": 1, "username": "alice"},
    "content": "Hello Bob!",
    "created_at": "2026-12-30T12:00:00.123456Z"
  }
}
```

`message` is the canonical persisted `MessageDetailRead` (identical to the REST `POST` response); it is broadcast only **after** the database commit succeeds, to every connected socket in the conversation **including the sender**. Messages sent through REST `POST /conversations/{conversation_id}/messages` are broadcast over WebSockets too, with no duplicate broadcasts. `sender` never contains `email` or `password_hash`.

**Client -> server events:**

```json
{"type": "message", "content": "Hello Bob!"}
```

`content` follows the REST rules (1–4000 chars, non-blank); unknown fields such as `sender_id` or `conversation_id` are rejected (`extra="forbid"`). Raw frames over 64 KiB are rejected with `1009` (`WS_1009_MESSAGE_TOO_BIG`). Inbound messages are rate-limited per user (10 messages per 5 seconds).

**Error events** (`{"type": "error", "code": "...", "detail": "..."}`):

| `code` | Meaning | Connection |
|---|---|---|
| `invalid_json` | Frame is not valid JSON | stays open |
| `invalid_payload` | Schema/content validation failed | stays open |
| `rate_limited` | Inbound rate limit exceeded | stays open |
| `persistence_failed` | Database commit failed; nothing broadcast | stays open |
| `message_too_large` | Raw frame exceeded 64 KiB | closed `1009` |
| `not_member` | Conversation not found or membership revoked | closed `1008` |
| `too_many_connections` | More than 10 sockets for one user | closed `1008` |

Membership is revalidated on every inbound message. When an admin removes a member (`DELETE .../members/{user_id}`) or a member leaves (`POST .../leave`), that user's active sockets for the conversation are closed with `1008` and removed from the manager; when the last member leaves and the conversation is deleted, all sockets for that conversation are closed.

**Reconnection and history synchronization:** there is no offline message queue. On connect (or reconnect), open the WebSocket for the conversation, then call `GET /conversations/{conversation_id}/messages` to fetch missed messages (`limit` + `cursor` pagination in ascending `id` order). Deduplicate by `message.id` and sort live events by `id` so overlaps between REST history and live broadcasts are harmless.

**Deployment limitation:** the connection manager is in-memory and supports a **single Uvicorn worker only** (`uvicorn app.main:app` without `--workers > 1`). Scaling to multiple workers/processes would require an external broadcast broker (e.g. Redis), which is intentionally out of scope. Always use **`wss://` in production** and avoid logging WebSocket handshake query parameters (Uvicorn access logs include the query string; use `--no-access-log` or a log filter) so tickets are not recorded in logs.

```powershell
$ticket = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/auth/ws-ticket" -Headers $headers).ticket
# JavaScript: new WebSocket(`wss://your-host/ws/conversations/12?ticket=${ticket}`)
```

## Run tests

```powershell
cd backend
python -m pytest -q
```

Tests use a separate temporary SQLite database and never touch `chat.db`.
