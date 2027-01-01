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
_FAIL_COUNTS: dict[str, int] = {}
_METRICS_LOCK = threading.Lock()
_PROVIDER_METRICS: dict[str, dict[str, float]] = {}
_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT: dict[str, tuple[threading.Event, list[Any]]] = {}
_FAST_PREFERENCE = ("groq", "gemini", "openrouter", "nvidia", "deepseek", "mistral")
_DEEP_PREFERENCE = ("anthropic", "openai", "nvidia", "gemini", "deepseek", "openrouter")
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


def _record_metric(provider: str, model: str, ok: bool, latency_ms: int, error_type: str = "") -> None:
    with _METRICS_LOCK:
        st = _PROVIDER_METRICS.setdefault(
            provider, {"calls": 0.0, "ok": 0.0, "fail": 0.0, "total_ms": 0.0}
        )
        st["calls"] += 1.0
        st["ok" if ok else "fail"] += 1.0
        st["total_ms"] += float(max(0, latency_ms))
        if ok:
            _FAIL_COUNTS[provider] = 0
        else:
            _FAIL_COUNTS[provider] = _FAIL_COUNTS.get(provider, 0) + 1
    try:
        from Tools.nova_store import _LOCK, connect

        with _LOCK, connect() as con:
            con.execute(
                "INSERT INTO api_usage (ts, provider, model, ok, latency_ms, error_type) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (time.time(), provider, model, 1 if ok else 0, int(max(0, latency_ms)), error_type[:60]),
            )
    except Exception:
        pass


def get_usage_analytics() -> dict[str, Any]:
    """Return per-provider call count, success rate, avg latency, and circuit-breaker state."""
    now = time.monotonic()
    with _METRICS_LOCK:
        summary: dict[str, Any] = {}
        for name, st in _PROVIDER_METRICS.items():
            calls = int(st["calls"])
            summary[name] = {
                "calls": calls,
                "ok": int(st["ok"]),
                "fail": int(st["fail"]),
                "avg_latency_ms": int(st["total_ms"] / calls) if calls else 0,
                "circuit_open": now < _COOLDOWN_UNTIL.get(name, 0.0),
                "consecutive_failures": _FAIL_COUNTS.get(name, 0),
            }
        return summary


