"""Multi-provider cloud LLM router using all .env API keys.

LiveKit voice hamesha locked hai Gemini `Leda` pe — text reasoning aur Pilot
ke liye ye router `.env` ke saare configured keys (NVIDIA, Groq, OpenRouter,
Gemini, OpenAI, Anthropic, DeepSeek, Mistral, Z.ai GLM, MiniMax, AtlasCloud)
try karta hai, aur sab fail hone par local Ollama fallback use karta hai.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    kind: str  # openai | anthropic | gemini
    base_url: str
    env_keys: tuple[str, ...]
    default_model: str
    vision_model: str = ""


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        name="nvidia",
        kind="openai",
        base_url="https://integrate.api.nvidia.com/v1",
        env_keys=("NVIDIA_API_KEY",),
        default_model="qwen/qwen4-35b-a3b",
        vision_model="nvidia/nemotron-3.5-super-vl-120b-a12b",
    ),
    ProviderSpec(
        name="groq",
        kind="openai",
        base_url="https://api.groq.com/openai/v1",
        env_keys=("GROQ_API_KEY",),
        default_model="qwen/qwen3.8-27b",
    ),
    ProviderSpec(
        name="openrouter",
        kind="openai",
        base_url="https://openrouter.ai/api/v1",
        env_keys=("OPENROUTER_API_KEY", "OPENROUTER_KEY"),
        default_model="google/gemini-2.5-flash-lite",
        vision_model="google/gemini-2.5-flash-lite",
    ),
    ProviderSpec(
        name="gemini",
        kind="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        env_keys=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        default_model="gemini-3.5-flash-lite",
        vision_model="gemini-3.5-flash-lite",
    ),
    ProviderSpec(
        name="openai",
        kind="openai",
        base_url="https://api.openai.com/v1",
        env_keys=("OPENAI_API_KEY",),
        default_model="gpt-4o-mini",
        vision_model="gpt-4o-mini",
    ),
    ProviderSpec(
        name="anthropic",
        kind="anthropic",
        base_url="https://api.anthropic.com/v1",
        env_keys=("ANTHROPIC_API_KEY",),
        default_model="claude-haiku-5-5",
    ),
    ProviderSpec(
        name="deepseek",
        kind="openai",
        base_url="https://api.deepseek.com/v1",
        env_keys=("DEEPSEEK_API_KEY",),
        default_model="deepseek-chat",
    ),
    ProviderSpec(
        name="mistral",
        kind="openai",
        base_url="https://api.mistral.ai/v1",
        env_keys=("MISTRAL_API_KEY",),
        default_model="mistral-small-latest",
    ),
    ProviderSpec(
        name="glm",
        kind="openai",
        base_url="https://api.z.ai/api/paas/v4",
        env_keys=("ZAI_API_KEY",),
        default_model="glm-4.5-flash",
    ),
    ProviderSpec(
        name="minimax",
        kind="openai",
        base_url="https://api.minimax.io/v1",
        env_keys=("MINIMAX_API_KEY",),
        default_model="MiniMax-Text-01",
    ),
    ProviderSpec(
        name="atlascloud",
        kind="openai",
        base_url="https://api.atlascloud.ai/v1",
        env_keys=("ATLASCLOUD_API_KEY",),
        default_model="openai/gpt-4.1-mini",
    ),
)

# Voice/avatar keys in .env intentionally idle because Nova is locked to LiveKit Leda.
LOCKED_OUT_VOICE_KEYS = (
    "SARVAM_API_KEY",
    "DEEPGRAM_API_KEY",
    "CARTESIA_API_KEY",
    "ULTRAVOX_API_KEY",
    "AVATARIO_API_KEY",
    "BEY_API_KEY",
)

_COOLDOWN_UNTIL: dict[str, float] = {}
_COOLDOWN_S = 90.0
_CLIENT_LOCK = threading.Lock()
_SHARED_CLIENT: httpx.Client | None = None
_CACHE_LOCK = threading.Lock()
_RESPONSE_CACHE: dict[str, tuple[float, tuple[str, str]]] = {}
_CACHE_MAX_ENTRIES = 128


def _get_http_client() -> httpx.Client:
    """Return a shared keep-alive httpx.Client for TLS/connection reuse across calls."""
    global _SHARED_CLIENT
    with _CLIENT_LOCK:
        if _SHARED_CLIENT is None or _SHARED_CLIENT.is_closed:
            _SHARED_CLIENT = httpx.Client(
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                follow_redirects=False,
            )
        return _SHARED_CLIENT


def close_shared_client() -> None:
    """Close the pooled HTTP client (useful for clean shutdown/tests)."""
    global _SHARED_CLIENT
    with _CLIENT_LOCK:
        if _SHARED_CLIENT is not None and not _SHARED_CLIENT.is_closed:
            _SHARED_CLIENT.close()
        _SHARED_CLIENT = None


def clear_response_cache() -> None:
    """Clear cached cloud responses."""
    with _CACHE_LOCK:
        _RESPONSE_CACHE.clear()


def _cache_key(
    messages: list[dict[str, Any]],
    preferred: str,
    model_override: str,
    max_tokens: int,
    temperature: float,
) -> str:
    payload = json.dumps(
        {
            "m": messages,
            "p": preferred,
            "mo": model_override,
            "mt": max_tokens,
            "t": temperature,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_key(spec: ProviderSpec) -> str:
    for env_key in spec.env_keys:
        val = os.getenv(env_key, "").strip()
        if val and "placeholder" not in val.lower() and "your-" not in val.lower():
            return val
    return ""


def _ordered_providers(preferred: str = "") -> list[tuple[ProviderSpec, str]]:
    want = (preferred or os.getenv("NOVA_BRAIN_PROVIDER", "")).strip().lower()
    active = [(spec, _read_key(spec)) for spec in PROVIDERS]
    active = [(spec, key) for spec, key in active if key]
    if want:
        active.sort(key=lambda item: 0 if item[0].name == want else 1)
    return active


def _model_for(spec: ProviderSpec, override: str = "") -> str:
    if override:
        return override
    env_name = f"NOVA_{spec.name.upper()}_MODEL"
    return os.getenv(env_name, "").strip() or spec.default_model


def provider_status() -> dict[str, Any]:
    """Return boolean readiness of every .env provider key (never exposes values)."""
    return {
        "llm": {spec.name: bool(_read_key(spec)) for spec in PROVIDERS},
        "tavily_search": bool(os.getenv("TAVILY_API_KEY", "").strip()),
        "google_calendar_ics": bool(os.getenv("GOOGLE_CALENDAR_ICS", "").strip()),
        "livekit": all(
            bool(os.getenv(k, "").strip())
            for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
        ),
        "voice_locked": "Leda",
        "unused_voice_keys": [k for k in LOCKED_OUT_VOICE_KEYS if os.getenv(k, "").strip()],
    }


def _call_openai_compat(
    spec: ProviderSpec,
    api_key: str,
    messages: list[dict[str, Any]],
    *,
    model: str,
    max_tokens: int,
    temperature: float,
    timeout: float,
) -> str:
    resp = _get_http_client().post(
        f"{spec.base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return (resp.json()["choices"][0]["message"].get("content") or "").strip()


def _call_anthropic(
    spec: ProviderSpec,
    api_key: str,
    messages: list[dict[str, Any]],
    *,
    model: str,
    max_tokens: int,
    temperature: float,
    timeout: float,
) -> str:
    system_parts = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
    chat_msgs = [
        {
            "role": "assistant" if m.get("role") == "assistant" else "user",
            "content": str(m.get("content", "")),
        }
        for m in messages
        if m.get("role") != "system"
    ]
    payload: dict[str, Any] = {
        "model": model,
        "messages": chat_msgs,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if system_parts:
        payload["system"] = "\n".join(system_parts)
    resp = _get_http_client().post(
        f"{spec.base_url}/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )
    resp.raise_for_status()
    blocks = resp.json().get("content", [])
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()


def _call_ollama(
    messages: list[dict[str, Any]],
    *,
    max_tokens: int = 400,
    timeout: float = 45.0,
) -> str:
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:2b")).strip()
    resp = _get_http_client().post(
        f"{host}/api/chat",
        json={
            "model": model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"num_predict": max_tokens},
        },
        timeout=httpx.Timeout(timeout, connect=2.0),
    )
    resp.raise_for_status()
    return (resp.json().get("message", {}).get("content") or "").strip()


def chat_with_failover(
    messages: list[dict[str, Any]],
    *,
    preferred: str = "",
    model_override: str = "",
    max_tokens: int = 500,
    temperature: float = 0.2,
    timeout: float = 20.0,
    allow_ollama: bool = True,
    cache_ttl_s: float = 0.0,
) -> tuple[str, str]:
    """Return (reply_text, provider_used). Reuses HTTP connections and supports optional TTL caching."""
    now = time.monotonic()
    key = ""
    if cache_ttl_s > 0:
        key = _cache_key(messages, preferred, model_override, max_tokens, temperature)
        with _CACHE_LOCK:
            hit = _RESPONSE_CACHE.get(key)
            if hit is not None and now < hit[0]:
                return hit[1]
            if hit is not None:
                _RESPONSE_CACHE.pop(key, None)

    last_err: Exception | None = None

    def _store_cache(result: tuple[str, str]) -> tuple[str, str]:
        if cache_ttl_s > 0 and key:
            with _CACHE_LOCK:
                if len(_RESPONSE_CACHE) >= _CACHE_MAX_ENTRIES:
                    oldest = min(_RESPONSE_CACHE, key=lambda k: _RESPONSE_CACHE[k][0])
                    _RESPONSE_CACHE.pop(oldest, None)
                _RESPONSE_CACHE[key] = (time.monotonic() + cache_ttl_s, result)
        return result

    for spec, api_key in _ordered_providers(preferred):
        if now < _COOLDOWN_UNTIL.get(spec.name, 0.0):
            continue
        model = _model_for(spec, model_override if spec.name == preferred else "")
        try:
            if spec.kind == "anthropic":
                out = _call_anthropic(
                    spec, api_key, messages, model=model, max_tokens=max_tokens, temperature=temperature, timeout=timeout
                )
            else:
                out = _call_openai_compat(
                    spec, api_key, messages, model=model, max_tokens=max_tokens, temperature=temperature, timeout=timeout
                )
            if out:
                return _store_cache((out, f"{spec.name}:{model}"))
        except Exception as exc:
            _COOLDOWN_UNTIL[spec.name] = time.monotonic() + _COOLDOWN_S
            last_err = exc
            if isinstance(exc, httpx.HTTPStatusError):
                logger.warning(
                    "Cloud provider %s (%s) failed: HTTP %s",
                    spec.name,
                    model,
                    exc.response.status_code,
                )
            else:
                logger.warning("Cloud provider %s failed: %s", spec.name, type(exc).__name__)

    if allow_ollama:
        try:
            out = _call_ollama(messages, max_tokens=max_tokens)
            if out:
                return _store_cache((out, "ollama"))
        except Exception as exc:
            last_err = exc
            logger.warning("Ollama fallback failed: %s", type(exc).__name__)

    raise RuntimeError(f"Saare AI providers fail ho gaye: {last_err or 'no API key set'}")


def stream_chat_lines(
    messages: list[dict[str, Any]],
    *,
    preferred: str = "",
    max_tokens: int = 400,
    temperature: float = 0.1,
    timeout: float = 25.0,
) -> Iterator[str]:
    """Yield complete text lines as soon as they stream from the first healthy provider."""
    now = time.monotonic()
    for spec, api_key in _ordered_providers(preferred):
        if spec.kind == "anthropic" or now < _COOLDOWN_UNTIL.get(spec.name, 0.0):
            continue
        model = _model_for(spec)
        buf = ""
        yielded_any = False
        try:
            with _get_http_client().stream(
                "POST",
                f"{spec.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": True,
                },
                timeout=httpx.Timeout(timeout, connect=3.0, read=timeout),
            ) as resp:
                resp.raise_for_status()
                for raw_line in resp.iter_lines():
                    if not raw_line.startswith("data:"):
                        continue
                    data = raw_line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    delta = ((chunk.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                    if not delta:
                        continue
                    buf += delta
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        if line.strip():
                            yielded_any = True
                            yield line
            if buf.strip():
                yielded_any = True
                yield buf
            if yielded_any:
                return
        except Exception as exc:
            _COOLDOWN_UNTIL[spec.name] = time.monotonic() + _COOLDOWN_S
            logger.warning("Stream provider %s failed: %s", spec.name, type(exc).__name__)
            if yielded_any:
                return

    text, _ = chat_with_failover(
        messages, preferred=preferred, max_tokens=max_tokens, temperature=temperature
    )
    for line in text.splitlines():
        if line.strip():
            yield line
