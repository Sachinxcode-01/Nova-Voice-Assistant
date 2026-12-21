"""Persistent reminders for Nova (backed by Tools/nova_store.py SQLite).

Restart ke baad bhi reminders save rehte hain, aur live session mein due hone
par agent unhe bol kar remind karta hai.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action


def parse_time_duration(time_str: str) -> int:
    """Parse time duration string to seconds."""
    s = (time_str or "").lower().strip()

    patterns = [
        (r"(\d+)\s*(?:seconds?|secs?|s\b)", 1),
        (r"(\d+)\s*(?:minutes?|mins?|m\b)", 60),
        (r"(\d+)\s*(?:hours?|hrs?|h\b)", 3600),
        (r"(\d+)\s*(?:days?|d\b)", 86400),
        (r"(\d+)\s*(?:weeks?|w\b)", 604800),
    ]

    for pattern, multiplier in patterns:
        match = re.search(pattern, s)
        if match:
            return int(match.group(1)) * multiplier

    match = re.search(r"(\d+)", s)
    if match:
        return int(match.group(1)) * 60

    return 0


def _parse_clock_time(raw: str) -> datetime | None:
    text = (raw or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%H:%M"):
        try:
            dt = datetime.strptime(text[:19], fmt)
            if fmt == "%H:%M":
                dt = datetime.combine(datetime.now().date(), dt.time())
                if dt < datetime.now():
                    dt += timedelta(days=1)
            return dt
        except ValueError:
            continue
    return None


def _human_left(seconds: int) -> str:
    h, rem = divmod(max(0, seconds), 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s or not parts:
        parts.append(f"{s}s")
    return " ".join(parts)


def pop_due_reminders() -> list[tuple[int, str]]:
    """Mark and return SQLite reminders whose due time has arrived."""
    now = time.time()
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT id, text FROM reminders WHERE done = 0 AND due <= ?", (now,)
        ).fetchall()
        if rows:
            con.executemany(
                "UPDATE reminders SET done = 1 WHERE id = ?", [(r[0],) for r in rows]
            )
    return [(int(r[0]), str(r[1])) for r in rows]


@function_tool()
async def set_reminder(
    reminder_text: str,
    time_duration: str = "10 minutes",
    reminder_type: str = "message",
) -> str:
    """Set a persistent reminder that survives app restarts.

    Examples:
      - time_duration="10 minutes"
      - time_duration="1 hour"
      - time_duration="2026-12-21 19:00" or "19:00"
    """
    try:
        clean_text = (reminder_text or "").strip()[:200]
        if not clean_text:
            return "❌ Reminder text khaali hai — kya yaad dilana hai batao."

        reminder_time = _parse_clock_time(time_duration)
        if reminder_time is not None:
            seconds = max(1, int((reminder_time - datetime.now()).total_seconds()))
        else:
            seconds = parse_time_duration(time_duration)
            if seconds <= 0:
                return (
                    "❌ Time samajh nahi aaya. "
                    "Example try karo: '10 minutes', '1 hour', ya '19:30'."
                )
            reminder_time = datetime.now() + timedelta(seconds=seconds)

        with _LOCK, connect() as con:
            cur = con.execute(
                "INSERT INTO reminders (due, text, done, created_ts) VALUES (?, ?, 0, ?)",
                (reminder_time.timestamp(), clean_text, time.time()),
            )
            db_id = f"rem_{cur.lastrowid}"

        # Also notify live agent loop if active so it speaks right on time.
        try:
            import tools

            if getattr(tools, "assistant_instance", None) is not None:
                tools.assistant_instance.ensure_reminder_loop()
        except Exception:
            pass

        log_action(
            "voice",
            "set_reminder",
            {"id": db_id, "text": clean_text, "type": reminder_type},
            "saved",
        )
        return (
            f"✅ Reminder set ho gaya!\n"
            f"📝 {clean_text}\n"
            f"⏰ Due: {reminder_time.strftime('%I:%M:%S %p on %d %b %Y')}\n"
            f"⏳ In: {_human_left(seconds)}\n"
            f"🆔 ID: {db_id}"
        )
    except Exception as e:
        return f"❌ Reminder set nahi ho paya: {e}"


@function_tool()
async def view_reminders() -> str:
    """View all active persistent reminders and their remaining time."""
    try:
        with _LOCK, connect() as con:
            rows = con.execute(
                "SELECT id, due, text FROM reminders WHERE done = 0 ORDER BY due ASC LIMIT 25"
            ).fetchall()
        if not rows:
            return "📋 Koi active reminder nahi hai."

        lines = ["📋 Active Reminders:\n"]
        now = time.time()
        for rid, due, text in rows:
            due_dt = datetime.fromtimestamp(due)
            lines.append(
                f"🆔 rem_{rid}\n"
                f"📝 {text}\n"
                f"⏰ Due: {due_dt.strftime('%I:%M:%S %p, %d %b %Y')}\n"
                f"⏳ Time left: {_human_left(int(due - now))}\n"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"❌ Reminders dekhne mein error: {e}"


@function_tool()
async def cancel_reminder(reminder_id: str) -> str:
    """Cancel a reminder by ID (e.g. 'rem_1' or '1') or matching words."""
    try:
        needle = (reminder_id or "").strip()
        if not needle:
            return "❌ Konsa reminder cancel karna hai? ID ya text batao."
        num_part = needle.removeprefix("rem_").removeprefix("reminder_").lstrip("#")
        with _LOCK, connect() as con:
            if num_part.isdigit():
                deleted = con.execute(
                    "DELETE FROM reminders WHERE id = ?", (int(num_part),)
                ).rowcount
            else:
                deleted = con.execute(
                    "DELETE FROM reminders WHERE done = 0 AND text LIKE ?",
                    (f"%{needle}%",),
                ).rowcount
        if deleted:
            return f"✅ Reminder '{needle}' cancel kar diya."
        return f"❌ '{needle}' se matching koi reminder nahi mila."
    except Exception as e:
        return f"❌ Reminder cancel nahi hua: {e}"
