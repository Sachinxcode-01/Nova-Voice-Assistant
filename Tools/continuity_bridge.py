"""Local LAN Cross-Device Continuity Bridge for Nova.

Provides a token-paired, offline-friendly phone/tablet web companion over LAN:
- Clipboard sync (strictly skips/redacts secrets, OTPs, keys, cards via nova_store)
- URL, text & file handoff (bidirectional, base64 upload cap, sanitized filenames, screenshot w/ Privacy Shield)
- Remote PC control (volume, brightness, media keys, lock/power w/ confirm, routines, emergency abort)
- Live status & notification mirroring (battery, CPU/RAM, active window, IDE error watcher, Windows toasts)
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import ctypes
import hashlib
import hmac
import io
import ipaddress
import json
import logging
import mimetypes
import os
import platform
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from datetime import datetime, timedelta, timezone
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil
from livekit.agents import function_tool

from Tools.nova_store import connect, get_data_dir, kv_get, kv_set, log_action, looks_secret, redact
from Tools.power_tools import _query_clipboard_history, error_watcher, save_clipboard_entry

logger = logging.getLogger("nova.continuity")

_LOCK = threading.Lock()
_TOKEN_KV_KEY = "continuity_token_v1"
_DEVICES_KV_KEY = "continuity_devices_v1"
_RUNTIME_KV_KEY = "continuity_runtime_v1"
_UI_HTML_PATH = Path(__file__).with_name("continuity_ui.html")
_COOKIE_NAME = "nova_continuity"
_MAX_BODY_BYTES = 22 * 1024 * 1024  # ~15 MB file after base64 overhead
_MAX_FILE_BYTES = 15 * 1024 * 1024
_PIN_TTL_S = 300.0
_PIN_MAX_ATTEMPTS = 5
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_ALLOWED_MEDIA_KEYS = {
    "playpause": "playpause",
    "next": "nexttrack",
    "prev": "prevtrack",
    "mute": "volumemute",
    "volup": "volumeup",
    "voldown": "volumedown",
}
_DESTRUCTIVE_POWER = {"sleep", "hibernate", "restart", "shutdown"}


class _EventBus:
    """Thread-safe sequence broadcaster for SSE push updates."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self.seq = 0
        self.topic = "init"
        self.closed = False

    def reset(self) -> None:
        with self._cond:
            self.closed = False

    def bump(self, topic: str) -> int:
        with self._cond:
            self.seq += 1
            self.topic = topic
            self._cond.notify_all()
            return self.seq

    def close(self) -> None:
        with self._cond:
            self.closed = True
            self._cond.notify_all()

    def wait_next(self, last_seq: int, timeout_s: float = 15.0) -> Tuple[int, str, bool]:
        with self._cond:
            if self.seq == last_seq and not self.closed:
                self._cond.wait(timeout=timeout_s)
            return self.seq, self.topic, self.closed


_EVENTS = _EventBus()


def _load_companion_html() -> str:
    """Load the offline mobile companion UI HTML from disk."""
    try:
        return _UI_HTML_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        logger.error("Could not load %s: %s", _UI_HTML_PATH, exc)
        return "<!DOCTYPE html><title>Nova Continuity</title><body><p>Missing continuity_ui.html</p></body>"


def _write_runtime_state(*, url: str, port: int, use_tls: bool, pin: str, pin_expires: float) -> None:
    payload = {
        "pid": os.getpid(),
        "url": url,
        "port": int(port),
        "tls": bool(use_tls),
        "pin": pin,
        "pin_expires": float(pin_expires),
        "updated_at": time.time(),
    }
    try:
        kv_set(_RUNTIME_KV_KEY, json.dumps(payload))
    except Exception as exc:
        logger.debug("Could not persist continuity runtime state: %s", exc)


def _clear_runtime_state(only_if_owner: bool = True) -> None:
    try:
        if only_if_owner:
            raw = kv_get(_RUNTIME_KV_KEY, "") or ""
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict) and int(data.get("pid") or 0) not in (0, os.getpid()):
                    return
        kv_set(_RUNTIME_KV_KEY, "")
    except Exception as exc:
        logger.debug("Could not clear continuity runtime state: %s", exc)


def _load_remote_runtime() -> Optional[Dict[str, Any]]:
    """Return runtime metadata if another live process currently runs the continuity bridge."""
    raw = kv_get(_RUNTIME_KV_KEY, "") or ""
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    pid = int(data.get("pid") or 0)
    if pid <= 0 or pid == os.getpid():
        return None
    try:
        if not psutil.pid_exists(pid):
            _clear_runtime_state(only_if_owner=False)
            return None
    except Exception:
        return None
    pin = str(data.get("pin") or "")
    if pin and time.time() >= float(data.get("pin_expires") or 0.0):
        pin = ""
    return {
        "pid": pid,
        "url": str(data.get("url") or ""),
        "port": int(data.get("port") or 8790),
        "tls": bool(data.get("tls")),
        "pin": pin,
    }


def _hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _public_device(dev: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(dev.get("id", "")),
        "name": str(dev.get("name", "Phone")),
        "paired_at": dev.get("paired_at"),
        "last_seen": dev.get("last_seen"),
    }


def _ensure_tls_cert(lan_ip: str) -> Tuple[Path, Path]:
    """Create or reuse a local self-signed EC cert covering localhost and lan_ip."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
    except ImportError as exc:
        raise RuntimeError("TLS requires the 'cryptography' package.") from exc

    cert_dir = Path(os.getenv("NOVA_CONTINUITY_TLS_DIR", "").strip() or (get_data_dir() / "continuity_tls"))
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "cert.pem"
    key_path = cert_dir / "key.pem"

    want_ips = {"127.0.0.1"}
    if lan_ip:
        want_ips.add(lan_ip)

    if cert_path.is_file() and key_path.is_file():
        try:
            existing = x509.load_pem_x509_certificate(cert_path.read_bytes())
            exp = getattr(existing, "not_valid_after_utc", None) or existing.not_valid_after.replace(tzinfo=timezone.utc)
            san = existing.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if exp > datetime.now(timezone.utc) + timedelta(days=7) and want_ips.issubset(have_ips):
                return cert_path, key_path
        except Exception:
            pass

    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Nova Continuity LAN")])
    sans: List[x509.GeneralName] = [x509.DNSName("localhost")]
    for raw_ip in sorted(want_ips):
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(raw_ip)))
        except ValueError:
            pass

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


_PWA_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 192">'
    '<rect width="192" height="192" rx="40" fill="#0f1117"/>'
    '<circle cx="96" cy="96" r="56" fill="none" stroke="#7c8cff" stroke-width="14"/>'
    '<circle cx="96" cy="96" r="18" fill="#34d399"/></svg>'
)

_PWA_MANIFEST = json.dumps(
    {
        "name": "Nova Continuity",
        "short_name": "Nova",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f1117",
        "theme_color": "#0f1117",
        "icons": [{"src": "/icon.svg", "sizes": "192x192", "type": "image/svg+xml", "purpose": "any"}],
    }
)


# =============================================================================
# STORAGE & PAIRING HELPERS
# =============================================================================


def _files_dir() -> Path:
    override = os.getenv("NOVA_CONTINUITY_FILES_DIR", "").strip()
    d = Path(override) if override else get_data_dir() / "continuity_files"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ensure_tables() -> None:
    with connect() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS continuity_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                direction TEXT NOT NULL,
                kind TEXT NOT NULL,
                content TEXT NOT NULL,
                file_path TEXT DEFAULT '',
                mime TEXT DEFAULT '',
                size INTEGER DEFAULT 0,
                source_device TEXT DEFAULT '',
                ts REAL NOT NULL
            )
            """
        )


