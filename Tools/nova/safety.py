"""Safety gate: double-Esc kill-switch, takeover detection and confirmations.

* Double ``Esc`` inside 1 second aborts every running task and releases
  held modifier keys.
* In ``drive`` mode, a real mouse move or key press gives control back to
  the user and stops the current task.
* Risky commands (delete, send, pay, password, shutdown, closing apps...)
  need user approval unless confirmations are off.
"""

from __future__ import annotations

import contextlib
import re
import sys
import threading
import time
from dataclasses import dataclass
from typing import Iterator, Optional

try:
    from .config import KILL_WINDOW_S, RISKY_KEYWORDS, TAKEOVER_MOVE_PX
except ImportError:  # run as a plain script
    from config import KILL_WINDOW_S, RISKY_KEYWORDS, TAKEOVER_MOVE_PX

MODIFIER_KEYS = (
    "ctrl",
    "ctrlleft",
    "ctrlright",
    "alt",
    "altleft",
    "altright",
    "shift",
    "shiftleft",
    "shiftright",
    "win",
    "winleft",
    "winright",
)

# Verbs that only speak, wait or mark the task done.
SAFE_VERBS = frozenset({"say", "done", "wait", "note"})
# Verbs that act on the desktop.
ACT_VERBS = frozenset(
    {
        "press",
        "type",
        "focus",
        "click",
        "double",
        "drag",
        "scroll",
        "open",
        "move",
        "hold",
        "release",
    }
)

_RISKY_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in RISKY_KEYWORDS) + r")\b", re.I
)
_CLOSE_SHORTCUT = re.compile(
    r"\b(?:alt\+f4|win\+d|win\+l|ctrl\+w)\b", re.I
)


@dataclass
class SafetyDecision:
    action: str  # "run", "confirm" or "refuse"
    reason: str = ""


