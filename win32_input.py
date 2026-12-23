"""Shared Win32 input & display backend (ctypes, zero new dependencies).

Adapted from Freefall's Windows control layer:
- Per-monitor DPI awareness so capture pixels, cursor coords, and SendInput
  all share one physical virtual-screen pixel space.
- Every injected SendInput event carries ``OUR_TAG`` in ``dwExtraInfo`` so
  low-level input hooks can distinguish agent input from real user input.
- Multi-monitor virtual desktop normalization (handles negative origins).
- Paced UTF-16 ``KEYEVENTF_UNICODE`` typing (1 char per SendInput, 15 ms gap)
  with ``VK_RETURN`` / ``VK_TAB`` handling and surrogate-pair safety.
- Key combo normalization & reverse-order modifier release on failure/abort.
- ``HeldState`` + ``release_all()`` that drags any held mouse button back to
  where it went down before releasing.
- Optional background ``PostMessageW`` click without moving the user's cursor.
"""

from __future__ import annotations

import ctypes
import math
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Callable, Optional

# Tags our injected events in dwExtraInfo so WH_KEYBOARD_LL / WH_MOUSE_LL can
# ignore agent input reliably without racing a Python boolean flag.
OUR_TAG = 0x05C7D1FE

TYPE_GAP_S = 0.015
MAX_TYPE_CHARS = 1000
HOVER_DELAY_S = 0.015
WHEEL_DELTA = 120

_DPI_AWARE = False
_IS_WIN = sys.platform == "win32"

# SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
MONITORINFOF_PRIMARY = 1

# PostMessage constants (background mode)
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010

ULONG_PTR = ctypes.c_size_t


# ---------------------------------------------------------------------------
# Key tables (canonical names + Windows VK codes)
# ---------------------------------------------------------------------------

VK_NAMES: dict[str, int] = {}
for _ch in "abcdefghijklmnopqrstuvwxyz":
    VK_NAMES[_ch] = ord(_ch.upper())
for _ch in "0123456789":
    VK_NAMES[_ch] = ord(_ch)
VK_NAMES.update(
    {
        "=": 0xBB,
        "+": 0xBB,
        "-": 0xBD,
        "[": 0xDB,
        "]": 0xDD,
        "'": 0xDE,
        ";": 0xBA,
        "\\": 0xDC,
        ",": 0xBC,
        "/": 0xBF,
        ".": 0xBE,
        "`": 0xC0,
        "enter": 0x0D,
        "tab": 0x09,
        "space": 0x20,
        "backspace": 0x08,
        "delete": 0x2E,
        "esc": 0x1B,
        "insert": 0x2D,
        "home": 0x24,
        "end": 0x23,
        "pageup": 0x21,
        "pagedown": 0x22,
        "left": 0x25,
        "up": 0x26,
        "right": 0x27,
        "down": 0x28,
        "capslock": 0x14,
        "numlock": 0x90,
        "printscreen": 0x2C,
        "scrolllock": 0x91,
        "f1": 0x70,
        "f2": 0x71,
        "f3": 0x72,
        "f4": 0x73,
        "f5": 0x74,
        "f6": 0x75,
        "f7": 0x76,
        "f8": 0x77,
        "f9": 0x78,
        "f10": 0x79,
        "f11": 0x7A,
        "f12": 0x7B,
        "volumeup": 0xAF,
        "volumedown": 0xAE,
        "volumemute": 0xAD,
        "mediaplaypause": 0xB3,
        "medianext": 0xB0,
        "mediaprev": 0xB1,
        "win": 0x5B,
        "rwin": 0x5C,
        "ctrl": 0xA2,
        "rctrl": 0xA3,
        "alt": 0xA4,
        "ralt": 0xA5,
        "shift": 0xA0,
        "rshift": 0xA1,
    }
)

MODIFIERS = frozenset({"ctrl", "rctrl", "alt", "ralt", "shift", "rshift", "win", "rwin"})

EXTENDED_VKS = frozenset(
    {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x90, 0x2C, 0x91, 0x5B, 0x5C, 0xA3, 0xA5}
)

