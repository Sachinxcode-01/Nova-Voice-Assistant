"""Secure Telegram & WhatsApp Remote PC Control Bridge for Nova Voice Assistant.

Features:
- Telegram adapter using `python-telegram-bot` v21+ async long-polling (no webhook/public IP).
- Extensible WhatsApp adapter interface supporting Meta Cloud API webhooks (served via
  `nova_ui/token_server.py`) and optional local `neonize` sessions.
- Strict owner-only whitelist: non-owner chat IDs and phone numbers are silently ignored
  and recorded in a redacted SQLite audit log (`remote_audit` in `nova.db`).
- Natural language command routing through Gemini 2.5 Flash function-calling into Nova's
  desktop tools (open app, system/battery/RAM status, shopping search, reminders, etc.).
- Incoming `.ogg`/`.opus` voice notes transcribed via Gemini API with local Whisper fallback.
- Instant `screenshot` (`mss`) and `webcam` (`cv2`) compressed JPEG capture & upload.
- Remote file fetch (`send file <name>`) searching Documents/Desktop/Downloads (< 45 MB).
- `safety_gate` interactive approval for high-risk actions (`shutdown`, `restart`,
  `lock_pc`, `delete_file`, `run_terminal`, `send_file`): Telegram inline Approve/Deny
  buttons, WhatsApp 4-digit OTP confirmation, and desktop HUD alert toast.

Tokens and file contents are never logged in plain text.
"""

from __future__ import annotations

import abc
import asyncio
import hashlib
import hmac
import io
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import httpx
from PIL import Image

from safety_gate import classify_remote_risk, safety_gate
from Tools.nova_store import connect, redact

logger = logging.getLogger("nova.remote_bridge")

