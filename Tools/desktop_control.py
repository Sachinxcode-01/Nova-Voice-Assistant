import asyncio
import time
import unicodedata
import pyautogui
import logging
from typing import Any, Dict, Literal, Optional, Tuple
from functools import wraps
from dataclasses import dataclass
from enum import Enum
from livekit.agents import function_tool

try:  # root-level safety gate (works when imported as Tools.desktop_control too)
    from safety_gate import emit_pointer_cue, get_mode, is_aborted, safety_gate
except Exception:  # pragma: no cover - standalone fallback
    def get_mode() -> str:
        return "background"

    def is_aborted() -> bool:
        return False

    def emit_pointer_cue(*_args, **_kwargs) -> None:
        return None

    class _NullSafety:
        is_aborted = False

        def internal_action(self):
            import contextlib

            return contextlib.nullcontext()

    safety_gate = _NullSafety()

try:
    from win32_input import map_shot_to_screen, win32_input
except Exception:  # pragma: no cover - standalone fallback
    map_shot_to_screen = None
    win32_input = None


class DesktopAction(Enum):
    SHOW = "show"


@dataclass
class MousePosition:
    x: int
    y: int


@dataclass
class ScreenDimensions:
    width: int
    height: int


class DesktopControlError(Exception):
    """Custom exception for desktop control operations"""
    pass


