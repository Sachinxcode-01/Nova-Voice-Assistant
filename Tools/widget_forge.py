"""Live Widget Forge — AI micro-widget generator, SQLite store & window spawner.

Generates self-contained, offline-ready HTML/CSS/vanilla-JS micro-widgets
(timers, countdowns, checklists, tables, or screen-cloned references),
persists them in Nova's shared SQLite database (`nova.db`, WAL mode), and
opens each widget in a staggered, isolated Chrome/Edge `--app=` window.
"""

from __future__ import annotations

import contextlib
import ctypes
import html as html_lib
import json
import logging
import os
import re
import subprocess
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx
from livekit.agents import function_tool

from Tools.nova_store import _LOCK as _DB_LOCK
from Tools.nova_store import connect as _db_connect

logger = logging.getLogger(__name__)

VALID_WIDGET_TYPES = ("timer", "countdown", "checklist", "table", "custom")
_WIDGET_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_STAGGER_STEP_X = 44
_STAGGER_STEP_Y = 38
_STAGGER_COLS = 5
_BASE_POS_X = 80
_BASE_POS_Y = 72
_DEFAULT_WIDTH = 340
_DEFAULT_HEIGHT = 260
_MAX_HTML_BYTES = 120_000

_GEMINI_MODEL = (
    os.getenv("NOVA_WIDGET_GEMINI_MODEL", "gemini-2.5-flash").strip()
    or "gemini-2.5-flash"
)
_GROQ_MODEL = (
    os.getenv("NOVA_WIDGET_GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    or "llama-3.3-70b-versatile"
)

# In-memory window registry and stagger counter protected by _WIN_LOCK so
# concurrent voice/UI launches never reuse identical coordinates.
_WIN_LOCK = threading.Lock()
_OPEN_WINDOWS: dict[str, subprocess.Popen[Any]] = {}
_SPAWN_INDEX = 0
_GENAI_CLIENT_LOCK = threading.Lock()
_GENAI_CLIENT_CACHE: dict[str, Any] = {"key": "", "client": None}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS forged_widgets (
    widget_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    widget_type TEXT NOT NULL,
    html_content TEXT NOT NULL,
    width INTEGER DEFAULT 340,
    height INTEGER DEFAULT 260,
    is_pinned INTEGER DEFAULT 1,
    created_at REAL NOT NULL
);
"""

_EXTERNAL_SCRIPT_RE = re.compile(
    r"<script\b[^>]*\bsrc\s*=\s*['\"]?(?:https?:|//)[^>]*>\s*</script\s*>",
    re.I | re.S,
)
_EXTERNAL_LINK_RE = re.compile(
    r"<link\b[^>]*\bhref\s*=\s*['\"]?(?:https?:|//)[^>]*/?>",
    re.I,
)
_CSS_IMPORT_RE = re.compile(
    r"@import\s+(?:url\s*\(\s*)?['\"]?(?:https?:|//)[^;'\")]*['\"]?\s*\)?\s*;",
    re.I,
)


def _open_db():
    """Open nova.db in WAL mode and guarantee the forged_widgets table exists."""
    con = _db_connect()
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(_SCHEMA_SQL)
    return con


def _bridge_url() -> str:
    env_url = os.getenv("NOVA_BRIDGE_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    host = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host == "0.0.0.0":
        host = "127.0.0.1"
    port = os.getenv("PORT", "8787").strip() or "8787"
    return f"http://{host}:{port}"


def _emit_bridge_event(event: dict[str, Any]) -> None:
    """Notify token_server's WebSocket hub so the HUD Widgets drawer refreshes live."""
    try:
        headers = {"Content-Type": "application/json"}
        ipc_tok = os.getenv("NOVA_IPC_TOKEN", "").strip()
        if ipc_tok:
            headers["X-Nova-IPC-Token"] = ipc_tok
        req = urllib.request.Request(
            f"{_bridge_url()}/agent/event",
            data=json.dumps(event).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.8):
            pass
    except Exception:
        # Bridge may not be running during standalone tests or CLI runs.
        pass


def is_valid_widget_id(widget_id: str) -> bool:
    return bool(widget_id and _WIDGET_ID_RE.match(widget_id))


def infer_widget_type(request: str, explicit_type: str = "auto") -> str:
    """Normalize explicit widget_type or infer it from the user's request text."""
    wtype = (explicit_type or "auto").strip().lower()
    if wtype in VALID_WIDGET_TYPES:
        return wtype
    low = (request or "").lower()
    if any(k in low for k in ("countdown", "count down", "days until", "deadline")):
        return "countdown"
    if any(
        k in low
        for k in ("timer", "pomodoro", "stopwatch", "alarm", "interval", "focus")
    ):
        return "timer"
    if any(
        k in low
        for k in (
            "checklist",
            "check list",
            "todo",
            "to-do",
            "task list",
            "tasks",
            "shopping list",
        )
    ):
        return "checklist"
    if any(
        k in low
        for k in (
            "table",
            "schedule",
            "timetable",
            "matrix",
            "sheet",
            "grid",
            "comparison",
        )
    ):
        return "table"
    return "custom"


def _strip_external_dependencies(raw_html: str) -> str:
    """Remove remote CDN script/stylesheet/import tags so widgets stay 100% offline."""
    cleaned = _EXTERNAL_SCRIPT_RE.sub("", raw_html or "")
    cleaned = _EXTERNAL_LINK_RE.sub("", cleaned)
    cleaned = _CSS_IMPORT_RE.sub("", cleaned)
    return cleaned.strip()


def _sanitize_widget_html(raw_html: str, title: str) -> str:
    """Strip code fences, drop external CDNs, and ensure a complete dark HTML document."""
    html_text = (raw_html or "").strip()
    if html_text.startswith("```"):
        html_text = re.sub(r"^```(?:html|htm)?\s*", "", html_text, flags=re.I)
        html_text = re.sub(r"\s*```$", "", html_text)
    html_text = _strip_external_dependencies(html_text)
    if not html_text:
        raise ValueError("Generated widget HTML was empty.")
    if len(html_text.encode("utf-8")) > _MAX_HTML_BYTES:
        raise ValueError("Generated widget HTML exceeded size limit.")

    # Inject a dark baseline wrapper if the model returned only a fragment.
    if "<html" not in html_text.lower():
        safe_title = html_lib.escape(title, quote=True)
        html_text = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{safe_title}</title>"
            "<style>"
            "html,body{margin:0;padding:12px;background:#0b0d12;color:#f3f4f6;"
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}"
            "</style></head><body>"
            f"{html_text}</body></html>"
        )
    return html_text


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Parse JSON from an LLM response (handling optional markdown code fences)."""
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
        txt = re.sub(r"\s*```$", "", txt)
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", txt, flags=re.S)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON widget object.")


def _clamp_dim(val: Any, default: int, lo: int = 240, hi: int = 960) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


# ---------------------------------------------------------------------------
# SQLite CRUD
# ---------------------------------------------------------------------------


def save_widget(
    *,
    title: str,
    widget_type: str,
    html_content: str,
    width: int = _DEFAULT_WIDTH,
    height: int = _DEFAULT_HEIGHT,
    is_pinned: int = 1,
    widget_id: Optional[str] = None,
) -> dict[str, Any]:
    """Persist a widget in `nova.db` (forged_widgets) and return its record."""
    wid = widget_id or f"wg_{uuid.uuid4().hex[:10]}"
    if not is_valid_widget_id(wid):
        raise ValueError(f"Invalid widget_id: {wid!r}")
    wtype = (
        widget_type
        if widget_type in VALID_WIDGET_TYPES
        else infer_widget_type(title, widget_type)
    )
    clean_title = (title or "Nova Widget").strip()[:80] or "Nova Widget"
    clean_html = _sanitize_widget_html(html_content, clean_title)
    w = _clamp_dim(width, _DEFAULT_WIDTH, lo=240, hi=960)
    h = _clamp_dim(height, _DEFAULT_HEIGHT, lo=180, hi=820)
    pinned = 1 if is_pinned else 0
    created_at = time.time()

    with _DB_LOCK, contextlib.closing(_open_db()) as con, con:
        con.execute(
            """
            INSERT OR REPLACE INTO forged_widgets
                (widget_id, title, widget_type, html_content, width, height, is_pinned, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (wid, clean_title, wtype, clean_html, w, h, pinned, created_at),
        )
    return {
        "widget_id": wid,
        "title": clean_title,
        "widget_type": wtype,
        "html_content": clean_html,
        "width": w,
        "height": h,
        "is_pinned": pinned,
        "created_at": created_at,
    }


