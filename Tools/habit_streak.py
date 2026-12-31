"""Voice Habit & Streak Tracker stored in nova.db with optional 7-day SVG widget."""

from __future__ import annotations

import contextlib
import html as html_lib
import re
import time
from datetime import date, timedelta
from typing import Optional

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action

_HABIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_habit_logs (
    habit_id INTEGER NOT NULL,
    day_iso TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (habit_id, day_iso),
    FOREIGN KEY (habit_id) REFERENCES personal_habits(id) ON DELETE CASCADE
);
"""


def _ensure_tables() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_HABIT_SCHEMA)


def _norm_name(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").strip().lower())[:50]


def _compute_habit_streaks(done_days: set[date], *, today: Optional[date] = None) -> tuple[int, int, bool]:
    ref = today or date.today()
    done_today = ref in done_days
    cursor = ref if done_today else (ref - timedelta(days=1))
    cur = 0
    while cursor in done_days:
        cur += 1
        cursor -= timedelta(days=1)

    longest = 0
    run = 0
    prev: Optional[date] = None
    for d in sorted(done_days):
        if prev is not None and (d - prev).days == 1:
            run += 1
        else:
            run = 1
        if run > longest:
            longest = run
        prev = d
    return cur, longest, done_today


def _load_habit_rows() -> list[tuple[int, str, set[date]]]:
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con:
        habits = con.execute("SELECT id, name FROM personal_habits ORDER BY name ASC").fetchall()
        logs = con.execute("SELECT habit_id, day_iso FROM personal_habit_logs WHERE done = 1").fetchall()
    by_id: dict[int, set[date]] = {}
    for hid, day_iso in logs:
        try:
            d = date.fromisoformat(str(day_iso))
        except ValueError:
            continue
        by_id.setdefault(int(hid), set()).add(d)
    return [(int(hid), str(name), by_id.get(int(hid), set())) for hid, name in habits]


def _build_habits_widget_html(rows: list[tuple[int, str, set[date]]], *, today: Optional[date] = None) -> str:
    ref = today or date.today()
    days = [ref - timedelta(days=offset) for offset in range(6, -1, -1)]
    headers = "".join(f"<th>{d.strftime('%a')[0]}</th>" for d in days)
    body_rows = []
    for _, name, done_set in rows:
        cur, _, _ = _compute_habit_streaks(done_set, today=ref)
        cells = "".join(
            f"<td><span class='dot {'on' if d in done_set else ''}' title='{d.isoformat()}'></span></td>"
            for d in days
        )
        body_rows.append(
            f"<tr><td class='nm'>{html_lib.escape(name.title())}</td>{cells}<td class='sk'>{cur}d</td></tr>"
        )
    table = (
        f"<table><thead><tr><th>Habit</th>{headers}<th>Streak</th></tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody></table>"
        if body_rows
        else "<p style='color:#8b949e'>No habits tracked yet.</p>"
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Habit Tracker</title><style>"
        "body{margin:0;padding:14px;background:#0d1117;color:#e6edf3;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:13px}"
        "h1{font-size:15px;margin:0 0 10px;color:#58a6ff}"
        "table{width:100%;border-collapse:collapse}th,td{padding:6px 4px;text-align:center}"
        "th{font-size:11px;color:#8b949e}.nm{text-align:left;font-weight:500}.sk{color:#39d353;font-weight:700}"
        ".dot{display:inline-block;width:13px;height:13px;border-radius:3px;background:#21262d}"
        ".dot.on{background:#39d353}"
        "</style></head><body><h1>7-Day Habit Streaks</h1>"
        f"{table}</body></html>"
    )


@function_tool()
async def track_habit(name: str, action: str = "log") -> str:
    """Log, add, undo today's check-in, or delete a personal daily habit."""
    clean = _norm_name(name)
    if not clean:
        return "Habit name cannot be empty."
    act = (action or "log").strip().lower()
    _ensure_tables()
    today_iso = date.today().isoformat()

    with _LOCK, contextlib.closing(connect()) as con, con:
        row = con.execute("SELECT id FROM personal_habits WHERE name = ?", (clean,)).fetchone()
        if act == "delete":
            if not row:
                return f"Habit '{clean}' not found."
            con.execute("DELETE FROM personal_habit_logs WHERE habit_id = ?", (int(row[0]),))
            con.execute("DELETE FROM personal_habits WHERE id = ?", (int(row[0]),))
            deleted = True
        else:
            deleted = False
            if not row:
                cur = con.execute(
                    "INSERT INTO personal_habits (name, created_at) VALUES (?, ?)",
                    (clean, time.time()),
                )
                hid = int(cur.lastrowid)
            else:
                hid = int(row[0])

            if act == "add":
                return f"Habit '{clean}' is ready to track."
            if act == "undo":
                con.execute(
                    "DELETE FROM personal_habit_logs WHERE habit_id = ? AND day_iso = ?",
                    (hid, today_iso),
                )
                return f"Unchecked '{clean}' for today ({today_iso})."

            con.execute(
                "INSERT OR REPLACE INTO personal_habit_logs (habit_id, day_iso, done) VALUES (?, ?, 1)",
                (hid, today_iso),
            )
            done_rows = con.execute(
                "SELECT day_iso FROM personal_habit_logs WHERE habit_id = ? AND done = 1",
                (hid,),
            ).fetchall()

    if deleted:
        log_action("voice", "track_habit", {"name": clean, "action": "delete"}, "ok")
        return f"Deleted habit '{clean}'."

    done_days = {date.fromisoformat(str(r[0])) for r in done_rows}
    cur_s, long_s, _ = _compute_habit_streaks(done_days)
    log_action("voice", "track_habit", {"name": clean, "action": "log", "streak": cur_s}, "ok")
    return f"Checked off '{clean}' for today! Current streak: {cur_s}d (longest: {long_s}d)."


@function_tool()
async def habit_status(name: str = "") -> str:
    """Show daily habit streaks, today's completion status, and 7-day progress."""
    rows = _load_habit_rows()
    if not rows:
        return "No habits tracked yet. Use track_habit to log your first one."
    filt = _norm_name(name)
    if filt:
        rows = [r for r in rows if filt in r[1]]
        if not rows:
            return f"No habit matching '{filt}'."
    ref = date.today()
    week_start = ref - timedelta(days=6)
    lines = ["Habit Streaks:"]
    for _, hname, done_days in rows:
        cur_s, long_s, done_today = _compute_habit_streaks(done_days, today=ref)
        week_cnt = sum(1 for d in done_days if week_start <= d <= ref)
        mark = "done today" if done_today else "pending today"
        lines.append(
            f"- {hname.title()}: {cur_s}d streak (best {long_s}d) | {week_cnt}/7 this week | {mark}"
        )
    return "\n".join(lines)


@function_tool()
async def pin_habits_widget(open_widget: bool = True) -> str:
    """Save and open a floating offline 7-day habit-streak grid widget."""
    rows = _load_habit_rows()
    html = _build_habits_widget_html(rows)
    from Tools.widget_forge import reopen_widget_window, save_widget

    save_widget(
        title="Habit Tracker",
        widget_type="table",
        html_content=html,
        width=400,
        height=min(500, 110 + max(1, len(rows)) * 34),
        is_pinned=1,
        widget_id="nova_habit_grid",
    )
    launched = bool(reopen_widget_window("nova_habit_grid").get("launched")) if open_widget else False
    return (
        f"{'Opened' if launched else 'Saved'} habit grid widget (nova_habit_grid) "
        f"with {len(rows)} habit(s)."
    )
