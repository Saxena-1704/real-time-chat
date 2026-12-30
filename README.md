# StudyCircle

## Setup and Startup Instructions

StudyCircle runs as two processes that must run **simultaneously in separate terminals**: the FastAPI backend (REST API + WebSockets) and the Vite frontend. Keep both terminals open while using the application.

### Requirements

- **Python 3.11 or newer** (verified with Python 3.14.0). `requirements.txt` does not pin a Python version.
- **Node.js 20.19+ or 22.12+** (required by Vite 8; verified with Node.js 24.18.0 / npm 11.16.0).

### 1. Backend setup

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

Configure the backend environment file from the existing example:

```powershell
Copy-Item backend\.env.example backend\.env
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the generated value in `backend\.env` as `JWT_SECRET_KEY` (at least 32 characters; the app refuses to start without it). The example defaults are `DATABASE_URL=sqlite:///./chat.db` (relative to the backend working directory), `JWT_ALGORITHM=HS256`, and `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30`. `backend\.env` is gitignored; never commit real secrets.

Start the backend in **terminal 1**:

```powershell
cd backend
uvicorn app.main:app --env-file .env --reload
```

- Backend URL: `http://127.0.0.1:8000`
- Health check: `http://127.0.0.1:8000/health` -> `{"status": "ok"}`
- Swagger API docs: `http://127.0.0.1:8000/docs` (OpenAPI JSON at `/openapi.json`)

`--env-file .env` loads `backend\.env` relative to the current directory (`backend/`). If the virtual environment was not activated, run the command with `..\.venv\Scripts\python.exe -m uvicorn app.main:app --env-file .env --reload`.

### 2. Frontend setup

Open **terminal 2** and install frontend dependencies:

```powershell
cd frontend
npm install
```

Configure the frontend environment file from the existing example (optional for local development):

```powershell
Copy-Item .env.example .env
```

The example values are empty (`VITE_API_BASE_URL=`, `VITE_WS_BASE_URL=`), which is the correct local setup: Vite proxies API and WebSocket requests to `http://127.0.0.1:8000`.

Start the frontend in **terminal 2** (from the `frontend/` directory you entered above):

```powershell
npm run dev
```

- Frontend URL: `http://localhost:5173` (Vite prints the exact URL)
- The Vite dev server proxies `/auth`, `/users`, `/conversations`, `/ws`, `/health`, `/docs`, and `/openapi.json` to `http://127.0.0.1:8000`, so no backend CORS configuration is needed locally.

Both the backend (terminal 1) and the frontend (terminal 2) must be running at the same time; stop each with `Ctrl+C`.

## Demo Accounts

The current local development database (`backend/chat.db`, gitignored) already contains these accounts:

| User | Email | Password |
|---|---|---|
| Alice | alice@example.com | 12345678 |
| Bob | bob@example.com | 12345678 |
| Charlie | charlie@example.com | 12345678 |

These are **public development/demo credentials**. Never reuse these credentials in production.

**Verification:** these accounts are **not seeded automatically**. The backend has no seeding or startup script; they exist only in the local, gitignored `backend/chat.db`. Their stored password hashes were checked against `12345678` and all three match. The same database also contains a few unrelated test accounts from earlier manual testing.

If `backend/chat.db` is deleted, replaced, or you start from a fresh installation, these accounts will not exist; register them (or additional accounts) through the application's registration page (`/register`). Any user can register additional accounts through the app.

## Project overview

StudyCircle is a real-time chat application with one-to-one and group messaging. Users register and sign in, discover other people, start direct conversations, create and manage groups, browse message history, and exchange messages live over native WebSockets.

## Features

- **Authentication** - registration, login, stateless JWT access tokens, session restoration, and protected routes.
- **User directory** - searchable list of other registered users (`GET /users`).
- **Direct conversations** - one-click start and automatic reuse of an existing direct chat between two users.
- **Group conversations** - create groups, add/remove members, admin permissions, and leaving groups.
- **Message history** - forward-cursor pagination with "Load more" in the UI.
- **Real-time messaging** - WebSocket-only message sending, canonical server-confirmed messages, and live broadcasts to all conversation members.
- **Reconnection and missed-message recovery** - automatic reconnect with exponential backoff and jitter, a fresh WebSocket ticket per attempt, REST history sync from the last known message ID, deduplication by server message ID, draft preservation, and no automatic resend of uncertain deliveries.