class DesktopController:
    """
    Advanced Desktop Controller - Show Desktop Only
    """

    def __init__(self):
        self.logger = self._setup_logger()
        self.animation_duration = 0.1
        self._performance_cache = {}

    def _setup_logger(self) -> logging.Logger:
        """Setup advanced logging system"""
        logger = logging.getLogger('DesktopController')
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        return logger

    def _async_executor(self, func, *args, **kwargs):
        """Advanced async wrapper for synchronous operations"""
        @wraps(func)
        async def wrapper():
            try:
                return await asyncio.to_thread(func, *args, **kwargs)
            except Exception as e:
                self.logger.error(f"Async execution failed for {func.__name__}: {e}")
                raise DesktopControlError(f"Operation failed: {str(e)}")
        return wrapper

    async def _get_current_mouse_position(self) -> MousePosition:
        """Get current live mouse position (never cached)."""
        try:
            if win32_input is not None:
                x, y = await asyncio.to_thread(win32_input.get_cursor_pos)
                return MousePosition(x=x, y=y)
            x, y = await self._async_executor(pyautogui.position)()
            return MousePosition(x=x, y=y)
        except Exception as e:
            raise DesktopControlError(f"Failed to get mouse position: {str(e)}")

    async def _restore_mouse_position(self, original_pos: MousePosition):
        """Restore mouse position with smooth animation"""
        try:
            with safety_gate.internal_action():
                if win32_input is not None:
                    await asyncio.to_thread(
                        win32_input.move_mouse,
                        original_pos.x,
                        original_pos.y,
                        smooth=True,
                        duration=self.animation_duration,
                    )
                else:
                    await self._async_executor(
                        pyautogui.moveTo,
                        original_pos.x,
                        original_pos.y,
                        duration=self.animation_duration,
                    )()
            self.logger.debug("Mouse position restored successfully")
        except Exception as e:
            self.logger.warning(f"Failed to restore mouse position: {str(e)}")

    async def _execute_with_position_restoration(self, operation):
        """
        Advanced context manager for mouse position restoration
        """
        original_pos = await self._get_current_mouse_position()

        try:
            result = await operation()
            return result
        except Exception as e:
            self.logger.error(f"Operation failed: {e}")
            raise
        finally:
            await self._restore_mouse_position(original_pos)

    async def _show_desktop_primary_method(self) -> str:
        """Primary method: Windows key + D"""
        try:
            with safety_gate.internal_action():
                await self._async_executor(pyautogui.hotkey, 'win', 'd')()
            self.logger.info("Desktop shown using Windows+D method")
            return "🖥️ डेस्कटॉप दिखाया जा रहा है।"
        except Exception as e:
            self.logger.warning(f"Primary method failed: {e}")
            raise

    async def _show_desktop_secondary_method(self) -> str:
        """Secondary method: Right-click context menu"""
        try:
            with safety_gate.internal_action():
                await self._async_executor(pyautogui.click, button='right')()
                await asyncio.sleep(0.5)
                await self._async_executor(pyautogui.press, 'm')()
            self.logger.info("Desktop shown using context menu method")
            return "🖥️ डेस्कटॉप दिखाया जा रहा है।"
        except Exception as e:
            self.logger.warning(f"Secondary method failed: {e}")
            raise

    async def _show_desktop_tertiary_method(self) -> str:
        """Tertiary method: Alt+Tab and minimize"""
        try:
            with safety_gate.internal_action():
                # Alt+Tab to ensure we're on a window
                await self._async_executor(pyautogui.hotkey, 'alt', 'tab')()
                await asyncio.sleep(0.2)
                # Alt+Space to open window menu
                await self._async_executor(pyautogui.hotkey, 'alt', 'space')()
                await asyncio.sleep(0.2)
                # Press 'n' for minimize
                await self._async_executor(pyautogui.press, 'n')()
            self.logger.info("Desktop shown using minimize method")
            return "🖥️ डेस्कटॉप दिखाया जा रहा है।"
        except Exception as e:
            self.logger.warning(f"Tertiary method failed: {e}")
            raise

    async def show_desktop(self) -> str:
        """Show desktop using multiple fallback strategies"""
        methods = [
            self._show_desktop_primary_method,
            self._show_desktop_secondary_method,
            self._show_desktop_tertiary_method
        ]

        last_exception = None

        for i, method in enumerate(methods, 1):
            if is_aborted():
                return "⛔ Stopped before acting (abort active)."
            try:
                self.logger.info(f"Attempting desktop show method {i}")
                result = await method()
                return result
            except Exception as e:
                last_exception = e
                self.logger.warning(f"Desktop show method {i} failed: {e}")
                continue

        # All methods failed
        error_msg = f"सभी डेस्कटॉप दिखाने के तरीके विफल। अंतिम त्रुटि: {str(last_exception)}"
        self.logger.error(error_msg)
        raise DesktopControlError(error_msg)

    async def desktop_control(
        self,
        action: Literal["show"]
    ) -> str:
        """
        Advanced desktop control - Show Desktop Only

        Args:
            action: "show" desktop

        Returns:
            str: Action confirmation in Hindi
        """
        self.logger.info(f"Desktop control requested: action={action}")
        mode = get_mode()
        if mode == "dry-run":
            return f"🧪 Dry-run: would show the desktop (action={action})."
        if mode == "guide":
            return "🧭 Guide mode: would show the desktop, but guide mode never acts."

        async def operation():
            if action == DesktopAction.SHOW.value:
                return await self.show_desktop()
            else:
                raise DesktopControlError(f"अमान्य एक्शन: {action}. केवल 'show' उपलब्ध है।")

        try:
            return await self._execute_with_position_restoration(operation)

        except DesktopControlError as e:
            return f"❌ {str(e)}"
        except Exception as e:
            error_msg = f"डेस्कटॉप कंट्रोल में अप्रत्याशित त्रुटि: {str(e)}"
            self.logger.error(error_msg)
            return f"❌ {error_msg}"


# Global optimized instance
_desktop_controller = DesktopController()


# Main function with decorator - ONLY SHOW ACTION
@function_tool()
async def desktop_control(action: Literal["show"]) -> str:
    """
    Controls desktop UI elements - Show Desktop Only

    Args:
        action: "show" desktop

    Returns:
        str: Action confirmation
    """
    return await _desktop_controller.desktop_control(action)


# ============================================================================
# Windows UI Automation (#N element indexing) using pywinauto
# ============================================================================

INTERACTIVE_TYPES = {
    "Button",
    "Edit",
    "MenuItem",
    "TabItem",
    "Hyperlink",
    "ComboBox",
    "CheckBox",
    "RadioButton",
    "ListItem",
    "MenuButton",
    "Slider",
}
MAX_UIA_ELEMENTS = 100
MAX_UIA_DEPTH = 6

