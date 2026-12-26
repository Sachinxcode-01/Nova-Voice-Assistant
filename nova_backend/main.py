"""Standalone, platform-agnostic backend for Nova Android (for you & your friends).

Deploy anywhere: Render, Railway, Fly.io, DigitalOcean, or Docker.
Features:
- GET  /health              — uptime check
- POST /api/livekit/token   — mints short-lived LiveKit HS256 JWTs (keeps LIVEKIT_API_SECRET off phones)
- POST /api/chat            — multi-provider AI proxy (Gemini -> OpenRouter -> Groq) with 404/429/503 failover
- Optional NOVA_ACCESS_PIN  — restricts access to you and your friends only
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Nova Mobile Backend", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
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


def _check_pin(pin_header: Optional[str], pin_body: str = "") -> None:
    expected = os.getenv("NOVA_ACCESS_PIN", "").strip()
    if not expected:
        return
    supplied = (pin_header or pin_body or "").strip()
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing access PIN.")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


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
    signing_input = f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    sig = hmac.new(api_secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(sig)}"


class TokenRequest(BaseModel):
    room: str = Field(default="nova-friends-room", max_length=80)
    identity: str = Field(default="", max_length=80)
    name: str = Field(default="Nova Friend", max_length=80)
    pin: str = Field(default="", max_length=64)


class ChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=12000)
    system: str = Field(default="You are Nova, a concise, helpful Android AI assistant.")
    preferred_provider: str = Field(default="gemini")
    image_base64: Optional[str] = None
    image_mime: str = "image/jpeg"
    pin: str = ""


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "service": "nova-mobile-backend",
        "livekit_configured": bool(
            os.getenv("LIVEKIT_URL", "").strip()
            and os.getenv("LIVEKIT_API_KEY", "").strip()
            and os.getenv("LIVEKIT_API_SECRET", "").strip()
        ),
        "providers": {
            "gemini": bool(os.getenv("GOOGLE_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()),
            "openrouter": bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
            "groq": bool(os.getenv("GROQ_API_KEY", "").strip()),
        },
        "pin_protected": bool(os.getenv("NOVA_ACCESS_PIN", "").strip()),
    }


@app.post("/api/livekit/token")
async def create_livekit_token(
    req: TokenRequest,
    x_nova_pin: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _check_pin(x_nova_pin, req.pin)
    url = os.getenv("LIVEKIT_URL", "").strip()
    api_key = os.getenv("LIVEKIT_API_KEY", "").strip()
    api_secret = os.getenv("LIVEKIT_API_SECRET", "").strip()
    if not (url and api_key and api_secret):
        raise HTTPException(status_code=503, detail="LiveKit env vars not configured on server.")

    identity = req.identity.strip() or f"user-{secrets.token_hex(4)}"
    token = _mint_livekit_jwt(
        api_key=api_key,
        api_secret=api_secret,
        room=req.room.strip() or "nova-friends-room",
        identity=identity,
        name=req.name.strip() or identity,
    )
    return {"ok": True, "url": url, "room": req.room, "identity": identity, "token": token}


async def _call_gemini(
    client: httpx.AsyncClient,
    api_key: str,
    prompt: str,
    system: str,
    image_base64: Optional[str],
    image_mime: str,
) -> tuple[str, str]:
    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if image_base64:
        parts.append({"inlineData": {"mimeType": image_mime, "data": image_base64}})
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
    }
    last_err = "No Gemini model succeeded"
    for model_id in GEMINI_FALLBACK_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
        resp = await client.post(url, json=body, timeout=30.0)
        if resp.status_code == 200:
            data = resp.json()
            cands = data.get("candidates") or []
            if not cands:
                return "No response returned.", model_id
            out_parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(str(p.get("text") or "") for p in out_parts).strip()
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
    image_base64: Optional[str],
    image_mime: str,
) -> tuple[str, str]:
    user_content: Any = (
        [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{image_base64}"}},
        ]
        if image_base64
        else prompt
    )
    resp = await client.post(
        endpoint,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
        },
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
    x_nova_pin: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _check_pin(x_nova_pin, req.pin)
    gemini_key = os.getenv("GOOGLE_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()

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

    errors: List[str] = []
    start = time.time()
    async with httpx.AsyncClient() as client:
        for provider in order:
            try:
                if provider == "gemini":
                    text, model = await _call_gemini(client, gemini_key, req.prompt, req.system, req.image_base64, req.image_mime)
                elif provider == "openrouter":
                    text, model = await _call_openai_compat(
                        client,
                        "https://openrouter.ai/api/v1/chat/completions",
                        openrouter_key,
                        os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash"),
                        req.prompt,
                        req.system,
                        req.image_base64,
                        req.image_mime,
                    )
                else:
                    text, model = await _call_openai_compat(
                        client,
                        "https://api.groq.com/openai/v1/chat/completions",
                        groq_key,
                        os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                        req.prompt,
                        req.system,
                        None,
                        req.image_mime,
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
