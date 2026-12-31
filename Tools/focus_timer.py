"""Focus / Deep-Work Session Coach with SQLite history & floating countdown widget."""

from __future__ import annotations

import contextlib
import html as html_lib
import time
from datetime import datetime
from typing import Optional

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action

_FOCUS_SCHEMA = """
CREATE TABLE IF NOT EXISTS focus_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    target_minutes INTEGER NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    completed INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);
"""


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_FOCUS_SCHEMA)


def _play_cue_safe(cue: str) -> None:
    try:
        from Tools.sound_cues import play_cue

        play_cue(cue, respect_night_mode=True)
    except Exception:
        pass


def _build_focus_widget_html(label: str, end_epoch_ms: int, total_min: int) -> str:
    safe_label = html_lib.escape(label or "Deep Work")
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Focus: {safe_label}</title>"
        "<style>"
        "*{box-sizing:border-box}body{margin:0;padding:18px;background:#0d1117;color:#e6edf3;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;text-align:center}"
        ".lbl{font-size:13px;color:#8b949e;margin-bottom:6px;letter-spacing:.3px}"
        ".tm{font-size:46px;font-weight:700;font-variant-numeric:tabular-nums;color:#58a6ff;margin:4px 0}"
        ".bar{width:100%;max-width:260px;height:6px;background:#21262d;border-radius:999px;overflow:hidden;margin-top:10px}"
        ".fill{height:100%;background:#3fb950;width:0%;transition:width .5s linear}"
        ".st{font-size:12px;color:#8b949e;margin-top:10px}"
        "</style></head><body>"
        f"<div class='lbl'>{safe_label} ({total_min}m)</div>"
        "<div class='tm' id='tm'>--:--</div>"
        "<div class='bar'><div class='fill' id='fill'></div></div>"
        "<div class='st' id='st'>Stay locked in.</div>"
        "<script>"
        f"const end={end_epoch_ms};const total={total_min * 60000};"
        "function tick(){"
        "const rem=Math.max(0,end-Date.now());"
        "const s=Math.ceil(rem/1000);"
        "const m=Math.floor(s/60),sec=s%60;"
        "document.getElementById('tm').textContent=String(m).padStart(2,'0')+':'+String(sec).padStart(2,'0');"
        "const pct=Math.min(100,Math.max(0,((total-rem)/total)*100));"
        "document.getElementById('fill').style.width=pct+'%';"
        "if(rem<=0){document.getElementById('st').textContent='Session complete! Take a short break.';return;}"
        "setTimeout(tick,500);"
        "}tick();"
        "</script></body></html>"
    )


def _active_session() -> Optional[tuple[int, str, int, float]]:
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute(
            "SELECT id, label, target_minutes, started_at FROM focus_sessions "
            "WHERE completed = 0 AND ended_at IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return None
    return int(row[0]), str(row[1]), int(row[2]), float(row[3])


@function_tool()
async def start_focus_session(
    minutes: int = 25, label: str = "Deep Work", open_widget: bool = True
) -> str:
    """Start a timed focus/Pomodoro session with history tracking and optional floating widget."""
    mins = max(1, min(int(minutes or 25), 180))
    clean_label = (label or "Deep Work").strip()[:80] or "Deep Work"
    now = time.time()
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "UPDATE focus_sessions SET ended_at = ?, completed = 0 "
            "WHERE completed = 0 AND ended_at IS NULL",
            (now,),
        )
        cur = con.execute(
            "INSERT INTO focus_sessions (label, target_minutes, started_at, completed) "
            "VALUES (?, ?, ?, 0)",
            (clean_label, mins, now),
        )
        sid = int(cur.lastrowid)

    _play_cue_safe("listen_start")
    widget_note = ""
    if open_widget:
        try:
            from Tools.widget_forge import reopen_widget_window, save_widget

            html = _build_focus_widget_html(clean_label, int((now + mins * 60) * 1000), mins)
            save_widget(
                title=f"Focus: {clean_label}",
                widget_type="timer",
                html_content=html,
                width=320,
                height=220,
                is_pinned=1,
                widget_id="focus_timer_live",
            )
            launched = bool(reopen_widget_window("focus_timer_live").get("launched"))
            widget_note = " Floating timer opened." if launched else " Timer widget saved."
        except Exception:
            widget_note = ""

    log_action("voice", "start_focus_session", {"id": sid, "mins": mins, "label": clean_label}, "ok")
    return f"Focus session #{sid} started: '{clean_label}' for {mins} minute(s).{widget_note}"


@function_tool()
async def focus_session_status() -> str:
    """Check active focus session time remaining and today's completed focus minutes."""
    _ensure_table()
    active = _active_session()
    day_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute(
            "SELECT COUNT(*), COALESCE(SUM(target_minutes), 0) FROM focus_sessions "
            "WHERE completed = 1 AND started_at >= ?",
            (day_start,),
        ).fetchone()
    done_cnt, done_mins = int(row[0] or 0), int(row[1] or 0)
    if not active:
        return f"No active focus session. Today completed: {done_cnt} session(s) ({done_mins} min)."
    sid, label, mins, started_at = active
    elapsed = max(0.0, time.time() - started_at)
    rem_s = max(0, int(mins * 60 - elapsed))
    return (
        f"Active focus #{sid}: '{label}' — {rem_s // 60}m {rem_s % 60}s left of {mins}m. "
        f"Today completed: {done_cnt} session(s) ({done_mins} min)."
    )


@function_tool()
async def finish_focus_session(notes: str = "") -> str:
    """Complete the active focus session and record optional wrap-up notes."""
    active = _active_session()
    if not active:
        return "No active focus session to finish."
    sid, label, mins, started_at = active
    now = time.time()
    actual_min = max(1, int(round((now - started_at) / 60.0)))
    clean_notes = (notes or "").strip()[:300]
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "UPDATE focus_sessions SET ended_at = ?, completed = 1, notes = ? WHERE id = ?",
            (now, clean_notes, sid),
        )
    _play_cue_safe("night_settle")
    log_action("voice", "finish_focus_session", {"id": sid, "actual_min": actual_min}, "ok")
    suffix = f" Notes: {clean_notes}" if clean_notes else ""
    return f"Completed focus session #{sid} ('{label}', ~{actual_min}m / {mins}m target).{suffix}"
