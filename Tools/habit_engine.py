"""Passive Habit Learning & Routine Anticipation Engine (stored in nova.db).

Observes recurring `(hour_bucket, is_weekend, action_category, action_target)`
workflows locally in SQLite using `Tools.nova_store.connect` / `_LOCK`, and
surfaces gentle, one-shot routine suggestions once a habit reaches high
confidence (`hit_count >= 4`, `dismissed_count < 3`, seen within 14 days).
"""

from __future__ import annotations

import contextlib
import re
import threading
from datetime import datetime
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect

_MIN_HITS = 4
_MAX_DISMISSALS = 3
_RECENCY_S = 14 * 86400.0


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_habits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hour_bucket INTEGER NOT NULL,
                is_weekend INTEGER NOT NULL,
                action_category TEXT NOT NULL,
                action_target TEXT NOT NULL,
                hit_count INTEGER DEFAULT 1,
                dismissed_count INTEGER DEFAULT 0,
                last_seen REAL NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_user_habits_unique
                ON user_habits (hour_bucket, is_weekend, action_category, action_target);
            """
        )


def _normalize_label(raw: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_.\- ]+", "", (raw or "").strip().lower())
    return re.sub(r"\s+", "_", clean)[:48]


class HabitEngine:
    """Privacy-first SQLite habit tracker with per-session suggestion dedupe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._suggested_keys: set[str] = set()
        self._last_suggested_target: str | None = None

    def reset_session_suggestions(self) -> None:
        with self._lock:
            self._suggested_keys.clear()
            self._last_suggested_target = None

    def record_habit_event(
        self,
        category: str,
        target: str,
        *,
        dt: datetime | None = None,
    ) -> int:
        """Upsert a habit observation for the current `(hour_bucket, is_weekend)`."""
        cat = _normalize_label(category)
        tgt = _normalize_label(target)
        if not cat or not tgt:
            return 0
        now_dt = datetime.now() if dt is None else dt
        hour_bucket = int(now_dt.hour)
        is_weekend = 1 if now_dt.weekday() >= 5 else 0
        ts = now_dt.timestamp()

        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con, con:
            con.execute(
                """
                INSERT INTO user_habits
                    (hour_bucket, is_weekend, action_category, action_target, hit_count, dismissed_count, last_seen)
                VALUES (?, ?, ?, ?, 1, 0, ?)
                ON CONFLICT(hour_bucket, is_weekend, action_category, action_target)
                DO UPDATE SET
                    hit_count = hit_count + 1,
                    last_seen = excluded.last_seen
                """,
                (hour_bucket, is_weekend, cat, tgt, ts),
            )
            row = con.execute(
                "SELECT hit_count FROM user_habits "
                "WHERE hour_bucket = ? AND is_weekend = ? AND action_category = ? AND action_target = ?",
                (hour_bucket, is_weekend, cat, tgt),
            ).fetchone()
            return int(row[0]) if row else 1

    def get_anticipated_habit_hint(
        self, *, dt: datetime | None = None, mark_suggested: bool = True
    ) -> str:
        """Return a compact habit anticipation prompt hint for `current_hour ± 1`, or ''."""
        now_dt = datetime.now() if dt is None else dt
        now_ts = now_dt.timestamp()
        cur_hour = int(now_dt.hour)
        hours = ((cur_hour - 1) % 24, cur_hour, (cur_hour + 1) % 24)
        is_weekend = 1 if now_dt.weekday() >= 5 else 0
        cutoff = now_ts - _RECENCY_S

        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(
                """
                SELECT action_category, action_target, hit_count, hour_bucket
                FROM user_habits
                WHERE is_weekend = ?
                  AND hour_bucket IN (?, ?, ?)
                  AND hit_count >= ?
                  AND dismissed_count < ?
                  AND last_seen >= ?
                ORDER BY hit_count DESC, last_seen DESC
                LIMIT 5
                """,
                (is_weekend, hours[0], hours[1], hours[2], _MIN_HITS, _MAX_DISMISSALS, cutoff),
            ).fetchall()

        if not rows:
            return ""

        with self._lock:
            for cat, tgt, hits, _hb in rows:
                skey = f"{is_weekend}:{cat}:{tgt}"
                if skey in self._suggested_keys:
                    continue
                if mark_suggested:
                    self._suggested_keys.add(skey)
                    self._last_suggested_target = str(tgt)
                return (
                    f"[LEARNED HABIT CONTEXT: The user frequently triggers '{tgt}' ({cat}) "
                    f"around this time ({int(hits)} times recently). Only if the user greets you "
                    "or asks what's next, casually offer to set it up for them in one short sentence.]"
                )
        return ""

    def record_suggestion_dismissed(self, target: str = "") -> int:
        """Increment `dismissed_count` for `target` (or the most recently suggested habit)."""
        raw_tgt = target.strip() if target else ""
        if not raw_tgt:
            with self._lock:
                raw_tgt = self._last_suggested_target or ""
        tgt = _normalize_label(raw_tgt)
        if not tgt:
            return 0
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con, con:
            cur = con.execute(
                "UPDATE user_habits SET dismissed_count = dismissed_count + 1 "
                "WHERE action_target = ?",
                (tgt,),
            )
            return int(cur.rowcount or 0)

    def list_habits(self, limit: int = 20) -> list[dict[str, Any]]:
        _ensure_table()
        capped = max(1, min(int(limit or 20), 50))
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(
                "SELECT hour_bucket, is_weekend, action_category, action_target, "
                "hit_count, dismissed_count, last_seen "
                "FROM user_habits ORDER BY hit_count DESC, last_seen DESC LIMIT ?",
                (capped,),
            ).fetchall()
        return [
            {
                "hour_bucket": int(r[0]),
                "is_weekend": bool(r[1]),
                "action_category": str(r[2]),
                "action_target": str(r[3]),
                "hit_count": int(r[4]),
                "dismissed_count": int(r[5]),
                "last_seen": float(r[6]),
            }
            for r in rows
        ]

    def forget_habit(self, target: str) -> int:
        tgt = _normalize_label(target)
        if not tgt:
            return 0
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con, con:
            cur = con.execute(
                "DELETE FROM user_habits WHERE action_target LIKE ?",
                (f"%{tgt}%",),
            )
            return int(cur.rowcount or 0)