KEY_ALIASES: dict[str, str] = {
    "control": "ctrl",
    "ctl": "ctrl",
    "ctrlleft": "ctrl",
    "lctrl": "ctrl",
    "ctrlright": "rctrl",
    "rightctrl": "rctrl",
    "rightcontrol": "rctrl",
    "option": "alt",
    "opt": "alt",
    "altleft": "alt",
    "lalt": "alt",
    "altright": "ralt",
    "rightalt": "ralt",
    "rightoption": "ralt",
    "shiftleft": "shift",
    "lshift": "shift",
    "shiftright": "rshift",
    "rightshift": "rshift",
    "windows": "win",
    "winleft": "win",
    "lwin": "win",
    "winright": "rwin",
    "rightwin": "rwin",
    "cmd": "win",
    "command": "win",
    "meta": "win",
    "super": "win",
    "return": "enter",
    "ret": "enter",
    "escape": "esc",
    "bksp": "backspace",
    "del": "delete",
    "forwarddelete": "delete",
    "ins": "insert",
    "pgup": "pageup",
    "page_up": "pageup",
    "pgdn": "pagedown",
    "page_down": "pagedown",
    "arrowleft": "left",
    "arrowright": "right",
    "arrowup": "up",
    "arrowdown": "down",
    "spacebar": "space",
    "mute": "volumemute",
    "minus": "-",
    "equal": "=",
    "equals": "=",
    "plus": "+",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "backslash": "\\",
    "semicolon": ";",
    "quote": "'",
    "backtick": "`",
    "grave": "`",
    "prtsc": "printscreen",
    "playpause": "mediaplaypause",
    "nexttrack": "medianext",
    "prevtrack": "mediaprev",
}

BUTTON_DOWN = {
    "left": MOUSEEVENTF_LEFTDOWN,
    "right": MOUSEEVENTF_RIGHTDOWN,
    "middle": MOUSEEVENTF_MIDDLEDOWN,
}
BUTTON_UP = {
    "left": MOUSEEVENTF_LEFTUP,
    "right": MOUSEEVENTF_RIGHTUP,
    "middle": MOUSEEVENTF_MIDDLEUP,
}


def normalize_key(name: str) -> Optional[str]:
    """Return canonical key name (matching VK_NAMES), or None if unknown."""
    k = (name or "").strip().lower()
    if not k:
        return None
    if len(k) == 1 and k in VK_NAMES:
        return k
    k = KEY_ALIASES.get(k, k)
    return k if k in VK_NAMES else None


def parse_combo(combo: str) -> Optional[list[str]]:
    """Parse ``ctrl+shift+t`` or ``ctrl++`` into canonical key names."""
    text = (combo or "").strip()
    if not text or text == "+":
        return None
    if "+" in text:
        parts = [p for p in text.replace(" ", "").split("+")]
        if parts and parts[-1] == "" and text.endswith("++"):
            parts = parts[:-2] + ["+"]
    else:
        parts = text.split()
    keys: list[str] = []
    for p in parts:
        if not p:
            return None
        n = normalize_key(p)
        if n is None:
            return None
        keys.append(n)
    return keys or None


# ---------------------------------------------------------------------------
# Pure geometry helpers (unit-testable on any platform)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DisplayInfo:
    display_id: int
    left: int
    top: int
    width: int
    height: int
    is_primary: bool = False


def normalize_absolute(
    x: float, y: float, left: int, top: int, width: int, height: int
) -> tuple[int, int]:
    """Virtual-screen pixel -> SendInput ABSOLUTE 0..65535 coordinates."""

    def _axis(val: float, origin: int, span: int) -> int:
        if span <= 1:
            return 0
        return max(0, min(65535, int(round((val - origin) * 65535 / (span - 1)))))

    return _axis(x, left, width), _axis(y, top, height)


def map_shot_to_screen(
    x: float,
    y: float,
    shot_w: int,
    shot_h: int,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    width_px: Optional[float] = None,
    height_px: Optional[float] = None,
) -> tuple[int, int]:
    """Map downscaled screenshot pixel -> physical screen pixel (center +0.5)."""
    sw = max(1, int(shot_w))
    sh = max(1, int(shot_h))
    tw = float(width_px if width_px is not None else sw)
    th = float(height_px if height_px is not None else sh)
    cx = min(max(float(x), 0.0), sw - 1.0)
    cy = min(max(float(y), 0.0), sh - 1.0)
    gx = origin_x + (cx + 0.5) * tw / sw
    gy = origin_y + (cy + 0.5) * th / sh
    return int(round(gx)), int(round(gy))


