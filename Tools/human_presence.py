"""Human presence & relational continuity for Nova (#1, #3, #4, #5, #6, #7).

Pure stdlib + `Tools.nova_store` (zero UI changes, zero extra API calls):
- #1 Time-since-last-talk & first-of-the-day greetings (reconnect vs morning vs
     evening vs away 24h+).
- #3 Interruption resume ("where were we?") when user says go on / continue.
- #4 Repair & trust detection when the user is frustrated *with Nova*.
- #5 Natural day-rhythm personality shift (morning / midday / evening; yields
     cleanly to Night Mode 22:00–00:00 and late-night quiet 00:00–05:00).
- #6 Gentle end-of-day recap (daily mood counts + completed/set reminders, once
     per evening after 21:30 or whenever asked).
- #7 Inside jokes & vibe preference memory (call-me/don't-call-me, tone prefs,
     running jokes — persisted in `nova.db`, redacted, capped).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from Tools.nova_store import kv_get, kv_set, looks_secret, redact

_KV_KEY = "human_presence_v1"
_RECONNECT_GAP_S = 120.0
_AWAY_LONG_S = 24 * 3600.0
_RESUME_TTL_S = 300.0  # 5 min window to smoothly pick back up an interrupted thought
_BACKCHANNEL_DEFAULT_COOLDOWN_S = 28.0
_BACKCHANNEL_TTL_S = 18.0
_MAX_VIBE_NOTES = 12
_MAX_DAILY_DAYS = 14
_MAX_MILESTONES = 10
_MILESTONE_TTL_S = 7 * 86400.0
_MILESTONE_FOLLOWUP_MIN_S = 12 * 3600.0

_HEAVY_MOODS = frozenset({"heartbreak", "sad", "lonely", "anxious", "stressed", "angry"})
_POSITIVE_MOODS = frozenset({"happy", "excited", "proud", "warm", "calm", "playful"})

# #2 Life milestones worth checking back on over the next days.
_MILESTONE_RE = re.compile(
    r"(?:\b(?:interview|exam|viva|presentation|demo|launch|release|deployment|"
    r"final\s+round|job\s+offer|got\s+(?:the\s+job|selected|promoted)|"
    r"doctor'?s?\s+appointment|surgery|competition|hackathon|match|results?\s+(?:tomorrow|coming))\b|"
    r"(?:इंटरव्यू|एग्जाम|परीक्षा|प्रस्तुति|ऑफर|ಹುದ್ದೆ|ಇಂಟರ್ವ್ಯೂ|ಪರೀಕ್ಷೆ|ಹ್ಯಾಕಥಾನ್))",
    re.I,
)

# #3 Interruption resume cues (English, Hindi/Hinglish, Kannada + native scripts).
_RESUME_RE = re.compile(
    r"^(?:(?:oh|hey|ok|okay|sorry|wait|haan|ha|sari|arey)[,\s]+)*"
    r"(?:go\s+(?:on|ahead)|continue(?:\s+please)?|keep\s+going|where\s+were\s+we|"
    r"what\s+were\s+you\s+saying|you\s+were\s+saying|carry\s+on|please\s+continue|"
    r"aage\s+bolo|aage\s+batao|haan\s+bolo|bolte\s+raho|chalu\s+rakho|"
    r"आगे\s*बोलो|आगे\s*बताओ|जारी\s*रखो|"
    r"munduvarisi|helu\s+mundhe|ಹೇಳು\s*ಮುಂದೆ|ಮುಂದುವರಿಸಿ)[\s.!?]*$",
    re.I,
)

# #4 Repair cues: frustration aimed directly at Nova.
_REPAIR_RE = re.compile(
    r"(?:\b(?:you'?re?\s+not\s+listening|you\s+didn'?t\s+listen|listen\s+to\s+me|"
    r"listen\s+carefully|you\s+got\s+(?:it|that)\s+wrong|that'?s\s+not\s+what\s+i\s+(?:asked|said|meant)|"
    r"wrong\s+answer|stop\s+doing\s+that|stop\s+interrupting|why\s+do\s+you\s+keep|"
    r"you'?re?\s+(?:being\s+)?annoying|not\s+helpful|you\s+messed\s+up|"
    r"you\s+forgot\s+again|don'?t\s+ignore\s+me|"
    r"tum\s+sun\s+nahi|sun\s+nahi\s+rahe|galat\s+samjh|maine\s+(?:ye|yeh|aisa)\s+nahi\s+kaha|"
    r"dobara\s+mat\s+karo|dhyan\s+se\s+suno|pareshan\s+mat\s+karo|"
    r"kelta\s+illa|sariyagi\s+kelu|tappu\s+maadidya|naanu\s+adu\s+helilla)\b|"
    r"(?:तुम\s*सुन\s*नहीं|ध्यान\s*से\s*सुनो|गलत\s*समझ|मैंने\s*ये\s*नहीं\s*कहा|दोबारा\s*मत\s*करो|"
    r"ಸರಿಯಾಗಿ\s*ಕೇಳು|ತಪ್ಪು\s*ಮಾಡಿದ್ಯ|ನಾನು\s*ಅದು\s*ಹೇಳಿಲ್ಲ|ಕೇಳ್ತಾ\s*ಇಲ್ಲ))",
    re.I,
)

# #6 Day-recap request cues.
_RECAP_RE = re.compile(
    r"(?:\b(?:how\s+was\s+my\s+day|recap\s+(?:my|the)\s+day|day\s+recap|daily\s+recap|"
    r"summarize\s+my\s+day|end\s+of\s+day\s+(?:recap|summary)|"
    r"aaj\s+ka\s+din\s+kaisa|din\s+kaisa\s+raha|aaj\s+kya\s+kya\s+hua|"
    r"ivattu\s+din\s+heg\w*|dinada\s+recap)\b|"
    r"(?:आज\s*का\s*दिन\s*कैसा|दिन\s*का\s*रीकैप|ಇವತ್ತಿನ\s*ದಿನ\s*ಹೇಗಿತ್ತು))",
    re.I,
)

# #7 Vibe & inside-joke patterns (automatic preference/bond capture).
_VIBE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "preference",
        re.compile(
            r"(?:\b(?:don'?t\s+call\s+me|stop\s+calling\s+me|call\s+me|"
            r"keep\s+(?:it|replies)\s+(?:super\s+)?(?:short|brief|casual|chill)|"
            r"be\s+more\s+(?:casual|friendly|direct|gentle|honest|playful)|"
            r"no\s+jokes\s+(?:today|right\s+now)|don'?t\s+roast\s+me\s+(?:today|now)|"
            r"i\s+(?:love|like)\s+(?:it\s+)?when\s+you|i\s+hate\s+(?:it\s+)?when\s+you|"
            r"mujhe\s+.{1,20}\s+mat\s+bula|seedha\s+baat\s+karo|aaj\s+mazaak\s+nahi|"
            r"nanage\s+.{1,20}\s+kari\s*beda)\b)",
            re.I,
        ),
    ),
    (
        "inside_joke",
        re.compile(
            r"(?:\b(?:inside\s+joke|running\s+joke|remember\s+this\s+joke|"
            r"remember\s+our\s+joke|our\s+nickname|funny\s+memory)\b)",
            re.I,
        ),
    ),
)

# #3b Plain task commands skip listening backchannels ("hmm...") so replies stay crisp.
_COMMAND_SKIP_RE = re.compile(
    r"^(?:(?:hey|ok|okay|nova|please)[,\s]+)*"
    r"(?:open|close|launch|search|google|play|pause|resume|stop|next|previous|"
    r"scroll|click|double\s+click|right\s+click|type|write|press|zoom|switch|"
    r"mute|unmute|volume|brightness|screenshot|lock|shutdown|restart|"
    r"what(?:'s|\s+is)\s+(?:the\s+)?(?:time|date|weather)|set\s+reminder|"
    r"yes|yeah|yep|yup|no|nope|okay|ok|thanks|thank\s+you)[\s.!?]*\b",
    re.I,
)

# Skip listening backchannels on neutral multilingual lookups, tool commands, and quick Qs.
_MULTILINGUAL_QUERY_SKIP_RE = re.compile(
    r"(?:\b(?:batao|bata\s+do|dikhao|likho|kholo|check\s+kar|score|summary|reminder|"
    r"generate|convert|calculate|translate|pin|inr|usd|weather|mausam|kitna\s+hota|"
    r"kitne\s+baje|kahan\s+hai|kahan\s+mileg[ai])\b|"
    r"(?:बताओ|बता\s*दो|दिखाओ|लिखो|खोलो|जनरेट|रिमाइंडर|समरी|स्कोर|कितना\s*होता|कहां\s*मिलेग|कहां\s*ढूंढ|"
    r"ತೋರಿಸಿ|ಬರೆಯಿರಿ|ಎಷ್ಟು\s*ಆಗುತ್ತೆ|ಎಲ್ಲಿದೆ))",
    re.I,
)

# Natural rotating active-listening sounds (never robotic, never repeated back-to-back).
_BACKCHANNEL_BANK: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "en": {
        "heavy": ("hmm...", "mm... yeah", "hmmm... I hear you"),
        "excited": ("oh, nice...", "oh, really?", "mm, love that..."),
        "playful": ("heh, hmm...", "haha, wait...", "oh, nice one..."),
        "thinking": ("hmm...", "hmmm, let me see...", "mm... right"),
        "story": ("mm-hmm...", "hmm...", "hmm, yeah..."),
    },
    "hi": {
        "heavy": ("हम्म...", "हम्म... समझ रही हूँ", "अच्छा... हम्म..."),
        "excited": ("अरे वाह...", "ओह, सच में?", "हम्म, बढ़िया..."),
        "playful": ("हम्म, अच्छा...", "अरे, हाँ... हम्म...", "हम्म... बढ़िया था..."),
        "thinking": ("हम्म...", "हम्म... देखते हैं...", "अच्छा..."),
        "story": ("हम्म...", "हम्म, हाँ...", "अच्छा, हम्म..."),
    },
    "kn": {
        "heavy": ("ಹ್ಮ್...", "ಹ್ಮ್... ಅರ್ಥ ಆಗ್ತಿದೆ...", "ಅಯ್ಯೋ... ಹ್ಮ್..."),
        "excited": ("ಓಹ್, ನಿಜವಾ?", "ಹ್ಮ್, ಸಖತ್...", "ಓಹ್, ಚೆನ್ನಾಗಿದೆ..."),
        "playful": ("ಹ್ಮ್, ಸರಿ...", "ಓಹ್... ಹ್ಹಾ...", "ಹ್ಮ್... ಸಖತ್..."),
        "thinking": ("ಹ್ಮ್...", "ಹ್ಮ್... ನೋಡೋಣ...", "ಸರಿ, ಹ್ಮ್..."),
        "story": ("ಹ್ಮ್...", "ಹ್ಮ್, ಹೌದು...", "ಹ್ಮ್, ಆಮೇಲೆ..."),
    },
}


def _detect_backchannel_lang(text: str, configured: str = "auto") -> str:
    if any("\u0c80" <= ch <= "\u0cff" for ch in (text or "")):
        return "kn"
    if any("\u0900" <= ch <= "\u097f" for ch in (text or "")):
        return "hi"
    low = (configured or "").lower()
    if "kannada" in low or low in ("kn", "kn-in"):
        return "kn"
    if "hindi" in low or "hinglish" in low or low in ("hi", "hi-in"):
        return "hi"
    return "en"


def _backchannel_bucket(mood: str) -> str:
    m = (mood or "neutral").strip().lower()
    if m in _HEAVY_MOODS:
        return "heavy"
    if m in ("excited", "proud", "happy"):
        return "excited"
    if m == "playful":
        return "playful"
    if m == "confused":
        return "thinking"
    return "story"


_DAY_RHYTHMS: Dict[str, str] = {
    "morning": (
        "DAY RHYTHM (morning): Bring fresh, soft, encouraging start-of-day warmth — "
        "easygoing energy, never loud or overly hyped before the user wakes up."
    ),
    "midday": (
        "DAY RHYTHM (midday): Be a sharp, crisp, grounded teammate — focused, warm, and "
        "respectful of their momentum."
    ),
    "evening": (
        "DAY RHYTHM (evening): Shift slightly looser, warmer, and more relaxed — like a "
        "close friend catching up after a long day, open to light humor or reflection."
    ),
}


def get_day_rhythm(dt: Optional[datetime] = None) -> Tuple[str, str]:
    """Return `(label, guidance)` for morning/midday/evening, or `('', '')` at night."""
    hour = (datetime.now() if dt is None else dt).hour
    if 5 <= hour < 11:
        return "morning", _DAY_RHYTHMS["morning"]
    if 11 <= hour < 18:
        return "midday", _DAY_RHYTHMS["midday"]
    if 18 <= hour < 22:
        return "evening", _DAY_RHYTHMS["evening"]
    # 22:00–05:00 is handled by Night Mode / late-night softness.
    return "", ""


def is_resume_command(text: str) -> bool:
    """True when the user asks Nova to continue an interrupted thought."""
    return bool(_RESUME_RE.match(" ".join((text or "").split()).strip()))


def detect_repair_needed(text: str) -> bool:
    """True when the user sounds frustrated directly with Nova."""
    return bool(_REPAIR_RE.search(text or ""))


# #4b Self-correction cues: user pivots mid-conversation ("no, the other one").
_CORRECTION_RE = re.compile(
    r"(?:\b(?:no[,\s]+the\s+other\s+(?:one|tab|window|file|song|option)|"
    r"not\s+that\s+(?:one|tab|window|file|song)|i\s+meant\s+(?:the\s+)?\w+|"
    r"no[,\s]+not\s+that|wrong\s+(?:one|tab|file|window)|other\s+one|"
    r"nahi\s+(?:wo|woh|ye|yeh)\s+nahi|dusra\s+wala|doosra\s+wala|"
    r"maine\s+(?:wo|woh)\s+nahi\s+bola|"
    r"adu\s+alla|bere\s+ondu|naanu\s+adu\s+helilla)\b|"
    r"(?:नहीं\s*वो\s*नहीं|दूसरा\s*वाला|मेरा\s*मतलब|ಅದು\s*ಅಲ್ಲ|ಬೇರೆ\s*ಒಂದು))",
    re.I,
)


def detect_correction(text: str) -> bool:
    """True when the user corrects Nova's previous pick or intent."""
    return bool(_CORRECTION_RE.search(text or ""))