## Technology stack

- **Frontend:** React 19, Vite, JavaScript, Tailwind CSS v4, React Router, Lucide React.
- **Backend:** Python, FastAPI, SQLAlchemy 2.0, SQLite, Pydantic v2, Argon2id password hashing (`pwdlib[argon2]`), PyJWT.
- **Communication:** REST APIs and native WebSockets (no Socket.IO).
- **Testing:** Pytest for the backend; `oxlint` and `vite build` for the frontend.

## Architecture

- **Frontend (`frontend/`)** owns UI state, routing, authentication context, conversation/message API clients, and the WebSocket lifecycle. It stores the access token in `localStorage` (`studycircle_token`), never persists WebSocket tickets, and sends messages only through the WebSocket (not the REST message creation endpoint).
- **Backend (`backend/`)** owns authentication, authorization, conversation/membership rules, message validation and persistence, and the in-memory WebSocket connection manager. All user identity is derived from JWTs, never from client-supplied `user_id`/`sender_id`.
- **Database** is SQLite, with foreign key enforcement enabled per connection; tables are created at startup via `Base.metadata.create_all()`.
- **REST API** handles registration/login, the public user directory, conversation and membership management, message history, and short-lived WebSocket ticket issuance.
- **WebSocket** delivers real-time canonical messages after the database commit succeeds, including to the sender.

**How a message travels:** the browser opens `/ws/conversations/{id}?ticket=<ticket>` and waits for the `connected` ack, then syncs missed messages over REST from the last known message ID. When the user sends, the browser sends `{"type":"message","content":"..."}` over the WebSocket. The backend validates content and membership, commits the message, then broadcasts the canonical `message` event to every socket in the conversation. The frontend deduplicates and orders messages by server `id` and treats that broadcast as confirmation; the draft is cleared only on confirmation.

**Authentication and ticket flow:** `POST /auth/login` (or `/auth/register`) returns a bearer access token used on REST calls. Browsers cannot set custom `Authorization` headers on WebSocket handshakes, so the client calls `POST /auth/ws-ticket` with the bearer token to obtain a short-lived (60s) `scope="ws"` ticket, passed in the query string. Authentication and membership are checked before the handshake is accepted; WS tickets are rejected on REST endpoints and access tokens are rejected as WS tickets.

```mermaid
flowchart LR
  Browser[React + Vite Frontend] -->|REST Bearer token| API[FastAPI REST]
  Browser -->|WS handshake ticket| WS[FastAPI WebSocket]
  API --> DB[(SQLite)]
  WS --> DB
  WS -->|canonical message broadcast| Browser
  API -->|POST /auth/ws-ticket| Browser
```

## Project structure

```
.
|-- .gitignore
|-- README.md
|-- backend/
|   |-- .env                  # local configuration, gitignored
|   |-- .env.example
|   |-- README.md
|   |-- requirements.txt
|   |-- chat.db               # generated SQLite DB, gitignored
|   |-- app/
|   |   |-- main.py           # FastAPI app, lifespan, /health
|   |   |-- database.py       # engine, session factory, get_db, init_db
|   |   |-- models.py         # SQLAlchemy 2.0 ORM models
|   |   |-- schemas.py        # Pydantic v2 schemas
|   |   |-- auth/             # config, security, dependencies, routes
|   |   |-- routes/           # conversations, messages, users
|   |   |-- services/messages.py # shared persistence and response builder
|   |   `-- websockets/       # manager.py, routes.py
|   `-- tests/                # pytest suite (temporary SQLite DB)
`-- frontend/
    |-- .env                  # local configuration, gitignored
    |-- .env.example
    |-- .gitignore
    |-- .oxlintrc.json
    |-- README.md
    |-- index.html
    |-- package.json
    |-- package-lock.json
    |-- vite.config.js        # dev proxy to FastAPI
    |-- public/favicon.svg
    `-- src/
        |-- main.jsx, App.jsx, router.jsx, index.css
        |-- components/auth/  # ProtectedRoute, PublicOnlyRoute
        |-- components/layout/ # AppShell
        |-- context/          # AuthContext, ChatContext
        |-- hooks/            # useAuth, useChat
        |-- pages/            # LoginPage, RegisterPage, ChatPage, NotFoundPage
        |-- services/         # http, authApi, usersApi, conversationsApi,
        |                     # messagesApi, wsApi
        `-- utils/            # constants, cn, conversationUtils, formatDate