def get_widget(widget_id: str) -> Optional[dict[str, Any]]:
    """Fetch a single widget including html_content, or None if absent."""
    if not is_valid_widget_id(widget_id):
        return None
    with _DB_LOCK, contextlib.closing(_open_db()) as con:
        row = con.execute(
            "SELECT widget_id, title, widget_type, html_content, width, height, is_pinned, created_at "
            "FROM forged_widgets WHERE widget_id = ?",
            (widget_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "widget_id": row[0],
        "title": row[1],
        "widget_type": row[2],
        "html_content": row[3],
        "width": int(row[4] or _DEFAULT_WIDTH),
        "height": int(row[5] or _DEFAULT_HEIGHT),
        "is_pinned": int(row[6] if row[6] is not None else 1),
        "created_at": float(row[7] or 0.0),
    }


def list_saved_widgets(include_html: bool = False) -> list[dict[str, Any]]:
    """List persisted widgets newest-first (metadata only by default for fast HUD loads)."""
    cols = (
        "widget_id, title, widget_type, width, height, is_pinned, created_at, html_content"
        if include_html
        else "widget_id, title, widget_type, width, height, is_pinned, created_at"
    )
    with _DB_LOCK, contextlib.closing(_open_db()) as con:
        rows = con.execute(
            f"SELECT {cols} FROM forged_widgets ORDER BY created_at DESC"
        ).fetchall()
    items: list[dict[str, Any]] = []
    for r in rows:
        entry: dict[str, Any] = {
            "widget_id": r[0],
            "title": r[1],
            "widget_type": r[2],
            "width": int(r[3] or _DEFAULT_WIDTH),
            "height": int(r[4] or _DEFAULT_HEIGHT),
            "is_pinned": int(r[5] if r[5] is not None else 1),
            "created_at": float(r[6] or 0.0),
        }
        if include_html:
            entry["html_content"] = r[7]
        items.append(entry)
    return items


def delete_widget(widget_id: str) -> bool:
    """Remove a widget row from nova.db and close its window if currently tracked."""
    if not is_valid_widget_id(widget_id):
        return False
    _terminate_tracked_window(widget_id)
    with _DB_LOCK, contextlib.closing(_open_db()) as con, con:
        cur = con.execute(
            "DELETE FROM forged_widgets WHERE widget_id = ?",
            (widget_id,),
        )
        deleted = cur.rowcount > 0
    if deleted:
        _emit_bridge_event(
            {"type": "widget_update", "mode": "deleted", "widget_id": widget_id}
        )
    return deleted


def set_widget_pinned(widget_id: str, is_pinned: bool) -> Optional[dict[str, Any]]:
    """Persist the pinned flag so the user's preference survives restarts."""
    if not is_valid_widget_id(widget_id):
        return None
    val = 1 if is_pinned else 0
    with _DB_LOCK, contextlib.closing(_open_db()) as con, con:
        cur = con.execute(
            "UPDATE forged_widgets SET is_pinned = ? WHERE widget_id = ?",
            (val, widget_id),
        )
        if cur.rowcount == 0:
            return None
    widget = get_widget(widget_id)
    if widget:
        _emit_bridge_event(
            {"type": "widget_update", "mode": "updated", "widget": _meta_only(widget)}
        )
    return widget


def find_widget(widget_id_or_title: str) -> Optional[dict[str, Any]]:
    """Find a widget by exact widget_id or case-insensitive title match."""
    needle = (widget_id_or_title or "").strip()
    if not needle:
        return None
    if is_valid_widget_id(needle):
        exact = get_widget(needle)
        if exact:
            return exact
    low = needle.lower()
    widgets = list_saved_widgets(include_html=False)
    for w in widgets:
        if w["title"].lower() == low:
            return get_widget(w["widget_id"])
    for w in widgets:
        if low in w["title"].lower():
            return get_widget(w["widget_id"])
    return None


def _meta_only(widget: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in widget.items() if k != "html_content"}


# ---------------------------------------------------------------------------
# LLM Widget Generation (Gemini 2.5 Flash primary, Groq fallback)
# ---------------------------------------------------------------------------

_WIDGET_SYSTEM_PROMPT = """You are Nova's Live Widget Forge engine.
Generate a compact, crisp, interactive, 100% OFFLINE micro-widget in pure HTML + CSS + vanilla JavaScript.

Respond with ONLY a valid JSON object matching this exact schema (no markdown commentary):
{
  "title": "Short 2-5 word widget title",
  "widget_type": "timer" | "countdown" | "checklist" | "table" | "custom",
  "width": 340,
  "height": 260,
  "html_content": "<!DOCTYPE html><html>...</html>"
}

Strict design & engineering rules for html_content:
- Dark HUD aesthetic matching Nova: background #0b0d12, subtle surfaces #12151f, crisp borders rgba(255,42,31,0.28), primary text #f3f4f6, muted text #9ca3af, crimson-amber accents (#ff2a1f, #f59e0b, #fbbf24).
- System fonts only (-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; 'Consolas', 'Courier New', monospace for tabular digits).
- ZERO external resources: NO CDN scripts, NO Google Fonts, NO external stylesheets, NO @import URLs, NO remote images, NO fetch/XMLHttpRequest calls.
- Because the widget runs inside `<iframe sandbox="allow-scripts">` (opaque origin), do NOT access window.parent, window.top, cookies, document.referrer, or localStorage (wrap any state only in JS memory variables).
- Make it genuinely interactive and responsive to the small window size with no unnecessary scrolling:
  * Timers / Pomodoro: compute remaining time from Date.now() deadlines so counting stays accurate across throttled tabs; include working Start/Pause/Reset buttons and a subtle progress bar or ring. Play a soft Web Audio beep on completion (guard with try/catch).
  * Countdowns: live days/hours/minutes/seconds readout with Start/Reset or editable target.
  * Checklists: clickable checkboxes with strikethrough completion, completion counter, and a small input to add new items.
  * Tables: clean zebra rows, compact padding, optional search/filter input or click-to-sort headers.
- Choose sensible width/height (timers ~320x250, checklists ~340x320, tables ~460x320).
"""

_VISION_CLONE_PROMPT = """You are Nova's Screen-to-Widget Cloner.
Inspect the attached screenshot crop carefully and convert the visible table, schedule, checklist, KPI card, or reference info into a clean, interactive dark-mode micro-widget.

Respond with ONLY a valid JSON object matching this exact schema:
{
  "title": "Short descriptive title",
  "widget_type": "table" | "checklist" | "timer" | "countdown" | "custom",
  "width": 440,
  "height": 320,
  "html_content": "<!DOCTYPE html><html>...</html>"
}

Rules for html_content:
- Preserve the exact visible text, numbers, columns, rows, or items accurately. Do not invent missing rows.
- Dark HUD styling: background #0b0d12, card surface #12151f, borders rgba(255,42,31,0.28), text #f3f4f6, accents #ff2a1f and #fbbf24.
- System fonts only, ZERO external CDNs/URLs/fonts/images, ZERO fetch calls.
- Do NOT touch window.parent, window.top, cookies, or localStorage (sandboxed opaque iframe).
- Add lightweight interactivity fitting the content (e.g., clickable checkboxes for checklists, search/sort for tables, copy-row click feedback).
"""


def _get_clean_env(name: str) -> str:
    val = os.getenv(name, "").strip()
    low = val.lower()
    if not val or any(
        m in low for m in ("placeholder", "your-", "changeme", "xxxxxxxx")
    ):
        return ""
    return val


def _get_genai_client(api_key: str):
    """Cache the google.genai Client per API key to skip TLS/client init overhead."""
    with _GENAI_CLIENT_LOCK:
        if (
            _GENAI_CLIENT_CACHE["client"] is not None
            and _GENAI_CLIENT_CACHE["key"] == api_key
        ):
            return _GENAI_CLIENT_CACHE["client"]
        from google import genai

        client = genai.Client(api_key=api_key, http_options={"timeout": 30000})
        _GENAI_CLIENT_CACHE["key"] = api_key
        _GENAI_CLIENT_CACHE["client"] = client
        return client


def _build_gemini_config(genai_types, *, system_instruction: str, temperature: float):
    """Disable Gemini 2.5 thinking tokens so micro-widgets generate in ~2-4s."""
    kwargs: dict[str, Any] = {
        "system_instruction": system_instruction,
        "temperature": temperature,
        "response_mime_type": "application/json",
        "max_output_tokens": 8192,
    }
    if "2.5" in _GEMINI_MODEL and hasattr(genai_types, "ThinkingConfig"):
        try:
            kwargs["thinking_config"] = genai_types.ThinkingConfig(thinking_budget=0)
        except Exception:
            pass
    return genai_types.GenerateContentConfig(**kwargs)


def _call_gemini_text(user_prompt: str) -> str:
    api_key = _get_clean_env("GOOGLE_API_KEY") or _get_clean_env("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is not configured.")
    from google.genai import types as genai_types

    client = _get_genai_client(api_key)
    resp = client.models.generate_content(
        model=_GEMINI_MODEL,
        contents=user_prompt,
        config=_build_gemini_config(
            genai_types,
            system_instruction=_WIDGET_SYSTEM_PROMPT,
            temperature=0.35,
        ),
    )
    text = (getattr(resp, "text", None) or "").strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return text


def _call_groq_text(user_prompt: str) -> str:
    api_key = _get_clean_env("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")
    with httpx.Client(timeout=httpx.Timeout(30.0, connect=6.0)) as client:
        resp = client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": _GROQ_MODEL,
                "messages": [
                    {"role": "system", "content": _WIDGET_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.35,
                "response_format": {"type": "json_object"},
                "max_tokens": 4096,
            },
        )
        resp.raise_for_status()
        data = resp.json()
    content = data["choices"][0]["message"]["content"]
    if not content:
        raise RuntimeError("Groq returned an empty response.")
    return str(content)


def _call_gemini_vision(png_bytes: bytes, title_hint: str) -> str:
    api_key = _get_clean_env("GOOGLE_API_KEY") or _get_clean_env("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY is required for screen-to-widget vision cloning."
        )
    from google.genai import types as genai_types

    client = _get_genai_client(api_key)
    prompt = f"Suggested title: {title_hint}\nConvert the attached cropped screen region into an interactive widget."
    resp = client.models.generate_content(
        model=_GEMINI_MODEL,
        contents=[
            genai_types.Part.from_bytes(data=png_bytes, mime_type="image/png"),
            prompt,
        ],
        config=_build_gemini_config(
            genai_types,
            system_instruction=_VISION_CLONE_PROMPT,
            temperature=0.2,
        ),
    )
    text = (getattr(resp, "text", None) or "").strip()
    if not text:
        raise RuntimeError("Gemini Vision returned an empty response.")
    return text


def _generate_widget_spec(request: str, widget_type: str = "auto") -> dict[str, Any]:
    """Call Gemini 2.5 Flash first, then fall back to Groq on error/missing key."""
    resolved_type = infer_widget_type(request, widget_type)
    user_prompt = (
        f"Widget request: {request.strip()}\n"
        f"Preferred widget_type: {resolved_type}\n"
        "Generate the complete interactive offline widget JSON now."
    )
    return _invoke_widget_llm(
        user_prompt, resolved_type, fallback_title=request.strip()[:48] or "Nova Widget"
    )


def _invoke_widget_llm(
    user_prompt: str, resolved_type: str, *, fallback_title: str
) -> dict[str, Any]:
    errors: list[str] = []
    for provider_name, fn in (("Gemini", _call_gemini_text), ("Groq", _call_groq_text)):
        try:
            raw = fn(user_prompt)
            spec = _extract_json_payload(raw)
            if not str(spec.get("html_content") or "").strip():
                raise ValueError(f"{provider_name} returned empty html_content.")
            spec.setdefault("widget_type", resolved_type)
            if spec["widget_type"] not in VALID_WIDGET_TYPES:
                spec["widget_type"] = resolved_type
            spec.setdefault("title", fallback_title)
            return spec
        except Exception as exc:
            logger.warning("Widget generation via %s failed: %s", provider_name, exc)
            errors.append(f"{provider_name}: {exc}")
    raise RuntimeError("Could not forge widget (" + " | ".join(errors) + ")")


def _build_forging_html(title: str) -> str:
    """Instant dark shimmer placeholder shown immediately while the LLM generates HTML."""
    safe_title = html_lib.escape(title, quote=True)
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{safe_title}</title>"
        "<style>"
        "html,body{margin:0;height:100%;display:grid;place-items:center;background:#0b0d12;"
        "color:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}"
        ".card{text-align:center;padding:18px 22px;border-radius:12px;"
        "background:#12151f;border:1px solid rgba(255,42,31,0.28);}"
        ".pulse{width:28px;height:28px;margin:0 auto 12px;border-radius:999px;"
        "border:2px solid rgba(251,191,36,0.25);border-top-color:#ff2a1f;"
        "animation:spin .8s linear infinite;}"
        ".title{font-size:13px;font-weight:600;color:#ffe8e4;margin-bottom:4px;}"
        ".sub{font-size:11px;color:#9ca3af;}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        "</style></head><body>"
        f"<div class='card'><div class='pulse'></div><div class='title'>Forging {safe_title}…</div>"
        "<div class='sub'>Live-updating this window as soon as it is ready</div></div>"
        "</body></html>"
    )


