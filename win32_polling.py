"""Shared Win32 input polling fallback (no pynput required).

Used by both the live safety gate (``safety_gate.py``) and the standalone
Nova safety gate (``Tools/nova/safety.py``) when pynput is not installed.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes
from typing import Any, Callable, Optional

try:
    from win32_input import OUR_TAG
except Exception:
    OUR_TAG = 0x05C7D1FE

VK_ESC = 0x1B
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_QUIT = 0x0012
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_MOUSEHWHEEL = 0x020E

_MOUSE_EVENTS = frozenset(
    {
        WM_MOUSEMOVE,
        WM_LBUTTONDOWN,
        WM_RBUTTONDOWN,
        WM_MBUTTONDOWN,
        WM_MOUSEWHEEL,
        WM_XBUTTONDOWN,
        WM_MOUSEHWHEEL,
    }
)

DRIVE_KEYS: tuple[int, ...] = (
    tuple(range(0x30, 0x3A))
    + tuple(range(0x41, 0x5B))
    + tuple(range(0x60, 0x6A))
    + (0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x20, 0x25, 0x26, 0x27, 0x28, 0x2E)
)

if sys.platform == "win32":
    _LRESULT = ctypes.c_ssize_t
    _ULONG_PTR = ctypes.c_size_t

    class _KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", wintypes.POINT),
            ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    _HOOKPROC = ctypes.WINFUNCTYPE(_LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class Win32InputPoller:
    """Detect double-Esc and user takeover via listen-only LL hooks (polling fallback)."""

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
        self._hook_thread_id: Optional[int] = None
        self._last_esc = 0.0
        self.backend = "none"

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._started = True
        self._thread = threading.Thread(target=self._run, name="nova-win32-input", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._started = False
        tid = self._hook_thread_id
        if tid and sys.platform == "win32":
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostThreadMessageW(int(tid), WM_QUIT, 0, 0)
            except Exception:
                pass

    def _handle_esc(self) -> None:
        now = time.monotonic()
        if now - self._last_esc <= self.kill_window_s:
            self._last_esc = 0.0
            try:
                self.on_double_esc()
            except Exception:
                pass
        else:
            self._last_esc = now

    def _run(self) -> None:
        if sys.platform == "win32" and self._run_low_level_hooks():
            return
        if self._started:
            self.backend = "polling"
            self._loop()

    def _run_low_level_hooks(self) -> bool:
        """Install listen-only WH_KEYBOARD_LL + WH_MOUSE_LL hooks honoring OUR_TAG."""
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
            user32.SetWindowsHookExW.restype = wintypes.HANDLE
            user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
            user32.UnhookWindowsHookEx.restype = wintypes.BOOL
            user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
            user32.CallNextHookEx.restype = _LRESULT
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = ctypes.c_int
            user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
            user32.PeekMessageW.restype = wintypes.BOOL
            kernel32.GetCurrentThreadId.argtypes = []
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD
            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HANDLE
        except Exception:
            return False

        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        last_pos: list[Optional[tuple[int, int]]] = [None]

        def _kb_proc(n_code: int, wparam: int, lparam: int) -> int:
            if n_code >= 0 and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                try:
                    info = _KBDLLHOOKSTRUCT.from_address(int(lparam))
                    if int(info.dwExtraInfo) != OUR_TAG and not self.is_internal():
                        if int(info.vkCode) == VK_ESC:
                            self._handle_esc()
                        else:
                            self._last_esc = 0.0
                            if self.takeover_enabled():
                                self.on_takeover("key pressed in drive mode")
                except Exception:
                    pass
            return user32.CallNextHookEx(None, n_code, wparam, lparam)

        def _ms_proc(n_code: int, wparam: int, lparam: int) -> int:
            if n_code >= 0 and wparam in _MOUSE_EVENTS:
                try:
                    info = _MSLLHOOKSTRUCT.from_address(int(lparam))
                    pos = (int(info.pt.x), int(info.pt.y))
                    prev = last_pos[0]
                    last_pos[0] = pos
                    if int(info.dwExtraInfo) != OUR_TAG and not self.is_internal():
                        if self.takeover_enabled():
                            if wparam == WM_MOUSEMOVE:
                                if prev is not None and (
                                    abs(pos[0] - prev[0]) + abs(pos[1] - prev[1]) >= self.takeover_move_px
                                ):
                                    self.on_takeover("mouse moved in drive mode")
                            else:
                                self.on_takeover("mouse input in drive mode")
                except Exception:
                    pass
            return user32.CallNextHookEx(None, n_code, wparam, lparam)

        kb_cb = _HOOKPROC(_kb_proc)
        ms_cb = _HOOKPROC(_ms_proc)
        hmod = kernel32.GetModuleHandleW(None)
        hk = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_cb, hmod, 0)
        if not hk:
            return False
        hm = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_cb, hmod, 0)
        if not hm:
            user32.UnhookWindowsHookEx(hk)
            return False

        self.backend = "hook"
        self._hook_thread_id = int(kernel32.GetCurrentThreadId())
        try:
            while self._started:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
        finally:
            user32.UnhookWindowsHookEx(hk)
            user32.UnhookWindowsHookEx(hm)
            self._hook_thread_id = None
        return True

    def _down(self, user32: Any, vk: int) -> bool:
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    def _loop(self) -> None:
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
                    self._handle_esc()
                prev_esc = esc

                point = _Point()
                if not user32.GetCursorPos(ctypes.byref(point)):
                    continue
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
                    if any_key and not esc:
                        self._last_esc = 0.0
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


def get_active_window_info() -> dict[str, Any]:
    """Return active foreground window title and user idle time in seconds."""
    if sys.platform != "win32":
        return {"title": "", "idle_s": 0.0}
    title = ""
    idle_s = 0.0
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            length = int(user32.GetWindowTextLengthW(hwnd) or 0)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = (buf.value or "").strip()
    except Exception:
        title = ""
    try:
        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = _LASTINPUTINFO(cbSize=ctypes.sizeof(_LASTINPUTINFO))
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            elapsed_ms = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
            idle_s = max(0.0, elapsed_ms / 1000.0)
    except Exception:
        idle_s = 0.0
    return {"title": title, "idle_s": round(idle_s, 1)}

