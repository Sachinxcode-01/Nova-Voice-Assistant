"""Long-Term Episodic "Story" Memory for Nova (stored in nova.db).

Reuses `Tools.nova_store` (`connect`, `_LOCK`, `looks_secret`, `redact`) and
`Tools.cloud_router.chat_with_failover` for optional fast session summarization.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, looks_secret, redact

logger = logging.getLogger("nova.episodic_memory")

_DEDUPE_WINDOW_S = 48 * 3600.0
_DEFAULT_DAYS = 3
_DEFAULT_LIMIT = 5
_MIN_USER_TURNS = 4


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS episodic_stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_str TEXT NOT NULL,
                topic TEXT NOT NULL,
                summary TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_episodic_stories_created_at
                ON episodic_stories (created_at DESC);
            """
        )


def _normalize_topic(topic: str) -> str:
    return re.sub(r"\s+", " ", (topic or "").strip())[:100]


def _topics_similar(a: str, b: str) -> bool:
    al = re.sub(r"[^a-z0-9 ]+", "", a.lower()).strip()
    bl = re.sub(r"[^a-z0-9 ]+", "", b.lower()).strip()
    if not al or not bl:
        return False
    if al == bl or al in bl or bl in al:
        return True
    aw = {w for w in al.split() if len(w) >= 3}
    bw = {w for w in bl.split() if len(w) >= 3}
    if not aw or not bw:
        return False
    overlap = len(aw & bw)
    return overlap >= 2 or (overlap / min(len(aw), len(bw))) >= 0.6


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    # Strip markdown code fences if the model wrapped its JSON reply.
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