MAX_FILE_BYTES = 45 * 1024 * 1024  # 45 MB strict limit (below Telegram 50 MB cap)
MAX_AUDIT_ROWS = 500
BRIDGE_URL = os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")
REMOTE_MODEL = os.getenv("NOVA_REMOTE_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

_AUDIT_LOCK = threading.Lock()
_SAFE_SUBDIRS = ("Documents", "Desktop", "Downloads")
_SEND_FILE_RE = re.compile(r"^\s*(?:send\s+(?:me\s+)?(?:the\s+)?file|fetch\s+file|get\s+file)\s+(.+?)\s*$", re.I)
_DENY_REPLY_RE = re.compile(r"^\s*(?:deny|no|cancel|reject|abort|stop)\s*$", re.I)
_OTP_REPLY_RE = re.compile(r"^\s*(\d{4})\s*$")
_DELETE_RE = re.compile(
    r"^\s*(?:delete|remove|erase|unlink|rm)\b\s+(?:the\s+)?(?:file|document)\s+(.+)",
    re.I,
)
_TERMINAL_RE = re.compile(r"^\s*(?:run\s+(?:terminal|cmd|shell|command)|exec(?:ute)?)\s*[:\-]?\s*(.+)", re.I)
_SHUTDOWN_RE = re.compile(r"\b(?:shut\s*down|power\s*off|turn\s*off\s+(?:the\s+)?pc)\b", re.I)
_RESTART_RE = re.compile(r"(?:^\s*/?(?:restart|reboot)\s*$|\b(?:restart|reboot)\s+(?:the\s+|my\s+)?(?:pc|computer|system|windows|laptop)\b)", re.I)
_LOCK_RE = re.compile(r"\b(?:lock\s+(?:the\s+)?(?:pc|screen|workstation|computer)|^/lock$)\b", re.I)
_SCREENSHOT_RE = re.compile(r"^\s*/?(?:screenshot|screen\s*shot|snap\s*screen|capture\s*screen)\s*$", re.I)
_WEBCAM_RE = re.compile(r"^\s*/?(?:webcam|camera|photo|selfie|webcam\s*shot|cam\s*shot)\s*$", re.I)
_STATUS_RE = re.compile(r"^\s*/?(?:status|remote\s*status|ping)\s*$", re.I)
_HELP_RE = re.compile(r"^\s*/?(?:start|help|commands)\s*$", re.I)


# ---------------------------------------------------------------------------
# Secrets & Audit Log (DPAPI vault + redacted SQLite)
# ---------------------------------------------------------------------------
def _load_vault_env() -> Dict[str, str]:
    merged: Dict[str, str] = {}
    try:
        vault_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nova_ui")
        if os.path.isdir(vault_dir) and vault_dir not in sys.path:
            sys.path.insert(0, vault_dir)
        from security_vault import load_vault_secrets  # type: ignore[import-not-found]

        merged.update(load_vault_secrets() or {})
    except Exception:
        pass
    return merged


def _get_secret(key: str, fallback_key: str = "") -> str:
    val = os.environ.get(key, "").strip()
    if val:
        return val
    vault = _load_vault_env()
    val = str(vault.get(key) or "").strip()
    if val:
        return val
    if fallback_key:
        return os.environ.get(fallback_key, "").strip() or str(vault.get(fallback_key) or "").strip()
    return ""


def normalize_phone(raw: str) -> str:
    return re.sub(r"\D", "", str(raw or ""))


def _ensure_audit_table() -> None:
    with connect() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS remote_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL,
                channel TEXT,
                sender TEXT,
                action TEXT,
                status TEXT,
                detail TEXT
            )
            """
        )


def _mask_sender(sender: str) -> str:
    clean = str(sender or "").strip()
    if not clean:
        return "unknown"
    if len(clean) <= 4:
        return "***" + clean[-1:]
    return "*" * max(3, len(clean) - 4) + clean[-4:]


def record_audit(
    channel: str,
    sender: str,
    action: str,
    status: str,
    detail: str = "",
) -> Dict[str, Any]:
    """Append a strictly redacted audit event to nova.db and notify the HUD."""
    entry = {
        "ts": time.time(),
        "channel": str(channel or "remote")[:16],
        "sender": _mask_sender(sender),
        "action": redact(str(action or ""))[:80],
        "status": str(status or "ok")[:24],
        "detail": redact(str(detail or ""))[:220],
    }
    try:
        _ensure_audit_table()
        with _AUDIT_LOCK, connect() as con:
            con.execute(
                "INSERT INTO remote_audit (ts, channel, sender, action, status, detail) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    entry["ts"],
                    entry["channel"],
                    entry["sender"],
                    entry["action"],
                    entry["status"],
                    entry["detail"],
                ),
            )
            con.execute(
                "DELETE FROM remote_audit WHERE rowid <= "
                "(SELECT MAX(rowid) - ? FROM remote_audit)",
                (MAX_AUDIT_ROWS,),
            )
    except Exception as exc:
        logger.debug("Remote audit insert failed: %s", exc)
    _post_hud_event({"type": "remote_audit", "entry": entry})
    return entry


def get_audit_logs(limit: int = 25) -> List[Dict[str, Any]]:
    capped = max(1, min(int(limit or 25), 100))
    try:
        _ensure_audit_table()
        with _AUDIT_LOCK, connect() as con:
            rows = con.execute(
                "SELECT ts, channel, sender, action, status, detail "
                "FROM remote_audit ORDER BY id DESC LIMIT ?",
                (capped,),
            ).fetchall()
        return [
            {
                "ts": float(r[0]),
                "channel": str(r[1]),
                "sender": str(r[2]),
                "action": str(r[3]),
                "status": str(r[4]),
                "detail": str(r[5]),
            }
            for r in rows
        ]
    except Exception:
        return []


def _post_hud_event(payload: Dict[str, Any]) -> None:
    def _send() -> None:
        try:
            headers = {"Content-Type": "application/json"}
            ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
            if ipc_tok:
                headers["X-Nova-IPC-Token"] = ipc_tok
            req = urllib.request.Request(
                f"{BRIDGE_URL}/agent/event",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=0.6):
                pass
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


# ---------------------------------------------------------------------------
# Strict Media Capture, File Search & Voice Note Transcription
# ---------------------------------------------------------------------------
def _capture_screenshot_jpeg(quality: int = 75, max_width: int = 1600) -> bytes:
    """Capture primary display via mss and compress to JPEG (run via to_thread)."""
    import mss

    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _capture_webcam_jpeg(quality: int = 78, device_index: int = 0) -> bytes:
    """Capture one frame from the default webcam and compress to JPEG."""
    import cv2

    cap = cv2.VideoCapture(device_index, cv2.CAP_DSHOW if os.name == "nt" else 0)
    if not cap.isOpened():
        cap = cv2.VideoCapture(device_index)
    if not cap.isOpened():
        raise RuntimeError("Webcam is unavailable or in use by another app.")
    try:
        # Warm up 2 frames so auto-exposure settles
        for _ in range(2):
            cap.read()
        ok, frame = cap.read()
        if not ok or frame is None:
            raise RuntimeError("Failed to capture webcam frame.")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
    finally:
        cap.release()


def _allowed_user_roots() -> List[Path]:
    home = Path.home()
    roots: List[Path] = []
    for sub in _SAFE_SUBDIRS:
        p = home / sub
        if p.is_dir():
            roots.append(p.resolve())
    return roots


def find_user_file(query: str, roots: Optional[List[Path]] = None) -> Tuple[Optional[Path], str]:
    """Search Documents, Desktop, Downloads safely (no path traversal, < 45 MB)."""
    name = (query or "").strip().strip('"').strip("'")
    if not name:
        return None, "Please specify a filename (e.g. 'send file report.pdf')."
    if ".." in name or name.startswith(("/", "\\")) or ":" in name:
        return None, "Blocked: only filenames inside Documents, Desktop, or Downloads are allowed."

    search_roots = roots if roots is not None else _allowed_user_roots()
    needle = name.lower()
    exact_match: Optional[Path] = None
    partial_match: Optional[Path] = None

    for root in search_roots:
        resolved_root = root.resolve()
        for dirpath, dirnames, filenames in os.walk(resolved_root):
            # Skip hidden/system folders and symlinks
            dirnames[:] = [
                d for d in dirnames
                if not d.startswith(".") and d.lower() not in ("__pycache__", "node_modules", ".git")
            ]
            for fn in filenames:
                fp = Path(dirpath) / fn
                if fp.is_symlink():
                    continue
                try:
                    resolved = fp.resolve()
                    resolved.relative_to(resolved_root)
                except ValueError:
                    continue
                low_fn = fn.lower()
                if low_fn == needle:
                    exact_match = resolved
                    break
                if partial_match is None and needle in low_fn:
                    partial_match = resolved
            if exact_match is not None:
                break
        if exact_match is not None:
            break

    chosen = exact_match or partial_match
    if chosen is None:
        return None, f"No file matching '{name}' found in Documents, Desktop, or Downloads."
    size = chosen.stat().st_size
    if size > MAX_FILE_BYTES:
        mb = size / (1024 * 1024)
        return None, f"File '{chosen.name}' is {mb:.1f} MB (exceeds the 45 MB remote upload limit)."
    if size == 0:
        return None, f"File '{chosen.name}' is empty."
    return chosen, ""


def _transcribe_audio_sync(audio_bytes: bytes, mime_type: str = "audio/ogg") -> str:
    """Transcribe voice note via Gemini API, falling back to local Whisper if installed."""
    api_key = _get_secret("GOOGLE_API_KEY", "GEMINI_API_KEY")
    if api_key:
        try:
            from google import genai
            from google.genai import types as genai_types

            client = genai.Client(api_key=api_key, http_options={"timeout": 25000})
            resp = client.models.generate_content(
                model=REMOTE_MODEL,
                contents=[
                    genai_types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                    "Transcribe the spoken command accurately. Return only the spoken text, nothing else.",
                ],
            )
            text = (resp.text or "").strip()
            if text:
                return text
        except Exception as exc:
            logger.debug("Gemini voice transcription failed, trying Whisper fallback: %s", exc)

    # Local Whisper fallback (faster-whisper preferred, then openai-whisper)
    suffix = ".ogg" if "ogg" in mime_type else ".opus" if "opus" in mime_type else ".audio"
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tf.write(audio_bytes)
            tmp_path = tf.name
        try:
            from faster_whisper import WhisperModel  # type: ignore[import-not-found]

            model = WhisperModel("tiny", compute_type="int8")
            segments, _ = model.transcribe(tmp_path)
            return " ".join(seg.text.strip() for seg in segments).strip()
        except Exception:
            pass
        try:
            import whisper  # type: ignore[import-not-found]

            model = whisper.load_model("tiny")
            result = model.transcribe(tmp_path)
            return str(result.get("text") or "").strip()
        except Exception:
            pass
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return ""


# ---------------------------------------------------------------------------
# High-Risk Action Executors (only invoked AFTER safety_gate approval)
# ---------------------------------------------------------------------------
def _execute_power_action(action: str) -> str:
    if os.name != "nt":
        return f"Simulated {action} (Windows-only host action)."
    if action == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "5"])
        return "Shutting down Windows in 5 seconds."
    if action == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "5"])
        return "Restarting Windows in 5 seconds."
    if action == "lock_pc":
        import ctypes

        ctypes.windll.user32.LockWorkStation()
        return "PC locked."
    return f"Unknown power action: {action}"


def _execute_delete_file(target: str) -> str:
    fp, err = find_user_file(target)
    if fp is None:
        return err
    fp.unlink()
    return f"Deleted '{fp.name}'."


def _execute_terminal(command: str) -> str:
    cmd = (command or "").strip()
    if not cmd:
        return "No terminal command provided."
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd] if os.name == "nt" else ["sh", "-c", cmd],
        capture_output=True,
        text=True,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    combined = redact((out or err or f"Exit code {proc.returncode}"))[:2500]
    return combined


# ---------------------------------------------------------------------------
# Gemini 2.5 Flash Natural-Language Tool Router
# ---------------------------------------------------------------------------
def _route_via_gemini_sync(command: str) -> str:
    api_key = _get_secret("GOOGLE_API_KEY", "GEMINI_API_KEY")
    if not api_key:
        return "GOOGLE_API_KEY is not configured. Built-in commands: status, screenshot, webcam, lock, send file <name>."

    def open_desktop_app(app_name: str) -> str:
        """Open a Windows desktop app or website (e.g., VS Code, Chrome, Notepad)."""
        from Tools.open_app import open_app as _open

        return asyncio.run(_open(app_name))

    def get_system_and_battery_status() -> str:
        """Check CPU, RAM, disk, and battery status on this PC."""
        import psutil

        vm = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.1)
        bat = psutil.sensors_battery()
        bat_txt = f"{bat.percent:.0f}% ({'charging' if bat.power_plugged else 'on battery'})" if bat else "AC / N/A"
        return f"CPU: {cpu:.1f}% | RAM: {vm.percent:.1f}% ({vm.used // (1024**2)} MB / {vm.total // (1024**2)} MB) | Battery: {bat_txt}"

    def search_shopping(query: str, store: str = "all") -> str:
        """Search Flipkart, Amazon.in, or AJIO for products and prices."""
        from Tools.ecommerce_tool import search_products_impl

        stores = [store.lower()] if store.lower() in ("flipkart", "amazon", "ajio") else None
        res = asyncio.run(search_products_impl(query, stores=stores))
        items = (res.get("products") or [])[:4]
        if not items:
            return f"No products found for '{query}'."
        lines = [f"- {it.get('storeLabel', it.get('store'))}: {it.get('title', '')[:65]} ({it.get('priceFormatted', 'N/A')})" for it in items]
        return "Top results:\n" + "\n".join(lines)

    def search_the_web(query: str) -> str:
        """Search the web for current information or news."""
        from Tools.search_web import search_web as _sw

        return asyncio.run(_sw(query))

    def set_volume(level_percent: int) -> str:
        """Set Windows master speaker volume (0-100)."""
        from Tools.time_volume_bright import control_system_volume as _cv

        return asyncio.run(_cv(prompt="", volume_level=max(0, min(100, int(level_percent)))))

    def set_brightness(level_percent: int) -> str:
        """Set Windows display brightness (0-100)."""
        from Tools.time_volume_bright import control_screen_brightness as _sb

        return asyncio.run(_sb(brightness_level=max(0, min(100, int(level_percent)))))

    def search_local_docs(query: str) -> str:
        """Search locally indexed PDFs, docs, and code files using hybrid RAG."""
        from Tools.local_rag_tool import _format_citations_for_agent, search_my_files_sync

        return _format_citations_for_agent(query, search_my_files_sync(query, top_k=4))

    def add_reminder(task: str, minutes: int = 10) -> str:
        """Set a desktop reminder after N minutes."""
        from Tools.reminder import set_reminder as _sr

        return asyncio.run(_sr(task, f"{max(1, int(minutes))} minutes"))

    from google import genai
    from google.genai import types as genai_types

    client = genai.Client(api_key=api_key, http_options={"timeout": 25000})
    cfg = genai_types.GenerateContentConfig(
        system_instruction=(
            "You are Nova's remote PC control agent replying via Telegram/WhatsApp. "
            "Use the provided tools to execute the user's request concisely. "
            "Never claim you executed shutdown, restart, lock, delete, terminal, or file upload "
            "(those require explicit approval handled separately). "
            "Reply in 1-4 concise plain-text lines suitable for mobile chat."
        ),
        tools=[
            open_desktop_app,
            get_system_and_battery_status,
            search_shopping,
            search_the_web,
            set_volume,
            set_brightness,
            search_local_docs,
            add_reminder,
        ],
        temperature=0.2,
    )
    resp = client.models.generate_content(model=REMOTE_MODEL, contents=command, config=cfg)
    return redact((resp.text or "Done.").strip())[:3500]


# ---------------------------------------------------------------------------
# Extensible WhatsApp Adapter Interface (Cloud API Webhook + Neonize)
# ---------------------------------------------------------------------------
class WhatsAppAdapter(abc.ABC):
    name: str = "whatsapp"

    @abc.abstractmethod
    async def start(self) -> None: ...

    @abc.abstractmethod
    async def stop(self) -> None: ...

    @abc.abstractmethod
    def status(self) -> str: ...

    @abc.abstractmethod
    async def send_text(self, to: str, text: str) -> None: ...

    @abc.abstractmethod
    async def send_image(self, to: str, data: bytes, caption: str = "") -> None: ...

    @abc.abstractmethod
    async def send_document(self, to: str, path: Path, caption: str = "") -> None: ...


class CloudAPIWhatsAppAdapter(WhatsAppAdapter):
    """Meta WhatsApp Cloud API adapter driven by `/remote/whatsapp/webhook` on token_server.py."""

    name = "cloud"

    def __init__(self, owner_number: str) -> None:
        self.owner_number = normalize_phone(owner_number)
        self._running = False

    def _creds(self) -> Tuple[str, str]:
        return (
            _get_secret("WHATSAPP_ACCESS_TOKEN"),
            _get_secret("WHATSAPP_PHONE_NUMBER_ID"),
        )

    def configured(self) -> bool:
        tok, phone_id = self._creds()
        return bool(self.owner_number and tok and phone_id)

    async def start(self) -> None:
        self._running = self.configured()

    async def stop(self) -> None:
        self._running = False

    def status(self) -> str:
        if not self.owner_number:
            return "unconfigured"
        if not self.configured():
            return "standby"
        return "online" if self._running else "standby"

    async def send_text(self, to: str, text: str) -> None:
        tok, phone_id = self._creds()
        if not tok or not phone_id:
            return
        url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": normalize_phone(to),
            "type": "text",
            "text": {"body": text[:3900]},
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            await client.post(url, headers={"Authorization": f"Bearer {tok}"}, json=payload)

    async def _upload_media(self, data: bytes, filename: str, mime: str) -> str:
        tok, phone_id = self._creds()
        url = f"https://graph.facebook.com/v21.0/{phone_id}/media"
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {tok}"},
                data={"messaging_product": "whatsapp", "type": mime},
                files={"file": (filename, data, mime)},
            )
            resp.raise_for_status()
            return str(resp.json().get("id") or "")

    async def download_media(self, media_id: str) -> Tuple[bytes, str]:
        tok, _ = self._creds()
        async with httpx.AsyncClient(timeout=30.0) as client:
            meta = await client.get(
                f"https://graph.facebook.com/v21.0/{media_id}",
                headers={"Authorization": f"Bearer {tok}"},
            )
            meta.raise_for_status()
            info = meta.json()
            media_url = str(info.get("url") or "")
            mime = str(info.get("mime_type") or "audio/ogg")
            blob = await client.get(media_url, headers={"Authorization": f"Bearer {tok}"})
            blob.raise_for_status()
            return blob.content, mime

    async def send_image(self, to: str, data: bytes, caption: str = "") -> None:
        tok, phone_id = self._creds()
        if not tok or not phone_id:
            return
        media_id = await self._upload_media(data, "nova_capture.jpg", "image/jpeg")
        if not media_id:
            return
        url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": normalize_phone(to),
            "type": "image",
            "image": {"id": media_id, "caption": caption[:1000]},
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            await client.post(url, headers={"Authorization": f"Bearer {tok}"}, json=payload)

    async def send_document(self, to: str, path: Path, caption: str = "") -> None:
        tok, phone_id = self._creds()
        if not tok or not phone_id:
            return
        blob = await asyncio.to_thread(path.read_bytes)
        media_id = await self._upload_media(blob, path.name, "application/octet-stream")
        if not media_id:
            return
        url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": normalize_phone(to),
            "type": "document",
            "document": {"id": media_id, "filename": path.name, "caption": caption[:1000]},
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            await client.post(url, headers={"Authorization": f"Bearer {tok}"}, json=payload)


class NeonizeWhatsAppAdapter(WhatsAppAdapter):
    """Optional local-session WhatsApp adapter backed by `neonize` (no public webhook)."""

    name = "neonize"

    def __init__(self, owner_number: str, on_message: Callable[[str, str], Awaitable[None]]) -> None:
        self.owner_number = normalize_phone(owner_number)
        self._on_message = on_message
        self._client: Any = None
        self._state = "standby"

    def available(self) -> bool:
        try:
            import importlib.util

            return importlib.util.find_spec("neonize") is not None
        except Exception:
            return False

    async def start(self) -> None:
        if not self.owner_number or not self.available():
            self._state = "standby"
            return
        self._state = "standby"

    async def stop(self) -> None:
        self._client = None
        self._state = "standby"

    def status(self) -> str:
        return self._state

    async def send_text(self, to: str, text: str) -> None:
        logger.debug("Neonize adapter standby; text to %s suppressed.", _mask_sender(to))

    async def send_image(self, to: str, data: bytes, caption: str = "") -> None:
        logger.debug("Neonize adapter standby; image to %s suppressed.", _mask_sender(to))

    async def send_document(self, to: str, path: Path, caption: str = "") -> None:
        logger.debug("Neonize adapter standby; document to %s suppressed.", _mask_sender(to))


def verify_whatsapp_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC. Fails closed when WHATSAPP_APP_SECRET is unset."""
    secret = _get_secret("WHATSAPP_APP_SECRET")
    if not secret:
        return os.getenv("NOVA_ALLOW_UNSIGNED_WEBHOOK", "").strip().lower() in ("1", "true", "yes")
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


