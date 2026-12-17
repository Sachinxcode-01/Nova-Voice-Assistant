#!/usr/bin/env python3
# =============================================================================
#  Nova UI · token & desktop bridge server
# -----------------------------------------------------------------------------
#  Serves the Nova desktop UI, vendor bundles, LiveKit tokens, host telemetry,
#  in-app configuration persistence, and one-click screen analysis.
# =============================================================================

import asyncio
import base64
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = getattr(sys, "_MEIPASS", os.path.dirname(HERE)) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
PORT = int(os.environ.get("PORT", "8787"))
HOST = os.environ.get("HOST", "127.0.0.1")
TOKEN_TTL = int(os.environ.get("TOKEN_TTL", str(6 * 3600)))

_PLACEHOLDER_MARKERS = (
    "your-project",
    "your-livekit-api-secret",
    "xxxxxxxx",
    "changeme",
    "placeholder",
)

# Optional callbacks injected by nova_launcher.py
_AGENT_HOOKS = {
    "status": None,
    "restart": None,
}


def set_agent_hooks(status_fn=None, restart_fn=None):
    _AGENT_HOOKS["status"] = status_fn
    _AGENT_HOOKS["restart"] = restart_fn


def _is_placeholder(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    return any(marker in v for marker in _PLACEHOLDER_MARKERS)


def _clean_val(key: str) -> str:
    val = os.environ.get(key, "")
    return "" if _is_placeholder(val) else val.strip()


def get_user_env_path() -> str:
    if getattr(sys, "frozen", False):
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "NovaAssistant")
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, ".env")
    return os.path.join(PROJECT_DIR, ".env")


def load_env():
    """Load .env files into os.environ (without overwriting real env vars)."""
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
                    if key and not _is_placeholder(val) and _is_placeholder(os.environ.get(key, "")):
                        os.environ[key] = val
        except OSError:
            pass