def _sanitize_filename(name: str) -> str:
    base = Path((name or "file.bin").replace("\\", "/")).name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip(" ._")
    if not cleaned:
        cleaned = "file.bin"
    return cleaned[:120]


def _is_safe_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit((url or "").strip())
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _detect_lan_ip() -> str:
    override = os.getenv("NOVA_CONTINUITY_ADVERTISE_IP", "").strip()
    if override:
        return override
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Never sends traffic; resolves primary outbound LAN interface offline.
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    finally:
        sock.close()
    return "127.0.0.1"


def _get_or_create_token(rotate: bool = False) -> str:
    with _LOCK:
        if not rotate:
            existing = kv_get(_TOKEN_KV_KEY, "")
            if existing and len(existing) >= 24:
                return existing
        token = secrets.token_urlsafe(24)
        kv_set(_TOKEN_KV_KEY, token)
        if rotate:
            kv_set(_DEVICES_KV_KEY, "[]")
        return token


def _load_devices(include_hashes: bool = False) -> List[Dict[str, Any]]:
    raw = kv_get(_DEVICES_KV_KEY, "[]") or "[]"
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            return []
        return data if include_hashes else [_public_device(d) for d in data if isinstance(d, dict)]
    except Exception:
        return []


def _issue_device_token(name: str) -> Tuple[str, Dict[str, Any]]:
    clean_name = redact((name or "Phone").strip())[:48] or "Phone"
    raw_token = secrets.token_urlsafe(24)
    tok_hash = _hash_token(raw_token)
    with _LOCK:
        devices = _load_devices(include_hashes=True)
        now = time.time()
        dev: Optional[Dict[str, Any]] = None
        for existing in devices:
            if existing.get("name") == clean_name:
                existing["token_hash"] = tok_hash
                existing["last_seen"] = now
                dev = existing
                break
        if dev is None:
            dev = {
                "id": uuid.uuid4().hex[:8],
                "name": clean_name,
                "token_hash": tok_hash,
                "paired_at": now,
                "last_seen": now,
            }
            devices.append(dev)
            devices = devices[-20:]
        kv_set(_DEVICES_KV_KEY, json.dumps(devices))
        pub = _public_device(dev)
    _EVENTS.bump("devices")
    return raw_token, pub


def _authenticate_token(supplied: str) -> Optional[Dict[str, Any]]:
    if not supplied:
        return None
    master = _get_or_create_token()
    if hmac.compare_digest(supplied, master):
        return {"id": "master", "name": "Master"}
    supplied_hash = _hash_token(supplied)
    for dev in _load_devices(include_hashes=True):
        expected_hash = str(dev.get("token_hash") or "")
        if expected_hash and hmac.compare_digest(supplied_hash, expected_hash):
            return _public_device(dev)
    return None


def revoke_device(device_id_or_name: str = "", revoke_all: bool = False) -> Dict[str, Any]:
    """Revoke one paired device token by id/name, or revoke all devices + rotate master token."""
    target = (device_id_or_name or "").strip().lower()
    if revoke_all:
        _get_or_create_token(rotate=True)
        _EVENTS.bump("devices")
        return {"ok": True, "revoked_all": True, "remaining": 0}
    if not target:
        return {"ok": False, "error": "Device id or name is required."}
    with _LOCK:
        devices = _load_devices(include_hashes=True)
        kept = [
            d
            for d in devices
            if str(d.get("id") or "").lower() != target and str(d.get("name") or "").lower() != target
        ]
        removed = len(devices) - len(kept)
        if removed:
            kv_set(_DEVICES_KV_KEY, json.dumps(kept))
    if not removed:
        return {"ok": False, "error": f"No paired device matching '{device_id_or_name}'."}
    _EVENTS.bump("devices")
    return {"ok": True, "removed": removed, "remaining": len(kept)}


def _save_handoff_item(
    direction: str,
    kind: str,
    content: str,
    *,
    file_path: str = "",
    mime: str = "",
    size: int = 0,
    source_device: str = "",
    max_items: int = 100,
) -> Dict[str, Any]:
    _ensure_tables()
    ts = time.time()
    safe_content = redact(content)[:4000] if kind != "file" else _sanitize_filename(content)
    safe_device = redact(source_device)[:48]
    with _LOCK, connect() as con:
        cur = con.execute(
            """
            INSERT INTO continuity_items
                (direction, kind, content, file_path, mime, size, source_device, ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (direction, kind, safe_content, file_path, mime, int(size), safe_device, ts),
        )
        item_id = int(cur.lastrowid or 0)
        con.execute(
            "DELETE FROM continuity_items WHERE id NOT IN "
            "(SELECT id FROM continuity_items ORDER BY id DESC LIMIT ?)",
            (max_items,),
        )
    _EVENTS.bump("handoff")
    return {
        "id": item_id,
        "direction": direction,
        "kind": kind,
        "content": safe_content,
        "mime": mime,
        "size": int(size),
        "source_device": safe_device,
        "ts": ts,
        "download_url": f"/api/handoff/file/{item_id}" if kind == "file" else None,
    }


def _list_handoff_items(direction: str = "", limit: int = 30) -> List[Dict[str, Any]]:
    _ensure_tables()
    capped = max(1, min(int(limit or 30), 100))
    with _LOCK, connect() as con:
        if direction in ("phone_to_pc", "pc_to_phone"):
            rows = con.execute(
                """
                SELECT id, direction, kind, content, mime, size, source_device, ts
                FROM continuity_items WHERE direction = ? ORDER BY id DESC LIMIT ?
                """,
                (direction, capped),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT id, direction, kind, content, mime, size, source_device, ts
                FROM continuity_items ORDER BY id DESC LIMIT ?
                """,
                (capped,),
            ).fetchall()
    return [
        {
            "id": r[0],
            "direction": r[1],
            "kind": r[2],
            "content": r[3],
            "mime": r[4],
            "size": r[5],
            "source_device": r[6],
            "ts": r[7],
            "download_url": f"/api/handoff/file/{r[0]}" if r[2] == "file" else None,
        }
        for r in rows
    ]