# ---------------------------------------------------------------------------
# Unified Remote Bridge Orchestrator
# ---------------------------------------------------------------------------
class RemoteBridge:
    """Manages async Telegram long-polling and WhatsApp adapters cleanly."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tg_app: Any = None
        self._tg_status = "offline"
        self._wa_adapter: Optional[WhatsAppAdapter] = None
        self._running = False
        self._last_error = ""

    def credentials(self) -> Dict[str, str]:
        return {
            "tg_token": _get_secret("TELEGRAM_BOT_TOKEN"),
            "tg_owner": _get_secret("TELEGRAM_OWNER_ID", "TELEGRAM_ALLOWED_CHAT_ID"),
            "wa_owner": normalize_phone(_get_secret("WHATSAPP_OWNER_NUMBER")),
            "wa_token": _get_secret("WHATSAPP_ACCESS_TOKEN"),
            "wa_phone_id": _get_secret("WHATSAPP_PHONE_NUMBER_ID"),
            "wa_adapter": (_get_secret("WHATSAPP_ADAPTER") or "auto").lower(),
        }

    def is_configured(self) -> bool:
        c = self.credentials()
        tg_ok = bool(c["tg_token"] and c["tg_owner"])
        wa_ok = bool(c["wa_owner"] and c["wa_token"] and c["wa_phone_id"])
        return tg_ok or wa_ok

    def get_status(self) -> Dict[str, Any]:
        c = self.credentials()
        tg_cfg = bool(c["tg_token"] and c["tg_owner"])
        wa_cfg = bool(c["wa_owner"])
        wa_state = self._wa_adapter.status() if self._wa_adapter else ("standby" if wa_cfg else "offline")
        if self._tg_status == "online":
            tg_label = "Online"
        elif tg_cfg:
            tg_label = "Standby"
        else:
            tg_label = "Offline"
        wa_label = wa_state.title()
        return {
            "running": self._running,
            "telegram": self._tg_status if self._tg_status != "offline" else ("standby" if tg_cfg else "offline"),
            "telegramLabel": tg_label,
            "telegramConfigured": tg_cfg,
            "whatsapp": wa_state,
            "whatsappLabel": wa_label,
            "whatsappConfigured": wa_cfg,
            "error": self._last_error,
            "audit": get_audit_logs(limit=20),
        }

    def _broadcast_status(self) -> None:
        _post_hud_event({"type": "remote_status", "status": self.get_status()})

    def _is_tg_owner(self, chat_id: str, user_id: str = "") -> bool:
        owner = self.credentials()["tg_owner"]
        if not owner:
            return False
        return str(chat_id) == owner or (bool(user_id) and str(user_id) == owner)

    def _is_wa_owner(self, sender_phone: str) -> bool:
        owner = self.credentials()["wa_owner"]
        if not owner:
            return False
        return normalize_phone(sender_phone) == owner

    # --- Approval Dispatch ---
    async def _request_and_execute(
        self,
        *,
        channel: str,
        owner_key: str,
        action: str,
        summary: str,
        execute_fn: Callable[[], Awaitable[str]],
        send_prompt: Callable[[Dict[str, Any]], Awaitable[None]],
        send_reply: Callable[[str], Awaitable[None]],
    ) -> None:
        if classify_remote_risk(action) != "APPROVAL_REQUIRED":
            result = await execute_fn()
            record_audit(channel, owner_key, action, "ok", result[:160])
            await send_reply(result)
            return

        req = safety_gate.create_remote_approval(
            action=action,
            summary=summary,
            channel=channel,
            owner_key=owner_key,
            timeout_s=60.0,
        )
        record_audit(channel, owner_key, action, "pending", summary[:160])
        await send_prompt(req)
        approved = await safety_gate.wait_remote_approval(req["id"], timeout_s=60.0)
        if not approved:
            record_audit(channel, owner_key, action, "denied", f"Denied or timed out: {summary[:120]}")
            await send_reply(f"Cancelled '{action}' (denied or timed out).")
            return
        try:
            result = await execute_fn()
            record_audit(channel, owner_key, action, "approved", result[:160])
            await send_reply(result)
        except Exception as exc:
            err = redact(str(exc))[:200]
            record_audit(channel, owner_key, action, "error", err)
            await send_reply(f"Failed '{action}': {err}")

    # --- Shared Command Dispatcher ---
    async def _dispatch_text(
        self,
        *,
        channel: str,
        owner_key: str,
        text: str,
        send_text: Callable[[str], Awaitable[None]],
        send_image: Callable[[bytes, str], Awaitable[None]],
        send_doc: Callable[[Path, str], Awaitable[None]],
        send_approval_prompt: Callable[[Dict[str, Any]], Awaitable[None]],
    ) -> None:
        raw = (text or "").strip()
        if not raw:
            return

        # WhatsApp 4-digit OTP or deny reply
        if channel == "whatsapp":
            m_otp = _OTP_REPLY_RE.match(raw)
            if m_otp:
                resolved = safety_gate.resolve_remote_approval(
                    code=m_otp.group(1),
                    channel="whatsapp",
                    owner_key=owner_key,
                )
                if resolved:
                    await send_text(f"Approved '{resolved['action']}'. Executing...")
                    return
            if _DENY_REPLY_RE.match(raw):
                resolved = safety_gate.resolve_remote_approval(
                    approved=False,
                    channel="whatsapp",
                    owner_key=owner_key,
                )
                if resolved:
                    await send_text(f"Denied '{resolved['action']}'.")
                    return

        if _HELP_RE.match(raw):
            await send_text(
                "Nova Remote Control commands:\n"
                "- screenshot / webcam\n"
                "- send file <filename> (< 45 MB, Approval Required)\n"
                "- lock / restart / shutdown (Approval Required)\n"
                "- run terminal <cmd> / delete file <name> (Approval Required)\n"
                "- Voice notes (.ogg/.opus) or any natural language task (e.g. 'open VS Code', 'check battery and RAM', 'search Flipkart for wireless mouse')."
            )
            return

        if _STATUS_RE.match(raw):
            st = self.get_status()
            await send_text(f"Nova Remote: Telegram={st['telegramLabel']} | WhatsApp={st['whatsappLabel']}")
            record_audit(channel, owner_key, "status", "ok")
            return

        if _SCREENSHOT_RE.match(raw):
            try:
                from Tools.screen_analyzer import _get_active_window_title, is_sensitive_screen

                win_title = await asyncio.to_thread(_get_active_window_title)
                sensitive = is_sensitive_screen(win_title)
                if sensitive:
                    msg = f"Screenshot blocked by Privacy Shield ({sensitive})."
                    record_audit(channel, owner_key, "screenshot", "blocked", sensitive)
                    await send_text(msg)
                    return
                jpg = await asyncio.to_thread(_capture_screenshot_jpeg)
                await send_image(jpg, "Desktop screenshot")
                record_audit(channel, owner_key, "screenshot", "ok", f"{len(jpg)} bytes")
            except Exception as exc:
                msg = f"Screenshot failed: {redact(str(exc))}"
                record_audit(channel, owner_key, "screenshot", "error", msg)
                await send_text(msg)
            return

        if _WEBCAM_RE.match(raw):
            try:
                jpg = await asyncio.to_thread(_capture_webcam_jpeg)
                await send_image(jpg, "Webcam snapshot")
                record_audit(channel, owner_key, "webcam", "ok", f"{len(jpg)} bytes")
            except Exception as exc:
                msg = f"Webcam capture failed: {redact(str(exc))}"
                record_audit(channel, owner_key, "webcam", "error", msg)
                await send_text(msg)
            return

        # High-risk: send file
        m_file = _SEND_FILE_RE.match(raw)
        if m_file:
            query = m_file.group(1).strip()
            fp, err = await asyncio.to_thread(find_user_file, query)
            if fp is None:
                record_audit(channel, owner_key, "send_file", "blocked", err)
                await send_text(err)
                return
            size_mb = fp.stat().st_size / (1024 * 1024)

            async def _do_send_file() -> str:
                await send_doc(fp, f"{fp.name} ({size_mb:.2f} MB)")
                return f"Sent file '{fp.name}' ({size_mb:.2f} MB)."

            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="send_file",
                summary=f"Send '{fp.name}' ({size_mb:.2f} MB) to {channel.title()}",
                execute_fn=_do_send_file,
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        # High-risk: shutdown / restart / lock_pc
        if _SHUTDOWN_RE.search(raw):
            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="shutdown",
                summary="Shut down this Windows PC",
                execute_fn=lambda: asyncio.to_thread(_execute_power_action, "shutdown"),
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        if _RESTART_RE.search(raw):
            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="restart",
                summary="Restart this Windows PC",
                execute_fn=lambda: asyncio.to_thread(_execute_power_action, "restart"),
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        if _LOCK_RE.search(raw):
            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="lock_pc",
                summary="Lock Windows workstation",
                execute_fn=lambda: asyncio.to_thread(_execute_power_action, "lock_pc"),
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        # High-risk: run terminal
        m_term = _TERMINAL_RE.match(raw)
        if m_term:
            cmd = m_term.group(1).strip()
            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="run_terminal",
                summary=f"Execute terminal command: {redact(cmd)[:160]}",
                execute_fn=lambda: asyncio.to_thread(_execute_terminal, cmd),
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        # High-risk: delete file (resolve exact path before asking for approval)
        m_del = _DELETE_RE.search(raw)
        if m_del:
            target = m_del.group(1).strip()
            fp, err = await asyncio.to_thread(find_user_file, target)
            if fp is None:
                await send_text(err or f"No file found matching '{target[:100]}'.")
                record_audit(channel, owner_key, "delete_file", "not_found", target[:100])
                return

            async def _unlink_resolved(path: Path = fp) -> str:
                await asyncio.to_thread(path.unlink)
                return f"Deleted '{path.name}'."

            await self._request_and_execute(
                channel=channel,
                owner_key=owner_key,
                action="delete_file",
                summary=f"Delete file '{fp}'",
                execute_fn=_unlink_resolved,
                send_prompt=send_approval_prompt,
                send_reply=send_text,
            )
            return

        # Natural language routing via Gemini 2.5 Flash
        try:
            reply = await asyncio.to_thread(_route_via_gemini_sync, raw)
            record_audit(channel, owner_key, "command", "ok", raw[:100])
            await send_text(reply)
        except Exception as exc:
            err = f"Command failed: {redact(str(exc))[:220]}"
            record_audit(channel, owner_key, "command", "error", err)
            await send_text(err)

    # --- WhatsApp Webhook Handler (called by token_server.py) ---
    async def handle_whatsapp_webhook(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(self._wa_adapter, CloudAPIWhatsAppAdapter):
            wa_owner = self.credentials()["wa_owner"]
            if not wa_owner:
                return {"ok": True, "ignored": "not_configured"}
            self._wa_adapter = CloudAPIWhatsAppAdapter(wa_owner)
        adapter = self._wa_adapter
        entries = payload.get("entry") or []
        processed = 0
        for entry in entries:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for msg in value.get("messages") or []:
                    sender = normalize_phone(msg.get("from", ""))
                    if not self._is_wa_owner(sender):
                        logger.warning("Silently ignored unauthorized WhatsApp sender=%s", _mask_sender(sender))
                        record_audit("whatsapp", sender, "unauthorized", "ignored")
                        continue
                    processed += 1
                    mtype = str(msg.get("type") or "")
                    text = ""
                    if mtype == "text":
                        text = str((msg.get("text") or {}).get("body") or "")
                    elif mtype == "audio":
                        media_id = str((msg.get("audio") or {}).get("id") or "")
                        if media_id:
                            try:
                                blob, mime = await adapter.download_media(media_id)
                                text = await asyncio.to_thread(_transcribe_audio_sync, blob, mime)
                                if text:
                                    await adapter.send_text(sender, f"Heard: \"{text}\"")
                            except Exception as exc:
                                await adapter.send_text(sender, f"Voice note transcription failed: {redact(str(exc))[:140]}")
                                continue
                    if not text:
                        continue

                    async def _prompt(req: Dict[str, Any], _to: str = sender) -> None:
                        await adapter.send_text(
                            _to,
                            f"APPROVAL REQUIRED ({req['action']}): {req['summary']}\n"
                            f"Reply with 4-digit code {req['otp']} to approve, or 'deny' to cancel (60s).",
                        )

                    asyncio.create_task(
                        self._dispatch_text(
                            channel="whatsapp",
                            owner_key=sender,
                            text=text,
                            send_text=lambda t, _to=sender: adapter.send_text(_to, t),
                            send_image=lambda b, c, _to=sender: adapter.send_image(_to, b, c),
                            send_doc=lambda p, c, _to=sender: adapter.send_document(_to, p, c),
                            send_approval_prompt=_prompt,
                        )
                    )
        return {"ok": True, "processed": processed}

    # --- Telegram v21+ Async Long-Polling ---
    async def _start_telegram(self, token: str, owner_id: str) -> None:
        try:
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
            from telegram.ext import (  # type: ignore[import-not-found]
                Application,
                CallbackQueryHandler,
                ContextTypes,
                MessageHandler,
                filters,
            )
        except ImportError:
            self._tg_status = "standby"
            self._last_error = "python-telegram-bot not installed (pip install python-telegram-bot>=21.0)"
            logger.info("%s", self._last_error)
            return

        app = Application.builder().token(token).build()

        async def _on_text(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
            msg = update.effective_message
            chat = update.effective_chat
            user = update.effective_user
            if not msg or not chat:
                return
            cid = str(chat.id)
            uid = str(user.id) if user else ""
            if not self._is_tg_owner(cid, uid):
                logger.warning("Silently ignored unauthorized Telegram chat_id=%s", _mask_sender(cid))
                record_audit("telegram", cid, "unauthorized", "ignored")
                return

            async def _send_txt(t: str) -> None:
                await msg.reply_text(t[:4000])

            async def _send_img(data: bytes, caption: str) -> None:
                await msg.reply_photo(photo=io.BytesIO(data), caption=caption[:1000])

            async def _send_doc(fp: Path, caption: str) -> None:
                with fp.open("rb") as fh:
                    await msg.reply_document(document=fh, filename=fp.name, caption=caption[:1000])

            async def _send_prompt(req: Dict[str, Any]) -> None:
                kb = InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton("Approve", callback_data=f"remote_approve:{req['id']}"),
                            InlineKeyboardButton("Deny", callback_data=f"remote_deny:{req['id']}"),
                        ]
                    ]
                )
                await msg.reply_text(
                    f"Approval Required ({req['action']}):\n{req['summary']}\nExpires in 60s.",
                    reply_markup=kb,
                )

            asyncio.create_task(
                self._dispatch_text(
                    channel="telegram",
                    owner_key=owner_id,
                    text=msg.text or "",
                    send_text=_send_txt,
                    send_image=_send_img,
                    send_doc=_send_doc,
                    send_approval_prompt=_send_prompt,
                )
            )

        async def _on_voice(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
            msg = update.effective_message
            chat = update.effective_chat
            user = update.effective_user
            if not msg or not chat:
                return
            cid = str(chat.id)
            uid = str(user.id) if user else ""
            if not self._is_tg_owner(cid, uid):
                logger.warning("Silently ignored unauthorized Telegram voice chat_id=%s", _mask_sender(cid))
                record_audit("telegram", cid, "unauthorized", "ignored")
                return
            voice = msg.voice or msg.audio
            if not voice:
                return
            try:
                tg_file = await voice.get_file()
                blob = bytes(await tg_file.download_as_bytearray())
                mime = str(getattr(voice, "mime_type", None) or "audio/ogg")
                transcript = await asyncio.to_thread(_transcribe_audio_sync, blob, mime)
            except Exception as exc:
                await msg.reply_text(f"Voice note transcription failed: {redact(str(exc))[:160]}")
                return
            if not transcript:
                await msg.reply_text("Could not understand that voice note.")
                return
            await msg.reply_text(f"Heard: \"{transcript}\"")

            async def _send_txt(t: str) -> None:
                await msg.reply_text(t[:4000])

            async def _send_img(data: bytes, caption: str) -> None:
                await msg.reply_photo(photo=io.BytesIO(data), caption=caption[:1000])

            async def _send_doc(fp: Path, caption: str) -> None:
                with fp.open("rb") as fh:
                    await msg.reply_document(document=fh, filename=fp.name, caption=caption[:1000])

            async def _send_prompt(req: Dict[str, Any]) -> None:
                kb = InlineKeyboardMarkup(
                    [
                        [
                            InlineKeyboardButton("Approve", callback_data=f"remote_approve:{req['id']}"),
                            InlineKeyboardButton("Deny", callback_data=f"remote_deny:{req['id']}"),
                        ]
                    ]
                )
                await msg.reply_text(
                    f"Approval Required ({req['action']}):\n{req['summary']}\nExpires in 60s.",
                    reply_markup=kb,
                )

            asyncio.create_task(
                self._dispatch_text(
                    channel="telegram",
                    owner_key=owner_id,
                    text=transcript,
                    send_text=_send_txt,
                    send_image=_send_img,
                    send_doc=_send_doc,
                    send_approval_prompt=_send_prompt,
                )
            )

        async def _on_callback(update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
            query = update.callback_query
            chat = update.effective_chat
            user = update.effective_user
            if not query or not chat:
                return
            cid = str(chat.id)
            uid = str(user.id) if user else ""
            if not self._is_tg_owner(cid, uid):
                await query.answer()
                record_audit("telegram", cid, "unauthorized_cb", "ignored")
                return
            data = str(query.data or "")
            if data.startswith("remote_approve:"):
                req_id = data.split(":", 1)[1]
                resolved = safety_gate.resolve_remote_approval(req_id, approved=True, channel="telegram", owner_key=owner_id)
                await query.answer("Approved" if resolved else "Expired")
                if resolved:
                    await query.edit_message_text(f"Approved: {resolved['action']}")
            elif data.startswith("remote_deny:"):
                req_id = data.split(":", 1)[1]
                resolved = safety_gate.resolve_remote_approval(req_id, approved=False, channel="telegram", owner_key=owner_id)
                await query.answer("Denied" if resolved else "Expired")
                if resolved:
                    await query.edit_message_text(f"Denied: {resolved['action']}")

        app.add_handler(CallbackQueryHandler(_on_callback, pattern=r"^remote_(approve|deny):"))
        app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, _on_voice))
        app.add_handler(MessageHandler(filters.TEXT, _on_text))

        await app.initialize()
        await app.start()
        assert app.updater is not None
        await app.updater.start_polling(drop_pending_updates=True)
        self._tg_app = app
        self._tg_status = "online"
        self._last_error = ""
        record_audit("telegram", owner_id, "bridge_start", "ok", "Async long-polling online")

    async def start(self) -> Dict[str, Any]:
        c = self.credentials()
        self._last_error = ""

        # WhatsApp adapter selection
        if c["wa_owner"]:
            if c["wa_adapter"] == "neonize":
                self._wa_adapter = NeonizeWhatsAppAdapter(c["wa_owner"], lambda _s, _t: asyncio.sleep(0))
            else:
                self._wa_adapter = CloudAPIWhatsAppAdapter(c["wa_owner"])
            await self._wa_adapter.start()

        # Telegram long-polling
        if c["tg_token"] and c["tg_owner"] and self._tg_app is None:
            try:
                await self._start_telegram(c["tg_token"], c["tg_owner"])
            except Exception as exc:
                self._tg_status = "error"
                self._last_error = redact(str(exc))[:200]
                logger.warning("Telegram remote bridge start failed: %s", self._last_error)

        self._running = bool(
            self._tg_status == "online" or (self._wa_adapter and self._wa_adapter.status() == "online")
        )
        self._broadcast_status()
        return self.get_status()

    async def stop(self) -> Dict[str, Any]:
        if self._tg_app is not None:
            app = self._tg_app
            self._tg_app = None
            try:
                if app.updater is not None:
                    await app.updater.stop()
                await app.stop()
                await app.shutdown()
            except Exception as exc:
                logger.debug("Telegram shutdown warning: %s", exc)
        if self._wa_adapter is not None:
            try:
                await self._wa_adapter.stop()
            except Exception:
                pass
        self._tg_status = "offline"
        self._running = False
        self._broadcast_status()
        return self.get_status()


remote_bridge = RemoteBridge()