def save_user_env(updates: dict) -> str:
    """Persist updated configuration keys to the user's writable .env file."""
    env_path = get_user_env_path()
    os.makedirs(os.path.dirname(env_path), exist_ok=True)

    existing_lines = []
    if os.path.isfile(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as fh:
                existing_lines = fh.read().splitlines()
        except OSError:
            existing_lines = []

    pending = {str(k).strip(): str(v).strip() for k, v in updates.items() if k}
    new_lines = []
    written = set()

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _, _ = stripped.partition("=")
            k = k.strip()
            if k in pending:
                val = pending[k]
                if "\n" not in val and "\r" not in val:
                    new_lines.append(f"{k}={val}")
                    os.environ[k] = val
                written.add(k)
                continue
        new_lines.append(line)

    for k, val in pending.items():
        if k not in written and "\n" not in val and "\r" not in val:
            new_lines.append(f"{k}={val}")
            os.environ[k] = val

    with open(env_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(new_lines) + "\n")

    return env_path


load_env()


# ---------------------------------------------------------------------------
# LiveKit JWT generation (stdlib only)
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_token(identity: str, room: str, name: str = None) -> str:
    lk_key = _clean_val("LIVEKIT_API_KEY")
    lk_secret = _clean_val("LIVEKIT_API_SECRET")
    if not lk_key or not lk_secret:
        raise RuntimeError("LIVEKIT_API_KEY / LIVEKIT_API_SECRET missing from .env")

    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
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
_GPU_CACHE = {"t": 0.0, "data": None}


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
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            out = subprocess.run(
                [
                    exe,
                    "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,name",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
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


def _cpu_temp(ps):
    try:
        fn = getattr(ps, "sensors_temperatures", None)
        if not fn:
            return None
        temps = fn() or {}
        for key in ("coretemp", "k10temp", "cpu_thermal", "acpitz"):
            if key in temps and temps[key]:
                return round(temps[key][0].current, 1)
        for _k, arr in temps.items():
            if arr:
                return round(arr[0].current, 1)
    except Exception:
        pass
    return None


def read_stats():
    ps = _get_psutil()
    stats = {
        "ts": int(time.time() * 1000),
        "psutil": bool(ps),
        "cpu": None,
        "cpu_cores": None,
        "cpu_freq_mhz": None,
        "cpu_freq_max_mhz": None,
        "cpu_count": None,
        "ram_pct": None,
        "ram_used": None,
        "ram_total": None,
        "cpu_temp": None,
        "uptime_s": None,
        "procs": None,
        "gpu": None,
    }
    if ps:
        try:
            stats["cpu"] = round(ps.cpu_percent(interval=None), 1)
        except Exception:
            pass
        try:
            stats["cpu_cores"] = [round(x, 1) for x in ps.cpu_percent(interval=None, percpu=True)]
        except Exception:
            pass
        try:
            stats["cpu_count"] = ps.cpu_count(logical=True)
        except Exception:
            pass
        try:
            f = ps.cpu_freq()
            if f:
                stats["cpu_freq_mhz"] = round(f.current, 0) if f.current else None
                stats["cpu_freq_max_mhz"] = round(f.max, 0) if f.max else None
        except Exception:
            pass
        try:
            vm = ps.virtual_memory()
            stats["ram_pct"] = round(vm.percent, 1)
            stats["ram_used"] = int(vm.used)
            stats["ram_total"] = int(vm.total)
        except Exception:
            pass
        try:
            stats["procs"] = len(ps.pids())
        except Exception:
            pass
        try:
            stats["uptime_s"] = int(time.time() - ps.boot_time())
        except Exception:
            pass
        stats["cpu_temp"] = _cpu_temp(ps)
    stats["gpu"] = _gpu_stats()
    return stats


def _run_screen_analysis(query: str) -> dict:
    if PROJECT_DIR not in sys.path:
        sys.path.insert(0, PROJECT_DIR)
    from Tools.screen_analyzer import _analyzer

    return asyncio.run(_analyzer.analyze_detailed(query=query, show_ui=False))


def _health_payload() -> dict:
    lk_url = _clean_val("LIVEKIT_URL")
    lk_key = _clean_val("LIVEKIT_API_KEY")
    lk_secret = _clean_val("LIVEKIT_API_SECRET")
    has_google = bool(_clean_val("GOOGLE_API_KEY"))
    has_groq = bool(_clean_val("GROQ_API_KEY"))

    agent_info = {"running": None, "status": "standalone", "error": None}
    if callable(_AGENT_HOOKS.get("status")):
        try:
            agent_info = _AGENT_HOOKS["status"]() or agent_info
        except Exception:
            pass

    return {
        "ok": bool(lk_url and lk_key and lk_secret and has_google),
        "hasLiveKit": bool(lk_url and lk_key and lk_secret),
        "url": lk_url,
        "hasKey": bool(lk_key),
        "hasSecret": bool(lk_secret),
        "hasGoogleKey": has_google,
        "hasGroqKey": has_groq,
        "agentRunning": agent_info.get("running"),
        "agentStatus": agent_info.get("status"),
        "agentError": agent_info.get("error"),
        "envPath": get_user_env_path(),
        "config": {
            "userName": os.environ.get("USER_NAME", ""),
            "language": os.environ.get("LAN", "English and Hindi"),
            "voice": os.environ.get("NOVA_VOICE", "Charon"),
            "visionProvider": os.environ.get("SCREEN_VISION_PROVIDER", "auto"),
            "screenUi": os.environ.get("NOVA_SCREEN_UI", "0"),
            "notifications": os.environ.get("NOVA_NOTIFICATIONS", "1"),
        },
    }


# ---------------------------------------------------------------------------
# HTTP Handler
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "NovaDesktopBridge/2.0"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 262144:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _file(self, path, ctype):
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            self.send_error(404, "Not found")
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path

        if route in ("/", "/index.html"):
            return self._file(os.path.join(HERE, "index.html"), "text/html; charset=utf-8")

        if route == "/vendor/three.min.js":
            return self._file(os.path.join(HERE, "vendor", "three.min.js"), "application/javascript; charset=utf-8")

        if route == "/vendor/livekit-client.umd.min.js":
            return self._file(
                os.path.join(HERE, "vendor", "livekit-client.umd.min.js"),
                "application/javascript; charset=utf-8",
            )

        if route == "/health":
            return self._json(_health_payload())

        if route == "/token":
            q = parse_qs(parsed.query)
            room = (q.get("room", ["nova-room"])[0] or "nova-room").strip()
            identity = (q.get("identity", ["operator"])[0] or "operator").strip()
            lk_url = _clean_val("LIVEKIT_URL")
            if not lk_url:
                return self._json({"error": "LIVEKIT_URL missing from configuration"}, 500)
            try:
                token = make_token(identity, room)
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
            return self._json({"token": token, "url": lk_url, "room": room, "identity": identity})

        if route == "/stats":
            try:
                return self._json(read_stats())
            except Exception as exc:
                return self._json({"error": str(exc), "psutil": False})

        if route == "/clientlog":
            q = parse_qs(parsed.query)
            lvl = (q.get("level", ["info"])[0] or "info")[:8]
            msg = (q.get("msg", [""])[0] or "")[:2000]
            sys.stderr.write(f"  [ui:{lvl}] {msg}\n")
            return self._json({"ok": True})

        self.send_error(404, "Not found")

    def do_POST(self):
        parsed = urlparse(self.path)
        route = parsed.path

        if route == "/config":
            body = self._read_json_body()
            allowed = {
                "GOOGLE_API_KEY",
                "GROQ_API_KEY",
                "LIVEKIT_URL",
                "LIVEKIT_API_KEY",
                "LIVEKIT_API_SECRET",
                "USER_NAME",
                "LAN",
                "NOVA_VOICE",
                "SCREEN_VISION_PROVIDER",
                "NOVA_SCREEN_UI",
                "NOVA_NOTIFICATIONS",
            }
            updates = {}
            secret_keys = {"GOOGLE_API_KEY", "GROQ_API_KEY", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"}
            for k in allowed:
                if k in body and body[k] is not None:
                    val = str(body[k]).strip()
                    if k in secret_keys and (not val or val == "••••••"):
                        continue
                    updates[k] = val

            if not updates:
                return self._json({"ok": False, "error": "No valid settings supplied"}, 400)

            env_path = save_user_env(updates)
            restarted = False
            if callable(_AGENT_HOOKS.get("restart")):
                try:
                    _AGENT_HOOKS["restart"]()
                    restarted = True
                except Exception as exc:
                    return self._json({"ok": False, "error": f"Saved, but restart failed: {exc}"}, 500)

            payload = _health_payload()
            payload["savedTo"] = env_path
            payload["restarted"] = restarted
            return self._json(payload)

        if route == "/agent/restart":
            if callable(_AGENT_HOOKS.get("restart")):
                try:
                    _AGENT_HOOKS["restart"]()
                    return self._json({"ok": True, "restarted": True})
                except Exception as exc:
                    return self._json({"ok": False, "error": str(exc)}, 500)
            return self._json({"ok": False, "error": "Agent lifecycle is managed externally in dev mode"}, 400)

        if route == "/analyze-screen":
            body = self._read_json_body()
            query = str(body.get("query") or "What is currently visible on my screen? Summarize key details and any errors.").strip()
            try:
                res = _run_screen_analysis(query)
                return self._json(res, 200 if res.get("ok") else 500)
            except Exception as exc:
                return self._json({"ok": False, "error": str(exc), "analysis": f"Screen analysis error: {exc}"}, 500)

        self.send_error(404, "Not found")

    def log_message(self, fmt, *args):
        sys.stderr.write(f"  {fmt % args}\n")


def main():
    lk_url = _clean_val("LIVEKIT_URL")
    lk_key = _clean_val("LIVEKIT_API_KEY")
    lk_secret = _clean_val("LIVEKIT_API_SECRET")
    ok = bool(lk_url and lk_key and lk_secret)

    line = "=" * 60
    print(line)
    print("  NOVA · VADRYK  —  UI + desktop bridge server")
    print(line)
    if ok:
        print(f"  LiveKit URL : {lk_url}")
        print(f"  API key     : {lk_key[:6]}…")
    else:
        print("  LiveKit config not yet set — configure via UI Setup or .env")
    ui = f"http://{'localhost' if HOST in ('127.0.0.1', '0.0.0.0') else HOST}:{PORT}"
    print(line)
    print(f"  Open the UI:  {ui}")
    print("  Ctrl+C to stop.")
    print(line)

    if os.environ.get("NO_BROWSER", "") not in ("1", "true", "yes"):
        threading.Timer(0.8, lambda: webbrowser.open(ui)).start()

    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
        httpd.server_close()


if __name__ == "__main__":
    main()
