"""Proactive "Tap-on-the-Shoulder" Intelligence for Nova.

Combines existing `win32_polling.get_active_window_info()`, local `mss` frame
access (`Tools.screen_analyzer.latest_screen_frame()`), and the local Tesseract
error watcher (`Tools.power_tools.error_watcher`) — zero extra cloud calls:

- Screen-context nudges: stuck on the same IDE/terminal error for 10 min, or
  staring at a blank document late at night (skipped on sensitive windows).
- Smart break & posture reminders: triggered right after closing a heavy IDE
  session or finishing a long call (with Alt-Tab grace period), never rigid timers.
- Silent co-working presence: deep-focus quiet companion mode with occasional
  low-key encouragement, automatic call volume duck/restore, and gentle
  late-night coding softening (respecting manual Night Mode OFF overrides).
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from Tools.night_mode import (
    _read_system_volume,
    _write_system_volume,
)

_IDE_RE = re.compile(
    r"\b(visual studio code|vs\s*code|cursor|pycharm|intellij|webstorm|goland|rider|clion|"
    r"windows terminal|powershell|pwsh|command prompt|\bcmd\b|bash|wsl|warp|wezterm|alacritty|"
    r"terminal|neovim|nvim)\b",
    re.I,
)

_CALL_RE = re.compile(
    r"\b(zoom meeting|zoom workplace|google meet|meet\.google\.com|microsoft teams|"
    r"msteams|discord(?:\s*-\s*voice|\s*call)?|slack\s*huddle|whatsapp\s*(?:voice|video)?\s*call|"
    r"skype|webex|facetime|call\s+with)\b",
    re.I,
)

_DOC_RE = re.compile(
    r"\b(microsoft word|\bword\b|google docs|notion|obsidian|libreoffice writer|"
    r"notepad\+?\+?|typora|docs\.google\.com|untitled\s*-?\s*notepad|document\d*)\b",
    re.I,
)


def _env_bool(name: str, default: bool = True) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "no", "off")


def _env_float(name: str, default: float, min_val: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_val, float(raw))
    except ValueError:
        return default


def _env_int(name: str, default: Optional[int]) -> Optional[int]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    if raw.lower() in ("off", "none", "disable", "disabled"):
        return None
    try:
        return max(0, min(100, int(raw)))
    except ValueError:
        return default


def is_proactive_enabled() -> bool:
    return _env_bool("NOVA_PROACTIVE_ENABLED", True)


def classify_window(window_title: str) -> str:
    """Classify an active window title as 'call', 'ide', 'doc', or 'other'."""
    title = (window_title or "").strip()
    if not title:
        return "other"
    if _CALL_RE.search(title):
        return "call"
    if _IDE_RE.search(title):
        return "ide"
    if _DOC_RE.search(title):
        return "doc"
    return "other"


def is_late_night_hour(dt: Optional[datetime] = None) -> bool:
    """True during late-night hours (22:00–05:00 local time)."""
    hour = (datetime.now() if dt is None else dt).hour
    return hour >= 22 or hour < 5


def is_screen_frame_blank(jpeg_bytes: bytes) -> bool:
    """Heuristic blank-document check on a local mss frame (zero cloud calls).

    Returns True when the frame is overwhelmingly uniform (e.g. blank white/dark
    editor canvas with almost no text or UI detail).
    """
    if not jpeg_bytes:
        return False
    try:
        import numpy as np
        from PIL import Image

        img = Image.open(io.BytesIO(jpeg_bytes)).convert("L")
        # Crop out taskbar/chrome borders so blank editor body dominates the check.
        w, h = img.size
        if w >= 200 and h >= 200:
            img = img.crop((int(w * 0.12), int(h * 0.16), int(w * 0.88), int(h * 0.86)))
        arr = np.asarray(img.resize((64, 36), Image.BILINEAR), dtype=np.float32)
        if arr.size == 0:
            return False
        std = float(np.std(arr))
        # Also check fraction of pixels close to the median background tone.
        median = float(np.median(arr))
        near_bg = float(np.mean(np.abs(arr - median) <= 12.0))
        return std < 8.5 and near_bg > 0.96
    except Exception:
        return False


def _default_blank_doc_check() -> bool:
    try:
        from Tools.screen_analyzer import latest_screen_frame

        pair = latest_screen_frame()
        if pair is None:
            return False
        jpg_bytes, meta = pair
        if not jpg_bytes or meta.get("stream_age_s", 0.0) > 60.0:
            return False
        return is_screen_frame_blank(jpg_bytes)
    except Exception:
        return False


def _default_is_sensitive(window_title: str) -> bool:
    try:
        from Tools.screen_analyzer import is_sensitive_screen

        return bool(is_sensitive_screen(window_title))
    except Exception:
        return False


@dataclass
class ProactiveTickResult:
    nudges: List[Dict[str, str]] = field(default_factory=list)
    transitions: List[str] = field(default_factory=list)
    category: str = "other"
    on_call: bool = False
    focus_mode: bool = False
    late_coding_quiet: bool = False


class ProactivePresenceManager:
    """Tracks active window bursts, stuck errors, blank late docs, and co-working state."""

    def __init__(
        self,
        *,
        error_stuck_s: Optional[float] = None,
        blank_doc_s: Optional[float] = None,
        ide_burst_min_s: Optional[float] = None,
        call_burst_min_s: Optional[float] = None,
        burst_grace_s: Optional[float] = None,
        focus_enter_s: Optional[float] = None,
        encouragement_after_s: Optional[float] = None,
        nudge_cooldown_s: Optional[float] = None,
        max_idle_s: float = 300.0,
        volume_getter: Optional[Callable[[], Optional[int]]] = None,
        volume_setter: Optional[Callable[[int], bool]] = None,
        blank_doc_checker: Optional[Callable[[], bool]] = None,
        sensitive_checker: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self._error_stuck_s = (
            _env_float("NOVA_PROACTIVE_ERROR_STUCK_SEC", 600.0, 10.0)
            if error_stuck_s is None
            else error_stuck_s
        )
        self._blank_doc_s = (
            _env_float("NOVA_PROACTIVE_BLANK_DOC_SEC", 300.0, 10.0)
            if blank_doc_s is None
            else blank_doc_s
        )
        self._ide_burst_min_s = (
            _env_float("NOVA_PROACTIVE_IDE_BURST_SEC", 2700.0, 10.0)
            if ide_burst_min_s is None
            else ide_burst_min_s
        )
        self._call_burst_min_s = (
            _env_float("NOVA_PROACTIVE_CALL_BURST_SEC", 1500.0, 10.0)
            if call_burst_min_s is None
            else call_burst_min_s
        )
        self._burst_grace_s = (
            _env_float("NOVA_PROACTIVE_GRACE_SEC", 90.0, 5.0)
            if burst_grace_s is None
            else burst_grace_s
        )
        self._focus_enter_s = (
            _env_float("NOVA_PROACTIVE_FOCUS_SEC", 1200.0, 10.0)
            if focus_enter_s is None
            else focus_enter_s
        )
        self._encouragement_after_s = (
            _env_float("NOVA_PROACTIVE_ENCOURAGE_SEC", 3600.0, 30.0)
            if encouragement_after_s is None
            else encouragement_after_s
        )
        self._nudge_cooldown_s = (
            _env_float("NOVA_PROACTIVE_COOLDOWN_SEC", 1800.0, 0.0)
            if nudge_cooldown_s is None
            else nudge_cooldown_s
        )
        self._max_idle_s = max_idle_s
        self._volume_getter = volume_getter or _read_system_volume
        self._volume_setter = volume_setter or _write_system_volume
        self._blank_doc_checker = blank_doc_checker or _default_blank_doc_check
        self._sensitive_checker = sensitive_checker or _default_is_sensitive

        self._lock = threading.Lock()
        self._last_nudge_at: float = -1e9
        self._last_category: str = "other"

        # Activity burst tracking (for smart post-session breaks).
        self._burst_cat: str = ""
        self._burst_started_at: float = 0.0
        self._burst_last_seen_at: float = 0.0

        # Deep focus companion state (continuous ide or doc).
        self._focus_started_at: Optional[float] = None
        self._focus_last_seen_at: float = 0.0
        self._focus_mode: bool = False
        self._focus_encouraged: bool = False

        # Call & late-night coding quiet adaptation.
        self._on_call: bool = False
        self._late_coding_quiet: bool = False
        self._user_quiet: bool = False
        self._duck_reason: str = ""  # "" | "call" | "late_coding"
        self._saved_volume: Optional[int] = None

        # Screen-context nudge trackers.
        self._stuck_err_sig: str = ""
        self._stuck_err_since: float = 0.0
        self._nudged_err_sigs: set[str] = set()
        self._doc_started_at: float = 0.0
        self._doc_title: str = ""
        self._doc_blank_nudged: bool = False

    def _can_nudge_unlocked(self, now: float) -> bool:
        if self._on_call:
            return False
        return (now - self._last_nudge_at) >= self._nudge_cooldown_s

    def _emit_nudge_unlocked(
        self, res: ProactiveTickResult, now: float, kind: str, prompt: str
    ) -> None:
        self._last_nudge_at = now
        res.nudges.append({"kind": kind, "prompt": prompt})

    def _target_volume(self, reason: str) -> Optional[int]:
        if not _env_bool("NOVA_PROACTIVE_AUTO_VOLUME", True):
            return None
        if reason == "call":
            return _env_int("NOVA_PROACTIVE_CALL_VOLUME", 20)
        if reason == "late_coding":
            return _env_int("NOVA_PROACTIVE_LATE_VOLUME", 25)
        return None

    def tick(
        self,
        *,
        window_title: str,
        error_info: Optional[Dict[str, Any]] = None,
        idle_s: float = 0.0,
        dt: Optional[datetime] = None,
        now: Optional[float] = None,
        night_mode_override: str = "auto",
        night_mode_active: bool = False,
    ) -> ProactiveTickResult:
        """Advance proactive presence state for one polling tick."""
        res = ProactiveTickResult()
        if not is_proactive_enabled():
            return res

        ts = time.time() if now is None else float(now)
        now_dt = datetime.now() if dt is None else dt
        late = is_late_night_hour(now_dt)
        title = (window_title or "").strip()
        cat = classify_window(title)
        res.category = cat
        sensitive = self._sensitive_checker(title) if title else False
        is_user_away = idle_s >= self._max_idle_s

        duck_to: Optional[int] = None
        restore_to: Optional[int] = None
        check_blank_doc = False

        with self._lock:
            self._last_category = cat

            # 1. Activity burst lifecycle (IDE / Call) with Alt-Tab grace window.
            if cat in ("ide", "call"):
                if self._burst_cat == cat:
                    self._burst_last_seen_at = ts
                else:
                    if self._burst_cat and (ts - self._burst_last_seen_at) >= self._burst_grace_s:
                        self._close_burst_unlocked(res, ts)
                    elif self._burst_cat and self._burst_cat != cat:
                        # Switching directly between IDE and call ends the previous burst cleanly.
                        self._close_burst_unlocked(res, ts)
                    self._burst_cat = cat
                    self._burst_started_at = ts
                    self._burst_last_seen_at = ts
            elif self._burst_cat and (ts - self._burst_last_seen_at) >= self._burst_grace_s:
                self._close_burst_unlocked(res, ts)

            # 2. Call-mode quiet state.
            want_call = self._burst_cat == "call"
            if want_call and not self._on_call:
                self._on_call = True
                res.transitions.append("call_entered")
            elif not want_call and self._on_call:
                self._on_call = False
                res.transitions.append("call_exited")

            # 3. Late-night coding quiet adaptation (respects manual Night Mode OFF).
            want_late_coding = (
                self._burst_cat == "ide"
                and late
                and night_mode_override != "force_off"
                and not night_mode_active
            )
            if want_late_coding and not self._late_coding_quiet:
                self._late_coding_quiet = True
                res.transitions.append("late_coding_entered")
            elif not want_late_coding and self._late_coding_quiet:
                self._late_coding_quiet = False
                res.transitions.append("late_coding_exited")

            # 4. Volume ducking / restoration plan (call overrides late_coding).
            desired_reason = (
                "call" if self._on_call else ("late_coding" if self._late_coding_quiet else "")
            )
            if desired_reason != self._duck_reason:
                if desired_reason:
                    target = self._target_volume(desired_reason)
                    if target is not None:
                        duck_to = target
                        self._duck_reason = desired_reason
                    else:
                        self._duck_reason = ""
                else:
                    if self._saved_volume is not None:
                        restore_to = self._saved_volume
                        self._saved_volume = None
                    self._duck_reason = ""

            # 5. Deep focus companion presence (continuous ide or doc).
            if cat in ("ide", "doc") and not is_user_away:
                if self._focus_started_at is None:
                    self._focus_started_at = ts
                    self._focus_encouraged = False
                self._focus_last_seen_at = ts
                focus_dur = ts - self._focus_started_at
                if not self._focus_mode and focus_dur >= self._focus_enter_s:
                    self._focus_mode = True
                    res.transitions.append("focus_entered")
                if (
                    self._focus_mode
                    and not self._focus_encouraged
                    and focus_dur >= self._encouragement_after_s
                    and self._can_nudge_unlocked(ts)
                ):
                    self._focus_encouraged = True
                    self._emit_nudge_unlocked(
                        res,
                        ts,
                        "focus_encouragement",
                        "They've been in deep focus for a long stretch. Offer one very soft, low-key word of encouragement (under 12 words), zero interruption vibe.",
                    )
            elif (
                self._focus_started_at is not None
                and (ts - self._focus_last_seen_at) >= self._burst_grace_s
            ):
                if self._focus_mode:
                    res.transitions.append("focus_exited")
                self._focus_started_at = None
                self._focus_last_seen_at = 0.0
                self._focus_mode = False
                self._focus_encouraged = False

            # 6. Screen-context nudge A: stuck on same terminal/IDE error.
            if cat == "ide" and not sensitive and not is_user_away and error_info:
                snippet = str(error_info.get("snippet") or "").strip()
                if snippet:
                    sig = hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:12]
                    if sig != self._stuck_err_sig:
                        self._stuck_err_sig = sig
                        det = float(error_info.get("detected_at") or ts)
                        self._stuck_err_since = det if 0 < det <= ts else ts
                    elif (
                        sig not in self._nudged_err_sigs
                        and (ts - self._stuck_err_since) >= self._error_stuck_s
                        and self._can_nudge_unlocked(ts)
                    ):
                        self._nudged_err_sigs.add(sig)
                        if len(self._nudged_err_sigs) > 32:
                            self._nudged_err_sigs = {sig}
                        self._emit_nudge_unlocked(
                            res,
                            ts,
                            "error_stuck",
                            f'Hey, you\'ve been looking at that error for a while ("{snippet[:90]}") — want me to take a look?',
                        )
            elif cat != "ide" and self._burst_cat != "ide":
                self._stuck_err_sig = ""
                self._stuck_err_since = 0.0

            # 7. Screen-context nudge B: staring at a blank document late at night.
            # Allow quiet staring longer than general away timeout (up to 15 min),
            # since a stuck writer often stops typing while looking at the page.
            doc_away = idle_s >= max(self._max_idle_s * 3.0, 900.0)
            if cat == "doc" and late and not sensitive and not doc_away:
                if self._doc_title != title:
                    self._doc_title = title
                    self._doc_started_at = ts
                    self._doc_blank_nudged = False
                elif (
                    not self._doc_blank_nudged
                    and (ts - self._doc_started_at) >= self._blank_doc_s
                    and self._can_nudge_unlocked(ts)
                ):
                    check_blank_doc = True
            elif cat != "doc":
                self._doc_title = ""
                self._doc_started_at = 0.0
                self._doc_blank_nudged = False

            res.on_call = self._on_call
            res.focus_mode = self._focus_mode
            res.late_coding_quiet = self._late_coding_quiet

        # Hardware / screen checks outside the lock.
        if duck_to is not None:
            cur_vol = self._volume_getter()
            if cur_vol is not None and cur_vol > duck_to:
                with self._lock:
                    if self._saved_volume is None:
                        self._saved_volume = cur_vol
                self._volume_setter(duck_to)
        elif restore_to is not None:
            self._volume_setter(restore_to)

        if check_blank_doc and self._blank_doc_checker():
            with self._lock:
                if not self._doc_blank_nudged and self._can_nudge_unlocked(ts):
                    self._doc_blank_nudged = True
                    self._emit_nudge_unlocked(
                        res,
                        ts,
                        "blank_doc_late",
                        "It looks like you've been staring at a blank page late at night — want to brainstorm a quick starting line, or call it a night?",
                    )

        return res

    def _close_burst_unlocked(self, res: ProactiveTickResult, now: float) -> None:
        cat = self._burst_cat
        dur = max(0.0, self._burst_last_seen_at - self._burst_started_at)
        self._burst_cat = ""
        self._burst_started_at = 0.0
        self._burst_last_seen_at = 0.0

        # Defer break check slightly if call just ended (on_call clears right after this).
        was_on_call = self._on_call
        if cat == "call" and dur >= self._call_burst_min_s:
            mins = max(1, int(round(dur / 60.0)))
            if (now - self._last_nudge_at) >= self._nudge_cooldown_s:
                self._emit_nudge_unlocked(
                    res,
                    now,
                    "break_after_call",
                    f"Nice work wrapping up that ~{mins}-minute call. Gently suggest grabbing water and a 2-minute stretch/posture reset.",
                )
        elif cat == "ide" and dur >= self._ide_burst_min_s and not was_on_call:
            mins = max(1, int(round(dur / 60.0)))
            if (now - self._last_nudge_at) >= self._nudge_cooldown_s:
                self._emit_nudge_unlocked(
                    res,
                    now,
                    "break_after_ide",
                    f"You just wrapped a heavy ~{mins}-minute coding stretch. Gently suggest water or a quick 2-minute stretch and shoulder roll.",
                )

    def record_external_nudge(self, now: Optional[float] = None) -> None:
        """Advance cooldown when another proactive observer already nudged."""
        ts = time.time() if now is None else float(now)
        with self._lock:
            self._last_nudge_at = max(self._last_nudge_at, ts)

    def set_user_quiet(self, quiet: bool) -> None:
        """Enable or disable explicit user-requested quiet mode."""
        with self._lock:
            self._user_quiet = bool(quiet)

    def is_user_quiet(self) -> bool:
        """True only when the user explicitly asked Nova to keep quiet."""
        with self._lock:
            return self._user_quiet

    def should_suppress_idle(self) -> bool:
        """True only when the user explicitly asked for quiet or is on a call."""
        with self._lock:
            return self._user_quiet or self._on_call

    def restore_volume(self) -> None:
        """Restore any ducked volume cleanly on shutdown."""
        with self._lock:
            vol = self._saved_volume
            self._saved_volume = None
            self._duck_reason = ""
        if vol is not None:
            self._volume_setter(vol)

    def format_prompt_block(self) -> str:
        """Compact silent co-working guidance block for live instructions."""
        with self._lock:
            on_call = self._on_call
            focus = self._focus_mode
            late_coding = self._late_coding_quiet
            user_quiet = self._user_quiet
        if not (on_call or focus or late_coding or user_quiet):
            return ""
        lines: List[str] = ["SILENT CO-WORKING PRESENCE (apply silently, never name mode labels):"]
        if user_quiet:
            lines.append("- The user explicitly asked you to keep quiet — stay quiet unless directly addressed.")
        if on_call:
            lines.append("- The user appears to be on a call right now — stay ultra-quiet and concise unless directly addressed.")
        if focus and not user_quiet:
            lines.append("- The user is working in deep focus: stay actively engaged and helpful unless they explicitly ask you to keep quiet.")
        if late_coding:
            lines.append("- Late-night coding detected: speak softly, warmly, and unhurriedly to keep the room calm.")
        return "\n".join(lines)


proactive_presence = ProactivePresenceManager()


# ---------------------------------------------------------------------------
# Unified in-memory context snapshot + adaptive feedback gate
# ---------------------------------------------------------------------------

_FEEDBACK_KV_KEY = "nudge_feedback_v1"
_FEEDBACK_LOCK = threading.Lock()


def build_context_snapshot(
    window_title: str = "",
    *,
    idle_s: float = 0.0,
    is_fullscreen: bool = False,
    typing_active: bool = False,
    memory_query: str = "",
    upcoming_reminders: Optional[List[str]] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Assemble one lightweight context snapshot (active window, focus/idle, reminders, FTS5 matches)."""
    ts = time.time() if now is None else float(now)
    cat = classify_window(window_title)
    memories: List[str] = []
    if memory_query.strip():
        try:
            from Tools.nova_store import search_memory_archive

            hits = search_memory_archive(memory_query.strip(), limit=3)
            for h in hits:
                snippet = str(h.get("content") or h.get("text") or "").strip()
                if snippet:
                    memories.append(snippet[:140])
        except Exception:
            pass
    return {
        "ts": ts,
        "window_title": (window_title or "").strip()[:120],
        "window_category": cat,
        "idle_s": max(0.0, float(idle_s)),
        "is_fullscreen": bool(is_fullscreen),
        "typing_active": bool(typing_active),
        "on_call": cat == "call",
        "upcoming_reminders": list(upcoming_reminders or [])[:5],
        "memory_matches": memories,
    }