def format_correction_guidance() -> str:
    """Immediate natural human pivot when corrected mid-flow."""
    return (
        "SELF-CORRECTION PIVOT (the user corrected which item/meaning they wanted):\n"
        "- React in one quick natural beat like a person (e.g. 'Oh, my bad—you meant the second tab.').\n"
        "- Pivot straight to the right target; never restart a full robotic explanation or repeat what got cut off."
    )


def format_repair_guidance() -> str:
    """Immediate human repair stance: no excuses, one sincere apology, fix it."""
    return (
        "REPAIR PRIORITY (the user sounded frustrated with you right now):\n"
        "- Zero excuses, zero defensiveness, zero robotic explanations.\n"
        "- Give ONE brief, sincere, human apology, then immediately fix or follow what "
        "they actually asked. Never repeat apologies on loop."
    )


def is_day_recap_request(text: str) -> bool:
    """True when the user asks for an end-of-day human recap."""
    return bool(_RECAP_RE.search(text or ""))


class HumanPresence:
    """Lightweight relational & conversational continuity store."""

    def __init__(self, persist: bool = True) -> None:
        self._persist = persist
        self._lock = threading.Lock()
        self._last_seen_ts: float = 0.0
        self._last_greeted_date: str = ""
        self._last_recap_date: str = ""
        self._last_seen_write: float = 0.0
        self._daily_moods: Dict[str, Dict[str, int]] = {}
        self._vibe_notes: List[Dict[str, Any]] = []
        self._milestones: List[Dict[str, Any]] = []
        self._interrupted_text: str = ""
        self._interrupted_at: float = 0.0
        self._active_backchannel: Optional[Dict[str, Any]] = None
        self._last_backchannel_at: float = 0.0
        self._last_backchannel_phrase: str = ""
        self._backchannel_idx: int = 0
        if persist:
            self._load()

    def _load(self) -> None:
        try:
            raw = kv_get(_KV_KEY)
            if not raw:
                return
            data = json.loads(raw)
            if not isinstance(data, dict):
                return
            self._last_seen_ts = float(data.get("last_seen_ts") or 0.0)
            self._last_greeted_date = str(data.get("last_greeted_date") or "")
            self._last_recap_date = str(data.get("last_recap_date") or "")
            moods = data.get("daily_moods")
            if isinstance(moods, dict):
                self._daily_moods = {
                    str(d): {str(k): int(v) for k, v in counts.items()}
                    for d, counts in moods.items()
                    if isinstance(counts, dict)
                }
            notes = data.get("vibe_notes")
            if isinstance(notes, list):
                self._vibe_notes = [n for n in notes if isinstance(n, dict)][
                    -_MAX_VIBE_NOTES:
                ]
            ms = data.get("milestones")
            if isinstance(ms, list):
                self._milestones = [m for m in ms if isinstance(m, dict)][
                    -_MAX_MILESTONES:
                ]
        except Exception:
            pass

    def _save_unlocked(self) -> None:
        if not self._persist:
            return
        try:
            # Keep only latest N days of mood aggregates.
            if len(self._daily_moods) > _MAX_DAILY_DAYS:
                keep = sorted(self._daily_moods.keys())[-_MAX_DAILY_DAYS:]
                self._daily_moods = {k: self._daily_moods[k] for k in keep}
            payload = {
                "last_seen_ts": self._last_seen_ts,
                "last_greeted_date": self._last_greeted_date,
                "last_recap_date": self._last_recap_date,
                "daily_moods": self._daily_moods,
                "vibe_notes": self._vibe_notes[-_MAX_VIBE_NOTES:],
                "milestones": self._milestones[-_MAX_MILESTONES:],
            }
            kv_set(_KV_KEY, json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass

    # --- #1 Time-since-last-talk & first-of-the-day greetings ---

    def record_seen(self, now: Optional[float] = None, *, force: bool = False) -> None:
        ts = time.time() if now is None else float(now)
        with self._lock:
            self._last_seen_ts = ts
            if force or (ts - self._last_seen_write) >= 30.0:
                self._last_seen_write = ts
                self._save_unlocked()

    def mark_greeted(self, dt: Optional[datetime] = None) -> None:
        now_dt = datetime.now() if dt is None else dt
        now_ts = now_dt.timestamp()
        with self._lock:
            self._last_greeted_date = now_dt.strftime("%Y-%m-%d")
            self._last_seen_ts = now_ts
            self._last_seen_write = now_ts
            due = [
                m
                for m in self._milestones
                if not m.get("asked")
                and _MILESTONE_FOLLOWUP_MIN_S
                <= (now_ts - float(m.get("ts") or 0.0))
                <= _MILESTONE_TTL_S
            ]
            if due:
                due[-1]["asked"] = True
            self._save_unlocked()

    def build_greeting_context(
        self, dt: Optional[datetime] = None
    ) -> Tuple[str, str]:
        """Return `(kind, greeting_guidance)` based on time gap and time of day."""
        now_dt = datetime.now() if dt is None else dt
        now_ts = now_dt.timestamp()
        today = now_dt.strftime("%Y-%m-%d")
        hour = now_dt.hour
        with self._lock:
            last_ts = self._last_seen_ts
            last_greeted = self._last_greeted_date

        if last_ts <= 0:
            return "first_ever", "Say a warm, simple, relaxed hello like meeting a new friend."

        due_ms = self.get_due_milestone(mark_surfaced=False, now=now_ts)
        ms_suffix = (
            f' Also softly ask how it went regarding: "{due_ms["text"]}".'
            if due_ms is not None
            else ""
        )

        gap = max(0.0, now_ts - last_ts)
        if gap < _RECONNECT_GAP_S:
            return (
                "reconnect",
                "You just reconnected moments ago — skip the full greeting and say one tiny natural line like you never left (e.g. 'Back, go ahead.' / 'मैं वापस हूँ, बोलो।').",
            )
        if gap >= _AWAY_LONG_S:
            days = max(1, int(round(gap / 86400.0)))
            return (
                "away_long",
                f"You haven't spoken in about {days} day(s) — welcome them back with genuine warmth and ask briefly how they've been.{ms_suffix}",
            )
        if last_greeted != today and 5 <= hour < 11:
            return (
                "first_morning",
                f"This is your first chat of the morning today — give a soft, warm morning hello and gently ask how they slept or how their morning is starting.{ms_suffix}",
            )
        if (last_greeted != today or gap >= 7200.0) and 18 <= hour < 22:
            return (
                "evening",
                f"It's evening after a gap — greet like a relaxed friend catching up at the end of the day (e.g. asking briefly how their day went).{ms_suffix}",
            )
        return "returning", f"Give one short, natural, relaxed hello.{ms_suffix}"

    # --- #3 Interruption resume ---

    def record_interrupted_reply(
        self, text: str, now: Optional[float] = None
    ) -> None:
        clean = " ".join((text or "").split()).strip()
        if len(clean) < 12:
            return
        with self._lock:
            self._interrupted_text = clean[:320]
            self._interrupted_at = time.time() if now is None else float(now)

    def consume_interrupted_reply(
        self, now: Optional[float] = None
    ) -> Optional[str]:
        ts = time.time() if now is None else float(now)
        with self._lock:
            if not self._interrupted_text:
                return None
            if (ts - self._interrupted_at) > _RESUME_TTL_S:
                self._interrupted_text = ""
                return None
            text = self._interrupted_text
            self._interrupted_text = ""
            return text

    # --- #6 Daily mood tracking & gentle end-of-day recap ---

    def record_daily_mood(
        self, mood: str, dt: Optional[datetime] = None
    ) -> None:
        m = (mood or "").strip().lower()
        if not m or m == "neutral":
            return
        day = (datetime.now() if dt is None else dt).strftime("%Y-%m-%d")
        with self._lock:
            counts = self._daily_moods.setdefault(day, {})
            counts[m] = counts.get(m, 0) + 1
            self._save_unlocked()

    def should_offer_auto_recap(self, dt: Optional[datetime] = None) -> bool:
        now_dt = datetime.now() if dt is None else dt
        minutes = now_dt.hour * 60 + now_dt.minute
        if minutes < 21 * 60 + 30 or minutes >= 23 * 60 + 50:
            return False
        today = now_dt.strftime("%Y-%m-%d")
        with self._lock:
            if self._last_recap_date == today:
                return False
            has_activity = bool(self._daily_moods.get(today))
            return has_activity

    def mark_recap_done(self, dt: Optional[datetime] = None) -> None:
        today = (datetime.now() if dt is None else dt).strftime("%Y-%m-%d")
        with self._lock:
            self._last_recap_date = today
            self._save_unlocked()

    def build_day_recap_context(self, dt: Optional[datetime] = None) -> str:
        """Build a compact factual summary of today's mood arc and reminders."""
        now_dt = datetime.now() if dt is None else dt
        today = now_dt.strftime("%Y-%m-%d")
        with self._lock:
            counts = dict(self._daily_moods.get(today) or {})
        top_moods = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:3]
        mood_str = (
            ", ".join(f"{m} ({c}x)" for m, c in top_moods)
            if top_moods
            else "calm/mostly neutral"
        )
        rem_done = 0
        rem_set = 0
        try:
            from Tools.reminder import get_reminder_history

            for row in get_reminder_history(limit=40):
                row_day = datetime.fromtimestamp(row["event_ts"]).strftime("%Y-%m-%d")
                if row_day == today:
                    if row["status"] == "triggered":
                        rem_done += 1
                    elif row["status"] == "set":
                        rem_set += 1
        except Exception:
            pass
        return (
            f"Today's recap data: moods noticed = {mood_str}; "
            f"reminders set = {rem_set}, completed/triggered = {rem_done}. "
            "Share a warm, human 2-sentence reflection (never read stats like a robot or use bullets)."
        )

    # --- #2 Multi-day mood journal & milestones ---

    def get_mood_trend(self, days: int = 3) -> Optional[str]:
        """Summarize notable multi-day emotional arcs (e.g. rough streak or rebound)."""
        with self._lock:
            ordered = sorted(self._daily_moods.keys())[-max(2, days) :]
            if len(ordered) < 2:
                return None
            dominant: List[str] = []
            for d in ordered:
                counts = self._daily_moods.get(d) or {}
                if not counts:
                    continue
                top_mood = max(counts.items(), key=lambda kv: kv[1])[0]
                dominant.append(top_mood)
        if len(dominant) >= 3 and all(m in _HEAVY_MOODS for m in dominant[-3:]):
            return (
                "MULTI-DAY EMOTIONAL ARC: The user has sounded heavy/stressed for 3 days in a row. "
                "Be extra gentle, supportive, and caring — never pushy."
            )
        if (
            len(dominant) >= 2
            and dominant[-2] in _HEAVY_MOODS
            and dominant[-1] in _POSITIVE_MOODS
        ):
            return (
                "MULTI-DAY EMOTIONAL ARC: The user seems to be bouncing back after a heavier day. "
                "Warmly share that lighter energy without overdoing it."
            )
        return None

    def capture_milestone(
        self, text: str, now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        clean = " ".join((text or "").split()).strip()
        if not clean or len(clean) < 6 or looks_secret(clean):
            return None
        if not _MILESTONE_RE.search(clean):
            return None
        ts = time.time() if now is None else float(now)
        snippet = redact(clean)[:140]
        with self._lock:
            # Prune expired milestones first.
            self._milestones = [
                m
                for m in self._milestones
                if (ts - float(m.get("ts") or 0.0)) <= _MILESTONE_TTL_S
            ]
            low = snippet.lower()
            for existing in self._milestones:
                if str(existing.get("text") or "").lower() == low:
                    return existing
            entry = {"text": snippet, "ts": ts, "asked": False}
            self._milestones.append(entry)
            self._milestones = self._milestones[-_MAX_MILESTONES:]
            self._save_unlocked()
            return entry

    def get_due_milestone(
        self,
        min_age_s: float = _MILESTONE_FOLLOWUP_MIN_S,
        mark_surfaced: bool = False,
        now: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        ts = time.time() if now is None else float(now)
        with self._lock:
            due = [
                m
                for m in self._milestones
                if not m.get("asked")
                and min_age_s <= (ts - float(m.get("ts") or 0.0)) <= _MILESTONE_TTL_S
            ]
            if not due:
                return None
            target = due[-1]
            if mark_surfaced:
                target["asked"] = True
                self._save_unlocked()
            return dict(target)

    # --- #7 Inside jokes & preference vibe memory ---

    def capture_vibe_note(
        self, text: str, now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        clean = " ".join((text or "").split()).strip()
        if not clean or len(clean) < 6 or looks_secret(clean):
            return None
        kind = ""
        for label, pat in _VIBE_PATTERNS:
            if pat.search(clean):
                kind = label
                break
        if not kind:
            return None
        snippet = redact(clean)[:140]
        ts = time.time() if now is None else float(now)
        with self._lock:
            low = snippet.lower()
            for existing in self._vibe_notes:
                if str(existing.get("text") or "").lower() == low:
                    existing["ts"] = ts
                    self._save_unlocked()
                    return existing
            entry = {"kind": kind, "text": snippet, "ts": ts}
            self._vibe_notes.append(entry)
            self._vibe_notes = self._vibe_notes[-_MAX_VIBE_NOTES:]
            self._save_unlocked()
            return entry

    def get_vibe_notes(self, limit: int = 6) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._vibe_notes[-limit:])

    # --- #8 Active listening / human backchanneling ("hmm...", "mm-hmm", humming) ---

    def build_backchannel_cue(
        self,
        text: str,
        *,
        mood: str = "neutral",
        language: str = "auto",
        speech_duration_s: float = 0.0,
        now: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Arm a subtle one-shot listening cue ('hmm...', 'mm-hmm...') for natural human turns."""
        if os.getenv("NOVA_BACKCHANNEL", "1").strip().lower() in ("0", "false", "no"):
            with self._lock:
                self._active_backchannel = None
            return None

        clean = " ".join((text or "").split()).strip()
        if not clean or _COMMAND_SKIP_RE.match(clean):
            return None

        words = len(clean.split())
        m = (mood or "neutral").strip().lower()
        is_heavy = m in _HEAVY_MOODS
        if not is_heavy and _MULTILINGUAL_QUERY_SKIP_RE.search(clean):
            return None
        if words < 8 and speech_duration_s < 4.0 and not is_heavy:
            return None

        ts = time.time() if now is None else float(now)
        try:
            cd = max(8.0, min(180.0, float(os.getenv("NOVA_BACKCHANNEL_COOLDOWN_SEC", str(_BACKCHANNEL_DEFAULT_COOLDOWN_S)))))
        except ValueError:
            cd = _BACKCHANNEL_DEFAULT_COOLDOWN_S

        with self._lock:
            if self._last_backchannel_at > 0 and (ts - self._last_backchannel_at) < cd:
                return None
            lang_key = _detect_backchannel_lang(clean, language)
            bucket = _backchannel_bucket(m)
            choices = _BACKCHANNEL_BANK[lang_key][bucket]
            # Rotate so Nova never repeats the exact same listening sound back-to-back.
            phrase = choices[self._backchannel_idx % len(choices)]
            if phrase == self._last_backchannel_phrase and len(choices) > 1:
                self._backchannel_idx += 1
                phrase = choices[self._backchannel_idx % len(choices)]
            self._backchannel_idx += 1
            self._last_backchannel_phrase = phrase
            self._last_backchannel_at = ts
            cue: Dict[str, Any] = {
                "phrase": phrase,
                "mood": m,
                "bucket": bucket,
                "lang": lang_key,
                "expires_at": ts + _BACKCHANNEL_TTL_S,
            }
            self._active_backchannel = cue
            return dict(cue)

    def clear_backchannel(self) -> bool:
        """Clear the active one-shot backchannel cue; return True if one was armed."""
        with self._lock:
            had = self._active_backchannel is not None
            self._active_backchannel = None
            return had

    def format_backchannel_block(self, now: Optional[float] = None) -> str:
        """Render a compact one-shot human active-listening cue."""
        with self._lock:
            cue = self._active_backchannel
            if not cue:
                return ""
            ts = time.time() if now is None else float(now)
            if ts >= float(cue.get("expires_at", 0.0)):
                self._active_backchannel = None
                return ""
            phrase = str(cue["phrase"])
            bucket = str(cue.get("bucket", "story"))
        tone_map = {
            "heavy": "very soft, warm, empathetic low hum/murmur",
            "excited": "bright, smiling, genuinely intrigued tone",
            "playful": "soft amused chuckle/hmm before responding",
            "thinking": "gentle thoughtful hum while considering what they said",
            "story": "soft relaxed attentive hum showing you really heard them",
        }
        return (
            f"LISTENING CUE (THIS TURN ONLY): Open gently with a soft, natural \"{phrase}\" "
            f"in a {tone_map.get(bucket, 'warm natural tone')}, take a tiny unhurried breath pause, "
            "then continue your short warm reply slowly. Do not repeat it mid-sentence."
        )

    def format_presence_block(
        self,
        *,
        dt: Optional[datetime] = None,
        repair_needed: bool = False,
        correction_needed: bool = False,
    ) -> str:
        """Render a compact prompt block for day rhythm, vibe notes, listening cue, and repair stance."""
        lines: List[str] = []
        if repair_needed:
            lines.append(format_repair_guidance())
        elif correction_needed:
            lines.append(format_correction_guidance())
        _, rhythm_line = get_day_rhythm(dt)
        if rhythm_line:
            lines.append(rhythm_line)
        trend_line = self.get_mood_trend()
        if trend_line:
            lines.append(trend_line)
        notes = self.get_vibe_notes(limit=6)
        if notes:
            items = "; ".join(f"[{n['kind']}] {n['text']}" for n in notes)
            lines.append(f"SHARED VIBE & INSIDE NOTES (honor subtly): {items}")
        bc_line = self.format_backchannel_block()
        if bc_line:
            lines.append(bc_line)
        return "\n".join(lines)


# Shared process-wide presence tracker used by prompts, agent, and token_server.
human_presence = HumanPresence(persist=True)
