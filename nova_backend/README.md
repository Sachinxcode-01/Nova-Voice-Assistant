# Nova Mobile Backend

Lightweight FastAPI backend for **Nova AI Android** (for you & your friends).

## Endpoints
- `GET /health` — uptime check and configured providers
- `POST /api/livekit/token` — mints short-lived LiveKit HS256 JWTs
- `POST /api/chat` — AI proxy: Gemini → OpenRouter → Groq with failover & conversation history

## Environment variables
| Key | Purpose |
|-----|---------|
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | LiveKit Cloud credentials |
| `GOOGLE_API_KEY` | Gemini API key (or `OPENROUTER_API_KEY` / `GROQ_API_KEY`) |
| `NOVA_ACCESS_PIN` | Optional shared PIN to restrict access |
| `NOVA_CORS_ORIGINS` | Optional comma-separated CORS origins (default `*`) |

## Run Locally
```bash
cd nova_backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

## Deploy to Render / Railway / Docker
- **Render:** Blueprint (`render.yaml`) or Web Service (Docker), set env vars above.
- **Railway:** connect repo, root directory `nova_backend`, set env vars above.
- **Docker:** `docker build -t nova-backend . && docker run -p 8080:8080 --env-file .env nova-backend`