def _build_error_html(title: str, error_msg: str) -> str:
    safe_title = html_lib.escape(title, quote=True)
    safe_err = html_lib.escape(error_msg[:260], quote=True)
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<style>"
        "html,body{margin:0;height:100%;display:grid;place-items:center;background:#0b0d12;"
        "color:#fecaca;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;padding:14px;}"
        ".err{background:#1a0c0e;border:1px solid rgba(255,42,31,0.45);border-radius:10px;padding:14px;font-size:12px;}"
        "strong{display:block;color:#fbbf24;margin-bottom:6px;}"
        "</style></head><body>"
        f"<div class='err'><strong>Could not forge {safe_title}</strong>{safe_err}</div>"
        "</body></html>"
    )


# ---------------------------------------------------------------------------
# Multi-Monitor DPI-Aware Screen Capture (reuses Tools/screen_peeler.py)
# ---------------------------------------------------------------------------


def _capture_selected_region_png() -> Optional[bytes]:
    """Run screen_peeler's multi-monitor DPI-aware selector and return PNG bytes."""
    import io
    from Tools import screen_peeler

    screen_peeler._ensure_dpi_awareness()
    region = screen_peeler._select_screen_region()
    if region is None:
        return None
    left, top, right, bottom = region
    img = screen_peeler._capture_region(left, top, right, bottom)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Floating Chrome / Edge --app= Window Spawner
