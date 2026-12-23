#!/usr/bin/env python3
"""
Native Windows Win32 overlays & System Tray for Nova Assistant (OpenUltron 1:1):
1. Floating Desktop Orb (96x96 logical px * DPI, WS_EX_LAYERED | WS_EX_TOOLWINDOW | HWND_TOPMOST)
2. Pilot Mode Top-Center Status Pill (440x44 logical px * DPI, 3x supersampled, WS_EX_TRANSPARENT | WS_EX_LAYERED | HWND_TOPMOST)
3. Windows System Tray with exact OpenUltron menu items & physical mic enumeration
4. Global WH_KEYBOARD_LL hook for Esc x2 Pilot abort
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import os
import sys
import threading
import time
from typing import Callable

if os.name == "nt":
    from PIL import Image, ImageDraw, ImageFont

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32
    winmm = ctypes.windll.winmm

    # Types & Constants
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)

    WS_POPUP = 0x80000000
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000

    SW_HIDE = 0
    SW_SHOWNOACTIVATE = 4

    try:
        from win32_input import OUR_TAG as _NOVA_OUR_TAG
    except Exception:
        _NOVA_OUR_TAG = 0x05C7D1FE

    WM_DESTROY = 0x0002
    WM_COMMAND = 0x0111
    WM_LBUTTONDOWN = 0x0201
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    WM_NCLBUTTONDOWN = 0x00A1
    WM_KEYDOWN = 0x0100
    WM_USER = 0x0400
    WM_TRAYICON = WM_USER + 20

    HTCAPTION = 2
    VK_ESCAPE = 0x1B
    WH_KEYBOARD_LL = 13

    CS_DBLCLKS = 0x0008
    IDC_HAND = 32649
    SM_CXSCREEN = 0
    SM_CYSCREEN = 1

    ULW_ALPHA = 0x00000002
    AC_SRC_OVER = 0x00
    AC_SRC_ALPHA = 0x01
    DIB_RGB_COLORS = 0
    BI_RGB = 0

    MF_STRING = 0x0000
    MF_SEPARATOR = 0x0800
    MF_CHECKED = 0x0008
    MF_UNCHECKED = 0x0000
    MF_POPUP = 0x0010
    TPM_RETURNCMD = 0x0100
    TPM_NONOTIFY = 0x0080

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002
    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040
    IDI_APPLICATION = 32512

    class POINT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_byte),
            ("BlendFlags", ctypes.c_byte),
            ("SourceConstantAlpha", ctypes.c_byte),
            ("AlphaFormat", ctypes.c_byte),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.UINT),
            ("style", wt.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wt.HINSTANCE),
            ("hIcon", wt.HICON),
            ("hCursor", wt.HICON),
            ("hbrBackground", wt.HBRUSH),
            ("lpszMenuName", wt.LPCWSTR),
            ("lpszClassName", wt.LPCWSTR),
            ("hIconSm", wt.HICON),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("hWnd", wt.HWND),
            ("uID", wt.UINT),
            ("uFlags", wt.UINT),
            ("uCallbackMessage", wt.UINT),
            ("hIcon", wt.HICON),
            ("szTip", wt.WCHAR * 128),
            ("dwState", wt.DWORD),
            ("dwStateMask", wt.DWORD),
            ("szInfo", wt.WCHAR * 256),
            ("uTimeoutOrVersion", wt.UINT),
            ("szInfoTitle", wt.WCHAR * 64),
            ("dwInfoFlags", wt.DWORD),
        ]

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wt.DWORD),
            ("scanCode", wt.DWORD),
            ("flags", wt.DWORD),
            ("time", wt.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class WAVEINCAPSW(ctypes.Structure):
        _fields_ = [
            ("wMid", wt.WORD),
            ("wPid", wt.WORD),
            ("vDriverVersion", wt.UINT),
            ("szPname", wt.WCHAR * 32),
            ("dwFormats", wt.DWORD),
            ("wChannels", wt.WORD),
            ("wReserved1", wt.WORD),
        ]

    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    user32.CallNextHookEx.restype = LRESULT

    def _dpi_scale() -> float:
        try:
            dpi = user32.GetDpiForSystem()
            return max(1.0, dpi / 96.0)
        except Exception:
            return 1.0


THEME_RGB = {
    "ultron": (255, 42, 31),
    "neon": (47, 155, 255),
    "arc": (62, 230, 255),
    "crimson": (255, 77, 94),
    "gold": (255, 194, 71),
    "emerald": (61, 255, 168),
    "violet": (179, 136, 255),
}


def compute_orb_lean(
    dx: float, dy: float, max_dist: float = 240.0, max_shift: float = 12.0
) -> tuple[float, float, float]:
    """Return `(lean_x, lean_y, proximity_0_to_1)` pulling the orb gently toward cursor."""
    dist = math.hypot(dx, dy)
    if max_dist <= 0.0 or dist <= 0.0 or dist >= max_dist:
        return 0.0, 0.0, 0.0
    prox = max(0.0, min(1.0, 1.0 - dist / max_dist))
    strength = prox * max_shift
    return (dx / dist) * strength, (dy / dist) * strength, prox


def list_physical_microphones() -> list[tuple[int, str]]:
    if os.name != "nt":
        return []
    virtual_kw = (
        "stereo mix",
        "loopback",
        "virtual",
        "cable",
        "voicemeeter",
        "what u hear",
        "wave out",
        "steam streaming",
        "broadcast",
    )
    out: list[tuple[int, str]] = []
    try:
        count = winmm.waveInGetNumDevs()
        for idx in range(count):
            caps = WAVEINCAPSW()
            if winmm.waveInGetDevCapsW(idx, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                name = caps.szPname.strip()
                low = name.lower()
                if name and not any(k in low for k in virtual_kw):
                    out.append((idx, name))
    except Exception:
        pass
    return out


def is_autostart_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, "NovaUltronAssistant")
            return True
    except OSError:
        return False


def set_autostart_enabled(enable: bool) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_WRITE) as k:
            if enable:
                exe = f'"{sys.executable}"'
                if not getattr(sys, "frozen", False):
                    exe = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
                winreg.SetValueEx(k, "NovaUltronAssistant", 0, winreg.REG_SZ, exe)
            else:
                try:
                    winreg.DeleteValue(k, "NovaUltronAssistant")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


class NativeWin32Shell:
    """Hosts the Floating Orb, Pilot Pill, Double-Esc Hook, and System Tray."""

    def __init__(
        self,
        icon_path: str | None = None,
        on_open_ultron: Callable[[], None] | None = None,
        on_toggle_wake: Callable[[bool], None] | None = None,
        on_toggle_private_voice: Callable[[bool], None] | None = None,
        on_select_mic: Callable[[int, str], None] | None = None,
        on_toggle_pilot: Callable[[bool], None] | None = None,
        on_support: Callable[[], None] | None = None,
        on_quit: Callable[[], None] | None = None,
    ):
        self.icon_path = icon_path
        self.on_open_ultron = on_open_ultron or (lambda: None)
        self.on_toggle_wake = on_toggle_wake or (lambda _v: None)
        self.on_toggle_private_voice = on_toggle_private_voice or (lambda _v: None)
        self.on_select_mic = on_select_mic or (lambda _i, _n: None)
        self.on_toggle_pilot = on_toggle_pilot or (lambda _v: None)
        self.on_support = on_support or (lambda: None)
        self.on_quit = on_quit or (lambda: None)

        self._lock = threading.Lock()
        self._stop = threading.Event()

        self.floating_visible = True
        self.wake_enabled = True
        self.private_voice = False
        self.selected_mic_idx = 0
        self.theme = "ultron"
        self.orb_state = "idle"  # idle | hearing | thinking | speaking | paused
        self.night_mode = False
        self._nudge_pulse_start: float = 0.0
        self._nudge_pulse_end: float = 0.0

        self.pilot_visible = False
        self.pilot_state = "ready"  # ready | busy | done | halt
        self.pilot_step = 1
        self.pilot_status = "ready"
        self.pilot_elapsed = 0.0

        self._cue: dict | None = None
        self._karaoke: dict | None = None
        self._threads: list[threading.Thread] = []

    def start(self):
        if os.name != "nt":
            return
        for target in (
            self._run_orb_widget,
            self._run_pilot_pill,
            self._run_pointer_cue,
            self._run_karaoke_bar,
            self._run_tray,
            self._run_esc_hook,
        ):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self):
        self._stop.set()

    def set_orb_state(self, phase: str, wake: bool | None = None, theme: str | None = None):
        with self._lock:
            if theme:
                self.theme = theme
            if wake is not None:
                self.wake_enabled = wake
            if phase == "listening":
                self.orb_state = "hearing"
            elif phase in ("thinking", "speaking"):
                self.orb_state = phase
            elif not self.wake_enabled:
                self.orb_state = "paused"
            else:
                self.orb_state = "idle"

    def set_night_mode(self, active: bool):
        """Dim and slow the floating orb softly during Night Mode hours."""
        with self._lock:
            self.night_mode = bool(active)

    def trigger_nudge_pulse(self, duration_s: float = 1.6):
        """Pulse the floating desktop orb softly right before a proactive nudge."""
        now = time.monotonic()
        with self._lock:
            self._nudge_pulse_start = now
            self._nudge_pulse_end = now + max(0.4, float(duration_s))

    def set_pilot(self, visible: bool, state: str = "ready", step: int = 1, status: str = "ready", elapsed: float = 0.0):
        with self._lock:
            self.pilot_visible = visible
            self.pilot_state = state
            self.pilot_step = step
            self.pilot_status = status
            self.pilot_elapsed = elapsed

    def show_pointer_cue(
        self,
        x: int,
        y: int,
        kind: str = "click",
        label: str = "",
        duration: float | None = None,
    ):
        """Show a click-through Freefall-style target ring/ripple at physical screen (x, y)."""
        k = (kind or "click").strip().lower()
        default_dur = {
            "guide": 1.6,
            "dry-run": 1.3,
            "drag": 0.9,
            "move": 0.55,
            "point": 0.9,
        }.get(k, 0.75)
        dur = max(0.2, min(4.0, float(duration if duration is not None else default_dur)))
        now = time.monotonic()
        with self._lock:
            self._cue = {
                "x": int(x),
                "y": int(y),
                "kind": k,
                "label": str(label or "")[:28],
                "start": now,
                "end": now + dur,
                "dur": dur,
            }

    def show_karaoke_line(
        self,
        text: str,
        next_line: str = "",
        duration: float = 5.0,
    ):
        """Show a click-through bottom-center karaoke lyric line on desktop."""
        clean = str(text or "").strip()[:110]
        if not clean:
            self.clear_karaoke()
            return
        now = time.monotonic()
        dur = max(0.5, min(30.0, float(duration)))
        with self._lock:
            self._karaoke = {
                "text": clean,
                "next": str(next_line or "").strip()[:90],
                "end": now + dur,
            }

    def clear_karaoke(self):
        with self._lock:
            self._karaoke = None

    def _run_karaoke_bar(self):
        dpi = _dpi_scale()
        win_w = int(round(760 * dpi))
        win_h = int(round(76 * dpi))
        ss = 2
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "NovaKaraokeBarOverlay"

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wnd_proc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        sw = user32.GetSystemMetrics(SM_CXSCREEN)
        sh = user32.GetSystemMetrics(SM_CYSCREEN)
        x0 = (sw - win_w) // 2
        y0 = max(20, sh - win_h - int(round(88 * dpi)))
        ex_style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hwnd = user32.CreateWindowExW(ex_style, cls_name, "", WS_POPUP, x0, y0, win_w, win_h, None, None, hinst, None)
        if not hwnd:
            return

        try:
            font_main = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", int(20 * dpi * ss))
            font_next = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", int(13 * dpi * ss))
        except Exception:
            font_main = ImageFont.load_default()
            font_next = ImageFont.load_default()

        shown = False
        last_key = ("", "")
        msg = wt.MSG()
        while not self._stop.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            now = time.monotonic()
            with self._lock:
                data = dict(self._karaoke) if self._karaoke else None

            if not data or now >= data["end"]:
                if shown:
                    user32.ShowWindow(hwnd, SW_HIDE)
                    shown = False
                    last_key = ("", "")
                time.sleep(0.08)
                continue

            key = (data["text"], data["next"])
            if not shown:
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                shown = True

            if key != last_key:
                last_key = key
                img = Image.new("RGBA", (win_w * ss, win_h * ss), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                d.rounded_rectangle(
                    (4, 4, win_w * ss - 5, win_h * ss - 5),
                    radius=int(16 * dpi * ss),
                    fill=(12, 14, 22, 215),
                    outline=(62, 230, 255, 190),
                    width=max(2, ss),
                )
                cx = (win_w * ss) // 2
                main_y = int(win_h * ss * (0.37 if data["next"] else 0.5))
                d.text((cx, main_y), data["text"], fill=(255, 255, 255, 250), font=font_main, anchor="mm")
                if data["next"]:
                    d.text((cx, int(win_h * ss * 0.74)), data["next"], fill=(175, 200, 220, 210), font=font_next, anchor="mm")
                self._blit_pil_to_layered(hwnd, img.resize((win_w, win_h), Image.Resampling.LANCZOS))
            time.sleep(0.05)

    def _run_pointer_cue(self):
        dpi = _dpi_scale()
        win_w = int(round(180 * dpi))
        win_h = int(round(120 * dpi))
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "NovaPointerCueOverlay"

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wnd_proc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        ex_style = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        hwnd = user32.CreateWindowExW(ex_style, cls_name, "", WS_POPUP, 0, 0, win_w, win_h, None, None, hinst, None)
        if not hwnd:
            return

        palette = {
            "click": (34, 211, 238),     # cyan ripple
            "double": (52, 211, 153),    # emerald double-click
            "right": (192, 132, 252),    # violet right-click
            "drag": (244, 114, 182),     # pink drag
            "guide": (250, 204, 21),     # gold guide pointer
            "dry-run": (251, 146, 60),   # amber dry-run preview
            "move": (96, 165, 250),      # blue move
            "point": (250, 204, 21),     # gold point
        }
        ss = 2
        try:
            font_lbl = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", int(11 * dpi * ss))
        except Exception:
            font_lbl = ImageFont.load_default()

        shown = False
        msg = wt.MSG()
        while not self._stop.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), hwnd, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            now = time.monotonic()
            with self._lock:
                cue = dict(self._cue) if self._cue else None

            if not cue or now >= cue["end"]:
                if shown:
                    user32.ShowWindow(hwnd, SW_HIDE)
                    shown = False
                time.sleep(0.03)
                continue

            if not shown:
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                shown = True

            px, py = cue["x"] - win_w // 2, cue["y"] - win_h // 2
            user32.SetWindowPos(hwnd, -1, px, py, win_w, win_h, 0x0010 | 0x0001)  # SWP_NOACTIVATE | SWP_NOSIZE

            progress = max(0.0, min(1.0, (now - cue["start"]) / cue["dur"]))
            # Fast expand, smooth fade out
            ease = 1.0 - (1.0 - progress) ** 3
            alpha = int(235 * (1.0 - progress ** 1.6))
            rgb = palette.get(cue["kind"], palette["click"])

            img = Image.new("RGBA", (win_w * ss, win_h * ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            cx = (win_w * ss) // 2
            cy = (win_h * ss) // 2

            r_outer = int((12 + 34 * ease) * dpi * ss)
            r_mid = int((8 + 16 * ease) * dpi * ss)
            r_dot = int(max(3, 5 * (1.0 - 0.4 * ease)) * dpi * ss)

            d.ellipse((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), outline=(*rgb, alpha), width=max(2, int(2.5 * ss)))
            if cue["kind"] in ("double", "guide", "dry-run"):
                d.ellipse((cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid), outline=(*rgb, int(alpha * 0.75)), width=max(1, int(1.5 * ss)))
            d.ellipse((cx - r_dot, cy - r_dot, cx + r_dot, cy + r_dot), fill=(*rgb, min(255, int(alpha * 1.1))))

            lbl = cue["label"] or (cue["kind"].upper() if cue["kind"] in ("guide", "dry-run") else "")
            if lbl:
                tw = max(48 * ss, int(len(lbl) * 6.8 * dpi * ss) + 14 * ss)
                th = int(19 * dpi * ss)
                by = cy + int(22 * dpi * ss)
                if by + th < win_h * ss - 2:
                    d.rounded_rectangle(
                        (cx - tw // 2, by, cx + tw // 2, by + th),
                        radius=int(6 * ss),
                        fill=(14, 16, 22, int(alpha * 0.9)),
                        outline=(*rgb, int(alpha * 0.85)),
                        width=max(1, ss),
                    )
                    d.text((cx, by + th // 2), lbl, fill=(245, 248, 255, alpha), font=font_lbl, anchor="mm")

            self._blit_pil_to_layered(hwnd, img.resize((win_w, win_h), Image.Resampling.LANCZOS))
            time.sleep(0.025)

    def _blit_pil_to_layered(self, hwnd, img: "Image.Image"):
        w, h = img.size
        bgra = img.convert("RGBA").tobytes("raw", "BGRA")
        # Premultiply alpha for UpdateLayeredWindow
        arr = bytearray(bgra)
        for i in range(0, len(arr), 4):
            a = arr[i + 3]
            if a == 0:
                arr[i] = arr[i + 1] = arr[i + 2] = 0
            elif a < 255:
                arr[i] = (arr[i] * a) // 255
                arr[i + 1] = (arr[i + 1] * a) // 255
                arr[i + 2] = (arr[i + 2] * a) // 255

        screen_dc = user32.GetDC(None)
        mem_dc = gdi32.CreateCompatibleDC(screen_dc)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(mem_dc, hbmp)
        ctypes.memmove(bits, bytes(arr), len(arr))

        dst_sz = SIZE(w, h)
        src_pt = POINT(0, 0)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(
            hwnd, screen_dc, None, ctypes.byref(dst_sz), mem_dc, ctypes.byref(src_pt), 0, ctypes.byref(blend), ULW_ALPHA
        )
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)

    def _run_orb_widget(self):
        dpi = _dpi_scale()
        size = int(round(96 * dpi))
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "NovaPythonOrbWidget"

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_LBUTTONDBLCLK:
                self.on_open_ultron()
                return 0
            if msg == WM_LBUTTONDOWN:
                user32.ReleaseCapture()
                user32.SendMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, 0)
                return 0
            if msg == WM_RBUTTONUP:
                menu = user32.CreatePopupMenu()
                user32.AppendMenuW(menu, MF_STRING, 1, "Open Nova")
                user32.AppendMenuW(menu, MF_STRING, 2, "Hide this widget")
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.SetForegroundWindow(hwnd)
                cmd = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, hwnd, None)
                user32.DestroyMenu(menu)
                if cmd == 1:
                    self.on_open_ultron()
                elif cmd == 2:
                    self.floating_visible = False
                    user32.ShowWindow(hwnd, SW_HIDE)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = CS_DBLCLKS
        wc.lpfnWndProc = wnd_proc
        wc.hInstance = hinst
        wc.hCursor = user32.LoadCursorW(None, IDC_HAND)
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        sw = user32.GetSystemMetrics(SM_CXSCREEN)
        sh = user32.GetSystemMetrics(SM_CYSCREEN)
        x0 = sw - size - int(24 * dpi)
        y0 = sh - size - int(64 * dpi)
        hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
            cls_name, cls_name, WS_POPUP, x0, y0, size, size, None, None, hinst, None
        )
        if not hwnd:
            return
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

        t0 = time.monotonic()
        msg = wt.MSG()
        while not self._stop.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            if not self.floating_visible:
                user32.ShowWindow(hwnd, SW_HIDE)
                time.sleep(0.12)
                continue
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

            with self._lock:
                st = self.orb_state
                night = self.night_mode
                nudge_start = self._nudge_pulse_start
                nudge_end = self._nudge_pulse_end
                ar, ag, ab = THEME_RGB.get(self.theme, (255, 42, 31))

            # Subtle magnetic cursor lean (within 140px, up to 6px) & brighter glow ring
            lean_x, lean_y, hover_prox = 0.0, 0.0, 0.0
            try:
                rect = wt.RECT()
                pt = POINT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)) and user32.GetCursorPos(ctypes.byref(pt)):
                    wcx = (rect.left + rect.right) * 0.5
                    wcy = (rect.top + rect.bottom) * 0.5
                    lean_x, lean_y, hover_prox = compute_orb_lean(
                        pt.x - wcx,
                        pt.y - wcy,
                        max_dist=140.0 * dpi,
                        max_shift=6.0 * dpi * 2.0,
                    )
            except Exception:
                pass

            now_mono = time.monotonic()
            t = now_mono - t0
            nudge_boost = 0.0
            if nudge_end > now_mono and nudge_end > nudge_start:
                prog = (now_mono - nudge_start) / (nudge_end - nudge_start)
                nudge_boost = math.sin(math.pi * max(0.0, min(1.0, prog)))

            if night:
                # Soft dimmed breathing during Night Mode hours (~30% opacity reduction)
                ar = int(ar * 0.72 + 40 * 0.28)
                ag = int(ag * 0.72 + 32 * 0.28)
                ab = int(ab * 0.72 + 52 * 0.28)
            spd = {"thinking": 6.0, "speaking": 4.5, "hearing": 3.2, "paused": 0.6}.get(
                st, 0.68 if night else 1.05
            )
            breathe = 0.5 + 0.5 * math.sin(t * spd)
            pulse = min(1.0, breathe + hover_prox * 0.38 + nudge_boost * 0.6)
            alpha_scale = 0.70 if night else 1.0

            # 2x supersampled orb render for razor-sharp edges
            ss = size * 2
            img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            pad = int(ss * (0.095 - 0.015 * breathe))
            d.ellipse((pad, pad, ss - pad, ss - pad), fill=(10, 4, 5, int(215 * alpha_scale)))

            if nudge_boost > 0.01:
                nr = int(ss * (0.08 + 0.05 * nudge_boost))
                d.ellipse(
                    (nr, nr, ss - nr, ss - nr),
                    outline=(ar, ag, ab, int(210 * nudge_boost * alpha_scale)),
                    width=max(2, int(2.5 * dpi)),
                )

            ring_pad = int(ss * (0.145 - 0.024 * pulse))
            ring_alpha = int(min(255, (195 + 55 * hover_prox + 40 * nudge_boost) * alpha_scale))
            d.ellipse(
                (ring_pad, ring_pad, ss - ring_pad, ss - ring_pad),
                outline=(ar, ag, ab, ring_alpha),
                width=max(3, int((3.0 + hover_prox * 1.1) * dpi)),
            )

            ang = math.degrees(t * spd * 0.8)
            arc_pad = int(ss * 0.21)
            ox = int(round(lean_x))
            oy = int(round(lean_y))
            d.arc(
                (arc_pad + ox, arc_pad + oy, ss - arc_pad + ox, ss - arc_pad + oy),
                start=ang,
                end=ang + 110,
                fill=(ar, ag, ab, int(240 * alpha_scale)),
                width=max(3, int(3.5 * dpi)),
            )
            d.arc(
                (arc_pad + ox, arc_pad + oy, ss - arc_pad + ox, ss - arc_pad + oy),
                start=ang + 180,
                end=ang + 290,
                fill=(255, 232, 228, int(190 * alpha_scale)),
                width=max(2, int(2.5 * dpi)),
            )

            core_r = int(ss * (0.13 + 0.055 * pulse))
            cx = ss // 2 + ox
            cy = ss // 2 + oy
            d.ellipse(
                (cx - core_r, cy - core_r, cx + core_r, cy + core_r),
                fill=(ar, ag, ab, int(min(255, (225 + 25 * hover_prox) * alpha_scale))),
            )
            inner_r = max(4, core_r // 2)
            d.ellipse(
                (cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r),
                fill=(255, 240, 235, int(230 * alpha_scale)),
            )

            final_img = img.resize((size, size), Image.Resampling.LANCZOS)
            self._blit_pil_to_layered(hwnd, final_img)
            time.sleep(0.033)

    def _run_pilot_pill(self):
        dpi = _dpi_scale()
        win_w = int(round(440 * dpi))
        win_h = int(round(44 * dpi))
        ss = 3  # 3x supersampled
        ss_w, ss_h = win_w * ss, win_h * ss
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "NovaPythonPilotPill"

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wnd_proc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        sw = user32.GetSystemMetrics(SM_CXSCREEN)
        x0 = (sw - win_w) // 2
        y0 = int(round(14 * dpi))
        hwnd = user32.CreateWindowExW(
            WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            cls_name, cls_name, WS_POPUP, x0, y0, win_w, win_h, None, None, hinst, None
        )
        if not hwnd:
            return

        # Load fonts for 3x surface
        try:
            font_title = ImageFont.truetype("C:\\Windows\\Fonts\\bahnschrift.ttf", int(15 * dpi * ss))
        except Exception:
            font_title = ImageFont.load_default()
        try:
            font_mono = ImageFont.truetype("C:\\Windows\\Fonts\\consola.ttf", int(12 * dpi * ss))
            font_badge = ImageFont.truetype("C:\\Windows\\Fonts\\consola.ttf", int(10 * dpi * ss))
        except Exception:
            font_mono = ImageFont.load_default()
            font_badge = ImageFont.load_default()

        t0 = time.monotonic()
        msg = wt.MSG()
        while not self._stop.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            with self._lock:
                vis = self.pilot_visible
                pst = self.pilot_state
                step = self.pilot_step
                status = self.pilot_status
                elapsed = self.pilot_elapsed

            if not vis:
                user32.ShowWindow(hwnd, SW_HIDE)
                time.sleep(0.08)
                continue
            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)

            rim = {"done": (46, 229, 157), "halt": (255, 176, 46)}.get(pst, (255, 59, 59))
            t = time.monotonic() - t0
            img = Image.new("RGBA", (ss_w, ss_h), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)

            # Vertical dark gradient capsule
            mask = Image.new("L", (ss_w, ss_h), 0)
            md = ImageDraw.Draw(mask)
            md.rounded_rectangle((2, 2, ss_w - 3, ss_h - 3), radius=ss_h // 2, fill=242)

            grad = Image.new("RGBA", (ss_w, ss_h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(grad)
            for row in range(ss_h):
                f = row / max(1, ss_h - 1)
                r = int(22 + (9 - 22) * f)
                g = int(25 + (10 - 25) * f)
                b = int(31 + (14 - 31) * f)
                gd.line([(0, row), (ss_w, row)], fill=(r, g, b, 245))
            img.paste(grad, (0, 0), mask)

            # Accent rim
            d.rounded_rectangle((2, 2, ss_w - 3, ss_h - 3), radius=ss_h // 2, outline=(*rim, 220), width=max(2, ss))

            # Sweeping accent scanline along bottom border
            scan_x = int(((t * 0.65) % 1.0) * ss_w)
            scan_w = int(65 * dpi * ss)
            d.line([(max(ss_h // 2, scan_x - scan_w), ss_h - 4), (min(ss_w - ss_h // 2, scan_x + scan_w), ss_h - 4)], fill=(*rim, 255), width=max(2, ss))

            # Left 4-arc rotating reticle + pulsing core (cx=24, r=11)
            cx = int(24 * dpi * ss)
            cy = ss_h // 2
            rr = int(11 * dpi * ss)
            base_ang = math.degrees(t * 2.2)
            for q in range(4):
                a0 = base_ang + q * 90
                d.arc((cx - rr, cy - rr, cx + rr, cy + rr), start=a0, end=a0 + 52, fill=(*rim, 240), width=max(2, int(1.8 * ss)))
            cr = int((3.5 + 1.5 * math.sin(t * 4.5)) * dpi * ss)
            d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(*rim, 255))

            # Title PILOT + vertical divider
            d.text((int(42 * dpi * ss), cy), "PILOT", fill=(238, 240, 244, 255), font=font_title, anchor="lm")
            div_x = int(96 * dpi * ss)
            d.line([(div_x, int(ss_h * 0.25)), (div_x, int(ss_h * 0.75))], fill=(90, 96, 108, 220), width=max(2, ss))

            # Step + status
            st_line = f"{step:02d}  {status[:22]}"
            d.text((int(108 * dpi * ss), cy), st_line, fill=(224, 228, 234, 255), font=font_mono, anchor="lm")

            # ESCx2 pill badge while busy
            if pst == "busy":
                bx0 = int(316 * dpi * ss)
                bx1 = int(376 * dpi * ss)
                by0 = int(11 * dpi * ss)
                by1 = int(33 * dpi * ss)
                d.rounded_rectangle((bx0, by0, bx1, by1), radius=int(6 * ss), fill=(255, 59, 59, 45), outline=(255, 59, 59, 190), width=ss)
                d.text(((bx0 + bx1) // 2, cy), "ESC×2", fill=(255, 195, 195, 255), font=font_badge, anchor="mm")

            # Elapsed time on right
            d.text((win_w * ss - int(16 * dpi * ss), cy), f"{elapsed:.1f}s", fill=(180, 186, 196, 255), font=font_mono, anchor="rm")

            out_img = img.resize((win_w, win_h), Image.Resampling.LANCZOS)
            self._blit_pil_to_layered(hwnd, out_img)
            time.sleep(0.033)

    def _run_esc_hook(self):
        last_esc = 0.0

        @HOOKPROC
        def ll_kb(code, wparam, lparam):
            nonlocal last_esc
            if code >= 0 and wparam == WM_KEYDOWN:
                kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if int(kb.dwExtraInfo) == _NOVA_OUR_TAG:
                    return user32.CallNextHookEx(None, code, wparam, lparam)
                if kb.vkCode == VK_ESCAPE:
                    now = time.monotonic()
                    if now - last_esc <= 0.6:
                        if self.pilot_visible:
                            self.set_pilot(False, "halt", self.pilot_step, "halted", self.pilot_elapsed)
                            self.on_toggle_pilot(False)
                    last_esc = now
            return user32.CallNextHookEx(None, code, wparam, lparam)

        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, ll_kb, None, 0)
        msg = wt.MSG()
        while not self._stop.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if hook:
            user32.UnhookWindowsHookEx(hook)

    def _run_tray(self):
        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "NovaPythonTrayHost"

        def show_menu(hwnd):
            mics = list_physical_microphones()
            menu = user32.CreatePopupMenu()
            mic_sub = user32.CreatePopupMenu()
            if not mics:
                user32.AppendMenuW(mic_sub, MF_STRING | MF_CHECKED, 200, "Default Microphone")
            else:
                for idx, name in mics:
                    chk = MF_CHECKED if idx == self.selected_mic_idx else MF_UNCHECKED
                    user32.AppendMenuW(mic_sub, MF_STRING | chk, 200 + idx, name[:48])

            user32.AppendMenuW(menu, MF_STRING, 101, "Open Nova")
            user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.floating_visible else MF_UNCHECKED), 102, "Floating widget")
            user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.wake_enabled else MF_UNCHECKED), 103, 'Listening ("Nova")')
            user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.private_voice else MF_UNCHECKED), 104, "Private voice (offline, robotic)")
            user32.AppendMenuW(menu, MF_POPUP, mic_sub, "Microphone")
            user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if is_autostart_enabled() else MF_UNCHECKED), 105, "Start with Windows")
            user32.AppendMenuW(menu, MF_STRING | (MF_CHECKED if self.pilot_visible else MF_UNCHECKED), 106, "Pilot mode (I drive the PC)")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, 107, "About Nova")
            user32.AppendMenuW(menu, MF_STRING, 108, "Quit Nova")

            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, hwnd, None)
            user32.DestroyMenu(mic_sub)
            user32.DestroyMenu(menu)

            if cmd == 101:
                self.on_open_ultron()
            elif cmd == 102:
                self.floating_visible = not self.floating_visible
            elif cmd == 103:
                self.wake_enabled = not self.wake_enabled
                self.on_toggle_wake(self.wake_enabled)
            elif cmd == 104:
                self.private_voice = not self.private_voice
                self.on_toggle_private_voice(self.private_voice)
            elif cmd == 105:
                set_autostart_enabled(not is_autostart_enabled())
            elif cmd == 106:
                next_p = not self.pilot_visible
                self.set_pilot(next_p, "busy" if next_p else "halt", 1, "ready" if next_p else "halted", 0.0)
                self.on_toggle_pilot(next_p)
            elif cmd == 107:
                self.on_support()
            elif cmd == 108:
                self.on_quit()
            elif cmd >= 200:
                mic_id = cmd - 200
                self.selected_mic_idx = mic_id
                match = next((n for i, n in mics if i == mic_id), "Default Microphone")
                self.on_select_mic(mic_id, match)

        @WNDPROC
        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                if lparam in (WM_LBUTTONDBLCLK, 0x0202):
                    self.on_open_ultron()
                elif lparam == WM_RBUTTONUP:
                    show_menu(hwnd)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wnd_proc
        wc.hInstance = hinst
        wc.lpszClassName = cls_name
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, cls_name, cls_name, 0, 0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            return

        hicon = None
        if self.icon_path and os.path.isfile(self.icon_path):
            hicon = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if not hicon:
            hicon = user32.LoadIconW(None, IDI_APPLICATION)

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = hicon
        nid.szTip = "Nova Voice Assistant · Built by Sachin"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        msg = wt.MSG()
        while not self._stop.is_set() and user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1) >= 0:
            if msg.message:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.05)

        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
