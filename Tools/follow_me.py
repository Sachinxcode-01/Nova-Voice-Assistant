"""Follow Me — one-command cross-device context handoff when leaving your PC.

Packages your current PC context and pushes it to your paired phone over Nova's
existing LAN Continuity Bridge (secret-redacted, Privacy-Shield protected):
1. Pauses PC media (optional, default True).
2. Captures active window title + any safe URL from clipboard + optional note.
3. Attaches a Privacy-Shield-checked screenshot (optional, default True).
4. Adds a clickable Google Maps directions link when `destination` is given.
5. Optionally locks the PC (`lock_after=True`).
"""

from __future__ import annotations

import asyncio
import logging
import urllib.parse
from datetime import datetime
from typing import List

from livekit.agents import function_tool

from Tools.nova_store import log_action, looks_secret, redact
from safety_gate import safety_gate

logger = logging.getLogger("nova.follow_me")


def _safe_clipboard_url() -> str:
    """Return an http(s) URL from clipboard only if it contains no secrets/OTPs."""
    try:
        import pyperclip

        raw = (pyperclip.paste() or "").strip()
    except Exception:
        return ""
    if not raw or len(raw) > 2000 or looks_secret(raw):
        return ""
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in ("http", "https") and parsed.netloc and " " not in raw:
        return raw
    return ""


def _pause_pc_media_sync() -> bool:
    """Send a benign Windows media pause key when media might be playing."""
    try:
        import os

        if os.name == "nt":
            import ctypes

            VK_MEDIA_PLAY_PAUSE = 0xB3
            ctypes.windll.user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
            ctypes.windll.user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 2, 0)
            return True
    except Exception as exc:
        logger.debug("Media pause skipped: %s", exc)
    return False


def _maps_directions_url(destination: str) -> str:
    encoded = urllib.parse.quote_plus(destination.strip())
    return f"https://www.google.com/maps/dir/?api=1&destination={encoded}"


def _active_window_title() -> str:
    try:
        from Tools.continuity_bridge import _get_active_window_title

        return (_get_active_window_title() or "").strip()
    except Exception:
        return ""


@function_tool()
async def follow_me_handoff(
    destination: str = "",
    note: str = "",
    pause_media: bool = True,
    send_screenshot: bool = True,
    lock_after: bool = False,
) -> str:
    """
    One-command 'I'm heading out' handoff: pauses PC media, pushes your active
    window, safe clipboard URL, note, optional Privacy-Shield screenshot, and
    optional Google Maps directions link to your paired phone via Continuity Bridge.

    Args:
        destination: Optional destination for a clickable Google Maps route link
        note: Optional short reminder/note to pick up on your phone
        pause_media: Pause PC media playback (default True)
        send_screenshot: Push a Privacy-Shield-checked screenshot (default True)
        lock_after: Lock the Windows PC after pushing context (default False)
    """
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("Follow Me phone handoff")
    if safety_gate.abort_event.is_set():
        return "⛔ Aborted by safety kill switch (Esc × 2)."
    mode = safety_gate.get_mode()
    if mode in ("dry-run", "guide"):
        return f"🧪 [{mode.upper()}] Would hand off active PC context to phone (no action taken)."

    from Tools.continuity_bridge import (
        _capture_screenshot_for_phone,
        _save_handoff_item,
    )

    done: List[str] = []
    win_title = await asyncio.to_thread(_active_window_title)
    clip_url = await asyncio.to_thread(_safe_clipboard_url)
    clean_note = redact((note or "").strip())

    if pause_media:
        if await asyncio.to_thread(_pause_pc_media_sync):
            done.append("paused PC media")

    stamp = datetime.now().strftime("%I:%M %p").lstrip("0")
    card_lines = [f"Follow Me handoff ({stamp})"]
    if win_title:
        card_lines.append(f"Open on PC: {redact(win_title)[:120]}")
    if clean_note:
        card_lines.append(f"Note: {clean_note[:300]}")
    if clip_url:
        card_lines.append(f"Link: {clip_url}")
    card_text = "\n".join(card_lines)

    await asyncio.to_thread(
        _save_handoff_item,
        "pc_to_phone",
        "text",
        card_text,
        source_device="follow_me",
    )
    done.append("pushed context card")

    if clip_url:
        await asyncio.to_thread(
            _save_handoff_item,
            "pc_to_phone",
            "url",
            clip_url,
            source_device="follow_me",
        )
        done.append("pushed clipboard URL")

    dest = (destination or "").strip()
    if dest:
        route_url = _maps_directions_url(dest)
        await asyncio.to_thread(
            _save_handoff_item,
            "pc_to_phone",
            "url",
            route_url,
            source_device="follow_me",
        )
        done.append(f"pushed Maps route to {dest}")

    if send_screenshot:
        shot = await asyncio.to_thread(_capture_screenshot_for_phone, "follow_me")
        if shot.get("ok"):
            done.append("attached screenshot")
        elif shot.get("privacy_blocked"):
            done.append("skipped screenshot (Privacy Shield)")
        else:
            done.append("screenshot unavailable")

    if lock_after:
        try:
            import ctypes
            import os

            if os.name == "nt":
                ctypes.windll.user32.LockWorkStation()
                done.append("locked PC")
        except Exception as exc:
            logger.debug("PC lock skipped: %s", exc)

    log_action("voice", "follow_me_handoff", {"dest": dest[:40], "lock": lock_after}, ", ".join(done))
    return "✅ Follow Me ready on your phone: " + ", ".join(done) + "."


