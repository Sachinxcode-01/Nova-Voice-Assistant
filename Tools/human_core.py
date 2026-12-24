"""Unified coordinator & prompt budgeter for Nova's human-like subsystems.

Orchestrates:
- `speech_fillers` (`ZeroLatencyFiller`)
- `proactive_observer` (`ProactiveObserver`)
- `episodic_memory` (`EpisodicMemory`)
- `sound_cues` (`play_cue`)
- `banter_calibrator` (`BanterCalibrator`)
- `rituals` (`DailyRituals`)
- `habit_engine` (`HabitEngine`)
- `emotion_engine` (`EmotionEngine`)
- `night_mode` (`NightModeManager`)
- `voice_id` (`GuestContext`)

Every optional submodule call is fault-isolated so Nova keeps operating if any
single subsystem fails. Prompt output is capped at ~600 chars (~150 tokens).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("nova.human_core")

_MAX_CONTEXT_CHARS = 600

_COMPACT_REPAIR_RULES = (
    "[REPAIR RULES]\n"
    "- On interruption: pivot right away ('Got it—'); never say 'As I was saying'.\n"
    "- On correction: own it casually ('My bad—') without formal apology loops.\n"
    "- Speech format: never read raw Windows paths, full URLs, JSON keys, or line numbers aloud."
)

_SLOW_TOOL_CATEGORY: Dict[str, str] = {
    "analyze_screen": "vision",
    "read_screen_text": "vision",
    "describe_screen": "vision",
    "check_for_errors": "vision",
    "shop_from_screen": "vision",
    "search_web": "search",
    "search_my_files": "search",
    "summarize_local_document": "search",
    "index_folder": "search",
    "search_places": "search",
    "get_route_briefing": "search",
    "find_along_route": "search",
    "search_products": "search",
    "check_order_status": "search",
    "fix_code_error": "code",
    "vscode_explain_current_code": "code",
}

_HABIT_TOOL_MAP: Dict[str, tuple[str, str]] = {
    "turn_on_developer_mode": ("dev_mode", "developer_mode"),
    "get_morning_brief": ("morning_brief", "morning_brief"),
    "morning_brief": ("morning_brief", "morning_brief"),
    "get_weather": ("weather_brief", "weather"),
    "search_products": ("shopping_search", "shopping_search"),
}

_INTENSITY_FLOAT = {"mild": 0.35, "moderate": 0.65, "strong": 0.95}


def _safe_call(label: str, fn: Callable[[], Any], default: Any = None) -> Any:
    try:
        return fn()
    except Exception as exc:
        logger.debug("HumanCore [%s] skipped: %s", label, exc)
        return default


class HumanCore:
    """Single fault-tolerant lifecycle & prompt-budget coordinator."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._observer: Any = None
        self._filler: Any = None

    def _get_filler(self) -> Any:
        with self._lock:
            if self._filler is None:
                from Tools.speech_fillers import zero_latency_filler

                self._filler = zero_latency_filler
            return self._filler

    def build_human_context(
        self,
        is_greeting: bool = False,
        *,
        mood: Optional[str] = None,
        intensity: Optional[float] = None,
        is_night_mode: Optional[bool] = None,
        emotion_engine_obj: Any = None,
        max_chars: int = _MAX_CONTEXT_CHARS,
    ) -> str:
        """Assemble a conflict-free, <= ~600-char human context block in priority order."""
        # Resolve night mode & emotional snapshot safely
        night = bool(is_night_mode) if is_night_mode is not None else bool(
            _safe_call("night_mode", lambda: __import__("Tools.night_mode", fromlist=["night_mode"]).night_mode.is_active(), False)
        )

        emo_obj = emotion_engine_obj
        if emo_obj is None:
            try:
                from Tools.emotion_engine import EmotionEngine

                emo_obj = EmotionEngine(persist=False)
            except Exception:
                emo_obj = None

        cur_mood = mood
        cur_int = intensity
        if (cur_mood is None or cur_int is None) and emo_obj is not None:
            snap = _safe_call("emotion_snap", emo_obj.snapshot, None)
            if snap is not None:
                if cur_mood is None:
                    cur_mood = str(getattr(snap, "mood", "neutral") or "neutral")
                if cur_int is None:
                    raw_i = getattr(snap, "intensity", "mild")
                    cur_int = _INTENSITY_FLOAT.get(str(raw_i).lower(), float(getattr(snap, "confidence", 0.0) or 0.0))
        cur_mood = cur_mood or "neutral"
        cur_int = float(cur_int if cur_int is not None else 0.0)

        parts: List[str] = []

        # 1. Vocal delivery & mood
        if emo_obj is not None:
            if hasattr(emo_obj, "get_delivery_directive"):
                deliv = _safe_call("delivery", lambda: emo_obj.get_delivery_directive(night), "")
            else:
                deliv = ""
            if deliv:
                parts.append(str(deliv).strip())

        # 2. Social & Guest Privacy Gate
        guest_block = _safe_call(
            "guest",
            lambda: __import__("Tools.voice_id", fromlist=["format_guest_social_block"]).format_guest_social_block(),
            "",
        )
        if guest_block:
            parts.append(str(guest_block).strip())
        else:
            banter = _safe_call(
                "banter",
                lambda: __import__("Tools.banter_calibrator", fromlist=["banter_calibrator"]).banter_calibrator.get_banter_directive(
                    cur_mood, cur_int, night
                ),
                "",
            )
            if banter:
                parts.append(str(banter).strip())

        # 3. Conversational Repair Rules (compact 3-bullet form)
        parts.append(_COMPACT_REPAIR_RULES)

        # 4. Contextual Memory / Ritual / Habit — AT MOST ONE per turn
        #    (Skip private episodic memory when guest speaker is blocked.)
        extra = ""
        if is_greeting:
            ritual = _safe_call(
                "rituals",
                lambda: __import__("Tools.rituals", fromlist=["daily_rituals"]).daily_rituals.get_ritual_prompt_hint(
                    mood=cur_mood
                ),
                "",
            )
            if ritual:
                extra = str(ritual).strip()

        if not extra and not guest_block:
            ep = _safe_call(
                "episodic",
                lambda: __import__("Tools.episodic_memory", fromlist=["episodic_memory"]).episodic_memory.get_recent_context(
                    days=3, limit=3
                ),
                "",
            )
            if ep:
                extra = str(ep).strip()

        if not extra and not guest_block:
            habit = _safe_call(
                "habits",
                lambda: __import__("Tools.habit_engine", fromlist=["habit_engine"]).habit_engine.get_anticipated_habit_hint(),
                "",
            )
            if habit:
                extra = str(habit).strip()

        if extra:
            parts.append(extra)

        # Strict character budget (never drop the guest privacy shield!).
        cap = max(160, int(max_chars))
        joined = "\n".join(p for p in parts if p)
        if len(joined) <= cap:
            return joined

        # Preserve top-priority blocks and trim optional tail cleanly.
        out: List[str] = []
        used = 0
        for block in parts:
            sep = 1 if out else 0
            remaining = cap - used - sep
            if remaining <= 0:
                break
            if len(block) <= remaining:
                out.append(block)
                used += sep + len(block)
            elif len(out) < 2:
                # Never drop delivery or guest privacy shield completely.
                out.append(block[: max(0, remaining - 1)].rstrip() + "…")
                break
            else:
                out.append(block[: max(0, remaining - 1)].rstrip() + "…")
                break
        return "\n".join(out)

    def on_session_start(
        self,
        session: Any,
        loop: Any,
        get_active_window_fn: Callable[[], str],
        *,
        is_night_mode_fn: Optional[Callable[[], bool]] = None,
        is_busy_fn: Optional[Callable[[], bool]] = None,
        get_idle_seconds_fn: Optional[Callable[[], float]] = None,
        speak_fn: Any = None,
        on_nudge_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Initialize SoundCues, ZeroLatencyFiller, and start ProactiveObserver."""
        _safe_call("sound_cues_init", lambda: __import__("Tools.sound_cues", fromlist=["ensure_all_cues"]).ensure_all_cues())
        _safe_call("filler_init", self._get_filler)

        def _start_obs() -> None:
            from Tools.night_mode import night_mode
            from Tools.proactive_observer import ProactiveObserver, set_active_observer

            obs = ProactiveObserver(
                session=session,
                loop=loop,
                get_active_window_fn=get_active_window_fn,
                is_night_mode_fn=is_night_mode_fn or night_mode.is_active,
                is_busy_fn=is_busy_fn or (lambda: False),
                get_idle_seconds_fn=get_idle_seconds_fn,
                speak_fn=speak_fn,
                on_nudge_cb=on_nudge_cb,
            )
            with self._lock:
                self._observer = obs
            set_active_observer(obs)
            obs.start()

        _safe_call("observer_start", _start_obs)

    def on_tool_start(
        self,
        tool_name: str,
        args: Optional[Dict[str, Any]] = None,
        *,
        lang: str = "",
        skip_filler: bool = False,
        player: Optional[Callable[[Any], None]] = None,
    ) -> None:
        """Trigger ZeroLatencyFiller for slow tools and log habit events safely."""
        name = str(tool_name or "").strip()
        if not name:
            return
        cat = _SLOW_TOOL_CATEGORY.get(name)
        if cat and not skip_filler:
            _safe_call(
                "filler_play",
                lambda: self._get_filler().play_async(cat, lang=lang, player=player),
            )

        def _log_habit() -> None:
            from Tools.habit_engine import habit_engine

            arg_map = args if isinstance(args, dict) else {}
            if name in _HABIT_TOOL_MAP:
                h_cat, h_tgt = _HABIT_TOOL_MAP[name]
                habit_engine.record_habit_event(h_cat, h_tgt)
            elif name == "open_app":
                app = str(arg_map.get("app_name") or "").strip()
                if app:
                    habit_engine.record_habit_event("app_launch", app)
            elif name in ("toggle_soundscape", "play_focus_soundscape"):
                kind = str(arg_map.get("kind") or "focus").strip()
                habit_engine.record_habit_event("music_mode", f"soundscape_{kind}")

        _safe_call("habit_log", _log_habit)

    def on_agent_speaking(self) -> None:
        """Cut off any playing local filler immediately for clean audio handoff."""
        _safe_call("filler_interrupt", lambda: self._get_filler().interrupt())
        _safe_call(
            "thinking_filler_stop",
            lambda: __import__("Tools.thinking_filler", fromlist=["stop_thinking_filler"]).stop_thinking_filler(),
        )

    def on_session_closing(self, conversation_turns: List[Dict[str, Any]]) -> None:
        """Play night_settle cue, stop ProactiveObserver, and summarize session."""
        _safe_call(
            "sound_settle",
            lambda: __import__("Tools.sound_cues", fromlist=["play_cue"]).play_cue("night_settle", respect_night_mode=True),
        )

        def _stop_obs() -> None:
            from Tools.proactive_observer import set_active_observer

            with self._lock:
                obs = self._observer
                self._observer = None
            if obs is not None:
                obs.stop()
            set_active_observer(None)

        _safe_call("observer_stop", _stop_obs)
        _safe_call(
            "episodic_save",
            lambda: __import__("Tools.episodic_memory", fromlist=["episodic_memory"]).episodic_memory.summarize_and_save_session(
                list(conversation_turns or [])
            ),
        )


human_core = HumanCore()
