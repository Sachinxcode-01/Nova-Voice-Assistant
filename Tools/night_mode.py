"""Intelligent Night Mode manager for Nova (default window: 22:00–00:00).

Features (zero UI changes required):
- Automatic local-time scheduling between 10:00 PM (22:00) and 12:00 AM (00:00),
  configurable via `NOVA_NIGHT_START` / `NOVA_NIGHT_END` / `NOVA_NIGHT_MODE_ENABLED`.
- Manual voice/text overrides (`on`, `off`, `auto`, `status`) across English,
  Hindi/Hinglish, and Kannada (Romanized + native scripts), persisted in `nova.db`.
- Clean override expiry: overriding OFF at 10:15 PM keeps Night Mode off for
  tonight's window and automatically resets to `auto` once the window ends.
- Snapshot & seamless restoration of normal runtime settings (notifications,
  idle follow-up timing/cap, and optional master volume ducking via
  `NOVA_NIGHT_VOLUME`).
- Soft, calming, caring prompt block steering voice delivery and reducing
  interruptions without ever speaking meta-labels or stage directions.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from Tools.nova_store import kv_get, kv_set

_KV_KEY = "night_mode_v1"

# Default schedule: 10:00 PM (22:00) to 12:00 AM (00:00 / 24:00).
_DEFAULT_START_MIN = 22 * 60
_DEFAULT_END_MIN = 0  # Midnight (interpreted as 24:00 when start > end)

_CMD_ON_RE = re.compile(
    r"(?:\b(?:turn\s+on|enable|start|activate|switch\s+to|enter)\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|"
    r"\b(?:night|sleep|quiet)\s*mode\s+(?:on|enable|start|activate|chalu|shuru|karo|lagao|madu|maadi|aagali)\b|"
    r"\b(?:night|sleep)\s+mode\s+(?:on|chalu)\s+karo\b|"
    r"(?:रात्रि|नाइट|स्लीप)\s*मोड\s*(?:चालू|ऑन|शुरू)|"
    r"(?:ನೈಟ್|ಸ್ಲೀಪ್)\s*ಮೋಡ್\s*(?:ಆನ್|ಚಾಲು|ಶುರು))",
    re.I,
)

_CMD_OFF_RE = re.compile(
    r"(?:\b(?:turn\s+off|disable|stop|exit|deactivate|leave|close)\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|"
    r"\b(?:night|sleep|quiet)\s*mode\s+(?:off|disable|stop|band|hatao|hatado|aapu|off\s+karo|band\s+karo|maadi)\b|"
    r"\b(?:switch\s+to|back\s+to|enable)\s+(?:the\s+)?(?:normal|day|regular)\s*mode\b|"
    r"\b(?:normal|day)\s*mode\s*(?:on|please|karo)?$|"
    r"(?:रात्रि|नाइट|स्लीप)\s*मोड\s*(?:बंद|ऑफ|हटा)|"
    r"(?:ನೈಟ್|ಸ್ಲೀಪ್)\s*ಮೋಡ್\s*(?:ಆಫ್|ಬಂದ್|ನಿಲ್ಲಿಸಿ))",
    re.I,
)

_CMD_AUTO_RE = re.compile(
    r"(?:\b(?:night|sleep|quiet)\s*mode\s+(?:auto|automatic|schedule|default|reset)\b|"
    r"\b(?:auto|automatic|reset)\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|"
    r"(?:नाइट|रात्रि)\s*मोड\s*(?:ऑटो|रीसेट)|"
    r"(?:ನೈಟ್)\s*ಮೋಡ್\s*(?:ಆಟೋ|ರೀಸೆಟ್))",
    re.I,
)

_CMD_STATUS_RE = re.compile(
    r"(?:\bis\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\s+(?:on|active|enabled|off)\b|"
    r"\b(?:night|sleep|quiet)\s*mode\s+status\b|"
    r"\bstatus\s+of\s+(?:the\s+)?(?:night|sleep|quiet)\s*mode\b|"
    r"(?:नाइट|रात्रि)\s*मोड\s*(?:चालू\s*है|ऑन\s*है|स्टेटस)|"
    r"(?:ನೈಟ್)\s*ಮೋಡ್\s*(?:ಆನ್\s*ಇದೆಯಾ|ಸ್ಟೇಟಸ್))",
    re.I,
)


def _parse_hhmm(value: str, fallback_min: int) -> int:
    raw = (value or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", raw)
    if not m:
        return fallback_min
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return fallback_min
    return hh * 60 + mm


def get_schedule_minutes() -> Tuple[int, int]:
    """Return configured `(start_min, end_min)` in minutes since midnight."""
    start = _parse_hhmm(os.getenv("NOVA_NIGHT_START", "22:00"), _DEFAULT_START_MIN)
    end = _parse_hhmm(os.getenv("NOVA_NIGHT_END", "00:00"), _DEFAULT_END_MIN)
    return start, end


def is_night_mode_enabled() -> bool:
    return os.getenv("NOVA_NIGHT_MODE_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    )


def is_scheduled_window(
    dt: Optional[datetime] = None,
    start_min: Optional[int] = None,
    end_min: Optional[int] = None,
) -> bool:
    """True when `dt` falls inside `[start_min, end_min)` (default 22:00–00:00)."""
    now_dt = datetime.now() if dt is None else dt
    cfg_start, cfg_end = get_schedule_minutes()
    s = cfg_start if start_min is None else start_min
    e = cfg_end if end_min is None else end_min
    cur = now_dt.hour * 60 + now_dt.minute
    if s == e:
        return False
    if e == 0 and s > 0:
        # 22:00 -> 00:00 means [22:00, 24:00).
        return cur >= s
    if s < e:
        return s <= cur < e
    # Wrap-around window, e.g. 22:00 -> 06:00.
    return cur >= s or cur < e


def _format_hhmm(total_min: int) -> str:
    hh = (total_min // 60) % 24
    mm = total_min % 60
    suffix = "AM" if hh < 12 else "PM"
    h12 = 12 if (hh % 12 == 0) else (hh % 12)
    return f"{h12}:{mm:02d} {suffix}"


def format_schedule_label() -> str:
    s, e = get_schedule_minutes()
    return f"{_format_hhmm(s)} to {_format_hhmm(e)}"


def parse_night_mode_command(text: str) -> Optional[str]:
    """Parse a natural voice/text override command.

    Returns `"on"`, `"off"`, `"auto"`, `"status"`, or `None`.
    """
    clean = " ".join((text or "").split()).strip()
    if not clean or len(clean) < 4:
        return None
    if _CMD_STATUS_RE.search(clean):
        return "status"
    if _CMD_AUTO_RE.search(clean):
        return "auto"
    if _CMD_OFF_RE.search(clean):
        return "off"
    if _CMD_ON_RE.search(clean):
        return "on"
    return None


@dataclass
class NightModeState:
    active: bool = False
    override: str = "auto"  # auto | force_on | force_off
    reason: str = "normal"  # scheduled | manual_on | manual_off | normal
    schedule: str = "10:00 PM to 12:00 AM"
    override_seen_window: bool = False
    saved_settings: Dict[str, Any] = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "active": self.active,
            "override": self.override,
            "reason": self.reason,
            "schedule": self.schedule,
            "saved_settings": dict(self.saved_settings),
            "updated_at": round(self.updated_at, 2),
        }


def _read_system_volume() -> Optional[int]:
    """Read Windows master volume percentage via pycaw (returns None if unavailable)."""
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(interface, POINTER(IAudioEndpointVolume))
        return int(round(float(vol.GetMasterVolumeLevelScalar()) * 100))
    except Exception:
        return None


def _write_system_volume(level: int) -> bool:
    """Set Windows master volume percentage via pycaw without speaking."""
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        clamped = max(0, min(100, int(level)))
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(interface, POINTER(IAudioEndpointVolume))
        vol.SetMasterVolumeLevelScalar(clamped / 100.0, None)
        return True
    except Exception:
        return False


def _configured_night_volume() -> Optional[int]:
    raw = os.getenv("NOVA_NIGHT_VOLUME", "").strip()
    if not raw:
        return None
    try:
        return max(0, min(100, int(raw)))
    except ValueError:
        return None


class NightModeManager:
    """Coordinates Night Mode schedule, manual overrides, and clean restoration."""

    def __init__(
        self,
        *,
        persist: bool = True,
        volume_getter: Optional[Callable[[], Optional[int]]] = None,
        volume_setter: Optional[Callable[[int], bool]] = None,
    ) -> None:
        self._persist = persist
        self._volume_getter = volume_getter or _read_system_volume
        self._volume_setter = volume_setter or _write_system_volume
        self._lock = threading.Lock()
        self._override = "auto"
        self._override_window_key = ""
        self._override_seen_window = False
        self._active = False
        self._reason = "normal"
        self._saved_settings: Dict[str, Any] = {}
        self._updated_at = time.time()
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
            ov = str(data.get("override") or "auto")
            if ov in ("auto", "force_on", "force_off"):
                self._override = ov
            self._override_window_key = str(data.get("override_window_key") or "")
            self._override_seen_window = bool(data.get("override_seen_window"))
            saved = data.get("saved_settings")
            if isinstance(saved, dict):
                self._saved_settings = saved
        except Exception:
            pass

    def _save(self) -> None:
        if not self._persist:
            return
        try:
            payload = {
                "override": self._override,
                "override_window_key": self._override_window_key,
                "override_seen_window": self._override_seen_window,
                "saved_settings": self._saved_settings,
                "updated_at": self._updated_at,
            }
            kv_set(_KV_KEY, json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass

    def _resolve_unlocked(self, dt: datetime) -> Tuple[bool, str]:
        in_win = is_night_mode_enabled() and is_scheduled_window(dt)
        today_key = dt.strftime("%Y-%m-%d")

        if self._override == "force_off":
            # Keep suppressed only for the window it was turned off in.
            if not in_win and (
                self._override_seen_window or self._override_window_key != today_key
            ):
                self._override = "auto"
                self._override_window_key = ""
                self._override_seen_window = False
            elif in_win:
                self._override_seen_window = True
                return False, "manual_off"
            else:
                return False, "manual_off"

        if self._override == "force_on":
            if in_win:
                self._override_seen_window = True
                return True, "manual_on"
            if self._override_seen_window:
                # Scheduled night window finished (past 12:00 AM) — restore normal automatically.
                self._override = "auto"
                self._override_window_key = ""
                self._override_seen_window = False
            else:
                return True, "manual_on"

        if in_win:
            return True, "scheduled"
        return False, "normal"

    def evaluate(
        self,
        dt: Optional[datetime] = None,
        normal_settings: Optional[Dict[str, Any]] = None,
    ) -> Tuple[NightModeState, Optional[str], Optional[Dict[str, Any]]]:
        """Evaluate current Night Mode state and apply enter/exit transitions.

        Returns `(state, transition, restored_settings)` where:
        - `transition` is `"entered"`, `"exited"`, or `None`.
        - `restored_settings` holds the exact saved normal settings when exiting.
        """
        now_dt = datetime.now() if dt is None else dt
        transition: Optional[str] = None
        restored: Optional[Dict[str, Any]] = None
        target_vol = _configured_night_volume()
        duck_vol: Optional[int] = None
        restore_vol: Optional[int] = None

        with self._lock:
            prev_active = self._active
            new_active, new_reason = self._resolve_unlocked(now_dt)
            self._active = new_active
            self._reason = new_reason
            self._updated_at = time.time()

            if new_active and not prev_active:
                transition = "entered"
                saved = dict(normal_settings or {})
                if target_vol is not None:
                    cur_vol = self._volume_getter()
                    if cur_vol is not None and cur_vol > target_vol:
                        saved["volume"] = cur_vol
                        duck_vol = target_vol
                self._saved_settings = saved
                self._save()
            elif not new_active and (prev_active or self._saved_settings):
                if prev_active:
                    transition = "exited"
                restored = dict(self._saved_settings)
                if "volume" in restored:
                    restore_vol = int(restored["volume"])
                self._saved_settings = {}
                self._save()

            state = NightModeState(
                active=self._active,
                override=self._override,
                reason=self._reason,
                schedule=format_schedule_label(),
                override_seen_window=self._override_seen_window,
                saved_settings=dict(self._saved_settings),
                updated_at=self._updated_at,
            )

        # Perform audio hardware calls outside the lock.
        if duck_vol is not None:
            self._volume_setter(duck_vol)
        elif restore_vol is not None:
            self._volume_setter(restore_vol)

        return state, transition, restored

    def set_override(
        self,
        command: str,
        dt: Optional[datetime] = None,
        normal_settings: Optional[Dict[str, Any]] = None,
    ) -> Tuple[NightModeState, Optional[str], Optional[Dict[str, Any]], str]:
        """Apply a manual voice/text override (`on`, `off`, `auto`, `status`)."""
        now_dt = datetime.now() if dt is None else dt
        cmd = (command or "").strip().lower()
        today_key = now_dt.strftime("%Y-%m-%d")
        in_win = is_night_mode_enabled() and is_scheduled_window(now_dt)

        if cmd == "status":
            state, transition, restored = self.evaluate(
                dt=now_dt, normal_settings=normal_settings
            )
            if state.active:
                label = "manually" if state.reason == "manual_on" else "automatically"
                msg = f"Night Mode is currently on ({label}, schedule {state.schedule})."
            else:
                msg = f"Night Mode is off. It runs automatically from {state.schedule}."
            return state, transition, restored, msg

        with self._lock:
            if cmd == "on":
                self._override = "force_on"
                self._override_window_key = today_key
                self._override_seen_window = in_win
            elif cmd == "off":
                self._override = "force_off"
                self._override_window_key = today_key
                self._override_seen_window = in_win
            elif cmd == "auto":
                self._override = "auto"
                self._override_window_key = ""
                self._override_seen_window = False
            self._updated_at = time.time()
            self._save()

        state, transition, restored = self.evaluate(
            dt=now_dt, normal_settings=normal_settings
        )
        if cmd == "on":
            msg = "Night Mode is on. Keeping things soft, calm, and quiet."
        elif cmd == "off":
            msg = "Night Mode is off. Everything is back to normal."
        else:
            msg = (
                f"Night Mode is back on automatic schedule ({state.schedule}); "
                f"currently {'on' if state.active else 'off'}."
            )
        return state, transition, restored, msg

    def is_active(self, dt: Optional[datetime] = None) -> bool:
        if dt is None:
            with self._lock:
                return self._active
        state, _, _ = self.evaluate(dt=dt)
        return state.active

    def snapshot(self) -> NightModeState:
        with self._lock:
            return NightModeState(
                active=self._active,
                override=self._override,
                reason=self._reason,
                schedule=format_schedule_label(),
                override_seen_window=self._override_seen_window,
                saved_settings=dict(self._saved_settings),
                updated_at=self._updated_at,
            )

    def format_prompt_block(self) -> str:
        """Compact Night Mode steering block for Gemini Live and text chat."""
        with self._lock:
            active = self._active
            sched = format_schedule_label()
        if not active:
            return ""
        return (
            f"NIGHT MODE ACTIVE ({sched} — apply silently, never say mode tags aloud):\n"
            "- Voice delivery: soft, hushed, warm, calming, unhurried, and noticeably gentler than daytime — "
            "with smooth relaxed pauses and zero loud, shrill, or rapid-fire energy.\n"
            "- Conversation style: caring, peaceful, winding-down tone — keep replies short, reassuring, and easy "
            "to listen to late in the evening. Gently care about rest, eye strain, water, or sleep when natural, "
            "without lecturing or nagging.\n"
            "- Reduced interruptions: stay concise and quiet-minded; avoid unnecessary chatter, follow-up nagging, "
            "or over-explaining. If the user asks to turn off Night Mode, confirm briefly and warmly."
        )


# Shared process-wide manager used by prompts, agent, and token_server.
night_mode = NightModeManager(persist=True)