class SafetyGate:
    """Listens for kill keys and takeover input, and checks each command."""

    def __init__(self, mode: str = "background", confirm: bool = True):
        self.mode = mode
        self.confirm = confirm
        self.abort_event = threading.Event()
        self.takeover_event = threading.Event()
        self.task_active = False
        self._last_esc = 0.0
        self._internal_depth = 0
        self._internal_lock = threading.Lock()
        self._mods_lock = threading.Lock()
        self._last_pointer: Optional[tuple[int, int]] = None
        self._kb_listener = None
        self._mouse_listener = None
        self._poll_thread = None
        self._stopped = False

    # ------------------------------------------------------------------
    # Listeners
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Start daemon keyboard and mouse listeners (pynput or Win32 polling)."""
        self._stopped = False
        try:
            from pynput import keyboard, mouse  # type: ignore[reportMissingModuleSource]
        except Exception:  # pynput missing: use the Win32 polling fallback
            self._start_polling_fallback()
            return
        if self._kb_listener is None:
            self._kb_listener = keyboard.Listener(
                on_press=self._on_key_press, on_release=self._on_key_release
            )
            self._kb_listener.daemon = True
            self._kb_listener.start()
        if self._mouse_listener is None:
            self._mouse_listener = mouse.Listener(on_move=self._on_mouse_move)
            self._mouse_listener.daemon = True
            self._mouse_listener.start()

    def _start_polling_fallback(self) -> None:
        """Use the shared Win32InputPoller instead of duplicating Win32 logic."""
        import os

        if os.name != "nt":
            print("[safety] pynput unavailable; kill-switch disabled", flush=True)
            return

        # Make the repo root importable for the shared helper.
        import sys
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[2]
        if str(repo_root) not in sys.path:
            sys.path.append(str(repo_root))

        from win32_polling import Win32InputPoller

        poller = Win32InputPoller(
            kill_window_s=KILL_WINDOW_S,
            takeover_move_px=TAKEOVER_MOVE_PX,
            on_double_esc=lambda: self.trigger_abort("double Esc"),
            on_takeover=lambda reason: self._trigger_takeover(reason),
            takeover_enabled=lambda: self.mode == "drive"
            and self.task_active
            and self._internal_depth == 0,
            is_internal=self._is_internal,
        )
        self._poll_thread = threading.Thread(
            target=poller.start, name="nova-win32-poll", daemon=True
        )
        self._poll_thread.start()
        print(
            "[safety] pynput missing; shared Win32 polling fallback active | double-Esc stops everything",
            flush=True,
        )


    def stop(self) -> None:
        self._stopped = True
        for listener in (self._kb_listener, self._mouse_listener):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
        self.release_modifiers()

    def _on_key_press(self, key) -> None:
        from pynput.keyboard import Key  # type: ignore[reportMissingModuleSource]

        if key == Key.esc:
            now = time.monotonic()
            if now - self._last_esc <= KILL_WINDOW_S:
                self._last_esc = 0.0
                self.trigger_abort("double Esc")
            else:
                self._last_esc = now
            return
        self._last_esc = 0.0
        if self._is_internal():
            return
        if self.mode == "drive" and self.task_active:
            self._trigger_takeover("keyboard input in drive mode")

    def _on_key_release(self, _key) -> None:
        return None

    def _on_mouse_move(self, x: int, y: int) -> None:
        if self._is_internal():
            self._last_pointer = (x, y)
            return
        last = self._last_pointer
        self._last_pointer = (x, y)
        if self.mode != "drive" or not self.task_active or last is None:
            return
        dx = abs(x - last[0])
        dy = abs(y - last[1])
        if dx + dy >= TAKEOVER_MOVE_PX:
            self._trigger_takeover("mouse move in drive mode")

    def _is_internal(self) -> bool:
        with self._internal_lock:
            return self._internal_depth > 0

    @contextlib.contextmanager
    def internal_action(self) -> Iterator[None]:
        """Mark Nova's own mouse and keyboard events so they are ignored."""
        with self._internal_lock:
            self._internal_depth += 1
        try:
            yield
        finally:
            with self._internal_lock:
                self._internal_depth = max(0, self._internal_depth - 1)

    # ------------------------------------------------------------------
    # Task state
    # ------------------------------------------------------------------
    def begin_task(self) -> None:
        """Clear old aborts and arm the gate for a new task."""
        self.abort_event.clear()
        self.takeover_event.clear()
        self._last_esc = 0.0
        self.task_active = True
        try:
            from pynput import mouse  # type: ignore[reportMissingModuleSource]

            pos = mouse.Controller().position
            self._last_pointer = (int(pos[0]), int(pos[1]))
        except Exception:
            self._last_pointer = None

    def end_task(self) -> None:
        self.task_active = False

    @property
    def aborted(self) -> bool:
        return self.abort_event.is_set() or self.takeover_event.is_set()

    def trigger_abort(self, reason: str = "abort") -> None:
        self.abort_event.set()
        self.release_modifiers()
        print(f"\n[abort] {reason}: all actions stopped.", flush=True)

    def _trigger_takeover(self, reason: str) -> None:
        if self.takeover_event.is_set():
            return
        self.takeover_event.set()
        self.release_modifiers()
        print(f"\n[takeover] {reason}: control returned to the user.", flush=True)

    def release_modifiers(self) -> None:
        """Release every modifier key that Nova may still hold."""
        with self._mods_lock:
            try:
                import pyautogui
            except Exception:
                return
            for key in MODIFIER_KEYS:
                try:
                    pyautogui.keyUp(key)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Command checks
    # ------------------------------------------------------------------
    def check_command(self, line: str) -> SafetyDecision:
        """Decide whether a command line may run, needs approval, or is refused."""
        text = (line or "").strip()
        if not text:
            return SafetyDecision("refuse", "empty command")
        verb = text.split(None, 1)[0].lower()
        if verb == "point":
            verb = "point"
        if self.mode == "guide" and verb not in SAFE_VERBS:
            return SafetyDecision("refuse", "guide mode only explains and shows")
        if verb in SAFE_VERBS:
            return SafetyDecision("run", "")
        if _RISKY_RE.search(text):
            return SafetyDecision("confirm", "risky action")
        if _CLOSE_SHORTCUT.search(text):
            return SafetyDecision("confirm", "closes a window or app")
        return SafetyDecision("run", "")

    def ask_confirm(self, line: str) -> bool:
        """Ask the user in the terminal. Returns False when there is no answer."""
        if not self.confirm:
            return True
        prompt = f"\nNova asks: allow this action?  {line}\nAllow? [y/N] "
        try:
            sys.stdout.write(prompt)
            sys.stdout.flush()
            answer = sys.stdin.readline()
        except Exception:
            return False
        return answer.strip().lower() in ("y", "yes")