def _get_handoff_file_row(item_id: int) -> Optional[Tuple[str, str, str]]:
    _ensure_tables()
    with _LOCK, connect() as con:
        row = con.execute(
            "SELECT content, file_path, mime FROM continuity_items WHERE id = ? AND kind = 'file'",
            (int(item_id),),
        ).fetchone()
    if not row or not row[1]:
        return None
    base = _files_dir().resolve()
    target = Path(row[1]).resolve()
    try:
        if not target.is_relative_to(base) or not target.is_file():
            return None
    except Exception:
        return None
    return str(row[0]), str(target), str(row[2] or "application/octet-stream")


def _store_file_bytes(filename: str, data: bytes, mime: str = "") -> Tuple[str, str, str, int]:
    if len(data) > _MAX_FILE_BYTES:
        raise ValueError(f"File exceeds {_MAX_FILE_BYTES // (1024 * 1024)} MB limit.")
    safe_name = _sanitize_filename(filename)
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    dest = _files_dir() / stored_name
    dest.write_bytes(data)
    guessed = mime.strip() or (mimetypes.guess_type(safe_name)[0] or "application/octet-stream")
    return safe_name, str(dest), guessed, len(data)


def _maybe_auto_sketch_upload(
    safe_name: str,
    dest: str,
    resolved_mime: str,
    source_device: str,
    style: str = "pencil",
) -> Optional[Dict[str, Any]]:
    """Convert uploaded images into a downloadable human-style sketch handoff item."""
    try:
        from Tools.photo_to_sketch import SUPPORTED_IMAGE_EXTS, convert_photo_to_sketch

        src = Path(dest)
        is_image = (resolved_mime or "").lower().startswith("image/") or (
            src.suffix.lower() in SUPPORTED_IMAGE_EXTS
        )
        if not is_image or src.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            return None
        chosen = (style or "pencil").strip().lower()
        sketch_label = f"{Path(safe_name).stem}_{chosen}_sketch.png"
        sketch_dest = _files_dir() / f"{uuid.uuid4().hex[:12]}_{_sanitize_filename(sketch_label)}"
        out = convert_photo_to_sketch(src, output_path=sketch_dest, style=chosen)
        size = out.stat().st_size
        sketch_item = _save_handoff_item(
            "pc_to_phone",
            "file",
            sketch_label,
            file_path=str(out),
            mime="image/png",
            size=size,
            source_device=source_device or "pc",
        )
        log_action("continuity", "auto_sketch", {"style": chosen, "size": size}, sketch_label)
        return sketch_item
    except Exception as exc:
        logger.warning("Auto-sketch skipped for %s: %s", safe_name, exc)
        return None


# =============================================================================
# PC TELEMETRY, CAPTURE & CONTROL HELPERS
# =============================================================================


def _get_active_window_title() -> str:
    try:
        import pygetwindow as gw

        win = gw.getActiveWindow()
        title = str(getattr(win, "title", "") or "").strip()
        return redact(title)[:160]
    except Exception:
        return ""


def _capture_screenshot_for_phone(source_device: str = "phone") -> Dict[str, Any]:
    from Tools.screen_analyzer import is_sensitive_screen

    title = _get_active_window_title()
    reason = is_sensitive_screen(title)
    if reason:
        return {
            "ok": False,
            "privacy_blocked": True,
            "error": f"Privacy Shield blocked screenshot ({reason}).",
        }

    jpg_bytes: bytes = b""
    try:
        import mss
        from PIL import Image

        with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            img.thumbnail((1600, 1600))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82)
            jpg_bytes = buf.getvalue()
    except Exception:
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab()
            img.thumbnail((1600, 1600))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=82)
            jpg_bytes = buf.getvalue()
        except Exception as exc:
            return {"ok": False, "error": f"Screenshot failed: {exc}"}

    fname = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
    safe_name, dest, mime, size = _store_file_bytes(fname, jpg_bytes, "image/jpeg")
    item = _save_handoff_item(
        "pc_to_phone",
        "file",
        safe_name,
        file_path=dest,
        mime=mime,
        size=size,
        source_device=source_device,
    )
    log_action("continuity", "screenshot", {"size": size}, safe_name)
    return {"ok": True, "item": item}


_HW_STATUS_CACHE: Dict[str, Any] = {"at": 0.0, "vol": None, "bright": None}
_HW_STATUS_TTL_S = 10.0


def _collect_status_snapshot() -> Dict[str, Any]:
    from safety_gate import get_mode

    battery_info: Dict[str, Any] = {"available": False}
    try:
        batt = psutil.sensors_battery()
        if batt is not None:
            secs = None if batt.secsleft in (-1, -2, psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED) else int(batt.secsleft)
            battery_info = {
                "available": True,
                "percent": round(float(batt.percent), 1),
                "plugged": bool(batt.power_plugged),
                "secs_left": secs,
            }
    except Exception:
        pass

    cpu = None
    ram = None
    try:
        cpu = round(float(psutil.cpu_percent(interval=0.0)), 1)
        ram = round(float(psutil.virtual_memory().percent), 1)
    except Exception:
        pass

    now_hw = time.monotonic()
    if (now_hw - float(_HW_STATUS_CACHE["at"])) < _HW_STATUS_TTL_S:
        vol_pct: Optional[int] = _HW_STATUS_CACHE["vol"]
        bright_pct: Optional[int] = _HW_STATUS_CACHE["bright"]
    else:
        vol_pct = None
        try:
            from Tools.time_volume_bright import VOLUME_AVAILABLE
            if VOLUME_AVAILABLE:
                from ctypes import POINTER, cast
                import pycaw.pycaw as pycaw
                from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize

                CoInitialize()
                vol = iface = speaker = audio = None
                try:
                    audio = pycaw.AudioUtilities()
                    speaker = audio.GetSpeakers()
                    iface = speaker.Activate(pycaw.IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                    vol = cast(iface, POINTER(pycaw.IAudioEndpointVolume))
                    vol_pct = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100))
                finally:
                    # Release COM pointers before CoUninitialize to prevent GC access violations.
                    del vol, iface, speaker, audio
                    CoUninitialize()
        except Exception:
            pass

        bright_pct = None
        try:
            import screen_brightness_control as sbc

            vals = sbc.get_brightness()
            if vals:
                bright_pct = int(vals[0])
        except Exception:
            pass

        _HW_STATUS_CACHE["at"] = now_hw
        _HW_STATUS_CACHE["vol"] = vol_pct
        _HW_STATUS_CACHE["bright"] = bright_pct

    notifications: List[Dict[str, Any]] = []
    try:
        from Tools.notification_monitor import get_active_notifications

        for n in (get_active_notifications() or [])[:10]:
            notifications.append(
                {
                    "app": redact(str(n.get("app", "System")))[:40],
                    "title": redact(str(n.get("title", "")))[:120],
                    "body": redact(str(n.get("body", "")))[:200],
                    "time": str(n.get("time", "")),
                }
            )
    except Exception:
        pass

    err_raw = error_watcher.last_error()
    last_error = None
    if err_raw:
        last_error = {
            "window": redact(str(err_raw.get("window", "")))[:120],
            "snippet": redact(str(err_raw.get("snippet", "")))[:240],
            "detected_at": err_raw.get("detected_at"),
        }

    clip_rows = _query_clipboard_history("", 1)
    clip_latest = clip_rows[0]["content"] if clip_rows else ""

    routines: List[str] = []
    try:
        from Tools.companion_tools import _load_routines

        routines = sorted(_load_routines().keys())
    except Exception:
        pass

    return {
        "host": socket.gethostname(),
        "platform": platform.system(),
        "time": datetime.now().strftime("%I:%M %p"),
        "battery": battery_info,
        "cpu_percent": cpu,
        "ram_percent": ram,
        "active_window": _get_active_window_title(),
        "volume": vol_pct,
        "brightness": bright_pct,
        "safety_mode": get_mode(),
        "last_error": last_error,
        "clipboard_latest": clip_latest,
        "notifications": notifications,
        "handoff_count": len(_list_handoff_items(limit=100)),
        "routines": routines,
    }


