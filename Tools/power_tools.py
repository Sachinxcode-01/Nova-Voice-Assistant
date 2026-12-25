"""Group 3 Smart Desktop Power Tools for Nova:
- Smart Clipboard History (local SQLite in nova_store, skips secrets/OTPs/cards)
- Watch-on-Change Error Assistant (100% local Tesseract OCR on IDE/terminal windows only)
- Phone <-> PC Bridge (optional Telegram Bot poller with strict chat_id allowlist)
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional

import httpx
from livekit.agents import function_tool

from Tools.nova_store import connect, log_action, looks_secret, redact

logger = logging.getLogger("nova.power_tools")

_LOCK = threading.Lock()


# =============================================================================
# 1. SMART CLIPBOARD HISTORY (SQLite + secret skipping)
# =============================================================================


def _ensure_clipboard_table() -> None:
    with connect() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS clipboard_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hash TEXT UNIQUE,
                content TEXT,
                ts REAL
            )
            """
        )


def save_clipboard_entry(text: str, max_items: int = 50) -> bool:
    """Persist a non-secret clipboard snippet; returns False if skipped or duplicate."""
    clean = (text or "").strip()
    if len(clean) < 2 or len(clean) > 4000:
        return False
    if looks_secret(clean):
        return False
    safe = redact(clean)
    digest = hashlib.sha256(safe.encode("utf-8", errors="ignore")).hexdigest()[:24]
    _ensure_clipboard_table()
    with _LOCK, connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO clipboard_history (hash, content, ts) VALUES (?, ?, ?)",
            (digest, safe, time.time()),
        )
        con.execute(
            "DELETE FROM clipboard_history WHERE id NOT IN "
            "(SELECT id FROM clipboard_history ORDER BY ts DESC LIMIT ?)",
            (max_items,),
        )
    return True


def _query_clipboard_history(query: str = "", limit: int = 5) -> List[Dict[str, Any]]:
    _ensure_clipboard_table()
    capped = max(1, min(int(limit or 5), 25))
    q = (query or "").strip()
    with _LOCK, connect() as con:
        if q:
            rows = con.execute(
                "SELECT id, content, ts FROM clipboard_history WHERE content LIKE ? ORDER BY ts DESC LIMIT ?",
                (f"%{q}%", capped),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT id, content, ts FROM clipboard_history ORDER BY ts DESC LIMIT ?",
                (capped,),
            ).fetchall()
    return [{"id": r[0], "content": r[1], "ts": r[2]} for r in rows]


class ClipboardMonitor:
    """Lightweight daemon polling clipboard changes locally without network traffic."""

    def __init__(self, interval_s: float = 1.5) -> None:
        self.interval_s = max(0.5, interval_s)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_hash = ""

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="nova-clipboard-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        try:
            import pyperclip
        except Exception:
            return
        while not self._stop.is_set():
            try:
                txt = str(pyperclip.paste() or "")
                h = hashlib.sha256(txt.encode("utf-8", errors="ignore")).hexdigest()[:16]
                if txt.strip() and h != self._last_hash:
                    self._last_hash = h
                    save_clipboard_entry(txt)
            except Exception:
                pass
            self._stop.wait(self.interval_s)


clipboard_monitor = ClipboardMonitor()