# ---------------------------------------------------------------------------


def _find_app_browser() -> tuple[Optional[str], str]:
    """Locate Chrome first, then Edge (matching nova_ui/nova_launcher.py)."""
    cands: list[tuple[str, str]] = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            cands.append(
                (
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                    "Chrome",
                )
            )
            cands.append(
                (
                    os.path.join(
                        base, "Microsoft", "Edge", "Application", "msedge.exe"
                    ),
                    "Edge",
                )
            )

    if os.name == "nt":
        try:
            import winreg

            for exe_name, label in (("chrome.exe", "Chrome"), ("msedge.exe", "Edge")):
                for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(
                            hive,
                            rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                        ) as k:
                            val, _ = winreg.QueryValueEx(k, None)
                            if val:
                                cands.append((val, label))
                    except OSError:
                        pass
        except Exception:
            pass

    for path, label in cands:
        if path and os.path.isfile(path):
            return path, label
    return None, ""


def _next_window_position(width: int, height: int) -> tuple[int, int]:
    """Compute staggered coordinates so multiple floating widgets never stack unseen."""
    global _SPAWN_INDEX
    with _WIN_LOCK:
        slot = _SPAWN_INDEX
        _SPAWN_INDEX += 1

    # Query primary screen dimensions to wrap cleanly before going off-screen.
    screen_w, screen_h = 1920, 1080
    if os.name == "nt":
        try:
            screen_w = int(ctypes.windll.user32.GetSystemMetrics(0)) or screen_w
            screen_h = int(ctypes.windll.user32.GetSystemMetrics(1)) or screen_h
        except Exception:
            pass

    col = slot % _STAGGER_COLS
    row = (slot // _STAGGER_COLS) % 4
    x = _BASE_POS_X + col * _STAGGER_STEP_X + row * 18
    y = _BASE_POS_Y + col * _STAGGER_STEP_Y + row * 24
    # Keep entire widget visible within primary monitor bounds.
    max_x = max(20, screen_w - width - 24)
    max_y = max(20, screen_h - height - 60)
    return (min(x, max_x), min(y, max_y))


def _widget_profile_dir(browser_name: str) -> str:
    """Isolated browser profile for widgets so window size/pos and storage stay separate from HUD."""
    base = (
        Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")))
        / "NovaVoiceAssistant"
    )
    profile = base / f"widget-{browser_name.lower() or 'browser'}-profile"
    profile.mkdir(parents=True, exist_ok=True)
    return str(profile)


def _open_widget_window(
    widget_id: str, width: int = _DEFAULT_WIDTH, height: int = _DEFAULT_HEIGHT
) -> bool:
    """Launch Chrome/Edge in `--app=` mode with staggered coordinates for the given widget."""
    if not is_valid_widget_id(widget_id):
        raise ValueError(f"Invalid widget_id: {widget_id!r}")

    browser_exe, browser_name = _find_app_browser()
    url = f"{_bridge_url()}/widget/{widget_id}"
    w = _clamp_dim(width, _DEFAULT_WIDTH, lo=240, hi=960)
    h = _clamp_dim(height, _DEFAULT_HEIGHT, lo=180, hi=820)
    pos_x, pos_y = _next_window_position(w, h)

    if not browser_exe:
        import webbrowser

        logger.warning(
            "Chrome/Edge not found; opening widget in default browser: %s", url
        )
        return bool(webbrowser.open(url))

    profile = _widget_profile_dir(browser_name)
    args = [
        browser_exe,
        f"--app={url}",
        f"--user-data-dir={profile}",
        f"--window-size={w},{h}",
        f"--window-position={pos_x},{pos_y}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        "--disable-features=Translate,MediaRouter",
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    with _WIN_LOCK:
        _OPEN_WINDOWS[widget_id] = proc
    return True


def _terminate_tracked_window(widget_id: str) -> bool:
    """Terminate a spawned widget window tracked in `_OPEN_WINDOWS`."""
    with _WIN_LOCK:
        proc = _OPEN_WINDOWS.pop(widget_id, None)
    if proc is None or proc.poll() is not None:
        return False
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=3.0,
            )
            return True
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=2.0)
        return True
    except Exception:
        try:
            proc.kill()
            return True
        except Exception:
            return False