def _ordered_providers(preferred: str = "", complexity: str = "") -> list[tuple[ProviderSpec, str]]:
    want = (preferred or os.getenv("NOVA_BRAIN_PROVIDER", "")).strip().lower()
    active = [(spec, _read_key(spec)) for spec in PROVIDERS]
    active = [(spec, key) for spec, key in active if key]
    tier = (complexity or "").strip().lower()
    if want:
        active.sort(key=lambda item: 0 if item[0].name == want else 1)
    elif tier == "fast":
        rank = {name: idx for idx, name in enumerate(_FAST_PREFERENCE)}
        active.sort(key=lambda item: rank.get(item[0].name, 99))
    elif tier == "deep":
        rank = {name: idx for idx, name in enumerate(_DEEP_PREFERENCE)}
        active.sort(key=lambda item: rank.get(item[0].name, 99))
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
    complexity: str = "",
) -> tuple[str, str]:
    """Return (reply_text, provider_used) with pooling, TTL caching, dedup, circuit breaker, and metrics."""
    now = time.monotonic()
    key = _cache_key(messages, preferred, model_override, max_tokens, temperature)
    if cache_ttl_s > 0:
        with _CACHE_LOCK:
            hit = _RESPONSE_CACHE.get(key)
            if hit is not None and now < hit[0]:
                return hit[1]
            if hit is not None:
                _RESPONSE_CACHE.pop(key, None)

    # Deduplicate concurrent identical in-flight requests.
    owner = False
    with _INFLIGHT_LOCK:
        entry = _INFLIGHT.get(key)
        if entry is None:
            ev = threading.Event()
            box: list[Any] = [None, None]  # [result, exception]
            _INFLIGHT[key] = (ev, box)
            owner = True
        else:
            ev, box = entry

    if not owner:
        ev.wait(timeout=timeout + 2.0)
        if box[1] is not None:
            raise box[1]
        if box[0] is not None:
            return box[0]

    last_err: Exception | None = None
    ordered = _ordered_providers(preferred, complexity=complexity)
    skipped_cooldown = 0

    def _store_cache(result: tuple[str, str]) -> tuple[str, str]:
        if cache_ttl_s > 0:
            with _CACHE_LOCK:
                if len(_RESPONSE_CACHE) >= _CACHE_MAX_ENTRIES:
                    oldest = min(_RESPONSE_CACHE, key=lambda k: _RESPONSE_CACHE[k][0])
                    _RESPONSE_CACHE.pop(oldest, None)
                _RESPONSE_CACHE[key] = (time.monotonic() + cache_ttl_s, result)
        return result

    try:
        for spec, api_key in ordered:
            if now < _COOLDOWN_UNTIL.get(spec.name, 0.0):
                skipped_cooldown += 1
                continue
            model = _model_for(spec, model_override if spec.name == preferred else "")
            t0 = time.perf_counter()
            try:
                if spec.kind == "anthropic":
                    out = _call_anthropic(
                        spec, api_key, messages, model=model, max_tokens=max_tokens, temperature=temperature, timeout=timeout
                    )
                else:
                    out = _call_openai_compat(
                        spec, api_key, messages, model=model, max_tokens=max_tokens, temperature=temperature, timeout=timeout
                    )
                ms = int((time.perf_counter() - t0) * 1000)
                if out:
                    _record_metric(spec.name, model, True, ms)
                    result = _store_cache((out, f"{spec.name}:{model}"))
                    box[0] = result
                    return result
            except Exception as exc:
                ms = int((time.perf_counter() - t0) * 1000)
                _record_metric(spec.name, model, False, ms, type(exc).__name__)
                # Exponential circuit breaker cooldown (90s -> 180s -> max 300s).
                streak = max(1, _FAIL_COUNTS.get(spec.name, 1))
                _COOLDOWN_UNTIL[spec.name] = time.monotonic() + min(300.0, _COOLDOWN_S * streak)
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
                if isinstance(exc, httpx.ConnectError) and "getaddrinfo" in str(exc).lower():
                    # Local DNS is down; no public HTTPS provider will resolve right now.
                    break

        if allow_ollama:
            t0 = time.perf_counter()
            try:
                out = _call_ollama(messages, max_tokens=max_tokens)
                ms = int((time.perf_counter() - t0) * 1000)
                if out:
                    _record_metric("ollama", "local", True, ms)
                    result = _store_cache((out, "ollama"))
                    box[0] = result
                    return result
            except Exception as exc:
                ms = int((time.perf_counter() - t0) * 1000)
                _record_metric("ollama", "local", False, ms, type(exc).__name__)
                last_err = exc
                logger.warning("Ollama fallback failed: %s", type(exc).__name__)

        if last_err is not None:
            reason = str(last_err)
        elif ordered and skipped_cooldown == len(ordered):
            reason = "all providers in cooldown"
        else:
            reason = "no API key set"
        err = RuntimeError(f"Saare AI providers fail ho gaye: {reason}")
        box[1] = err
        raise err
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT.pop(key, None)
        ev.set()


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


def route_hybrid(
    prompt: str,
    messages: list[dict[str, Any]] | None = None,
    *,
    preferred: str | None = None,
    offline: bool = False,
    ollama_fn: Any = None,
    instant_fn: Any = None,
    max_tokens: int = 512,
    temperature: float = 0.4,
) -> tuple[str, str]:
    """Hybrid offline-first router: instant_router -> cloud failover -> local Ollama fallback."""
    if instant_fn is not None:
        try:
            instant_hit = instant_fn(prompt)
            if instant_hit:
                return str(instant_hit), "instant_router"
        except Exception as exc:
            logger.debug("instant_fn skipped: %s", exc)

    if offline:
        if ollama_fn is not None:
            return str(ollama_fn(prompt)), "ollama"
        return _call_ollama(messages or [{"role": "user", "content": prompt}], max_tokens=max_tokens), "ollama"

    try:
        return chat_with_failover(
            messages or [{"role": "user", "content": prompt}],
            preferred=preferred,
            max_tokens=max_tokens,
            temperature=temperature,
        )
    except Exception as exc:
        logger.warning("Cloud routing failed (%s); falling back to local Ollama", type(exc).__name__)
        if ollama_fn is not None:
            return str(ollama_fn(prompt)), "ollama"
        return _call_ollama(messages or [{"role": "user", "content": prompt}], max_tokens=max_tokens), "ollama"