_KNOWN_WORKSPACE_APPS: tuple[tuple[str, str], ...] = (
    ("visual studio code", "vscode"),
    ("vs code", "vscode"),
    ("chrome", "chrome"),
    ("edge", "edge"),
    ("firefox", "firefox"),
    ("notepad", "notepad"),
    ("powershell", "powershell"),
    ("windows terminal", "terminal"),
    ("spotify", "spotify"),
    ("discord", "discord"),
    ("telegram", "telegram"),
    ("antigravity", "antigravity"),
)


def _ensure_workspace_table() -> None:
    import contextlib

    from Tools.nova_store import _LOCK, connect

    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_snapshots (
                name TEXT PRIMARY KEY,
                apps_json TEXT NOT NULL,
                titles_json TEXT NOT NULL,
                url TEXT DEFAULT '',
                note TEXT DEFAULT '',
                updated_ts REAL NOT NULL
            )
            """
        )


def _collect_open_apps() -> tuple[list[str], list[str]]:
    """Return (matched_app_names, redacted_window_titles) for visible desktop windows."""
    titles: list[str] = []
    apps: list[str] = []
    seen_apps: set[str] = set()
    try:
        import pygetwindow as gw

        for win in gw.getAllWindows():
            title = redact(str(getattr(win, "title", "") or "")).strip()
            if not title or len(title) < 2:
                continue
            titles.append(title[:140])
            low = title.lower()
            for marker, app_name in _KNOWN_WORKSPACE_APPS:
                if marker in low and app_name not in seen_apps:
                    seen_apps.add(app_name)
                    apps.append(app_name)
    except Exception as exc:
        logger.debug("Workspace window scan skipped: %s", exc)
    return apps[:12], titles[:20]


@function_tool()
async def save_workspace_snapshot(name: str, note: str = "") -> str:
    """Save the current open apps, window titles, and safe clipboard URL as a workspace snapshot."""
    import contextlib
    import json
    import time

    from Tools.nova_store import _LOCK, connect

    key = " ".join((name or "").split()).strip().lower()[:60]
    if not key:
        return "Please give a name for this workspace snapshot."
    _ensure_workspace_table()
    apps, titles = await asyncio.to_thread(_collect_open_apps)
    clip_url = _safe_clipboard_url()
    clean_note = redact(note or "").strip()[:240]
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO workspace_snapshots (name, apps_json, titles_json, url, note, updated_ts) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                key,
                json.dumps(apps, ensure_ascii=False),
                json.dumps(titles, ensure_ascii=False),
                clip_url,
                clean_note,
                time.time(),
            ),
        )
    log_action("workspace", "save_workspace_snapshot", {"name": key, "apps": len(apps)}, "saved")
    app_txt = ", ".join(apps) if apps else "no matched apps"
    return f"Saved workspace snapshot '{key}' ({app_txt}, {len(titles)} window title(s))."


@function_tool()
async def restore_workspace_snapshot(name: str) -> str:
    """Restore a previously saved visual workspace snapshot (reopens recognized apps and safe URL)."""
    import contextlib
    import json
    import webbrowser

    from Tools.nova_store import _LOCK, connect
    from safety_gate import is_aborted

    key = " ".join((name or "").split()).strip().lower()[:60]
    if not key:
        return "Tell me which workspace snapshot name to restore."
    _ensure_workspace_table()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute(
            "SELECT apps_json, url, note FROM workspace_snapshots WHERE name = ?", (key,)
        ).fetchone()
    if not row:
        return f"Workspace snapshot '{key}' not found."
    apps = json.loads(row[0] or "[]")
    url = str(row[1] or "").strip()
    note = str(row[2] or "").strip()
    restored: list[str] = []
    if apps:
        from Tools.open_app import open_app

        for app in apps:
            if is_aborted():
                restored.append("stopped (abort active)")
                break
            try:
                await open_app(str(app))
                restored.append(str(app))
            except Exception as exc:
                logger.debug("Could not reopen %s: %s", app, exc)
    if url.lower().startswith(("http://", "https://")) and not is_aborted():
        webbrowser.open_new_tab(url)
        restored.append(url)
    log_action("workspace", "restore_workspace_snapshot", {"name": key}, f"restored={len(restored)}")
    note_txt = f" Note: {note}" if note else ""
    return f"Restored workspace '{key}': {', '.join(restored) or 'nothing to reopen'}.{note_txt}"