def _close_window_by_title(title: str) -> bool:
    """Fallback close for widget windows spawned by another process (e.g. token_server vs agent)."""
    if not title:
        return False
    try:
        import pygetwindow as gw

        target = f"{title} — Nova Widget".lower()
        short = title.lower()
        for win in gw.getAllWindows():
            wtitle = (getattr(win, "title", "") or "").lower()
            if wtitle == target or ("nova widget" in wtitle and short in wtitle):
                win.close()
                return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# Core Operations (usable from HTTP routes, CLI, tests, and voice tools)
# ---------------------------------------------------------------------------


def create_placeholder_widget(
    request: str, widget_type: str = "auto", launch: bool = True
) -> dict[str, Any]:
    """Persist an instant shimmer placeholder and launch its window before the LLM returns."""
    req = (request or "").strip()
    if not req:
        raise ValueError("Widget request cannot be empty.")
    resolved_type = infer_widget_type(req, widget_type)
    title = req[:48].strip() or "Nova Widget"
    record = save_widget(
        title=title,
        widget_type=resolved_type,
        html_content=_build_forging_html(title),
        width=440 if resolved_type == "table" else _DEFAULT_WIDTH,
        height=320 if resolved_type in ("table", "checklist") else _DEFAULT_HEIGHT,
        is_pinned=1,
    )
    launched = False
    if launch:
        launched = _open_widget_window(
            record["widget_id"], record["width"], record["height"]
        )
    _emit_bridge_event(
        {
            "type": "widget_update",
            "mode": "created",
            "status": "forging",
            "widget": _meta_only(record),
        }
    )
    return {**record, "launched": launched}


