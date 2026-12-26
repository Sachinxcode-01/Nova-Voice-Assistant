# Nova Mobile Backend (Production Google Sign-In)

Lightweight FastAPI backend for **Nova AI Android**. Every user must sign in with Google before using Nova's backend endpoints.

## Endpoints
- `GET /health` — check server, Google auth and configured providers
- `GET /api/auth/config` — public Google Web Client ID and whether sign-in is required
- `POST /api/auth/google` — verify a Google ID token (`{"id_token":"..."}`) or OAuth code (`{"code":"...","redirect_uri":"..."}`); returns `session_token` + user
- `GET /api/auth/me` — current Google user (`Authorization: Bearer <session_token>`)
- `POST /api/auth/logout` — acknowledge sign-out
- `POST /api/livekit/token` — LiveKit JWT (**requires Google session**)
- `POST /api/chat` — AI proxy: Gemini → OpenRouter → Groq (**requires Google session**)

## Required environment variables
| Key | Purpose |
|-----|---------|
| `GOOGLE_WEB_CLIENT_ID` | Web OAuth Client ID ending in `.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | Web OAuth Client Secret (auth-code exchange + session fallback) |
| `NOVA_SESSION_SECRET` | Long random secret to sign Nova session tokens |
| `NOVA_REQUIRE_GOOGLE_AUTH` | `1` to force Google sign-in (default: on when client ID is set) |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | LiveKit Cloud credentials |
| `GOOGLE_API_KEY` | Gemini API key (or `OPENROUTER_API_KEY` / `GROQ_API_KEY`) |

## Run Locally
```bash
cd nova_backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

## Deploy to Render
1. Push `nova_backend/` to GitHub.
2. On Render, choose **New → Blueprint** (uses `render.yaml`) or **Web Service (Docker)**.
3. Set the env vars above (Render generates `NOVA_SESSION_SECRET`).
4. Copy the live HTTPS URL into the Android app `NOVA_BACKEND_URL` and rebuild the APK.

## Google Cloud Console setup
1. Create an **Android OAuth client**: package `com.nova.assistant` + your signing SHA-1.
2. Create a **Web application OAuth client** in the same project.
3. Put the Web Client ID in `GOOGLE_WEB_CLIENT_ID` (server) and `GOOGLE_WEB_CLIENT_ID` (Android build).
4. Put the Web Client Secret in `GOOGLE_CLIENT_SECRET` (server only, never in the APK).

## Deploy to Railway / Fly.io / Docker
- **Railway:** connect repo, root directory `nova_backend`, set the env vars above.
- **Docker:** `docker build -t nova-backend . && docker run -p 8080:8080 --env-file .env nova-backend`
