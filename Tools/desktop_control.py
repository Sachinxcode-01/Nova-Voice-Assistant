import asyncio
import pyautogui
import logging
from typing import Any, Dict, Literal, Optional, Tuple
from functools import wraps
from dataclasses import dataclass
from enum import Enum
from livekit.agents import function_tool

try:  # root-level safety gate (works when imported as Tools.desktop_control too)
    from safety_gate import get_mode, is_aborted, safety_gate
except Exception:  # pragma: no cover - standalone fallback
    def get_mode() -> str:
        return "background"

    def is_aborted() -> bool:
        return False

    class _NullSafety:
        is_aborted = False

        def internal_action(self):
            import contextlib

            return contextlib.nullcontext()

    safety_gate = _NullSafety()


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
        """Get current mouse position with caching"""
        cache_key = "mouse_position"
        if cache_key in self._performance_cache:
            return self._performance_cache[cache_key]

        try:
            x, y = await self._async_executor(pyautogui.position)()
            position = MousePosition(x=x, y=y)
            self._performance_cache[cache_key] = position
            return position
        except Exception as e:
            raise DesktopControlError(f"Failed to get mouse position: {str(e)}")

    async def _restore_mouse_position(self, original_pos: MousePosition):
        """Restore mouse position with smooth animation"""
        try:
            await self._async_executor(
                pyautogui.moveTo,
                original_pos.x,
                original_pos.y,
                duration=self.animation_duration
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

INTERACTIVE_TYPES = {"Button", "Edit", "MenuItem", "TabItem", "Hyperlink"}
MAX_UIA_ELEMENTS = 80
MAX_UIA_DEPTH = 6

# Cache of the latest scanned foreground window: {index: {wrapper, name, type}}
_last_uia_elements: Dict[int, Dict[str, Any]] = {}
_last_uia_title: str = ""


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
        name = wrapper.window_text()
        return " ".join(str(name or "").split())
    except Exception:
        return ""


def _walk_uia(
    wrapper: Any,
    depth: int,
    max_depth: int,
    out: list,
    max_elements: int,
) -> None:
    if wrapper is None or depth > max_depth or len(out) >= max_elements:
        return
    try:
        if _uia_is_password(wrapper):
            # Skip the whole password subtree: credentials are never read or logged.
            return
        ctype = _uia_control_type(wrapper)
        if ctype in INTERACTIVE_TYPES:
            name = _uia_name(wrapper)
            if name or ctype == "Edit":
                out.append(
                    {
                        "control": wrapper,
                        "name": name or "(unnamed)",
                        "type": ctype,
                        "password": False,
                    }
                )
        children = wrapper.children()
    except Exception:
        children = []
    for child in children:
        if len(out) >= max_elements:
            break
        _walk_uia(child, depth + 1, max_depth, out, max_elements)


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
        _walk_uia(win, 0, max_depth, found, max_elements)
        rows = []
        for idx, item in enumerate(found[:max_elements], start=1):
            elements[idx] = item
            role = str(item["type"]).lower()
            rows.append(f'#{idx} {role} "{str(item["name"])[:80]}"')
        _last_uia_elements = elements
        if not rows:
            return elements, f'Active Window: "{_last_uia_title}"' if _last_uia_title else ""
        header = f'Active Window: "{_last_uia_title}"' if _last_uia_title else "Active Window:"
        return elements, header + "\n" + "\n".join(rows)
    except Exception:
        _last_uia_elements = {}
        return {}, ""


def _get_element(index: int) -> Tuple[Optional[Dict[str, Any]], str]:
    """Look up #index; scan the foreground window again when the cache is empty."""
    if not _last_uia_elements:
        scan_active_window_elements()
    item = _last_uia_elements.get(int(index))
    if not item:
        scan_active_window_elements()
        item = _last_uia_elements.get(int(index))
    if not item:
        return None, f"❌ Element #{index} not found. Scanned window: {_last_uia_title or 'unknown'}"
    if _uia_is_password(item.get("control")):
        return None, f"⛔ Element #{index} is a password field and cannot be used."
    return item, ""


def _click_control_visually(wrapper: Any) -> None:
    rect = wrapper.rectangle()
    cx = int((rect.left + rect.right) / 2)
    cy = int((rect.top + rect.bottom) / 2)
    with safety_gate.internal_action():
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
    label = f"#{index} {item['type'].lower()} \"{item['name'][:60]}\""
    if mode == "dry-run":
        return f"🧪 Dry-run: would press {label}."
    if mode == "guide":
        return f"🧭 Guide mode: would point to {label}, never clicks."
    try:
        if mode == "drive":
            await asyncio.to_thread(_click_control_visually, ctrl)
            return f"✅ Pressed {label} (drive click)."
        ctype = item.get("type", "")
        try:
            if ctype == "TabItem":
                ctrl.select()
            else:
                ctrl.invoke()
            return f"✅ Pressed {label} (background accessibility)."
        except Exception:
            await asyncio.to_thread(_click_control_visually, ctrl)
            return f"✅ Pressed {label} (visual fallback)."
    except Exception as exc:
        return f"❌ Could not press {label}: {exc}"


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
    label = f"#{index} {item['type'].lower()} \"{item['name'][:60]}\""
    if mode == "dry-run":
        return f"🧪 Dry-run: would type into {label}."
    if mode == "guide":
        return f"🧭 Guide mode: would not type into {label}."

    def _do_background() -> None:
        ctrl.set_focus()
        ctrl.set_edit_text(text)

    def _do_drive() -> None:
        _click_control_visually(ctrl)
        with safety_gate.internal_action():
            pyautogui.hotkey("ctrl", "a")
            pyautogui.write(text, interval=0.01)

    try:
        if mode == "drive":
            await asyncio.to_thread(_do_drive)
            return f"✅ Typed into {label} (drive mode)."
        try:
            await asyncio.to_thread(_do_background)
            return f"✅ Typed into {label} (background accessibility)."
        except Exception:
            await asyncio.to_thread(_do_drive)
            return f"✅ Typed into {label} (visual fallback)."
    except Exception as exc:
        return f"❌ Could not type into {label}: {exc}"
