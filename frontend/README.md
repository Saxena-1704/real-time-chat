# StudyCircle Frontend

React + Vite frontend for StudyCircle. See the root `README.md` for full setup, architecture, and API documentation.

## Stack
- React + Vite (JavaScript)
- Tailwind CSS
- React Router
- Lucide React

## Development

```bash
npm install
npm run dev
```

The Vite dev server proxies `/auth`, `/users`, `/conversations`, `/ws`, `/health`, `/docs`, and `/openapi.json` to `http://127.0.0.1:8000` by default, so the frontend can run same-origin against the existing FastAPI backend without backend CORS changes.

## Environment

Copy `.env.example` to `.env` if needed.

- `VITE_API_BASE_URL` — optional API base URL (empty = same-origin/proxy)
- `VITE_WS_BASE_URL` — optional WS base URL (empty = derive from current location)

## Build

```bash
npm run build
npm run preview
```