habit_engine = HabitEngine()


@function_tool()
async def list_learned_habits() -> str:
    """List recurring workflows and routines Nova has learned."""
    habits = habit_engine.list_habits(limit=15)
    if not habits:
        return "I haven't learned any recurring habits yet."
    lines = []
    for h in habits:
        day_lbl = "weekend" if h["is_weekend"] else "weekday"
        lines.append(
            f"- {h['action_target']} ({h['action_category']}) around {h['hour_bucket']:02d}:00 "
            f"[{day_lbl}, {h['hit_count']}x, dismissed {h['dismissed_count']}x]"
        )
    return "Learned habits:\n" + "\n".join(lines)


@function_tool()
async def forget_habit(target: str) -> str:
    """Forget a learned habit matching `target`."""
    removed = habit_engine.forget_habit(target)
    if removed > 0:
        return f"Forgot {removed} habit record(s) matching '{target}'."
    return f"No learned habit matched '{target}'."


def predict_next_actions(limit: int = 3, *, dt: datetime | None = None) -> list[dict[str, Any]]:
    """Rank likely upcoming tasks/routines using recency-decayed feedback confidence."""
    import math

    now_dt = datetime.now() if dt is None else dt
    now_ts = now_dt.timestamp()
    cur_hour = int(now_dt.hour)
    is_weekend = 1 if now_dt.weekday() >= 5 else 0
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT hour_bucket, action_category, action_target, hit_count, dismissed_count, last_seen "
            "FROM user_habits WHERE is_weekend = ? AND dismissed_count < ?",
            (is_weekend, _MAX_DISMISSALS),
        ).fetchall()

    scored: list[dict[str, Any]] = []
    for hb, cat, tgt, hits, dismissed, last_seen in rows:
        hour_dist = min(abs(int(hb) - cur_hour), 24 - abs(int(hb) - cur_hour))
        if hour_dist > 2:
            continue
        age_days = max(0.0, (now_ts - float(last_seen or 0.0)) / 86400.0)
        recency = math.exp(-age_days / 14.0)
        time_fit = max(0.2, 1.0 - (hour_dist * 0.25))
        acceptance = float(hits) / float(max(1, int(hits) + int(dismissed) * 2))
        confidence = round(min(1.0, acceptance * recency * time_fit), 3)
        if confidence < 0.2:
            continue
        scored.append(
            {
                "target": str(tgt),
                "category": str(cat),
                "hour_bucket": int(hb),
                "hits": int(hits),
                "dismissed": int(dismissed),
                "confidence": confidence,
            }
        )
    scored.sort(key=lambda item: (-item["confidence"], -item["hits"]))
    return scored[: max(1, min(int(limit or 3), 10))]


@function_tool()
async def get_predictive_suggestions(limit: int = 3) -> str:
    """Predict likely next actions, upcoming reminders, and unfinished task follow-ups."""
    preds = predict_next_actions(limit=limit)
    now_ts = datetime.now().timestamp()
    soon_cutoff = now_ts + 24 * 3600.0

    due_rows: list[tuple[float, str]] = []
    open_plans: list[tuple[str, str, str]] = []
    with _LOCK, contextlib.closing(connect()) as con:
        try:
            due_rows = con.execute(
                "SELECT due, text FROM reminders WHERE done = 0 AND due <= ? ORDER BY due ASC LIMIT 5",
                (soon_cutoff,),
            ).fetchall()
        except Exception:
            due_rows = []
        try:
            open_plans = con.execute(
                "SELECT plan_id, goal, status FROM task_plans "
                "WHERE status IN ('pending', 'failed', 'running') ORDER BY updated_ts DESC LIMIT 3"
            ).fetchall()
        except Exception:
            open_plans = []

    lines: list[str] = []
    if preds:
        lines.append("Predicted routines:")
        for p in preds:
            lines.append(
                f"- {p['target']} ({p['category']}, conf={p['confidence']:.2f}, seen {p['hits']}x around {p['hour_bucket']:02d}:00)"
            )
    if due_rows:
        lines.append("Upcoming/due reminders (next 24h):")
        for due, txt in due_rows:
            when = datetime.fromtimestamp(float(due)).strftime("%H:%M")
            lines.append(f"- [{when}] {str(txt)[:100]}")
    if open_plans:
        lines.append("Unfinished task plans:")
        for pid, goal, st in open_plans:
            lines.append(f"- {pid} [{st}]: {str(goal)[:80]}")
    return "\n".join(lines) if lines else "No predictive suggestions, due reminders, or unfinished plans right now."


@function_tool()
async def habit_feedback(target: str, accepted: bool = True, category: str = "routine") -> str:
    """Record explicit user feedback (accepted or dismissed) to tune predictive confidence."""
    clean = (target or "").strip()
    if not clean:
        return "Provide the habit/suggestion target name."
    if accepted:
        hits = habit_engine.record_habit_event(category, clean)
        return f"Noted — reinforced '{clean}' ({category}, hits={hits})."
    updated = habit_engine.record_suggestion_dismissed(clean)
    return f"Got it — I'll suggest '{clean}' less often (updated {updated} record(s))."
