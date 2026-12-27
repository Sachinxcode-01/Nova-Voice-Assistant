"""Standalone backend for Nova Android (for you & your friends).

Deploy anywhere: Render, Railway, Fly.io, DigitalOcean, or Docker.
Features:
- GET  /health              — uptime check & configured providers
- POST /api/livekit/token   — mints short-lived LiveKit HS256 JWTs (keeps LIVEKIT_API_SECRET off phones)
- POST /api/chat            — multi-provider AI proxy (Gemini -> OpenRouter -> Groq) with failover
- Optional NOVA_ACCESS_PIN  — restricts access to you and your friends
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

log = logging.getLogger("nova_backend")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Nova Mobile Backend", version="2.1.0")

_cors_env = os.getenv("NOVA_CORS_ORIGINS", "*").strip()
_cors_origins = ["*"] if _cors_env in ("", "*") else [o.strip() for o in _cors_env.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

GEMINI_FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-flash-latest",
]


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _require_access(
    request: Request,
    pin_header: str | None = None,
    pin_body: str = "",
) -> None:
    """Enforce NOVA_ACCESS_PIN using constant-time comparison (fail-closed when NOVA_REQUIRE_AUTH=1)."""
    expected_pin = _env("NOVA_ACCESS_PIN")
    require_auth = _env("NOVA_REQUIRE_AUTH").lower() in ("1", "true", "yes", "on")
    if not expected_pin:
        if require_auth:
            raise HTTPException(
                status_code=503,
                detail="Server misconfigured: NOVA_REQUIRE_AUTH is enabled but NOVA_ACCESS_PIN is unset.",
            )
        return
    supplied_pin = (pin_header or request.headers.get("x-nova-pin") or pin_body or "").strip()
    if not supplied_pin or not hmac.compare_digest(supplied_pin, expected_pin):
        raise HTTPException(status_code=401, detail="Invalid or missing access PIN.")


class TokenRequest(BaseModel):
    room: str = Field(default="nova-friends-room", max_length=80)
    identity: str = Field(default="", max_length=80)
    name: str = Field(default="Nova Friend", max_length=80)
    pin: str = Field(default="", max_length=64)


class ChatMessage(BaseModel):
    role: str = Field(default="user", max_length=20)
    text: str = Field(default="", max_length=12000)


class ChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=12000)
    system: str = Field(default="You are Nova, a concise, helpful Android AI assistant.")
    preferred_provider: str = Field(default="gemini")
    image_base64: str | None = None
    image_mime: str = "image/jpeg"
    history: list[ChatMessage] = Field(default_factory=list, max_length=30)
    pin: str = ""


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "nova-mobile-backend",
        "version": app.version,
        "livekit_configured": bool(
            _env("LIVEKIT_URL") and _env("LIVEKIT_API_KEY") and _env("LIVEKIT_API_SECRET")
        ),
        "providers": {
            "gemini": bool(_env("GOOGLE_API_KEY") or _env("GEMINI_API_KEY")),
            "openrouter": bool(_env("OPENROUTER_API_KEY")),
            "groq": bool(_env("GROQ_API_KEY")),
        },
        "pin_protected": bool(_env("NOVA_ACCESS_PIN")),
    }


def _mint_livekit_jwt(
    *,
    api_key: str,
    api_secret: str,
    room: str,
    identity: str,
    name: str,
    ttl_s: int = 3600,
) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": api_key,
        "sub": identity,
        "name": name,
        "nbf": now - 10,
        "exp": now + ttl_s,
        "video": {
            "room": room,
            "roomJoin": True,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    signing_input = (
        f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}."
        f"{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    )
    sig = hmac.new(api_secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


@app.post("/api/livekit/token")
async def create_livekit_token(
    req: TokenRequest,
    request: Request,
    x_nova_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_access(request, x_nova_pin, req.pin)
    url = _env("LIVEKIT_URL")
    api_key = _env("LIVEKIT_API_KEY")
    api_secret = _env("LIVEKIT_API_SECRET")
    if not (url and api_key and api_secret):
        raise HTTPException(status_code=503, detail="LiveKit env vars not configured on server.")

    identity = req.identity.strip() or f"user-{secrets.token_hex(4)}"
    name = req.name.strip() or identity
    room = req.room.strip() or "nova-friends-room"
    token = _mint_livekit_jwt(
        api_key=api_key,
        api_secret=api_secret,
        room=room,
        identity=identity,
        name=name,
    )
    return {"ok": True, "url": url, "room": room, "identity": identity, "token": token}


async def _call_gemini(
    client: httpx.AsyncClient,
    api_key: str,
    prompt: str,
    system: str,
    image_base64: str | None,
    image_mime: str,
    history: list[ChatMessage] | None = None,
) -> tuple[str, str]:
    contents: list[dict[str, Any]] = []
    for item in (history or [])[-14:]:
        text = item.text.strip()
        if not text:
            continue
        role = "model" if item.role.lower() in ("assistant", "model") else "user"
        contents.append({"role": role, "parts": [{"text": text}]})
    parts: list[dict[str, Any]] = [{"text": prompt}]
    if image_base64:
        parts.append({"inlineData": {"mimeType": image_mime, "data": image_base64}})
    contents.append({"role": "user", "parts": parts})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    last_err = "No Gemini model succeeded"
    for model_id in GEMINI_FALLBACK_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
        try:
            resp = await client.post(url, headers=headers, json=body, timeout=30.0)
        except httpx.HTTPError as exc:
            last_err = f"{model_id} network error: {exc}"
            continue
        if resp.status_code == 200:
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                return "No response returned.", model_id
            out_parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(
                str(p.get("text") or "")
                for p in out_parts
                if not p.get("thought")
            ).strip()
            return text or "No response returned.", model_id
        last_err = f"{model_id} HTTP {resp.status_code}: {resp.text[:160]}"
        if resp.status_code not in (404, 429, 500, 503):
            break
    raise RuntimeError(last_err)


async def _call_openai_compat(
    client: httpx.AsyncClient,
    endpoint: str,
    api_key: str,
    model: str,
    prompt: str,
    system: str,
    image_base64: str | None,
    image_mime: str,
    history: list[ChatMessage] | None = None,
) -> tuple[str, str]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for item in (history or [])[-14:]:
        text = item.text.strip()
        if not text:
            continue
        role = "assistant" if item.role.lower() in ("assistant", "model") else "user"
        messages.append({"role": role, "content": text})
    user_content: Any = (
        [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{image_base64}"}},
        ]
        if image_base64
        else prompt
    )
    messages.append({"role": "user", "content": user_content})
    resp = await client.post(
        endpoint,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": model, "messages": messages},
        timeout=30.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
    data = resp.json()
    text = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    return text or "No response returned.", model


@app.post("/api/chat")
async def chat_proxy(
    req: ChatRequest,
    request: Request,
    x_nova_pin: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_access(request, x_nova_pin, req.pin)
    gemini_key = _env("GOOGLE_API_KEY") or _env("GEMINI_API_KEY")
    openrouter_key = _env("OPENROUTER_API_KEY")
    groq_key = _env("GROQ_API_KEY")

    order = [p for p in ["gemini", "openrouter", "groq"] if (
        (p == "gemini" and gemini_key)
        or (p == "openrouter" and openrouter_key)
        or (p == "groq" and groq_key and not req.image_base64)
    )]
    if req.preferred_provider in order:
        order.remove(req.preferred_provider)
        order.insert(0, req.preferred_provider)
    if not order:
        raise HTTPException(status_code=503, detail="No AI provider API keys configured on server.")

    errors: list[str] = []
    start = time.time()
    async with httpx.AsyncClient() as client:
        for provider in order:
            try:
                if provider == "gemini":
                    text, model = await _call_gemini(client, gemini_key, req.prompt, req.system, req.image_base64, req.image_mime, req.history)
                elif provider == "openrouter":
                    text, model = await _call_openai_compat(
                        client,
                        "https://openrouter.ai/api/v1/chat/completions",
                        openrouter_key,
                        _env("OPENROUTER_MODEL", "google/gemini-2.5-flash"),
                        req.prompt,
                        req.system,
                        req.image_base64,
                        req.image_mime,
                        req.history,
                    )
                else:
                    text, model = await _call_openai_compat(
                        client,
                        "https://api.groq.com/openai/v1/chat/completions",
                        groq_key,
                        _env("GROQ_MODEL", "llama-3.3-70b-versatile"),
                        req.prompt,
                        req.system,
                        None,
                        req.image_mime,
                        req.history,
                    )
                return {
                    "ok": True,
                    "text": text,
                    "provider": provider,
                    "model": model,
                    "latency_ms": int((time.time() - start) * 1000),
                }
            except Exception as exc:
                errors.append(f"{provider}: {exc}")

    raise HTTPException(status_code=502, detail=" | ".join(errors))