def wheel_notches_from_delta(delta: float, px_per_notch: float = 120.0) -> int:
    """Convert a pixel or notch scroll delta into non-zero wheel notches."""
    if not delta:
        return 0
    if abs(delta) >= px_per_notch:
        n = int(round(delta / px_per_notch))
    else:
        n = int(round(delta))
    if n == 0:
        return 1 if delta > 0 else -1
    return n


# ---------------------------------------------------------------------------
# Held input state (for safe abort / release_all)
# ---------------------------------------------------------------------------


@dataclass
class HeldState:
    keys: list[str] = field(default_factory=list)
    button: Optional[str] = None
    pressed_at: Optional[tuple[int, int]] = None
    pointer: Optional[tuple[int, int]] = None

    def clear(self) -> None:
        self.keys.clear()
        self.button = None
        self.pressed_at = None


# ---------------------------------------------------------------------------
# Win32 ctypes structures & DPI awareness
# ---------------------------------------------------------------------------

if _IS_WIN:

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    _MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )


def ensure_dpi_aware() -> bool:
    """Enable per-monitor DPI awareness v2 (once). Returns True when active."""
    global _DPI_AWARE
    if _DPI_AWARE:
        return True
    if not _IS_WIN:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        set_ctx = getattr(user32, "SetProcessDpiAwarenessContext", None)
        if set_ctx and set_ctx(ctypes.c_void_p(-4)):
            _DPI_AWARE = True
            return True
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        if shcore.SetProcessDpiAwareness(2) == 0:
            _DPI_AWARE = True
            return True
        current = ctypes.c_int()
        if shcore.GetProcessDpiAwareness(None, ctypes.byref(current)) == 0 and current.value == 2:
            _DPI_AWARE = True
            return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# Win32Backend
# ---------------------------------------------------------------------------


def _make_mouse_input(flags: int, dx: int = 0, dy: int = 0, data: int = 0):
    inp = _INPUT()
    inp.type = INPUT_MOUSE
    inp.mi = _MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, OUR_TAG)
    return inp


def _make_key_input(vk: int = 0, scan: int = 0, flags: int = 0):
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = _KEYBDINPUT(vk, scan, flags, 0, OUR_TAG)
    return inp