@function_tool()
async def search_clipboard_history(query: str = "", limit: int = 5) -> str:
    """Search recent redacted clipboard history stored locally on this PC."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("clipboard history")
    rows = await asyncio.to_thread(_query_clipboard_history, query, limit)
    if not rows:
        return "No matching clipboard entries found."
    lines = []
    for idx, row in enumerate(rows, 1):
        preview = " ".join(row["content"].splitlines())[:110]
        lines.append(f"{idx}. {preview}")
    return "Clipboard history:\n" + "\n".join(lines)


@function_tool()
async def paste_clipboard_entry(index_or_query: str = "1") -> str:
    """Restore a saved clipboard entry (by 1-based number or keyword) and paste it."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("clipboard history")
    raw = (index_or_query or "1").strip()
    if raw.isdigit():
        rows = await asyncio.to_thread(_query_clipboard_history, "", int(raw))
        idx = int(raw) - 1
        target = rows[idx]["content"] if 0 <= idx < len(rows) else ""
    else:
        rows = await asyncio.to_thread(_query_clipboard_history, raw, 1)
        target = rows[0]["content"] if rows else ""
    if not target:
        return f"Could not find clipboard entry matching '{raw}'."
    try:
        import pyperclip
        from win32_input import safe_pyautogui as pyautogui

        await asyncio.to_thread(pyperclip.copy, target)
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "v")
        return f"Pasted saved entry: {target[:80]}"
    except Exception as exc:
        return f"Restored to clipboard (manual Ctrl+V needed): {exc}"


# =============================================================================
# 2. WATCH-ON-CHANGE ERROR ASSISTANT (local OCR only — zero cloud uploads)
# =============================================================================

_DEV_WINDOW_RE = re.compile(r"\b(visual studio code|vscode|powershell|terminal|cmd|python|node|pytest|cargo|bash|cursor)\b", re.I)
_ERROR_LINE_RE = re.compile(
    r"(Traceback \(most recent call last\)|(?:Syntax|Type|Value|Name|Key|Index|Import|ModuleNotFound|Attribute|Runtime|ZeroDivision)Error:"
    r"|ERROR\b|FAILED\b|Exception:|command not found)",
    re.I,
)


def _extract_error_snippet(ocr_text: str) -> Optional[str]:
    lines = [ln.strip() for ln in (ocr_text or "").splitlines() if ln.strip()]
    for idx, line in enumerate(lines):
        if _ERROR_LINE_RE.search(line):
            tail = " | ".join(lines[idx : idx + 3])
            return redact(tail)[:220]
    return None


class ErrorWatcher:
    """Watches IDE/terminal change-gated frames locally via Tesseract OCR and flags new errors."""

    def __init__(self, interval_s: float = 10.0) -> None:
        self.interval_s = max(2.0, interval_s)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_sig = ""
        self._last_error: Dict[str, Any] = {}
        self._last_encode_seen = -1
        self._last_thumb: Optional[bytes] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="nova-error-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def last_error(self) -> Dict[str, Any]:
        return dict(self._last_error)

    def _loop(self) -> None:
        try:
            import pytesseract
            from PIL import Image
            from Tools.screen_analyzer import get_screen_stream
        except Exception:
            return
        tess_default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.name == "nt" and os.path.exists(tess_default):
            pytesseract.pytesseract.tesseract_cmd = tess_default
        logging.getLogger("pytesseract").setLevel(logging.WARNING)

        while not self._stop.is_set():
            try:
                stream = get_screen_stream()
                encodes = stream.stats().get("encodes", 0)
                if encodes != self._last_encode_seen:
                    frame_pair = stream.get_frame()
                    if frame_pair is not None:
                        jpg_bytes, meta = frame_pair
                        title = str(meta.get("active_window") or "")
                        self._last_encode_seen = encodes
                        if _DEV_WINDOW_RE.search(title):
                            img = Image.open(io.BytesIO(jpg_bytes))
                            thumb = img.convert("L").resize((32, 18)).tobytes()
                            if self._last_thumb is not None:
                                avg_diff = sum(abs(a - b) for a, b in zip(thumb, self._last_thumb)) / len(thumb)
                                if avg_diff < 1.0:
                                    self._stop.wait(self.interval_s)
                                    continue
                            self._last_thumb = thumb
                            txt = pytesseract.image_to_string(img)
                            snippet = _extract_error_snippet(txt)
                            if snippet:
                                sig = hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:12]
                                if sig != self._last_sig:
                                    self._last_sig = sig
                                    self._last_error = {
                                        "window": title,
                                        "snippet": snippet,
                                        "detected_at": time.time(),
                                    }
                                    logger.info("[ErrorWatcher] Detected in '%s': %s", title, snippet)
            except Exception:
                pass
            self._stop.wait(self.interval_s)