def _load_feedback() -> Dict[str, Dict[str, Any]]:
    try:
        import json

        from Tools.nova_store import kv_get

        raw = kv_get(_FEEDBACK_KV_KEY)
        if raw:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_feedback(data: Dict[str, Dict[str, Any]]) -> None:
    try:
        import json

        from Tools.nova_store import kv_set

        kv_set(_FEEDBACK_KV_KEY, json.dumps(data, ensure_ascii=False))
    except Exception:
        pass


def record_nudge_feedback(topic: str, action: str, *, now: Optional[float] = None) -> Dict[str, Any]:
    """Record user nudge feedback ('dismiss' | 'snooze' | 'helpful') in nova_store."""
    key = (topic or "").strip().lower() or "general"
    act = (action or "").strip().lower()
    if act not in ("dismiss", "snooze", "helpful"):
        raise ValueError(f"Unsupported feedback action: {action!r}")
    ts = time.time() if now is None else float(now)
    with _FEEDBACK_LOCK:
        data = _load_feedback()
        entry = data.setdefault(
            key, {"dismiss": 0, "snooze": 0, "helpful": 0, "last_fired_at": 0.0, "snooze_until": 0.0}
        )
        entry[act] = int(entry.get(act, 0)) + 1
        entry["last_action_at"] = ts
        if act == "snooze":
            entry["snooze_until"] = ts + 1800.0  # 30 min snooze
        _save_feedback(data)
        return dict(entry)