class Win32InputBackend:
    """Tagged SendInput controller with DPI-aware virtual-desktop mapping."""

    def __init__(self) -> None:
        self.held = HeldState()
        self._user32 = None
        if _IS_WIN:
            ensure_dpi_aware()
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
            u32.SendInput.restype = wintypes.UINT
            u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
            u32.GetMonitorInfoW.restype = wintypes.BOOL
            u32.EnumDisplayMonitors.argtypes = [
                wintypes.HDC,
                ctypes.POINTER(wintypes.RECT),
                _MONITORENUMPROC,
                wintypes.LPARAM,
            ]
            u32.EnumDisplayMonitors.restype = wintypes.BOOL
            u32.WindowFromPoint.argtypes = [wintypes.POINT]
            u32.WindowFromPoint.restype = wintypes.HWND
            u32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
            u32.ScreenToClient.restype = wintypes.BOOL
            u32.PostMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            u32.PostMessageW.restype = wintypes.BOOL
            u32.GetWindowThreadProcessId.argtypes = [
                wintypes.HWND,
                ctypes.POINTER(wintypes.DWORD),
            ]
            u32.GetWindowThreadProcessId.restype = wintypes.DWORD
            u32.GetForegroundWindow.argtypes = []
            u32.GetForegroundWindow.restype = wintypes.HWND
            u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            u32.GetWindowTextLengthW.restype = ctypes.c_int
            u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetWindowTextW.restype = ctypes.c_int
            u32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
            u32.MapVirtualKeyW.restype = wintypes.UINT
            u32.GetSystemMetrics.argtypes = [ctypes.c_int]
            u32.GetSystemMetrics.restype = ctypes.c_int
            u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            u32.GetCursorPos.restype = wintypes.BOOL
            self._user32 = u32

    def _require_win(self):
        if not _IS_WIN or self._user32 is None:
            raise RuntimeError("Win32InputBackend is only available on Windows.")
        return self._user32

    def _dispatch(self, inputs: list) -> None:
        if not inputs:
            return
        u32 = self._require_win()
        array = (_INPUT * len(inputs))(*inputs)
        sent = u32.SendInput(len(inputs), array, ctypes.sizeof(_INPUT))
        if sent != len(inputs):
            err = ctypes.get_last_error()
            raise OSError(
                err or 1,
                f"SendInput failed ({sent}/{len(inputs)} events); target window may be elevated (UIPI)",
            )

    def _move_inputs(self, x: float, y: float) -> list:
        left, top, width, height = self.virtual_screen_rect()
        nx, ny = normalize_absolute(x, y, left, top, width, height)
        return [_make_mouse_input(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny)]

    def _vk_input(self, vk: int, up: bool):
        u32 = self._require_win()
        scan = int(u32.MapVirtualKeyW(vk, 0)) & 0xFF
        flags = KEYEVENTF_KEYUP if up else 0
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        return _make_key_input(vk=vk, scan=scan, flags=flags)

    # ------------------------------------------------------------------
    # Display & cursor queries
    # ------------------------------------------------------------------
    def virtual_screen_rect(self) -> tuple[int, int, int, int]:
        u32 = self._require_win()
        m = u32.GetSystemMetrics
        return (
            int(m(SM_XVIRTUALSCREEN)),
            int(m(SM_YVIRTUALSCREEN)),
            int(m(SM_CXVIRTUALSCREEN)),
            int(m(SM_CYVIRTUALSCREEN)),
        )

    def list_displays(self) -> list[DisplayInfo]:
        u32 = self._require_win()
        found: list[DisplayInfo] = []

        def _collect(hmon, _hdc, _rect, _lparam):
            info = _MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if not u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                return True
            r = info.rcMonitor
            digits = "".join(ch for ch in info.szDevice if ch.isdigit())
            did = int(digits) if digits else (len(found) + 1)
            found.append(
                DisplayInfo(
                    display_id=did,
                    left=int(r.left),
                    top=int(r.top),
                    width=int(r.right - r.left),
                    height=int(r.bottom - r.top),
                    is_primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                )
            )
            return True

        cb = _MONITORENUMPROC(_collect)
        if not u32.EnumDisplayMonitors(None, None, cb, 0):
            raise OSError(ctypes.get_last_error(), "EnumDisplayMonitors failed")
        found.sort(key=lambda d: (not d.is_primary, d.left, d.top))
        return found

    def get_cursor_pos(self) -> tuple[int, int]:
        u32 = self._require_win()
        pt = wintypes.POINT()
        if not u32.GetCursorPos(ctypes.byref(pt)):
            raise OSError(ctypes.get_last_error(), "GetCursorPos failed")
        return int(pt.x), int(pt.y)

    def foreground_window_info(self) -> dict[str, object]:
        u32 = self._require_win()
        hwnd = u32.GetForegroundWindow()
        title = ""
        pid = 0
        if hwnd:
            length = u32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(length + 1)
            u32.GetWindowTextW(hwnd, buf, length + 1)
            title = (buf.value or "").strip()
            pid_c = wintypes.DWORD(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_c))
            pid = int(pid_c.value)
        return {"hwnd": int(hwnd or 0), "pid": pid, "title": title}

    # ------------------------------------------------------------------
    # Mouse actions
    # ------------------------------------------------------------------
    def move_mouse(
        self, x: float, y: float, *, smooth: bool = False, duration: float = 0.0
    ) -> tuple[int, int]:
        tx, ty = int(round(x)), int(round(y))
        if smooth and duration > 0.01:
            try:
                sx, sy = self.get_cursor_pos()
            except Exception:
                sx, sy = tx, ty
            dist = math.hypot(tx - sx, ty - sy)
            steps = max(2, min(24, int(dist / 45) or 2))
            dt = min(duration, 0.45) / steps
            for i in range(1, steps + 1):
                t = i / steps
                # Smoothstep ease-in-out
                e = t * t * (3.0 - 2.0 * t)
                self._dispatch(self._move_inputs(sx + (tx - sx) * e, sy + (ty - sy) * e))
                time.sleep(dt)
        else:
            self._dispatch(self._move_inputs(tx, ty))
        self.held.pointer = (tx, ty)
        return tx, ty

    def mouse_down(
        self, button: str = "left", x: Optional[float] = None, y: Optional[float] = None
    ) -> None:
        flag = BUTTON_DOWN.get(button.lower())
        if flag is None:
            raise ValueError(f"Unknown mouse button: {button!r}")
        inputs = []
        if x is not None and y is not None:
            inputs.extend(self._move_inputs(x, y))
            self.held.pointer = (int(round(x)), int(round(y)))
        inputs.append(_make_mouse_input(flag))
        self._dispatch(inputs)
        self.held.button = button.lower()
        self.held.pressed_at = self.held.pointer

    def mouse_up(
        self, button: str = "left", x: Optional[float] = None, y: Optional[float] = None
    ) -> None:
        flag = BUTTON_UP.get(button.lower())
        if flag is None:
            raise ValueError(f"Unknown mouse button: {button!r}")
        inputs = []
        if x is not None and y is not None:
            inputs.extend(self._move_inputs(x, y))
            self.held.pointer = (int(round(x)), int(round(y)))
        inputs.append(_make_mouse_input(flag))
        self._dispatch(inputs)
        if self.held.button == button.lower():
            self.held.button = None
            self.held.pressed_at = None

    def click(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        *,
        button: str = "left",
        count: int = 1,
        smooth: bool = False,
        duration: float = 0.0,
        hover_delay_s: float = HOVER_DELAY_S,
    ) -> tuple[int, int]:
        btn = (button or "left").lower()
        down_flag = BUTTON_DOWN.get(btn)
        up_flag = BUTTON_UP.get(btn)
        if down_flag is None or up_flag is None:
            raise ValueError(f"Unknown mouse button: {button!r}")
        if x is not None and y is not None:
            px, py = self.move_mouse(x, y, smooth=smooth, duration=duration)
            if hover_delay_s > 0:
                time.sleep(hover_delay_s)
        else:
            px, py = self.get_cursor_pos()
        clicks = max(1, min(3, int(count)))
        for i in range(clicks):
            self._dispatch([_make_mouse_input(down_flag), _make_mouse_input(up_flag)])
            if i + 1 < clicks:
                time.sleep(0.03)
        return px, py

    def drag(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        button: str = "left",
        steps: int = 8,
        step_delay_s: float = 0.012,
        abort_check: Optional[Callable[[], bool]] = None,
    ) -> None:
        btn = (button or "left").lower()
        self.move_mouse(x1, y1)
        time.sleep(HOVER_DELAY_S)
        self.mouse_down(btn, x1, y1)
        try:
            time.sleep(0.05)
            n = max(2, int(steps))
            for i in range(1, n + 1):
                if abort_check and abort_check():
                    break
                ix = x1 + (x2 - x1) * i / n
                iy = y1 + (y2 - y1) * i / n
                self._dispatch(self._move_inputs(ix, iy))
                self.held.pointer = (int(round(ix)), int(round(iy)))
                time.sleep(step_delay_s)
        finally:
            if abort_check and abort_check() and self.held.pressed_at is not None:
                # Drag back to where the button went down before letting go.
                bx, by = self.held.pressed_at
                try:
                    self.mouse_up(btn, bx, by)
                except Exception:
                    pass
            else:
                try:
                    self.mouse_up(btn, x2, y2)
                except Exception:
                    pass

    def scroll(
        self,
        dx: int = 0,
        dy: int = 0,
        x: Optional[float] = None,
        y: Optional[float] = None,
    ) -> None:
        """Scroll wheel notches (dy>0 up, dy<0 down; dx>0 right, dx<0 left)."""
        inputs = []
        if x is not None and y is not None:
            inputs.extend(self._move_inputs(x, y))
            self.held.pointer = (int(round(x)), int(round(y)))
        if dy:
            inputs.append(_make_mouse_input(MOUSEEVENTF_WHEEL, data=int(dy) * WHEEL_DELTA))
        if dx:
            inputs.append(_make_mouse_input(MOUSEEVENTF_HWHEEL, data=int(dx) * WHEEL_DELTA))
        self._dispatch(inputs)

    def post_click_background(
        self, x: float, y: float, *, button: str = "left", count: int = 1
    ) -> bool:
        """Send click via PostMessageW to the window at (x, y) without moving the cursor."""
        u32 = self._require_win()
        btn = (button or "left").lower()
        table = {
            "left": (WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON),
            "right": (WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON),
            "middle": (WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON),
        }
        if btn not in table:
            raise ValueError(f"Unknown mouse button: {button!r}")
        down_msg, up_msg, mk = table[btn]
        pt = wintypes.POINT(int(round(x)), int(round(y)))
        hwnd = u32.WindowFromPoint(pt)
        if not hwnd:
            return False
        if not u32.ScreenToClient(hwnd, ctypes.byref(pt)):
            return False
        lparam = ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF)
        ok = True
        for _ in range(max(1, min(2, int(count)))):
            ok = bool(u32.PostMessageW(hwnd, down_msg, mk, lparam)) and ok
            time.sleep(0.01)
            ok = bool(u32.PostMessageW(hwnd, up_msg, 0, lparam)) and ok
        return ok

    # ------------------------------------------------------------------
    # Keyboard actions
    # ------------------------------------------------------------------
    def key_down(self, key: str) -> None:
        canon = normalize_key(key)
        if canon is None:
            raise ValueError(f"Unknown key: {key!r}")
        self._dispatch([self._vk_input(VK_NAMES[canon], up=False)])
        if canon not in self.held.keys:
            self.held.keys.append(canon)

    def key_up(self, key: str) -> None:
        canon = normalize_key(key)
        if canon is None:
            raise ValueError(f"Unknown key: {key!r}")
        self._dispatch([self._vk_input(VK_NAMES[canon], up=True)])
        if canon in self.held.keys:
            self.held.keys.remove(canon)

    def press_combo(
        self,
        keys: list[str] | tuple[str, ...],
        *,
        repeat: int = 1,
        abort_check: Optional[Callable[[], bool]] = None,
    ) -> list[str]:
        canon_keys: list[str] = []
        for k in keys:
            c = normalize_key(k)
            if c is None:
                raise ValueError(f"Unknown key: {k!r}")
            canon_keys.append(c)
        if not canon_keys:
            raise ValueError("No keys specified")
        mods = [k for k in canon_keys if k in MODIFIERS]
        mains = [k for k in canon_keys if k not in MODIFIERS]
        reps = max(1, min(50, int(repeat)))
        for _ in range(reps):
            if abort_check and abort_check():
                break
            pressed_mods: list[str] = []
            try:
                for m in mods:
                    self._dispatch([self._vk_input(VK_NAMES[m], up=False)])
                    pressed_mods.append(m)
                for k in mains:
                    self._dispatch(
                        [
                            self._vk_input(VK_NAMES[k], up=False),
                            self._vk_input(VK_NAMES[k], up=True),
                        ]
                    )
            finally:
                for m in reversed(pressed_mods):
                    try:
                        self._dispatch([self._vk_input(VK_NAMES[m], up=True)])
                    except Exception:
                        pass
            if reps > 1:
                time.sleep(0.015)
        return canon_keys

    def type_text(
        self,
        text: str,
        *,
        gap_s: float = TYPE_GAP_S,
        max_chars: int = MAX_TYPE_CHARS,
        abort_check: Optional[Callable[[], bool]] = None,
    ) -> int:
        """Type full Unicode text via paced per-char SendInput (surrogate-safe)."""
        if text is None:
            return 0
        clean = text.replace("\r\n", "\n")
        if max_chars and len(clean) > max_chars:
            raise ValueError(
                f"Text too long ({len(clean)} chars; max {max_chars} per call). Split it into chunks."
            )
        typed = 0
        for idx, ch in enumerate(clean):
            if abort_check and abort_check():
                break
            if idx and gap_s > 0:
                time.sleep(gap_s)
            inputs: list = []
            if ch in ("\n", "\r"):
                vk = VK_NAMES["enter"]
                inputs.extend([self._vk_input(vk, up=False), self._vk_input(vk, up=True)])
            elif ch == "\t":
                vk = VK_NAMES["tab"]
                inputs.extend([self._vk_input(vk, up=False), self._vk_input(vk, up=True)])
            else:
                units = ch.encode("utf-16-le")
                for i in range(0, len(units), 2):
                    code_unit = units[i] | (units[i + 1] << 8)
                    inputs.append(_make_key_input(scan=code_unit, flags=KEYEVENTF_UNICODE))
                    inputs.append(
                        _make_key_input(scan=code_unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)
                    )
            self._dispatch(inputs)
            typed += 1
        if typed:
            time.sleep(0.004)
        return typed

    def release_all(self) -> None:
        """Release every held mouse button (dragging back first) and key."""
        if not _IS_WIN or self._user32 is None:
            self.held.clear()
            return
        btn = self.held.button
        back = self.held.pressed_at if btn else None
        self.held.button = None
        self.held.pressed_at = None
        if btn and btn in BUTTON_UP:
            try:
                inputs = self._move_inputs(back[0], back[1]) if back is not None else []
                inputs.append(_make_mouse_input(BUTTON_UP[btn]))
                self._dispatch(inputs)
            except Exception:
                pass
        while self.held.keys:
            k = self.held.keys.pop()
            vk = VK_NAMES.get(k)
            if vk is not None:
                try:
                    self._dispatch([self._vk_input(vk, up=True)])
                except Exception:
                    pass
        # Always sweep common modifiers so nothing can ever stay stuck down.
        for mod in ("ctrl", "alt", "shift", "win", "rctrl", "ralt", "rshift", "rwin"):
            vk = VK_NAMES[mod]
            try:
                self._dispatch([self._vk_input(vk, up=True)])
            except Exception:
                pass


