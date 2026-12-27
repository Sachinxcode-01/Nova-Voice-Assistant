"""Proactive "Tap-on-the-Shoulder" Screen Observer for Nova.

Monitors active Windows application focus and continuous session duration in a
daemon thread (every 15 seconds) without interrupting active conversations,
quiet hours, or AFK users.

- Trigger A (IDE / Terminal Friction Dwell): >= 12 min on the same dev window.
- Trigger B (Continuous Screen Marathon): >= 90 min without a 10-min idle break.
- Schedules LiveKit replies safely across threads via
  `asyncio.run_coroutine_threadsafe(..., self._loop)`.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from typing import Any, Awaitable, Callable, Optional

from livekit.agents import function_tool

logger = logging.getLogger("nova.proactive_observer")

_DEV_DWELL_RE = re.compile(
    r"(?:visual\s+studio\s+code|vscode|powershell|\bcmd\b|windows\s+terminal|"
    r"pycharm|cursor|error|traceback|exception)",
    re.I,
)

_POLL_INTERVAL_S = 15.0
_STARTUP_GRACE_S = 600.0  # No nudge during the first 10 minutes of startup
_DEFAULT_COOLDOWN_S = 1800.0  # Max 1 proactive nudge every 30 minutes
_DWELL_TRIGGER_S = 720.0  # 12 minutes on the same dev/error window
_MARATHON_TRIGGER_S = 5400.0  # 90 minutes continuous screen work
_AFK_IDLE_S = 180.0  # Do not nudge an empty chair (> 3 min idle)
_SESSION_RESET_IDLE_S = 600.0  # Reset marathon timer after > 10 min idle

_ACTIVE_OBSERVER: Optional["ProactiveObserver"] = None
_ACTIVE_LOCK = threading.Lock()


def set_active_observer(observer: Optional["ProactiveObserver"]) -> None:
    """Register the live ProactiveObserver instance for voice control tools."""
    global _ACTIVE_OBSERVER
    with _ACTIVE_LOCK:
        _ACTIVE_OBSERVER = observer


def get_active_observer() -> Optional["ProactiveObserver"]:
    with _ACTIVE_LOCK:
        return _ACTIVE_OBSERVER


class ProactiveObserver:
    """Thread-safe active-window & focus-marathon observer."""

    def __init__(
        self,
        session: Any,
        loop: asyncio.AbstractEventLoop,
        get_active_window_fn: Callable[[], str],
        is_night_mode_fn: Callable[[], bool],
        is_busy_fn: Callable[[], bool],
        get_idle_seconds_fn: Optional[Callable[[], float]] = None,
        *,
        speak_fn: Optional[Callable[[Any, str], Awaitable[Any]]] = None,
        on_nudge_cb: Optional[Callable[[str], None]] = None,
        poll_interval_s: float = _POLL_INTERVAL_S,
        nudge_cooldown_s: float = _DEFAULT_COOLDOWN_S,
        startup_grace_s: float = _STARTUP_GRACE_S,
        dwell_trigger_s: float = _DWELL_TRIGGER_S,
        marathon_trigger_s: float = _MARATHON_TRIGGER_S,
        afk_idle_s: float = _AFK_IDLE_S,
        session_reset_idle_s: float = _SESSION_RESET_IDLE_S,
        enabled: bool = True,
        time_fn: Callable[[], float] = time.time,
    ) -> None:
        self._session = session
        self._loop = loop
        self._get_active_window = get_active_window_fn
        self._is_night_mode = is_night_mode_fn
        self._is_busy = is_busy_fn
        self._get_idle_seconds = get_idle_seconds_fn
        self._speak_fn = speak_fn
        self._on_nudge_cb = on_nudge_cb
        self._poll_interval_s = max(0.5, float(poll_interval_s))
        self._dwell_trigger_s = float(dwell_trigger_s)
        self._marathon_trigger_s = float(marathon_trigger_s)
        self._afk_idle_s = float(afk_idle_s)
        self._session_reset_idle_s = float(session_reset_idle_s)
        self._time_fn = time_fn

        now = self._time_fn()
        self._lock = threading.Lock()
        self._last_title: str = ""
        self._same_window_since: float = now
        self._session_start: float = now
        # Initialized so no nudge fires during the first 10 minutes of startup.
        self._nudge_cooldown: float = float(nudge_cooldown_s)
        self._last_nudge_time: float = now - self._nudge_cooldown + float(startup_grace_s)
        self._enabled: bool = bool(enabled)

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def set_enabled(self, enabled: bool) -> bool:
        with self._lock:
            self._enabled = bool(enabled)
            return self._enabled

    def record_nudge_time(self, now: Optional[float] = None) -> None:
        """Advance cooldown when another proactive loop already nudged."""
        ts = self._time_fn() if now is None else float(now)
        with self._lock:
            self._last_nudge_time = max(self._last_nudge_time, ts)

    def status(self) -> dict[str, Any]:
        now = self._time_fn()
        with self._lock:
            dwell_min = max(0.0, (now - self._same_window_since) / 60.0)
            session_min = max(0.0, (now - self._session_start) / 60.0)
            cd_left = max(0.0, self._nudge_cooldown - (now - self._last_nudge_time))
            return {
                "enabled": self._enabled,
                "running": bool(self._thread is not None and self._thread.is_alive()),
                "last_title": self._last_title,
                "dwell_minutes": round(dwell_min, 1),
                "session_minutes": round(session_min, 1),
                "cooldown_remaining_s": round(cd_left, 1),
            }

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="nova-proactive-observer",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.evaluate_once()
            except Exception as exc:
                logger.debug("ProactiveObserver tick skipped: %s", exc)
            self._stop_event.wait(self._poll_interval_s)

    def _trigger_nudge(self, instructions: str) -> bool:
        """Schedule a proactive LiveKit reply safely onto the session event loop."""
        if self._session is None or self._loop is None:
            return False
        if self._loop.is_closed():
            return False

        async def _send() -> None:
            if self._speak_fn is not None:
                await self._speak_fn(self._session, instructions)
            else:
                await self._session.generate_reply(instructions=instructions)

        try:
            future = asyncio.run_coroutine_threadsafe(_send(), self._loop)
            future.add_done_callback(self._log_future_error)
            return True
        except Exception as exc:
            logger.debug("ProactiveObserver dispatch failed: %s", exc)
            return False

    @staticmethod
    def _log_future_error(future: Any) -> None:
        try:
            exc = future.exception()
            if exc is not None:
                logger.debug("ProactiveObserver reply error: %s", exc)
        except Exception:
            pass

    def evaluate_once(self, now: Optional[float] = None) -> Optional[str]:
        """Run one evaluation step. Returns triggered kind ('dwell'|'marathon') or None."""
        ts = self._time_fn() if now is None else float(now)

        # Read external probes outside the lock.
        idle_s = 0.0
        if self._get_idle_seconds is not None:
            try:
                idle_s = max(0.0, float(self._get_idle_seconds() or 0.0))
            except Exception:
                idle_s = 0.0

        try:
            title = str(self._get_active_window() or "").strip()
        except Exception:
            title = ""

        try:
            night = bool(self._is_night_mode())
        except Exception:
            night = False

        try:
            busy = bool(self._is_busy())
        except Exception:
            busy = False

        instruction: Optional[str] = None
        kind: Optional[str] = None

        with self._lock:
            # Always keep window dwell and marathon break state accurate.
            if idle_s > self._session_reset_idle_s:
                self._session_start = ts

            if title != self._last_title:
                self._last_title = title
                self._same_window_since = ts

            if not self._enabled or night or busy or idle_s > self._afk_idle_s:
                return None

            # Never interrupt an active voice/video call or meeting.
            if title:
                try:
                    from Tools.proactive_presence import classify_window

                    if classify_window(title) == "call":
                        return None
                except Exception:
                    pass

            if (ts - self._last_nudge_time) < self._nudge_cooldown:
                return None

            dwell_s = ts - self._same_window_since
            session_s = ts - self._session_start

            # Trigger A: IDE / Terminal Friction Dwell (>= 12 minutes on same dev window)
            if title and dwell_s >= self._dwell_trigger_s and _DEV_DWELL_RE.search(title):
                dwell_minutes = int(dwell_s // 60)
                instruction = (
                    f"[PROACTIVE SYSTEM EVENT: The user has been focused on '{title}' for "
                    f"{dwell_minutes} minutes without switching windows. Offer a brief, "
                    "low-pressure check-in asking if they are debugging something or want "
                    "you to inspect the screen. Keep it under 12 words.]"
                )
                kind = "dwell"
                self._last_nudge_time = ts
            # Trigger B: Continuous Screen Marathon (>= 90 minutes without 10-min idle break)
            elif session_s >= self._marathon_trigger_s:
                self._session_start = ts
                instruction = (
                    "[PROACTIVE SYSTEM EVENT: The user has been working continuously for "
                    "90 minutes. Gently remind them to grab water or stretch their eyes in "
                    "one warm, casual sentence.]"
                )
                kind = "marathon"
                self._last_nudge_time = ts

        if instruction is not None:
            # Play soft proactive_tap cue + visual orb pulse 300ms before speaking.
            try:
                from Tools.sound_cues import play_cue

                play_cue("proactive_tap", respect_night_mode=True)
            except Exception:
                pass
            if self._on_nudge_cb is not None:
                try:
                    self._on_nudge_cb(kind or "nudge")
                except Exception:
                    pass
            if not self._stop_event.is_set():
                self._stop_event.wait(0.3)
            if self._trigger_nudge(instruction):
                try:
                    from Tools.proactive_presence import proactive_presence

                    proactive_presence.record_external_nudge(ts)
                except Exception:
                    pass
                return kind
        return None


@function_tool()
async def set_proactive_nudges(enabled: bool) -> str:
    """Turn Nova's proactive screen check-ins and break reminders on or off."""
    obs = get_active_observer()
    if obs is None:
        return "Proactive observer isn't active right now."
    state = obs.set_enabled(enabled)
    return (
        "Got it, proactive check-ins are now enabled."
        if state
        else "Got it, I've paused proactive check-ins."
    )


@function_tool()
async def proactive_nudge_status() -> str:
    """Check whether Nova's proactive screen check-ins are enabled and current dwell time."""
    obs = get_active_observer()
    if obs is None:
        return "Proactive observer isn't active right now."
    st = obs.status()
    label = "enabled" if st["enabled"] else "paused"
    return (
        f"Proactive nudges are {label} "
        f"(current window dwell: {st['dwell_minutes']:.0f} min, "
        f"session stretch: {st['session_minutes']:.0f} min, "
        f"cooldown remaining: {st['cooldown_remaining_s']:.0f}s)."
    )
