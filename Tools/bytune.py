"""ByTune Desktop Player Control — Verified ByTune 1.3.x shortcuts + UI Automation.

Fixes from earlier version:
- No blocking time.sleep() inside async tools (prevents LiveKit event-loop stalls).
- No hardcoded user path (discovers %LOCALAPPDATA%\\Programs\\ByTune\\ByTune.exe on any PC).
- Uses ByTune's real keyboard shortcuts verified from its Electron bundle:
    Search: Ctrl+F or '/'   (NOT Ctrl+K / Ctrl+L)
    Play/Pause: Space
    Next / Skip: Shift+Right (NOT Ctrl+Right)
    Previous: Shift+Left     (NOT Ctrl+Left)
    Seek +5s / -5s: Right / Left
    Volume +5% / -5%: Up / Down
    Mute: M | Shuffle: S | Repeat: R | Queue: Q | Lyrics: L | Now Playing: N
- Uses Windows UI Automation (pywinauto) to click Like, Play Liked Songs, Lyrics,
  Queue, and Search results reliably instead of blind keystrokes.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

import pygetwindow as gw
from livekit.agents import function_tool

try:
    from safety_gate import is_aborted, safety_gate
except Exception:
    import contextlib

    class _NullSafety:
        def internal_action(self):
            return contextlib.nullcontext()

    safety_gate = _NullSafety()

    def is_aborted() -> bool:
        return False


# Real ByTune keyboard shortcuts (verified from ByTune 1.3.1 renderer bundle).
BYTUNE_SHORTCUTS: Dict[str, Tuple[str, ...]] = {
    "play_pause": ("space",),
    "next": ("shift", "right"),
    "previous": ("shift", "left"),
    "seek_forward": ("right",),
    "seek_back": ("left",),
    "volume_up": ("up",),
    "volume_down": ("down",),
    "mute": ("m",),
    "shuffle": ("s",),
    "repeat": ("r",),
    "queue": ("q",),
    "lyrics": ("l",),
    "now_playing": ("n",),
    "search": ("ctrl", "f"),
    "lyrics_earlier": ("[",),
    "lyrics_later": ("]",),
}

_EXCLUDED_TITLE_HINTS = (
    "novavoiceassistant",
    "windowsterminal",
    "antigravity",
    "visual studio code",
    "vscode",
    "cursor",
    "chrome",
    "edge",
    "explorer",
    "powershell",
    "command prompt",
    "bytune.py",
)


# ==================== DISCOVERY & WINDOW HELPERS ====================


def _find_bytune_exe() -> Optional[str]:
    """Locate ByTune.exe dynamically on any Windows user account."""
    env_override = os.getenv("BYTUNE_EXE_PATH", "").strip()
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    candidates = [
        env_override,
        os.path.join(local_app, "Programs", "ByTune", "ByTune.exe")
        if local_app
        else "",
        os.path.join(local_app, "ByTune", "ByTune.exe") if local_app else "",
        os.path.join(prog_files, "ByTune", "ByTune.exe"),
        os.path.join(prog_x86, "ByTune", "ByTune.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _is_bytune_process(hwnd: Any) -> bool:
    """Return True when hwnd belongs to the real ByTune.exe process."""
    if not hwnd or os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        import psutil

        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        if pid.value <= 0:
            return False
        name = (psutil.Process(pid.value).name() or "").lower()
        return name == "bytune.exe" or name.startswith("bytune")
    except Exception:
        return False


def _get_bytune_window_sync() -> Optional[Any]:
    """Return the main ByTune window (prefers real ByTune.exe, excludes IDEs/browsers)."""
    try:
        wins = gw.getAllWindows()
    except Exception:
        return None
    matches: List[Tuple[bool, Any]] = []
    for w in wins:
        title = (getattr(w, "title", "") or "").strip()
        low = title.lower()
        is_proc = _is_bytune_process(getattr(w, "_hWnd", None))
        if not is_proc:
            if "bytune" not in low:
                continue
            if any(h in low for h in _EXCLUDED_TITLE_HINTS):
                continue
        matches.append((is_proc, w))
    if not matches:
        return None
    # Prefer real ByTune.exe process, exact "ByTune" title, then largest visible window.
    matches.sort(
        key=lambda item: (
            item[0],
            (getattr(item[1], "title", "") or "").strip().lower() == "bytune",
            getattr(item[1], "width", 0) * getattr(item[1], "height", 0),
        ),
        reverse=True,
    )
    return matches[0][1]


def _activate_window_sync(win: Any) -> bool:
    """Restore and bring a window to foreground safely on Windows."""
    try:
        if getattr(win, "isMinimized", False):
            win.restore()
    except Exception:
        pass
    hwnd = getattr(win, "_hWnd", None)
    if hwnd and os.name == "nt":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.BringWindowToTop(hwnd)
            if not user32.SetForegroundWindow(hwnd):
                # Bypass Windows focus lock briefly with a benign Alt tap.
                user32.keybd_event(0x12, 0, 0, 0)
                user32.keybd_event(0x12, 0, 2, 0)
                user32.SetForegroundWindow(hwnd)
            return True
        except Exception:
            pass
    try:
        win.activate()
        return True
    except Exception as exc:
        # PyGetWindow frequently raises "Error code from Windows: 0" on success.
        return "error code from windows: 0" in str(exc).lower()


async def _ensure_bytune_open(wait_s: float = 7.0) -> Tuple[Optional[Any], str]:
    """Ensure ByTune is running and in the foreground. Returns (window, status_msg)."""
    if is_aborted():
        return None, "Stopped (abort active)."

    win = await asyncio.to_thread(_get_bytune_window_sync)
    if win is not None:
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.35)
        return win, "already_open"

    exe = _find_bytune_exe()
    if exe:
        await asyncio.to_thread(subprocess.Popen, [exe], close_fds=True)
    else:

        def _start_menu_launch() -> None:
            with safety_gate.internal_action():
                pyautogui.press("win")
            import time as _t

            _t.sleep(0.6)
            with safety_gate.internal_action():
                pyautogui.typewrite("bytune", interval=0.05)
            _t.sleep(0.6)
            with safety_gate.internal_action():
                pyautogui.press("enter")

        await asyncio.to_thread(_start_menu_launch)

    deadline = asyncio.get_running_loop().time() + wait_s
    while asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.4)
        win = await asyncio.to_thread(_get_bytune_window_sync)
        if win is not None:
            await asyncio.to_thread(_activate_window_sync, win)
            await asyncio.sleep(0.6)
            return win, "opened"

    hint = f" (tried {exe})" if exe else " (ByTune.exe not found in standard folders)"
    return None, f"❌ ByTune window did not open{hint}."


# ==================== UI AUTOMATION HELPERS ====================


def _get_bytune_uia_window_sync(win: Any) -> Optional[Any]:
    import sys

    if not hasattr(sys, "coinit_flags"):
        sys.coinit_flags = 2  # STA matches pythoncom.CoInitialize() and avoids COM revert warnings.
    try:
        from pywinauto import Desktop
    except Exception:
        return None
    hwnd = int(getattr(win, "_hWnd", 0) or 0)
    desktop = Desktop(backend="uia")
    try:
        if hwnd:
            wrapper = desktop.window(handle=hwnd).wrapper_object()
            if wrapper is not None:
                return wrapper
    except Exception:
        pass
    try:
        for dw in desktop.windows():
            try:
                title = (dw.window_text() or "").lower()
                if "bytune" in title and not any(
                    h in title for h in _EXCLUDED_TITLE_HINTS
                ):
                    return dw
            except Exception:
                continue
    except Exception:
        return None
    return None


def _elem_info(ctrl: Any) -> Dict[str, Any]:
    name = ""
    ctype = ""
    rect = (0, 0, 0, 0)
    info = getattr(ctrl, "element_info", None)
    try:
        name = (getattr(info, "name", "") or "").strip()
        if not name:
            name = (ctrl.window_text() or "").strip()
    except Exception:
        pass
    try:
        ctype = str(getattr(info, "control_type", "") or "")
    except Exception:
        pass
    try:
        r = ctrl.rectangle()
        rect = (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        pass
    return {
        "ctrl": ctrl,
        "name": name,
        "type": ctype,
        "rect": rect,
        "cx": (rect[0] + rect[2]) // 2,
        "cy": (rect[1] + rect[3]) // 2,
        "w": max(0, rect[2] - rect[0]),
        "h": max(0, rect[3] - rect[1]),
    }


def _scan_uia_controls_sync(
    win: Any,
    max_nodes: int = 250,
    budget_s: float = 1.2,
    control_types: Optional[Tuple[str, ...]] = None,
) -> List[Dict[str, Any]]:
    """Collect interactive UIA elements from ByTune using provider-side filtering."""
    import time as _t

    co_init = False
    try:
        import pythoncom

        pythoncom.CoInitialize()
        co_init = True
    except Exception:
        pass
    try:
        deadline = _t.monotonic() + budget_s
        uia_win = _get_bytune_uia_window_sync(win)
        if uia_win is None or _t.monotonic() >= deadline:
            return []
        wanted = control_types or (
            "Button",
            "Edit",
            "ListItem",
            "Hyperlink",
            "MenuItem",
            "TabItem",
            "Text",
        )
        raw_nodes: List[Any] = []
        if control_types:
            # Provider-side control_type filtering avoids walking thousands of Electron Group/Pane nodes.
            for ct in wanted:
                if _t.monotonic() >= deadline:
                    break
                try:
                    raw_nodes.extend(uia_win.descendants(control_type=ct))
                except Exception:
                    continue
        else:
            try:
                raw_nodes = list(uia_win.descendants())
            except Exception:
                return []
        out: List[Dict[str, Any]] = []
        for ctrl in raw_nodes[:max_nodes]:
            if _t.monotonic() >= deadline:
                break
            info = _elem_info(ctrl)
            if info["type"] in wanted and info["w"] > 0 and info["h"] > 0:
                out.append(info)
        return out
    finally:
        if co_init:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass


def _find_uia_by_title_sync(
    win: Any,
    title_re: str,
    control_types: Optional[Tuple[str, ...]] = None,
    budget_s: float = 1.2,
) -> List[Dict[str, Any]]:
    """Fast provider-side regex search for specific UIA elements (e.g. 'Liked Songs')."""
    import time as _t

    co_init = False
    try:
        import pythoncom

        pythoncom.CoInitialize()
        co_init = True
    except Exception:
        pass
    try:
        deadline = _t.monotonic() + budget_s
        uia_win = _get_bytune_uia_window_sync(win)
        if uia_win is None or _t.monotonic() >= deadline:
            return []
        out: List[Dict[str, Any]] = []
        types = control_types or (None,)
        for ct in types:
            if _t.monotonic() >= deadline:
                break
            try:
                kwargs: Dict[str, Any] = {"title_re": title_re}
                if ct is not None:
                    kwargs["control_type"] = ct
                for ctrl in uia_win.descendants(**kwargs)[:20]:
                    if _t.monotonic() >= deadline:
                        break
                    info = _elem_info(ctrl)
                    if info["w"] > 0 and info["h"] > 0:
                        out.append(info)
            except Exception:
                continue
        return out
    finally:
        if co_init:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass


async def _find_uia_by_title_fast(
    win: Any,
    title_re: str,
    control_types: Optional[Tuple[str, ...]] = None,
    timeout_s: float = 1.8,
) -> List[Dict[str, Any]]:
    """Run targeted provider-side UIA search on a daemon thread with hard timeout."""
    import threading

    result: Dict[str, Any] = {"items": []}
    done = threading.Event()

    def _worker() -> None:
        try:
            result["items"] = _find_uia_by_title_sync(
                win, title_re, control_types, max(0.5, timeout_s - 0.2)
            )
        except Exception:
            result["items"] = []
        finally:
            done.set()

    t = threading.Thread(target=_worker, name="bytune-uia-find", daemon=True)
    t.start()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while not done.is_set() and loop.time() < deadline:
        await asyncio.sleep(0.05)
    return result["items"] if done.is_set() else []


async def _scan_uia_fast(
    win: Any,
    max_nodes: int = 250,
    timeout_s: float = 1.5,
    control_types: Optional[Tuple[str, ...]] = None,
) -> List[Dict[str, Any]]:
    """Run UIA scan on a daemon thread with hard timeout so stuck COM calls never hang."""
    import threading

    result: Dict[str, Any] = {"items": []}
    done = threading.Event()

    def _worker() -> None:
        try:
            result["items"] = _scan_uia_controls_sync(
                win, max_nodes, max(0.5, timeout_s - 0.2), control_types=control_types
            )
        except Exception:
            result["items"] = []
        finally:
            done.set()

    t = threading.Thread(target=_worker, name="bytune-uia-scan", daemon=True)
    t.start()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while not done.is_set() and loop.time() < deadline:
        await asyncio.sleep(0.05)
    return result["items"] if done.is_set() else []


def _click_uia_item_sync(item: Dict[str, Any]) -> bool:
    ctrl = item["ctrl"]
    with safety_gate.internal_action():
        try:
            ctrl.invoke()
            return True
        except Exception:
            pass
        try:
            ctrl.click_input()
            return True
        except Exception:
            pass
        cx, cy = item["cx"], item["cy"]
        if cx > 0 and cy > 0:
            try:
                pyautogui.click(cx, cy)
                return True
            except Exception:
                pass
    return False


def _select_best_like_button(
    items: List[Dict[str, Any]], win_bottom: int
) -> Optional[Dict[str, Any]]:
    """Pick the Like button for the currently playing song (prefer bottom player bar)."""
    candidates = [
        it
        for it in items
        if it["type"] == "Button"
        and (
            it["name"].lower() == "like"
            or "liked songs" in it["name"].lower()
            and ("add to" in it["name"].lower() or "remove from" in it["name"].lower())
        )
    ]
    if not candidates:
        return None
    # Player bar sits near the bottom of the window; pick the lowest button.
    return max(candidates, key=lambda it: (it["cy"] >= win_bottom - 140, it["cy"]))


def _is_player_bar_area(item: Dict[str, Any], win_bottom: int) -> bool:
    return win_bottom > 0 and item["cy"] >= win_bottom - 115


def _is_result_play_button(item: Dict[str, Any], top: int, bottom: int) -> bool:
    """True only for playable search-result Play buttons (never Playlist/sidebar/player bar)."""
    if item.get("type") != "Button":
        return False
    cy = int(item.get("cy", 0))
    if cy <= top + 85 or _is_player_bar_area(item, bottom):
        return False
    name = (item.get("name") or "").strip().lower()
    if name != "play" and not name.startswith("play "):
        return False
    if any(
        bad in name
        for bad in (
            "liked",
            "downloads",
            "local music",
            "all your local",
            "queue",
            "playlist",
            "play next",
            "play later",
            "play previous",
            "play last",
        )
    ):
        return False
    return True


def _select_result_song_row_target(
    items: List[Dict[str, Any]],
    query: str,
    left: int,
    top: int,
    bottom: int,
    right: int = 0,
) -> Optional[Tuple[int, int, str]]:
    """Find a playable search-result row anchored by ByTune's 'More options for <Title>' button.

    ByTune 1.3.x song rows often omit a visible 'Play' UIA button (exposing only
    'Play next', 'Add to queue', and 'More options for <Title>'). Returns
    `(click_x, click_y, title)` on the song title/row area, safely clear of the
    sidebar and trailing action icons.
    """
    q_low = (query or "").strip().lower()
    prefix = "more options for "
    candidates: List[Tuple[Tuple[Any, ...], Tuple[int, int, str]]] = []
    for it in items:
        if it.get("type") != "Button":
            continue
        cy = int(it.get("cy", 0))
        cx = int(it.get("cx", 0))
        if cy <= top + 85 or _is_player_bar_area(it, bottom):
            continue
        name = (it.get("name") or "").strip()
        low = name.lower()
        if not low.startswith(prefix):
            continue
        title = name[len(prefix) :].strip()
        title_low = title.lower()
        # Score: exact query match > query words match > topmost row.
        exact_hit = bool(q_low) and q_low in title_low
        q_words = [w for w in q_low.split() if len(w) >= 2]
        word_hits = sum(1 for w in q_words if w in title_low)
        # Keep click safely inside the track row (past ~430px sidebar, well left of action icons).
        width = max(0, right - left) if right > left else 1920
        click_x = min(max(left + 520, cx - 700), max(left + 520, cx - 220))
        if width < 900:
            click_x = max(left + 200, cx - 260)
        candidates.append(((exact_hit, word_hits, -cy), (click_x, cy, title)))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return candidates[0][1]


def _select_result_play_button(
    items: List[Dict[str, Any]], query: str, top: int, bottom: int
) -> Optional[Dict[str, Any]]:
    """Pick the best search-result Play button (exact Top-result 'Play' or matching 'Play <title>')."""
    q_low = (query or "").strip().lower()
    return _find_matching_control(
        items,
        lambda it: _is_result_play_button(it, top, bottom),
        prefer=lambda it: (
            bool(q_low) and q_low in (it.get("name") or "").lower(),
            (it.get("name") or "").strip().lower() == "play",
            -int(it.get("cy", 0)),
            -int(it.get("cx", 0)),
        ),
    )


def _is_liked_songs_nav_item(item: Dict[str, Any], top: int, bottom: int) -> bool:
    """True only for the Liked Songs sidebar/library entry (never the player-bar heart button)."""
    if item.get("type") not in ("Button", "ListItem", "Hyperlink", "Text"):
        return False
    if _is_player_bar_area(item, bottom):
        return False
    cy = int(item.get("cy", 0))
    if top and cy <= top + 60:
        return False
    name = (item.get("name") or "").strip().lower()
    if "liked songs" not in name:
        return False
    if any(bad in name for bad in ("add to", "remove from", "play liked songs")):
        return False
    return True


def _select_liked_songs_play_button(
    items: List[Dict[str, Any]],
    shuffle: bool,
    top: int,
    bottom: int,
    *,
    allow_generic_play: bool = False,
) -> Optional[Dict[str, Any]]:
    """Pick the 'Play Liked Songs' (or Shuffle) button outside the player bar."""

    def _pred(it: Dict[str, Any]) -> bool:
        if it.get("type") != "Button":
            return False
        if _is_player_bar_area(it, bottom):
            return False
        cy = int(it.get("cy", 0))
        if top and cy <= top + 85:
            return False
        name = (it.get("name") or "").strip().lower()
        if shuffle and name == "shuffle":
            return True
        if name == "play liked songs":
            return True
        if allow_generic_play and not shuffle and name == "play":
            return True
        return False

    return _find_matching_control(
        items,
        _pred,
        prefer=lambda it: (
            (it.get("name") or "").strip().lower()
            == ("shuffle" if shuffle else "play liked songs"),
            (it.get("name") or "").strip().lower() == "play liked songs",
            -int(it.get("cy", 0)),
        ),
    )


def _find_matching_control(
    items: List[Dict[str, Any]],
    predicate: Callable[[Dict[str, Any]], bool],
    prefer: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Optional[Dict[str, Any]]:
    matches = [it for it in items if predicate(it)]
    if not matches:
        return None
    if prefer is not None:
        matches.sort(key=prefer, reverse=True)
    return matches[0]


async def _send_shortcut(name: str, win: Optional[Any] = None) -> None:
    keys = BYTUNE_SHORTCUTS[name]

    def _run() -> None:
        if win is not None:
            _activate_window_sync(win)
        with safety_gate.internal_action():
            if len(keys) == 1:
                pyautogui.press(keys[0])
            else:
                pyautogui.hotkey(*keys)

    await asyncio.to_thread(_run)


async def _send_media_key(key: str) -> None:
    def _run() -> None:
        with safety_gate.internal_action():
            pyautogui.press(key)

    await asyncio.to_thread(_run)


async def _paste_text_unicode(text: str) -> None:
    """Type ASCII or paste Unicode (Hindi/Telugu/etc.) cleanly into the focused field."""
    if text.isascii():
        await asyncio.to_thread(pyautogui.write, text, interval=0.03)
        return
    try:
        import pyperclip

        await asyncio.to_thread(pyperclip.copy, text)
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "v")
    except Exception:
        await asyncio.to_thread(pyautogui.write, text, interval=0.03)


async def _blur_search_if_focused(
    win: Any, items: Optional[List[Dict[str, Any]]] = None
) -> None:
    """If #global-search has focus, press Escape once so single-key shortcuts work."""
    if items is None:
        items = await _scan_uia_fast(win, timeout_s=1.0)
    search_box = _find_matching_control(
        items,
        lambda it: it["type"] == "Edit" and "play" in it["name"].lower(),
    )
    if search_box is None:
        return
    try:
        focused = await asyncio.to_thread(search_box["ctrl"].has_keyboard_focus)
    except Exception:
        focused = False
    if focused:
        await asyncio.to_thread(pyautogui.press, "escape")
        await asyncio.sleep(0.12)


