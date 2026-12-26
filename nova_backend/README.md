# Nova Mobile Backend (Deploy Anywhere)

Lightweight FastAPI backend for **Nova AI Android** (for you & your friends — no PC `agent.py` required).

## Endpoints
- `GET /health` — check server & configured providers
- `POST /api/livekit/token` — mints short-lived LiveKit HS256 JWTs (`{"room":"...","name":"...","pin":"..."}`)
- `POST /api/chat` — multi-provider AI proxy (**Gemini → OpenRouter → Groq**) with automatic `404`/`429`/`503` failover

## Run Locally
```bash
cd nova_backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8080
```

## Deploy to Render (Free)
1. Push `nova_backend/` to GitHub.
2. On [Render](https://render.com), choose **New → Blueprint** (uses `render.yaml`) or **Web Service (Docker)**.
3. Set env vars: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `GOOGLE_API_KEY`, optional `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `NOVA_ACCESS_PIN`.
4. Copy the live HTTPS URL into **Nova AI Android → Settings → System → Backend URL**.

## Deploy to Railway / Fly.io / VPS
- **Railway:** connect repo, root directory `nova_backend`, set the env vars above.
- **Docker:** `docker build -t nova-backend . && docker run -p 8080:8080 --env-file .env nova-backend`