# Shared singleton for the process.
win32_input = Win32InputBackend()


# ---------------------------------------------------------------------------
# Drop-in safe pyautogui shim for legacy Tools/*.py modules
# ---------------------------------------------------------------------------

from collections import namedtuple as _namedtuple

_Point = _namedtuple("Point", ["x", "y"])
_Size = _namedtuple("Size", ["width", "height"])


def _safe_ctx():
    try:
        from safety_gate import is_aborted, safety_gate

        return safety_gate.internal_action(), is_aborted
    except Exception:
        import contextlib

        return contextlib.nullcontext(), (lambda: False)


class _SafePyAutoGUIShim:
    """Routes mouse/keyboard calls through tagged Win32 SendInput + safety_gate.

    Delegates screenshot/locateOnScreen/size/FailSafeException to pyautogui.
    """

    FAILSAFE = True
    PAUSE = 0.0

    @property
    def FailSafeException(self):
        import pyautogui

        return pyautogui.FailSafeException

    def position(self):
        if _IS_WIN:
            try:
                return _Point(*win32_input.get_cursor_pos())
            except Exception:
                pass
        import pyautogui

        p = pyautogui.position()
        return _Point(int(p[0]), int(p[1]))

    def size(self):
        if _IS_WIN:
            try:
                d = win32_input.list_displays()
                if d:
                    return _Size(d[0].width, d[0].height)
            except Exception:
                pass
        import pyautogui

        s = pyautogui.size()
        return _Size(int(s[0]), int(s[1]))

    def moveTo(self, x=None, y=None, duration: float = 0.0, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted() or x is None or y is None:
            return None
        with ctx:
            if _IS_WIN:
                win32_input.move_mouse(x, y, smooth=bool(duration and duration > 0), duration=float(duration or 0.0))
                return None
            import pyautogui

            return pyautogui.moveTo(x, y, duration=duration)

    def click(self, x=None, y=None, clicks: int = 1, interval: float = 0.0, button: str = "left", **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        with ctx:
            if _IS_WIN:
                win32_input.click(x, y, button=button, count=int(clicks or 1))
                return None
            import pyautogui

            return pyautogui.click(x, y, clicks=clicks, interval=interval, button=button)

    def doubleClick(self, x=None, y=None, button: str = "left", **_kw):
        return self.click(x, y, clicks=2, button=button)

    def rightClick(self, x=None, y=None, **_kw):
        return self.click(x, y, clicks=1, button="right")

    def middleClick(self, x=None, y=None, **_kw):
        return self.click(x, y, clicks=1, button="middle")

    def dragTo(self, x, y, duration: float = 0.15, button: str = "left", **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        with ctx:
            if _IS_WIN:
                sx, sy = win32_input.get_cursor_pos()
                win32_input.drag(sx, sy, x, y, button=button, abort_check=aborted)
                return None
            import pyautogui

            return pyautogui.dragTo(x, y, duration=duration, button=button)

    def scroll(self, clicks: float, x=None, y=None, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        with ctx:
            if _IS_WIN:
                dy = wheel_notches_from_delta(clicks)
                win32_input.scroll(dy=dy, x=x, y=y)
                return None
            import pyautogui

            return pyautogui.scroll(clicks, x=x, y=y)

    def hscroll(self, clicks: float, x=None, y=None, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        with ctx:
            if _IS_WIN:
                dx = wheel_notches_from_delta(clicks)
                win32_input.scroll(dx=dx, x=x, y=y)
                return None
            import pyautogui

            return pyautogui.hscroll(clicks, x=x, y=y)

    def press(self, keys, presses: int = 1, interval: float = 0.0, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        items = [keys] if isinstance(keys, str) else list(keys)
        with ctx:
            if _IS_WIN:
                for _ in range(max(1, int(presses or 1))):
                    if aborted():
                        break
                    for k in items:
                        if aborted():
                            break
                        canon = normalize_key(str(k))
                        if canon is not None:
                            win32_input.press_combo([canon])
                        else:
                            win32_input.type_text(str(k), abort_check=aborted)
                        if interval and interval > 0:
                            time.sleep(float(interval))
                return None
            import pyautogui

            return pyautogui.press(keys, presses=presses, interval=interval)

    def hotkey(self, *args, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted() or not args:
            return None
        with ctx:
            if _IS_WIN:
                try:
                    win32_input.press_combo(list(args), abort_check=aborted)
                    return None
                except ValueError:
                    pass
            import pyautogui

            return pyautogui.hotkey(*args)

    def keyDown(self, key: str, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted():
            return None
        with ctx:
            if _IS_WIN:
                win32_input.key_down(key)
                return None
            import pyautogui

            return pyautogui.keyDown(key)

    def keyUp(self, key: str, **_kw):
        ctx, _aborted = _safe_ctx()
        with ctx:
            if _IS_WIN:
                win32_input.key_up(key)
                return None
            import pyautogui

            return pyautogui.keyUp(key)

    def write(self, message: str, interval: float = TYPE_GAP_S, **_kw):
        ctx, aborted = _safe_ctx()
        if aborted() or not message:
            return None
        text = str(message)
        gap = max(0.005, min(0.04, float(interval or TYPE_GAP_S)))
        with ctx:
            if _IS_WIN:
                # Chunk >1000-char strings (essays / code files) so SendInput never rejects them.
                for i in range(0, len(text), MAX_TYPE_CHARS):
                    if aborted():
                        break
                    win32_input.type_text(
                        text[i : i + MAX_TYPE_CHARS],
                        gap_s=gap,
                        max_chars=0,
                        abort_check=aborted,
                    )
                return None
            import pyautogui

            return pyautogui.write(text, interval=interval)

    typewrite = write

    def locateOnScreen(self, *args, **kwargs):
        ensure_dpi_aware()
        import pyautogui

        return pyautogui.locateOnScreen(*args, **kwargs)

    def screenshot(self, *args, **kwargs):
        ensure_dpi_aware()
        import pyautogui

        return pyautogui.screenshot(*args, **kwargs)


safe_pyautogui = _SafePyAutoGUIShim()
