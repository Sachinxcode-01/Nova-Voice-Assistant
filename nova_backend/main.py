"""Production backend for Nova Android (for you & your friends).

Deploy anywhere: Render, Railway, Fly.io, DigitalOcean, or Docker.
Features:
- GET  /health              — uptime check
- GET  /api/auth/config     — public Google client id + whether sign-in is required
- POST /api/auth/google     — verifies a Google ID token (or OAuth code) server-side,
                              stores the user, and returns a signed Nova session token
- POST /api/auth/refresh    — slides a still-valid session token forward (fresh TTL)
- GET  /api/auth/me         — returns the signed-in Google user for a session token
- POST /api/auth/logout     — client-side session discard acknowledgement
- POST /api/livekit/token   — mints short-lived LiveKit HS256 JWTs (requires Google session)
- POST /api/chat            — multi-provider AI proxy (Gemini -> OpenRouter -> Groq) with failover
                              (requires Google session)

Production notes:
- Google ID tokens are verified with Google's tokeninfo endpoint (signature, expiry,
  issuer, email_verified and audience checked on the server).
- Set GOOGLE_WEB_CLIENT_ID (required) and GOOGLE_CLIENT_SECRET (for auth-code exchange).
- Set NOVA_SESSION_SECRET to a long random value so sessions survive restarts.
- Set NOVA_REQUIRE_GOOGLE_AUTH=1 (default when GOOGLE_WEB_CLIENT_ID is set) to require
  every user to sign in with Google before calling /api/chat or /api/livekit/token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

log = logging.getLogger("nova_backend")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Nova Mobile Backend", version="2.0.0")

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

GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
_DB_INIT_LOCK = threading.Lock()
_DB_READY = False


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------
def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _google_client_id() -> str:
    return _env("GOOGLE_WEB_CLIENT_ID") or _env("GOOGLE_CLIENT_ID")


def _allowed_audiences() -> List[str]:
    ids: List[str] = []
    for key in ("GOOGLE_WEB_CLIENT_ID", "GOOGLE_CLIENT_ID", "GOOGLE_ALLOWED_CLIENT_IDS"):
        raw = _env(key)
        if not raw:
            continue
        for part in raw.split(","):
            part = part.strip()
            if part and part not in ids:
                ids.append(part)
    return ids


def _google_auth_required() -> bool:
    explicit = _env("NOVA_REQUIRE_GOOGLE_AUTH").lower()
    if explicit in ("1", "true", "yes", "on"):
        return True
    if explicit in ("0", "false", "no", "off"):
        return False
    return bool(_google_client_id())


def _session_secret() -> bytes:
    explicit = _env("NOVA_SESSION_SECRET")
    if explicit:
        return explicit.encode("utf-8")
    # Fall back to a value derived from the client secret so tokens stay valid
    # across restarts; otherwise use a per-process ephemeral secret.
    client_secret = _env("GOOGLE_CLIENT_SECRET")
    if client_secret:
        return f"nova-session-{client_secret}".encode("utf-8")
    return _EPHEMERAL_SECRET.encode("utf-8")


def _session_ttl() -> int:
    try:
        return max(300, int(_env("NOVA_SESSION_TTL_SECONDS", str(30 * 24 * 3600))))
    except ValueError:
        return 30 * 24 * 3600


# ---------------------------------------------------------------------------
# User store (SQLite)
# ---------------------------------------------------------------------------
def _db_path() -> str:
    return _env("NOVA_DB_PATH") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "nova_backend.db")


def _connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    global _DB_READY
    if _DB_READY:
        return
    with _DB_INIT_LOCK:
        if _DB_READY:
            return
        db_dir = os.path.dirname(os.path.abspath(_db_path()))
        os.makedirs(db_dir, exist_ok=True)
        with _connect_db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    sub TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    name TEXT NOT NULL DEFAULT '',
                    picture TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    last_login_at INTEGER NOT NULL,
                    login_count INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sub TEXT NOT NULL,
                    email TEXT NOT NULL,
                    ip TEXT NOT NULL DEFAULT '',
                    user_agent TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()
        _DB_READY = True


def _upsert_user(claims: Dict[str, Any], ip: str = "", user_agent: str = "") -> Dict[str, Any]:
    _init_db()
    now = int(time.time())
    with _connect_db() as conn:
        existing = conn.execute("SELECT * FROM users WHERE sub = ?", (claims["sub"],)).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO users (sub, email, name, picture, created_at, last_login_at, login_count) VALUES (?, ?, ?, ?, ?, ?, 1)",
                (claims["sub"], claims["email"], claims["name"], claims["picture"], now, now),
            )
            login_count = 1
            created_at = now
        else:
            conn.execute(
                "UPDATE users SET email = ?, name = ?, picture = ?, last_login_at = ?, login_count = login_count + 1 WHERE sub = ?",
                (claims["email"], claims["name"], claims["picture"], now, claims["sub"]),
            )
            login_count = int(existing["login_count"]) + 1
            created_at = int(existing["created_at"])
        conn.execute(
            "INSERT INTO auth_events (sub, email, ip, user_agent, created_at) VALUES (?, ?, ?, ?, ?)",
            (claims["sub"], claims["email"], ip[:80], user_agent[:300], now),
        )
        conn.commit()
    return {
        "sub": claims["sub"],
        "email": claims["email"],
        "name": claims["name"],
        "picture": claims["picture"],
        "createdAt": created_at,
        "lastLoginAt": now,
        "loginCount": login_count,
    }


# ---------------------------------------------------------------------------
# JWT helpers (HS256, stdlib only)
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _encode_jwt(payload: Dict[str, Any], secret: bytes) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    seg_h = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    seg_p = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{seg_h}.{seg_p}".encode("ascii")
    sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return f"{seg_h}.{seg_p}.{_b64url(sig)}"


def _decode_jwt(token: str, secret: bytes, grace_seconds: int = 0) -> Optional[Dict[str, Any]]:
    try:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return None
        header = json.loads(_b64url_decode(parts[0]))
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        expected_sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url(expected_sig), parts[2]):
            return None
        payload = json.loads(_b64url_decode(parts[1]))
        if not isinstance(payload, dict):
            return None
        now = int(time.time())
        if int(payload.get("exp", 0)) <= now - grace_seconds:
            return None
        if int(payload.get("nbf", 0)) > now + 30:
            return None
        return payload
    except Exception:
        return None


def _mint_session_token(user: Dict[str, Any]) -> tuple[str, int]:
    now = int(time.time())
    ttl = _session_ttl()
    payload = {
        "iss": "nova-backend",
        "aud": "nova-android",
        "sub": user["sub"],
        "email": user["email"],
        "name": user["name"],
        "picture": user["picture"],
        "iat": now,
        "nbf": now - 5,
        "exp": now + ttl,
        "jti": secrets.token_hex(12),
    }
    return _encode_jwt(payload, _session_secret()), ttl


# ---------------------------------------------------------------------------
# Google token verification
# ---------------------------------------------------------------------------
async def _verify_google_id_token(id_token: str) -> Dict[str, Any]:
    raw = (id_token or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Missing Google ID token.")

    expected_audiences = _allowed_audiences()
    if not expected_audiences:
        raise HTTPException(
            status_code=503,
            detail="Server is missing GOOGLE_WEB_CLIENT_ID configuration.",
        )

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                GOOGLE_TOKENINFO_URL,
                params={"id_token": raw},
                timeout=10.0,
            )
    except httpx.HTTPError as exc:
        log.warning("Google tokeninfo request failed: %s", exc)
        raise HTTPException(status_code=503, detail="Could not reach Google to verify sign-in.")

    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired Google ID token.")

    try:
        data = resp.json()
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid Google token response.")

    aud = str(data.get("aud") or "").strip()
    if aud not in expected_audiences:
        raise HTTPException(status_code=401, detail="Google token was issued for a different app.")

    iss = str(data.get("iss") or "").strip()
    if iss not in GOOGLE_ISSUERS:
        raise HTTPException(status_code=401, detail="Google token issuer is not trusted.")

    try:
        exp = int(data.get("exp", 0))
    except Exception:
        exp = 0
    if exp <= int(time.time()):
        raise HTTPException(status_code=401, detail="Google ID token has expired. Sign in again.")

    if str(data.get("email_verified", "")).strip().lower() not in ("true", "1"):
        raise HTTPException(status_code=403, detail="Google account email is not verified.")

    sub = str(data.get("sub") or "").strip()
    email = str(data.get("email") or "").strip()
    if not sub or not email:
        raise HTTPException(status_code=401, detail="Google token is missing account details.")

    picture = str(data.get("picture") or "").strip()
    if not picture.lower().startswith("https://"):
        picture = ""
    name = str(data.get("name") or "").strip() or email.split("@", 1)[0]

    return {"sub": sub, "email": email, "name": name, "picture": picture}


async def _exchange_google_code(code: str, redirect_uri: str) -> str:
    client_id = _google_client_id()
    client_secret = _env("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=503,
            detail="Server is missing GOOGLE_WEB_CLIENT_ID / GOOGLE_CLIENT_SECRET.",
        )
    if not redirect_uri.strip():
        raise HTTPException(status_code=400, detail="redirect_uri is required.")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code.strip(),
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri.strip(),
                    "grant_type": "authorization_code",
                },
                timeout=10.0,
            )
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Could not reach Google to exchange the code.")
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Google authorization code exchange failed.")
    data = resp.json()
    id_token = str(data.get("id_token") or "").strip()
    if not id_token:
        raise HTTPException(status_code=401, detail="Google did not return an ID token.")
    return id_token


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def _bearer_token(request: Request) -> str:
    raw = (request.headers.get("authorization") or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


async def _require_access(
    request: Request,
    pin_header: Optional[str] = None,
    pin_body: str = "",
) -> Optional[Dict[str, Any]]:
    """Allow a verified Google session token, or a matching NOVA_ACCESS_PIN when configured."""
    expected_pin = _env("NOVA_ACCESS_PIN")
    supplied_pin = (pin_header or pin_body or "").strip()
    token = _bearer_token(request)

    if token:
        claims = _decode_jwt(token, _session_secret())
        if claims and claims.get("iss") == "nova-backend":
            return claims
        if not (expected_pin and supplied_pin and hmac.compare_digest(supplied_pin, expected_pin)):
            raise HTTPException(status_code=401, detail="Session expired or invalid. Sign in again.")
        return None

    if expected_pin and supplied_pin and hmac.compare_digest(supplied_pin, expected_pin):
        return None

    if _google_auth_required():
        if not _allowed_audiences() and not expected_pin:
            raise HTTPException(
                status_code=503,
                detail="Google sign-in is required but the server is not configured.",
            )
        raise HTTPException(status_code=401, detail="Google sign-in or valid access PIN required.")

    if expected_pin:
        raise HTTPException(status_code=401, detail="Invalid or missing access PIN.")
    return None


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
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
    image_base64: Optional[str] = None
    image_mime: str = "image/jpeg"
    history: List[ChatMessage] = Field(default_factory=list, max_length=30)
    pin: str = ""


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(default="", max_length=4096)
    code: str = Field(default="", max_length=4096)
    redirect_uri: str = Field(default="", max_length=512)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def _on_startup() -> None:
    try:
        _init_db()
    except Exception as exc:  # pragma: no cover
        log.warning("Could not initialise user database: %s", exc)
    if not _env("NOVA_SESSION_SECRET"):
        log.warning("NOVA_SESSION_SECRET is not set; sessions use a derived/ephemeral secret.")


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "service": "nova-mobile-backend",
        "version": app.version,
        "db_ready": _DB_READY,
        "livekit_configured": bool(
            _env("LIVEKIT_URL") and _env("LIVEKIT_API_KEY") and _env("LIVEKIT_API_SECRET")
        ),
        "google_auth": {
            "configured": bool(_allowed_audiences()),
            "required": _google_auth_required(),
            "client_secret_configured": bool(_env("GOOGLE_CLIENT_SECRET")),
        },
        "providers": {
            "gemini": bool(_env("GOOGLE_API_KEY") or _env("GEMINI_API_KEY")),
            "openrouter": bool(_env("OPENROUTER_API_KEY")),
            "groq": bool(_env("GROQ_API_KEY")),
        },
        "pin_protected": bool(_env("NOVA_ACCESS_PIN")),
    }


@app.get("/api/auth/config")
async def auth_config() -> Dict[str, Any]:
    return {
        "ok": True,
        "google_login_required": _google_auth_required(),
        "pin_fallback_enabled": bool(_env("NOVA_ACCESS_PIN")),
        "google_web_client_id": _google_client_id(),
        "google_configured": bool(_allowed_audiences()),
    }


@app.post("/api/auth/google")
async def google_sign_in(req: GoogleAuthRequest, request: Request) -> Dict[str, Any]:
    id_token = req.id_token.strip()
    if not id_token and req.code.strip():
        id_token = await _exchange_google_code(req.code, req.redirect_uri)
    if not id_token:
        raise HTTPException(status_code=400, detail="Send id_token or an OAuth code.")

    claims = await _verify_google_id_token(id_token)
    client_ip = request.client.host if request.client else ""
    user_agent = request.headers.get("user-agent", "")
    # Never fail a verified Google sign-in just because ephemeral SQLite storage is unwritable.
    try:
        user = _upsert_user(claims, ip=client_ip, user_agent=user_agent)
    except Exception as exc:
        log.warning("Could not persist user %s to SQLite: %s", claims.get("sub"), exc)
        user = dict(claims)
    session_token, ttl = _mint_session_token(user)
    log.info("Google sign-in verified for %s", user["email"])
    return {
        "ok": True,
        "token_type": "Bearer",
        "session_token": session_token,
        "expires_in": ttl,
        "user": {
            "sub": user["sub"],
            "email": user["email"],
            "name": user["name"],
            "picture": user["picture"],
        },
    }


_REFRESH_GRACE_SECONDS = 7 * 24 * 3600  # allow sliding a just-expired session forward


def _lookup_user(sub: str) -> Optional[Dict[str, str]]:
    """Returns stored profile fields for a user, or None if the DB is unavailable."""
    try:
        _init_db()
        with _connect_db() as conn:
            row = conn.execute(
                "SELECT email, name, picture FROM users WHERE sub = ?", (sub,)
            ).fetchone()
        if row is None:
            return None
        return {
            "email": str(row["email"] or ""),
            "name": str(row["name"] or ""),
            "picture": str(row["picture"] or ""),
        }
    except Exception as exc:
        log.warning("Could not load user %s from SQLite: %s", sub, exc)
        return None


@app.post("/api/auth/refresh")
async def auth_refresh(request: Request) -> Dict[str, Any]:
    """Slides a still-valid (or recently expired) Nova session token forward with a fresh TTL."""
    token = _bearer_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Missing session token.")
    claims = _decode_jwt(token, _session_secret(), grace_seconds=_REFRESH_GRACE_SECONDS)
    if not claims or claims.get("iss") != "nova-backend":
        raise HTTPException(status_code=401, detail="Session expired or invalid. Sign in again.")

    user = {
        "sub": str(claims.get("sub", "")).strip(),
        "email": str(claims.get("email", "")).strip(),
        "name": str(claims.get("name", "")).strip(),
        "picture": str(claims.get("picture", "")).strip(),
    }
    if not user["sub"] or not user["email"]:
        raise HTTPException(status_code=401, detail="Session is missing account details. Sign in again.")

    stored = _lookup_user(user["sub"])
    if stored:
        user["email"] = stored["email"] or user["email"]
        user["name"] = stored["name"] or user["name"]
        user["picture"] = stored["picture"] or user["picture"]

    session_token, ttl = _mint_session_token(user)
    return {
        "ok": True,
        "token_type": "Bearer",
        "session_token": session_token,
        "expires_in": ttl,
        "user": user,
    }


@app.get("/api/auth/me")
async def auth_me(request: Request) -> Dict[str, Any]:
    claims = await _require_access(request)
    if claims is None:
        raise HTTPException(status_code=401, detail="Google sign-in required.")
    return {
        "ok": True,
        "user": {
            "sub": claims.get("sub", ""),
            "email": claims.get("email", ""),
            "name": claims.get("name", ""),
            "picture": claims.get("picture", ""),
        },
    }


@app.post("/api/auth/logout")
async def auth_logout() -> Dict[str, Any]:
    return {"ok": True}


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
    x_nova_pin: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    claims = await _require_access(request, x_nova_pin, req.pin)
    url = _env("LIVEKIT_URL")
    api_key = _env("LIVEKIT_API_KEY")
    api_secret = _env("LIVEKIT_API_SECRET")
    if not (url and api_key and api_secret):
        raise HTTPException(status_code=503, detail="LiveKit env vars not configured on server.")

    identity = (
        (claims or {}).get("sub", "").strip()
        or req.identity.strip()
        or f"user-{secrets.token_hex(4)}"
    )
    name = (claims or {}).get("name", "").strip() or req.name.strip() or identity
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
    image_base64: Optional[str],
    image_mime: str,
    history: Optional[List[ChatMessage]] = None,
) -> tuple[str, str]:
    contents: List[Dict[str, Any]] = []
    for item in (history or [])[-14:]:
        text = item.text.strip()
        if not text:
            continue
        role = "model" if item.role.lower() in ("assistant", "model") else "user"
        contents.append({"role": role, "parts": [{"text": text}]})
    parts: List[Dict[str, Any]] = [{"text": prompt}]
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
    image_base64: Optional[str],
    image_mime: str,
    history: Optional[List[ChatMessage]] = None,
) -> tuple[str, str]:
    messages: List[Dict[str, Any]] = [{"role": "system", "content": system}]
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
    x_nova_pin: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    await _require_access(request, x_nova_pin, req.pin)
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

    errors: List[str] = []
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
