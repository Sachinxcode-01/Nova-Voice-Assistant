#!/usr/bin/env python3
# =============================================================================
#  Nova UI · High-Speed WebSocket + HTTP Desktop Bridge Server
# -----------------------------------------------------------------------------
#  Serves the compiled SolidJS/Tailwind v4 UI (dist/), LiveKit tokens,
#  real-time WebSocket telemetry & binary audio frames (/ws), voiceprint upload,
#  in-app configuration persistence, screen analysis, Self Test, and Pilot Mode.
# =============================================================================

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import io
import json
import mimetypes
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

APP_VERSION = "2.3"
GITHUB_RELEASES_API = (
    "https://api.github.com/repos/Sachinxcode-01/Nova-Voice-Assistant/releases/latest"
)
_UPDATE_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_UPDATE_CACHE_TTL_S = 6 * 3600

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT_DIR = (
    getattr(sys, "_MEIPASS", os.path.dirname(HERE))
    if getattr(sys, "frozen", False)
    else os.path.dirname(HERE)
)
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)
DIST_DIR = os.path.join(HERE, "dist")
PORT = int(os.environ.get("PORT", "8787"))
HOST = os.environ.get("HOST", "127.0.0.1")
TOKEN_TTL = int(os.environ.get("TOKEN_TTL", str(6 * 3600)))
DEFAULT_LIVE_MODEL = "gemini-3.1-flash-live-preview"

_IPC_TOKEN = os.environ.setdefault("NOVA_IPC_TOKEN", secrets.token_urlsafe(32))
_SESSION_TOKEN = secrets.token_urlsafe(32)
_SESSION_COOKIE = "nova_session"
_IDENTITY_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_IPC_ONLY_ROUTES = frozenset(
    {
        ("POST", "/agent/event"),
        ("GET", "/safety/decision"),
    }
)
_SESSION_PROTECTED_GETS = frozenset(
    {
        "/token",
        "/diagnostics/export",
        "/diagnostics/logs",
        "/diagnostics/files",
        "/maps/config",
        "/remote/audit",
        "/friends/voices",
    }
)
_PUBLIC_POSTS = frozenset(
    {
        "/ui/closing",
        "/remote/whatsapp/webhook",
    }
)


def _check_ipc_token(request: web.Request) -> bool:
    got = (request.headers.get("X-Nova-IPC-Token") or "").strip()
    if not got and request.path == "/ws":
        got = (request.query.get("ipc_token") or "").strip()
    return bool(got) and hmac.compare_digest(got, _IPC_TOKEN)


def _check_session_cookie(request: web.Request) -> bool:
    got = (request.cookies.get(_SESSION_COOKIE) or "").strip()
    return bool(got) and hmac.compare_digest(got, _SESSION_TOKEN)


def _is_authorized(request: web.Request, *, ipc_only: bool = False) -> bool:
    if os.environ.get("NOVA_ALLOW_DEV_NO_AUTH", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return True
    if _check_ipc_token(request):
        return True
    if not ipc_only and _check_session_cookie(request):
        return True
    return False


try:
    from security_vault import (
        audit_security_event,
        dpapi_available,
        get_default_data_dir,
        get_or_create_device_id,
        harden_directory_acl,
        is_secret_key,
        load_vault_secrets,
        migrate_plaintext_env_secrets,
        read_windows_registry_env,
        refresh_windows_env,
        save_vault_secrets,
    )
except Exception:  # pragma: no cover

    def audit_security_event(_e, _d="", data_dir=None):
        pass

    def dpapi_available():
        return False

    def get_default_data_dir():
        return os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "NovaVoiceAssistant",
        )

    def get_or_create_device_id(data_dir=None):
        return "local"

    def harden_directory_acl(_d):
        pass

    def is_secret_key(k):
        return any(
            x in (k or "").upper() for x in ("API_KEY", "SECRET", "PASS", "OWNER_KEY")
        )

    def load_vault_secrets(data_dir=None):
        return {}

    def migrate_plaintext_env_secrets(_p, data_dir=None):
        return 0

    def read_windows_registry_env(keys=()):
        return {}

    def refresh_windows_env(keys=()):
        return {}

    def save_vault_secrets(_u, data_dir=None):
        return False


_PLACEHOLDER_MARKERS = (
    "your-project",
    "your-livekit-api-secret",
    "xxxxxxxx",
    "changeme",
    "placeholder",
)

_AGENT_HOOKS: dict[str, Any] = {
    "status": None,
    "restart": None,
    "win32_shell": None,
    "open_window": None,
    "quit": None,
}


def set_agent_hooks(
    status_fn=None,
    restart_fn=None,
    win32_shell=None,
    open_window_fn=None,
    quit_fn=None,
):
    if status_fn is not None:
        _AGENT_HOOKS["status"] = status_fn
    if restart_fn is not None:
        _AGENT_HOOKS["restart"] = restart_fn
    if win32_shell is not None:
        _AGENT_HOOKS["win32_shell"] = win32_shell
    if open_window_fn is not None:
        _AGENT_HOOKS["open_window"] = open_window_fn
    if quit_fn is not None:
        _AGENT_HOOKS["quit"] = quit_fn


def _is_placeholder(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    return any(marker in v for marker in _PLACEHOLDER_MARKERS)


def _clean_val(key: str) -> str:
    val = os.environ.get(key, "")
    return "" if _is_placeholder(val) else val.strip()


def _friendly_error_message(exc: Exception | str) -> str:
    raw = str(exc or "").strip()
    low = raw.lower()
    if any(
        t in low
        for t in (
            "api_key_invalid",
            "invalid api key",
            "api key not valid",
            "401",
            "unauthenticated",
        )
    ):
        return "Invalid API key — check GOOGLE_API_KEY (or provider key) in Settings and save again."
    if any(
        t in low
        for t in (
            "429",
            "resource_exhausted",
            "rate limit",
            "quota exceeded",
            "too many requests",
        )
    ):
        return "Rate limit reached (HTTP 429) — wait a moment or add a fallback key (Groq / OpenRouter) in Settings."
    if any(
        t in low
        for t in (
            "notallowederror",
            "permissiondeniederror",
            "permission denied",
            "microphone",
        )
    ):
        return "Microphone permission blocked — allow microphone access in Windows Privacy Settings and your browser."
    if any(
        t in low
        for t in (
            "getaddrinfo",
            "name or service",
            "network",
            "offline",
            "connection refused",
            "err_internet_disconnected",
        )
    ):
        return "You appear to be offline — check your internet connection or switch Brain Mode to Local (Ollama)."
    return raw or "Something went wrong."


def get_user_env_path() -> str:
    if getattr(sys, "frozen", False):
        data_dir = os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "NovaVoiceAssistant",
        )
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, ".env")
    return os.path.join(PROJECT_DIR, ".env")


def get_voiceprint_dir() -> str:
    env_data = os.environ.get("NOVA_DATA_DIR", "").strip()
    if env_data:
        base = os.path.join(env_data, "voiceprint")
    else:
        base = os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "NovaVoiceAssistant",
            "voiceprint",
        )
    os.makedirs(base, exist_ok=True)
    return base


def load_env():
    """Load Windows System/User env vars, DPAPI vault secrets, and .env/livekit.env into os.environ."""
    data_dir = get_default_data_dir()
    harden_directory_acl(data_dir)
    if getattr(sys, "frozen", False):
        migrate_plaintext_env_secrets(get_user_env_path(), data_dir=data_dir)

    refresh_windows_env()

    for k, v in load_vault_secrets(data_dir=data_dir).items():
        if k and not _is_placeholder(v) and _is_placeholder(os.environ.get(k, "")):
            os.environ[k] = v

    candidates = [
        get_user_env_path(),
        os.path.join(HERE, ".env"),
        os.path.join(HERE, "livekit.env"),
        os.path.join(PROJECT_DIR, ".env"),
    ]
    seen = set()
    for path in candidates:
        if not path or path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, val = line.partition("=")
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if (
                        key
                        and not _is_placeholder(val)
                        and _is_placeholder(os.environ.get(key, ""))
                    ):
                        os.environ[key] = val
        except OSError:
            pass

    if not os.environ.get("NOVA_ROOM"):
        dev_id = get_or_create_device_id(data_dir)
        os.environ["NOVA_ROOM"] = f"nova-{dev_id}"
        os.environ.setdefault("NOVA_AGENT_NAME", f"nova-agent-{dev_id}")


def save_user_env(updates: dict) -> str:
    """Persist secret keys into DPAPI vault (when available) and prefs into .env."""
    env_path = get_user_env_path()
    os.makedirs(os.path.dirname(env_path), exist_ok=True)

    secret_updates: dict[str, str] = {}
    plain_updates: dict[str, str] = {}
    for raw_k, raw_v in updates.items():
        k = str(raw_k).strip()
        v = str(raw_v).strip()
        if not k or "\n" in v or "\r" in v:
            continue
        os.environ[k] = v
        if is_secret_key(k):
            secret_updates[k] = v
        else:
            plain_updates[k] = v

    vault_saved = False
    if secret_updates and dpapi_available():
        vault_saved = save_vault_secrets(
            secret_updates, data_dir=get_default_data_dir()
        )

    if not vault_saved and secret_updates:
        plain_updates.update(secret_updates)

    if plain_updates or not os.path.isfile(env_path):
        existing_lines: list[str] = []
        if os.path.isfile(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as fh:
                    existing_lines = fh.read().splitlines()
            except OSError:
                existing_lines = []

        new_lines: list[str] = []
        written = set()

        for line in existing_lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k, _, _ = stripped.partition("=")
                k = k.strip()
                if vault_saved and is_secret_key(k):
                    continue
                if k in plain_updates:
                    new_lines.append(f"{k}={plain_updates[k]}")
                    written.add(k)
                    continue
            new_lines.append(line)

        for k, val in plain_updates.items():
            if k not in written:
                new_lines.append(f"{k}={val}")

        with open(env_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(new_lines) + ("\n" if new_lines else ""))

    return env_path


load_env()


# ---------------------------------------------------------------------------
# LiveKit JWT generation (stdlib only)
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_token(
    identity: str, room: str, name: str | None = None, agent_name: str | None = None
) -> str:
    lk_key = _clean_val("LIVEKIT_API_KEY")
    lk_secret = _clean_val("LIVEKIT_API_SECRET")
    if not lk_key or not lk_secret:
        raise RuntimeError(
            "LIVEKIT_API_KEY / LIVEKIT_API_SECRET missing from livekit.env"
        )

    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "iss": lk_key,
        "sub": identity,
        "name": name or identity,
        "nbf": now - 5,
        "exp": now + TOKEN_TTL,
        "jti": f"{identity}-{now}",
        "video": {
            "room": room,
            "roomJoin": True,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    target_agent = (
        agent_name if agent_name is not None else os.environ.get("NOVA_AGENT_NAME", "")
    ).strip()
    if target_agent:
        payload["roomConfig"] = {"agents": [{"agentName": target_agent}]}
    seg_h = _b64url(json.dumps(header, separators=(",", ":")).encode())
    seg_p = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{seg_h}.{seg_p}".encode("ascii")
    sig = hmac.new(lk_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{seg_h}.{seg_p}.{_b64url(sig)}"


# ---------------------------------------------------------------------------
# Host telemetry
# ---------------------------------------------------------------------------
_PSUTIL = None
_STATS_PRIMED = False
_GPU_CACHE: dict[str, Any] = {"t": 0.0, "data": None}
_GPU_FALLBACK_CACHE: dict[str, Any] = {"checked": False, "name": None}
_DEVICE_STATIC_CACHE: dict[str, Any] | None = None
_START_TIME = time.time()


def _get_cpu_name() -> str:
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "ProcessorNameString")
                if val and str(val).strip():
                    return " ".join(str(val).split())
        except Exception:
            pass
    return platform.processor() or platform.machine() or "Unknown CPU"


def _get_os_display() -> str:
    sys_name = platform.system()
    rel = platform.release()
    if sys_name == "Windows":
        try:
            build = sys.getwindowsversion().build
            if build >= 22000:
                rel = "11"
            return f"Windows {rel} (Build {build})"
        except Exception:
            pass
    return f"{sys_name} {rel}".strip()


def _get_static_device_info() -> dict[str, Any]:
    global _DEVICE_STATIC_CACHE
    if _DEVICE_STATIC_CACHE is None:
        _DEVICE_STATIC_CACHE = {
            "hostname": socket.gethostname() or platform.node() or "Windows PC",
            "osName": _get_os_display(),
            "osVersion": platform.version(),
            "arch": platform.machine() or "x64",
            "cpuName": _get_cpu_name(),
        }
    return _DEVICE_STATIC_CACHE


def _get_gpu_fallback_name() -> str | None:
    if _GPU_FALLBACK_CACHE["checked"]:
        return _GPU_FALLBACK_CACHE["name"]
    _GPU_FALLBACK_CACHE["checked"] = True
    name = None
    if os.name == "nt":
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            out = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ' / '",
                ],
                capture_output=True,
                check=False,
                text=True,
                timeout=2.5,
                creationflags=creationflags,
            )
            txt = " ".join((out.stdout or "").split())
            if txt:
                name = txt
        except Exception:
            name = None
    _GPU_FALLBACK_CACHE["name"] = name
    return name