```

## Environment variables

**Backend** (loaded from `backend\.env` via `uvicorn ... --env-file .env` from `backend/`, or from the process environment). See `backend/.env.example`:

| Variable | Default | Notes |
|---|---|---|
| `JWT_SECRET_KEY` | *(required)* | Random secret, at least 32 characters. Generate with `python -c "import secrets; print(secrets.token_hex(32))"`. Never commit the real value. |
| `DATABASE_URL` | `sqlite:///./chat.db` | Relative to the current working directory (i.e. `backend/` when started there). |
| `JWT_ALGORITHM` | `HS256` | Only `HS256` is supported. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Positive integer; access-token lifetime. |

**Frontend** (Vite `VITE_` variables in `frontend\.env`, or set at build time). See `frontend/.env.example`:

| Variable | Default | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | empty | Optional API base URL; empty means same-origin/proxy. |
| `VITE_WS_BASE_URL` | empty | Optional WebSocket base URL (`ws://`/`wss://`); empty derives `ws://`/`wss://` from `window.location`. |

## API documentation

All REST endpoints except registration and login require `Authorization: Bearer <access_token>`.

| Method & path | Purpose |
|---|---|
| `POST /auth/register` | Register `{"username", "email", "password"}` |
| `POST /auth/login` | Login `{"email", "password"}` -> `access_token`, `expires_in` |
| `GET /auth/me` | Current user |
| `POST /auth/ws-ticket` | Issue short-lived `scope="ws"` ticket (`expires_in: 60`) |
| `GET /users` | Public user directory (excludes current user) |
| `POST /conversations/direct` | Create or reuse a direct chat `{"user_id"}` |
| `POST /conversations/group` | Create group `{"name", "member_ids"}` |
| `GET /conversations` | Caller's conversations with `member_count` |
| `GET /conversations/{id}` | Conversation details including `members` |
| `POST /conversations/{id}/members` | Admin-only group member add `{"user_id"}` |
| `DELETE /conversations/{id}/members/{user_id}` | Admin-only group member remove |
| `POST /conversations/{id}/leave` | Leave a group (last admin restriction applies) |
| `POST /conversations/{id}/messages` | REST message creation (also broadcasts over WS) |
| `GET /conversations/{id}/messages` | Paginated history (`limit` 1..200, optional `cursor` = last seen `id`) |
| `WS /ws/conversations/{id}?ticket=<ticket>` | Real-time conversation socket |

**WebSocket connection and message format:** connect with a fresh ticket from `POST /auth/ws-ticket`. The server first sends `{"type": "connected", "conversation_id": ..., "user_id": ...}`. Send `{"type": "message", "content": "..."}` (1-4000 chars, non-blank); unknown fields are rejected. The server broadcasts `{"type": "message", "message": { "id", "conversation_id", "sender_id", "sender": {"user_id", "username"}, "content", "created_at" }}` to all members including the sender. Recoverable issues arrive as `{"type": "error", "code": "...", "detail": "..."}`; fatal auth/membership/policy failures close with `1008`, oversized frames with `1009`. Inbound messages are rate-limited to 10 per 5 seconds per user.

**Important:** the frontend sends messages **only over the WebSocket**, not through `POST /conversations/{id}/messages`. That REST endpoint exists and broadcasts to WebSockets too, but the UI does not use it for sending.

See `backend/README.md` for full endpoint details, examples, error codes, and membership revalidation behavior.

## Testing instructions

Backend (all tests use a temporary SQLite database and never touch `chat.db`):

```powershell
cd backend
python -m pytest -q
```

Frontend:

```powershell
cd frontend
npm run lint
npm run build
```