# Cache of the latest scanned foreground window: {index: {control, name, type, rect, cx, cy, enabled, value}}
_last_uia_elements: Dict[int, Dict[str, Any]] = {}
_last_uia_title: str = ""


def _clean_uia_text(raw: Any, max_len: int = 120) -> str:
    """Drop invisible format chars (e.g. zero-width spaces) and collapse spaces."""
    s = str(raw or "")
    if not s.isprintable():
        s = "".join(
            ch if ch.isprintable() else ("" if unicodedata.category(ch) == "Cf" else " ")
            for ch in s
        )
    return " ".join(s.split())[:max_len]


def _resolve_xy(x: float, y: float, coordinate_space: str = "screen") -> Tuple[int, int]:
    """Convert 'screen' pixels or 'norm1000' (0..1000 grid) into physical screen pixels."""
    space = (coordinate_space or "screen").strip().lower()
    if space == "norm1000":
        if win32_input is not None:
            left, top, width, height = win32_input.virtual_screen_rect()
            if map_shot_to_screen is not None:
                return map_shot_to_screen(x, y, 1000, 1000, left, top, width, height)
            return (
                int(round(left + x * width / 1000.0)),
                int(round(top + y * height / 1000.0)),
            )
        sw, sh = pyautogui.size()
        return int(round(x * sw / 1000.0)), int(round(y * sh / 1000.0))
    return int(round(x)), int(round(y))