def _win_bottom(win: Any) -> int:
    try:
        return int(getattr(win, "top", 0)) + int(getattr(win, "height", 0))
    except Exception:
        return 0


def _win_top(win: Any) -> int:
    try:
        return int(getattr(win, "top", 0))
    except Exception:
        return 0


async def _click_ocr_fallback(label: str) -> bool:
    """Fallback click via existing OCR tool if Electron UIA tree is unavailable."""
    try:
        from Tools.click_on_text import click_on_screen_text

        res = await click_on_screen_text(label)
        return "clicked" in str(res).lower() or "✅" in str(res)
    except Exception:
        return False


# ==================== PUBLIC LIVEKIT TOOLS ====================


@function_tool()
async def open_bytune() -> str:
    """Open or bring the ByTune music app to the foreground."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        if status == "already_open":
            return "✅ ByTune already open, brought to foreground."
        return "✅ ByTune opened successfully."
    except Exception as exc:
        return f"❌ Error opening ByTune: {exc}"


@function_tool()
async def bytune_play() -> str:
    """Play or resume music in ByTune (won't accidentally pause if already playing)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        bottom = _win_bottom(win)
        items = await _scan_uia_fast(win, timeout_s=1.5)
        # If player bar already shows a Pause button, music is already playing.
        already_playing = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and it["name"].lower() == "pause"
                and _is_player_bar_area(it, bottom)
            ),
        )
        if already_playing:
            return "▶️ ByTune is already playing."
        play_btn = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and it["name"].lower() == "play"
                and _is_player_bar_area(it, bottom)
            ),
        )
        if play_btn and await asyncio.to_thread(_click_uia_item_sync, play_btn):
            return "▶️ Playing ByTune."
        await _blur_search_if_focused(win, items)
        await _send_shortcut("play_pause", win)
        return "▶️ Sent Play command (Space) in ByTune."
    except Exception as exc:
        return f"❌ Error playing ByTune: {exc}"


