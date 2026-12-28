"""Adaptive Humor & "Read-the-Room" Engine persisted in nova.db.

Tracks per-category humor weights (`tech_banter`, `playful_roast`, `dry_wit`,
`warm_encouragement`) and `banter_level` (`off`, `subtle`, `balanced`, `playful`)
in SQLite using `Tools.nova_store.connect` / `_LOCK`.
"""

from __future__ import annotations

import contextlib
import re
import time
from typing import Dict, Optional

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect

CATEGORIES = ("tech_banter", "playful_roast", "dry_wit", "warm_encouragement")
BANTER_LEVELS = ("off", "subtle", "balanced", "playful")
_DEFAULT_WEIGHT = 0.5
_POS_DELTA = 0.08
_NEG_DELTA = -0.15

_HEAVY_MOODS = frozenset({"stressed", "frustrated", "angry", "sad", "heartbreak", "lonely", "anxious"})
_POSITIVE_RE = re.compile(
    r"(?:\b(?:haha+|hehe+|hihi+|lol+|lmao+|rofl|good\s+one|nice\s+one|that\s+was\s+funny|"
    r"cracked\s+me\s+up|hilarious|love\s+that)\b|😂|🤣|😄)",
    re.I,
)
_DISMISS_RE = re.compile(
    r"(?:\b(?:not\s+now|focus|be\s+serious|stop\s+joking|no\s+jokes|quiet|enough|"
    r"bas\s+kar|mazaak\s+nahi|serious\s+ho|saaku)\b)",
    re.I,
)

_CATEGORY_HINTS: Dict[str, str] = {
    "tech_banter": "favor quick, clever developer/tech banter",
    "playful_roast": "favor light, affectionate friend-group teasing",
    "dry_wit": "favor understated, deadpan dry wit",
    "warm_encouragement": "favor warm, upbeat encouragement with gentle humor",
}


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS banter_preferences (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                tech_banter REAL DEFAULT 0.5,
                playful_roast REAL DEFAULT 0.5,
                dry_wit REAL DEFAULT 0.5,
                warm_encouragement REAL DEFAULT 0.5,
                banter_level TEXT DEFAULT 'balanced',
                updated_at REAL
            )
            """
        )
        con.execute(
            """
            INSERT OR IGNORE INTO banter_preferences
            (id, tech_banter, playful_roast, dry_wit, warm_encouragement, banter_level, updated_at)
            VALUES (1, 0.5, 0.5, 0.5, 0.5, 'balanced', ?)
            """,
            (time.time(),),
        )


def _clamp(val: float) -> float:
    return max(0.0, min(1.0, float(val)))


class BanterCalibrator:
    """SQLite-backed humor style learner with a strict room-read gate."""

    def get_weights(self) -> Dict[str, float]:
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con:
            row = con.execute(
                "SELECT tech_banter, playful_roast, dry_wit, warm_encouragement "
                "FROM banter_preferences WHERE id = 1"
            ).fetchone()
        if not row:
            return {c: _DEFAULT_WEIGHT for c in CATEGORIES}
        return {c: round(_clamp(float(v)), 3) for c, v in zip(CATEGORIES, row, strict=True)}

    def get_banter_level(self) -> str:
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con:
            row = con.execute(
                "SELECT banter_level FROM banter_preferences WHERE id = 1"
            ).fetchone()
        lvl = str(row[0] if row else "balanced").strip().lower()
        return lvl if lvl in BANTER_LEVELS else "balanced"

    def set_banter_level(self, level: str) -> Optional[str]:
        norm = (level or "").strip().lower()
        if norm not in BANTER_LEVELS:
            return None
        _ensure_table()
        with _LOCK, contextlib.closing(connect()) as con, con:
            con.execute(
                "UPDATE banter_preferences SET banter_level = ?, updated_at = ? WHERE id = 1",
                (norm, time.time()),
            )
        return norm

    def record_reaction(self, category: str, positive: bool) -> float:
        """Adjust a humor category weight (+0.08 positive, -0.15 negative, clamped 0..1)."""
        cat = (category or "").strip().lower()
        if cat not in CATEGORIES:
            raise ValueError(f"Unknown banter category: {category}")
        _ensure_table()
        delta = _POS_DELTA if positive else _NEG_DELTA
        with _LOCK, contextlib.closing(connect()) as con, con:
            row = con.execute(
                f"SELECT {cat} FROM banter_preferences WHERE id = 1"
            ).fetchone()
            cur = float(row[0]) if row else _DEFAULT_WEIGHT
            nxt = round(_clamp(cur + delta), 3)
            con.execute(
                f"UPDATE banter_preferences SET {cat} = ?, updated_at = ? WHERE id = 1",
                (nxt, time.time()),
            )
            return nxt

    def observe_reaction_text(
        self, text: str, category: str = "playful_roast"
    ) -> Optional[bool]:
        """Auto-calibrate weights from laughter or dismissal cues in speech."""
        raw = (text or "").strip()
        if not raw:
            return None
        if _DISMISS_RE.search(raw):
            self.record_reaction(category, positive=False)
            return False
        if _POSITIVE_RE.search(raw):
            self.record_reaction(category, positive=True)
            return True
        return None

    def get_banter_directive(
        self, mood: str = "neutral", intensity: float = 0.0, is_night_mode: bool = False
    ) -> str:
        """Return room-read social tone directive for prompts.py."""
        m = (mood or "neutral").strip().lower()
        try:
            inten = float(intensity)
        except (TypeError, ValueError):
            inten = {"mild": 0.35, "moderate": 0.65, "strong": 0.95}.get(
                str(intensity).strip().lower(), 0.0
            )
        if is_night_mode or (m in _HEAVY_MOODS and inten > 0.55):
            return (
                "[SOCIAL TONE: Serious, supportive, zero sarcasm or roasting. "
                "The user needs focus or calm presence.]"
            )

        level = self.get_banter_level()
        if level == "off":
            return "[SOCIAL TONE: Banter is off — stay clear, warm, and straightforward.]"

        weights = self.get_weights()
        top_cat = max(CATEGORIES, key=lambda c: weights.get(c, _DEFAULT_WEIGHT))
        hint = _CATEGORY_HINTS[top_cat]
        return (
            f"[SOCIAL TONE: banter_level={level}, preferred_style={top_cat} — {hint}. "
            "Read the room and drop humor immediately if the user turns serious.]"
        )


banter_calibrator = BanterCalibrator()


@function_tool()
async def set_banter_mode(level: str) -> str:
    """Switch Nova's banter mode between 'off', 'subtle', 'balanced', and 'playful'."""
    saved = banter_calibrator.set_banter_level(level)
    if not saved:
        cur = banter_calibrator.get_banter_level()
        return f"Current banter mode is '{cur}'. Choose 'off', 'subtle', 'balanced', or 'playful'."
    return f"Got it, banter mode is now set to '{saved}'."
