"""Voice Journal & Mood Reflection stored in nova.db with Markdown export."""

from __future__ import annotations

import contextlib
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, redact

_JOURNAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS journal_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry TEXT NOT NULL,
    mood TEXT NOT NULL DEFAULT 'neutral',
    tags TEXT NOT NULL DEFAULT '',
    ts REAL NOT NULL
);
"""


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_JOURNAL_SCHEMA)


@function_tool()
async def add_journal_entry(
    entry: str, mood: str = "neutral", tags: str = ""
) -> str:
    """Log a short personal journal note with optional mood and tags."""
    clean_entry = redact((entry or "").strip())[:2000]
    if not clean_entry:
        return "Journal entry cannot be empty."
    clean_mood = (mood or "neutral").strip().lower()[:30] or "neutral"
    clean_tags = ", ".join(t.strip().lower() for t in (tags or "").split(",") if t.strip())[:120]
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute(
            "INSERT INTO journal_entries (entry, mood, tags, ts) VALUES (?, ?, ?, ?)",
            (clean_entry, clean_mood, clean_tags, time.time()),
        )
        jid = int(cur.lastrowid)
    log_action("voice", "add_journal_entry", {"id": jid, "mood": clean_mood}, "ok")
    return f"Saved journal entry #{jid} (mood: {clean_mood})."


@function_tool()
async def journal_recap(days: int = 7) -> str:
    """Summarize recent journal entries and mood distribution."""
    span = max(1, min(int(days or 7), 365))
    cutoff = time.time() - span * 86400.0
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT id, entry, mood, tags, ts FROM journal_entries WHERE ts >= ? ORDER BY ts DESC",
            (cutoff,),
        ).fetchall()
    if not rows:
        return f"No journal entries in the last {span} day(s)."
    moods = Counter(str(r[2]) for r in rows)
    mood_txt = ", ".join(f"{m} ({c})" for m, c in moods.most_common())
    lines = [
        f"Journal Recap (last {span} day(s), {len(rows)} entries):",
        f"Moods: {mood_txt}",
        "Recent:",
    ]
    for jid, text, mood, _, ts in rows[:6]:
        when = datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
        snippet = str(text).replace("\n", " ")[:120]
        lines.append(f"- #{jid} [{when}] ({mood}): {snippet}")
    return "\n".join(lines)


@function_tool()
async def export_journal_markdown(output_path: str = "", days: int = 30) -> str:
    """Export recent journal entries as a clean Markdown file."""
    span = max(1, min(int(days or 30), 365))
    cutoff = time.time() - span * 86400.0
    _ensure_table()
    target = (
        Path(output_path).expanduser().resolve()
        if (output_path or "").strip()
        else (Path.cwd() / "output" / "journal_export.md").resolve()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT id, entry, mood, tags, ts FROM journal_entries WHERE ts >= ? ORDER BY ts ASC",
            (cutoff,),
        ).fetchall()
    parts = [f"# Nova Voice Journal (last {span} days)\n"]
    for jid, text, mood, tags_s, ts in rows:
        when = datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
        meta = f"mood: {mood}" + (f" | tags: {tags_s}" if tags_s else "")
        parts.append(f"## #{jid} — {when} ({meta})\n\n{text}\n")
    target.write_text("\n".join(parts), encoding="utf-8")
    log_action("voice", "export_journal_markdown", {"rows": len(rows)}, "ok")
    return f"Exported {len(rows)} journal entry(ies) to {target}"