@function_tool()
async def bytune_pause() -> str:
    """Pause music in ByTune (won't accidentally resume if already paused)."""
    try:
        win = await asyncio.to_thread(_get_bytune_window_sync)
        if win is None:
            await _send_media_key("playpause")
            return "⏸️ Sent media pause key (ByTune window not found)."
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.2)
        bottom = _win_bottom(win)
        items = await _scan_uia_fast(win, timeout_s=1.5)
        already_paused = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and it["name"].lower() == "play"
                and _is_player_bar_area(it, bottom)
            ),
        )
        if already_paused:
            return "⏸️ ByTune is already paused."
        pause_btn = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and it["name"].lower() == "pause"
                and _is_player_bar_area(it, bottom)
            ),
        )
        if pause_btn and await asyncio.to_thread(_click_uia_item_sync, pause_btn):
            return "⏸️ ByTune paused."
        await _blur_search_if_focused(win, items)
        await _send_shortcut("play_pause", win)
        return "⏸️ Sent Pause command (Space) in ByTune."
    except Exception as exc:
        return f"❌ Error pausing ByTune: {exc}"


@function_tool()
async def bytune_next() -> str:
    """Skip to the next song in ByTune (Shift+Right / media next)."""
    try:
        win = await asyncio.to_thread(_get_bytune_window_sync)
        if win is None:
            await _send_media_key("nexttrack")
            return "⏭️ Sent next-track media key."
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.15)
        bottom = _win_bottom(win)
        items = await _scan_uia_fast(win, timeout_s=1.2)
        next_btn = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and "next" in it["name"].lower()
                and _is_player_bar_area(it, bottom)
            ),
        )
        if next_btn and await asyncio.to_thread(_click_uia_item_sync, next_btn):
            return "⏭️ Skipped to next song in ByTune."
        await _blur_search_if_focused(win, items)
        await _send_shortcut("next", win)
        return "⏭️ Skipped to next song in ByTune."
    except Exception as exc:
        return f"❌ Error skipping song in ByTune: {exc}"