def nudge_should_fire(
    topic: str,
    snapshot: Dict[str, Any],
    *,
    base_cooldown_s: float = 600.0,
    now: Optional[float] = None,
) -> bool:
    """Relevance + cooldown gate: block during calls/fullscreen/active typing and scale by feedback."""
    if snapshot.get("on_call") or snapshot.get("is_fullscreen") or snapshot.get("typing_active"):
        return False
    ts = time.time() if now is None else float(now)
    key = (topic or "").strip().lower() or "general"
    with _FEEDBACK_LOCK:
        data = _load_feedback()
        entry = data.get(key) or {}
    if ts < float(entry.get("snooze_until", 0.0)):
        return False
    dismisses = int(entry.get("dismiss", 0))
    helpful = int(entry.get("helpful", 0))
    # Back off exponentially on repeated dismissals; tighten slightly when marked helpful.
    mult = min(8.0, 1.0 + max(0, dismisses - helpful) * 0.75)
    effective_cooldown = max(60.0, base_cooldown_s * mult)
    last_fired = float(entry.get("last_fired_at", 0.0))
    return (ts - last_fired) >= effective_cooldown


def mark_nudge_fired(topic: str, *, now: Optional[float] = None) -> None:
    """Record timestamp when a proactive nudge fires for deduplication."""
    key = (topic or "").strip().lower() or "general"
    ts = time.time() if now is None else float(now)
    with _FEEDBACK_LOCK:
        data = _load_feedback()
        entry = data.setdefault(
            key, {"dismiss": 0, "snooze": 0, "helpful": 0, "last_fired_at": 0.0, "snooze_until": 0.0}
        )
        entry["last_fired_at"] = ts
        _save_feedback(data)