def _execute_power_action(action: str) -> str:
    sys_name = platform.system()
    if action == "lock":
        from Tools.pc_maintenance import lock_pc

        return asyncio.run(lock_pc())
    if sys_name == "Windows":
        if action == "sleep":
            ok = int(ctypes.windll.powrprof.SetSuspendState(False, False, False) or 0)
            if not ok:
                raise RuntimeError("Windows rejected the sleep request (SetSuspendState returned 0).")
            return "Sleep signal sent."
        if action == "hibernate":
            proc = subprocess.run(["shutdown", "/h"], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Hibernate failed (code {proc.returncode}): {(proc.stderr or proc.stdout).strip()}")
            return "Hibernating PC."
        if action == "restart":
            proc = subprocess.run(["shutdown", "/r", "/t", "10"], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Restart failed (code {proc.returncode}): {(proc.stderr or proc.stdout).strip()}")
            return "PC restarting in 10 seconds."
        if action == "shutdown":
            proc = subprocess.run(["shutdown", "/s", "/t", "10"], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Shutdown failed (code {proc.returncode}): {(proc.stderr or proc.stdout).strip()}")
            return "PC shutting down in 10 seconds."
    elif sys_name == "Linux":
        if action == "restart":
            subprocess.Popen(["systemctl", "reboot"])
            return "Restarting."
        if action == "shutdown":
            subprocess.Popen(["systemctl", "poweroff"])
            return "Shutting down."
        if action == "sleep":
            subprocess.Popen(["systemctl", "suspend"])
            return "Suspending."
    raise ValueError(f"Unsupported power action '{action}' on {sys_name}.")


def _handle_control_action(payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    from safety_gate import get_mode, safety_gate

    action = str(payload.get("action") or "").strip().lower()
    value = payload.get("value")
    confirm = bool(payload.get("confirm"))

    if action == "abort":
        safety_gate.trigger_abort("continuity remote abort")
        log_action("continuity", "abort", {}, "triggered")
        return 200, {"ok": True, "message": "Emergency stop triggered."}

    if action == "routines_list":
        from Tools.companion_tools import _load_routines

        return 200, {"ok": True, "routines": sorted(_load_routines().keys())}

    mode = get_mode()
    if mode in ("dry-run", "guide") and action in ("volume", "brightness", "media", "lock", "power", "routine_run"):
        return 200, {"ok": True, "dry_run": True, "message": f"{mode} mode: would execute '{action}' ({value})."}

    try:
        if action == "volume":
            lvl = max(0, min(100, int(value)))
            from Tools.time_volume_bright import control_system_volume

            msg = asyncio.run(control_system_volume(volume_level=lvl))
            log_action("continuity", "volume", {"level": lvl}, msg)
            return 200, {"ok": True, "message": msg, "volume": lvl}

        if action == "brightness":
            lvl = max(0, min(100, int(value)))
            from Tools.time_volume_bright import control_screen_brightness

            msg = asyncio.run(control_screen_brightness(brightness_level=lvl))
            log_action("continuity", "brightness", {"level": lvl}, msg)
            return 200, {"ok": True, "message": msg, "brightness": lvl}

        if action == "media":
            key_name = _ALLOWED_MEDIA_KEYS.get(str(value or "").strip().lower())
            if not key_name:
                return 400, {"ok": False, "error": f"Invalid media key. Allowed: {', '.join(sorted(_ALLOWED_MEDIA_KEYS))}."}
            from win32_input import safe_pyautogui as pyautogui

            pyautogui.press(key_name)
            log_action("continuity", "media", {"key": key_name}, "pressed")
            return 200, {"ok": True, "message": f"Media key '{value}' sent."}

        if action == "lock":
            msg = _execute_power_action("lock")
            log_action("continuity", "lock", {}, msg)
            return 200, {"ok": True, "message": msg}

        if action == "power":
            sub = str(value or "").strip().lower()
            if sub not in _DESTRUCTIVE_POWER:
                return 400, {"ok": False, "error": f"Invalid power action. Allowed: {', '.join(sorted(_DESTRUCTIVE_POWER))}."}
            if not confirm:
                return 409, {
                    "ok": False,
                    "needs_confirm": True,
                    "error": f"Confirmation required for '{sub}'. Re-send with confirm=true.",
                }
            msg = _execute_power_action(sub)
            log_action("continuity", "power", {"sub": sub}, msg)
            return 200, {"ok": True, "message": msg}

        if action == "routine_run":
            name = str(value or "").strip().lower()
            if not name:
                return 400, {"ok": False, "error": "Routine name is required."}
            from Tools.companion_tools import run_routine

            msg = asyncio.run(run_routine(name))
            log_action("continuity", "routine_run", {"name": name}, msg)
            return 200, {"ok": True, "message": msg}

        return 400, {"ok": False, "error": f"Unknown control action '{action}'."}
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}
    except Exception as exc:
        logger.warning("Control action '%s' failed: %s", action, exc)
        return 500, {"ok": False, "error": str(exc)}


# =============================================================================
# MOBILE-FIRST COMPANION WEB UI (100% offline, zero external CDNs)
# =============================================================================



# =============================================================================
# HTTP BRIDGE SERVER
# =============================================================================


class ContinuityBridge:
    """Thread-safe local LAN HTTP server for cross-device continuity."""

    def __init__(self) -> None:
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.host = "0.0.0.0"
        self.port = 8790
        self.use_tls = False
        self._pin = ""
        self._pin_expires = 0.0
        self._pin_attempts = 0

    def is_running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    def lan_url(self) -> str:
        ip = "127.0.0.1" if self.host == "127.0.0.1" else _detect_lan_ip()
        scheme = "https" if self.use_tls else "http"
        return f"{scheme}://{ip}:{self.port}"

    def active_pin(self) -> str:
        with self._lock:
            return self._pin if (self._pin and time.time() < self._pin_expires) else ""

    def pairing_info(self, ensure_pin: bool = False) -> Dict[str, Any]:
        running = self.is_running()
        external = False
        owner_pid = os.getpid() if running else 0
        tls = self.use_tls
        port = self.port
        pin = self.active_pin() if running else ""
        url = self.lan_url() if running else ""

        if running and ensure_pin and not pin:
            pin = self.generate_pin()
        elif not running:
            remote = _load_remote_runtime()
            if remote is not None:
                running = True
                external = True
                owner_pid = remote["pid"]
                url = remote["url"]
                port = remote["port"]
                tls = remote["tls"]
                pin = remote["pin"]

        pair_url = f"{url}/?pin={pin}" if (url and pin) else url
        qr = ""
        if pair_url:
            try:
                from Tools.qr_svg import qr_svg

                qr = qr_svg(pair_url)
            except Exception as exc:
                logger.debug("QR generation skipped: %s", exc)
        return {
            "running": running,
            "external": external,
            "owner_pid": owner_pid,
            "url": url,
            "tls": tls,
            "port": port,
            "pin": pin,
            "pair_url": pair_url,
            "qr_svg": qr,
            "devices": _load_devices(),
        }

    def generate_pin(self, ttl_s: float = _PIN_TTL_S) -> str:
        with self._lock:
            self._pin = f"{secrets.randbelow(1_000_000):06d}"
            self._pin_expires = time.time() + max(30.0, ttl_s)
            self._pin_attempts = 0
            pin = self._pin
            expires = self._pin_expires
            running = self.is_running()
            url = self.lan_url() if running else ""
            port = self.port
            use_tls = self.use_tls
        if running:
            _write_runtime_state(url=url, port=port, use_tls=use_tls, pin=pin, pin_expires=expires)
        return pin

    def verify_pin_status(self, candidate: str) -> str:
        """Return 'ok', 'expired', 'locked', or 'invalid' for a pairing PIN check."""
        consumed = False
        with self._lock:
            if not self._pin:
                return "locked" if self._pin_attempts >= _PIN_MAX_ATTEMPTS else "expired"
            if time.time() > self._pin_expires:
                self._pin = ""
                return "expired"
            if self._pin_attempts >= _PIN_MAX_ATTEMPTS:
                self._pin = ""
                return "locked"
            ok = hmac.compare_digest(self._pin, (candidate or "").strip())
            if ok:
                self._pin = ""
                self._pin_attempts = 0
                consumed = True
                status = "ok"
            else:
                self._pin_attempts += 1
                if self._pin_attempts >= _PIN_MAX_ATTEMPTS:
                    self._pin = ""
                    consumed = True
                    status = "locked"
                else:
                    status = "invalid"
            running = self.is_running()
            url = self.lan_url() if running else ""
            port = self.port
            use_tls = self.use_tls
        if consumed and running:
            _write_runtime_state(url=url, port=port, use_tls=use_tls, pin="", pin_expires=0.0)
        return status

    def verify_pin(self, candidate: str) -> bool:
        return self.verify_pin_status(candidate) == "ok"

    def start(self, host: Optional[str] = None, port: Optional[int] = None, use_tls: Optional[bool] = None) -> Dict[str, Any]:
        with self._lock:
            if self.is_running():
                return {
                    "ok": True,
                    "already_running": True,
                    "url": self.lan_url(),
                    "port": self.port,
                    "tls": self.use_tls,
                    "pin": self._pin if time.time() < self._pin_expires else "",
                }
            remote = _load_remote_runtime()
            if remote is not None:
                return {
                    "ok": True,
                    "already_running": True,
                    "external": True,
                    "owner_pid": remote["pid"],
                    "url": remote["url"],
                    "port": remote["port"],
                    "tls": remote["tls"],
                    "pin": remote["pin"],
                }
            bind_host = (host if host is not None else os.getenv("NOVA_CONTINUITY_HOST", "0.0.0.0")).strip() or "0.0.0.0"
            bind_port = int(port if port is not None else os.getenv("NOVA_CONTINUITY_PORT", "8790"))
            enable_tls = (
                bool(use_tls)
                if use_tls is not None
                else os.getenv("NOVA_CONTINUITY_TLS", "0").strip().lower() in ("1", "true", "yes")
            )
            _ensure_tables()
            _get_or_create_token()
            _EVENTS.reset()
            bridge = self

            class Handler(BaseHTTPRequestHandler):
                server_version = "NovaContinuity/1.0"

                def log_message(self, fmt: str, *args: Any) -> None:
                    logger.debug("[continuity] " + fmt, *args)

                def _send_json(self, code: int, data: Dict[str, Any], extra_headers: Optional[List[Tuple[str, str]]] = None) -> None:
                    raw = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    for k, v in (extra_headers or []):
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(raw)

                def _send_html(self, html: str) -> None:
                    raw = html.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)

                def _read_json(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
                    try:
                        length = int(self.headers.get("Content-Length", "0") or "0")
                    except ValueError:
                        return None, "Invalid Content-Length."
                    if length < 0 or length > _MAX_BODY_BYTES:
                        return None, "Request body too large."
                    if length == 0:
                        return {}, None
                    raw = self.rfile.read(length)
                    try:
                        obj = json.loads(raw.decode("utf-8"))
                        return (obj if isinstance(obj, dict) else {}), None
                    except Exception:
                        return None, "Invalid JSON payload."

                def _csrf_ok(self) -> bool:
                    origin = (self.headers.get("Origin") or "").strip()
                    if not origin:
                        return True
                    host_hdr = (self.headers.get("Host") or "").strip().lower()
                    origin_host = urllib.parse.urlsplit(origin).netloc.lower()
                    return bool(origin_host and origin_host == host_hdr)

                def _provided_token(self) -> str:
                    auth = (self.headers.get("Authorization") or "").strip()
                    if auth.lower().startswith("bearer "):
                        return auth[7:].strip()
                    hdr = (self.headers.get("X-Nova-Token") or "").strip()
                    if hdr:
                        return hdr
                    raw_cookie = self.headers.get("Cookie") or ""
                    if raw_cookie:
                        jar = cookies.SimpleCookie()
                        try:
                            jar.load(raw_cookie)
                            if _COOKIE_NAME in jar:
                                return jar[_COOKIE_NAME].value.strip()
                        except Exception:
                            pass
                    return ""

                def _require_auth(self) -> Optional[Dict[str, Any]]:
                    supplied = self._provided_token()
                    dev = _authenticate_token(supplied)
                    if dev is not None:
                        return dev
                    self._send_json(401, {"ok": False, "error": "Unauthorized. Pair this device first."})
                    return None

                def do_GET(self) -> None:  # noqa: N802
                    path = urllib.parse.urlsplit(self.path).path
                    if path == "/":
                        self._send_html(_load_companion_html())
                        return
                    if path == "/manifest.webmanifest":
                        raw = _PWA_MANIFEST.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                        self.send_header("Content-Length", str(len(raw)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    if path == "/icon.svg":
                        raw = _PWA_ICON_SVG.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                        self.send_header("Content-Length", str(len(raw)))
                        self.send_header("Cache-Control", "max-age=86400")
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    if path == "/api/health":
                        self._send_json(200, {"ok": True, "service": "nova_continuity", "tls": bridge.use_tls})
                        return
                    if not self._require_auth():
                        return

                    if path == "/api/events":
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Connection", "keep-alive")
                        self.end_headers()
                        last_seq = _EVENTS.seq
                        try:
                            self.wfile.write(f"event: update\ndata: {json.dumps({'seq': last_seq, 'topic': 'init'})}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            while bridge.is_running():
                                nxt_seq, topic, closed = _EVENTS.wait_next(last_seq, timeout_s=15.0)
                                if closed or not bridge.is_running():
                                    break
                                if nxt_seq != last_seq:
                                    last_seq = nxt_seq
                                    msg = json.dumps({"seq": last_seq, "topic": topic})
                                    self.wfile.write(f"event: update\ndata: {msg}\n\n".encode("utf-8"))
                                else:
                                    self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                        except (BrokenPipeError, ConnectionResetError, OSError):
                            pass
                        return
                    if path == "/api/status":
                        self._send_json(200, _collect_status_snapshot())
                        return
                    if path == "/api/devices":
                        self._send_json(200, {"ok": True, "devices": _load_devices()})
                        return
                    if path == "/api/qr":
                        self._send_json(200, {"ok": True, **bridge.pairing_info(ensure_pin=True)})
                        return
                    if path == "/api/clipboard":
                        items = _query_clipboard_history("", 20)
                        self._send_json(200, {"ok": True, "items": items})
                        return
                    if path == "/api/handoff":
                        self._send_json(200, {"ok": True, "items": _list_handoff_items(limit=40)})
                        return
                    if path.startswith("/api/handoff/file/"):
                        id_str = path[len("/api/handoff/file/") :].strip("/")
                        if not id_str.isdigit():
                            self._send_json(400, {"ok": False, "error": "Invalid file ID."})
                            return
                        row = _get_handoff_file_row(int(id_str))
                        if not row:
                            self._send_json(404, {"ok": False, "error": "File not found."})
                            return
                        fname, fpath, mime = row
                        data = Path(fpath).read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", mime)
                        self.send_header("Content-Length", str(len(data)))
                        self.send_header("Content-Disposition", f'attachment; filename="{_sanitize_filename(fname)}"')
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    self._send_json(404, {"ok": False, "error": "Not found."})

                def do_POST(self) -> None:  # noqa: N802
                    if not self._csrf_ok():
                        # Drain small unread body so Windows doesn't RST before client reads 403.
                        try:
                            cl = min(int(self.headers.get("Content-Length", "0") or "0"), 65536)
                            if cl > 0:
                                self.rfile.read(cl)
                        except Exception:
                            pass
                        self._send_json(403, {"ok": False, "error": "Cross-origin request denied."})
                        return
                    path = urllib.parse.urlsplit(self.path).path
                    if path == "/api/unpair":
                        cookie = f"{_COOKIE_NAME}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                        self._send_json(200, {"ok": True}, [("Set-Cookie", cookie)])
                        return

                    payload, err = self._read_json()
                    if err is not None or payload is None:
                        self._send_json(400, {"ok": False, "error": err or "Bad request."})
                        return

                    if path == "/api/pair":
                        pin = str(payload.get("pin") or "").strip()
                        tok = str(payload.get("token") or "").strip()
                        ok = False
                        pin_status = "invalid"
                        if pin:
                            pin_status = bridge.verify_pin_status(pin)
                            ok = pin_status == "ok"
                        elif tok and _authenticate_token(tok) is not None:
                            ok = True
                        if not ok:
                            err_map = {
                                "expired": "Pairing PIN expired — refresh the PC bridge to generate a new PIN.",
                                "locked": "Too many incorrect pairing attempts — generate a new pairing PIN on your PC.",
                            }
                            self._send_json(
                                403,
                                {"ok": False, "error": err_map.get(pin_status, "Invalid pairing PIN or token.")},
                            )
                            return
                        dev_token, dev = _issue_device_token(str(payload.get("device_name") or "Phone"))
                        log_action("continuity", "pair_device", {"device": dev["name"]}, "paired")
                        secure = "; Secure" if bridge.use_tls else ""
                        cookie = f"{_COOKIE_NAME}={dev_token}; HttpOnly; SameSite=Strict; Path=/{secure}"
                        self._send_json(200, {"ok": True, "token": dev_token, "device": dev}, [("Set-Cookie", cookie)])
                        return

                    if not self._require_auth():
                        return

                    if path == "/api/devices/revoke":
                        res = revoke_device(str(payload.get("id") or payload.get("name") or ""), revoke_all=bool(payload.get("all")))
                        code = 200 if res.get("ok") else 404
                        self._send_json(code, res)
                        return

                    if path == "/api/clipboard":
                        text = str(payload.get("text") or "").strip()
                        if not text:
                            self._send_json(400, {"ok": False, "error": "Clipboard text is empty."})
                            return
                        if looks_secret(text):
                            self._send_json(400, {"ok": False, "error": "Blocked: text looks like a secret, OTP, or card number."})
                            return
                        saved = save_clipboard_entry(text)
                        copied = False
                        try:
                            import pyperclip

                            pyperclip.copy(text)
                            copied = True
                        except Exception:
                            pass
                        _EVENTS.bump("clipboard")
                        log_action("continuity", "clipboard_push", {"len": len(text)}, f"copied={copied}")
                        self._send_json(200, {"ok": True, "saved": saved, "copied_to_pc": copied})
                        return

                    if path == "/api/handoff":
                        kind = str(payload.get("kind") or "text").strip().lower()
                        content = str(payload.get("content") or "").strip()
                        open_now = bool(payload.get("open_now"))
                        if kind not in ("url", "text"):
                            self._send_json(400, {"ok": False, "error": "kind must be 'url' or 'text'."})
                            return
                        if not content:
                            self._send_json(400, {"ok": False, "error": "content is required."})
                            return
                        if looks_secret(content):
                            self._send_json(400, {"ok": False, "error": "Blocked: content looks like a secret or OTP."})
                            return
                        opened = False
                        if kind == "url":
                            if not _is_safe_http_url(content):
                                self._send_json(400, {"ok": False, "error": "Only http:// and https:// URLs are allowed."})
                                return
                            if open_now:
                                try:
                                    webbrowser.open_new_tab(content)
                                    opened = True
                                except Exception:
                                    pass
                        item = _save_handoff_item("phone_to_pc", kind, content, source_device=str(payload.get("device_name") or "phone"))
                        log_action("continuity", "handoff_in", {"kind": kind, "opened": opened}, content[:100])
                        self._send_json(200, {"ok": True, "opened": opened, "item": item})
                        return

                    if path == "/api/handoff/file":
                        filename = str(payload.get("filename") or "upload.bin")
                        b64 = str(payload.get("data_b64") or "")
                        mime = str(payload.get("mime") or "")
                        if not b64:
                            self._send_json(400, {"ok": False, "error": "Missing file data."})
                            return
                        try:
                            raw = base64.b64decode(b64, validate=True)
                        except (binascii.Error, ValueError):
                            self._send_json(400, {"ok": False, "error": "Invalid base64 file data."})
                            return
                        try:
                            safe_name, dest, resolved_mime, size = _store_file_bytes(filename, raw, mime)
                        except ValueError as exc:
                            self._send_json(413, {"ok": False, "error": str(exc)})
                            return
                        source_device = str(payload.get("device_name") or "phone")
                        item = _save_handoff_item(
                            "phone_to_pc",
                            "file",
                            safe_name,
                            file_path=dest,
                            mime=resolved_mime,
                            size=size,
                            source_device=source_device,
                        )
                        log_action("continuity", "file_in", {"name": safe_name, "size": size}, "saved")
                        sketch_item = (
                            _maybe_auto_sketch_upload(
                                safe_name,
                                dest,
                                resolved_mime,
                                source_device=source_device,
                                style=str(payload.get("sketch_style") or "pencil"),
                            )
                            if payload.get("auto_sketch", True)
                            else None
                        )
                        resp_body: Dict[str, Any] = {"ok": True, "item": item}
                        if sketch_item is not None:
                            resp_body["sketch_item"] = sketch_item
                        self._send_json(200, resp_body)
                        return

                    if path == "/api/screenshot":
                        res = _capture_screenshot_for_phone(source_device="pc")
                        code = 403 if res.get("privacy_blocked") else (200 if res.get("ok") else 500)
                        self._send_json(code, res)
                        return

                    if path == "/api/control":
                        code, res = _handle_control_action(payload)
                        self._send_json(code, res)
                        return

                    if path == "/api/voice/turn":
                        from Tools.live_audio_hub import process_phone_voice_turn

                        res = process_phone_voice_turn(
                            audio_b64=str(payload.get("audio_b64") or ""),
                            mime=str(payload.get("mime") or "audio/webm"),
                            text=str(payload.get("text") or ""),
                            lang=str(payload.get("lang") or "auto"),
                        )
                        code = 200 if res.get("ok") else 400
                        self._send_json(code, res)
                        return

                    if path == "/api/sync/memory/export":
                        from Tools.memory_bank import export_memory_bundle

                        passphrase = str(payload.get("passphrase") or "")
                        try:
                            bundle = export_memory_bundle(passphrase)
                            self._send_json(200, {"ok": True, "bundle_b64": bundle})
                        except ValueError as exc:
                            self._send_json(400, {"ok": False, "error": str(exc)})
                        return

                    if path == "/api/sync/memory/import":
                        from Tools.memory_bank import import_memory_bundle

                        bundle_b64 = str(payload.get("bundle_b64") or "")
                        passphrase = str(payload.get("passphrase") or "")
                        try:
                            counts = import_memory_bundle(bundle_b64, passphrase)
                            _EVENTS.bump("memory_sync")
                            self._send_json(200, {"ok": True, "imported": counts})
                        except ValueError as exc:
                            self._send_json(400, {"ok": False, "error": str(exc)})
                        return

                    self._send_json(404, {"ok": False, "error": "Not found."})

            class _QuietThreadingHTTPServer(ThreadingHTTPServer):
                def handle_error(self, request: Any, client_address: Any) -> None:
                    exc = sys.exc_info()[1]
                    if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
                        return
                    super().handle_error(request, client_address)

            srv = _QuietThreadingHTTPServer((bind_host, bind_port), Handler)
            self.use_tls = False
            if enable_tls:
                lan_ip = "127.0.0.1" if bind_host == "127.0.0.1" else _detect_lan_ip()
                try:
                    cert_path, key_path = _ensure_tls_cert(lan_ip)
                    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    ctx.load_cert_chain(str(cert_path), str(key_path))
                    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
                    self.use_tls = True
                except Exception:
                    srv.server_close()
                    raise
            self._server = srv
            self.host = bind_host
            self.port = int(self._server.server_address[1])
            self._thread = threading.Thread(target=self._server.serve_forever, name="nova-continuity-bridge", daemon=True)
            self._thread.start()

        pin = self.generate_pin()
        url = self.lan_url()
        _write_runtime_state(url=url, port=self.port, use_tls=self.use_tls, pin=pin, pin_expires=self._pin_expires)
        log_action("continuity", "bridge_start", {"host": self.host, "port": self.port, "tls": self.use_tls}, url)
        return {"ok": True, "already_running": False, "url": url, "port": self.port, "tls": self.use_tls, "pin": pin}

    def stop(self) -> str:
        _EVENTS.close()
        with self._lock:
            srv = self._server
            self._server = None
            self._thread = None
            self.use_tls = False
            self._pin = ""
            self._pin_expires = 0.0
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
            _clear_runtime_state(only_if_owner=True)
            log_action("continuity", "bridge_stop", {}, "stopped")
            return "Continuity bridge stopped."
        remote = _load_remote_runtime()
        if remote is not None:
            return f"Continuity bridge is running in another process (PID {remote['pid']}) at {remote['url']}; stop it from that window."
        return "Continuity bridge is not running."


continuity_bridge = ContinuityBridge()


# =============================================================================
# LIVEKIT VOICE FUNCTION TOOLS
# =============================================================================


@function_tool()
async def start_continuity_bridge(port: int = 8790, use_tls: bool = False) -> str:
    """Start the local LAN cross-device continuity bridge and return URL + 6-digit pairing PIN."""
    try:
        info = await asyncio.to_thread(continuity_bridge.start, None, port, use_tls or None)
        pin_part = f" Pairing PIN: {info['pin']} (valid 5 min)." if info.get("pin") else ""
        tls_note = " (HTTPS self-signed)" if info.get("tls") else ""
        prefix = "Continuity bridge already running at" if info.get("already_running") else "Continuity bridge started at"
        return f"{prefix} {info['url']}{tls_note}.{pin_part} Open that URL on your phone or tablet on the same Wi-Fi."
    except Exception as exc:
        return f"Could not start continuity bridge: {exc}"


@function_tool()
async def stop_continuity_bridge() -> str:
    """Stop the local LAN cross-device continuity bridge."""
    return await asyncio.to_thread(continuity_bridge.stop)


@function_tool()
async def continuity_bridge_status() -> str:
    """Report status of the LAN continuity bridge, paired devices, and phone inbox count."""
    info = continuity_bridge.pairing_info(ensure_pin=False)
    devices = info.get("devices") or []
    inbox = _list_handoff_items(direction="phone_to_pc", limit=100)
    if not info.get("running"):
        return (
            f"Continuity bridge is stopped. Paired devices: {len(devices)}. "
            f"Phone inbox items: {len(inbox)}. Call start_continuity_bridge to connect your phone."
        )
    ext = f" (PID {info['owner_pid']})" if info.get("external") else ""
    return (
        f"Continuity bridge is running at {info['url']}{ext}. "
        f"Paired devices: {len(devices)}. Phone inbox items: {len(inbox)}."
    )


@function_tool()
async def pair_continuity_device(rotate: bool = False) -> str:
    """Generate a fresh 6-digit pairing PIN; set rotate=True to revoke old tokens/devices."""
    if rotate:
        await asyncio.to_thread(_get_or_create_token, True)
    pin = continuity_bridge.generate_pin()
    url = continuity_bridge.lan_url() if continuity_bridge.is_running() else "start the bridge first"
    note = "Old tokens and paired devices revoked. " if rotate else ""
    return f"{note}New pairing PIN: {pin} (valid 5 minutes). URL: {url}"


@function_tool()
async def send_to_phone(kind: str, content: str, file_path: str = "") -> str:
    """Queue a URL, text note, clipboard snippet, or local PC file for your paired phone."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("phone handoff")
    k = (kind or "text").strip().lower()
    if k == "clipboard":
        if looks_secret(content):
            return "Blocked: clipboard text looks like a secret, OTP, or card number."
        save_clipboard_entry(content)
        return "Saved to synced redacted clipboard for your phone."
    bridge_note = (
        ""
        if continuity_bridge.is_running()
        else " Note: Continuity bridge is stopped — call start_continuity_bridge so your phone can receive it."
    )
    if k == "file":
        src = Path((file_path or content or "").strip())
        if not await asyncio.to_thread(src.is_file):
            return f"File not found: {src}"
        try:
            data = await asyncio.to_thread(src.read_bytes)
            safe_name, dest, mime, size = await asyncio.to_thread(_store_file_bytes, src.name, data)
            item = _save_handoff_item("pc_to_phone", "file", safe_name, file_path=dest, mime=mime, size=size, source_device="pc")
            return f"Shared '{safe_name}' ({max(1, size // 1024)} KB) to phone handoff (item #{item['id']}).{bridge_note}"
        except Exception as exc:
            return f"Could not share file: {exc}"
    if k == "url":
        if not _is_safe_http_url(content):
            return "Only http:// and https:// URLs can be sent."
        if looks_secret(content):
            return "Blocked: URL appears to contain a secret token."
        item = _save_handoff_item("pc_to_phone", "url", content.strip(), source_device="pc")
        return f"Sent URL to phone handoff (item #{item['id']}).{bridge_note}"
    if looks_secret(content):
        return "Blocked: text looks like a secret, OTP, or card number."
    item = _save_handoff_item("pc_to_phone", "text", content.strip(), source_device="pc")
    return f"Sent note to phone handoff (item #{item['id']}).{bridge_note}"


@function_tool()
async def get_phone_inbox(limit: int = 5) -> str:
    """List recent URLs, notes, and files sent from your paired phone to this PC."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("phone inbox")
    items = _list_handoff_items(direction="phone_to_pc", limit=limit)
    if not items:
        return "Phone inbox is empty."
    lines = []
    for item in items:
        extra = f" ({max(1, item['size'] // 1024)} KB)" if item["kind"] == "file" else ""
        lines.append(f"#{item['id']} [{item['kind']}] {item['content'][:120]}{extra}")
    return "Phone inbox:\n" + "\n".join(lines)


@function_tool()
async def send_screenshot_to_phone() -> str:
    """Capture a PC screenshot (Privacy Shield gated) and send it to the paired phone."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("sending screenshots to the owner's phone")
    res = await asyncio.to_thread(_capture_screenshot_for_phone, "pc")
    if res.get("privacy_blocked"):
        return str(res["error"])
    if not res.get("ok"):
        return str(res.get("error") or "Failed to capture screenshot.")
    item = res["item"]
    return f"Screenshot queued for phone ({item['content']}, item #{item['id']})."


@function_tool()
async def revoke_continuity_device(device_id_or_name: str = "", revoke_all: bool = False) -> str:
    """Revoke one paired phone/tablet token by ID or name, or revoke all devices."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("revoking paired devices")
    res = await asyncio.to_thread(revoke_device, device_id_or_name, revoke_all)
    if not res.get("ok"):
        return str(res.get("error") or "Could not revoke device.")
    if res.get("revoked_all"):
        return "Revoked all paired devices and rotated master token."
    return f"Revoked {res.get('removed', 1)} device(s). Remaining paired: {res.get('remaining', 0)}."


_HA_ALLOWED_DOMAINS = frozenset({"light", "switch", "fan", "climate", "media_player", "scene"})
_HA_ALLOWED_SERVICES = frozenset({"turn_on", "turn_off", "toggle", "set_temperature", "media_play_pause"})


@function_tool()
async def home_assistant_call(entity_id: str, action: str = "toggle") -> str:
    """Call an allowlisted Home Assistant service (requires HOME_ASSISTANT_URL & HOME_ASSISTANT_TOKEN)."""
    from safety_gate import guard_action

    ha_url = os.getenv("HOME_ASSISTANT_URL", "").strip().rstrip("/")
    ha_tok = os.getenv("HOME_ASSISTANT_TOKEN", "").strip()
    if not (ha_url and ha_tok):
        return (
            "Home Assistant is not configured yet — set HOME_ASSISTANT_URL and "
            "HOME_ASSISTANT_TOKEN in .env to enable smart-home control."
        )
    if not ha_url.lower().startswith(("http://", "https://")):
        return "Invalid HOME_ASSISTANT_URL (must start with http:// or https://)."

    eid = (entity_id or "").strip().lower()
    svc = (action or "toggle").strip().lower()
    if "." not in eid:
        return "Provide a valid entity_id like 'light.desk' or 'switch.fan'."
    domain = eid.split(".", 1)[0]
    if domain not in _HA_ALLOWED_DOMAINS:
        blocked = await guard_action(
            "home_assistant_call",
            f"Run sensitive Home Assistant action '{domain}.{svc}' on '{eid}'?",
        )
        if blocked:
            return blocked
    elif svc not in _HA_ALLOWED_SERVICES:
        return f"Unsupported action '{svc}'. Allowed: {', '.join(sorted(_HA_ALLOWED_SERVICES))}."

    def _post() -> int:
        req = urllib.request.Request(
            f"{ha_url}/api/services/{domain}/{svc}",
            data=json.dumps({"entity_id": eid}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {ha_tok}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            return int(resp.status)

    try:
        status = await asyncio.to_thread(_post)
        log_action("ecosystem", "home_assistant_call", {"entity": eid, "service": svc}, f"http={status}")
        return f"Home Assistant: executed {domain}.{svc} on {eid} (HTTP {status})."
    except Exception as exc:
        return f"Home Assistant request failed: {exc}"


# Public aliases shared with TelegramPhoneBridge for away-from-home control.
handle_control_action = _handle_control_action
list_handoff_items = _list_handoff_items
save_handoff_item = _save_handoff_item
collect_status_snapshot = _collect_status_snapshot