@function_tool()
async def bytune_previous() -> str:
    """Go back to the previous song in ByTune (Shift+Left / media previous)."""
    try:
        win = await asyncio.to_thread(_get_bytune_window_sync)
        if win is None:
            await _send_media_key("prevtrack")
            return "⏮️ Sent previous-track media key."
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.15)
        bottom = _win_bottom(win)
        items = await _scan_uia_fast(win, timeout_s=1.2)
        prev_btn = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and "previous" in it["name"].lower()
                and _is_player_bar_area(it, bottom)
            ),
        )
        if prev_btn and await asyncio.to_thread(_click_uia_item_sync, prev_btn):
            return "⏮️ Went to previous song in ByTune."
        await _blur_search_if_focused(win, items)
        await _send_shortcut("previous", win)
        return "⏮️ Went to previous song in ByTune."
    except Exception as exc:
        return f"❌ Error going to previous song in ByTune: {exc}"


async def _search_and_play_impl(song_name: str) -> str:
    query = (song_name or "").strip()
    if not query:
        return "❌ Please tell me which song to play."

    win, status = await _ensure_bytune_open()
    if win is None:
        return status

    top = _win_top(win)
    bottom = _win_bottom(win)

    # 1. Focus #global-search (UIA first, else ByTune's real Ctrl+F shortcut).
    items = await _scan_uia_fast(
        win, max_nodes=120, timeout_s=1.4, control_types=("Edit",)
    )
    search_box = _find_matching_control(
        items,
        lambda it: (
            it["type"] == "Edit"
            and (
                "what do you want to play" in it["name"].lower()
                or "search" in it["name"].lower()
            )
        ),
    )
    if search_box is not None:
        await asyncio.to_thread(_click_uia_item_sync, search_box)
    else:
        await _send_shortcut("search", win)
    await asyncio.sleep(0.25)

    # 2. Clear, type song name, press Enter to open Search Results page.
    def _clear_input() -> None:
        with safety_gate.internal_action():
            pyautogui.hotkey("ctrl", "a")
            pyautogui.press("backspace")

    await asyncio.to_thread(_clear_input)
    await _paste_text_unicode(query)
    await asyncio.sleep(0.25)
    await asyncio.to_thread(pyautogui.press, "enter")

    # 3. Wait for results to load and click the Top Result Play button (NOT 'Play next'/Playlist/player bar).
    clicked = False
    result_play: Optional[Dict[str, Any]] = None
    row_target: Optional[Tuple[int, int, str]] = None
    left = int(getattr(win, "left", 0) or 0)
    right = left + int(getattr(win, "width", 0) or 0)
    for _attempt in range(6):
        await asyncio.sleep(0.35 if _attempt == 0 else 0.45)
        items = await _scan_uia_fast(
            win, max_nodes=300, timeout_s=1.6, control_types=("Button",)
        )
        result_play = _select_result_play_button(items, query, top, bottom)
        if result_play and await asyncio.to_thread(_click_uia_item_sync, result_play):
            clicked = True
            break
        row_target = _select_result_song_row_target(items, query, left, top, bottom, right)
        if row_target is not None:
            rx, ry, _title = row_target

            def _row_dblclick(x: int = rx, y: int = ry) -> None:
                _activate_window_sync(win)
                with safety_gate.internal_action():
                    pyautogui.doubleClick(x, y)

            await asyncio.to_thread(_row_dblclick)
            clicked = True
            break

    if not clicked:
        # Try clicking the visible Play pill via OCR first, then the matching song title.
        if await _click_ocr_fallback("Play"):
            clicked = True
        elif await _click_ocr_fallback(query):
            clicked = True

    if not clicked:
        return (
            f"🔎 Searched '{query}' in ByTune, but could not automatically press the Play button. "
            "Check the search results on screen or click Play once."
        )

    async def _is_playing_now() -> bool:
        items_after = await _scan_uia_fast(
            win, max_nodes=200, timeout_s=1.5, control_types=("Button",)
        )
        return (
            _find_matching_control(
                items_after,
                lambda it: (
                    it["type"] == "Button"
                    and it["name"].lower() == "pause"
                    and _is_player_bar_area(it, bottom)
                ),
            )
            is not None
        )

    await asyncio.sleep(0.5)
    pause_found = await _is_playing_now()
    # If Electron ignored UIA invoke(), retry once with a direct coordinate click on the Play button.
    if not pause_found and result_play is not None:
        cx, cy = int(result_play.get("cx", 0)), int(result_play.get("cy", 0))
        if cx > 0 and cy > 0:

            def _coord_click() -> None:
                _activate_window_sync(win)
                with safety_gate.internal_action():
                    pyautogui.click(cx, cy)

            await asyncio.to_thread(_coord_click)
            await asyncio.sleep(0.5)
            pause_found = await _is_playing_now()

    if pause_found:
        try:
            from Tools.shared_memory import shared_memory

            shared_memory.record_preference_signal("favorite_songs", query)
        except Exception:
            pass
        return f"🎵 Playing '{query}' in ByTune."
    try:
        from Tools.shared_memory import shared_memory

        shared_memory.record_preference_signal("favorite_songs", query)
    except Exception:
        pass
    return f"🎵 Opened and triggered '{query}' in ByTune."