def foreground_window_title() -> str:
    """Title of the current foreground window."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value:
            return buf.value.strip()
    except Exception:
        pass
    try:
        import pygetwindow as gw

        win = gw.getActiveWindow()
        return (win.title or "").strip() if win else ""
    except Exception:
        return ""


def _uia_is_password(wrapper: Any) -> bool:
    """True when the control is a password field (never read or log it)."""
    try:
        fn = getattr(wrapper, "is_password", None)
        if callable(fn) and bool(fn()):
            return True
    except Exception:
        pass
    try:
        info = getattr(wrapper, "element_info", None)
        if info is not None and bool(getattr(info, "is_password", False)):
            return True
    except Exception:
        pass
    try:
        ctype = str(getattr(getattr(wrapper, "element_info", None), "control_type", "") or "")
        # Edit controls with password style: check UIA property via .element_info
        if ctype == "Edit":
            raw = getattr(wrapper, "element_info", None)
            legacy = getattr(raw, "legacy_properties", None)
            if isinstance(legacy, dict) and legacy.get("IsPassword"):
                return True
    except Exception:
        pass
    return False


def _uia_control_type(wrapper: Any) -> str:
    try:
        return str(getattr(getattr(wrapper, "element_info", None), "control_type", "") or "")
    except Exception:
        return ""


def _uia_name(wrapper: Any) -> str:
    try:
        return _clean_uia_text(wrapper.window_text())
    except Exception:
        return ""


def _uia_rect(wrapper: Any) -> Optional[Tuple[int, int, int, int]]:
    try:
        r = wrapper.rectangle()
        w, h = int(r.right - r.left), int(r.bottom - r.top)
        if w <= 0 or h <= 0:
            return None
        return (int(r.left), int(r.top), w, h)
    except Exception:
        return None


def _uia_value(wrapper: Any) -> str:
    try:
        iface = getattr(wrapper, "iface_value", None)
        if iface is not None:
            return _clean_uia_text(iface.CurrentValue, max_len=60)
    except Exception:
        pass
    return ""


def _walk_uia(
    wrapper: Any,
    depth: int,
    max_depth: int,
    out: list,
    max_elements: int,
    deadline: Optional[float] = None,
) -> None:
    if (
        wrapper is None
        or depth > max_depth
        or len(out) >= max_elements
        or (deadline is not None and time.monotonic() >= deadline)
    ):
        return
    try:
        if _uia_is_password(wrapper):
            # Skip the whole password subtree: credentials are never read or logged.
            return
        ctype = _uia_control_type(wrapper)
        if ctype in INTERACTIVE_TYPES:
            name = _uia_name(wrapper)
            rect = _uia_rect(wrapper)
            if rect is not None and (name or ctype in ("Edit", "ComboBox", "Slider")):
                lx, ly, rw, rh = rect
                enabled = True
                try:
                    ef = getattr(wrapper, "is_enabled", None)
                    if callable(ef) and ef() is False:
                        enabled = False
                except Exception:
                    pass
                out.append(
                    {
                        "control": wrapper,
                        "name": name or "(unnamed)",
                        "type": ctype,
                        "rect": rect,
                        "cx": lx + rw // 2,
                        "cy": ly + rh // 2,
                        "enabled": enabled,
                        "value": _uia_value(wrapper) if ctype in ("Edit", "ComboBox") else "",
                        "password": False,
                    }
                )
        if deadline is not None and time.monotonic() >= deadline:
            return
        children = wrapper.children()
    except Exception:
        children = []
    for child in children:
        if len(out) >= max_elements or (
            deadline is not None and time.monotonic() >= deadline
        ):
            break
        _walk_uia(child, depth + 1, max_depth, out, max_elements, deadline=deadline)


def _get_foreground_uia_window() -> Optional[Any]:
    try:
        from pywinauto import Desktop
    except Exception:
        return None
    desktop = Desktop(backend="uia")
    hwnd = 0
    try:
        import ctypes

        hwnd = int(ctypes.windll.user32.GetForegroundWindow())
    except Exception:
        hwnd = 0
    if hwnd:
        try:
            for win in desktop.windows():
                try:
                    if int(win.handle) == hwnd:
                        return win
                except Exception:
                    continue
        except Exception:
            pass
    try:
        return desktop.top_window()
    except Exception:
        return None


def scan_active_window_elements(
    max_depth: int = MAX_UIA_DEPTH, max_elements: int = MAX_UIA_ELEMENTS
) -> Tuple[Dict[int, Dict[str, Any]], str]:
    """Scan the foreground window and index interactive controls as #1, #2, ...

    Password fields are skipped. Returns (elements, prompt_text).
    """
    global _last_uia_elements, _last_uia_title
    elements: Dict[int, Dict[str, Any]] = {}
    try:
        win = _get_foreground_uia_window()
        if win is None:
            _last_uia_elements = {}
            return {}, ""
        _last_uia_title = _uia_name(win)
        found: list = []
        _walk_uia(
            win,
            0,
            max_depth,
            found,
            max_elements,
            deadline=time.monotonic() + 3.0,
        )
        rows = []
        for idx, item in enumerate(found[:max_elements], start=1):
            elements[idx] = item
            role = str(item["type"]).lower()
            line = f'#{idx} {role} "{str(item["name"])[:80]}"'
            val = item.get("value") or ""
            if val and val != item.get("name"):
                line += f' = "{val[:40]}"'
            if not item.get("enabled", True):
                line += " (disabled)"
            if "cx" in item and "cy" in item:
                line += f" @{item['cx']},{item['cy']}"
            rows.append(line)
        _last_uia_elements = elements
        if not rows:
            return elements, f'Active Window: "{_last_uia_title}"' if _last_uia_title else ""
        header = f'Active Window: "{_last_uia_title}"' if _last_uia_title else "Active Window:"
        return elements, header + "\n" + "\n".join(rows)
    except Exception:
        _last_uia_elements = {}
        return {}, ""


def _is_stale_element(item: Dict[str, Any]) -> bool:
    """Detect when a cached UIA control changed role, name, or position."""
    ctrl = item.get("control")
    if ctrl is None:
        return True
    try:
        cur_type = _uia_control_type(ctrl)
        cur_name = _uia_name(ctrl) or "(unnamed)"
        if cur_type and cur_type != item.get("type"):
            return True
        if cur_name != item.get("name"):
            return True
        old_rect = item.get("rect")
        cur_rect = _uia_rect(ctrl)
        if old_rect and cur_rect:
            if any(abs(a - b) > 12 for a, b in zip(old_rect, cur_rect)):
                return True
    except Exception:
        return True
    return False


def capture_diff_thumb(
    x: Optional[int] = None,
    y: Optional[int] = None,
    radius: int = 200,
) -> Optional[bytes]:
    """Capture a tiny 64x36 grayscale thumbnail around (x, y) for before/after diff."""
    try:
        import mss
        from PIL import Image

        with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as sct:
            if x is not None and y is not None:
                v = sct.monitors[0]
                left = max(int(v["left"]), int(x) - radius)
                top = max(int(v["top"]), int(y) - radius)
                right = min(int(v["left"]) + int(v["width"]), int(x) + radius)
                bottom = min(int(v["top"]) + int(v["height"]), int(y) + radius)
                if right - left < 8 or bottom - top < 8:
                    mon = sct.monitors[1]
                else:
                    mon = {"left": left, "top": top, "width": right - left, "height": bottom - top}
            else:
                mon = sct.monitors[1]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            return img.resize((64, 36)).convert("L").tobytes()
    except Exception:
        return None


def screen_change_score(before: Optional[bytes], after: Optional[bytes]) -> Optional[float]:
    """Mean absolute grayscale difference (0..255) between two diff thumbnails."""
    if not before or not after or len(before) != len(after):
        return None
    return sum(abs(a - b) for a, b in zip(before, after)) / len(before)


def _format_verify(before: Optional[bytes], after: Optional[bytes], threshold: float = 1.2) -> str:
    score = screen_change_score(before, after)
    if score is None:
        return ""
    if score >= threshold:
        return f" [verified: screen changed, delta={score:.1f}]"
    return f" [warning: no visible change, delta={score:.1f}]"


def _get_element(index: int, *, retry_on_stale: bool = True) -> Tuple[Optional[Dict[str, Any]], str]:
    """Look up #index; re-scan if empty/missing, and safely re-match once if stale."""
    if not _last_uia_elements:
        scan_active_window_elements()
    item = _last_uia_elements.get(int(index))
    if not item:
        scan_active_window_elements()
        item = _last_uia_elements.get(int(index))
    if not item:
        return None, f"Element #{index} not found. Scanned window: {_last_uia_title or 'unknown'}"
    if _is_stale_element(item):
        if retry_on_stale:
            old_sig = (item.get("type"), item.get("name"))
            fresh, _ = scan_active_window_elements()
            matches = [
                el for el in fresh.values()
                if (el.get("type"), el.get("name")) == old_sig
                and el.get("enabled", True)
                and not _uia_is_password(el.get("control"))
            ]
            if len(matches) == 1:
                return matches[0], ""
        return None, f"Stale target: element #{index} changed since scan. Call inspect_active_window() first."
    if _uia_is_password(item.get("control")):
        return None, f"Element #{index} is a password field and cannot be used."
    if not item.get("enabled", True):
        return None, f"Element #{index} is disabled."
    return item, ""


