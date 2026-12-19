"""Windows UI Automation scanner and atomic command executor.

The scanner indexes visible controls in the foreground window as ``#1``,
``#2``, ... and skips every password field. The executor runs one atomic
command line (from ``instant_router.py`` or ``planner.py``) at a time.

In ``background`` mode element commands use UI Automation patterns
(``InvokePattern``, ``ValuePattern``, ``SelectionItemPattern``) so the
user's mouse cursor stays where it is.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from typing import Any, Callable, Optional

try:
    from .config import SCREEN_WIDTH
except ImportError:  # run as a plain script
    from config import SCREEN_WIDTH

INTERACTIVE_TYPES = {
    "Button",
    "Edit",
    "MenuItem",
    "TabItem",
    "Hyperlink",
    "ComboBox",
    "CheckBox",
    "ListItem",
}
MAX_ELEMENTS = 80
MAX_DEPTH = 6

KEY_ALIASES = {
    "control": "ctrl",
    "ctl": "ctrl",
    "escape": "esc",
    "return": "enter",
    "windows": "win",
    "command": "win",
    "cmd": "win",
    "option": "alt",
    "spacebar": "space",
    "del": "delete",
}


@dataclass
class ExecResult:
    ok: bool
    kind: str = "ok"  # ok | say | done | dry-run | error | skipped
    text: str = ""


def _screen_size() -> tuple[int, int]:
    try:
        import pyautogui

        w, h = pyautogui.size()
        return int(w), int(h)
    except Exception:
        pass
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    except Exception:
        return 1920, 1080


def foreground_app_name() -> str:
    """Name (or window title) of the current foreground app."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or ""
    except Exception:
        return ""


def _uia_is_password(wrapper: Any) -> bool:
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
    return False


def _uia_type(wrapper: Any) -> str:
    try:
        ctype = str(
            getattr(getattr(wrapper, "element_info", None), "control_type", "") or ""
        )
        return ctype[:-7] if ctype.endswith("Control") else ctype
    except Exception:
        return ""


def _uia_name(wrapper: Any) -> str:
    try:
        return " ".join(str(wrapper.window_text() or "").split())
    except Exception:
        return ""


def _walk_uia(wrapper: Any, depth: int, max_depth: int, out: list, max_elements: int) -> None:
    if wrapper is None or depth > max_depth or len(out) >= max_elements:
        return
    try:
        if _uia_is_password(wrapper):
            # Password fields are never read, indexed or logged.
            return
        ctype = _uia_type(wrapper)
        if ctype in INTERACTIVE_TYPES:
            name = _uia_name(wrapper)
            if name or ctype == "Edit":
                out.append({"control": wrapper, "name": name or "(unnamed)", "type": ctype})
        children = wrapper.children()
    except Exception:
        children = []
    for child in children:
        if len(out) >= max_elements:
            break
        _walk_uia(child, depth + 1, max_depth, out, max_elements)


