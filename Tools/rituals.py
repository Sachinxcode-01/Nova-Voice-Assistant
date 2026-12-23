"""Morning Intention & Evening Win-Log Rituals for Nova (persisted in nova.db).

Extends `Tools.human_presence` with structured daily rituals stored in SQLite
(`daily_rituals` table) using `Tools.nova_store.connect` / `_LOCK` so there are
zero locking conflicts with `emotion_engine.py`.
"""

from __future__ import annotations

import contextlib
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, redact

_LOW_MOODS = frozenset(
    {"sad", "stressed", "frustrated", "angry", "lonely", "heartbreak", "tired", "anxious"}
)


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_rituals (
                date_str TEXT PRIMARY KEY,
                morning_intention TEXT,
                morning_completed INTEGER DEFAULT 0,
                evening_win TEXT,
                evening_completed INTEGER DEFAULT 0,
                updated_at REAL
            )
            """
        )


def _date_key(dt: Optional[datetime] = None) -> str:
    return (datetime.now() if dt is None else dt).strftime("%Y-%m-%d")


class DailyRituals:
    """Non-intrusive morning kickoff, evening win-log, and win-recall store."""

    def get_day(self, dt: Optional[datetime] = None) -> Dict[str, Any]:
        _ensure_table()
        dkey = _date_key(dt)
        with _LOCK, contextlib.closing(connect()) as con:
            row = con.execute(
                "SELECT date_str, morning_intention, morning_completed, evening_win, "
                "evening_completed, updated_at FROM daily_rituals WHERE date_str = ?",
                (dkey,),
            ).fetchone()
        if not row:
            return {
                "date_str": dkey,
                "morning_intention": "",
                "morning_completed": 0,
                "evening_win": "",
                "evening_completed": 0,
                "updated_at": 0.0,
            }
        return {
            "date_str": str(row[0]),
            "morning_intention": str(row[1] or ""),
            "morning_completed": int(row[2] or 0),
            "evening_win": str(row[3] or ""),
            "evening_completed": int(row[4] or 0),
            "updated_at": float(row[5] or 0.0),
        }

    def set_intention(
        self, intention: str, *, dt: Optional[datetime] = None
    ) -> Dict[str, Any]:
        clean = " ".join(redact(intention or "").split()).strip()[:240]
        if not clean:
            return {}
        _ensure_table()
        dkey = _date_key(dt)
        now = time.time() if dt is None else dt.timestamp()
        with _LOCK, contextlib.closing(connect()) as con, con:
            con.execute(
                """
                INSERT INTO daily_rituals (date_str, morning_intention, morning_completed, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(date_str) DO UPDATE SET
                    morning_intention = excluded.morning_intention,
                    morning_completed = 1,
                    updated_at = excluded.updated_at
                """,
                (dkey, clean, now),
            )
        return self.get_day(dt)

    def log_win(self, win_text: str, *, dt: Optional[datetime] = None) -> Dict[str, Any]:
        clean = " ".join(redact(win_text or "").split()).strip()[:240]
        if not clean:
            return {}
        _ensure_table()
        dkey = _date_key(dt)
        now = time.time() if dt is None else dt.timestamp()
        with _LOCK, contextlib.closing(connect()) as con, con:
            con.execute(
                """
                INSERT INTO daily_rituals (date_str, evening_win, evening_completed, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(date_str) DO UPDATE SET
                    evening_win = excluded.evening_win,
                    evening_completed = 1,
                    updated_at = excluded.updated_at
                """,
                (dkey, clean, now),
            )
        return self.get_day(dt)

    def get_recent_wins(self, limit: int = 3) -> List[str]:
        """Return recent logged evening wins (newest first)."""
        _ensure_table()
        capped = max(1, min(int(limit or 3), 10))
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(
                "SELECT date_str, evening_win FROM daily_rituals "
                "WHERE evening_completed = 1 AND evening_win IS NOT NULL AND evening_win != '' "
                "ORDER BY date_str DESC LIMIT ?",
                (capped,),
            ).fetchall()
        return [f"({d}) {w}" for d, w in rows]

    def get_ritual_prompt_hint(
        self,
        *,
        dt: Optional[datetime] = None,
        mood: str = "neutral",
        include_episodic: bool = True,
    ) -> str:
        """Return a concise ritual hint only inside an incomplete morning/evening window
        or when recalling recent wins for low-energy/frustrated support.
        """
        now_dt = datetime.now() if dt is None else dt
        minutes = now_dt.hour * 60 + now_dt.minute
        today = self.get_day(now_dt)
        lines: List[str] = []

        # Morning Kickoff: 06:00–11:30, once per day
        if 6 * 60 <= minutes <= 11 * 60 + 30 and not today["morning_completed"]:
            ep_clause = ""
            if include_episodic:
                try:
                    from Tools.episodic_memory import episodic_memory

                    if episodic_memory.get_recent_context(days=3):
                        ep_clause = " referencing any relevant open episodic thread briefly,"
                except Exception:
                    pass
            lines.append(
                f"[MORNING RITUAL: Briefly greet the user,{ep_clause} and naturally ask what "
                "their main goal/intention for today is (save it with set_daily_intention).]"
            )
        # Evening Win-Log: 21:00–23:30, once per day
        elif 21 * 60 <= minutes <= 23 * 60 + 30 and not today["evening_completed"]:
            lines.append(
                "[EVENING RITUAL: Gently wind down by asking for one small or big win from today, "
                "and save it with log_daily_win.]"
            )

        # Encouragement Recall on low energy / frustration
        if (mood or "").strip().lower() in _LOW_MOODS:
            wins = self.get_recent_wins(limit=3)
            if wins:
                lines.append(
                    "[RECENT WINS — remind them softly of real progress if helpful: "
                    + "; ".join(wins)
                    + "]"
                )
        return "\n".join(lines)


daily_rituals = DailyRituals()


@function_tool()
async def set_daily_intention(intention: str) -> str:
    """Save the user's main focus or intention for today's morning ritual."""
    saved = daily_rituals.set_intention(intention)
    if not saved:
        return "Please share a short intention or goal for today."
    return f"Locked in today's intention: {saved['morning_intention']}"


@function_tool()
async def log_daily_win(win_text: str) -> str:
    """Save a small or big win from today into the evening win-log ritual."""
    saved = daily_rituals.log_win(win_text)
    if not saved:
        return "Tell me one win from today so I can log it."
    return f"Logged today's win: {saved['evening_win']}"


@function_tool()
async def get_ritual_summary() -> str:
    """Show today's morning intention, evening win, and recent wins."""
    today = daily_rituals.get_day()
    wins = daily_rituals.get_recent_wins(limit=3)
    parts = [
        f"Date: {today['date_str']}",
        f"Morning intention: {today['morning_intention'] or '(not set yet)'}",
        f"Evening win: {today['evening_win'] or '(not logged yet)'}",
    ]
    if wins:
        parts.append("Recent wins: " + "; ".join(wins))
    return "\n".join(parts)