def _click_control_visually(wrapper: Any) -> None:
    rect = wrapper.rectangle()
    cx = int((rect.left + rect.right) / 2)
    cy = int((rect.top + rect.bottom) / 2)
    with safety_gate.internal_action():
        if win32_input is not None:
            win32_input.click(cx, cy, smooth=True, duration=0.06)
        else:
            pyautogui.moveTo(cx, cy, duration=0.05)
            pyautogui.click(cx, cy)


@function_tool()
async def press_element(index: int) -> str:
    """
    Press a numbered control (#N) of the active foreground window found by the
    Windows UI Automation scanner. In background mode it uses accessibility
    (Invoke/Select) without moving the mouse.

    Args:
        index: Element number from the active window list (#1, #2, ...).

    Returns:
        str: Result message.
    """
    mode = get_mode()
    if is_aborted():
        return "⛔ Stopped (abort active)."
    item, err = await asyncio.to_thread(_get_element, index)
    if not item:
        return err
    ctrl = item["control"]
    cx, cy = item.get("cx"), item.get("cy")
    label = f"#{index} {item['type'].lower()} \"{item['name'][:60]}\""
    if mode == "dry-run":
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="dry-run", label=item["name"][:18])
        return f"Dry-run: would press {label}."
    if mode == "guide":
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="guide", label=item["name"][:18])
        return f"Guide mode: would point to {label}, never clicks."
    try:
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="click", label="")
        before = await asyncio.to_thread(capture_diff_thumb, cx, cy)
        if mode == "drive":
            await asyncio.to_thread(_click_control_visually, ctrl)
            await asyncio.sleep(0.12)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Pressed {label} (drive click).{_format_verify(before, after)}"
        ctype = item.get("type", "")
        try:
            if ctype == "TabItem":
                ctrl.select()
            else:
                ctrl.invoke()
            await asyncio.sleep(0.12)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Pressed {label} (background accessibility).{_format_verify(before, after)}"
        except Exception:
            await asyncio.to_thread(_click_control_visually, ctrl)
            await asyncio.sleep(0.12)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Pressed {label} (visual fallback).{_format_verify(before, after)}"
    except Exception as exc:
        return f"Could not press {label}: {exc}"