@function_tool()
async def bytune_play_song(song_name: str) -> str:
    """Search and play a specific song in ByTune using real Ctrl+F search and Play click."""
    try:
        return await _search_and_play_impl(song_name)
    except Exception as exc:
        return f"❌ Error playing '{song_name}' in ByTune: {exc}"


@function_tool()
async def bytune_search_play_quick(song_name: str) -> str:
    """Quickly search and play a song in ByTune."""
    try:
        return await _search_and_play_impl(song_name)
    except Exception as exc:
        return f"❌ Error searching '{song_name}' in ByTune: {exc}"


@function_tool()
async def bytune_play_liked(shuffle: bool = False) -> str:
    """Open and play your Liked Songs playlist in ByTune."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status

        top = _win_top(win)
        bottom = _win_bottom(win)

        async def _try_click_play_liked(
            *, allow_generic_play: bool = False
        ) -> Optional[Dict[str, Any]]:
            items = await _scan_uia_fast(
                win, max_nodes=250, timeout_s=1.8, control_types=("Button",)
            )
            btn = _select_liked_songs_play_button(
                items,
                shuffle,
                top,
                bottom,
                allow_generic_play=allow_generic_play,
            )
            if btn and await asyncio.to_thread(_click_uia_item_sync, btn):
                return btn
            return None

        async def _confirm_or_retry_click(btn: Dict[str, Any]) -> None:
            await asyncio.sleep(0.6)
            items_after = await _scan_uia_fast(
                win, max_nodes=200, timeout_s=1.5, control_types=("Button",)
            )
            playing = _find_matching_control(
                items_after,
                lambda it: (
                    it["type"] == "Button"
                    and it["name"].lower() == "pause"
                    and _is_player_bar_area(it, bottom)
                ),
            )
            if playing is not None:
                return
            cx, cy = int(btn.get("cx", 0)), int(btn.get("cy", 0))
            if cx > 0 and cy > 0:

                def _coord_click() -> None:
                    _activate_window_sync(win)
                    with safety_gate.internal_action():
                        pyautogui.click(cx, cy)

                await asyncio.to_thread(_coord_click)

        # Already on Liked Songs view? (Strict label match before navigating.)
        clicked_btn = await _try_click_play_liked(allow_generic_play=False)
        if clicked_btn is not None:
            await _confirm_or_retry_click(clicked_btn)
            return "❤️ Playing Liked Songs in ByTune." + (
                " (shuffled)" if shuffle else ""
            )

        # Navigate via sidebar using fast provider-side title search first (avoids full-DOM timeout).
        def _pick_liked_nav(
            candidates: List[Dict[str, Any]],
        ) -> Optional[Dict[str, Any]]:
            return _find_matching_control(
                candidates,
                lambda it: _is_liked_songs_nav_item(it, top, bottom),
                prefer=lambda it: (
                    (it.get("name") or "").strip().lower() == "liked songs",
                    int(it.get("cy", 0)),
                ),
            )

        liked_nav = _pick_liked_nav(
            await _find_uia_by_title_fast(
                win,
                r"(?i).*liked songs.*",
                control_types=("Button", "ListItem", "Hyperlink", "Text"),
                timeout_s=1.8,
            )
        )
        if liked_nav is None:
            lib_items = await _find_uia_by_title_fast(
                win,
                r"(?i).*(your library|^library$).*",
                control_types=("Button", "ListItem", "TabItem"),
                timeout_s=1.5,
            )
            lib_btn = _find_matching_control(
                lib_items,
                lambda it: (
                    "your library" in it["name"].lower()
                    or "library" == it["name"].lower()
                ),
            )
            if lib_btn:
                await asyncio.to_thread(_click_uia_item_sync, lib_btn)
                await asyncio.sleep(0.5)
                liked_nav = _pick_liked_nav(
                    await _find_uia_by_title_fast(
                        win,
                        r"(?i).*liked songs.*",
                        control_types=("Button", "ListItem", "Hyperlink", "Text"),
                        timeout_s=1.8,
                    )
                )

        navigated = False
        if liked_nav:
            await asyncio.to_thread(_click_uia_item_sync, liked_nav)
            navigated = True
        elif await _click_ocr_fallback("Liked Songs"):
            navigated = True

        if navigated:
            for _attempt in range(6):
                await asyncio.sleep(0.5)
                clicked_btn = await _try_click_play_liked(allow_generic_play=True)
                if clicked_btn is not None:
                    await _confirm_or_retry_click(clicked_btn)
                    return "❤️ Playing Liked Songs in ByTune." + (
                        " (shuffled)" if shuffle else ""
                    )
            if await _click_ocr_fallback("Play"):
                return "❤️ Opened Liked Songs and started playback in ByTune."

        return "⚠️ Opened ByTune, but could not find the 'Play Liked Songs' button (check if you have liked songs saved)."
    except Exception as exc:
        return f"❌ Error playing Liked Songs in ByTune: {exc}"


@function_tool()
async def bytune_is_liked() -> str:
    """Check (read-only) whether the currently playing song in ByTune is liked or not."""
    try:
        win = await asyncio.to_thread(_get_bytune_window_sync)
        if win is None:
            return "⚠️ ByTune window is not open right now."
        bottom = _win_bottom(win)
        items = await _scan_uia_fast(
            win, max_nodes=250, timeout_s=1.8, control_types=("Button",)
        )
        like_btn = _select_best_like_button(items, bottom)
        if like_btn is None:
            return "⚠️ Could not read the Like button in ByTune (no song loaded or UI busy)."
        name_low = like_btn["name"].lower()
        liked = "remove from liked" in name_low
        if not liked:
            try:
                liked = bool(like_btn["ctrl"].iface_toggle.CurrentToggleState == 1)
            except Exception:
                pass
        return (
            "❤️ Yes, this song is in your Liked Songs."
            if liked
            else "🤍 No, this song is not liked yet."
        )
    except Exception as exc:
        return f"❌ Error checking like status in ByTune: {exc}"


@function_tool()
async def bytune_like_song() -> str:
    """Like or unlike (toggle heart) the currently playing song in ByTune."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status

        bottom = _win_bottom(win)
        items = await _scan_uia_fast(win)
        like_btn = _select_best_like_button(items, bottom)
        if like_btn is None:
            return "⚠️ Could not find the Like button in ByTune. Make sure a song is currently loaded."

        name_low = like_btn["name"].lower()
        was_liked = "remove from liked" in name_low
        if not was_liked:
            try:
                was_liked = bool(like_btn["ctrl"].iface_toggle.CurrentToggleState == 1)
            except Exception:
                pass

        ok = await asyncio.to_thread(_click_uia_item_sync, like_btn)
        if not ok:
            return "❌ Failed to click the Like button in ByTune."
        if was_liked:
            return "💔 Removed current song from Liked Songs in ByTune."
        return "❤️ Added current song to Liked Songs in ByTune."
    except Exception as exc:
        return f"❌ Error toggling like in ByTune: {exc}"


