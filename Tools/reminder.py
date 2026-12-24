"""Persistent reminders and complete reminder history for Nova.

Every reminder event (`set`, `triggered`, `cancelled`) is permanently recorded in:
1. `nova.db` -> `reminder_history` table (searchable full audit log, never deleted).
2. `memory.json` -> `reminder_history` list (alongside `turns` & `app_notes`).
Active reminders continue to live in `nova.db` -> `reminders` and survive restarts.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, redact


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


def _mirror_history_to_memory_json(entry: dict[str, Any]) -> None:
    """Append reminder history entry into memory.json without altering turns/app_notes."""
    try:
        from prompts import _read_store, _write_store

        store = _read_store()
        hist = store.get("reminder_history")
        if not isinstance(hist, list):
            hist = []
        hist.append(entry)
        store["reminder_history"] = hist
        _write_store(store)
    except Exception:
        pass


def record_reminder_history(
    reminder_id: str,
    text: str,
    due: float = 0.0,
    status: str = "set",
    reminder_type: str = "message",
    event_ts: float | None = None,
) -> dict[str, Any]:
    """Permanently record a reminder event in SQLite `reminder_history` and `memory.json`."""
    ts = time.time() if event_ts is None else float(event_ts)
    clean_text = redact(str(text or "").strip())[:240]
    clean_status = str(status or "set").strip().lower()
    clean_type = str(reminder_type or "message").strip().lower()
    clean_id = str(reminder_id or "").strip()
    due_val = float(due or 0.0)

    with _LOCK, connect() as con:
        con.execute(
            "INSERT INTO reminder_history (reminder_id, text, due, status, reminder_type, event_ts) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (clean_id, clean_text, due_val, clean_status, clean_type, ts),
        )

    entry: dict[str, Any] = {
        "reminder_id": clean_id,
        "text": clean_text,
        "due": datetime.fromtimestamp(due_val).isoformat() if due_val > 0 else "",
        "status": clean_status,
        "type": clean_type,
        "timestamp": datetime.fromtimestamp(ts).isoformat(),
    }
    _mirror_history_to_memory_json(entry)
    return entry


def get_reminder_history(
    limit: int = 25, status: str = ""
) -> list[dict[str, Any]]:
    """Return newest-first permanent reminder history rows from `nova.db`."""
    capped = max(1, min(int(limit or 25), 500))
    st_filter = (status or "").strip().lower()
    with _LOCK, connect() as con:
        if st_filter:
            rows = con.execute(
                "SELECT reminder_id, text, due, status, reminder_type, event_ts "
                "FROM reminder_history WHERE status = ? ORDER BY id DESC LIMIT ?",
                (st_filter, capped),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT reminder_id, text, due, status, reminder_type, event_ts "
                "FROM reminder_history ORDER BY id DESC LIMIT ?",
                (capped,),
            ).fetchall()
    return [
        {
            "reminder_id": str(r[0]),
            "text": str(r[1]),
            "due": float(r[2] or 0.0),
            "status": str(r[3]),
            "type": str(r[4]),
            "event_ts": float(r[5] or 0.0),
        }
        for r in rows
    ]


def get_recent_reminder_history_lines(limit: int = 8) -> list[str]:
    """Compact one-line summaries for prompt memory context."""
    rows = get_reminder_history(limit=limit)
    lines: list[str] = []
    for row in rows:
        when = (
            datetime.fromtimestamp(row["due"]).strftime("%d %b %I:%M %p")
            if row["due"] > 0
            else datetime.fromtimestamp(row["event_ts"]).strftime("%d %b %I:%M %p")
        )
        lines.append(f"[{row['status']}] {row['text']} ({when})")
    return lines


def pop_due_reminders() -> list[tuple[int, str]]:
    """Mark and return SQLite reminders whose due time has arrived, logging history."""
    now = time.time()
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT id, text, due FROM reminders WHERE done = 0 AND due <= ?", (now,)
        ).fetchall()
        if rows:
            con.executemany(
                "UPDATE reminders SET done = 1 WHERE id = ?", [(r[0],) for r in rows]
            )
    result: list[tuple[int, str]] = []
    for rid, text, due in rows:
        record_reminder_history(
            f"rem_{rid}",
            str(text),
            due=float(due or 0.0),
            status="triggered",
            event_ts=now,
        )
        result.append((int(rid), str(text)))
    return result


@function_tool()
async def set_reminder(
    reminder_text: str,
    time_duration: str = "10 minutes",
    reminder_type: str = "message",
) -> str:
    """Set a persistent reminder that survives app restarts and saves to history.

    Examples:
      - time_duration="10 minutes"
      - time_duration="1 hour"
      - time_duration="2026-12-21 19:00" or "19:00"
    """
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("reminders")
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

        created = time.time()
        with _LOCK, connect() as con:
            cur = con.execute(
                "INSERT INTO reminders (due, text, done, created_ts) VALUES (?, ?, 0, ?)",
                (reminder_time.timestamp(), clean_text, created),
            )
            db_id = f"rem_{cur.lastrowid}"

        record_reminder_history(
            db_id,
            clean_text,
            due=reminder_time.timestamp(),
            status="set",
            reminder_type=reminder_type,
            event_ts=created,
        )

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
async def view_reminders(include_history: bool = False) -> str:
    """View active persistent reminders (and optionally recent reminder history)."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("reminders")
    try:
        with _LOCK, connect() as con:
            rows = con.execute(
                "SELECT id, due, text FROM reminders WHERE done = 0 ORDER BY due ASC LIMIT 25"
            ).fetchall()
        parts: list[str] = []
        if not rows:
            parts.append("📋 Koi active reminder nahi hai.")
        else:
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
            parts.append("\n".join(lines))

        if include_history:
            hist = get_recent_reminder_history_lines(limit=15)
            if hist:
                parts.append("🕘 Reminder History:\n" + "\n".join(f"- {h}" for h in hist))
        return "\n\n".join(parts)
    except Exception as e:
        return f"❌ Reminders dekhne mein error: {e}"