@function_tool()
async def type_element(index: int, text: str) -> str:
    """
    Focus a numbered control (#N) of the active foreground window and type text.
    In background mode it sets the edit value through Windows UI Automation
    without moving the mouse.

    Args:
        index: Element number from the active window list (#1, #2, ...).
        text: Text to enter.

    Returns:
        str: Result message.
    """
    mode = get_mode()
    if is_aborted():
        return "⛔ Stopped (abort active)."
    item, err = await asyncio.to_thread(_get_element, index)
    if not item:
        return err
    ctrl = item["control"]
    cx, cy = item.get("cx"), item.get("cy")
    label = f"#{index} {item['type'].lower()} \"{item['name'][:60]}\""
    if mode == "dry-run":
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="dry-run", label=item["name"][:18])
        return f"Dry-run: would type into {label}."
    if mode == "guide":
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="guide", label=item["name"][:18])
        return f"Guide mode: would not type into {label}."

    def _do_background() -> None:
        ctrl.set_focus()
        ctrl.set_edit_text(text)

    def _do_drive() -> None:
        _click_control_visually(ctrl)
        with safety_gate.internal_action():
            if win32_input is not None:
                win32_input.press_combo(["ctrl", "a"])
                win32_input.type_text(text, abort_check=is_aborted)
            else:
                pyautogui.hotkey("ctrl", "a")
                pyautogui.write(text, interval=0.01)

    try:
        if cx is not None and cy is not None:
            emit_pointer_cue(cx, cy, kind="click", label="")
        before = await asyncio.to_thread(capture_diff_thumb, cx, cy)
        if mode == "drive":
            await asyncio.to_thread(_do_drive)
            await asyncio.sleep(0.1)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Typed into {label} (drive mode).{_format_verify(before, after, threshold=0.6)}"
        try:
            await asyncio.to_thread(_do_background)
            await asyncio.sleep(0.1)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Typed into {label} (background accessibility).{_format_verify(before, after, threshold=0.6)}"
        except Exception:
            await asyncio.to_thread(_do_drive)
            await asyncio.sleep(0.1)
            after = await asyncio.to_thread(capture_diff_thumb, cx, cy)
            return f"Typed into {label} (visual fallback).{_format_verify(before, after, threshold=0.6)}"
    except Exception as exc:
        return f"Could not type into {label}: {exc}"


# ============================================================================
# Direct Freefall-style mouse, cursor, keyboard & window inspection tools
# ============================================================================