error_watcher = ErrorWatcher()


@function_tool()
async def start_error_watcher() -> str:
    """Start local watch-on-change error monitoring for VS Code and terminal windows."""
    error_watcher.start()
    return "Started local error watcher for IDE and terminal windows."


@function_tool()
async def stop_error_watcher() -> str:
    """Stop local IDE/terminal error monitoring."""
    error_watcher.stop()
    return "Stopped error watcher."


@function_tool()
async def get_last_detected_error() -> str:
    """Return the latest error detected by the local watch-on-change error assistant."""
    info = error_watcher.last_error()
    if not info:
        return "No recent errors detected in your IDE or terminal."
    return f"Last error in '{info.get('window', '')}': {info.get('snippet', '')}"


# =============================================================================
# 3. PHONE <-> PC BRIDGE (Telegram Bot API with strict allowlist)
# =============================================================================


class TelegramPhoneBridge:
    """Optional Telegram Bot poller restricted strictly to `TELEGRAM_ALLOWED_CHAT_ID`."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset = 0
        self.last_status = "stopped"

    def _creds(self) -> tuple[str, str]:
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        allowed = os.getenv("TELEGRAM_ALLOWED_CHAT_ID", "").strip()
        return token, allowed

    def start(self) -> str:
        token, allowed = self._creds()
        if not token or not allowed:
            return "Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_CHAT_ID in .env first."
        if self._thread is not None and self._thread.is_alive():
            return "Telegram phone bridge is already running."
        self._stop.clear()
        self.last_status = "running"
        self._thread = threading.Thread(target=self._loop, name="nova-tg-bridge", daemon=True)
        self._thread.start()
        return "Telegram phone bridge started (allowlist enforced)."

    def stop(self) -> str:
        self._stop.set()
        self.last_status = "stopped"
        return "Telegram phone bridge stopped."

    def _handle_command(self, text: str) -> str:
        raw = (text or "").strip()
        low = raw.lower()
        if low == "/status":
            from Tools.time_volume_bright import get_system_status

            return asyncio.run(get_system_status())
        if low == "/lock":
            from Tools.pc_maintenance import lock_pc

            return asyncio.run(lock_pc())
        if low.startswith("/song "):
            from Tools.audio_studio import play_generated_song

            return asyncio.run(play_generated_song(raw[6:].strip()))
        if low.startswith("/remind "):
            from Tools.reminder import set_reminder

            return asyncio.run(set_reminder(raw[8:].strip(), time_duration="30 minutes"))
        if low.startswith("/note "):
            from Tools.memory_bank import remember_fact

            return asyncio.run(remember_fact(raw[6:].strip()))
        # Shared continuity control & handoff layer (away-from-home Telegram parity).
        if low.startswith("/vol "):
            from Tools.continuity_bridge import handle_control_action

            _, res = handle_control_action({"action": "volume", "value": raw[5:].strip()})
            return str(res.get("message") or res.get("error") or res)
        if low.startswith("/bright "):
            from Tools.continuity_bridge import handle_control_action

            _, res = handle_control_action({"action": "brightness", "value": raw[8:].strip()})
            return str(res.get("message") or res.get("error") or res)
        if low.startswith("/media "):
            from Tools.continuity_bridge import handle_control_action

            _, res = handle_control_action({"action": "media", "value": raw[7:].strip()})
            return str(res.get("message") or res.get("error") or res)
        if low == "/abort":
            from Tools.continuity_bridge import handle_control_action

            _, res = handle_control_action({"action": "abort"})
            return str(res.get("message") or res.get("error") or res)
        if low.startswith("/routine "):
            from Tools.continuity_bridge import handle_control_action

            _, res = handle_control_action({"action": "routine_run", "value": raw[9:].strip()})
            return str(res.get("message") or res.get("error") or res)
        if low == "/battery":
            from Tools.continuity_bridge import collect_status_snapshot

            snap = collect_status_snapshot()
            batt = snap.get("battery") or {}
            if not batt.get("available"):
                return f"Battery: AC / N/A | CPU: {snap.get('cpu_percent')}% | RAM: {snap.get('ram_percent')}%"
            chg = " (charging)" if batt.get("plugged") else ""
            return f"Battery: {batt.get('percent')}%{chg} | CPU: {snap.get('cpu_percent')}% | RAM: {snap.get('ram_percent')}%"
        if low.startswith("/clip "):
            clip_txt = raw[6:].strip()
            if looks_secret(clip_txt):
                return "Blocked: text looks like a secret, OTP, or card number."
            saved = save_clipboard_entry(clip_txt)
            return "Saved to redacted clipboard history." if saved else "Skipped clipboard entry."
        if low.startswith("/url "):
            from Tools.continuity_bridge import _is_safe_http_url, save_handoff_item

            url = raw[5:].strip()
            if not _is_safe_http_url(url) or looks_secret(url):
                return "Blocked: only non-secret http:// or https:// URLs allowed."
            item = save_handoff_item("phone_to_pc", "url", url, source_device="telegram")
            return f"Queued URL for PC (item #{item['id']})."
        if low == "/inbox":
            from Tools.continuity_bridge import list_handoff_items

            items = list_handoff_items(limit=5)
            if not items:
                return "Continuity inbox is empty."
            return "Recent handoff:\n" + "\n".join(
                f"#{it['id']} [{it['direction']}/{it['kind']}] {it['content'][:90]}" for it in items
            )
        return (
            "Commands: /status, /battery, /lock, /abort, /vol <0-100>, /bright <0-100>, "
            "/media <prev|playpause|next|mute>, /routine <name>, /url <http_url>, "
            "/clip <text>, /inbox, /song <name|spotify_url>, /remind <text>, /note <text>"
        )

    def _loop(self) -> None:
        token, allowed_chat = self._creds()
        base = f"https://api.telegram.org/bot{token}"
        with httpx.Client(timeout=30.0) as client:
            while not self._stop.is_set():
                try:
                    resp = client.get(
                        f"{base}/getUpdates",
                        params={"offset": self._offset, "timeout": 15},
                    )
                    if resp.status_code != 200:
                        self._stop.wait(5.0)
                        continue
                    for upd in (resp.json().get("result") or []):
                        self._offset = int(upd["update_id"]) + 1
                        msg = upd.get("message") or {}
                        chat_id = str((msg.get("chat") or {}).get("id", ""))
                        if chat_id != allowed_chat:
                            logger.warning("Blocked unauthorized Telegram chat_id=%s", chat_id)
                            continue
                        text = str(msg.get("text") or "").strip()
                        if not text:
                            continue
                        reply = self._handle_command(text)
                        log_action("telegram", "phone_bridge", {"cmd": text[:40]}, str(reply)[:120])
                        client.post(f"{base}/sendMessage", json={"chat_id": chat_id, "text": str(reply)[:3500]})
                except Exception as exc:
                    logger.debug("Telegram bridge poll skipped: %s", exc)
                    self._stop.wait(4.0)


telegram_bridge = TelegramPhoneBridge()


@function_tool()
async def start_telegram_bridge() -> str:
    """Start the allowlisted Telegram phone-to-PC command bridge."""
    return telegram_bridge.start()


@function_tool()
async def stop_telegram_bridge() -> str:
    """Stop the Telegram phone-to-PC command bridge."""
    return telegram_bridge.stop()


@function_tool()
async def telegram_bridge_status() -> str:
    """Check whether the Telegram phone-to-PC bridge is running and configured."""
    token, allowed = telegram_bridge._creds()
    configured = bool(token and allowed)
    return f"Telegram bridge: {telegram_bridge.last_status} (configured={configured})."