class EpisodicMemory:
    """SQLite-backed multi-day conversational story memory."""

    def __init__(
        self,
        *,
        llm_fn: Callable[[list[dict[str, Any]]], str] | None = None,
    ) -> None:
        self._llm_fn = llm_fn

    def log_episode(
        self,
        topic: str,
        summary: str,
        status: str = "open",
        *,
        now: float | None = None,
    ) -> int:
        """Insert a new episode or update a matching open episode from the last 48h."""
        try:
            from Tools.memory_bank import is_temporary_memory_mode

            if is_temporary_memory_mode():
                return 0
        except ImportError:
            pass
        clean_topic = _normalize_topic(redact(topic))
        clean_summary = re.sub(r"\s+", " ", redact(summary or "").strip())[:320]
        if not clean_topic or not clean_summary:
            return 0
        if looks_secret(topic) or looks_secret(summary):
            return 0
        clean_status = "resolved" if str(status or "").strip().lower() == "resolved" else "open"
        ts = time.time() if now is None else float(now)
        date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")

        _ensure_table()
        cutoff = ts - _DEDUPE_WINDOW_S
        with _LOCK, contextlib.closing(connect()) as con, con:
            rows = con.execute(
                "SELECT id, topic FROM episodic_stories "
                "WHERE status = 'open' AND created_at >= ? "
                "ORDER BY created_at DESC",
                (cutoff,),
            ).fetchall()
            for row_id, existing_topic in rows:
                if _topics_similar(clean_topic, str(existing_topic or "")):
                    con.execute(
                        "UPDATE episodic_stories "
                        "SET topic = ?, summary = ?, status = ?, date_str = ?, created_at = ? "
                        "WHERE id = ?",
                        (clean_topic, clean_summary, clean_status, date_str, ts, int(row_id)),
                    )
                    return int(row_id)

            cur = con.execute(
                "INSERT INTO episodic_stories (date_str, topic, summary, status, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (date_str, clean_topic, clean_summary, clean_status, ts),
            )
            return int(cur.lastrowid or 0)

    def resolve_episode(self, topic_keyword: str) -> bool:
        """Mark matching open episodes as 'resolved'."""
        try:
            from Tools.memory_bank import is_temporary_memory_mode

            if is_temporary_memory_mode():
                return False
        except ImportError:
            pass
        needle = _normalize_topic(topic_keyword).lower()
        if not needle:
            return False
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con, con:
            cur = con.execute(
                "UPDATE episodic_stories SET status = 'resolved' "
                "WHERE status = 'open' AND (LOWER(topic) LIKE ? OR LOWER(summary) LIKE ?)",
                (f"%{needle}%", f"%{needle}%"),
            )
            return bool(cur.rowcount and cur.rowcount > 0)

    def search_episodes(
        self,
        query: str = "",
        limit: int = 5,
        date_prefix: str = "",
    ) -> list[dict[str, str]]:
        """Search episodic story threads (open and resolved) by keyword and/or YYYY-MM-DD date."""
        needle = _normalize_topic(query).lower()
        dp = (date_prefix or "").strip()
        if not needle and not dp:
            return []
        _ensure_table()
        capped = max(1, min(int(limit or 5), 20))
        clauses: list[str] = []
        params: list[Any] = []
        if needle:
            clauses.append("(LOWER(topic) LIKE ? OR LOWER(summary) LIKE ?)")
            params.extend((f"%{needle}%", f"%{needle}%"))
        if dp:
            clauses.append("date_str LIKE ?")
            params.append(f"{dp}%")
        sql = (
            "SELECT date_str, status, topic, summary FROM episodic_stories WHERE "
            + " AND ".join(clauses)
            + " ORDER BY created_at DESC LIMIT ?"
        )
        params.append(capped)
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(sql, tuple(params)).fetchall()
        return [
            {
                "date_str": str(r[0]),
                "status": str(r[1] or "open"),
                "topic": str(r[2]),
                "summary": str(r[3]),
            }
            for r in rows
        ]

    def get_recent_context(
        self,
        days: int = _DEFAULT_DAYS,
        limit: int = _DEFAULT_LIMIT,
        *,
        now: float | None = None,
    ) -> str:
        """Return compact episodic memory prompt block, or '' if no recent stories exist."""
        try:
            from Tools.voice_id import is_guest_blocked

            if is_guest_blocked():
                return ""
        except Exception:
            pass
        _ensure_table()
        ts = time.time() if now is None else float(now)
        cutoff = (datetime.fromtimestamp(ts) - timedelta(days=max(1, int(days)))).timestamp()
        capped = max(1, min(int(limit), 20))
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(
                "SELECT date_str, status, topic, summary FROM episodic_stories "
                "WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?",
                (cutoff, capped),
            ).fetchall()
        if not rows:
            return ""
        lines = [
            "[RECENT EPISODIC MEMORY — reference naturally only if relevant to the user's greeting or current topic:]"
        ]
        for date_str, status, topic, summary in rows:
            tag = str(status or "open").upper()
            lines.append(f"- ({date_str}) [{tag}] {topic}: {summary}")
        return "\n".join(lines)

    def summarize_and_save_session(
        self,
        conversation_turns: list[dict[str, Any]],
        *,
        now: float | None = None,
    ) -> int | None:
        """Extract 1 concise episode from session turns using the fast text router."""
        if not isinstance(conversation_turns, list):
            return None
        user_turns = [
            t
            for t in conversation_turns
            if isinstance(t, dict)
            and t.get("role") == "user"
            and str(t.get("content") or "").strip()
        ]
        if len(user_turns) < _MIN_USER_TURNS:
            return None

        compact_lines: list[str] = []
        # Preserve early context + recent turns in long conversations (>36 turns).
        selected: list[dict[str, Any]]
        if len(conversation_turns) > 36:
            selected = list(conversation_turns[:8]) + [{"role": "gap"}] + list(conversation_turns[-28:])
        else:
            selected = list(conversation_turns)
        for turn in selected:
            if not isinstance(turn, dict):
                continue
            role = turn.get("role")
            if role == "gap":
                compact_lines.append("... (earlier middle turns omitted) ...")
                continue
            if role not in ("user", "assistant"):
                continue
            txt = redact(str(turn.get("content") or "")).strip()
            if not txt:
                continue
            who = "User" if role == "user" else "Nova"
            compact_lines.append(f"{who}: {txt[:240]}")
        transcript = "\n".join(compact_lines)
        if not transcript:
            return None

        messages = [
            {
                "role": "system",
                "content": (
                    "Summarize the single main task, problem, or project thread from this "
                    "conversation as strict JSON with keys: "
                    '{"topic": "2-5 word tag", "summary": "1-2 factual sentences", '
                    '"status": "open" or "resolved"}. Output JSON only.'
                ),
            },
            {"role": "user", "content": transcript},
        ]

        try:
            if self._llm_fn is not None:
                raw_reply = self._llm_fn(messages)
            else:
                from Tools.cloud_router import chat_with_failover

                raw_reply, _ = chat_with_failover(
                    messages,
                    preferred="groq",
                    max_tokens=180,
                    temperature=0.1,
                    timeout=12.0,
                    allow_ollama=False,
                )
        except Exception as exc:
            logger.debug("Episodic summarization skipped: %s", exc)
            return None

        parsed = _extract_json_object(raw_reply)
        if not parsed:
            return None
        topic = str(parsed.get("topic") or "").strip()
        summary = str(parsed.get("summary") or "").strip()
        status = str(parsed.get("status") or "open").strip().lower()
        if not topic or not summary:
            return None
        row_id = self.log_episode(topic, summary, status=status, now=now)
        return row_id if row_id > 0 else None


episodic_memory = EpisodicMemory()


@function_tool()
async def remember_story_thread(
    topic: str, summary: str, status: str = "open"
) -> str:
    """Save or update a multi-day episodic story thread in Nova's long-term memory."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("episodic memory")
    row_id = episodic_memory.log_episode(topic, summary, status=status)
    if row_id <= 0:
        return "Couldn't save that story thread (missing text or contains sensitive data)."
    return f"Saved story thread '{topic}' ({status})."


@function_tool()
async def mark_story_resolved(topic: str) -> str:
    """Mark an open episodic story thread matching `topic` as resolved."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("episodic memory")
    ok = episodic_memory.resolve_episode(topic)
    if ok:
        return f"Marked '{topic}' as resolved."
    return f"No open story thread matched '{topic}'."