@function_tool()
async def click_at(
    x: float,
    y: float,
    button: Literal["left", "right", "middle"] = "left",
    double_click: bool = False,
    count: int = 1,
    coordinate_space: Literal["screen", "norm1000"] = "screen",
) -> str:
    """
    Click at exact coordinates (physical screen pixels or 0-1000 normalized grid).
    In background mode tries PostMessageW without moving the cursor first.
    """
    mode = get_mode()
    px, py = _resolve_xy(x, y, coordinate_space)
    clicks = 2 if double_click else max(1, min(3, int(count)))
    cue_kind = "right" if button == "right" else ("double" if clicks == 2 else "click")
    if mode == "dry-run":
        emit_pointer_cue(px, py, kind="dry-run", label=f"{button} x{clicks}")
        return f"Dry-run: would {button}-click x{clicks} at ({px},{py})."
    if mode == "guide":
        emit_pointer_cue(px, py, kind="guide", label=f"{button} x{clicks}")
        return f"Guide mode: target is at ({px},{py}), never clicks."
    if is_aborted():
        return "Stopped (abort active)."

    try:
        emit_pointer_cue(px, py, kind=cue_kind, label="")
        before = await asyncio.to_thread(capture_diff_thumb, px, py)
        if mode == "background" and win32_input is not None:
            posted = await asyncio.to_thread(
                win32_input.post_click_background, px, py, button=button, count=clicks
            )
            if posted:
                await asyncio.sleep(0.12)
                after = await asyncio.to_thread(capture_diff_thumb, px, py)
                return f"Background-clicked ({button} x{clicks}) at ({px},{py}) without moving cursor.{_format_verify(before, after)}"
        with safety_gate.internal_action():
            if win32_input is not None:
                await asyncio.to_thread(
                    win32_input.click, px, py, button=button, count=clicks, smooth=True, duration=0.08
                )
            else:
                pyautogui.moveTo(px, py, duration=0.08)
                pyautogui.click(px, py, button=button, clicks=clicks)
        await asyncio.sleep(0.12)
        after = await asyncio.to_thread(capture_diff_thumb, px, py)
        return f"Clicked ({button} x{clicks}) at ({px},{py}).{_format_verify(before, after)}"
    except Exception as exc:
        return f"Click failed at ({px},{py}): {exc}"


@function_tool()
async def move_cursor(
    x: float,
    y: float,
    smooth: bool = True,
    coordinate_space: Literal["screen", "norm1000"] = "screen",
) -> str:
    """Move the mouse cursor to (x, y) in screen pixels or 0-1000 normalized grid."""
    mode = get_mode()
    px, py = _resolve_xy(x, y, coordinate_space)
    if mode == "dry-run":
        emit_pointer_cue(px, py, kind="dry-run", label="move")
        return f"Dry-run: would move cursor to ({px},{py})."
    if is_aborted():
        return "Stopped (abort active)."
    try:
        emit_pointer_cue(px, py, kind="move", label="")
        with safety_gate.internal_action():
            if win32_input is not None:
                await asyncio.to_thread(
                    win32_input.move_mouse, px, py, smooth=smooth, duration=0.14 if smooth else 0.0
                )
            else:
                pyautogui.moveTo(px, py, duration=0.14 if smooth else 0.0)
        return f"Cursor moved to ({px},{py})."
    except Exception as exc:
        return f"Cursor move failed: {exc}"