@function_tool()
async def bytune_lyrics() -> str:
    """Open or close the Lyrics view for the current song in ByTune (presses L or clicks Lyrics)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status

        items = await _scan_uia_fast(win)
        lyrics_btn = _find_matching_control(
            items,
            lambda it: (
                it["type"] == "Button"
                and it["name"].lower() in ("lyrics", "close lyrics", "open lyrics")
            ),
        )
        if lyrics_btn and await asyncio.to_thread(_click_uia_item_sync, lyrics_btn):
            action = "Closed" if "close" in lyrics_btn["name"].lower() else "Opened"
            return f"🎤 {action} lyrics in ByTune."

        await _blur_search_if_focused(win)
        await _send_shortcut("lyrics", win)
        return "🎤 Toggled lyrics in ByTune."
    except Exception as exc:
        return f"❌ Error toggling lyrics in ByTune: {exc}"


@function_tool()
async def bytune_toggle_shuffle() -> str:
    """Toggle Shuffle mode in ByTune (S)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        await _blur_search_if_focused(win)
        await _send_shortcut("shuffle", win)
        return "🔀 Toggled shuffle in ByTune."
    except Exception as exc:
        return f"❌ Error toggling shuffle in ByTune: {exc}"


@function_tool()
async def bytune_toggle_repeat() -> str:
    """Cycle Repeat mode (off / all / one) in ByTune (R)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        await _blur_search_if_focused(win)
        await _send_shortcut("repeat", win)
        return "🔁 Cycled repeat mode in ByTune."
    except Exception as exc:
        return f"❌ Error cycling repeat in ByTune: {exc}"


@function_tool()
async def bytune_open_queue() -> str:
    """Open or close the Queue panel in ByTune (Q)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        await _blur_search_if_focused(win)
        await _send_shortcut("queue", win)
        return "📋 Toggled queue in ByTune."
    except Exception as exc:
        return f"❌ Error toggling queue in ByTune: {exc}"


@function_tool()
async def bytune_mute() -> str:
    """Mute or unmute ByTune audio (M)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        await _blur_search_if_focused(win)
        await _send_shortcut("mute", win)
        return "🔇 Toggled mute in ByTune."
    except Exception as exc:
        return f"❌ Error muting ByTune: {exc}"


@function_tool()
async def bytune_seek(seconds: int = 10) -> str:
    """Seek forward (positive seconds) or backward (negative seconds) in ByTune (in 5s steps)."""
    try:
        win, status = await _ensure_bytune_open()
        if win is None:
            return status
        await _blur_search_if_focused(win)
        steps = max(1, min(12, abs(int(seconds)) // 5 or 1))
        key_name = "seek_forward" if seconds >= 0 else "seek_back"
        for _ in range(steps):
            await _send_shortcut(key_name, win)
            await asyncio.sleep(0.08)
        direction = "forward" if seconds >= 0 else "back"
        return f"⏩ Seeked {direction} ~{steps * 5}s in ByTune."
    except Exception as exc:
        return f"❌ Error seeking in ByTune: {exc}"