def complete_widget_generation(
    widget_id: str,
    request: str,
    widget_type: str = "auto",
) -> dict[str, Any]:
    """Generate real HTML for an existing placeholder widget_id and broadcast live hot-swap."""
    existing = get_widget(widget_id)
    fallback_title = (
        existing["title"] if existing else request.strip()[:48]
    ) or "Nova Widget"
    try:
        spec = _generate_widget_spec(request, widget_type)
        record = save_widget(
            widget_id=widget_id,
            title=str(spec.get("title") or fallback_title),
            widget_type=str(
                spec.get("widget_type") or infer_widget_type(request, widget_type)
            ),
            html_content=str(spec.get("html_content") or ""),
            width=_clamp_dim(spec.get("width"), _DEFAULT_WIDTH),
            height=_clamp_dim(spec.get("height"), _DEFAULT_HEIGHT),
            is_pinned=existing["is_pinned"] if existing else 1,
        )
        _emit_bridge_event(
            {
                "type": "widget_update",
                "mode": "updated",
                "status": "ready",
                "has_html": True,
                "widget": _meta_only(record),
            }
        )
        return record
    except Exception as exc:
        err_record = save_widget(
            widget_id=widget_id,
            title=fallback_title,
            widget_type=existing["widget_type"]
            if existing
            else infer_widget_type(request, widget_type),
            html_content=_build_error_html(fallback_title, str(exc)),
            width=existing["width"] if existing else _DEFAULT_WIDTH,
            height=existing["height"] if existing else _DEFAULT_HEIGHT,
            is_pinned=existing["is_pinned"] if existing else 1,
        )
        _emit_bridge_event(
            {
                "type": "widget_update",
                "mode": "updated",
                "status": "error",
                "has_html": True,
                "widget": _meta_only(err_record),
            }
        )
        raise