def scan_active_window(
    max_elements: int = MAX_ELEMENTS, max_depth: int = MAX_DEPTH
) -> tuple[dict[int, dict[str, Any]], str]:
    """Index interactive controls in the foreground window as ``#N``.

    Uses pywinauto (UIA backend). Password fields are always skipped.
    Returns ``(elements, text)`` where ``text`` is the prompt block.
    """
    elements: dict[int, dict[str, Any]] = {}
    try:
        from pywinauto import Desktop
    except Exception:
        return elements, ""
    try:
        hwnd = 0
        try:
            import ctypes

            hwnd = int(ctypes.windll.user32.GetForegroundWindow())
        except Exception:
            hwnd = 0
        desktop = Desktop(backend="uia")
        win = None
        if hwnd:
            try:
                for candidate in desktop.windows():
                    try:
                        if int(candidate.handle) == hwnd:
                            win = candidate
                            break
                    except Exception:
                        continue
            except Exception:
                win = None
        if win is None:
            try:
                win = desktop.top_window()
            except Exception:
                win = None
        if win is None:
            return elements, ""
        window_title = _uia_name(win)
        found: list[dict[str, Any]] = []
        _walk_uia(win, 0, max_depth, found, max_elements)
        rows: list[str] = []
        for idx, item in enumerate(found[:max_elements], start=1):
            elements[idx] = {
                "control": item["control"],
                "name": item["name"],
                "type": item["type"],
                "enabled": True,
            }
            role = str(item["type"]).lower()
            rows.append(f'#{idx} {role} "{str(item["name"])[:80]}"')
        if not rows:
            header = f'Active Window: "{window_title}"' if window_title else "Active Window:"
            return elements, header
        header = f'Active Window: "{window_title}"' if window_title else "Active Window:"
        return elements, header + "\n" + "\n".join(rows)
    except Exception:
        return {}, ""


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _unquote(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1]
        return (
            s.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    return s


@dataclass
class ParsedCommand:
    verb: str
    raw: str
    element: Optional[int] = None
    text: str = ""
    numbers: tuple[float, ...] = ()
    button: str = "left"
    repeat: int = 1


_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_ELEMENT_RE = re.compile(r"^#(\d{1,6})\b(.*)$", re.S)


def parse_command(line: str) -> Optional[ParsedCommand]:
    """Parse one atomic command line. Returns None for empty or bad lines."""
    raw = " ".join((line or "").strip().split())
    if not raw:
        return None
    raw = re.sub(r"^(?:[-*\u2022>]+\s*|\d+[.)]\s+)", "", raw)
    parts = raw.split(None, 1)
    verb = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""

    # #N element commands: press #N, type #N "text", focus #N
    if verb in ("press", "click", "type", "focus"):
        m = _ELEMENT_RE.match(rest)
        if m:
            element = int(m.group(1))
            tail = m.group(2).strip()
            if verb == "type":
                if not tail:
                    return None
                return ParsedCommand(verb, raw, element=element, text=_unquote(tail))
            if verb == "click":
                return ParsedCommand("press", raw, element=element)
            return ParsedCommand(verb, raw, element=element)

    if verb in ("click", "double", "drag", "scroll", "move"):
        tokens = rest.split()
        nums: list[float] = []
        while tokens and _NUM_RE.match(tokens[0]):
            nums.append(float(tokens.pop(0)))
        if verb in ("click", "double") and len(nums) < 2:
            return None
        if verb == "drag" and len(nums) < 4:
            return None
        if verb == "scroll" and len(nums) < 4:
            return None
        if verb == "move" and len(nums) < 2:
            return None
        button = "left"
        if tokens and tokens[0].lower() in ("left", "right", "middle"):
            button = tokens[0].lower()
        return ParsedCommand(verb, raw, numbers=tuple(nums), button=button)

    if verb == "type":
        return ParsedCommand("type", raw, text=_unquote(rest))

    if verb == "press":
        command = rest.lower()
        repeat = 1
        m = re.search(r"\s+x(\d{1,3})$", command)
        if m:
            repeat = max(1, min(50, int(m.group(1))))
            command = command[: m.start()].strip()
        if not command:
            return None
        keys = [k.strip() for k in re.split(r"[+\s]+", command) if k.strip()]
        keys = [KEY_ALIASES.get(k, k) for k in keys]
        if not keys or len(keys) > 6:
            return None
        return ParsedCommand(
            "press", raw, text="+".join(keys), repeat=repeat
        )

    if verb == "open":
        return ParsedCommand("open", raw, text=_unquote(rest))

    if verb == "wait":
        try:
            ms = max(0, min(10000, int(float(rest.split()[0]))))
        except (ValueError, IndexError):
            return None
        return ParsedCommand("wait", raw, numbers=(ms,))

    if verb in ("say", "done", "note"):
        return ParsedCommand(verb, raw, text=_unquote(rest))

    # Unknown verbs are rejected; prose is not executed.
    return None


class WindowsExecutor:
    """Run parsed commands on Windows and return an ExecResult."""

    def __init__(
        self,
        mode_getter: Callable[[], str],
        screen_width: int = SCREEN_WIDTH,
        safety: Any = None,
    ):
        self.mode_getter = mode_getter
        self.screen_width = screen_width
        self.safety = safety

    # ------------------------------------------------------------------
    @property
    def mode(self) -> str:
        try:
            return str(self.mode_getter() or "background").lower()
        except Exception:
            return "background"

    def _internal(self):
        if self.safety is not None and hasattr(self.safety, "internal_action"):
            return self.safety.internal_action()
        import contextlib

        return contextlib.nullcontext()

    def _aborted(self) -> bool:
        return bool(self.safety is not None and getattr(self.safety, "aborted", False))

    def _to_screen(self, x: float, y: float) -> tuple[int, int]:
        sw, sh = _screen_size()
        scale_x = sw / float(self.screen_width)
        # Commands use the 1280px-wide grid; scale Y by the same factor.
        scale_y = scale_x
        return int(round(x * scale_x)), int(round(y * scale_y))

    # ------------------------------------------------------------------
    def execute_line(
        self, line: str, elements: Optional[dict[int, dict[str, Any]]] = None
    ) -> ExecResult:
        clean = (line or "").strip()
        if not clean:
            return ExecResult(False, "skipped", "empty line")
        cmd = parse_command(clean)
        if cmd is None:
            return ExecResult(False, "error", f"cannot parse: {clean}")
        if self._aborted():
            return ExecResult(False, "skipped", "task aborted")

        if self.mode == "dry-run":
            print(f"[dry-run] {clean}", flush=True)
            if cmd.verb in ("say", "done"):
                return ExecResult(True, cmd.verb, cmd.text)
            return ExecResult(True, "dry-run", f"would run: {clean}")

        if cmd.verb == "say":
            return ExecResult(True, "say", cmd.text)
        if cmd.verb == "done":
            return ExecResult(True, "done", cmd.text or "Done")
        if cmd.verb == "note":
            print(f"[note] {cmd.text}", flush=True)
            return ExecResult(True, "ok", cmd.text)
        if cmd.verb == "wait":
            ms = int(cmd.numbers[0])
            deadline = time.monotonic() + ms / 1000.0
            while time.monotonic() < deadline:
                if self._aborted():
                    return ExecResult(False, "skipped", "task aborted")
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
            return ExecResult(True, "ok", f"waited {ms} ms")

        if cmd.verb in ("press", "type", "focus") and cmd.element is not None:
            return self._run_element(cmd, elements or {})

        try:
            if cmd.verb == "press":
                return self._run_press(cmd)
            if cmd.verb == "type":
                return self._run_type(cmd)
            if cmd.verb == "click":
                return self._run_click(cmd)
            if cmd.verb == "double":
                return self._run_double(cmd)
            if cmd.verb == "move":
                return self._run_move(cmd)
            if cmd.verb == "drag":
                return self._run_drag(cmd)
            if cmd.verb == "scroll":
                return self._run_scroll(cmd)
            if cmd.verb == "open":
                return self._run_open(cmd)
        except Exception as exc:
            return ExecResult(False, "error", f"{cmd.verb} failed: {exc}")
        return ExecResult(False, "error", f"unsupported command: {clean}")

    # ------------------------------------------------------------------
    # Element commands (background friendly)
    # ------------------------------------------------------------------
    def _run_element(self, cmd: ParsedCommand, elements: dict[int, dict[str, Any]]) -> ExecResult:
        entry = elements.get(int(cmd.element or 0))
        if not entry or "control" not in entry:
            return ExecResult(False, "error", f"no element #{cmd.element} in the active window")
        ctrl = entry["control"]
        try:
            enabled_fn = getattr(ctrl, "is_enabled", None)
            if callable(enabled_fn) and enabled_fn() is False:
                return ExecResult(False, "error", f"element #{cmd.element} is disabled")
        except Exception:
            pass
        if cmd.verb == "focus":
            try:
                ctrl.set_focus()
                return ExecResult(True, "ok", f"focused #{cmd.element}")
            except Exception as exc:
                return ExecResult(False, "error", f"focus failed: {exc}")
        if cmd.verb == "type":
            return self._type_into_element(ctrl, cmd, entry)
        return self._invoke_element(ctrl, cmd, entry)

    def _invoke_element(self, ctrl: Any, cmd: ParsedCommand, entry: dict[str, Any]) -> ExecResult:
        ctype = str(entry.get("type", ""))
        # Background: accessibility invoke / select, cursor does not move.
        try:
            if ctype == "TabItem":
                ctrl.select()
            else:
                ctrl.invoke()
            return ExecResult(True, "ok", f"pressed #{cmd.element} ({entry.get('name', '')})")
        except Exception:
            pass
        # Fallback: click the center of the control.
        try:
            rect = ctrl.rectangle()
            cx = int((rect.left + rect.right) / 2)
            cy = int((rect.top + rect.bottom) / 2)
            import pyautogui

            with self._internal():
                pyautogui.click(cx, cy)
            return ExecResult(True, "ok", f"clicked #{cmd.element} at {cx},{cy}")
        except Exception as exc:
            return ExecResult(False, "error", f"press #{cmd.element} failed: {exc}")

    def _type_into_element(self, ctrl: Any, cmd: ParsedCommand, entry: dict[str, Any]) -> ExecResult:
        text = cmd.text
        # Background: set the edit value through UIA, cursor does not move.
        try:
            ctrl.set_focus()
            ctrl.set_edit_text(text)
            return ExecResult(True, "ok", f"typed into #{cmd.element} ({entry.get('name', '')})")
        except Exception:
            pass
        try:
            ctrl.set_focus()
            import pyautogui

            with self._internal():
                pyautogui.hotkey("ctrl", "a")
                pyautogui.write(text, interval=0.01)
            return ExecResult(True, "ok", f"typed into #{cmd.element}")
        except Exception as exc:
            return ExecResult(False, "error", f"type #{cmd.element} failed: {exc}")

    # ------------------------------------------------------------------
    # Keyboard and mouse commands
    # ------------------------------------------------------------------
    def _run_press(self, cmd: ParsedCommand) -> ExecResult:
        keys = [k for k in cmd.text.split("+") if k]
        if not keys:
            return ExecResult(False, "error", "no key given")
        import pyautogui

        with self._internal():
            for _ in range(max(1, cmd.repeat)):
                if len(keys) > 1:
                    pyautogui.hotkey(*keys)
                else:
                    pyautogui.press(keys[0])
        return ExecResult(True, "ok", "pressed " + "+".join(keys))

    def _run_type(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        with self._internal():
            pyautogui.write(cmd.text, interval=0.008)
        return ExecResult(True, "ok", f'typed "{cmd.text[:60]}"')

    def _run_click(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        x, y = self._to_screen(cmd.numbers[0], cmd.numbers[1])
        with self._internal():
            pyautogui.click(x, y, button=cmd.button or "left")
        return ExecResult(True, "ok", f"clicked {x},{y}")

    def _run_double(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        x, y = self._to_screen(cmd.numbers[0], cmd.numbers[1])
        with self._internal():
            pyautogui.doubleClick(x, y)
        return ExecResult(True, "ok", f"double-clicked {x},{y}")

    def _run_move(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        x, y = self._to_screen(cmd.numbers[0], cmd.numbers[1])
        with self._internal():
            pyautogui.moveTo(x, y, duration=0.05)
        return ExecResult(True, "ok", f"moved to {x},{y}")

    def _run_drag(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        x1, y1 = self._to_screen(cmd.numbers[0], cmd.numbers[1])
        x2, y2 = self._to_screen(cmd.numbers[2], cmd.numbers[3])
        with self._internal():
            pyautogui.moveTo(x1, y1)
            pyautogui.dragTo(x2, y2, duration=0.2, button=cmd.button or "left")
        return ExecResult(True, "ok", f"dragged {x1},{y1} -> {x2},{y2}")

    def _run_scroll(self, cmd: ParsedCommand) -> ExecResult:
        import pyautogui

        x, y = self._to_screen(cmd.numbers[0], cmd.numbers[1])
        dx, dy = cmd.numbers[2], cmd.numbers[3]
        # Big values are in pixels (120 px per notch); small values are clicks.
        dy_clicks = int(round(dy / 120.0)) if abs(dy) >= 120 else int(round(dy))
        dx_clicks = int(round(dx / 120.0)) if abs(dx) >= 120 else int(round(dx))
        if dy and dy_clicks == 0:
            dy_clicks = 1 if dy > 0 else -1
        if dx and dx_clicks == 0:
            dx_clicks = 1 if dx > 0 else -1
        with self._internal():
            pyautogui.moveTo(x, y)
            if dy_clicks:
                pyautogui.scroll(dy_clicks)
            if dx_clicks:
                pyautogui.hscroll(dx_clicks)
        return ExecResult(True, "ok", f"scrolled at {x},{y} dy={dy_clicks} dx={dx_clicks}")

    def _run_open(self, cmd: ParsedCommand) -> ExecResult:
        target = cmd.text.strip()
        if not target:
            return ExecResult(False, "error", "open needs an app name or URL")
        low = target.lower()
        if low.startswith(("http://", "https://", "mailto:")):
            webbrowser.open(target)
            return ExecResult(True, "ok", f"opened {target}")
        try:
            if os.name == "nt":
                try:
                    os.startfile(target)  # type: ignore[attr-defined]
                except OSError:
                    subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
            else:
                subprocess.Popen([target])
            return ExecResult(True, "ok", f"opened {target}")
        except Exception as exc:
            return ExecResult(False, "error", f"open {target} failed: {exc}")
