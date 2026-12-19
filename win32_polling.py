"""Shared Win32 input polling fallback (no pynput required).

Used by both the live safety gate (``safety_gate.py``) and the standalone
Nova safety gate (``Tools/nova/safety.py``) when pynput is not installed.
"""

from __future__ import annotations

import ctypes
import threading
import time
from typing import Callable, Optional

VK_ESC = 0x1B
DRIVE_KEYS: tuple[int, ...] = (
    tuple(range(0x30, 0x3A))
    + tuple(range(0x41, 0x5B))
    + tuple(range(0x60, 0x6A))
    + (0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x20, 0x25, 0x26, 0x27, 0x28, 0x2E)
)


class Win32InputPoller:
    """Poll Esc and pointer/keyboard input; call back on double-Esc or takeover."""

    def __init__(
        self,
        *,
        kill_window_s: float,
        takeover_move_px: int,
        on_double_esc: Callable[[], None],
        on_takeover: Callable[[str], None],
        takeover_enabled: Callable[[], bool],
        is_internal: Callable[[], bool],
    ) -> None:
        self.kill_window_s = kill_window_s
        self.takeover_move_px = takeover_move_px
        self.on_double_esc = on_double_esc
        self.on_takeover = on_takeover
        self.takeover_enabled = takeover_enabled
        self.is_internal = is_internal
        self._started = False
        self._thread: Optional[threading.Thread] = None
        self._last_esc = 0.0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._started = True
        self._thread = threading.Thread(target=self._loop, name="nova-win32-poll", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._started = False

    def _down(self, user32: Any, vk: int) -> bool:  # type: ignore[name-defined]
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    def _loop(self) -> None:
        import ctypes

        user32 = ctypes.windll.user32

        class _Point(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        prev_esc = False
        prev_any = False
        last_pos: Optional[tuple[int, int]] = None

        while self._started:
            time.sleep(0.03)
            try:
                esc = bool(user32.GetAsyncKeyState(VK_ESC) & 0x8000)
                if esc and not prev_esc:
                    now = time.monotonic()
                    if now - self._last_esc <= self.kill_window_s:
                        self._last_esc = 0.0
                        try:
                            self.on_double_esc()
                        except Exception:
                            pass
                    else:
                        self._last_esc = now
                prev_esc = esc

                point = _Point()
                user32.GetCursorPos(ctypes.byref(point))
                pos = (point.x, point.y)

                if (
                    not self.is_internal()
                    and self.takeover_enabled()
                    and last_pos is not None
                ):
                    moved = (
                        abs(pos[0] - last_pos[0]) + abs(pos[1] - last_pos[1])
                        >= self.takeover_move_px
                    )
                    any_key = any(
                        bool(user32.GetAsyncKeyState(vk) & 0x8000) for vk in DRIVE_KEYS
                    )
                    if moved:
                        try:
                            self.on_takeover("mouse moved in drive mode")
                        except Exception:
                            pass
                    elif any_key and not prev_any and not esc:
                        try:
                            self.on_takeover("key pressed in drive mode")
                        except Exception:
                            pass
                    prev_any = any_key

                last_pos = pos
            except Exception:
                pass