Manual two-user testing requires two independent browser sessions (one normal, one incognito), both pointed at the running frontend and backend: register two accounts, start a direct chat, exchange messages in both directions, create a group and add the second user, refresh to verify persistence and history pagination, simulate a network interruption and reconnect, send while disconnected to check missed-message recovery and no duplicates, switch conversations and log out during reconnection, and verify a failed/uncertain send is never automatically resent.

## Deployment notes

The repository does not include a production reverse proxy, Docker, or cloud configuration. If you deploy it yourself:

- **Production environment variables (backend):** a strong random `JWT_SECRET_KEY` (never the demo/example value), a `DATABASE_URL` pointing at persistent storage (for SQLite, an absolute path or a mount point that survives restarts, writable by the backend process), and optionally non-default token lifetime via `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`. `JWT_ALGORITHM` only supports `HS256`.
- **Production environment variables (frontend):** Vite inlines `VITE_*` variables at build time. Build with `npm run build`; if the frontend and API are not served from the same origin, set `VITE_API_BASE_URL` to the public HTTPS API URL and `VITE_WS_BASE_URL` to the public `wss://` URL. When both are empty (default), the production frontend calls its own origin and derives `wss://` automatically under HTTPS, so a reverse proxy must forward `/auth`, `/users`, `/conversations`, `/ws`, `/health`, `/docs`, and `/openapi.json` to the backend on the same origin.
- **CORS:** the backend has no CORS middleware, so cross-origin browser requests fail by default; use a same-origin reverse proxy or add CORS for your deployed origin (not currently configured).
- **Static frontend:** the backend does not serve `frontend/dist`. Serve the built `frontend/dist` with a static server/reverse proxy and configure an SPA fallback to `index.html` for client-side routes such as `/conversations/...`. `vite preview` is suitable only for local preview.
- **Reverse proxy and TLS:** the proxy must forward HTTP and the WebSocket upgrade for `/ws/conversations/...` (preserving the query string) and terminate TLS so browsers can use `https://` and `wss://`.
- **Single worker:** the in-memory WebSocket `ConnectionManager` requires a single Uvicorn worker and a single backend instance. Do not use `--workers > 1` or multiple replicas without replacing the manager with an external broker.
- **Startup and schema:** there is no migration tool; `Base.metadata.create_all()` runs on startup and creates missing tables only. Schema changes require a manual migration strategy.
- **SQLite and persistence:** SQLite uses WAL mode; keep `chat.db` (plus its `-wal`/`-shm` files) on persistent storage and back it up. It fits local/small single-instance use, not high-concurrency production.
- **Logs and tickets:** WebSocket tickets are passed in the query string. Avoid access logging that records query strings (for example Uvicorn access logs), and always use `wss://` in production.
- **Health check:** `GET /health` is available for probes.

## AI Tools and External Resources

- **AI tools used:** the opencode CLI AI coding assistant (model: `deepseek/deepseek-v4.1-flash-1214`) was used during development to assist with implementing backend and frontend code, reviewing WebSocket reliability, and drafting documentation. 
- **External templates, tutorials, and repositories:**

## Limitations and design decisions

- **Single-worker deployment:** the WebSocket `ConnectionManager` is in-memory, so only a single Uvicorn worker is supported (`uvicorn app.main:app`, no `--workers > 1`). Multiple workers would require an external broadcast broker (e.g. Redis).
- **SQLite:** suitable for local development and single-instance deployment; not intended for high-concurrency production.
- **Stateless auth:** access tokens are not revocable and there is no refresh-token or logout endpoint; clearing the client token is the only client-side logout. WS tickets are short-lived (60s) and validated only at handshake.
- **No delivery guarantee for uncertain sends:** there is no client message ID and no server send acknowledgement. The frontend allows one pending send per conversation and treats the next canonical own message ID after the send as confirmation, but if a socket closes before confirmation the outcome is unknown. Drafts are preserved and messages are never auto-resent; check history before manually retrying.
- **No offline queue / no server-side unread state:** missed messages are recovered by REST cursor sync on (re)connect.
- **WebSocket ticket in query string:** avoid logging handshake query parameters in production (Uvicorn access logs include the query string); use `wss://` in production.