@function_tool()
async def view_reminder_history(limit: int = 25, status: str = "") -> str:
    """Recall past, completed/triggered, cancelled, and scheduled reminder history from memory."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("reminder history")
    try:
        rows = get_reminder_history(limit=limit, status=status)
        if not rows:
            return "🕘 Koi reminder history saved nahi hai."
        lines = ["🕘 Reminder History:\n"]
        for row in rows:
            evt_dt = datetime.fromtimestamp(row["event_ts"]).strftime("%d %b %Y, %I:%M %p")
            due_str = (
                datetime.fromtimestamp(row["due"]).strftime("%d %b %Y, %I:%M %p")
                if row["due"] > 0
                else "n/a"
            )
            lines.append(
                f"- [{row['status'].upper()}] {row['reminder_id']}: {row['text']} "
                f"(due: {due_str}, logged: {evt_dt})"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"❌ Reminder history padhne mein error: {e}"


@function_tool()
async def cancel_reminder(reminder_id: str) -> str:
    """Cancel a reminder by ID (e.g. 'rem_1' or '1') or matching words, preserving history."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("cancelling reminders")
    try:
        needle = (reminder_id or "").strip()
        if not needle:
            return "❌ Konsa reminder cancel karna hai? ID ya text batao."
        num_part = needle.removeprefix("rem_").removeprefix("reminder_").lstrip("#")
        with _LOCK, connect() as con:
            if num_part.isdigit():
                matched = con.execute(
                    "SELECT id, text, due FROM reminders WHERE id = ?", (int(num_part),)
                ).fetchall()
                deleted = con.execute(
                    "DELETE FROM reminders WHERE id = ?", (int(num_part),)
                ).rowcount
            else:
                matched = con.execute(
                    "SELECT id, text, due FROM reminders WHERE done = 0 AND text LIKE ?",
                    (f"%{needle}%",),
                ).fetchall()
                deleted = con.execute(
                    "DELETE FROM reminders WHERE done = 0 AND text LIKE ?",
                    (f"%{needle}%",),
                ).rowcount
        for rid, text, due in matched:
            record_reminder_history(
                f"rem_{rid}",
                str(text),
                due=float(due or 0.0),
                status="cancelled",
            )
        if deleted:
            return f"✅ Reminder '{needle}' cancel kar diya (history saved)."
        return f"❌ '{needle}' se matching koi reminder nahi mila."
    except Exception as e:
        return f"❌ Reminder cancel nahi hua: {e}"