def _sync_user_preferences(
    actual_name: str | None = None,
    call_user: str | None = None,
    language: str | None = None,
) -> None:
    prefs_path = Path.home() / "user_preferences.json"
    data: dict[str, Any] = {}
    if prefs_path.exists():
        try:
            loaded = json.loads(prefs_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    changed = False
    if actual_name is not None:
        data["user_name"] = actual_name.strip() or None
        changed = True
    if call_user is not None:
        data["address_term"] = call_user.strip() or None
        changed = True
    if language is not None and language.strip():
        data["language"] = language.strip()
        changed = True
    if changed:
        data["last_updated"] = datetime.now().isoformat()
        try:
            prefs_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass


def _get_psutil():
    global _PSUTIL, _STATS_PRIMED
    if _PSUTIL is None:
        try:
            import psutil  # noqa

            _PSUTIL = psutil
        except Exception:
            _PSUTIL = False
    if _PSUTIL and not _STATS_PRIMED:
        try:
            _PSUTIL.cpu_percent(interval=None)
            _PSUTIL.cpu_percent(interval=None, percpu=True)
        except Exception:
            pass
        _STATS_PRIMED = True
    return _PSUTIL


def _gpu_stats():
    now = time.time()
    if now - _GPU_CACHE["t"] < 2.0:
        return _GPU_CACHE["data"]
    _GPU_CACHE["t"] = now
    data = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            creationflags = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            )
            out = subprocess.run(
                [
                    exe,
                    "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,name",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                check=False,
                text=True,
                timeout=1.2,
                creationflags=creationflags,
            )
            line = (out.stdout or "").strip().splitlines()
            if line:
                parts = [p.strip() for p in line[0].split(",")]

                def num(x):
                    try:
                        return float(x)
                    except Exception:
                        return None

                data = {
                    "util": num(parts[0]) if len(parts) > 0 else None,
                    "mem_used": num(parts[1]) if len(parts) > 1 else None,
                    "mem_total": num(parts[2]) if len(parts) > 2 else None,
                    "temp": num(parts[3]) if len(parts) > 3 else None,
                    "name": parts[4] if len(parts) > 4 else None,
                }
        except Exception:
            data = None
    _GPU_CACHE["data"] = data
    return data


def read_stats(
    first_word_s: float | None = None,
    avg_response_s: float | None = None,
    model_latency_s: float | None = None,
) -> dict[str, Any]:
    ps = _get_psutil()
    has_google = bool(_clean_val("GOOGLE_API_KEY"))
    has_lk = bool(
        _clean_val("LIVEKIT_URL")
        and _clean_val("LIVEKIT_API_KEY")
        and _clean_val("LIVEKIT_API_SECRET")
    )
    brain_score = 98 if has_google else 45
    voice_score = 96 if has_lk else 60
    tools_score = 100
    overall = round((brain_score + voice_score + tools_score) / 3)

    static_dev = _get_static_device_info()
    now_dt = datetime.now()
    device: dict[str, Any] = {
        **static_dev,
        "cpuPhysical": None,
        "cpuLogical": None,
        "cpuFreqMhz": None,
        "cpuMaxMhz": None,
        "diskPct": None,
        "diskUsed": None,
        "diskTotal": None,
        "batteryPct": None,
        "batteryPlugged": None,
        "localDate": now_dt.strftime("%a, %d %b %Y"),
        "localTime": now_dt.strftime("%I:%M:%S %p"),
        "localTimeIso": now_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": time.tzname[0] if time.tzname else "Local",
    }

    stats: dict[str, Any] = {
        "ts": int(time.time() * 1000),
        "psutil": bool(ps),
        "cpu": None,
        "cpu_cores": None,
        "ram_pct": None,
        "ram_used": None,
        "ram_total": None,
        "uptime_s": int(time.time() - _START_TIME),
        "gpu": None,
        "device": device,
        "health": {
            "overall": overall,
            "brain": brain_score,
            "voice": voice_score,
            "tools": tools_score,
        },
        "first_word_s": first_word_s,
        "avg_response_s": avg_response_s,
        "model_latency_s": model_latency_s,
    }
    if ps:
        try:
            stats["cpu"] = round(ps.cpu_percent(interval=None), 1)
            stats["cpu_cores"] = [
                round(x, 1) for x in ps.cpu_percent(interval=None, percpu=True)
            ]
            device["cpuPhysical"] = ps.cpu_count(logical=False)
            device["cpuLogical"] = ps.cpu_count(logical=True)
            freq = ps.cpu_freq()
            if freq:
                device["cpuFreqMhz"] = round(freq.current)
                device["cpuMaxMhz"] = round(freq.max) if freq.max else None
            vm = ps.virtual_memory()
            stats["ram_pct"] = round(vm.percent, 1)
            stats["ram_used"] = int(vm.used)
            stats["ram_total"] = int(vm.total)
            drive = os.path.splitdrive(PROJECT_DIR)[0]
            disk_root = f"{drive}\\" if drive else "/"
            du = ps.disk_usage(disk_root)
            device["diskPct"] = round(du.percent, 1)
            device["diskUsed"] = int(du.used)
            device["diskTotal"] = int(du.total)
            bat = ps.sensors_battery()
            if bat is not None:
                device["batteryPct"] = round(bat.percent, 1)
                device["batteryPlugged"] = bool(bat.power_plugged)
        except Exception:
            pass
    gpu = _gpu_stats()
    if gpu is None:
        fallback_name = _get_gpu_fallback_name()
        if fallback_name:
            gpu = {
                "util": None,
                "mem_used": None,
                "mem_total": None,
                "temp": None,
                "name": fallback_name,
            }
    stats["gpu"] = gpu
    stats["network"] = _network_stats(ps)
    stats["ai"] = {
        "googleConfigured": bool(has_google),
        "livekitConfigured": bool(has_lk),
        "agentStatus": (
            (_AGENT_HOOKS["status"]() or {}).get("status", "standalone")
            if callable(_AGENT_HOOKS.get("status"))
            else "standalone"
        ),
    }
    try:
        we = globals().get("WAKE_ENGINE")
        cfg = getattr(we, "_config", None) if we is not None else None
        ws = (
            {
                "enabled": bool(cfg.enabled) if cfg is not None else False,
                "capturing": bool(getattr(we, "_capturing", False)),
                "privacyPaused": bool(cfg.privacy_paused) if cfg is not None else False,
                "handoffMode": str(getattr(we, "_handoff_mode", "standby")),
                "clapMode": str(cfg.clap_mode) if cfg is not None else "off",
            }
            if we is not None
            else None
        )
    except Exception:
        ws = None
    stats["microphone"] = {
        "wakeEnabled": bool(ws and ws["enabled"]),
        "capturing": bool(ws and ws["capturing"]),
        "privacyPaused": bool(ws and ws["privacyPaused"]),
        "handoffMode": ws["handoffMode"] if ws else "standby",
        "clapMode": ws["clapMode"] if ws else "off",
    }
    active_tasks = 0
    try:
        hub = globals().get("HUB")
        if hub is not None and getattr(hub, "pilot_active", False):
            active_tasks += 1
        if hub is not None and getattr(hub, "bounty_active", False):
            active_tasks += 1
    except Exception:
        pass
    stats["active_tasks"] = active_tasks
    return stats


_NET_IO_PREV: dict[str, Any] = {"t": 0.0, "rx": 0, "tx": 0}


def _get_owner_key(request: web.Request) -> str | None:
    return request.headers.get("X-Nova-Owner-Key") or request.headers.get("X-Owner-Key")


def _network_stats(ps) -> dict[str, Any]:
    now = time.monotonic()
    rx_kbps = None
    tx_kbps = None
    online = None
    if ps:
        try:
            counters = ps.net_io_counters()
            if counters is not None:
                prev_t = _NET_IO_PREV["t"]
                if prev_t > 0 and now > prev_t:
                    dt = now - prev_t
                    rx_kbps = round(max(0.0, (counters.bytes_recv - _NET_IO_PREV["rx"]) / dt / 1024.0), 1)
                    tx_kbps = round(max(0.0, (counters.bytes_sent - _NET_IO_PREV["tx"]) / dt / 1024.0), 1)
                _NET_IO_PREV["t"] = now
                _NET_IO_PREV["rx"] = int(counters.bytes_recv)
                _NET_IO_PREV["tx"] = int(counters.bytes_sent)
            stats_map = ps.net_if_stats()
            if stats_map:
                online = any(bool(s.isup) and not name.lower().startswith("loopback") for name, s in stats_map.items())
        except Exception:
            pass
    return {"rx_kbps": rx_kbps, "tx_kbps": tx_kbps, "online": online}


def _check_owner_lock(supplied_key: str | None) -> bool:
    locked = os.environ.get("NOVA_OWNER_LOCK", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if not locked:
        return True
    expected = os.environ.get("NOVA_OWNER_KEY", "").strip()
    if not expected:
        # Fail closed when Owner Lock is enabled without a configured key.
        return False
    return hmac.compare_digest(expected, (supplied_key or "").strip())


def _health_payload() -> dict[str, Any]:
    lk_url = _clean_val("LIVEKIT_URL")
    lk_key = _clean_val("LIVEKIT_API_KEY")
    lk_secret = _clean_val("LIVEKIT_API_SECRET")
    token_endpoint = _clean_val("LIVEKIT_TOKEN_ENDPOINT")
    has_livekit = bool(token_endpoint or (lk_url and lk_key and lk_secret))
    has_google = bool(_clean_val("GOOGLE_API_KEY"))
    has_openrouter = bool(
        _clean_val("OPENROUTER_API_KEY") or _clean_val("OPENROUTER_KEY")
    )
    has_groq = bool(_clean_val("GROQ_API_KEY"))
    has_tavily = bool(_clean_val("TAVILY_API_KEY"))
    has_youtube = bool(_clean_val("YOUTUBE_API_KEY"))
    has_gmail = bool(
        (_clean_val("GMAIL_ADDRESS") or _clean_val("GMAIL_ID"))
        and (_clean_val("GMAIL_APP_PASSWORD") or _clean_val("APP_PASS"))
    )
    has_calendar = bool(_clean_val("GOOGLE_CALENDAR_ICS"))
    home_city = _clean_val("NOVA_HOME_CITY")

    agent_info = {"running": None, "status": "standalone", "error": None}
    if callable(_AGENT_HOOKS.get("status")):
        try:
            agent_info = _AGENT_HOOKS["status"]() or agent_info
        except Exception:
            pass

    creator_name = os.environ.get("NOVA_CREATOR", "Sachin").strip() or "Sachin"
    vp_info = _read_voiceprint_status()
    reg_env = read_windows_registry_env(
        (
            "GOOGLE_API_KEY",
            "OPENROUTER_API_KEY",
            "GROQ_API_KEY",
            "TAVILY_API_KEY",
            "YOUTUBE_API_KEY",
            "GMAIL_ID",
            "GMAIL_ADDRESS",
            "GOOGLE_CALENDAR_ICS",
            "NOVA_HOME_CITY",
        )
    )
    return {
        "ok": bool(has_livekit and has_google),
        "appVersion": APP_VERSION,
        "hasLiveKit": has_livekit,
        "hasRemoteTokenEndpoint": bool(token_endpoint),
        "url": lk_url,
        "roomName": os.environ.get("NOVA_ROOM", "nova-room"),
        "agentName": os.environ.get("NOVA_AGENT_NAME", ""),
        "hasKey": bool(lk_key or token_endpoint),
        "hasSecret": bool(lk_secret),
        "hasGoogleKey": has_google,
        "hasOpenRouterKey": has_openrouter,
        "hasGroqKey": has_groq,
        "hasTavilyKey": has_tavily,
        "hasYouTubeKey": has_youtube,
        "hasGmail": has_gmail,
        "hasCalendarIcs": has_calendar,
        "homeCity": home_city,
        "envSources": {
            "google": "Windows Environment Variable"
            if reg_env.get("GOOGLE_API_KEY")
            else ("Saved / Vault" if has_google else "missing"),
            "openrouter": "Windows Environment Variable"
            if reg_env.get("OPENROUTER_API_KEY")
            else ("Saved / Vault" if has_openrouter else "not set"),
            "groq": "Windows Environment Variable"
            if reg_env.get("GROQ_API_KEY")
            else ("Saved / Vault" if has_groq else "not set"),
            "tavily": "Windows Environment Variable"
            if reg_env.get("TAVILY_API_KEY")
            else ("Saved / Vault" if has_tavily else "not set"),
            "youtube": "Windows Environment Variable"
            if reg_env.get("YOUTUBE_API_KEY")
            else ("Saved / Vault" if has_youtube else "not set"),
            "gmail": "Windows Environment Variable"
            if (reg_env.get("GMAIL_ADDRESS") or reg_env.get("GMAIL_ID"))
            else ("Saved / Vault" if has_gmail else "not set"),
            "calendar": "Windows Environment Variable"
            if reg_env.get("GOOGLE_CALENDAR_ICS")
            else ("Saved / Vault" if has_calendar else "not set"),
            "city": "Windows Environment Variable"
            if reg_env.get("NOVA_HOME_CITY")
            else ("Saved" if home_city else "not set"),
            "livekit": "Remote Token Endpoint"
            if token_endpoint
            else (
                "Bundled LiveKit Backbone"
                if (lk_url and lk_key and lk_secret)
                else "missing"
            ),
        },
        "agentRunning": agent_info.get("running"),
        "agentStatus": agent_info.get("status"),
        "agentError": agent_info.get("error"),
        "envPath": get_user_env_path(),
        "security": {
            "dpapiVault": dpapi_available(),
            "originLock": True,
            "loopbackOnly": HOST in ("127.0.0.1", "::1", "localhost"),
        },
        "modelName": os.environ.get("NOVA_GEMINI_MODEL", DEFAULT_LIVE_MODEL),
        "deviceMode": "pc",
        "voiceprint": vp_info,
        "liveCompanion": {
            "emotion": HUB.last_emotion_state,
            "careCheckin": HUB.last_care_checkin,
            "nightMode": HUB.last_night_mode_state,
            "offlineFallback": bool(HUB.offline_fallback),
        },
        "config": {
            "assistantName": os.environ.get("NOVA_NAME", "Nova").strip() or "Nova",
            "creatorName": creator_name,
            "ownerName": os.environ.get("NOVA_OWNER", creator_name).strip()
            or creator_name,
            "userName": os.environ.get("USER_NAME", ""),
            "callUser": os.environ.get("NOVA_CALL_USER", ""),
            "language": os.environ.get("LAN", "Hindi"),
            "voice": "Leda",
            "geminiModel": os.environ.get("NOVA_GEMINI_MODEL", DEFAULT_LIVE_MODEL),
            "visionProvider": os.environ.get("SCREEN_VISION_PROVIDER", "auto"),
            "openrouterModel": os.environ.get(
                "OPENROUTER_VISION_MODEL", "google/gemini-2.5-flash-lite"
            ),
            "ollamaHost": os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
            "ollamaModel": os.environ.get("OLLAMA_VISION_MODEL", "qwen3.5:2b"),
            "screenUi": os.environ.get("NOVA_SCREEN_UI", "0"),
            "notifications": os.environ.get("NOVA_NOTIFICATIONS", "1"),
            "replies": os.environ.get("NOVA_REPLIES", "short"),
            "wakeWord": os.environ.get("NOVA_WAKE_WORD", "1")
            not in ("0", "false", "no"),
            "bargeIn": os.environ.get("NOVA_BARGE_IN", "1") not in ("0", "false", "no"),
            "pauseMs": max(
                150, min(1500, int(os.environ.get("NOVA_PAUSE_MS", "300") or "300"))
            ),
            "ownerLock": os.environ.get("NOVA_OWNER_LOCK", "0") in ("1", "true", "yes"),
            "voiceprintEnrolled": vp_info["enrolled"],
            "tourDone": (
                os.environ.get("NOVA_TOUR_DONE", "0") in ("1", "true", "yes")
                or os.path.isfile(
                    os.path.join(get_default_data_dir(), "setup_complete")
                )
            ),
        },
    }


def _read_voiceprint_status() -> dict[str, Any]:
    vp_dir = get_voiceprint_dir()
    profile_path = os.path.join(vp_dir, "voiceprint_profile.json")
    profile: dict[str, Any] = {}
    if os.path.isfile(profile_path):
        try:
            loaded = json.loads(Path(profile_path).read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                profile = loaded
        except Exception:
            profile = {}
    audio_files = []
    try:
        for fn in sorted(os.listdir(vp_dir)):
            if fn.endswith((".webm", ".wav", ".ogg", ".mp3", ".m4a")):
                fp = os.path.join(vp_dir, fn)
                audio_files.append({"name": fn, "bytes": os.path.getsize(fp)})
    except OSError:
        pass
    enrolled = len(audio_files) > 0
    model_ready = False
    voice_id_active = False
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from Tools import voice_id as _vid

        model_ready = _vid.is_model_ready()
        voice_id_active = _vid.is_active()
    except Exception:
        pass
    return {
        "enrolled": enrolled,
        "modelReady": model_ready,
        "voiceIdActive": voice_id_active,
        "sampleCount": len(audio_files),
        "files": audio_files,
        "dir": vp_dir,
        "enrolledAt": profile.get("enrolledAt"),
        "actualName": profile.get("actualName", ""),
        "callUser": profile.get("callUser", ""),
    }


def _configure_utf8_console() -> None:
    if os.name == "nt":
        try:
            import ctypes

            k32 = ctypes.windll.kernel32
            k32.SetConsoleOutputCP(65001)
            k32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_configure_utf8_console()

_LOG_ICONS = {
    "SYS": "📊",
    "AGENT": "🤖",
    "TOOL": "🛠️",
    "CONTROL": "🎛️",
    "APPROVAL": "🔐",
    "SELF-TEST": "🩺",
    "PILOT": "🧭",
    "UI": "🎨",
    "MIC": "🎙️",
    "TONE": "🎭",
    "CONTEXT": "💡",
    "LATENCY": "⏱️",
    "ERROR": "❌",
}


def _tlog(tag: str, msg: str, *, err: bool = False) -> None:
    """Write structured real-time emoji logs to terminal and rotating redacted log."""
    ts = datetime.now().strftime("%H:%M:%S")
    icon = "❌" if err else _LOG_ICONS.get(tag.split(":")[0], "✨")
    try:
        from diagnostics_log import log_diag

        lvl = "ERROR" if err else "INFO"
        log_diag(lvl, tag.split(":")[0], msg)
    except Exception:
        pass
    stream = sys.stderr if err else sys.stdout
    try:
        stream.write(f"[{ts}] {icon} [{tag}] {msg}\n")
        stream.flush()
    except Exception:
        pass


def _log_chat_turn(who: str, text: str, latency_s: float | None = None) -> None:
    """Print cleanly spaced chat bubbles in the terminal."""
    ts = datetime.now().strftime("%H:%M:%S")
    is_user = who.upper() == "USER"
    icon = "🧑" if is_user else "🤖"
    label = "YOU" if is_user else "NOVA"
    lat = f"  ⚡ {latency_s}s" if (not is_user and latency_s is not None) else ""
    indented = "\n   ".join((text or "").strip().splitlines())
    try:
        if is_user:
            sys.stdout.write(f"\n{'─' * 62}\n{icon} [{ts}] {label}\n   {indented}\n\n")
        else:
            sys.stdout.write(
                f"{icon} [{ts}] {label}{lat}\n   {indented}\n{'─' * 62}\n\n"
            )
        sys.stdout.flush()
    except Exception:
        pass


def _log_ui_changes(source: str, changes: dict[str, tuple[Any, Any]] | str) -> None:
    """Print every UI state/settings modification cleanly in the terminal."""
    ts = datetime.now().strftime("%H:%M:%S")
    try:
        if isinstance(changes, str):
            sys.stdout.write(f"\n[{ts}] 🎨 [UI CHANGE] {source}: {changes}\n")
        elif changes:
            lines = [
                f"   • {k}: {old!r}  →  {new!r}" for k, (old, new) in changes.items()
            ]
            sys.stdout.write(
                f"\n[{ts}] ⚙️ [UI CHANGE] {source}:\n" + "\n".join(lines) + "\n"
            )
        sys.stdout.flush()
    except Exception:
        pass


_STATUS_DASHBOARD_SHOWN = False


def _print_status_dashboard(
    hub: "BridgeHub", stats: dict[str, Any] | None = None
) -> None:
    """Render a crisp boxed terminal status card once at startup."""
    global _STATUS_DASHBOARD_SHOWN
    if _STATUS_DASHBOARD_SHOWN:
        return
    st = stats or read_stats(hub.first_word_s)
    ag = {"running": None, "status": "standalone", "error": None}
    if callable(_AGENT_HOOKS.get("status")):
        try:
            ag = _AGENT_HOOKS["status"]() or ag
        except Exception:
            pass

    lk_url = _clean_val("LIVEKIT_URL")
    has_lk = bool(
        lk_url and _clean_val("LIVEKIT_API_KEY") and _clean_val("LIVEKIT_API_SECRET")
    )
    has_google = bool(_clean_val("GOOGLE_API_KEY"))
    room_name = os.environ.get("NOVA_ROOM", "nova-room")
    voice_name = "Leda"
    model_name = (
        hub.runtime_model or os.environ.get("NOVA_GEMINI_MODEL", DEFAULT_LIVE_MODEL)
    ).strip()
    user_name = os.environ.get("USER_NAME", "").strip() or "Not set"
    call_user = os.environ.get("NOVA_CALL_USER", "").strip() or "sir"
    lang_name = os.environ.get("LAN", "Hindi")
    vp = _read_voiceprint_status()

    if not has_lk:
        lk_badge = "🔴 NOT CONFIGURED"
    elif hub.livekit_room_state == "connected" or hub.livekit_agent_joined:
        lk_badge = "🟢 CONNECTED"
    elif hub.livekit_room_state == "connecting":
        lk_badge = "🟡 CONNECTING"
    else:
        lk_badge = "🟡 STANDBY"

    ag_st = str(ag.get("status") or "standalone").lower()
    if ag_st == "live" or hub.livekit_agent_joined:
        ag_badge = "🟢 AGENT LIVE"
    elif ag_st in ("running", "restarting"):
        ag_badge = "🟡 STARTING"
    elif ag_st == "needs_setup":
        ag_badge = "🟠 SETUP NEEDED"
    elif ag_st == "error":
        ag_badge = "🔴 ERROR"
    else:
        ag_badge = f"⚪ {ag_st.upper()}"

    if not has_google:
        ai_badge = "⚠️ KEY MISSING"
    elif hub.ai_model_connected is False:
        ai_badge = "🔴 DISCONNECTED"
    elif hub.ai_model_connected is True or ag_st == "live":
        ai_badge = "🟢 CONNECTED"
    else:
        ai_badge = "🟡 READY"

    vp_badge = (
        f"🟢 Enrolled ({vp['sampleCount']} clips)"
        if vp.get("enrolled")
        else "⚪ Not recorded"
    )
    mic_badge = "🎙️ ON" if hub.mic_enabled else "🔇 OFF"
    fw = f"{hub.first_word_s}s" if hub.first_word_s is not None else "—"
    ts = datetime.now().strftime("%H:%M:%S")
    box = [
        f"\n╭──────────────────── ✨ NOVA VOICE ASSISTANT · LIVE STATUS ({ts}) ────────────────────╮",
        f"│  🌐 LiveKit Cloud : {lk_badge:<18} │  Endpoint : {lk_url or 'missing'}",
        f"│  📡 Worker & Room : {ag_badge:<18} │  Room     : {room_name}",
        f"│  🧠 AI Model      : {ai_badge:<18} │  Model    : {model_name}",
        f"│  🎧 Voice Profile : {voice_name:<18} │  Mic: {mic_badge} │ Lang: {lang_name}",
        f"│  🧬 Voiceprint    : {vp_badge:<18} │  User: {user_name} ({call_user})",
        f"│  💻 Telemetry     : ⚡ CPU {st.get('cpu')}%  │  💾 RAM {st.get('ram_pct')}%  │  🖥️ UI Tabs: {len(hub.clients)}  │  ⏱️ {fw}",
        "╰─────────────────────────────────────────────────────────────────────────────────────────╯",
    ]
    try:
        sys.stdout.write("\n".join(box) + "\n")
        sys.stdout.flush()
        _STATUS_DASHBOARD_SHOWN = True
    except Exception:
        pass


def _run_screen_analysis(query: str) -> dict[str, Any]:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.screen_analyzer import _analyzer

    return asyncio.run(_analyzer.analyze_detailed(query=query, show_ui=False))


def _run_webcam_frame_analysis(query: str, frame_data_url: str) -> str:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.camera_analysis import _analyzer

    raw = frame_data_url.strip()
    if "," in raw and raw.startswith("data:image"):
        raw = raw.split(",", 1)[1]
    img_bytes = base64.b64decode(raw)
    return asyncio.run(_analyzer.analyze_image_bytes(query, img_bytes))


def _make_text_tools(hub: "BridgeHub", channel: str):
    """Build safe synchronous desktop tool callables for Gemini text/workspace chat."""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)

    def _emit(
        name: str, args: dict[str, Any], result: str, status: str = "done"
    ) -> None:
        _tlog(
            "TOOL", f"{name}({json.dumps(args, default=str)[:100]}) -> {result[:140]}"
        )
        hub.broadcast_sync(
            {
                "type": "tool_event",
                "item": {
                    "id": f"tool-{int(time.time() * 1000)}",
                    "name": name,
                    "args": json.dumps(args, default=str)[:200],
                    "result": str(result)[:400],
                    "ts": int(time.time() * 1000),
                    "channel": channel,
                    "status": status,
                },
            }
        )

    def analyze_screen(
        query: str = "Describe what is currently visible on the screen.",
    ) -> str:
        """Capture the current desktop screen and analyze what is shown."""
        res = _run_screen_analysis(query)
        out = str(
            res.get("analysis") or res.get("error") or "No screen analysis available."
        )
        _emit("analyze_screen", {"query": query}, out)
        return out

    def get_current_time() -> str:
        """Get the current local date and time."""
        out = datetime.now().strftime("%A, %d %B %Y, %I:%M:%S %p")
        _emit("get_current_time", {}, out)
        return out

    def get_system_status() -> str:
        """Get current CPU, RAM, battery, and disk usage on this Windows PC."""
        st = read_stats(hub.first_word_s)
        dev = st.get("device") or {}
        out = (
            f"CPU: {st.get('cpu')}% | RAM: {st.get('ram_pct')}% | "
            f"Disk: {dev.get('diskPct')}% | Battery: {dev.get('batteryPct')}%"
        )
        _emit("get_system_status", {}, out)
        return out

    def open_desktop_app(app_name: str) -> str:
        """Open a desktop application or website by name (e.g., Chrome, Notepad, Calculator, VS Code)."""
        from Tools.open_app import open_app as _oa

        out = asyncio.run(_oa(app_name))
        _emit("open_app", {"app_name": app_name}, str(out))
        return str(out)

    def web_search(query: str) -> str:
        """Search the web for real-time information, facts, or news."""
        from Tools.search_web import search_web as _sw

        out = asyncio.run(_sw(query))
        _emit("search_web", {"query": query}, str(out))
        return str(out)

    def adjust_volume(level_percent: int) -> str:
        """Set Windows master speaker volume percentage (0 to 100)."""
        from Tools.time_volume_bright import control_system_volume as _cv

        lvl = max(0, min(100, int(level_percent)))
        out = asyncio.run(_cv(prompt="", volume_level=lvl))
        _emit("control_system_volume", {"level": lvl}, str(out))
        return str(out)

    def adjust_brightness(level_percent: int) -> str:
        """Set Windows display brightness percentage (0 to 100)."""
        from Tools.time_volume_bright import control_screen_brightness as _sb

        lvl = max(0, min(100, int(level_percent)))
        out = asyncio.run(_sb(brightness_level=lvl))
        _emit("control_screen_brightness", {"level": lvl}, str(out))
        return str(out)

    def list_windows_open() -> str:
        """List currently open desktop windows on Windows."""
        from Tools.manage_windows import list_windows as _lw

        out = asyncio.run(_lw())
        _emit("list_windows", {}, str(out))
        return str(out)

    def read_notifications() -> str:
        """Read recent Windows desktop notifications."""
        from Tools.notification_monitor import get_active_notifications as _gn

        items = _gn()[:10]
        out = json.dumps(items, default=str)[:1500]
        _emit("get_active_notifications", {}, f"{len(items)} notifications")
        return out

    def check_weather(city: str = "New Delhi") -> str:
        """Get current weather forecast for a city."""
        from Tools.time_volume_bright import get_weather as _gw

        out = asyncio.run(_gw(city or "New Delhi"))
        _emit("get_weather", {"city": city or "New Delhi"}, str(out))
        return str(out)

    def set_desktop_reminder(task: str, minutes_from_now: int = 10) -> str:
        """Schedule a desktop reminder or notification after N minutes."""
        from Tools.reminder import set_reminder as _sr

        out = asyncio.run(_sr(task, f"{max(1, int(minutes_from_now))} minutes"))
        _emit("set_reminder", {"task": task, "minutes": minutes_from_now}, str(out))
        return str(out)

    def control_media(media_name: str, media_type: str = "song") -> str:
        """Search and play a song or video by name on YouTube ('song' or 'video')."""
        from Tools.youtube_videos import play_media as _pm

        mtype = "video" if media_type == "video" else "song"
        out = asyncio.run(_pm(media_name=media_name, media_type=mtype))
        _emit("play_media", {"media_name": media_name, "media_type": mtype}, str(out))
        return str(out)

    def clipboard_action(action: str = "paste", text: str = "") -> str:
        """Clipboard helper: copy, paste, clear, or summarize ('copy', 'paste', 'clear')."""
        from Tools.press_key import use_smart_clipboard as _sc

        out = asyncio.run(_sc(prompt=text, action=action))
        _emit("clipboard", {"action": action}, str(out))
        return str(out)

    return [
        analyze_screen,
        get_current_time,
        get_system_status,
        open_desktop_app,
        web_search,
        adjust_volume,
        adjust_brightness,
        list_windows_open,
        read_notifications,
        check_weather,
        set_desktop_reminder,
        control_media,
        clipboard_action,
    ]


# ---------------------------------------------------------------------------
# WebSocket Hub & Runtime State
# ---------------------------------------------------------------------------
class BridgeHub:
    def __init__(self) -> None:
        self.clients: set[web.WebSocketResponse] = set()
        self.first_word_s: float | None = None
        self.avg_response_s: float | None = None
        self.model_latency_s: float | None = None
        self.pilot_task: asyncio.Task | None = None
        self.pilot_active = False
        self.actions_count = 0
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ui_settings: dict[str, Any] = {}
        self.pending_approvals: dict[str, dict[str, Any]] = {}
        self.had_ws_client = False
        self.last_ws_disconnect_at: float | None = None
        self.closing_beacon_at: float | None = None
        self._last_chat_sig: tuple[str, str, float] | None = None
        self.livekit_room_state = "disconnected"
        self.livekit_agent_joined = False
        self.mic_enabled = False
        self.ai_model_connected: bool | None = None
        self.runtime_voice = ""
        self.runtime_model = ""
        self.last_context_suggestion: dict[str, Any] | None = None
        self.last_emotion_state: dict[str, Any] | None = None
        self.last_care_checkin: dict[str, Any] | None = None
        self.last_night_mode_state: dict[str, Any] | None = None
        self.last_map_state: dict[str, Any] | None = None
        self.last_shopping_state: dict[str, Any] | None = None
        self.last_rag_state: dict[str, Any] | None = None
        self.last_remote_status: dict[str, Any] | None = None
        self.offline_fallback: bool = False
        self.safety_state: dict[str, Any] = {
            "mode": "background",
            "mode_label": "Background",
            "aborted": False,
            "target": "",
            "pending": None,
        }
        self.safety_decisions: dict[str, bool] = {}
        self.widget_subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def publish_widget_event(self, widget_id: str, payload: dict[str, Any]) -> None:
        """Fan out a live widget update/delete event to open floating window SSE streams."""
        subs = self.widget_subscribers.get(widget_id)
        if not subs:
            return
        for q in list(subs):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    async def broadcast(self, msg: dict[str, Any]) -> None:
        if not self.clients:
            return
        raw = json.dumps(msg)
        dead: list[web.WebSocketResponse] = []
        for ws in list(self.clients):
            try:
                await ws.send_str(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def broadcast_sync(self, msg: dict[str, Any]) -> None:
        if self.loop and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(msg), self.loop)

    async def broadcast_audio_rms(self, kind: int, rms: float) -> None:
        if not self.clients:
            return
        import struct

        pkt = struct.pack("<Bf", kind, float(rms))
        for ws in list(self.clients):
            try:
                await ws.send_bytes(pkt)
            except Exception:
                self.clients.discard(ws)

    async def handle_ws_message(self, data: dict[str, Any]) -> None:
        mtype = data.get("type", "")
        win32 = _AGENT_HOOKS.get("win32_shell")

        if mtype in ("hello", "set_settings"):
            s = data.get("settings") or {}
            prev_s = dict(self.ui_settings)
            if mtype == "set_settings" and not _check_owner_lock(
                data.get("ownerKey")
                or (s.get("ownerKey") if isinstance(s, dict) else None)
            ):
                _tlog("APPROVAL", "Settings change blocked by Owner Lock", err=True)
                await self.broadcast(
                    {"type": "error", "message": "Settings locked by Owner Lock."}
                )
                return
            if isinstance(s, dict):
                if mtype == "set_settings" and prev_s:
                    diff = {
                        k: (prev_s.get(k), s.get(k))
                        for k in s
                        if prev_s.get(k) != s.get(k) and k != "ownerKey"
                    }
                    if diff:
                        _log_ui_changes("Settings", diff)
                self.ui_settings = dict(s)
            if win32 and isinstance(s, dict):
                win32.set_orb_state(
                    "idle",
                    wake=bool(s.get("wakeWord", True)),
                    theme=str(s.get("theme", "ultron")),
                )
            if mtype == "hello" and self.last_context_suggestion:
                await self.broadcast(self.last_context_suggestion)
            if mtype == "set_settings" and isinstance(s, dict):
                lang_map = {
                    "hi-IN": "Hindi",
                    "kn-IN": "Kannada",
                    "en-IN": "English and Hindi",
                    "en-GB": "English (UK)",
                    "en-US": "English (US)",
                }
                updates: dict[str, str] = {}
                if s.get("assistantName"):
                    updates["NOVA_NAME"] = str(s["assistantName"]).strip()
                if s.get("createdBy"):
                    updates["NOVA_CREATOR"] = str(s["createdBy"]).strip()
                if s.get("ownerName"):
                    updates["NOVA_OWNER"] = str(s["ownerName"]).strip()
                if "actualName" in s and s.get("actualName") is not None:
                    updates["USER_NAME"] = str(s["actualName"]).strip()
                if "callUser" in s and s.get("callUser") is not None:
                    updates["NOVA_CALL_USER"] = str(s["callUser"]).strip()
                    if "USER_NAME" not in updates and not os.environ.get("USER_NAME"):
                        updates["USER_NAME"] = str(s["callUser"]).strip()
                if s.get("lang"):
                    updates["LAN"] = lang_map.get(str(s["lang"]), str(s["lang"]))
                updates["NOVA_VOICE"] = "Leda"
                if s.get("replies"):
                    updates["NOVA_REPLIES"] = str(s["replies"])
                if "wakeWord" in s:
                    updates["NOVA_WAKE_WORD"] = "1" if s.get("wakeWord") else "0"
                if "bargeIn" in s:
                    updates["NOVA_BARGE_IN"] = "1" if s.get("bargeIn") else "0"
                if s.get("pauseMs"):
                    updates["NOVA_PAUSE_MS"] = str(s["pauseMs"])
                if "ownerLock" in s:
                    updates["NOVA_OWNER_LOCK"] = "1" if s.get("ownerLock") else "0"
                    if s.get("ownerLock") and s.get("ownerKey"):
                        updates["NOVA_OWNER_KEY"] = str(s["ownerKey"])
                if "actualName" in s or "callUser" in s or "lang" in s:
                    _sync_user_preferences(
                        actual_name=str(s["actualName"])
                        if "actualName" in s and s.get("actualName") is not None
                        else None,
                        call_user=str(s["callUser"])
                        if "callUser" in s and s.get("callUser") is not None
                        else None,
                        language=updates.get("LAN"),
                    )
                if updates:
                    try:
                        save_user_env(updates)
                    except Exception:
                        pass
                await self.broadcast({"type": "health", "data": _health_payload()})
            return

        if mtype == "mic_toggle":
            enabled = bool(data.get("enabled"))
            self.mic_enabled = enabled
            _tlog(
                "MIC",
                "Microphone ON — listening in real time"
                if enabled
                else "Microphone MUTED",
            )
            if win32:
                win32.set_orb_state("listening" if enabled else "idle")
            return

        if mtype == "voice_tone":
            mood = str(data.get("mood") or "neutral").strip().lower()
            try:
                eng = getattr(self, "_emotion_engine", None)
                if eng is None:
                    from Tools.emotion_engine import EmotionEngine

                    eng = EmotionEngine(persist=True)
                    self._emotion_engine = eng
                eng.observe_voice_tone(
                    mood=mood,
                    confidence=float(data.get("confidence") or 0.0),
                    energy=float(data.get("energy") or 0.0),
                    pitch_hz=float(data.get("pitchHz") or 0.0),
                    speech_rate=float(data.get("speechRate") or 0.0),
                    pitch_var=float(data.get("pitchVar") or 0.0),
                )
            except Exception:
                pass
            if mood != getattr(self, "_last_tone_mood", ""):
                self._last_tone_mood = mood
                _tlog(
                    "TONE",
                    f"User voice tone: {mood} "
                    f"({data.get('confidence', '?')}%, energy {data.get('energy', '?')}%)",
                )
            return

        if mtype == "livekit_state":
            prev_st = (self.livekit_room_state, self.livekit_agent_joined)
            self.livekit_room_state = str(data.get("state") or "disconnected")
            if "agentJoined" in data:
                self.livekit_agent_joined = bool(data.get("agentJoined"))
            if data.get("state") == "disconnected":
                self.livekit_agent_joined = False
            if (self.livekit_room_state, self.livekit_agent_joined) != prev_st:
                _tlog(
                    "LIVEKIT",
                    f"Room={data.get('room') or os.environ.get('NOVA_ROOM', 'nova-room')} "
                    f"| status={self.livekit_room_state.upper()} "
                    f"| agent_in_room={'YES' if self.livekit_agent_joined else 'WAITING'}",
                )
                if self.livekit_room_state == "connected":
                    _print_status_dashboard(self)
            return

        if mtype == "ui_event":
            action = str(data.get("action") or "update")
            detail = str(data.get("detail") or "")
            _log_ui_changes(action, detail)
            return

        if mtype == "interrupt":
            _tlog("CONTROL", "Interrupt requested from UI")
            if win32:
                win32.set_orb_state("idle")
            return

        if mtype == "chat_log":
            who = str(data.get("who") or "user").upper()
            txt = str(data.get("text") or "").strip()
            if txt:
                now = time.monotonic()
                sig = (who, txt, now)
                if not (
                    self._last_chat_sig
                    and self._last_chat_sig[0] == who
                    and self._last_chat_sig[1] == txt
                    and (now - self._last_chat_sig[2]) < 4.0
                ):
                    self._last_chat_sig = sig
                    _log_chat_turn(who, txt)
            return

        if mtype == "approval_decide":
            item_id = str(data.get("id") or "")
            approved = bool(data.get("approved"))
            entry = self.pending_approvals.pop(item_id, None)
            _tlog("APPROVAL", f"id={item_id} approved={approved}")
            if entry and isinstance(entry.get("event"), asyncio.Event):
                entry["approved"] = approved
                entry["event"].set()
            if item_id:
                self.safety_decisions[item_id] = approved
                pending = self.safety_state.get("pending")
                if isinstance(pending, dict) and pending.get("id") == item_id:
                    self.safety_state["pending"] = None
                await self.broadcast(
                    {"type": "safety_state", "state": self.safety_state}
                )
            await self.broadcast(
                {
                    "type": "approvals",
                    "items": [
                        v["item"]
                        for v in self.pending_approvals.values()
                        if "item" in v
                    ],
                }
            )
            return

        if mtype in ("chat_send", "workspace_chat"):
            asyncio.create_task(self._handle_text_query(data))
            return

        if mtype == "vision_query":
            asyncio.create_task(self._handle_vision_query(data))
            return

        if mtype == "self_test_run":
            asyncio.create_task(self._run_self_test())
            return

        if mtype == "pilot_start":
            task = str(data.get("task") or "Desktop control")
            self.start_pilot(task)
            return

        if mtype == "pilot_stop":
            self.stop_pilot()
            return

        if mtype == "agent_restart":
            if not _check_owner_lock(data.get("ownerKey")):
                await self.broadcast(
                    {"type": "error", "message": "Agent restart locked by Owner Lock."}
                )
                return
            if callable(_AGENT_HOOKS.get("restart")):
                try:
                    _AGENT_HOOKS["restart"]()
                except Exception as exc:
                    await self.broadcast({"type": "error", "message": str(exc)})
            await self.broadcast({"type": "health", "data": _health_payload()})
            return

        if mtype == "voiceprint_reset":
            if not _check_owner_lock(data.get("ownerKey")):
                await self.broadcast(
                    {
                        "type": "error",
                        "message": "Voiceprint reset locked by Owner Lock.",
                    }
                )
                return
            vp_dir = get_voiceprint_dir()
            for fn in os.listdir(vp_dir):
                try:
                    os.remove(os.path.join(vp_dir, fn))
                except OSError:
                    pass
            try:
                if PROJECT_DIR not in sys.path:
                    sys.path.insert(0, PROJECT_DIR)
                from Tools.voice_id import forget_voiceprint

                forget_voiceprint()
            except Exception:
                pass
            try:
                save_user_env({"NOVA_VOICEPRINT_ENROLLED": "0"})
            except Exception:
                pass
            await self.broadcast({"type": "health", "data": _health_payload()})
            return

    async def _handle_text_query(self, data: dict[str, Any]) -> None:
        text = str(data.get("text") or "").strip()
        if not text:
            return
        is_ws = data.get("type") == "workspace_chat"
        thread_id = str(data.get("threadId") or "thread-1")
        _log_chat_turn("USER", text)
        s = (
            data.get("settings")
            if isinstance(data.get("settings"), dict)
            else self.ui_settings
        )
        s = s if isinstance(s, dict) else {}
        t0 = time.monotonic()

        await self.broadcast(
            {"type": "agent_state", "state": "thinking", "effort": "normal"}
        )
        win32 = _AGENT_HOOKS.get("win32_shell")
        if win32:
            win32.set_orb_state("thinking")

        assistant_name = str(
            s.get("assistantName") or os.environ.get("NOVA_NAME", "Nova") or "Nova"
        ).strip()
        creator_name = str(
            s.get("createdBy") or os.environ.get("NOVA_CREATOR", "Sachin") or "Sachin"
        ).strip()
        owner_name = str(
            s.get("ownerName")
            or os.environ.get("NOVA_OWNER", creator_name)
            or creator_name
        ).strip()
        actual_name = str(
            s.get("actualName") or os.environ.get("USER_NAME", "")
        ).strip()
        call_user = str(
            s.get("callUser") or os.environ.get("NOVA_CALL_USER", "")
        ).strip()
        replies_mode = str(
            s.get("replies") or os.environ.get("NOVA_REPLIES", "short")
        ).strip()
        brain_mode = str(s.get("brain") or "cloud").strip().lower()
        lang_pref = str(s.get("lang") or os.environ.get("LAN", "Hindi")).strip()

        style_note = (
            "Be thorough and detailed."
            if replies_mode == "detailed"
            else "Reply concisely and naturally."
        )
        name_parts = []
        if actual_name:
            name_parts.append(f"The user's actual name is '{actual_name}'.")
        if call_user:
            name_parts.append(f"Always address the user as '{call_user}' when natural.")
        user_note = (" " + " ".join(name_parts)) if name_parts else ""
        lang_code_map = {
            "hi-IN": "Hindi",
            "kn-IN": "Kannada",
            "en-IN": "English and Hindi",
            "en-GB": "English (UK)",
            "en-US": "English (US)",
        }
        resolved_lang = lang_code_map.get(lang_pref, lang_pref or "Hindi")
        try:
            from prompts import build_language_rules

            lang_note = " " + build_language_rules(resolved_lang).replace("\n", " ")
        except Exception:
            lang_note = (
                " Speak Hindi by default. Switch to Kannada or any other language only when the user explicitly asks. "
                "Keep Hindi in Hindi, English in English, and Kannada in clean, natural spoken Kannada with no grammar mistakes."
            )
        emotion_context = ""
        try:
            eng = getattr(self, "_emotion_engine", None)
            if eng is None:
                from Tools.emotion_engine import EmotionEngine

                eng = EmotionEngine(persist=True)
                self._emotion_engine = eng
            eng.observe_text(text)
            emotion_context = eng.format_prompt_block()
            try:
                from Tools.companion_tools import capture_care_note

                capture_care_note(text)
            except Exception:
                pass
        except Exception:
            emotion_context = ""
        night_context = ""
        try:
            from Tools.night_mode import night_mode as _nm
            from Tools.night_mode import parse_night_mode_command

            nm_cmd = parse_night_mode_command(text)
            if nm_cmd is not None:
                _nm.set_override(nm_cmd)
            else:
                _nm.evaluate()
            night_context = _nm.format_prompt_block()
        except Exception:
            night_context = ""
        presence_context = ""
        try:
            from Tools.human_presence import (
                detect_repair_needed,
                is_day_recap_request,
            )
            from Tools.human_presence import human_presence as _hp

            _hp.record_seen()
            _hp.capture_vibe_note(text)
            _hp.capture_milestone(text)
            if eng is not None:
                _hp.record_daily_mood(eng.snapshot().mood)
            repair_flag = detect_repair_needed(text)
            presence_context = _hp.format_presence_block(repair_needed=repair_flag)
            if is_day_recap_request(text):
                _hp.mark_recap_done()
                presence_context = (
                    presence_context + "\n" if presence_context else ""
                ) + _hp.build_day_recap_context()
        except Exception:
            presence_context = ""
        try:
            from prompts import build_text_chat_instruction

            sys_prompt = build_text_chat_instruction(
                assistant_name=assistant_name,
                creator_name=creator_name,
                owner_name=owner_name,
                style_note=style_note,
                user_note=user_note,
                lang_note=lang_note,
                emotion_context=emotion_context,
                night_context=night_context,
                presence_context=presence_context,
            )
        except Exception:
            sys_prompt = (
                f"You are {assistant_name} (Nova Voice Assistant on Windows), built and created by {creator_name}. "
                f"Your creator and owner is {owner_name}. {style_note} "
                "Respond directly like a warm, emotionally aware human teammate. "
                "Never label or announce what type of expression, emotion, or reply you are giving "
                "(no 'Greeting:', 'It is a greeting', '(laughs)', or stage directions)."
                f"{user_note}{lang_note}"
            )

        reply_text = ""
        used_provider = "cloud"
        api_key = _clean_val("GOOGLE_API_KEY")

        def _ask_ollama() -> str:
            import urllib.request

            host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
            model = str(
                data.get("model") or os.environ.get("OLLAMA_VISION_MODEL", "qwen3.5:2b")
            ).strip()
            if ":" not in model and "gemini" in model.lower():
                model = os.environ.get("OLLAMA_VISION_MODEL", "qwen3.5:2b")
            payload = json.dumps(
                {
                    "model": model,
                    "prompt": f"{sys_prompt}\nUser: {text}",
                    "stream": False,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{host}/api/generate",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
                return str(parsed.get("response") or "").strip()

        if brain_mode == "local":
            try:
                reply_text = await asyncio.to_thread(_ask_ollama)
                used_provider = "ollama"
            except Exception as exc:
                if api_key:
                    brain_mode = "cloud"
                else:
                    reply_text = f"Local Ollama unavailable: {exc}"
                    used_provider = "offline-error"

        if brain_mode != "local" and not reply_text:
            if api_key:
                try:
                    from google.genai import types as gtypes

                    tools = _make_text_tools(self, "workspace" if is_ws else "text")

                    def _ask() -> str:
                        client = _get_genai_client(api_key)
                        primary = (
                            os.environ.get(
                                "NOVA_TEXT_MODEL", "gemini-3.5-flash-lite"
                            ).strip()
                            or "gemini-3.5-flash-lite"
                        )
                        candidates = [primary] + [
                            m
                            for m in (
                                "gemini-3.5-flash-lite",
                                "gemini-flash-latest",
                                "gemini-3.5-flash",
                            )
                            if m != primary
                        ]
                        last_err: Exception | None = None
                        for model_name in candidates:
                            cfg_kwargs: dict[str, Any] = {
                                "system_instruction": sys_prompt,
                                "tools": tools,
                                "temperature": 0.6,
                            }
                            if "2.5" in model_name:
                                cfg_kwargs["thinking_config"] = gtypes.ThinkingConfig(
                                    thinking_budget=0
                                )
                            try:
                                resp = client.models.generate_content(
                                    model=model_name,
                                    contents=text,
                                    config=gtypes.GenerateContentConfig(**cfg_kwargs),
                                )
                                return (resp.text or "").strip()
                            except Exception as exc:
                                last_err = exc
                                low = str(exc).lower()
                                if any(
                                    tok in low
                                    for tok in (
                                        "404",
                                        "not_found",
                                        "no longer available",
                                    )
                                ):
                                    continue
                                raise
                        if last_err is not None:
                            raise last_err
                        return ""

                    reply_text = await asyncio.to_thread(_ask)
                except Exception as exc:
                    _tlog("ERROR", f"Gemini text chat error: {exc}", err=True)
                    try:
                        reply_text = await asyncio.to_thread(_ask_ollama)
                        used_provider = "ollama-fallback"
                    except Exception:
                        reply_text = _friendly_error_message(exc)
                        used_provider = "error"
            else:
                try:
                    reply_text = await asyncio.to_thread(_ask_ollama)
                    used_provider = "ollama-fallback"
                except Exception:
                    reply_text = f"{assistant_name} Voice Assistant (built by {creator_name}) needs GOOGLE_API_KEY in Windows Environment Variables (then click Re-check & Start Agent in Settings)."
                    used_provider = "missing-key"

        if used_provider in ("ollama", "ollama-fallback") and (
            bool(data.get("speakOffline")) or self.offline_fallback
        ):
            try:
                from Tools.offline_voice import offline_voice_engine

                offline_voice_engine.speak_async(reply_text)
            except Exception:
                pass

        self.first_word_s = round(time.monotonic() - t0, 2)
        _log_chat_turn("NOVA", reply_text, latency_s=self.first_word_s)
        msg_id = f"rep-{int(time.time() * 1000)}"
        if is_ws:
            await self.broadcast(
                {"type": "chat_reply", "threadId": thread_id, "text": reply_text}
            )
        else:
            # Emit effort frame + clean text chunk to exercise \x1e parser
            await self.broadcast(
                {
                    "type": "transcript_delta",
                    "id": msg_id,
                    "delta": f'\x1e{{"effort":"normal"}}\n{reply_text}',
                    "done": True,
                }
            )

        await self.broadcast({"type": "agent_state", "state": "idle"})
        if win32:
            win32.set_orb_state("idle")

    async def _handle_vision_query(self, data: dict[str, Any]) -> None:
        query = str(data.get("query") or "What is this?")
        frame = str(data.get("frame") or "").strip()
        await self.broadcast(
            {"type": "agent_state", "state": "thinking", "effort": "hard"}
        )
        win32 = _AGENT_HOOKS.get("win32_shell")
        if win32:
            win32.set_orb_state("thinking")

        if frame:
            try:
                ans = await asyncio.to_thread(_run_webcam_frame_analysis, query, frame)
            except Exception as exc:
                ans = f"Camera vision error: {exc}"
        else:
            res = await asyncio.to_thread(_run_screen_analysis, query)
            ans = res.get("analysis") or res.get("error") or "Vision analysis complete."

        await self.broadcast(
            {
                "type": "transcript",
                "item": {
                    "id": f"vis-{int(time.time() * 1000)}",
                    "who": "ultron",
                    "text": ans,
                },
            }
        )
        await self.broadcast({"type": "agent_state", "state": "idle"})
        if win32:
            win32.set_orb_state("idle")

    async def _run_self_test(self) -> None:
        t0 = time.monotonic()
        checks: list[dict[str, Any]] = []
        _tlog("SELF-TEST", "Running production hardware & service diagnostics...")

        def _check_mss() -> bool:
            try:
                import mss

                with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as sct:
                    return len(sct.monitors) >= 1
            except Exception:
                return False

        def _check_audio_in() -> bool:
            if os.name == "nt":
                try:
                    import ctypes

                    return int(ctypes.windll.winmm.waveInGetNumDevs()) > 0
                except Exception:
                    return False
            return True

        def _check_agent() -> bool:
            fn = _AGENT_HOOKS.get("status")
            if callable(fn):
                st = fn() or {}
                return bool(st.get("running"))
            return bool(_clean_val("LIVEKIT_URL") and _clean_val("GOOGLE_API_KEY"))

        def _check_tools() -> bool:
            tdir = os.path.join(PROJECT_DIR, "Tools")
            if not os.path.isdir(tdir):
                return False
            py_count = sum(
                1
                for fn in os.listdir(tdir)
                if fn.endswith(".py") and not fn.startswith("__")
            )
            return py_count >= 35

        sections = [
            (
                "LiveKit credentials",
                bool(
                    _clean_val("LIVEKIT_URL")
                    and _clean_val("LIVEKIT_API_KEY")
                    and _clean_val("LIVEKIT_API_SECRET")
                ),
            ),
            ("Google Gemini key", bool(_clean_val("GOOGLE_API_KEY"))),
            ("LiveKit Agent worker", _check_agent()),
            ("Host telemetry (psutil)", bool(_get_psutil())),
            ("Screen capture (mss)", await asyncio.to_thread(_check_mss)),
            ("Audio input (microphone)", await asyncio.to_thread(_check_audio_in)),
            ("Nova Tools registry", _check_tools()),
        ]
        total = len(sections)
        for i, (name, ok) in enumerate(sections, 1):
            await self.broadcast(
                {
                    "type": "self_test",
                    "data": {
                        "visible": True,
                        "running": True,
                        "state": "running",
                        "section": name,
                        "done": i - 1,
                        "total": total,
                        "took_s": round(time.monotonic() - t0, 1),
                        "finished_at": 0,
                        "checks": checks,
                    },
                }
            )
            await asyncio.sleep(0.15)
            checks.append({"name": name, "ok": ok})
            _tlog("SELF-TEST", f"{'PASS' if ok else 'FAIL'} | {name}", err=not ok)

        all_ok = all(c["ok"] for c in checks)
        await self.broadcast(
            {
                "type": "self_test",
                "data": {
                    "visible": True,
                    "running": False,
                    "state": "passed" if all_ok else "attention",
                    "section": "Complete",
                    "done": total,
                    "total": total,
                    "took_s": round(time.monotonic() - t0, 1),
                    "finished_at": int(time.time() * 1000),
                    "checks": checks,
                },
            }
        )

    def start_pilot(self, task: str) -> None:
        self.stop_pilot()
        self.pilot_active = True
        if self.loop and self.loop.is_running():
            self.pilot_task = self.loop.create_task(self._pilot_loop(task))

    def stop_pilot(self) -> None:
        self.pilot_active = False
        if self.pilot_task and not self.pilot_task.done():
            self.pilot_task.cancel()
        win32 = _AGENT_HOOKS.get("win32_shell")
        if win32:
            win32.set_pilot(False, "halt", 1, "halted", 0.0)
        self.broadcast_sync(
            {
                "type": "pilot",
                "data": {
                    "active": False,
                    "task": "",
                    "step": 1,
                    "statusText": "halted",
                    "state": "halt",
                    "elapsed_s": 0,
                },
            }
        )

    async def _pilot_loop(self, task: str) -> None:
        t0 = time.monotonic()
        win32 = _AGENT_HOOKS.get("win32_shell")
        _tlog("PILOT", f"Started task: {task}")

        async def _push_pilot(
            active: bool, state: str, step: int, status_txt: str
        ) -> float:
            elapsed = round(time.monotonic() - t0, 1)
            if win32:
                win32.set_pilot(active, state, step, status_txt[:36], elapsed)
            await self.broadcast(
                {
                    "type": "pilot",
                    "data": {
                        "active": active,
                        "task": task,
                        "step": step,
                        "statusText": status_txt[:42],
                        "state": state,
                        "elapsed_s": elapsed,
                    },
                }
            )
            return elapsed

        try:
            await _push_pilot(True, "busy", 1, "Capturing screen context")
            scr = await asyncio.to_thread(
                _run_screen_analysis,
                f"Pilot task: {task}. Describe the active window and what should be done next.",
            )
            screen_summary = str(
                scr.get("analysis") or scr.get("error") or "Screen inspected."
            )
            _tlog(
                "PILOT",
                f"Screen context ({scr.get('engine', 'vision')}): {screen_summary[:180]}",
            )

            if not self.pilot_active:
                return

            await _push_pilot(True, "busy", 2, "Planning & executing action")
            api_key = _clean_val("GOOGLE_API_KEY")
            action_summary = screen_summary
            if api_key:
                try:
                    from google.genai import types as gtypes

                    tools = _make_text_tools(self, "pilot")

                    def _exec_pilot() -> str:
                        client = _get_genai_client(api_key)
                        primary = (
                            os.environ.get(
                                "NOVA_TEXT_MODEL", "gemini-3.5-flash-lite"
                            ).strip()
                            or "gemini-3.5-flash-lite"
                        )
                        candidates = [primary] + [
                            m
                            for m in (
                                "gemini-3.5-flash-lite",
                                "gemini-flash-latest",
                                "gemini-3.5-flash",
                            )
                            if m != primary
                        ]
                        last_err: Exception | None = None
                        for model_name in candidates:
                            cfg_kwargs: dict[str, Any] = {
                                "tools": tools,
                                "temperature": 0.4,
                            }
                            if "2.5" in model_name:
                                cfg_kwargs["thinking_config"] = gtypes.ThinkingConfig(
                                    thinking_budget=0
                                )
                            try:
                                resp = client.models.generate_content(
                                    model=model_name,
                                    contents=(
                                        f"Task: {task}\n"
                                        f"Current Screen Context:\n{screen_summary[:1800]}\n\n"
                                        "Use available desktop tools if needed to complete or assist with the task, "
                                        "then give a concise status summary."
                                    ),
                                    config=gtypes.GenerateContentConfig(**cfg_kwargs),
                                )
                                return (resp.text or "").strip()
                            except Exception as exc:
                                last_err = exc
                                low = str(exc).lower()
                                if any(
                                    tok in low
                                    for tok in (
                                        "404",
                                        "not_found",
                                        "no longer available",
                                    )
                                ):
                                    continue
                                raise
                        if last_err is not None:
                            raise last_err
                        return ""

                    action_summary = (
                        await asyncio.to_thread(_exec_pilot) or screen_summary
                    )
                except Exception as exc:
                    _tlog("ERROR", f"Pilot action step failed: {exc}", err=True)
                    action_summary = f"Screen checked ({scr.get('engine', 'vision')}): {screen_summary[:260]} (Note: {exc})"

            if not self.pilot_active:
                return

            elapsed = await _push_pilot(True, "done", 3, "Completed")
            _tlog("PILOT", f"Done ({elapsed}s): {action_summary[:220]}")
            await self.broadcast(
                {
                    "type": "transcript",
                    "item": {
                        "id": f"pilot-{int(time.time() * 1000)}",
                        "who": "ultron",
                        "text": f"[Pilot: {task}] {action_summary}",
                    },
                }
            )
            await asyncio.sleep(1.5)
            if win32:
                win32.set_pilot(False, "done", 3, "done", elapsed)
            await self.broadcast(
                {
                    "type": "pilot",
                    "data": {
                        "active": False,
                        "task": task,
                        "step": 3,
                        "statusText": "done",
                        "state": "done",
                        "elapsed_s": elapsed,
                    },
                }
            )
            self.pilot_active = False
        except asyncio.CancelledError:
            _tlog("PILOT", "Aborted by user")


HUB = BridgeHub()


# ---------------------------------------------------------------------------
# aiohttp Request Handlers
# ---------------------------------------------------------------------------
async def handle_ws(request: web.Request) -> web.WebSocketResponse:
    origin = request.headers.get("Origin", "")
    if origin and not _is_allowed_origin(origin):
        audit_security_event("BLOCKED_WS_ORIGIN", origin)
        raise web.HTTPForbidden(text="Origin not allowed")
    if not _is_authorized(request, ipc_only=False):
        audit_security_event("WS_AUTH_DENIED", f"origin={origin or 'none'}")
        raise web.HTTPUnauthorized(text="Authentication required")
    ws = web.WebSocketResponse(heartbeat=20.0)
    await ws.prepare(request)
    HUB.clients.add(ws)
    HUB.had_ws_client = True
    HUB.last_ws_disconnect_at = None
    HUB.closing_beacon_at = None
    _tlog("UI", f"Browser client connected (active tabs: {len(HUB.clients)})")

    # Initial snapshot
    await ws.send_str(json.dumps({"type": "health", "data": _health_payload()}))
    await ws.send_str(
        json.dumps({"type": "stats", "data": read_stats(HUB.first_word_s)})
    )
    if HUB.last_map_state is not None:
        await ws.send_str(json.dumps(HUB.last_map_state))
    if HUB.last_shopping_state is not None:
        await ws.send_str(json.dumps(HUB.last_shopping_state))

    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    if isinstance(data, dict):
                        await HUB.handle_ws_message(data)
                except Exception:
                    pass
            elif msg.type == WSMsgType.ERROR:
                break
    finally:
        HUB.clients.discard(ws)
        if not HUB.clients:
            HUB.last_ws_disconnect_at = time.monotonic()
            _tlog("UI", "Browser client disconnected (0 active tabs)")
    return ws


async def handle_health(_request: web.Request) -> web.Response:
    return web.json_response(_health_payload())


async def handle_token(request: web.Request) -> web.Response:
    """Issue a LiveKit room JWT locally, or proxy to LIVEKIT_TOKEN_ENDPOINT in production.

    Production token-server option (keeps LIVEKIT_API_SECRET off end-user PCs):
      Set LIVEKIT_TOKEN_ENDPOINT=https://your-server.example/api/livekit-token
      (and optional LIVEKIT_TOKEN_AUTH=<bearer-token>).
      Expected JSON response from that server: {"token": "<jwt>", "url": "wss://..."}
    """
    default_room = os.environ.get("NOVA_ROOM", "nova-room").strip() or "nova-room"
    allowed_rooms = {default_room}
    extra_rooms = os.environ.get("NOVA_ALLOWED_ROOMS", "")
    for item in extra_rooms.split(","):
        if item.strip():
            allowed_rooms.add(item.strip())
    room = (request.query.get("room") or default_room).strip()
    if room not in allowed_rooms:
        audit_security_event("BLOCKED_ROOM", room)
        return web.json_response({"error": "Room not allowed"}, status=403)
    raw_identity = (request.query.get("identity") or "operator").strip()
    identity = raw_identity if _IDENTITY_RE.fullmatch(raw_identity) else "operator"
    remote_endpoint = _clean_val("LIVEKIT_TOKEN_ENDPOINT")
    if remote_endpoint:
        headers = {}
        auth_tok = _clean_val("LIVEKIT_TOKEN_AUTH")
        if auth_tok:
            headers["Authorization"] = f"Bearer {auth_tok}"
        try:
            async with ClientSession(timeout=ClientTimeout(total=10)) as session:
                async with session.get(
                    remote_endpoint,
                    params={"room": room, "identity": identity},
                    headers=headers,
                ) as resp:
                    payload = await resp.json(content_type=None)
                    if resp.status >= 400 or not payload.get("token"):
                        return web.json_response(
                            {"error": "Remote LiveKit token server rejected request"},
                            status=502,
                        )
                    return web.json_response(
                        {
                            "token": payload["token"],
                            "url": payload.get("url") or _clean_val("LIVEKIT_URL"),
                            "room": payload.get("room") or room,
                            "identity": identity,
                        }
                    )
        except Exception as exc:
            return web.json_response(
                {"error": _friendly_error_message(exc)}, status=502
            )

    lk_url = _clean_val("LIVEKIT_URL")
    if not lk_url:
        return web.json_response(
            {"error": "LIVEKIT_URL missing from configuration"}, status=500
        )
    try:
        token = make_token(identity, room)
    except Exception as exc:
        return web.json_response({"error": str(exc)}, status=500)
    return web.json_response(
        {"token": token, "url": lk_url, "room": room, "identity": identity}
    )


async def handle_env_refresh(_request: web.Request) -> web.Response:
    """Re-read Windows System/User Environment Variables and start/restart agent if ready."""
    refresh_windows_env()
    restarted = False
    if callable(_AGENT_HOOKS.get("restart")):
        try:
            _AGENT_HOOKS["restart"]()
            restarted = True
        except Exception:
            pass
    payload = _health_payload()
    payload["restarted"] = restarted
    await HUB.broadcast({"type": "health", "data": payload})
    return web.json_response(payload)


async def handle_open_windows_env(_request: web.Request) -> web.Response:
    """Open the Windows Environment Variables dialog."""
    if os.name != "nt":
        return web.json_response({"ok": False, "error": "Windows only"}, status=400)
    try:
        await asyncio.to_thread(
            subprocess.Popen, ["rundll32.exe", "sysdm.cpl,EditEnvironmentVariables"]
        )
        return web.json_response({"ok": True})
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def handle_stats(_request: web.Request) -> web.Response:
    return web.json_response(
        read_stats(HUB.first_word_s, HUB.avg_response_s, HUB.model_latency_s)
    )


async def handle_config(request: web.Request) -> web.Response:
    if not _check_owner_lock(request.headers.get("X-Nova-Owner-Key")):
        audit_security_event("OWNER_LOCK_DENIED", "/config")
        return web.json_response(
            {"ok": False, "error": "Settings locked by Owner Lock."}, status=403
        )
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

    allowed = {
        "GOOGLE_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "TAVILY_API_KEY",
        "YOUTUBE_API_KEY",
        "DEEPSEEK_API_KEY",
        "ZAI_API_KEY",
        "MINIMAX_API_KEY",
        "ATLASCLOUD_API_KEY",
        "GOOGLE_CALENDAR_ICS",
        "GMAIL_ID",
        "APP_PASS",
        "GMAIL_ADDRESS",
        "GMAIL_APP_PASSWORD",
        "NOVA_HOME_CITY",
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "NOVA_NAME",
        "NOVA_CREATOR",
        "NOVA_OWNER",
        "USER_NAME",
        "NOVA_CALL_USER",
        "LAN",
        "NOVA_VOICE",
        "NOVA_GEMINI_MODEL",
        "SCREEN_VISION_PROVIDER",
        "OPENROUTER_VISION_MODEL",
        "OPENROUTER_BASE_URL",
        "OLLAMA_HOST",
        "OLLAMA_VISION_MODEL",
        "NOVA_SCREEN_UI",
        "NOVA_NOTIFICATIONS",
        "NOVA_REPLIES",
        "NOVA_WAKE_WORD",
        "NOVA_BARGE_IN",
        "NOVA_PAUSE_MS",
        "NOVA_OWNER_LOCK",
        "NOVA_OWNER_KEY",
        "NOVA_TOUR_DONE",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_OWNER_ID",
        "WHATSAPP_OWNER_NUMBER",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
        "WHATSAPP_ADAPTER",
    }
    secret_keys = {
        "GOOGLE_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "TAVILY_API_KEY",
        "YOUTUBE_API_KEY",
        "DEEPSEEK_API_KEY",
        "ZAI_API_KEY",
        "MINIMAX_API_KEY",
        "ATLASCLOUD_API_KEY",
        "GOOGLE_CALENDAR_ICS",
        "GMAIL_ID",
        "APP_PASS",
        "GMAIL_ADDRESS",
        "GMAIL_APP_PASSWORD",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "NOVA_OWNER_KEY",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_OWNER_ID",
        "WHATSAPP_OWNER_NUMBER",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    }
    updates = {}
    for k in allowed:
        if k in body and body[k] is not None:
            val = str(body[k]).strip()
            if k in secret_keys and (not val or val == "••••••"):
                continue
            updates[k] = val

    if not updates:
        return web.json_response(
            {"ok": False, "error": "No valid settings supplied"}, status=400
        )

    env_path = save_user_env(updates)
    if updates.get("NOVA_TOUR_DONE") == "1":
        try:
            Path(os.path.join(get_default_data_dir(), "setup_complete")).write_text(
                datetime.now().isoformat(), encoding="utf-8"
            )
        except OSError:
            pass
    audit_security_event("CONFIG_UPDATED", f"keys={sorted(updates.keys())}")
    masked_view = {
        k: ("•••• (updated)" if is_secret_key(k) else v) for k, v in updates.items()
    }
    _log_ui_changes(
        "Config / API Keys Saved", {k: ("prev", val) for k, val in masked_view.items()}
    )
    if "USER_NAME" in updates or "NOVA_CALL_USER" in updates or "LAN" in updates:
        _sync_user_preferences(
            actual_name=updates.get("USER_NAME"),
            call_user=updates.get("NOVA_CALL_USER"),
            language=updates.get("LAN"),
        )
    restarted = False
    if callable(_AGENT_HOOKS.get("restart")):
        try:
            _AGENT_HOOKS["restart"]()
            restarted = True
        except Exception as exc:
            return web.json_response(
                {"ok": False, "error": f"Saved, but restart failed: {exc}"}, status=500
            )

    payload = _health_payload()
    payload["savedTo"] = env_path
    payload["restarted"] = restarted
    await HUB.broadcast({"type": "health", "data": payload})
    return web.json_response(payload)


async def handle_agent_restart(request: web.Request) -> web.Response:
    if not _check_owner_lock(request.headers.get("X-Nova-Owner-Key")):
        audit_security_event("OWNER_LOCK_DENIED", "/agent/restart")
        return web.json_response(
            {"ok": False, "error": "Agent restart locked by Owner Lock."}, status=403
        )
    if callable(_AGENT_HOOKS.get("restart")):
        try:
            _AGENT_HOOKS["restart"]()
            audit_security_event("AGENT_RESTARTED", "via HTTP")
            return web.json_response({"ok": True, "restarted": True})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)
    return web.json_response(
        {"ok": False, "error": "Agent lifecycle is managed externally in dev mode"},
        status=400,
    )


async def handle_analyze_screen(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        body = {}
    query = str(
        (body or {}).get("query")
        or "What is currently visible on my screen? Summarize key details and any errors."
    ).strip()
    try:
        res = await asyncio.to_thread(_run_screen_analysis, query)
        return web.json_response(res, status=200 if res.get("ok") else 500)
    except Exception as exc:
        return web.json_response(
            {
                "ok": False,
                "error": str(exc),
                "analysis": f"Screen analysis error: {exc}",
            },
            status=500,
        )


async def handle_voiceprint_enroll(request: web.Request) -> web.Response:
    if not _check_owner_lock(_get_owner_key(request)):
        return web.json_response(
            {"ok": False, "error": "Voiceprint enrollment locked by Owner Lock."},
            status=403,
        )
    _ALLOWED_VP_EXTS = (".webm", ".wav", ".ogg", ".mp3", ".m4a")
    try:
        reader = await request.multipart()
    except Exception as exc:
        return web.json_response(
            {"ok": False, "error": f"Invalid multipart upload: {exc}"}, status=400
        )
    saved: list[dict[str, Any]] = []
    vp_dir = get_voiceprint_dir()
    meta_actual_name = ""
    meta_call_user = ""
    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "actualName":
            meta_actual_name = (await part.text()).strip()
            continue
        if part.name == "callUser":
            meta_call_user = (await part.text()).strip()
            continue
        if len(saved) >= 12:
            break
        fname = os.path.basename(part.filename or f"sample_{len(saved)}.webm")
        ext = os.path.splitext(fname)[1].lower()
        if ext not in _ALLOWED_VP_EXTS:
            return web.json_response(
                {"ok": False, "error": f"Unsupported audio format: {ext or 'none'}"},
                status=400,
            )
        out_path = os.path.join(vp_dir, fname)
        buf = bytearray()
        while True:
            chunk = await part.read_chunk()
            if not chunk:
                break
            if len(buf) + len(chunk) > 10 * 1024 * 1024:
                return web.json_response(
                    {
                        "ok": False,
                        "error": f"Audio clip '{fname}' exceeds 10 MB limit.",
                    },
                    status=413,
                )
            buf.extend(chunk)
        total_bytes = len(buf)

        def _write_clip(path: str, data: bytes) -> None:
            with open(path, "wb") as fh:
                fh.write(data)

        await asyncio.to_thread(_write_clip, out_path, bytes(buf))
        saved.append({"name": fname, "bytes": total_bytes})

    enrolled_at = datetime.now().isoformat()
    profile_data = {
        "enrolled": len(saved) > 0,
        "enrolledAt": enrolled_at,
        "actualName": meta_actual_name or os.environ.get("USER_NAME", ""),
        "callUser": meta_call_user or os.environ.get("NOVA_CALL_USER", ""),
        "sampleCount": len(saved),
        "samples": saved,
    }
    try:
        Path(os.path.join(vp_dir, "voiceprint_profile.json")).write_text(
            json.dumps(profile_data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        save_user_env({"NOVA_VOICEPRINT_ENROLLED": "1" if saved else "0"})
    except Exception:
        pass
    total_kb = round(sum(int(x.get("bytes", 0)) for x in saved) / 1024.0, 1)
    _tlog(
        "MIC",
        f"Voiceprint enrolled: {len(saved)} sample(s) ({total_kb} KB) for {profile_data['actualName'] or 'User'} -> {vp_dir}",
    )
    voice_id_result: dict[str, Any] = {"ok": False, "active": False}
    if saved:
        try:
            if PROJECT_DIR not in sys.path:
                sys.path.insert(0, PROJECT_DIR)
            from Tools.voice_id import build_owner_voiceprint

            voice_id_result = await asyncio.to_thread(
                build_owner_voiceprint, Path(vp_dir), download_model=True
            )
            if voice_id_result.get("ok"):
                _tlog(
                    "MIC",
                    f"Voice ID model ready & owner.npy built from {voice_id_result.get('usedSamples', 0)} clip(s)",
                )
            elif voice_id_result.get("error"):
                _tlog("MIC", f"Voice ID build deferred: {voice_id_result['error']}")
        except Exception as exc:
            voice_id_result = {"ok": False, "active": False, "error": str(exc)}

    await HUB.broadcast({"type": "health", "data": _health_payload()})
    return web.json_response(
        {
            "ok": len(saved) > 0,
            "enrolled": len(saved) > 0,
            "saved": len(saved),
            "files": saved,
            "dir": vp_dir,
            "enrolledAt": enrolled_at,
            "voiceIdActive": bool(voice_id_result.get("active")),
            "voiceIdError": voice_id_result.get("error"),
            "usedSamples": voice_id_result.get("usedSamples", 0),
        }
    )


async def handle_voiceprint_status(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True, **_read_voiceprint_status()})


async def handle_voiceprint_reset(request: web.Request) -> web.Response:
    if not _check_owner_lock(_get_owner_key(request)):
        return web.json_response(
            {"ok": False, "error": "Voiceprint reset locked by Owner Lock."},
            status=403,
        )
    vp_dir = get_voiceprint_dir()
    for fn in os.listdir(vp_dir):
        try:
            os.remove(os.path.join(vp_dir, fn))
        except OSError:
            pass
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from Tools.voice_id import forget_voiceprint

        forget_voiceprint()
    except Exception:
        pass
    try:
        save_user_env({"NOVA_VOICEPRINT_ENROLLED": "0"})
    except Exception:
        pass
    await HUB.broadcast({"type": "health", "data": _health_payload()})
    return web.json_response({"ok": True, "enrolled": False, "dir": vp_dir})


async def handle_friends_voices_list(_request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.group_speaker import (
        get_boss_name,
        get_friends_voices_dir,
        list_friend_profiles,
    )

    return web.json_response(
        {
            "ok": True,
            "boss": get_boss_name(),
            "dir": str(get_friends_voices_dir()),
            "profiles": list_friend_profiles(),
        }
    )


async def handle_friends_voices_upload(request: web.Request) -> web.Response:
    if not _check_owner_lock(_get_owner_key(request)):
        return web.json_response(
            {"ok": False, "error": "Friend voice upload locked by Owner Lock."},
            status=403,
        )
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.group_speaker import (
        _safe_folder_name,
        get_friends_voices_dir,
        list_friend_profiles,
        rebuild_friend_embeddings,
    )

    allowed_exts = (".webm", ".wav", ".ogg", ".mp3", ".m4a")
    try:
        reader = await request.multipart()
    except Exception as exc:
        return web.json_response(
            {"ok": False, "error": f"Invalid multipart upload: {exc}"}, status=400
        )

    friend_name = ""
    style = ""
    language = ""
    topics = ""
    chunks_to_save: list[tuple[str, bytes]] = []
    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "name":
            friend_name = (await part.text()).strip()
        elif part.name == "style":
            style = (await part.text()).strip()
        elif part.name == "language":
            language = (await part.text()).strip()
        elif part.name == "topics":
            topics = (await part.text()).strip()
        else:
            if len(chunks_to_save) >= 12:
                continue
            fname = os.path.basename(part.filename or f"clip_{len(chunks_to_save)}.wav")
            ext = os.path.splitext(fname)[1].lower()
            if ext not in allowed_exts:
                return web.json_response(
                    {"ok": False, "error": f"Unsupported audio format: {ext or 'none'}"},
                    status=400,
                )
            buf = bytearray()
            while True:
                c = await part.read_chunk()
                if not c:
                    break
                buf.extend(c)
                if len(buf) > 10 * 1024 * 1024:
                    return web.json_response(
                        {"ok": False, "error": f"Clip '{fname}' exceeds 10 MB limit."},
                        status=413,
                    )
            chunks_to_save.append((fname, bytes(buf)))

    safe_name = _safe_folder_name(friend_name)
    if not safe_name:
        return web.json_response(
            {"ok": False, "error": "Please enter a valid friend name."}, status=400
        )
    root = get_friends_voices_dir().resolve()
    folder = (root / safe_name).resolve()
    if not folder.is_relative_to(root) or folder == root:
        return web.json_response(
            {"ok": False, "error": "Invalid friend folder name."}, status=400
        )
    folder.mkdir(parents=True, exist_ok=True)
    for fname, data in chunks_to_save:
        (folder / fname).write_bytes(data)

    prof_path = folder / "profile.json"
    existing: dict[str, Any] = {}
    if prof_path.is_file():
        try:
            existing = json.loads(prof_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}
    existing.update(
        {
            "name": safe_name,
            "is_boss": safe_name.lower() in ("boss", "owner"),
            "style": style or existing.get("style", ""),
            "language": language or existing.get("language", ""),
            "topics": [t.strip() for t in topics.split(",") if t.strip()]
            or existing.get("topics", []),
        }
    )
    prof_path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    rebuild_res: dict[str, Any] = {"ok": False, "built": [], "skipped": []}
    if chunks_to_save:
        rebuild_res = await asyncio.to_thread(
            rebuild_friend_embeddings, safe_name, None, download_model=True
        )
    return web.json_response(
        {
            "ok": True,
            "name": safe_name,
            "savedClips": len(chunks_to_save),
            "rebuild": rebuild_res,
            "profiles": list_friend_profiles(),
        }
    )


async def handle_friends_voices_rebuild(request: web.Request) -> web.Response:
    if not _check_owner_lock(_get_owner_key(request)):
        return web.json_response(
            {"ok": False, "error": "Friend voice rebuild locked by Owner Lock."},
            status=403,
        )
    try:
        data = await request.json()
    except Exception:
        data = {}
    name = str(data.get("name") or "").strip()
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.group_speaker import list_friend_profiles, rebuild_friend_embeddings

    res = await asyncio.to_thread(
        rebuild_friend_embeddings, name, None, download_model=True
    )
    return web.json_response({**res, "profiles": list_friend_profiles()})


async def handle_friends_voices_remove(request: web.Request) -> web.Response:
    if not _check_owner_lock(_get_owner_key(request)):
        return web.json_response(
            {"ok": False, "error": "Friend voice remove locked by Owner Lock."},
            status=403,
        )
    try:
        data = await request.json()
    except Exception:
        data = {}
    raw_name = str(data.get("name") or "").strip()
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    import shutil

    from Tools.group_speaker import (
        _safe_folder_name,
        get_friends_voices_dir,
        list_friend_profiles,
    )

    safe_name = _safe_folder_name(raw_name)
    if not safe_name or safe_name.lower() in ("boss", "owner"):
        return web.json_response(
            {"ok": False, "error": "Cannot remove Boss or invalid profile name."},
            status=400,
        )
    root = get_friends_voices_dir().resolve()
    folder = (root / safe_name).resolve()
    if not folder.is_relative_to(root) or folder == root or not folder.is_dir():
        return web.json_response(
            {"ok": False, "error": f"Friend profile '{safe_name}' not found."},
            status=404,
        )
    shutil.rmtree(folder)
    return web.json_response({"ok": True, "removed": safe_name, "profiles": list_friend_profiles()})


def _parse_version_tuple(raw: str) -> tuple[int, ...]:
    cleaned = (raw or "").strip().lstrip("vV")
    nums: list[int] = []
    for part in cleaned.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            break
        nums.append(int(digits))
    while len(nums) > 1 and nums[-1] == 0:
        nums.pop()
    return tuple(nums) or (0,)


def _check_latest_release(force: bool = False) -> dict[str, Any]:
    import httpx

    now = time.time()
    if (
        not force
        and _UPDATE_CACHE["data"] is not None
        and (now - float(_UPDATE_CACHE["at"])) < _UPDATE_CACHE_TTL_S
    ):
        return dict(_UPDATE_CACHE["data"])
    try:
        resp = httpx.get(
            GITHUB_RELEASES_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"NovaVoiceAssistant/{APP_VERSION}",
            },
            timeout=4.0,
        )
        resp.raise_for_status()
        rel = resp.json()
        latest_tag = str(rel.get("tag_name") or "").strip()
        latest_url = str(
            rel.get("html_url")
            or "https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest"
        )
        download_url = latest_url
        assets = rel.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if isinstance(asset, dict):
                    aname = str(asset.get("name") or "").lower()
                    aurl = str(asset.get("browser_download_url") or "").strip()
                    if aname.endswith(".exe") and aurl:
                        download_url = aurl
                        break
        is_newer = _parse_version_tuple(latest_tag) > _parse_version_tuple(APP_VERSION)
        data = {
            "ok": True,
            "currentVersion": APP_VERSION,
            "latestVersion": latest_tag.lstrip("vV") or APP_VERSION,
            "updateAvailable": is_newer,
            "releaseUrl": latest_url,
            "downloadUrl": download_url,
            "releaseName": str(rel.get("name") or latest_tag),
        }
        _UPDATE_CACHE["at"] = now
        _UPDATE_CACHE["data"] = data
        return dict(data)
    except Exception:
        return {
            "ok": False,
            "currentVersion": APP_VERSION,
            "latestVersion": APP_VERSION,
            "updateAvailable": False,
            "releaseUrl": "https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest",
            "downloadUrl": "https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest",
        }


async def handle_update_check(request: web.Request) -> web.Response:
    """Non-blocking GitHub Releases version check."""
    force = request.query.get("force", "").strip().lower() in ("1", "true", "yes")
    result = await asyncio.to_thread(_check_latest_release, force)
    return web.json_response(result)


def _build_diagnostics_zip() -> bytes:
    """Build a redacted diagnostics zip (logs, recent actions, and boolean config summary)."""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.nova_store import recent_actions, redact

    custom_dir = os.environ.get("NOVA_DATA_DIR", "").strip()
    data_dir = Path(custom_dir) if custom_dir else Path(get_default_data_dir())
    health = _health_payload()
    summary = {
        "generatedAt": datetime.now().isoformat(),
        "appVersion": APP_VERSION,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "health": {
            "ok": health.get("ok"),
            "hasLiveKit": health.get("hasLiveKit"),
            "hasRemoteTokenEndpoint": health.get("hasRemoteTokenEndpoint"),
            "hasGoogleKey": health.get("hasGoogleKey"),
            "hasGroqKey": health.get("hasGroqKey"),
            "hasTavilyKey": health.get("hasTavilyKey"),
            "hasYouTubeKey": health.get("hasYouTubeKey"),
            "hasOpenRouterKey": health.get("hasOpenRouterKey"),
            "hasGmail": health.get("hasGmail"),
            "hasCalendarIcs": health.get("hasCalendarIcs"),
            "agentStatus": health.get("agentStatus"),
            "security": health.get("security"),
            "voiceprint": {
                "enrolled": (health.get("voiceprint") or {}).get("enrolled"),
                "modelReady": (health.get("voiceprint") or {}).get("modelReady"),
                "voiceIdActive": (health.get("voiceprint") or {}).get("voiceIdActive"),
                "sampleCount": (health.get("voiceprint") or {}).get("sampleCount"),
            },
        },
        "envSources": health.get("envSources"),
        "stats": read_stats(HUB.first_word_s, HUB.avg_response_s, HUB.model_latency_s),
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("summary.json", redact(json.dumps(summary, indent=2, default=str)))
        try:
            actions = recent_actions(50)
            zf.writestr(
                "actions_recent.json",
                redact(json.dumps(actions, indent=2, default=str)),
            )
        except Exception as exc:
            zf.writestr("actions_recent.json", redact(json.dumps({"error": str(exc)})))

        log_dir = data_dir / "logs"
        if log_dir.is_dir():
            for log_file in sorted(log_dir.glob("*.log*")):
                if not log_file.is_file():
                    continue
                try:
                    raw = log_file.read_bytes()[-200_000:].decode(
                        "utf-8", errors="replace"
                    )
                    zf.writestr(f"logs/{log_file.name}", redact(raw))
                except Exception:
                    pass
    return buf.getvalue()


async def handle_diagnostics_export(_request: web.Request) -> web.Response:
    """Download a redacted diagnostics zip bundle."""
    payload = await asyncio.to_thread(_build_diagnostics_zip)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    audit_security_event("DIAGNOSTICS_EXPORTED", f"bytes={len(payload)}")
    return web.Response(
        body=payload,
        headers={
            "Content-Type": "application/zip",
            "Content-Disposition": f'attachment; filename="nova-diagnostics-{ts}.zip"',
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        },
    )


async def handle_diagnostics_logs(request: web.Request) -> web.Response:
    """Searchable, level-filtered, redacted real-time diagnostics log entries."""
    from diagnostics_log import DIAG_LOG

    q = (request.query.get("q") or "").strip()
    level = (request.query.get("level") or "").strip()
    source = (request.query.get("source") or "").strip()
    try:
        limit = int(request.query.get("limit") or "250")
    except ValueError:
        limit = 250
    entries = DIAG_LOG.query(q=q, level=level, source=source, limit=limit)
    return web.json_response({"ok": True, "logs": entries, "count": len(entries)})


async def handle_diagnostics_files(_request: web.Request) -> web.Response:
    """List rotating diagnostics log files with sizes and timestamps."""
    from diagnostics_log import DIAG_LOG

    return web.json_response({"ok": True, "files": DIAG_LOG.list_files(), "logDir": str(DIAG_LOG.log_dir())})


async def handle_diagnostics_rotate(_request: web.Request) -> web.Response:
    """Rotate diagnostics log file on demand."""
    from diagnostics_log import DIAG_LOG

    ok = DIAG_LOG.rotate_now()
    return web.json_response({"ok": ok, "files": DIAG_LOG.list_files()})


def _on_wake_event(entry: dict[str, Any]) -> None:
    _tlog(
        "WAKE",
        f"trigger={entry.get('trigger')} conf={entry.get('confidence')} cmd={str(entry.get('command') or '')[:80]!r}",
    )
    try:
        HUB.broadcast_sync({"type": "wake_event", "event": entry})
    except Exception:
        pass


def _create_wake_engine():
    try:
        from wake_engine import WakeActivationEngine

        return WakeActivationEngine(on_wake=_on_wake_event)
    except Exception as exc:
        _tlog("WAKE", f"Wake engine unavailable: {exc}", err=True)
        return None


WAKE_ENGINE = None
_WAKE_LOCK = threading.Lock()
_SHUTTING_DOWN = False


def _ensure_wake_engine():
    global WAKE_ENGINE
    if _SHUTTING_DOWN:
        return None
    with _WAKE_LOCK:
        if WAKE_ENGINE is None and not _SHUTTING_DOWN:
            WAKE_ENGINE = _create_wake_engine()
        return WAKE_ENGINE


async def handle_wake_state(_request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    return web.json_response({"ok": True, **we.state()})


async def handle_wake_config(request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    try:
        patch = await request.json()
    except Exception:
        patch = {}
    if not isinstance(patch, dict):
        return web.json_response({"ok": False, "error": "Expected JSON object"}, status=400)
    state = we.update_config(patch)
    HUB.broadcast_sync({"type": "wake_state", "state": state})
    return web.json_response({"ok": True, **state})


async def handle_wake_handoff(request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    mode = str(body.get("mode") or "standby")
    speaking = body.get("assistantSpeaking")
    state = we.set_handoff(mode, assistant_speaking=speaking if isinstance(speaking, bool) else None)
    HUB.broadcast_sync({"type": "wake_state", "state": state})
    return web.json_response({"ok": True, **state})


async def handle_wake_test(request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    try:
        body = await request.json()
    except Exception:
        body = {}
    trigger = str(body.get("trigger") or "double_clap")
    command = str(body.get("command") or "")
    entry = we.trigger_test(trigger=trigger, command=command)
    return web.json_response({"ok": True, "event": entry})


async def handle_wake_history(request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    try:
        limit = int(request.query.get("limit") or "50")
    except ValueError:
        limit = 50
    return web.json_response({"ok": True, "history": we.get_history(limit=limit)})


async def handle_wake_history_clear(_request: web.Request) -> web.Response:
    we = _ensure_wake_engine()
    if we is None:
        return web.json_response({"ok": False, "error": "Wake engine unavailable"}, status=503)
    we.clear_history()
    return web.json_response({"ok": True, "history": []})


async def handle_continuity_state(_request: web.Request) -> web.Response:
    from Tools.continuity_bridge import continuity_bridge

    return web.json_response(
        {"ok": True, **continuity_bridge.pairing_info(ensure_pin=False)}
    )


async def handle_continuity_start(request: web.Request) -> web.Response:
    from Tools.continuity_bridge import continuity_bridge

    try:
        data = await request.json()
    except Exception:
        data = {}
    use_tls = data.get("use_tls")
    try:
        await asyncio.to_thread(
            continuity_bridge.start,
            None,
            int(data["port"]) if data.get("port") else None,
            bool(use_tls) if use_tls is not None else None,
        )
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)
    return web.json_response(
        {"ok": True, **continuity_bridge.pairing_info(ensure_pin=True)}
    )


async def handle_continuity_stop(_request: web.Request) -> web.Response:
    from Tools.continuity_bridge import continuity_bridge

    msg = await asyncio.to_thread(continuity_bridge.stop)
    return web.json_response(
        {"ok": True, "message": msg, **continuity_bridge.pairing_info(ensure_pin=False)}
    )


async def handle_continuity_pin(_request: web.Request) -> web.Response:
    from Tools.continuity_bridge import continuity_bridge

    if not continuity_bridge.is_running():
        info = continuity_bridge.pairing_info(ensure_pin=False)
        if info.get("external"):
            return web.json_response(
                {
                    "ok": False,
                    "error": f"Bridge is running in another process (PID {info['owner_pid']}); regenerate PIN there.",
                    **info,
                },
                status=409,
            )
        return web.json_response(
            {"ok": False, "error": "Continuity bridge is not running."}, status=409
        )
    continuity_bridge.generate_pin()
    return web.json_response(
        {"ok": True, **continuity_bridge.pairing_info(ensure_pin=True)}
    )


async def handle_continuity_revoke(request: web.Request) -> web.Response:
    from Tools.continuity_bridge import continuity_bridge, revoke_device

    try:
        data = await request.json()
    except Exception:
        data = {}
    res = await asyncio.to_thread(
        revoke_device,
        str(data.get("id") or data.get("name") or ""),
        bool(data.get("all")),
    )
    code = 200 if res.get("ok") else 404
    return web.json_response(
        {**res, **continuity_bridge.pairing_info(ensure_pin=False)}, status=code
    )


async def handle_safety_state(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True, **HUB.safety_state})


async def handle_safety_decision_get(request: web.Request) -> web.Response:
    """Polled by agent.py while a high-risk tool waits for approval."""
    cid = str(request.query.get("id") or "")
    if cid and cid in HUB.safety_decisions:
        value = HUB.safety_decisions.pop(cid)
        return web.json_response({"approved": bool(value)})
    return web.json_response({"pending": True})


async def handle_safety_decision(request: web.Request) -> web.Response:
    """Allow / Deny button from the Nova UI status pill."""
    try:
        data = await request.json()
    except Exception:
        data = {}
    cid = str(data.get("id") or request.query.get("id") or "")
    approved = bool(data.get("approved"))
    if cid:
        HUB.safety_decisions[cid] = approved
        pending = HUB.safety_state.get("pending")
        if isinstance(pending, dict) and pending.get("id") == cid:
            HUB.safety_state["pending"] = None
        _tlog("SAFETY", f"decision id={cid} approved={approved}")
    await HUB.broadcast({"type": "safety_state", "state": HUB.safety_state})
    return web.json_response({"ok": True, "id": cid, "approved": approved})


async def _broadcast_presence_state(*, nudge_pulse: bool = False) -> None:
    """Broadcast compact `nova_presence_state` to all connected WebGL2 orb HUDs."""
    emo = HUB.last_emotion_state if isinstance(HUB.last_emotion_state, dict) else {}
    nm = (
        HUB.last_night_mode_state if isinstance(HUB.last_night_mode_state, dict) else {}
    )
    raw_int = emo.get("intensity", 0.0)
    if isinstance(raw_int, (int, float)):
        intensity = max(0.0, min(1.0, float(raw_int)))
    else:
        intensity = {
            "mild": 0.35,
            "moderate": 0.65,
            "strong": 0.95,
        }.get(
            str(raw_int).strip().lower(),
            max(0.0, min(1.0, float(emo.get("confidence") or 0.3))),
        )
    payload = {
        "type": "nova_presence_state",
        "mood": str(emo.get("mood") or "neutral"),
        "intensity": round(intensity, 2),
        "night_mode": bool(nm.get("active")),
        "nudge_pulse": bool(nudge_pulse),
    }
    await HUB.broadcast(payload)


async def handle_agent_event(request: web.Request) -> web.Response:
    """Internal IPC endpoint for agent.py to push state/transcript/tool events into WebSocket clients."""
    try:
        ev = await request.json()
    except Exception:
        return web.json_response({"ok": False}, status=400)
    if isinstance(ev, dict):
        etype = ev.get("type")
        if etype == "agent_state":
            st = str(ev.get("state") or "idle")
            win32 = _AGENT_HOOKS.get("win32_shell")
            if win32:
                win32.set_orb_state(st)
            if st in ("listening", "thinking", "speaking"):
                _tlog("AGENT", f"state={st}")
        elif etype == "transcript":
            item = ev.get("item") or {}
            who = "USER" if item.get("who") == "user" else "NOVA"
            txt = str(item.get("text") or "").strip()
            if txt:
                now = time.monotonic()
                sig = (who, txt, now)
                if not (
                    HUB._last_chat_sig
                    and HUB._last_chat_sig[0] == who
                    and HUB._last_chat_sig[1] == txt
                    and (now - HUB._last_chat_sig[2]) < 4.0
                ):
                    HUB._last_chat_sig = sig
                    _log_chat_turn(who, txt)
        elif etype == "safety_state":
            st = ev.get("state")
            if isinstance(st, dict):
                HUB.safety_state.update(st)
                await HUB.broadcast({"type": "safety_state", "state": HUB.safety_state})
        elif etype == "confirm_request":
            cid = str(ev.get("id") or "")
            HUB.safety_state["pending"] = {
                "id": cid,
                "tool": str(ev.get("tool") or ""),
                "summary": str(ev.get("summary") or "")[:300],
            }
            _tlog(
                "SAFETY",
                f"confirmation requested: {HUB.safety_state['pending']['tool']}",
            )
            await HUB.broadcast({"type": "safety_state", "state": HUB.safety_state})
        elif etype == "instant_action":
            _tlog("INSTANT", f"{ev.get('text')} -> {ev.get('reply')}")
        elif etype == "pointer_cue":
            win32 = _AGENT_HOOKS.get("win32_shell")
            if win32 and hasattr(win32, "show_pointer_cue"):
                try:
                    win32.show_pointer_cue(
                        int(ev.get("x", 0)),
                        int(ev.get("y", 0)),
                        kind=str(ev.get("kind") or "click"),
                        label=str(ev.get("label") or ""),
                        duration=ev.get("duration"),
                    )
                except Exception:
                    pass
        elif etype == "tool_event":
            item = ev.get("item") or {}
            _tlog(
                "TOOL",
                f"{item.get('name')}({str(item.get('args', ''))[:90]}) -> {str(item.get('result', ''))[:120]}",
            )
        elif etype == "agent_runtime":
            HUB.livekit_room_state = (
                "connected" if ev.get("livekitConnected") else "disconnected"
            )
            HUB.ai_model_connected = bool(ev.get("aiConnected"))
            HUB.offline_fallback = bool(ev.get("offlineFallback"))
            HUB.runtime_voice = str(ev.get("voice") or HUB.runtime_voice)
            HUB.runtime_model = str(ev.get("model") or HUB.runtime_model)
            _print_status_dashboard(HUB)
        elif etype == "context_suggestion":
            item = ev.get("item")
            if isinstance(item, dict):
                HUB.last_context_suggestion = ev
                app_name = str(item.get("app") or "").strip()
                nxt = str(item.get("predicted_next") or "").strip()
                if nxt:
                    _tlog("CONTEXT", f"{app_name or 'desktop'} -> next: {nxt}")
        elif etype == "emotion_state":
            st = ev.get("state")
            if isinstance(st, dict):
                HUB.last_emotion_state = st
                await _broadcast_presence_state(nudge_pulse=False)
                _tlog(
                    "EMOTION",
                    f"mood={st.get('mood', 'neutral')} "
                    f"({st.get('intensity', 'mild')}, pillar={st.get('pillar') or 'none'})",
                )
        elif etype == "care_checkin":
            HUB.last_care_checkin = ev
            _tlog("CARE", f"check-in: {ev.get('kind', 'general')}")
        elif etype == "proactive_nudge":
            win32 = _AGENT_HOOKS.get("win32_shell")
            if win32 and hasattr(win32, "trigger_nudge_pulse"):
                try:
                    win32.trigger_nudge_pulse()
                except Exception:
                    pass
            await _broadcast_presence_state(nudge_pulse=True)
            _tlog("PROACTIVE", f"nudge: {ev.get('kind', 'general')}")
        elif etype == "focus_mode_state":
            st = ev.get("state")
            if isinstance(st, dict):
                _tlog(
                    "FOCUS",
                    f"cat={st.get('category', 'other')} "
                    f"focus={bool(st.get('focusMode'))} call={bool(st.get('onCall'))}",
                )
        elif etype == "night_mode_state":
            st = ev.get("state")
            if isinstance(st, dict):
                HUB.last_night_mode_state = st
                win32 = _AGENT_HOOKS.get("win32_shell")
                if win32 and hasattr(win32, "set_night_mode"):
                    try:
                        win32.set_night_mode(bool(st.get("active")))
                    except Exception:
                        pass
                await HUB.broadcast({"type": "night_mode_state", "state": st})
                await _broadcast_presence_state(nudge_pulse=False)
                _tlog(
                    "NIGHT",
                    f"active={bool(st.get('active'))} "
                    f"({st.get('reason', 'normal')}, {st.get('schedule', '')})",
                )
        elif etype == "latency":
            resp_s = ev.get("response_s")
            if isinstance(resp_s, (int, float)):
                HUB.first_word_s = round(float(resp_s), 2)
            avg_s = ev.get("avg_s")
            if isinstance(avg_s, (int, float)):
                HUB.avg_response_s = round(float(avg_s), 2)
            mod_s = ev.get("model_s")
            if isinstance(mod_s, (int, float)):
                HUB.model_latency_s = round(float(mod_s), 2)
            if HUB.first_word_s is not None:
                avg_lbl = (
                    f", avg {HUB.avg_response_s:.2f}s"
                    if HUB.avg_response_s is not None
                    else ""
                )
                _tlog("LATENCY", f"response={HUB.first_word_s:.2f}s{avg_lbl}")
        elif etype == "map_update":
            HUB.last_map_state = ev
            _tlog(
                "MAPS",
                f"{ev.get('mode', 'map')}: {str(ev.get('title') or '')[:80]}",
            )
            alert = ev.get("commuteAlert")
            if isinstance(alert, dict):
                pill_text = str(
                    alert.get("pillText") or alert.get("title") or "Commute alert"
                )[:36]
                win32 = _AGENT_HOOKS.get("win32_shell")
                if win32 and not HUB.pilot_active:
                    try:
                        win32.set_pilot(True, "ready", 1, pill_text, 0.0)
                        loop = asyncio.get_running_loop()

                        def _hide_commute_pill() -> None:
                            if not HUB.pilot_active:
                                try:
                                    win32.set_pilot(False, "done", 1, "ready", 0.0)
                                except Exception:
                                    pass

                        loop.call_later(12.0, _hide_commute_pill)
                    except Exception:
                        pass
        elif etype == "shopping_update":
            HUB.last_shopping_state = ev
            mode = str(ev.get("mode") or "search")
            sdata = ev.get("data") if isinstance(ev.get("data"), dict) else {}
            if mode == "search":
                count = len(sdata.get("products") or [])
                summary = (
                    f"search '{str(sdata.get('query') or '')[:40]}' -> {count} items"
                )
            elif mode == "cart_added":
                item = sdata.get("item") if isinstance(sdata.get("item"), dict) else {}
                summary = f"cart_added -> {str(item.get('title') or '')[:50]}"
            elif mode == "price_alert":
                alerts = sdata.get("alerts") or []
                summary = f"price_alert -> {len(alerts)} alert(s), {len(sdata.get('watches') or [])} watch(es)"
            else:
                summary = f"{mode} -> {len(sdata.get('orders') or [])} update(s)"
            _tlog("TOOL", f"shopping_update({summary})")
            pill_text = ""
            if mode == "price_alert":
                alerts = sdata.get("alerts") or []
                if alerts and isinstance(alerts[0], dict):
                    pill_text = f"Drop: {str(alerts[0].get('title') or '')[:18]} {alerts[0].get('priceFormatted', '')}"[
                        :36
                    ]
            elif mode == "cart_added":
                item = sdata.get("item") if isinstance(sdata.get("item"), dict) else {}
                pill_text = f"In cart: {str(item.get('title') or 'item')[:26]}"[:36]
            if pill_text:
                win32 = _AGENT_HOOKS.get("win32_shell")
                if win32 and not HUB.pilot_active:
                    try:
                        win32.set_pilot(True, "ready", 1, pill_text, 0.0)
                        loop = asyncio.get_running_loop()

                        def _hide_shop_pill() -> None:
                            if not HUB.pilot_active:
                                try:
                                    win32.set_pilot(False, "done", 1, "ready", 0.0)
                                except Exception:
                                    pass

                        loop.call_later(10.0, _hide_shop_pill)
                    except Exception:
                        pass
        elif etype == "error":
            HUB.ai_model_connected = False
            _tlog("ERROR", str(ev.get("message") or ev), err=True)
        elif etype == "rag_update":
            HUB.last_rag_state = ev
            mode = str(ev.get("mode") or "update")
            if mode == "citations":
                _tlog(
                    "RAG",
                    f"citations={len(ev.get('citations') or [])} query={str(ev.get('query') or '')[:50]!r}",
                )
            elif mode == "progress":
                _tlog(
                    "RAG",
                    f"indexed {ev.get('indexed', 0)}/{ev.get('total', 0)} ({ev.get('status', '')})",
                )
        elif etype == "remote_status":
            if isinstance(ev.get("status"), dict):
                HUB.last_remote_status = ev["status"]
        elif etype == "remote_alert":
            _tlog(
                "REMOTE",
                f"approval toast: {ev.get('action', '')} via {ev.get('channel', '')}",
            )
        elif etype == "widget_update":
            w_meta = ev.get("widget") if isinstance(ev.get("widget"), dict) else {}
            wid = str(ev.get("widget_id") or w_meta.get("widget_id") or "").strip()
            if wid:
                sse_payload: dict[str, Any] = dict(ev)
                if ev.get("mode") == "updated" and ev.get("has_html"):
                    try:
                        if PROJECT_DIR not in sys.path:
                            sys.path.insert(0, PROJECT_DIR)
                        from Tools.widget_forge import get_widget

                        full = await asyncio.to_thread(get_widget, wid)
                        if full:
                            sse_payload["html_content"] = _inject_iframe_csp(
                                str(full.get("html_content") or "")
                            )
                            sse_payload["widget"] = {
                                k: v for k, v in full.items() if k != "html_content"
                            }
                    except Exception:
                        pass
                HUB.publish_widget_event(wid, sse_payload)
        await HUB.broadcast(ev)
    return web.json_response({"ok": True})


async def handle_maps_config(_request: web.Request) -> web.Response:
    """Return non-sensitive Maps UI configuration (never leaks server-only GOOGLE_API_KEY)."""
    browser_key = _clean_val("GOOGLE_MAPS_API_KEY")
    has_server_key = bool(browser_key or _clean_val("GOOGLE_API_KEY"))
    return web.json_response(
        {
            "ok": True,
            "hasKey": has_server_key,
            "hasBrowserKey": bool(browser_key),
            "apiKey": browser_key,
            "lastMap": HUB.last_map_state,
        }
    )


async def handle_maps_streetview(request: web.Request) -> web.Response:
    """Proxy Street View Static API thumbnail server-side so no API key appears in the DOM."""
    key = _clean_val("GOOGLE_MAPS_API_KEY") or _clean_val("GOOGLE_API_KEY")
    if not key:
        return web.json_response(
            {"ok": False, "error": "Maps API key not configured"}, status=503
        )
    lat_raw = request.query.get("lat", "").strip()
    lng_raw = request.query.get("lng", "").strip()
    try:
        lat = float(lat_raw)
        lng = float(lng_raw)
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            raise ValueError("out of range")
    except ValueError:
        return web.json_response({"ok": False, "error": "Invalid lat/lng"}, status=400)
    size_raw = request.query.get("size", "640x320").strip()
    size = (
        size_raw
        if size_raw in ("640x320", "480x240", "640x360", "320x180")
        else "640x320"
    )
    sv_url = "https://maps.googleapis.com/maps/api/streetview"
    params = {
        "size": size,
        "location": f"{lat:.6f},{lng:.6f}",
        "fov": "85",
        "pitch": "5",
        "source": "outdoor",
        "key": key,
    }
    try:
        async with ClientSession(timeout=ClientTimeout(total=8)) as session:
            async with session.get(sv_url, params=params) as resp:
                if resp.status != 200:
                    return web.Response(status=502, text="Street View unavailable")
                body = await resp.read()
                ctype = resp.headers.get("Content-Type", "image/jpeg")
                return web.Response(body=body, content_type=ctype.split(";", 1)[0])
    except Exception:
        return web.Response(status=502, text="Street View request failed")


async def handle_shopping_state(_request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import get_shopping_state

    return web.json_response(
        {"ok": True, **await asyncio.to_thread(get_shopping_state)}
    )


async def handle_shopping_search(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import search_products_impl

    try:
        body = await request.json()
    except Exception:
        body = {}
    query = str((body or {}).get("query") or "").strip()
    stores = (body or {}).get("stores")
    max_price_raw = (body or {}).get("maxPrice")
    max_price = (
        int(max_price_raw)
        if isinstance(max_price_raw, (int, float)) and max_price_raw > 0
        else None
    )
    sort_by = str((body or {}).get("sortBy") or "relevance")
    _tlog("TOOL", f"search_products(query={query[:60]!r}, sort={sort_by})")
    res = await search_products_impl(
        query,
        stores=stores if isinstance(stores, list) else None,
        max_price=max_price,
        sort_by=sort_by,
    )
    return web.json_response(res, status=200 if res.get("ok") else 400)


async def handle_shopping_cart_add(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import add_to_cart_impl

    try:
        body = await request.json()
    except Exception:
        body = {}
    url = str((body or {}).get("productUrl") or "").strip()
    store = str((body or {}).get("store") or "").strip()
    size = str((body or {}).get("size") or "").strip()
    color = str((body or {}).get("color") or "").strip()
    title = str((body or {}).get("title") or "").strip()
    price_raw = (body or {}).get("price")
    price = (
        int(price_raw)
        if isinstance(price_raw, (int, float)) and price_raw > 0
        else None
    )
    image_url = str((body or {}).get("imageUrl") or "").strip()
    _tlog("TOOL", f"add_to_cart(store={store!r}, size={size!r}, color={color!r})")
    res = await add_to_cart_impl(
        url,
        store=store,
        size=size,
        color=color,
        title=title,
        price=price,
        image_url=image_url,
    )
    code = 200 if res.get("ok") else (403 if res.get("blocked") else 400)
    return web.json_response(res, status=code)


async def handle_shopping_watch_add(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import list_price_watches, save_price_watch

    try:
        body = await request.json()
    except Exception:
        body = {}
    url = str((body or {}).get("productUrl") or "").strip()
    store = str((body or {}).get("store") or "").strip()
    title = str((body or {}).get("title") or "").strip()
    image_url = str((body or {}).get("imageUrl") or "").strip()
    try:
        target_price = int((body or {}).get("targetPrice") or 0)
    except (TypeError, ValueError):
        target_price = 0
    price_raw = (body or {}).get("currentPrice")
    current_price = (
        int(price_raw)
        if isinstance(price_raw, (int, float)) and price_raw > 0
        else None
    )
    if not url or target_price <= 0:
        return web.json_response(
            {"ok": False, "error": "productUrl and positive targetPrice required"},
            status=400,
        )
    watch = await asyncio.to_thread(
        save_price_watch, url, store, target_price, title, current_price, image_url
    )
    watches = await asyncio.to_thread(list_price_watches, True)
    _tlog("TOOL", f"track_product_price(store={store!r}, target={target_price})")
    ev = {
        "type": "shopping_update",
        "mode": "price_alert",
        "data": {"watches": watches, "added": watch, "alerts": []},
        "autoOpen": False,
        "ts": int(time.time() * 1000),
    }
    HUB.last_shopping_state = ev
    await HUB.broadcast(ev)
    return web.json_response({"ok": True, "watch": watch, "watches": watches})


async def handle_shopping_watch_delete(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import delete_price_watch, list_price_watches

    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        watch_id = int((body or {}).get("id") or 0)
    except (TypeError, ValueError):
        watch_id = 0
    deleted = (
        await asyncio.to_thread(delete_price_watch, watch_id) if watch_id > 0 else False
    )
    watches = await asyncio.to_thread(list_price_watches, True)
    ev = {
        "type": "shopping_update",
        "mode": "price_alert",
        "data": {"watches": watches, "alerts": []},
        "autoOpen": False,
        "ts": int(time.time() * 1000),
    }
    HUB.last_shopping_state = ev
    await HUB.broadcast(ev)
    return web.json_response({"ok": deleted, "watches": watches})


async def handle_shopping_orders(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.ecommerce_tool import fetch_order_status_emails

    store = (request.query.get("store") or "all").strip()
    try:
        orders = await asyncio.to_thread(fetch_order_status_emails, store, 8)
    except Exception as exc:
        return web.json_response(
            {"ok": False, "error": str(exc), "orders": []}, status=500
        )
    _tlog("TOOL", f"check_order_status(store={store!r}) -> {len(orders)} update(s)")
    ev = {
        "type": "shopping_update",
        "mode": "orders",
        "data": {"store": store, "orders": orders},
        "autoOpen": False,
        "ts": int(time.time() * 1000),
    }
    HUB.last_shopping_state = ev
    await HUB.broadcast(ev)
    return web.json_response({"ok": True, "orders": orders})


async def handle_remote_state(_request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.remote_bridge import remote_bridge

    status = remote_bridge.get_status()
    HUB.last_remote_status = status
    return web.json_response({"ok": True, **status})


async def handle_remote_toggle(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.remote_bridge import remote_bridge

    try:
        body = await request.json()
    except Exception:
        body = {}
    enable = body.get("enabled")
    if enable is None:
        enable = not remote_bridge.get_status().get("running", False)
    status = await (remote_bridge.start() if enable else remote_bridge.stop())
    HUB.last_remote_status = status
    await HUB.broadcast({"type": "remote_status", "status": status})
    return web.json_response({"ok": True, **status})


async def handle_remote_audit(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.remote_bridge import get_audit_logs

    try:
        limit = int(request.query.get("limit", "25"))
    except ValueError:
        limit = 25
    return web.json_response({"ok": True, "audit": get_audit_logs(limit=limit)})


async def handle_whatsapp_webhook_get(request: web.Request) -> web.Response:
    verify_token = _clean_val("WHATSAPP_VERIFY_TOKEN")
    mode = request.query.get("hub.mode", "")
    token = request.query.get("hub.verify_token", "")
    challenge = request.query.get("hub.challenge", "")
    if (
        mode == "subscribe"
        and verify_token
        and hmac.compare_digest(token, verify_token)
    ):
        return web.Response(text=challenge, content_type="text/plain")
    return web.Response(status=403, text="Forbidden")


async def handle_whatsapp_webhook_post(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.remote_bridge import remote_bridge, verify_whatsapp_signature

    raw_body = await request.read()
    sig = request.headers.get("X-Hub-Signature-256", "")
    if not verify_whatsapp_signature(raw_body, sig):
        return web.json_response(
            {"ok": False, "error": "Invalid signature"}, status=403
        )
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)
    res = await remote_bridge.handle_whatsapp_webhook(payload)
    return web.json_response(res)


async def handle_rag_state(_request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import get_rag_state

    return web.json_response({"ok": True, **await asyncio.to_thread(get_rag_state)})


async def handle_rag_folder_add(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import add_watched_folder, index_folder_sync

    try:
        body = await request.json()
    except Exception:
        body = {}
    folder = str((body or {}).get("folderPath") or "").strip()
    if not folder:
        return web.json_response(
            {"ok": False, "error": "folderPath is required"}, status=400
        )
    res = await asyncio.to_thread(add_watched_folder, folder)
    if not res.get("ok"):
        return web.json_response(res, status=400)
    asyncio.create_task(asyncio.to_thread(index_folder_sync, res["folder"]))
    return web.json_response(res)


async def handle_rag_folder_remove(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import remove_watched_folder

    try:
        body = await request.json()
    except Exception:
        body = {}
    folder = str((body or {}).get("folderPath") or "").strip()
    if not folder:
        return web.json_response(
            {"ok": False, "error": "folderPath is required"}, status=400
        )
    res = await asyncio.to_thread(remove_watched_folder, folder)
    return web.json_response(res)


async def handle_rag_reindex(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import index_folder_sync, load_watched_folders

    try:
        body = await request.json()
    except Exception:
        body = {}
    single = str((body or {}).get("folderPath") or "").strip()
    force = bool((body or {}).get("force", False))
    targets = [single] if single else await asyncio.to_thread(load_watched_folders)
    if not targets:
        return web.json_response(
            {"ok": False, "error": "No watched folders configured."}, status=400
        )

    async def _run_all() -> None:
        for folder in targets:
            await asyncio.to_thread(index_folder_sync, folder, force=force)

    asyncio.create_task(_run_all())
    return web.json_response({"ok": True, "queued": len(targets)})


async def handle_rag_search(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import search_my_files_sync

    try:
        body = await request.json()
    except Exception:
        body = {}
    query = str((body or {}).get("query") or "").strip()
    top_k = int((body or {}).get("topK") or 5)
    file_filter = str((body or {}).get("fileFilter") or "").strip()
    if not query:
        return web.json_response(
            {"ok": False, "error": "query is required"}, status=400
        )
    try:
        citations = await asyncio.to_thread(
            search_my_files_sync, query, top_k, file_filter
        )
        return web.json_response({"ok": True, "query": query, "citations": citations})
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def handle_rag_open(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.local_rag_tool import validate_open_path

    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_path = str((body or {}).get("filePath") or "").strip()
    safe_path = await asyncio.to_thread(validate_open_path, raw_path)
    if safe_path is None:
        return web.json_response(
            {
                "ok": False,
                "error": "File path is not inside an indexed or watched folder.",
            },
            status=403,
        )
    try:
        if os.name == "nt":
            os.startfile(str(safe_path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(safe_path)])
        return web.json_response({"ok": True, "filePath": str(safe_path)})
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


# ---------------------------------------------------------------------------
# Live Widget Forge (sandboxed floating micro-widgets)
# ---------------------------------------------------------------------------

_WIDGET_PIN_SECRET = secrets.token_bytes(32)

_WIDGET_IFRAME_CSP = (
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; font-src data:; connect-src 'none';\">"
)


def _widget_pin_token(widget_id: str) -> str:
    """Mint a pin-only HMAC capability so the isolated widget window needs no session cookie."""
    return hmac.new(
        _WIDGET_PIN_SECRET, widget_id.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _check_widget_pin_token(request: web.Request, widget_id: str) -> bool:
    got = (request.headers.get("X-Widget-Token") or "").strip()
    if not got or not widget_id:
        return False
    expected = _widget_pin_token(widget_id)
    return hmac.compare_digest(got, expected)


def _inject_iframe_csp(widget_html: str) -> str:
    """Inject a strict offline CSP inside the widget srcdoc so JS cannot reach any network."""
    low = widget_html.lower()
    head_idx = low.find("<head")
    if head_idx != -1:
        close_idx = widget_html.find(">", head_idx)
        if close_idx != -1:
            return (
                widget_html[: close_idx + 1]
                + _WIDGET_IFRAME_CSP
                + widget_html[close_idx + 1 :]
            )
    return _WIDGET_IFRAME_CSP + widget_html


def _render_widget_wrapper(widget: dict[str, Any]) -> str:
    """Build the minimal frameless titlebar hosting widget HTML in an opaque sandbox iframe."""
    safe_id = html.escape(str(widget.get("widget_id") or ""), quote=True)
    safe_title = html.escape(str(widget.get("title") or "Nova Widget"), quote=True)
    safe_type = html.escape(
        str(widget.get("widget_type") or "custom").upper(), quote=True
    )
    pinned = bool(widget.get("is_pinned", 1))
    # Escape before placing inside srcdoc so generated markup can never break out into parent DOM.
    safe_srcdoc = html.escape(
        _inject_iframe_csp(str(widget.get("html_content") or "")), quote=True
    )
    pin_class = "wf-btn is-pinned" if pinned else "wf-btn"
    pin_pressed = "true" if pinned else "false"
    pin_token = _widget_pin_token(str(widget.get("widget_id") or ""))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} — Nova Widget</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: #0b0d12;
    color: #f3f4f6;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  .wf-shell {{
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    border: 1px solid rgba(255, 42, 31, 0.28);
  }}
  .wf-bar {{
    height: 30px;
    min-height: 30px;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 6px 0 10px;
    background: linear-gradient(90deg, #16070a 0%, #0e1017 100%);
    border-bottom: 1px solid rgba(255, 42, 31, 0.22);
    user-select: none;
    -webkit-app-region: drag;
  }}
  .wf-dot {{
    width: 6px;
    height: 6px;
    border-radius: 999px;
    background: linear-gradient(135deg, #ff2a1f, #fbbf24);
    flex-shrink: 0;
  }}
  .wf-title {{
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.02em;
    color: #ffe8e4;
  }}
  .wf-badge {{
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #fbbf24;
    background: rgba(251, 191, 36, 0.12);
    border: 1px solid rgba(251, 191, 36, 0.28);
    border-radius: 4px;
    padding: 1px 5px;
    flex-shrink: 0;
  }}
  .wf-btn {{
    -webkit-app-region: no-drag;
    width: 22px;
    height: 22px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border: 1px solid transparent;
    border-radius: 5px;
    background: transparent;
    color: #9ca3af;
    cursor: pointer;
    font-size: 12px;
    line-height: 1;
    padding: 0;
  }}
  .wf-btn:hover {{
    background: rgba(255, 255, 255, 0.08);
    color: #f9fafb;
  }}
  .wf-btn.is-pinned {{
    color: #fbbf24;
    border-color: rgba(251, 191, 36, 0.35);
    background: rgba(251, 191, 36, 0.1);
  }}
  .wf-btn.wf-close:hover {{
    background: rgba(255, 42, 31, 0.24);
    color: #fecaca;
  }}
  /* sandbox="allow-scripts" omits allow-same-origin so the iframe runs in an
     opaque null origin and cannot read window.parent, cookies, or localStorage. */
  #widget-frame {{
    flex: 1;
    width: 100%;
    height: 100%;
    border: 0;
    background: #0b0d12;
  }}
</style>
</head>
<body>
  <div class="wf-shell">
    <header class="wf-bar" data-widget-id="{safe_id}">
      <span class="wf-dot" aria-hidden="true"></span>
      <span class="wf-title" title="{safe_title}">{safe_title}</span>
      <span class="wf-badge">{safe_type}</span>
      <button id="wf-pin-btn" type="button" class="{pin_class}" aria-pressed="{pin_pressed}" title="Toggle pin state">&#128204;</button>
      <button id="wf-close-btn" type="button" class="wf-btn wf-close" aria-label="Close widget" title="Close widget">&times;</button>
    </header>
    <iframe id="widget-frame" sandbox="allow-scripts" referrerpolicy="no-referrer" title="{safe_title}" srcdoc="{safe_srcdoc}"></iframe>
  </div>
  <script>
    (function() {{
      var pinBtn = document.getElementById('wf-pin-btn');
      var closeBtn = document.getElementById('wf-close-btn');
      var titleEl = document.querySelector('.wf-title');
      var badgeEl = document.querySelector('.wf-badge');
      var frameEl = document.getElementById('widget-frame');
      var pinned = {str(pinned).lower()};
      var pinToken = {json.dumps(pin_token)};

      function syncPin(next) {{
        pinned = !!next;
        if (pinBtn) {{
          pinBtn.classList.toggle('is-pinned', pinned);
          pinBtn.setAttribute('aria-pressed', String(pinned));
        }}
      }}

      if (pinBtn) {{
        pinBtn.addEventListener('click', function() {{
          var next = !pinned;
          syncPin(next);
          fetch('/api/widgets/{safe_id}/pin', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json', 'X-Widget-Token': pinToken }},
            body: JSON.stringify({{ is_pinned: next }})
          }}).catch(function() {{}});
        }});
      }}
      if (closeBtn) {{
        closeBtn.addEventListener('click', function() {{
          window.close();
        }});
      }}

      // Real-time SSE channel on the parent wrapper (the iframe stays offline & opaque).
      if (window.EventSource) {{
        var es = new EventSource('/api/widgets/{safe_id}/events');
        es.onmessage = function(evt) {{
          try {{
            var data = JSON.parse(evt.data);
            if (data.mode === 'deleted') {{
              es.close();
              window.close();
              return;
            }}
            var w = data.widget || {{}};
            if (typeof w.is_pinned !== 'undefined') syncPin(!!w.is_pinned);
            if (w.title && titleEl) {{
              titleEl.textContent = w.title;
              titleEl.title = w.title;
              document.title = w.title + ' — Nova Widget';
            }}
            if (w.widget_type && badgeEl) {{
              badgeEl.textContent = String(w.widget_type).toUpperCase();
            }}
            if (typeof data.html_content === 'string' && frameEl) {{
              frameEl.srcdoc = data.html_content;
            }}
          }} catch (e) {{}}
        }};
      }}
    }})();
  </script>
</body>
</html>"""


async def handle_widget_view(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import get_widget, is_valid_widget_id

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.Response(
            status=400, text="Invalid widget ID", content_type="text/plain"
        )
    widget = await asyncio.to_thread(get_widget, widget_id)
    if not widget:
        return web.Response(
            status=404, text="Widget not found", content_type="text/plain"
        )
    page = _render_widget_wrapper(widget)
    return web.Response(
        text=page,
        content_type="text/html",
        charset="utf-8",
        headers={
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'; frame-ancestors 'none';"
            ),
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        },
    )


async def handle_widgets_list(_request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import list_saved_widgets

    items = await asyncio.to_thread(list_saved_widgets, False)
    return web.json_response({"ok": True, "widgets": items})


async def handle_widget_delete(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import delete_widget, is_valid_widget_id

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.json_response(
            {"ok": False, "error": "Invalid widget ID"}, status=400
        )
    deleted = await asyncio.to_thread(delete_widget, widget_id)
    if not deleted:
        return web.json_response({"ok": False, "error": "Widget not found"}, status=404)
    await HUB.broadcast(
        {"type": "widget_update", "mode": "deleted", "widget_id": widget_id}
    )
    HUB.publish_widget_event(
        widget_id,
        {"type": "widget_update", "mode": "deleted", "widget_id": widget_id},
    )
    return web.json_response({"ok": True, "widget_id": widget_id})


async def handle_widget_forge(request: web.Request) -> web.Response:
    """Create a placeholder widget immediately, open its window, and hot-swap HTML live."""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import (
        complete_widget_generation,
        create_placeholder_widget,
    )

    try:
        body = await request.json()
    except Exception:
        body = {}
    prompt = str((body or {}).get("request") or "").strip()
    widget_type = str((body or {}).get("widget_type") or "auto").strip()
    launch = bool((body or {}).get("launch", True))
    if not prompt:
        return web.json_response(
            {"ok": False, "error": "request is required"}, status=400
        )
    try:
        placeholder = await asyncio.to_thread(
            create_placeholder_widget, prompt, widget_type, launch
        )
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

    wid = placeholder["widget_id"]
    meta = {
        k: v for k, v in placeholder.items() if k not in ("html_content", "launched")
    }
    meta["status"] = "forging"
    await HUB.broadcast(
        {
            "type": "widget_update",
            "mode": "created",
            "status": "forging",
            "widget": meta,
        }
    )

    async def _finish_generation() -> None:
        try:
            full = await asyncio.to_thread(
                complete_widget_generation, wid, prompt, widget_type
            )
            done_meta = {k: v for k, v in full.items() if k != "html_content"}
            done_meta["status"] = "ready"
            payload = {
                "type": "widget_update",
                "mode": "updated",
                "status": "ready",
                "widget": done_meta,
                "html_content": _inject_iframe_csp(str(full.get("html_content") or "")),
            }
            await HUB.broadcast(
                {
                    "type": "widget_update",
                    "mode": "updated",
                    "status": "ready",
                    "widget": done_meta,
                }
            )
            HUB.publish_widget_event(wid, payload)
        except Exception as exc:
            from Tools.widget_forge import get_widget

            err_full = await asyncio.to_thread(get_widget, wid)
            err_meta = (
                {k: v for k, v in err_full.items() if k != "html_content"}
                if err_full
                else dict(meta)
            )
            err_meta["status"] = "error"
            await HUB.broadcast(
                {
                    "type": "widget_update",
                    "mode": "updated",
                    "status": "error",
                    "error": str(exc),
                    "widget": err_meta,
                }
            )
            if err_full:
                HUB.publish_widget_event(
                    wid,
                    {
                        "type": "widget_update",
                        "mode": "updated",
                        "status": "error",
                        "widget": err_meta,
                        "html_content": _inject_iframe_csp(
                            str(err_full.get("html_content") or "")
                        ),
                    },
                )

    asyncio.create_task(_finish_generation())
    return web.json_response(
        {"ok": True, "widget": meta, "launched": bool(placeholder.get("launched"))},
        status=202,
    )


async def handle_widget_refine(request: web.Request) -> web.Response:
    """Refine an existing widget via LLM and push updated HTML live to open windows."""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import is_valid_widget_id, refine_widget_sync

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.json_response(
            {"ok": False, "error": "Invalid widget ID"}, status=400
        )
    try:
        body = await request.json()
    except Exception:
        body = {}
    instruction = str((body or {}).get("instruction") or "").strip()
    if not instruction:
        return web.json_response(
            {"ok": False, "error": "instruction is required"}, status=400
        )
    try:
        updated = await asyncio.to_thread(refine_widget_sync, widget_id, instruction)
    except KeyError:
        return web.json_response({"ok": False, "error": "Widget not found"}, status=404)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

    meta = {k: v for k, v in updated.items() if k != "html_content"}
    meta["status"] = "ready"
    await HUB.broadcast(
        {"type": "widget_update", "mode": "updated", "status": "ready", "widget": meta}
    )
    HUB.publish_widget_event(
        widget_id,
        {
            "type": "widget_update",
            "mode": "updated",
            "status": "ready",
            "widget": meta,
            "html_content": _inject_iframe_csp(str(updated.get("html_content") or "")),
        },
    )
    return web.json_response({"ok": True, "widget": meta})


async def handle_widget_events(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events stream pushing real-time hot-swaps, pin updates & closes."""
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import is_valid_widget_id

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.Response(
            status=400, text="Invalid widget ID", content_type="text/plain"
        )

    resp = web.StreamResponse(
        status=200,
        headers={
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
    await resp.prepare(request)

    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
    subs = HUB.widget_subscribers.setdefault(widget_id, set())
    subs.add(queue)
    try:
        await resp.write(b": connected\n\n")
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                raw = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                await resp.write(raw)
            except asyncio.TimeoutError:
                await resp.write(b": keepalive\n\n")
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        pass
    finally:
        subs.discard(queue)
        if not subs:
            HUB.widget_subscribers.pop(widget_id, None)
    return resp


async def handle_widget_launch(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import is_valid_widget_id, reopen_widget_window

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.json_response(
            {"ok": False, "error": "Invalid widget ID"}, status=400
        )
    try:
        res = await asyncio.to_thread(reopen_widget_window, widget_id)
    except KeyError:
        return web.json_response({"ok": False, "error": "Widget not found"}, status=404)
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)
    return web.json_response({"ok": True, "widget": res})


async def handle_widget_pin(request: web.Request) -> web.Response:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.widget_forge import is_valid_widget_id, set_widget_pinned

    widget_id = request.match_info.get("widget_id", "").strip()
    if not is_valid_widget_id(widget_id):
        return web.json_response(
            {"ok": False, "error": "Invalid widget ID"}, status=400
        )
    try:
        body = await request.json()
    except Exception:
        body = {}
    pinned = bool((body or {}).get("is_pinned", True))
    updated = await asyncio.to_thread(set_widget_pinned, widget_id, pinned)
    if not updated:
        return web.json_response({"ok": False, "error": "Widget not found"}, status=404)
    meta = {k: v for k, v in updated.items() if k != "html_content"}
    payload = {"type": "widget_update", "mode": "updated", "widget": meta}
    await HUB.broadcast(payload)
    HUB.publish_widget_event(widget_id, payload)
    return web.json_response({"ok": True, "widget": meta})


async def handle_ui_closing(_request: web.Request) -> web.Response:
    """Beacon called when the browser window/tab is closing."""
    HUB.closing_beacon_at = time.monotonic()
    embedded = os.environ.get("NOVA_EMBEDDED_DESKTOP", "").strip().lower() in ("1", "true", "yes")
    if embedded:
        # Embedded Tauri shell manages backend lifecycle; do not kill remote bridge on webview reload/hide.
        return web.json_response({"ok": True, "embedded": True})
    _tlog(
        "UI", "Browser close beacon received — waiting briefly for refresh vs exit..."
    )
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from Tools.remote_bridge import remote_bridge

        await remote_bridge.stop()
    except Exception:
        pass
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from prompts import _read_store
        from Tools.episodic_memory import episodic_memory

        turns = _read_store().get("turns", [])
        if isinstance(turns, list) and turns:
            asyncio.create_task(
                asyncio.to_thread(
                    episodic_memory.summarize_and_save_session,
                    list(turns),
                )
            )
    except Exception:
        pass
    return web.json_response({"ok": True})


async def handle_clientlog(request: web.Request) -> web.Response:
    import re as _re

    lvl = _re.sub(r"[\x00-\x1f\x7f]", "", (request.query.get("level") or "info")[:8])
    msg = _re.sub(
        r"\x1b\[[0-9;]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]",
        "",
        (request.query.get("msg") or "")[:2000],
    )
    _tlog(f"UI:{lvl.upper()}", msg, err=lvl.lower() in ("error", "warn"))
    return web.json_response({"ok": True})


async def handle_static(request: web.Request) -> web.Response:
    rel = request.match_info.get("tail", "").lstrip("/")
    if rel:
        base = os.path.realpath(DIST_DIR)
        cand = os.path.realpath(os.path.join(DIST_DIR, rel))
        try:
            in_dist = os.path.commonpath([base, cand]) == base
        except ValueError:
            in_dist = False
        if in_dist and os.path.isfile(cand):
            ctype, _ = mimetypes.guess_type(cand)
            return web.FileResponse(
                cand, headers={"Content-Type": ctype or "application/octet-stream"}
            )

    # SPA fallback for /, /ultron, /dashboard, /settings, etc.
    index_dist = os.path.join(DIST_DIR, "index.html")
    target_html = (
        index_dist if os.path.isfile(index_dist) else os.path.join(HERE, "index.html")
    )
    resp = web.FileResponse(
        target_html, headers={"Content-Type": "text/html; charset=utf-8"}
    )
    resp.set_cookie(
        _SESSION_COOKIE,
        _SESSION_TOKEN,
        httponly=True,
        samesite="Strict",
        path="/",
    )
    return resp


async def _telemetry_loop(app: web.Application) -> None:
    tick = 0
    quit_fired = False
    try:
        while True:
            now = time.monotonic()
            st = None
            if HUB.clients or tick % 30 == 0:
                st = await asyncio.to_thread(
                    read_stats, HUB.first_word_s, HUB.avg_response_s, HUB.model_latency_s
                )
            if HUB.clients and st is not None:
                await HUB.broadcast({"type": "stats", "data": st})

            # Auto-close terminal & app if browser UI closed (distinguishes quick reload from real window close)
            if (
                not quit_fired
                and callable(_AGENT_HOOKS.get("quit"))
                and len(HUB.clients) == 0
            ):
                beacon_closed = (
                    HUB.closing_beacon_at is not None
                    and (now - HUB.closing_beacon_at) >= 1.8
                )
                ws_closed = (
                    HUB.had_ws_client
                    and HUB.last_ws_disconnect_at is not None
                    and (now - HUB.last_ws_disconnect_at) >= 3.5
                )
                if beacon_closed or ws_closed:
                    quit_fired = True
                    _tlog(
                        "UI", "Browser UI closed — shutting down NovaVoiceAssistant..."
                    )
                    _AGENT_HOOKS["quit"]()

            if tick % 30 == 0:
                _print_status_dashboard(HUB, st)
            tick += 1
            await asyncio.sleep(1.0)
    except asyncio.CancelledError:
        pass


_GENAI_CLIENT_CACHE: dict[str, Any] = {"key": "", "client": None}


def _get_genai_client(api_key: str):
    if (
        _GENAI_CLIENT_CACHE["client"] is not None
        and _GENAI_CLIENT_CACHE["key"] == api_key
    ):
        return _GENAI_CLIENT_CACHE["client"]
    from google import genai

    client = genai.Client(api_key=api_key, http_options={"timeout": 25000})
    _GENAI_CLIENT_CACHE["key"] = api_key
    _GENAI_CLIENT_CACHE["client"] = client
    return client


async def _on_startup(app: web.Application) -> None:
    HUB.loop = asyncio.get_running_loop()
    app["telemetry_task"] = asyncio.create_task(_telemetry_loop(app))
    key = _clean_val("GOOGLE_API_KEY")
    if key:
        asyncio.get_running_loop().run_in_executor(None, lambda: _get_genai_client(key))
    # Start offline wake-word & clap engine lazily off the startup critical path
    if os.environ.get("NOVA_DISABLE_WAKE_HW", "").strip().lower() not in (
        "1",
        "true",
        "yes",
    ):
        def _boot_wake():
            if _SHUTTING_DOWN:
                return
            try:
                we = _ensure_wake_engine()
                if we is not None and not _SHUTTING_DOWN:
                    we.start()
            except Exception as exc:
                _tlog("WAKE", f"autostart skipped: {exc}", err=True)

        asyncio.get_running_loop().run_in_executor(None, _boot_wake)
    # Auto-start remote PC control bridge when configured
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from Tools.remote_bridge import remote_bridge

        if remote_bridge.is_configured():
            app["remote_start_task"] = asyncio.create_task(remote_bridge.start())
    except Exception as exc:
        _tlog("REMOTE", f"autostart skipped: {exc}", err=True)


async def _on_cleanup(app: web.Application) -> None:
    global _SHUTTING_DOWN
    _SHUTTING_DOWN = True
    t = app.get("telemetry_task")
    if t:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    if WAKE_ENGINE is not None:
        try:
            WAKE_ENGINE.stop()
        except Exception:
            pass
    try:
        if PROJECT_DIR not in sys.path:
            sys.path.insert(0, PROJECT_DIR)
        from Tools.local_rag_tool import stop_rag_watcher
        from Tools.remote_bridge import remote_bridge

        await remote_bridge.stop()
        stop_rag_watcher()
    except Exception:
        pass


def _is_allowed_origin(origin: str) -> bool:
    if not origin:
        return False
    low = origin.strip().lower()
    if low in (
        "tauri://localhost",
        "https://tauri.localhost",
        "http://tauri.localhost",
        "app://localhost",
    ):
        return True
    try:
        from urllib.parse import urlparse

        u = urlparse(low)
        return u.scheme in ("http", "https") and u.hostname in (
            "127.0.0.1",
            "localhost",
            "::1",
        )
    except Exception:
        return False


def _is_allowed_host(host_hdr: str) -> bool:
    if not host_hdr:
        return True
    h = host_hdr.strip().lower()
    if h == "[::1]" or h.startswith("[::1]:"):
        return True
    hostname = h.split(":", 1)[0]
    return hostname in ("127.0.0.1", "localhost")


@web.middleware
async def _cors_middleware(request: web.Request, handler):
    if not _is_allowed_host(request.headers.get("Host", "")):
        audit_security_event("BLOCKED_HOST", request.headers.get("Host", ""))
        return web.json_response({"ok": False, "error": "Host not allowed"}, status=403)

    origin = request.headers.get("Origin", "")
    if origin and not _is_allowed_origin(origin):
        audit_security_event(
            "BLOCKED_ORIGIN", f"{request.method} {request.path} origin={origin}"
        )
        return web.json_response(
            {"ok": False, "error": "Origin not allowed"}, status=403
        )

    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        route_key = (request.method, request.path)
        if route_key in _IPC_ONLY_ROUTES:
            if not _is_authorized(request, ipc_only=True):
                audit_security_event(
                    "IPC_AUTH_DENIED", f"{request.method} {request.path}"
                )
                return web.json_response(
                    {"ok": False, "error": "IPC authentication required"}, status=401
                )
        elif (
            (request.method == "GET" and request.path in _SESSION_PROTECTED_GETS)
            or (request.method == "POST" and request.path not in _PUBLIC_POSTS)
            or request.method == "DELETE"
        ):
            is_widget_pin = (
                request.method == "POST"
                and request.path.startswith("/api/widgets/")
                and request.path.endswith("/pin")
                and _check_widget_pin_token(
                    request,
                    request.path.split("/")[3]
                    if len(request.path.split("/")) == 5
                    else "",
                )
            )
            if not is_widget_pin and not _is_authorized(request, ipc_only=False):
                audit_security_event(
                    "SESSION_AUTH_DENIED", f"{request.method} {request.path}"
                )
                return web.json_response(
                    {"ok": False, "error": "Authentication required"}, status=401
                )
        resp = await handler(request)

    if origin and _is_allowed_origin(origin):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Credentials"] = "true"
        resp.headers["Vary"] = "Origin"
    resp.headers["Access-Control-Allow-Headers"] = (
        "Content-Type, X-Nova-Owner-Key, X-Owner-Key, X-Nova-IPC-Token, X-Widget-Token"
    )
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(self), microphone=(self)"
    if request.path.startswith(
        (
            "/health",
            "/token",
            "/config",
            "/env",
            "/stats",
            "/analyze-screen",
            "/voiceprint",
            "/agent",
            "/maps",
            "/shopping",
            "/diagnostics",
            "/wake",
            "/update",
            "/continuity",
            "/remote",
            "/rag",
            "/widget",
            "/api/widgets",
        )
    ):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


def build_app() -> web.Application:
    app = web.Application(
        client_max_size=32 * 1024 * 1024, middlewares=[_cors_middleware]
    )
    app.on_startup.append(_on_startup)
    app.on_cleanup.append(_on_cleanup)

    app.router.add_get("/ws", handle_ws)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/token", handle_token)
    app.router.add_get("/stats", handle_stats)
    app.router.add_get("/clientlog", handle_clientlog)
    app.router.add_post("/config", handle_config)
    app.router.add_post("/env/refresh", handle_env_refresh)
    app.router.add_post("/env/open-windows-settings", handle_open_windows_env)
    app.router.add_post("/agent/restart", handle_agent_restart)
    app.router.add_post("/analyze-screen", handle_analyze_screen)
    app.router.add_get("/voiceprint/status", handle_voiceprint_status)
    app.router.add_post("/voiceprint/enroll", handle_voiceprint_enroll)
    app.router.add_post("/voiceprint/reset", handle_voiceprint_reset)
    app.router.add_get("/friends/voices", handle_friends_voices_list)
    app.router.add_post("/friends/voices/upload", handle_friends_voices_upload)
    app.router.add_post("/friends/voices/rebuild", handle_friends_voices_rebuild)
    app.router.add_post("/friends/voices/remove", handle_friends_voices_remove)
    app.router.add_get("/diagnostics/export", handle_diagnostics_export)
    app.router.add_get("/diagnostics/logs", handle_diagnostics_logs)
    app.router.add_get("/diagnostics/files", handle_diagnostics_files)
    app.router.add_post("/diagnostics/rotate", handle_diagnostics_rotate)
    app.router.add_get("/wake/state", handle_wake_state)
    app.router.add_post("/wake/config", handle_wake_config)
    app.router.add_post("/wake/handoff", handle_wake_handoff)
    app.router.add_post("/wake/test", handle_wake_test)
    app.router.add_get("/wake/history", handle_wake_history)
    app.router.add_post("/wake/history/clear", handle_wake_history_clear)
    app.router.add_get("/update/check", handle_update_check)
    app.router.add_post("/agent/event", handle_agent_event)
    app.router.add_get("/maps/config", handle_maps_config)
    app.router.add_get("/maps/streetview", handle_maps_streetview)
    app.router.add_get("/shopping/state", handle_shopping_state)
    app.router.add_post("/shopping/search", handle_shopping_search)
    app.router.add_post("/shopping/cart/add", handle_shopping_cart_add)
    app.router.add_post("/shopping/watches/add", handle_shopping_watch_add)
    app.router.add_post("/shopping/watches/delete", handle_shopping_watch_delete)
    app.router.add_get("/shopping/orders/check", handle_shopping_orders)
    app.router.add_get("/safety/state", handle_safety_state)
    app.router.add_get("/continuity/state", handle_continuity_state)
    app.router.add_post("/continuity/start", handle_continuity_start)
    app.router.add_post("/continuity/stop", handle_continuity_stop)
    app.router.add_post("/continuity/pin", handle_continuity_pin)
    app.router.add_post("/continuity/revoke", handle_continuity_revoke)
    app.router.add_get("/safety/decision", handle_safety_decision_get)
    app.router.add_post("/safety/decision", handle_safety_decision)
    app.router.add_get("/remote/state", handle_remote_state)
    app.router.add_post("/remote/toggle", handle_remote_toggle)
    app.router.add_get("/remote/audit", handle_remote_audit)
    app.router.add_get("/remote/whatsapp/webhook", handle_whatsapp_webhook_get)
    app.router.add_post("/remote/whatsapp/webhook", handle_whatsapp_webhook_post)
    app.router.add_get("/rag/state", handle_rag_state)
    app.router.add_post("/rag/folders/add", handle_rag_folder_add)
    app.router.add_post("/rag/folders/remove", handle_rag_folder_remove)
    app.router.add_post("/rag/reindex", handle_rag_reindex)
    app.router.add_post("/rag/search", handle_rag_search)
    app.router.add_post("/rag/open", handle_rag_open)
    app.router.add_get("/widget/{widget_id}", handle_widget_view)
    app.router.add_get("/api/widgets", handle_widgets_list)
    app.router.add_post("/api/widgets", handle_widget_forge)
    app.router.add_get("/api/widgets/{widget_id}/events", handle_widget_events)
    app.router.add_post("/api/widgets/{widget_id}/refine", handle_widget_refine)
    app.router.add_delete("/api/widgets/{widget_id}", handle_widget_delete)
    app.router.add_post("/api/widgets/{widget_id}/launch", handle_widget_launch)
    app.router.add_post("/api/widgets/{widget_id}/pin", handle_widget_pin)
    app.router.add_post("/ui/closing", handle_ui_closing)
    app.router.add_get("/", handle_static)
    app.router.add_get("/{tail:.*}", handle_static)
    return app


def run_in_thread(host: str = HOST, port: int = PORT) -> threading.Thread:
    def _runner():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        app = build_app()
        runner = web.AppRunner(app, access_log=None)
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, host, port)
        loop.run_until_complete(site.start())
        loop.run_forever()

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    return t


def main():
    lk_url = _clean_val("LIVEKIT_URL")
    lk_key = _clean_val("LIVEKIT_API_KEY")
    ok = bool(lk_url and lk_key)

    line = "=" * 60
    print(line)
    print("  NOVA VOICE ASSISTANT  —  Built by Sachin (Desktop Bridge)")
    print(line)
    if ok:
        print(f"  LiveKit URL : {lk_url}")
        print(f"  LiveKit key : {'configured' if lk_key else 'missing'}")
    elif _clean_val("LIVEKIT_TOKEN_ENDPOINT"):
        print("  LiveKit     : Remote token endpoint configured")
    else:
        print("  LiveKit config not yet set — configure via UI Settings or .env")
    ui = f"http://{'localhost' if HOST in ('127.0.0.1', '0.0.0.0') else HOST}:{PORT}/ultron"
    print(f"  Bridge URL  : {ui}  (desktop shell only — no external browser launched)")
    print(line)

    web.run_app(build_app(), host=HOST, port=PORT, print=None)


if __name__ == "__main__":
    main()