def forge_widget_sync(
    request: str,
    widget_type: str = "auto",
    launch: bool = True,
    *,
    instant_placeholder: bool = False,
) -> dict[str, Any]:
    """Generate, save to nova.db, notify HUD, and optionally launch a floating widget.

    When `instant_placeholder=True`, the floating window opens immediately with a
    forging shimmer and hot-swaps in place over SSE once the LLM finishes.
    """
    req = (request or "").strip()
    if not req:
        raise ValueError("Widget request cannot be empty.")

    if instant_placeholder:
        placeholder = create_placeholder_widget(req, widget_type, launch=launch)
        record = complete_widget_generation(placeholder["widget_id"], req, widget_type)
        return {**record, "launched": placeholder["launched"]}

    spec = _generate_widget_spec(req, widget_type)
    record = save_widget(
        title=str(spec.get("title") or req[:48]),
        widget_type=str(spec.get("widget_type") or infer_widget_type(req, widget_type)),
        html_content=str(spec.get("html_content") or ""),
        width=_clamp_dim(spec.get("width"), _DEFAULT_WIDTH),
        height=_clamp_dim(spec.get("height"), _DEFAULT_HEIGHT),
        is_pinned=1,
    )
    launched = False
    if launch:
        launched = _open_widget_window(
            record["widget_id"], record["width"], record["height"]
        )
    _emit_bridge_event(
        {
            "type": "widget_update",
            "mode": "created",
            "status": "ready",
            "widget": _meta_only(record),
        }
    )
    return {**record, "launched": launched}


def refine_widget_sync(widget_id_or_title: str, instruction: str) -> dict[str, Any]:
    """Live-edit an existing widget in place and push its updated HTML over SSE."""
    clean_instr = (instruction or "").strip()
    if not clean_instr:
        raise ValueError("Update instruction cannot be empty.")
    existing = find_widget(widget_id_or_title)
    if not existing:
        raise KeyError(f"Widget not found: {widget_id_or_title}")

    user_prompt = (
        f"Existing widget title: {existing['title']}\n"
        f"Existing widget_type: {existing['widget_type']}\n"
        f"Existing dimensions: {existing['width']}x{existing['height']}\n"
        f"Existing html_content:\n{existing['html_content']}\n\n"
        f"Requested real-time modification: {clean_instr}\n"
        "Return the updated complete offline widget JSON preserving the dark HUD style."
    )
    spec = _invoke_widget_llm(
        user_prompt,
        existing["widget_type"],
        fallback_title=existing["title"],
    )
    updated = save_widget(
        widget_id=existing["widget_id"],
        title=str(spec.get("title") or existing["title"]),
        widget_type=str(spec.get("widget_type") or existing["widget_type"]),
        html_content=str(spec.get("html_content") or ""),
        width=_clamp_dim(spec.get("width"), existing["width"]),
        height=_clamp_dim(spec.get("height"), existing["height"]),
        is_pinned=existing["is_pinned"],
    )
    _emit_bridge_event(
        {
            "type": "widget_update",
            "mode": "updated",
            "status": "ready",
            "has_html": True,
            "widget": _meta_only(updated),
        }
    )
    return updated