@function_tool()
async def drag_mouse(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    button: Literal["left", "right", "middle"] = "left",
    coordinate_space: Literal["screen", "norm1000"] = "screen",
) -> str:
    """Drag from (x1, y1) to (x2, y2). Releases safely back to start if aborted."""
    mode = get_mode()
    sx, sy = _resolve_xy(x1, y1, coordinate_space)
    ex, ey = _resolve_xy(x2, y2, coordinate_space)
    if mode == "dry-run":
        emit_pointer_cue(sx, sy, kind="dry-run", label="drag start")
        return f"Dry-run: would drag ({sx},{sy}) -> ({ex},{ey})."
    if mode == "guide":
        emit_pointer_cue(sx, sy, kind="guide", label="drag start")
        return f"Guide mode: would drag ({sx},{sy}) -> ({ex},{ey}), never acts."
    if is_aborted():
        return "Stopped (abort active)."
    try:
        emit_pointer_cue(sx, sy, kind="drag", label="")
        before = await asyncio.to_thread(capture_diff_thumb, (sx + ex) // 2, (sy + ey) // 2, 320)
        with safety_gate.internal_action():
            if win32_input is not None:
                await asyncio.to_thread(
                    win32_input.drag, sx, sy, ex, ey, button=button, abort_check=is_aborted
                )
            else:
                pyautogui.moveTo(sx, sy)
                pyautogui.dragTo(ex, ey, duration=0.2, button=button)
        emit_pointer_cue(ex, ey, kind="drag", label="drop", duration=0.55)
        await asyncio.sleep(0.1)
        after = await asyncio.to_thread(capture_diff_thumb, (sx + ex) // 2, (sy + ey) // 2, 320)
        return f"Dragged ({sx},{sy}) -> ({ex},{ey}).{_format_verify(before, after)}"
    except Exception as exc:
        return f"Drag failed: {exc}"


@function_tool()
async def type_text(
    text: str,
    clear_first: bool = False,
    press_enter: bool = False,
) -> str:
    """
    Type full Unicode text into the focused control using paced Win32 SendInput
    (supports English, Hindi, symbols, emoji, newlines, and tabs; max 1000 chars).
    """
    mode = get_mode()
    if mode == "dry-run":
        return f"Dry-run: would type {len(text or '')} chars."
    if mode == "guide":
        return "Guide mode: never types."
    if is_aborted():
        return "Stopped (abort active)."
    if not text:
        return "Nothing to type (empty text)."
    try:
        with safety_gate.internal_action():
            if win32_input is not None:
                if clear_first:
                    await asyncio.to_thread(win32_input.press_combo, ["ctrl", "a"])
                typed = await asyncio.to_thread(
                    win32_input.type_text, text, abort_check=is_aborted
                )
                if press_enter and not is_aborted():
                    await asyncio.to_thread(win32_input.press_combo, ["enter"])
                return f"Typed {typed} characters{' and pressed Enter' if press_enter else ''}."
            if clear_first:
                await asyncio.to_thread(pyautogui.hotkey, "ctrl", "a")
            await asyncio.to_thread(pyautogui.write, text, interval=0.015)
            if press_enter:
                await asyncio.to_thread(pyautogui.press, "enter")
        return f"Typed {len(text)} characters."
    except Exception as exc:
        return f"Type failed: {exc}"


@function_tool()
async def inspect_active_window(max_elements: int = MAX_UIA_ELEMENTS) -> str:
    """
    Scan the active window's UI Automation tree and return numbered controls
    (#1, #2, ...) with roles, labels, values, enabled state, and @x,y centers.
    Password fields are always skipped.
    """
    try:
        _, text = await asyncio.wait_for(
            asyncio.to_thread(scan_active_window_elements, MAX_UIA_DEPTH, max_elements),
            timeout=4.0,
        )
    except asyncio.TimeoutError:
        return "Window inspection timed out (UI tree unresponsive, e.g. fullscreen video). Use press_key or analyze_screen instead."
    return text or "No accessible elements found in the active window."


@function_tool()
async def get_cursor_and_displays() -> str:
    """Return current DPI-aware cursor position, foreground window, and monitor rects."""
    try:
        if win32_input is not None:
            cx, cy = win32_input.get_cursor_pos()
            fg = win32_input.foreground_window_info()
            displays = win32_input.list_displays()
            disp_lines = [
                f"  Display {d.display_id}{' (primary)' if d.is_primary else ''}: "
                f"{d.width}x{d.height} at ({d.left},{d.top})"
                for d in displays
            ]
            return (
                f"Cursor: ({cx},{cy})\n"
                f"Active Window: \"{fg['title']}\" (pid={fg['pid']})\n"
                f"Displays:\n" + "\n".join(disp_lines)
            )
        cx, cy = pyautogui.position()
        sw, sh = pyautogui.size()
        return f"Cursor: ({cx},{cy})\nActive Window: \"{foreground_window_title()}\"\nDisplay: {sw}x{sh}"
    except Exception as exc:
        return f"Could not inspect cursor/displays: {exc}"
