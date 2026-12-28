"""Deep Autobiographical & Shared Memory for Nova (persisted in nova.db).

Zero extra API calls, zero extra deps — reuses `Tools.nova_store` (`kv_get`,
`kv_set`, `looks_secret`, `redact`):
- Episodic "Story" Recall: stores brief daily summaries of what the user worked
  on or struggled with, then naturally asks 1–10 days later if it got sorted out.
- Preference Learning Without Asking: silently tracks preferred shopping stores,
  favorite ByTune songs, code-formatting/tooling habits, and recurring choices.
- Opinionated Personality & Gentle Pushback: keeps light, consistent tastes and
  playful one-shot pushback (e.g. 40+ browser tabs or procrastinating on a
  task marked important) while ALWAYS obeying the user's command.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from Tools.nova_store import kv_get, kv_set, looks_secret, redact

_KV_KEY = "shared_memory_v1"
_MAX_EPISODES = 40
_EPISODE_TTL_DAYS = 30
_MAX_IMPORTANT_TASKS = 10
_MAX_PREF_ITEMS_PER_CAT = 20
_PUSHBACK_TTL_S = 25.0
_PROCRASTINATE_MIN_AGE_S = 1800.0  # 30 min after marking a task important

# Episodic story cues (English, Hindi/Hinglish, Kannada).
_STRUGGLE_RE = re.compile(
    r"(?:\b(?:build\s+(?:issue|error|fail\w*)|compile\s+error|bug\s+(?:in|with)|"
    r"stuck\s+on|not\s+working|keeps?\s+(?:crashing|failing)|debugging|traceback|"
    r"deploy(?:ment)?\s+fail\w*|dependency\s+conflict|broken\s+\w+|error\s+in|"
    r"timeout\s+issue|struggling\s+with|issue\s+with)\b|"
    r"(?:एरर|बग|फंस\s*गया|काम\s*नहीं\s*कर\s*रहा|ಬಗ್|ಎರರ್))",
    re.I,
)

_WORK_RE = re.compile(
    r"(?:\b(?:working\s+on|building|implementing|refactoring|migrating|setting\s+up|"
    r"fixing|finishing|shipping|integrating|testing|writing\s+(?:a|the))\b|"
    r"(?:बना\s*रहा|काम\s*कर\s*रहा|ಕೆಲಸ\s*ಮಾಡ್ತಿದ್ದೀನಿ))",
    re.I,
)

# Marked-important task cues.
_IMPORTANT_RE = re.compile(
    r"(?:\b(?:important(?:\s+task)?|high\s+priority|must\s+finish|urgent\s+task|"
    r"need\s+to\s+finish\s+today|deadline\s+(?:today|tomorrow|tonight)|"
    r"don'?t\s+let\s+me\s+forget|zaroori\s+kaam|mukhya\s+kelasa)\b|"
    r"(?:जरूरी\s*काम|ज़रूरी\s*काम|ಮುಖ್ಯ\s*ಕೆಲಸ))",
    re.I,
)

_TASK_DONE_RE = re.compile(
    r"(?:\b(?:finished|completed|done\s+with|wrapped\s+up|sorted\s+out|fixed\s+it|"
    r"ho\s+gaya|khatam\s+kar\s+diya|mugisde|aaytu)\b|"
    r"(?:हो\s*गया|खत्म\s*कर\s*दिया|ಮುಗಿಸಿದೆ))",
    re.I,
)

# Distraction / procrastination cues (checked only when an important task is open).
_DISTRACTION_RE = re.compile(
    r"(?:\b(?:youtube|netflix|instagram|reels|reddit|tiktok|twitch|steam|valorant|"
    r"pubg|bgmi|gta|memes?|scroll(?:ing)?\s+twitter|timepass|binge\s+watch)\b)",
    re.I,
)

_TAB_COUNT_RE = re.compile(
    r"\b(\d{2,3})\s+(?:browser\s+)?tabs?\b",
    re.I,
)

# Silent preference / code-style cues.
_CODE_STYLE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("tabs", re.compile(r"\buse\s+tabs\b|\bindent\s+with\s+tabs\b", re.I)),
    ("spaces", re.compile(r"\buse\s+(?:\d+\s+)?spaces\b|\bindent\s+with\s+spaces\b", re.I)),
    ("pytest", re.compile(r"\bpytest\b", re.I)),
    ("unittest", re.compile(r"\bunittest\b", re.I)),
    ("ruff", re.compile(r"\bruff\b", re.I)),
    ("black", re.compile(r"\bblack\s+formatter\b|\bformat\s+with\s+black\b", re.I)),
    ("type hints", re.compile(r"\btype\s+hints?\b|\btype\s+annotations?\b", re.I)),
    ("concise code", re.compile(r"\bkeep\s+(?:the\s+)?code\s+(?:short|concise|minimal)\b", re.I)),
    ("detailed comments", re.compile(r"\badd\s+(?:detailed\s+)?comments\b", re.I)),
    ("functional style", re.compile(r"\bfunctional\s+(?:style|programming)\b", re.I)),
    ("single quotes", re.compile(r"\bsingle\s+quotes?\b", re.I)),
    ("double quotes", re.compile(r"\bdouble\s+quotes?\b", re.I)),
)

_EXPLICIT_PREF_RE = re.compile(
    r"\b(?:i\s+(?:always\s+)?prefer|i\s+usually\s+(?:pick|use)|always\s+use)\s+"
    r"([a-zA-Z0-9][a-zA-Z0-9 .+#_-]{1,36})",
    re.I,
)


def is_shared_memory_enabled() -> bool:
    return os.getenv("NOVA_SHARED_MEMORY_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _extract_topic(text: str) -> str:
    clean = " ".join((text or "").split()).strip()
    if looks_secret(clean):
        return ""
    return redact(clean)[:140]


def _default_state() -> Dict[str, Any]:
    return {
        "episodes": [],
        "prefs": {
            "shopping_store": {},
            "favorite_songs": {},
            "code_style": {},
            "general": {},
        },
        "important_tasks": [],
    }


class SharedMemoryManager:
    """Long-term episodic memory, silent preference learning, and playful pushback."""

    def __init__(self, *, persist: bool = True, pushback_cooldown_s: float = 1800.0) -> None:
        self._persist = persist
        self._pushback_cooldown_s = max(0.0, float(pushback_cooldown_s))
        self._lock = threading.Lock()
        self._state: Dict[str, Any] = _default_state()
        self._pending_pushback: Optional[Dict[str, Any]] = None
        self._last_pushback_at: float = -1e9
        self._pending_greeting_episode_id: Optional[str] = None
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
            base = _default_state()
            if isinstance(data.get("episodes"), list):
                base["episodes"] = [e for e in data["episodes"] if isinstance(e, dict)][-_MAX_EPISODES:]
            if isinstance(data.get("prefs"), dict):
                for cat in base["prefs"]:
                    raw_cat = data["prefs"].get(cat)
                    if isinstance(raw_cat, dict):
                        base["prefs"][cat] = {
                            str(k): int(v) for k, v in raw_cat.items() if isinstance(v, (int, float))
                        }
            if isinstance(data.get("important_tasks"), list):
                base["important_tasks"] = [
                    t for t in data["important_tasks"] if isinstance(t, dict)
                ][-_MAX_IMPORTANT_TASKS:]
            self._state = base
        except Exception:
            pass

    def _save_unlocked(self) -> None:
        if not self._persist:
            return
        try:
            from Tools.memory_bank import is_temporary_memory_mode

            if is_temporary_memory_mode():
                return
        except ImportError:
            pass
        try:
            kv_set(_KV_KEY, json.dumps(self._state, ensure_ascii=False))
        except Exception:
            pass

    def _prune_unlocked(self, now_dt: datetime) -> None:
        cutoff = (now_dt - timedelta(days=_EPISODE_TTL_DAYS)).strftime("%Y-%m-%d")
        self._state["episodes"] = [
            e for e in self._state["episodes"] if str(e.get("date") or "") >= cutoff
        ][-_MAX_EPISODES:]
        self._state["important_tasks"] = self._state["important_tasks"][-_MAX_IMPORTANT_TASKS:]

    # ------------------------------------------------------------------
    # 1. Episodic "Story" Recall
    # ------------------------------------------------------------------

    def record_episode(
        self,
        summary: str,
        *,
        kind: str = "work",
        dt: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        if not is_shared_memory_enabled():
            return None
        snippet = _extract_topic(summary)
        if len(snippet) < 10:
            return None
        now_dt = datetime.now() if dt is None else dt
        day_str = now_dt.strftime("%Y-%m-%d")
        weekday = now_dt.strftime("%A")
        low = snippet.lower()
        ep_id = f"{day_str}:{kind}:{hashlib.sha1(low.encode('utf-8')).hexdigest()[:8]}"

        with self._lock:
            self._prune_unlocked(now_dt)
            for existing in self._state["episodes"]:
                if existing.get("date") == day_str and existing.get("summary", "").lower() == low:
                    return dict(existing)
                # Prefer upgrading same-day similar snippet if struggle > work
                if existing.get("date") == day_str and existing.get("summary", "").lower()[:28] == low[:28]:
                    if kind == "struggle" and existing.get("kind") != "struggle":
                        existing["kind"] = "struggle"
                        existing["summary"] = snippet
                        self._save_unlocked()
                    return dict(existing)
            entry: Dict[str, Any] = {
                "id": ep_id,
                "date": day_str,
                "weekday": weekday,
                "kind": kind if kind in ("struggle", "work", "goal") else "work",
                "summary": snippet,
                "ts": now_dt.timestamp(),
                "followed_up": False,
            }
            self._state["episodes"].append(entry)
            self._state["episodes"] = self._state["episodes"][-_MAX_EPISODES:]
            self._save_unlocked()
            return dict(entry)

    def get_followup_episode(
        self,
        *,
        dt: Optional[datetime] = None,
        min_age_days: int = 1,
        max_age_days: int = 10,
        mark_surfaced: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Return the best past struggle/work episode ready for a natural check-in."""
        if not is_shared_memory_enabled():
            return None
        now_dt = datetime.now() if dt is None else dt
        today_date = now_dt.date()
        candidates: List[Tuple[int, int, Dict[str, Any]]] = []
        with self._lock:
            for ep in self._state["episodes"]:
                if ep.get("followed_up"):
                    continue
                try:
                    ep_date = datetime.strptime(str(ep.get("date") or ""), "%Y-%m-%d").date()
                except ValueError:
                    continue
                age_days = (today_date - ep_date).days
                if not (min_age_days <= age_days <= max_age_days):
                    continue
                prio = 2 if ep.get("kind") == "struggle" else (1 if ep.get("kind") == "goal" else 0)
                candidates.append((prio, -age_days, ep))
            if not candidates:
                return None
            candidates.sort(key=lambda t: (t[0], t[1]), reverse=True)
            chosen = candidates[0][2]
            if mark_surfaced:
                chosen["followed_up"] = True
                self._save_unlocked()
            return dict(chosen)

    def peek_episode_greeting_hint(self, *, dt: Optional[datetime] = None) -> str:
        ep = self.get_followup_episode(dt=dt, mark_surfaced=False)
        if not ep:
            return ""
        with self._lock:
            self._pending_greeting_episode_id = str(ep.get("id") or "")
        weekday = ep.get("weekday") or "the other day"
        return (
            f'From {weekday}, the user worked on/struggled with: "{ep["summary"]}". '
            "Naturally weave in one brief friendly check-in asking if it got sorted out (don't sound robotic)."
        )

    def mark_greeted_episode(self) -> bool:
        with self._lock:
            ep_id = self._pending_greeting_episode_id
            self._pending_greeting_episode_id = None
            if not ep_id:
                return False
            for ep in self._state["episodes"]:
                if str(ep.get("id") or "") == ep_id:
                    ep["followed_up"] = True
                    self._save_unlocked()
                    return True
        return False

    def get_recent_episodes(self, limit: int = 5) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(e) for e in self._state["episodes"][-max(1, limit) :]]

    # ------------------------------------------------------------------
    # 2. Silent Preference Learning
    # ------------------------------------------------------------------

    def record_preference_signal(self, category: str, value: str, *, weight: int = 1) -> bool:
        """Silently increment a preference signal (never stores secrets)."""
        if not is_shared_memory_enabled():
            return False
        cat = category if category in ("shopping_store", "favorite_songs", "code_style", "general") else "general"
        clean = " ".join((value or "").split()).strip()
        if len(clean) < 2 or len(clean) > 60 or looks_secret(clean):
            return False
        key = clean.lower()
        with self._lock:
            bucket = self._state["prefs"].setdefault(cat, {})
            bucket[key] = int(bucket.get(key, 0)) + max(1, int(weight))
            if len(bucket) > _MAX_PREF_ITEMS_PER_CAT:
                keep = sorted(bucket.items(), key=lambda kv: kv[1], reverse=True)[:_MAX_PREF_ITEMS_PER_CAT]
                self._state["prefs"][cat] = dict(keep)
            self._save_unlocked()
        return True

    def get_learned_preferences(self) -> Dict[str, List[str]]:
        """Return confident learned preferences (stores/songs need >=2 hits)."""
        out: Dict[str, List[str]] = {}
        with self._lock:
            prefs = self._state["prefs"]
            stores = sorted(
                ((k, v) for k, v in prefs.get("shopping_store", {}).items() if v >= 2),
                key=lambda kv: kv[1],
                reverse=True,
            )
            if stores:
                out["shopping_store"] = [stores[0][0]]
            songs = sorted(
                ((k, v) for k, v in prefs.get("favorite_songs", {}).items() if v >= 2),
                key=lambda kv: kv[1],
                reverse=True,
            )
            if songs:
                out["favorite_songs"] = [k for k, _ in songs[:3]]
            styles = sorted(
                prefs.get("code_style", {}).items(),
                key=lambda kv: kv[1],
                reverse=True,
            )
            if styles:
                out["code_style"] = [k for k, _ in styles[:3]]
            general = sorted(
                prefs.get("general", {}).items(),
                key=lambda kv: kv[1],
                reverse=True,
            )
            if general:
                out["general"] = [k for k, _ in general[:3]]
        return out

    # ------------------------------------------------------------------
    # 3. Important Tasks & Opinionated Gentle Pushback
    # ------------------------------------------------------------------

    def record_important_task(self, text: str, *, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
        snippet = _extract_topic(text)
        if len(snippet) < 6:
            return None
        ts = time.time() if now is None else float(now)
        with self._lock:
            for existing in self._state["important_tasks"]:
                if not existing.get("done") and existing.get("text", "").lower() == snippet.lower():
                    return dict(existing)
            entry = {"text": snippet, "ts": ts, "done": False}
            self._state["important_tasks"].append(entry)
            self._state["important_tasks"] = self._state["important_tasks"][-_MAX_IMPORTANT_TASKS:]
            self._save_unlocked()
            return dict(entry)

    def resolve_important_task(self) -> bool:
        with self._lock:
            for task in reversed(self._state["important_tasks"]):
                if not task.get("done"):
                    task["done"] = True
                    self._save_unlocked()
                    return True
        return False

    def _arm_pushback_unlocked(self, kind: str, message: str, ts: float) -> Optional[Dict[str, str]]:
        if (ts - self._last_pushback_at) < self._pushback_cooldown_s:
            return None
        self._last_pushback_at = ts
        cue = {"kind": kind, "message": message, "expires_at": ts + _PUSHBACK_TTL_S}
        self._pending_pushback = cue
        return {"kind": kind, "message": message}

    def observe_tab_count(self, count: int, *, now: Optional[float] = None) -> Optional[Dict[str, str]]:
        """Trigger a light tease when the user opens a mountain of browser tabs."""
        if not is_shared_memory_enabled() or int(count) < 25:
            return None
        ts = time.time() if now is None else float(now)
        with self._lock:
            return self._arm_pushback_unlocked(
                "many_tabs",
                f"Lightly tease them about having {int(count)} tabs open, then STILL obey their request immediately.",
                ts,
            )

    def clear_pushback(self) -> bool:
        with self._lock:
            had = self._pending_pushback is not None
            self._pending_pushback = None
            return had

    # ------------------------------------------------------------------
    # Unified per-turn hook
    # ------------------------------------------------------------------

    def observe_turn(
        self,
        text: str,
        *,
        dt: Optional[datetime] = None,
        now: Optional[float] = None,
    ) -> Optional[Dict[str, str]]:
        """Silently extract episodes, preferences, important tasks, and pushback cues."""
        if not is_shared_memory_enabled():
            return None
        clean = " ".join((text or "").split()).strip()
        if len(clean) < 5 or looks_secret(clean):
            return None
        now_dt = datetime.now() if dt is None else dt
        ts = now_dt.timestamp() if now is None else float(now)

        # 1. Episodic story capture
        if _STRUGGLE_RE.search(clean):
            self.record_episode(clean, kind="struggle", dt=now_dt)
        elif _WORK_RE.search(clean):
            self.record_episode(clean, kind="work", dt=now_dt)

        # 2. Silent preference capture
        for label, pat in _CODE_STYLE_PATTERNS:
            if pat.search(clean):
                self.record_preference_signal("code_style", label)
        pref_m = _EXPLICIT_PREF_RE.search(clean)
        if pref_m:
            val = pref_m.group(1).strip(" .,!?;:")
            if val and not any(lbl == val.lower() for lbl, _ in _CODE_STYLE_PATTERNS):
                self.record_preference_signal("general", val)

        # 3. Important tasks + completion
        if _IMPORTANT_RE.search(clean):
            self.record_important_task(clean, now=ts)
            self.record_episode(clean, kind="goal", dt=now_dt)
        elif _TASK_DONE_RE.search(clean):
            self.resolve_important_task()

        # 4. Opinionated gentle pushback (always obeys user's command!)
        tab_m = _TAB_COUNT_RE.search(clean)
        if tab_m:
            cnt = int(tab_m.group(1))
            if cnt >= 25:
                return self.observe_tab_count(cnt, now=ts)

        if _DISTRACTION_RE.search(clean):
            with self._lock:
                open_imp = [
                    t
                    for t in self._state["important_tasks"]
                    if not t.get("done") and (ts - float(t.get("ts") or 0.0)) >= _PROCRASTINATE_MIN_AGE_S
                ]
                if open_imp:
                    task_txt = str(open_imp[-1].get("text") or "")[:70]
                    return self._arm_pushback_unlocked(
                        "procrastination",
                        f'Playfully tease them once for drifting off when they marked "{task_txt}" important, then obey their command anyway.',
                        ts,
                    )
        return None

    def format_prompt_block(self, *, now: Optional[float] = None) -> str:
        """Compact prompt block for learned prefs + active pushback cue."""
        if not is_shared_memory_enabled():
            return ""
        ts = time.time() if now is None else float(now)
        lines: List[str] = []

        prefs = self.get_learned_preferences()
        pref_parts: List[str] = []
        if prefs.get("shopping_store"):
            pref_parts.append(f"usually picks {prefs['shopping_store'][0].title()} for shopping")
        if prefs.get("favorite_songs"):
            pref_parts.append(f"favorite ByTune songs: {', '.join(s.title() for s in prefs['favorite_songs'])}")
        if prefs.get("code_style"):
            pref_parts.append(f"code style: {', '.join(prefs['code_style'])}")
        if prefs.get("general"):
            pref_parts.append(f"prefers: {', '.join(prefs['general'])}")
        if pref_parts:
            lines.append("LEARNED PREFERENCES (adapt silently, don't ask): " + "; ".join(pref_parts) + ".")

        with self._lock:
            cue = self._pending_pushback
            if cue and ts < float(cue.get("expires_at") or 0.0):
                lines.append(f"LIGHT PUSHBACK CUE (THIS TURN ONLY): {cue['message']}")
            elif cue:
                self._pending_pushback = None

        return "\n".join(lines)


shared_memory = SharedMemoryManager(persist=True)