def clone_screen_to_widget_sync(
    title: str = "Screen Widget", launch: bool = True
) -> Optional[dict[str, Any]]:
    """Capture a multi-monitor DPI-aware region via screen_peeler, convert via Gemini Vision, save, and launch."""
    png_bytes = _capture_selected_region_png()
    if png_bytes is None:
        return None
    raw = _call_gemini_vision(png_bytes, title)
    spec = _extract_json_payload(raw)
    clean_title = (
        title if title and title != "Screen Widget" else str(spec.get("title") or title)
    ).strip()
    record = save_widget(
        title=clean_title,
        widget_type=str(spec.get("widget_type") or "table"),
        html_content=str(spec.get("html_content") or ""),
        width=_clamp_dim(spec.get("width"), 440, lo=260, hi=960),
        height=_clamp_dim(spec.get("height"), 320, lo=200, hi=820),
        is_pinned=1,
    )
    launched = False
    if launch:
        launched = _open_widget_window(
            record["widget_id"], record["width"], record["height"]
        )
    _emit_bridge_event(
        {
            "type": "widget_update",
            "mode": "created",
            "status": "ready",
            "widget": _meta_only(record),
        }
    )
    return {**record, "launched": launched}


def reopen_widget_window(widget_id: str) -> dict[str, Any]:
    """Reopen a saved widget from nova.db in a floating window."""
    widget = get_widget(widget_id)
    if not widget:
        raise KeyError(f"Widget not found: {widget_id}")
    launched = _open_widget_window(
        widget["widget_id"], widget["width"], widget["height"]
    )
    return {**_meta_only(widget), "launched": launched}


# ---------------------------------------------------------------------------
# LiveKit Voice Tools (registered in agent.py)
# ---------------------------------------------------------------------------


@function_tool()
async def forge_widget(request: str, widget_type: str = "auto") -> str:
    """Create a live, offline-ready floating micro-widget (timer, countdown, checklist, table, or custom) and open it immediately with real-time hot-swap."""
    import asyncio

    try:
        res = await asyncio.to_thread(
            lambda: forge_widget_sync(
                request, widget_type, True, instant_placeholder=True
            )
        )
        status = "launched" if res.get("launched") else "saved"
        return (
            f"Widget '{res['title']}' ({res['widget_type']}, id={res['widget_id']}) "
            f"{status} at {res['width']}x{res['height']}."
        )
    except Exception as exc:
        logger.error("forge_widget failed: %s", exc)
        return f"Could not forge widget: {exc}"


@function_tool()
async def update_widget(widget_id_or_title: str, instruction: str) -> str:
    """Update an existing widget in place (e.g., change timer duration, add buttons, alter columns) and hot-reload its open window live."""
    import asyncio

    try:
        res = await asyncio.to_thread(
            refine_widget_sync, widget_id_or_title, instruction
        )
        return (
            f"Updated widget '{res['title']}' ({res['widget_type']}, id={res['widget_id']}) "
            "live in its open window."
        )
    except Exception as exc:
        logger.error("update_widget failed: %s", exc)
        return f"Could not update widget: {exc}"


@function_tool()
async def clone_screen_to_widget(title: str = "Pinned Reference") -> str:
    """Let the user drag-select a screen region and convert it into an interactive floating dark-mode widget using Gemini Vision."""
    import asyncio

    try:
        res = await asyncio.to_thread(clone_screen_to_widget_sync, title, True)
        if res is None:
            return "Screen widget capture cancelled."
        return (
            f"Cloned screen region into widget '{res['title']}' "
            f"({res['widget_type']}, id={res['widget_id']})."
        )
    except Exception as exc:
        logger.error("clone_screen_to_widget failed: %s", exc)
        return f"Could not clone screen region to widget: {exc}"


@function_tool()
async def list_widgets() -> str:
    """List all saved forged widgets stored in Nova's database."""
    import asyncio

    items = await asyncio.to_thread(list_saved_widgets, False)
    if not items:
        return (
            "No saved widgets yet. Ask me to forge a timer, checklist, or table widget."
        )
    lines = [
        f"- {w['title']} [{w['widget_type']}] (id: {w['widget_id']}, {w['width']}x{w['height']})"
        for w in items
    ]
    return f"Saved widgets ({len(items)}):\n" + "\n".join(lines)


@function_tool()
async def close_widget(widget_id_or_title: str) -> str:
    """Close a running floating widget window by its widget_id or title (keeps it saved in nova.db)."""
    import asyncio

    target = await asyncio.to_thread(find_widget, widget_id_or_title)
    if not target:
        return f"No widget found matching '{widget_id_or_title}'."
    wid = target["widget_id"]
    closed = await asyncio.to_thread(_terminate_tracked_window, wid)
    if not closed:
        closed = await asyncio.to_thread(_close_window_by_title, target["title"])
    if closed:
        return f"Closed widget '{target['title']}' (id={wid}). You can reopen it anytime from the Widgets drawer."
    return f"Widget '{target['title']}' (id={wid}) does not appear to be open right now, and remains saved."
