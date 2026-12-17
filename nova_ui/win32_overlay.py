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

    SW_HIDE = 0
    SW_SHOWNOACTIVATE = 4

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

        self.pilot_visible = False
        self.pilot_state = "ready"  # ready | busy | done | halt
        self.pilot_step = 1
        self.pilot_status = "ready"
        self.pilot_elapsed = 0.0

        self._threads: list[threading.Thread] = []

    def start(self):
        if os.name != "nt":
            return
        for target in (self._run_orb_widget, self._run_pilot_pill, self._run_tray, self._run_esc_hook):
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

    def set_pilot(self, visible: bool, state: str = "ready", step: int = 1, status: str = "ready", elapsed: float = 0.0):
        with self._lock:
            self.pilot_visible = visible
            self.pilot_state = state
            self.pilot_step = step
            self.pilot_status = status
            self.pilot_elapsed = elapsed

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
                ar, ag, ab = THEME_RGB.get(self.theme, (255, 42, 31))

            t = time.monotonic() - t0
            spd = {"thinking": 6.0, "speaking": 4.5, "hearing": 3.2, "paused": 0.6}.get(st, 1.6)
            pulse = 0.5 + 0.5 * math.sin(t * spd)

            # 2x supersampled orb render for razor-sharp edges
            ss = size * 2
            img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            pad = int(ss * 0.08)
            d.ellipse((pad, pad, ss - pad, ss - pad), fill=(10, 4, 5, 215))

            ring_pad = int(ss * (0.14 - 0.02 * pulse))
            d.ellipse((ring_pad, ring_pad, ss - ring_pad, ss - ring_pad), outline=(ar, ag, ab, 210), width=max(3, int(3 * dpi)))

            ang = math.degrees(t * spd * 0.8)
            arc_pad = int(ss * 0.21)
            d.arc((arc_pad, arc_pad, ss - arc_pad, ss - arc_pad), start=ang, end=ang + 110, fill=(ar, ag, ab, 240), width=max(3, int(3.5 * dpi)))
            d.arc((arc_pad, arc_pad, ss - arc_pad, ss - arc_pad), start=ang + 180, end=ang + 290, fill=(255, 232, 228, 190), width=max(2, int(2.5 * dpi)))

            core_r = int(ss * (0.14 + 0.05 * pulse))
            cx = ss // 2
            d.ellipse((cx - core_r, cx - core_r, cx + core_r, cx + core_r), fill=(ar, ag, ab, 235))
            inner_r = max(4, core_r // 2)
            d.ellipse((cx - inner_r, cx - inner_r, cx + inner_r, cx + inner_r), fill=(255, 240, 235, 230))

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
