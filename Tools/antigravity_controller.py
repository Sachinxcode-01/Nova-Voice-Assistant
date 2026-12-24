"""Full end-to-end voice controller for Antigravity IDE, Antigravity App, and `agy` CLI.

Uses only documented, sanctioned interfaces:
- Official `antigravity-ide.cmd` / `Antigravity IDE.exe` CLI flags (open, goto, diff,
  merge, add/remove folder, profile, extensions).
- Process-verified Antigravity window activation + standard IDE shortcuts and
  Command Palette execution (via `win32_input.safe_pyautogui` / `pygetwindow`).
- Official `agy` CLI (`--print`, interactive launch, `models`, `agents`, `mcp`,
  `plugin`, `remote-control`, `changelog`).
- Documented `ConversationService` Connect HTTP+JSON API *only* when
  `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` are explicitly configured
  in the environment (never probes undocumented local ports).

Respects `safety_gate` (`dry-run`, `guide`, `background`, `drive`, abort kill-switch,
and `require_confirmation` for destructive/terminal actions).
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pygetwindow as gw
import pyperclip
from livekit.agents import function_tool

from Tools.nova_store import log_action

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

try:
    from safety_gate import get_mode, is_aborted, require_confirmation, safety_gate
except Exception:
    import contextlib

    class _NullSafety:
        def internal_action(self):
            return contextlib.nullcontext()

    safety_gate = _NullSafety()

    def is_aborted() -> bool:
        return False

    def get_mode() -> str:
        return "background"

    async def require_confirmation(
        tool_name: str, summary: str, timeout: Optional[float] = None
    ) -> bool:
        return False


ANTIGRAVITY_PROCESS_NAMES = frozenset({"antigravity ide.exe", "antigravity.exe"})
_NO_WINDOW_FLAG = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NEW_CONSOLE_FLAG = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

# Standard IDE keyboard chords (each entry is a sequence of hotkey tuples).
# shortcut: sidebar agent chat defaults to ctrl+l/ctrl+shift+l; users with custom
# keybindings can always invoke any command via `antigravity_command_palette`.
IDE_ACTIONS: Dict[str, Tuple[Tuple[str, ...], ...]] = {
    # AI modalities
    "inline_command": (("ctrl", "i"),),
    "agent_chat": (("ctrl", "l"),),
    "new_chat": (("ctrl", "shift", "l"),),
    "accept_tab": (("tab",),),
    "accept_word": (("ctrl", "right"),),
    "cancel_ai": (("esc",),),
    "command_palette": (("ctrl", "shift", "p"),),
    # Navigation & files
    "quick_open": (("ctrl", "p"),),
    "new_file": (("ctrl", "n"),),
    "save": (("ctrl", "s"),),
    "save_all": (("ctrl", "shift", "s"),),
    "close_tab": (("ctrl", "w"),),
    "reopen_tab": (("ctrl", "shift", "t"),),
    "next_tab": (("ctrl", "tab"),),
    "prev_tab": (("ctrl", "shift", "tab"),),
    "go_to_line": (("ctrl", "g"),),
    "go_to_symbol": (("ctrl", "shift", "o"),),
    "go_to_definition": (("f12",),),
    "peek_definition": (("alt", "f12"),),
    "go_back": (("alt", "left"),),
    "go_forward": (("alt", "right"),),
    "find": (("ctrl", "f"),),
    "replace": (("ctrl", "h"),),
    "search_project": (("ctrl", "shift", "f"),),
    "replace_in_project": (("ctrl", "shift", "h"),),
    # Panels & layout
    "toggle_sidebar": (("ctrl", "b"),),
    "toggle_terminal": (("ctrl", "`"),),
    "new_terminal": (("ctrl", "shift", "`"),),
    "explorer": (("ctrl", "shift", "e"),),
    "source_control": (("ctrl", "shift", "g"),),
    "debug_panel": (("ctrl", "shift", "d"),),
    "extensions": (("ctrl", "shift", "x"),),
    "problems": (("ctrl", "shift", "m"),),
    "output_panel": (("ctrl", "shift", "u"),),
    "split_editor": (("ctrl", "\\"),),
    "zen_mode": (("ctrl", "k"), ("z",)),
    "zoom_in": (("ctrl", "="),),
    "zoom_out": (("ctrl", "-"),),
    "zoom_reset": (("ctrl", "0"),),
    "word_wrap": (("alt", "z"),),
    "settings": (("ctrl", ","),),
    "keybindings": (("ctrl", "k"), ("ctrl", "s")),
    "open_recent": (("ctrl", "r"),),
    # Editing & code intelligence
    "undo": (("ctrl", "z"),),
    "redo": (("ctrl", "y"),),
    "cut": (("ctrl", "x"),),
    "copy": (("ctrl", "c"),),
    "paste": (("ctrl", "v"),),
    "select_all": (("ctrl", "a"),),
    "comment_line": (("ctrl", "/"),),
    "comment_block": (("shift", "alt", "a"),),
    "format_document": (("shift", "alt", "f"),),
    "rename_symbol": (("f2",),),
    "quick_fix": (("ctrl", "."),),
    "intellisense": (("ctrl", "space"),),
    "fold": (("ctrl", "shift", "["),),
    "unfold": (("ctrl", "shift", "]"),),
    "duplicate_line": (("shift", "alt", "down"),),
    "move_line_up": (("alt", "up"),),
    "move_line_down": (("alt", "down"),),
    # Run & debug
    "run_no_debug": (("ctrl", "f5"),),
    "start_debug": (("f5",),),
    "stop_debug": (("shift", "f5"),),
    "restart_debug": (("ctrl", "shift", "f5"),),
    "toggle_breakpoint": (("f9",),),
    "step_over": (("f10",),),
    "step_into": (("f11",),),
    "step_out": (("shift", "f11"),),
}

IDE_ACTION_ALIASES: Dict[str, str] = {
    "chat": "agent_chat",
    "open_chat": "agent_chat",
    "sidebar_chat": "agent_chat",
    "agent": "agent_chat",
    "ai_chat": "agent_chat",
    "new_conversation": "new_chat",
    "inline": "inline_command",
    "inline_edit": "inline_command",
    "accept": "accept_tab",
    "accept_suggestion": "accept_tab",
    "cancel": "cancel_ai",
    "escape": "cancel_ai",
    "palette": "command_palette",
    "commands": "command_palette",
    "open_file": "quick_open",
    "save_file": "save",
    "save_all_files": "save_all",
    "previous_tab": "prev_tab",
    "search": "search_project",
    "find_in_files": "search_project",
    "sidebar": "toggle_sidebar",
    "terminal": "toggle_terminal",
    "open_terminal": "toggle_terminal",
    "files": "explorer",
    "git": "source_control",
    "scm": "source_control",
    "debug": "debug_panel",
    "output": "output_panel",
    "format": "format_document",
    "format_code": "format_document",
    "comment": "comment_line",
    "rename": "rename_symbol",
    "autocomplete": "intellisense",
    "run": "run_no_debug",
    "run_file": "run_no_debug",
    "stop": "stop_debug",
    "restart": "restart_debug",
    "breakpoint": "toggle_breakpoint",
    "zen": "zen_mode",
    "wrap": "word_wrap",
    "recent": "open_recent",
}

_CLI_ALLOWED_MANAGE_ACTIONS = {
    "models": (("models",), False, False),
    "agents": (("agents",), False, False),
    "mcp_list": (("mcp", "list"), False, False),
    "plugin_list": (("plugin", "list"), False, False),
    "remote_status": (("remote-control", "status"), False, False),
    "changelog": (("changelog",), False, False),
    "plugin_install": (("plugin", "install"), True, False),
    "plugin_uninstall": (("plugin", "uninstall"), True, True),
    "plugin_enable": (("plugin", "enable"), True, False),
    "plugin_disable": (("plugin", "disable"), True, False),
    "mcp_enable": (("mcp", "enable"), True, False),
    "mcp_disable": (("mcp", "disable"), True, False),
    "mcp_remove": (("mcp", "remove"), True, True),
    "remote_start": (("remote-control", "start"), False, False),
    "remote_stop": (("remote-control", "stop"), False, True),
    "update": (("update",), False, True),
}

_VALID_CLI_MODES = frozenset({"accept-edits", "auto", "plan"})
_VALID_CLI_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
_CONVERSATION_METHODS = frozenset(
    {
        "CreateConversation",
        "ListConversations",
        "GetConversation",
        "UpdateConversation",
        "DeleteConversation",
    }
)


# ─────────────────────────────────────────────────────────────────────────────
# Discovery & Process-Verified Window Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _env_join(var: str, *parts: str) -> str:
    base = os.environ.get(var, "").strip()
    return os.path.join(base, *parts) if base else ""


def find_antigravity_paths() -> Dict[str, Optional[str]]:
    """Discover installed Antigravity IDE, App, IDE CLI, and `agy` CLI executables."""
    ide_exe_candidates = (
        os.getenv("ANTIGRAVITY_IDE_PATH", "").strip(),
        _env_join("LOCALAPPDATA", "Programs", "Antigravity IDE", "Antigravity IDE.exe"),
        _env_join("ProgramFiles", "Antigravity IDE", "Antigravity IDE.exe"),
    )
    ide_cli_candidates = (
        shutil.which("antigravity-ide") or "",
        shutil.which("antigravity-ide.cmd") or "",
        _env_join(
            "LOCALAPPDATA", "Programs", "Antigravity IDE", "bin", "antigravity-ide.cmd"
        ),
        _env_join("ProgramFiles", "Antigravity IDE", "bin", "antigravity-ide.cmd"),
    )
    app_exe_candidates = (
        os.getenv("ANTIGRAVITY_APP_PATH", "").strip(),
        _env_join("LOCALAPPDATA", "Programs", "Antigravity", "Antigravity.exe"),
        _env_join("ProgramFiles", "Antigravity", "Antigravity.exe"),
    )
    agy_candidates = (
        os.getenv("AGY_CLI_PATH", "").strip(),
        shutil.which("agy") or "",
        shutil.which("agy.exe") or "",
        _env_join("LOCALAPPDATA", "agy", "bin", "agy.exe"),
    )

    def _first_file(paths: Tuple[str, ...]) -> Optional[str]:
        for path in paths:
            if path and os.path.isfile(path):
                return path
        return None

    return {
        "ide_exe": _first_file(ide_exe_candidates),
        "ide_cli": _first_file(ide_cli_candidates),
        "app_exe": _first_file(app_exe_candidates),
        "agy_cli": _first_file(agy_candidates),
    }


def _window_process_name(hwnd: Any) -> str:
    """Return lowercased process image name owning `hwnd`, or empty string."""
    if not hwnd or os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        import psutil

        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        if pid.value <= 0:
            return ""
        return (psutil.Process(pid.value).name() or "").lower()
    except Exception:
        return ""


def _is_antigravity_process(hwnd: Any) -> bool:
    return _window_process_name(hwnd) in ANTIGRAVITY_PROCESS_NAMES


def _find_antigravity_windows() -> List[Any]:
    """Return all titled windows owned by a real Antigravity IDE or App process."""
    try:
        windows = gw.getAllWindows()
    except Exception:
        return []
    matches: List[Any] = []
    for win in windows:
        title = (getattr(win, "title", "") or "").strip()
        hwnd = getattr(win, "_hWnd", None)
        if title and hwnd and _is_antigravity_process(hwnd):
            matches.append(win)
    # Prefer IDE window when both IDE and App are open.
    matches.sort(
        key=lambda w: (
            0 if "antigravity ide" in (getattr(w, "title", "") or "").lower() else 1,
            getattr(w, "isMinimized", False),
        )
    )
    return matches


def _activate_antigravity_sync(wait_s: float = 0.25) -> Tuple[bool, str]:
    """Bring the verified Antigravity window to the foreground."""
    windows = _find_antigravity_windows()
    if not windows:
        return False, ""
    win = windows[0]
    try:
        with safety_gate.internal_action():
            if getattr(win, "isMinimized", False):
                win.restore()
            win.activate()
        if wait_s > 0:
            import time

            time.sleep(wait_s)
        return True, (getattr(win, "title", "") or "").strip()
    except Exception:
        return False, ""


def _send_chord_sequence(chords: Tuple[Tuple[str, ...], ...]) -> None:
    """Send one or more keyboard chords using Nova's safe_pyautogui hook."""
    with safety_gate.internal_action():
        for idx, chord in enumerate(chords):
            if is_aborted():
                return
            if len(chord) == 1:
                pyautogui.press(chord[0])
            else:
                pyautogui.hotkey(*chord)
            if idx + 1 < len(chords):
                import time

                time.sleep(0.12)


def _paste_text_sync(text: str, clear_first: bool = False, press_enter: bool = False) -> None:
    """Paste Unicode text via clipboard, restoring the previous clipboard value."""
    import time

    try:
        previous = pyperclip.paste()
    except Exception:
        previous = None
    try:
        pyperclip.copy(text)
        time.sleep(0.08)
        with safety_gate.internal_action():
            if clear_first:
                pyautogui.hotkey("ctrl", "a")
                time.sleep(0.06)
            pyautogui.hotkey("ctrl", "v")
            if press_enter:
                time.sleep(0.12)
                pyautogui.press("enter")
    finally:
        if previous is not None:
            time.sleep(0.1)
            try:
                pyperclip.copy(previous)
            except Exception:
                pass


def _run_subprocess_sync(
    cmd: List[str], timeout: float = 30.0, cwd: Optional[str] = None
) -> Tuple[bool, int, str]:
    """Run a CLI command without shell=True and capture combined output."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            shell=False,
            creationflags=_NO_WINDOW_FLAG if os.name == "nt" else 0,
        )
        out = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
        return proc.returncode == 0, proc.returncode, out
    except subprocess.TimeoutExpired:
        return False, -1, f"Timed out after {int(timeout)}s."
    except Exception as exc:
        return False, -1, str(exc)


def _spawn_detached(cmd: List[str], new_console: bool = False) -> None:
    flags = _NEW_CONSOLE_FLAG if (os.name == "nt" and new_console) else 0
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        close_fds=True,
        creationflags=flags,
    )


def _is_safe_token(value: str) -> bool:
    """Reject empty values or option-like strings (`-foo`) to avoid CLI flag injection."""
    clean = (value or "").strip()
    return bool(clean) and not clean.startswith("-") and "\x00" not in clean


def _truncate(text: str, limit: int = 2400) -> str:
    clean = (text or "").strip()
    return clean if len(clean) <= limit else clean[: limit - 20].rstrip() + "\n...(truncated)"


def _check_gui_gate(action_desc: str, guide_hint: str = "") -> Optional[str]:
    """Return a block message when abort/dry-run/guide stops a GUI action, else None."""
    if is_aborted():
        return "Stopped (abort active)."
    mode = get_mode()
    if mode == "dry-run":
        return f"Dry-run: would {action_desc}."
    if mode == "guide":
        return guide_hint or f"Guide mode: please {action_desc} manually."
    return None


def _resolve_ide_action(action: str) -> Optional[Tuple[str, Tuple[Tuple[str, ...], ...]]]:
    key = "_".join((action or "").strip().lower().replace("-", " ").split())
    if not key:
        return None
    canonical = IDE_ACTION_ALIASES.get(key, key)
    chords = IDE_ACTIONS.get(canonical)
    return (canonical, chords) if chords else None


def _format_chords(chords: Tuple[Tuple[str, ...], ...]) -> str:
    return " then ".join("+".join(k.upper() for k in c) for c in chords)


def _conversation_env() -> Tuple[str, str, str]:
    addr = os.getenv("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.getenv("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    conv_id = os.getenv("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    return addr, token, conv_id


def _call_conversation_service_sync(
    method: str, payload: Dict[str, Any], timeout: float = 15.0
) -> Tuple[bool, str]:
    """Call documented local Connect HTTP+JSON ConversationService when env vars exist."""
    if method not in _CONVERSATION_METHODS:
        return False, f"Unsupported ConversationService method: {method}"
    addr, token, _ = _conversation_env()
    if not addr or not token:
        return (
            False,
            "ConversationService is unavailable because ANTIGRAVITY_LS_ADDRESS and "
            "ANTIGRAVITY_CSRF_TOKEN are not set in this environment. Use "
            "`antigravity_cli_run` or the Antigravity UI instead.",
        )
    if "://" in addr:
        return False, "ANTIGRAVITY_LS_ADDRESS must be host:port without a URL scheme."
    url = f"http://{addr}/product.v1.ConversationService/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": token,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, raw or "{}"
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        return False, f"HTTP {exc.code}: {_truncate(detail, 500)}"
    except Exception as exc:
        return False, str(exc)


def _pick_ide_launcher(paths: Dict[str, Optional[str]], variant: str = "auto") -> Optional[str]:
    v = (variant or "auto").strip().lower()
    if v == "app":
        return paths["app_exe"] or paths["ide_exe"] or paths["ide_cli"]
    if v == "ide":
        return paths["ide_cli"] or paths["ide_exe"]
    return paths["ide_cli"] or paths["ide_exe"] or paths["app_exe"]


# ─────────────────────────────────────────────────────────────────────────────
# Registered Function Tools (End-to-End Antigravity Voice Control)
# ─────────────────────────────────────────────────────────────────────────────


@function_tool()
async def antigravity_status() -> str:
    """Check Antigravity IDE, App, `agy` CLI installation, open windows, and Conversations API status."""
    paths = await asyncio.to_thread(find_antigravity_paths)
    windows = await asyncio.to_thread(_find_antigravity_windows)
    addr, token, conv_id = _conversation_env()
    conv_ready = bool(addr and token)

    parts = [
        f"IDE CLI: {'yes' if paths['ide_cli'] else 'no'}",
        f"IDE app: {'yes' if paths['ide_exe'] else 'no'}",
        f"Desktop app: {'yes' if paths['app_exe'] else 'no'}",
        f"agy CLI: {'yes' if paths['agy_cli'] else 'no'}",
        f"Open windows: {len(windows)}",
        f"Conversations API env: {'ready' if conv_ready else 'not set'}",
    ]
    if windows:
        titles = [
            (getattr(w, "title", "") or "").strip() for w in windows[:3]
        ]
        parts.append("Window titles: " + " | ".join(t for t in titles if t))
    if conv_id:
        parts.append(f"Current conversation ID: {conv_id}")
    out = "Antigravity status — " + "; ".join(parts) + "."
    log_action("antigravity", "status", {}, out)
    return out


@function_tool()
async def antigravity_open(
    target_path: str = "",
    new_window: bool = False,
    reuse_window: bool = False,
    add_folder: bool = False,
    profile: str = "",
    app_variant: str = "auto",
) -> str:
    """Open or focus Antigravity IDE / App, optionally opening or adding a folder/workspace or profile."""
    target = (target_path or "").strip()
    desc = f"open Antigravity{' with ' + target if target else ''}"
    blocked = _check_gui_gate(desc, f"Guide mode: launch Antigravity manually{' for ' + target if target else ''}.")
    if blocked:
        return blocked

    # If no path or flags requested and a window is already open, just focus it.
    if not target and not new_window and not profile and not add_folder and app_variant == "auto":
        focused, title = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
        if focused:
            msg = f"Focused Antigravity: {title or 'active window'}."
            log_action("antigravity", "open_focus", {}, msg)
            return msg

    paths = await asyncio.to_thread(find_antigravity_paths)
    launcher = _pick_ide_launcher(paths, app_variant)
    if not launcher:
        return "Antigravity IDE / App executable was not found on this PC."

    cmd: List[str] = [launcher]
    is_cli_like = launcher == paths["ide_cli"] or launcher == paths["ide_exe"]
    if is_cli_like:
        if new_window:
            cmd.append("-n")
        elif reuse_window:
            cmd.append("-r")
        if profile:
            if not _is_safe_token(profile):
                return "Invalid profile name."
            cmd.extend(["--profile", profile.strip()])
        if add_folder and target:
            resolved = str(Path(target).expanduser())
            if not os.path.exists(resolved):
                return f"Folder not found: {target}"
            cmd.extend(["-a", resolved])
        elif target:
            resolved = str(Path(target).expanduser())
            if not os.path.exists(resolved):
                return f"Path not found: {target}"
            cmd.append(resolved)
    elif target:
        resolved = str(Path(target).expanduser())
        if not os.path.exists(resolved):
            return f"Path not found: {target}"
        cmd.append(resolved)

    try:
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, cmd, False)
        msg = f"Opened Antigravity{' with ' + target if target else ''}."
        log_action("antigravity", "open", {"target": target, "variant": app_variant}, msg)
        return msg
    except Exception as exc:
        return f"Failed to launch Antigravity: {exc}"


@function_tool()
async def antigravity_open_file(
    file_path: str,
    line: int = 0,
    column: int = 0,
    new_window: bool = False,
    reuse_window: bool = False,
) -> str:
    """Open a file in Antigravity IDE at an optional line and column using `--goto`."""
    raw = (file_path or "").strip()
    if not raw:
        return "Please provide a file path."
    blocked = _check_gui_gate(f"open {raw} in Antigravity IDE")
    if blocked:
        return blocked
    resolved = str(Path(raw).expanduser())
    if not os.path.isfile(resolved):
        return f"File not found: {raw}"

    paths = await asyncio.to_thread(find_antigravity_paths)
    launcher = _pick_ide_launcher(paths, "ide")
    if not launcher:
        return "Antigravity IDE executable was not found."

    goto_arg = resolved
    if line and line > 0:
        goto_arg = f"{resolved}:{int(line)}"
        if column and column > 0:
            goto_arg = f"{goto_arg}:{int(column)}"

    cmd = [launcher]
    if new_window:
        cmd.append("-n")
    elif reuse_window:
        cmd.append("-r")
    cmd.extend(["-g", goto_arg])
    try:
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, cmd, False)
        msg = f"Opened {Path(resolved).name}" + (f" at line {line}" if line > 0 else "") + " in Antigravity IDE."
        log_action("antigravity", "open_file", {"file": resolved, "line": line}, msg)
        return msg
    except Exception as exc:
        return f"Failed to open file in Antigravity IDE: {exc}"


@function_tool()
async def antigravity_diff_or_merge(
    file_a: str,
    file_b: str,
    base_file: str = "",
    result_file: str = "",
) -> str:
    """Compare two files (`--diff`) or run a 3-way merge (`--merge`) in Antigravity IDE."""
    pa = str(Path(file_a).expanduser()) if (file_a or "").strip() else ""
    pb = str(Path(file_b).expanduser()) if (file_b or "").strip() else ""
    if not pa or not pb:
        return "Please provide both file paths."
    if not os.path.isfile(pa) or not os.path.isfile(pb):
        return "One or both files were not found."

    is_merge = bool((base_file or "").strip() and (result_file or "").strip())
    blocked = _check_gui_gate(
        f"open {'merge' if is_merge else 'diff'} view in Antigravity IDE"
    )
    if blocked:
        return blocked

    paths = await asyncio.to_thread(find_antigravity_paths)
    launcher = _pick_ide_launcher(paths, "ide")
    if not launcher:
        return "Antigravity IDE executable was not found."

    if is_merge:
        pbase = str(Path(base_file).expanduser())
        pres = str(Path(result_file).expanduser())
        if not os.path.isfile(pbase):
            return f"Base file not found: {base_file}"
        cmd = [launcher, "-m", pa, pb, pbase, pres]
        label = "3-way merge"
    else:
        cmd = [launcher, "-d", pa, pb]
        label = "diff"

    try:
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, cmd, False)
        msg = f"Opened {label} in Antigravity IDE."
        log_action("antigravity", label, {"a": pa, "b": pb}, msg)
        return msg
    except Exception as exc:
        return f"Failed to open {label}: {exc}"


@function_tool()
async def antigravity_remove_folder(folder_path: str) -> str:
    """Remove a folder from the last active Antigravity IDE workspace (`--remove`)."""
    raw = (folder_path or "").strip()
    if not raw:
        return "Please provide the folder path to remove."
    blocked = _check_gui_gate(f"remove folder {raw} from Antigravity workspace")
    if blocked:
        return blocked
    paths = await asyncio.to_thread(find_antigravity_paths)
    launcher = _pick_ide_launcher(paths, "ide")
    if not launcher:
        return "Antigravity IDE executable was not found."
    resolved = str(Path(raw).expanduser())
    try:
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, [launcher, "--remove", resolved], False)
        msg = f"Removed folder from Antigravity workspace: {resolved}"
        log_action("antigravity", "remove_folder", {"folder": resolved}, msg)
        return msg
    except Exception as exc:
        return f"Failed to remove folder: {exc}"


@function_tool()
async def antigravity_focus_or_window(action: str = "focus") -> str:
    """Control the Antigravity window: `focus`, `minimize`, `maximize`, `restore`, `fullscreen`, `new_window`, or `close_window`."""
    act = (action or "focus").strip().lower().replace("-", "_").replace(" ", "_")
    blocked = _check_gui_gate(f"{act} Antigravity window")
    if blocked:
        return blocked

    if act == "new_window":
        paths = await asyncio.to_thread(find_antigravity_paths)
        launcher = _pick_ide_launcher(paths, "ide")
        if not launcher:
            return "Antigravity IDE executable was not found."
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, [launcher, "-n"], False)
        return "Opened a new Antigravity IDE window."

    windows = await asyncio.to_thread(_find_antigravity_windows)
    if not windows:
        return "Antigravity is not currently running."
    win = windows[0]
    title = (getattr(win, "title", "") or "Antigravity").strip()

    if act in ("close", "close_window"):
        ok = await require_confirmation(
            "antigravity_focus_or_window", f"Close Antigravity window '{title}'?"
        )
        if not ok:
            return "Cancelled closing the Antigravity window."
        with safety_gate.internal_action():
            await asyncio.to_thread(win.close)
        msg = f"Closed Antigravity window: {title}."
        log_action("antigravity", "close_window", {"title": title}, msg)
        return msg

    try:
        with safety_gate.internal_action():
            if act == "minimize":
                await asyncio.to_thread(win.minimize)
            elif act == "maximize":
                await asyncio.to_thread(win.maximize)
            elif act == "restore":
                await asyncio.to_thread(win.restore)
            elif act == "fullscreen":
                await asyncio.to_thread(_activate_antigravity_sync, 0.2)
                await asyncio.to_thread(_send_chord_sequence, (("f11",),))
            elif act == "focus":
                ok, title = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
                if not ok:
                    return "Could not bring Antigravity to the front."
            else:
                return (
                    f"Unknown window action '{action}'. Use focus, minimize, maximize, "
                    "restore, fullscreen, new_window, or close_window."
                )
        msg = f"Antigravity window action done: {act}."
        log_action("antigravity", f"window_{act}", {"title": title}, msg)
        return msg
    except Exception as exc:
        return f"Window action '{act}' failed: {exc}"


@function_tool()
async def antigravity_ide_action(action: str) -> str:
    """Run any built-in Antigravity IDE action by name (AI chat, inline command, accept tab, save, files, git, debug, terminal, layout, editing)."""
    resolved = _resolve_ide_action(action)
    if not resolved:
        sample = ", ".join(sorted(IDE_ACTIONS.keys())[:18])
        return (
            f"Unknown Antigravity IDE action '{action}'. Try one like: {sample}, "
            "or use `antigravity_command_palette` for any exact command name."
        )
    canonical, chords = resolved
    hint = f"Guide mode: press {_format_chords(chords)} in Antigravity IDE for '{canonical}'."
    blocked = _check_gui_gate(f"run '{canonical}' ({_format_chords(chords)}) in Antigravity IDE", hint)
    if blocked:
        return blocked

    ok, _ = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
    if not ok:
        return "Antigravity IDE is not currently running."
    await asyncio.to_thread(_send_chord_sequence, chords)
    msg = f"Ran '{canonical}' in Antigravity IDE."
    log_action("antigravity", "ide_action", {"action": canonical}, msg)
    return msg


@function_tool()
async def antigravity_command_palette(command_text: str) -> str:
    """Open Antigravity IDE's Command Palette (`Ctrl+Shift+P`), type any command name, and execute it."""
    cmd_text = (command_text or "").strip()
    if not cmd_text:
        return "Please say which Antigravity command to run."
    blocked = _check_gui_gate(
        f"run Command Palette command '{cmd_text}' in Antigravity IDE",
        f"Guide mode: press CTRL+SHIFT+P in Antigravity IDE and run '{cmd_text}'.",
    )
    if blocked:
        return blocked

    ok, _ = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
    if not ok:
        return "Antigravity IDE is not currently running."
    await asyncio.to_thread(_send_chord_sequence, (("ctrl", "shift", "p"),))
    await asyncio.sleep(0.35)
    await asyncio.to_thread(_paste_text_sync, cmd_text, True, True)
    msg = f"Ran Command Palette command: {cmd_text}."
    log_action("antigravity", "command_palette", {"command": cmd_text}, msg)
    return msg


@function_tool()
async def antigravity_ai_prompt(
    prompt: str,
    mode: str = "chat",
    auto_submit: bool = True,
) -> str:
    """Send a spoken prompt into Antigravity IDE's AI: `mode='chat'`, `'new_chat'`, `'inline'`, or `'current'`."""
    text = (prompt or "").strip()
    if not text:
        return "Please say what prompt to send to Antigravity."
    m = (mode or "chat").strip().lower().replace("-", "_").replace(" ", "_")
    chord_map = {
        "chat": (("ctrl", "l"),),
        "agent": (("ctrl", "l"),),
        "agent_chat": (("ctrl", "l"),),
        "new_chat": (("ctrl", "shift", "l"),),
        "inline": (("ctrl", "i"),),
        "inline_command": (("ctrl", "i"),),
        "current": (),
    }
    if m not in chord_map:
        return "Mode must be 'chat', 'new_chat', 'inline', or 'current'."

    blocked = _check_gui_gate(
        f"send prompt to Antigravity ({m}): {text[:80]}",
        f"Guide mode: focus Antigravity ({m}) and paste your prompt.",
    )
    if blocked:
        return blocked

    ok, _ = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
    if not ok:
        return "Antigravity IDE is not currently running."
    chords = chord_map[m]
    if chords:
        await asyncio.to_thread(_send_chord_sequence, chords)
        await asyncio.sleep(0.35)
    await asyncio.to_thread(_paste_text_sync, text, False, auto_submit)
    msg = f"Sent prompt to Antigravity {m}" + (" and submitted." if auto_submit else " (not submitted).")
    log_action("antigravity", "ai_prompt", {"mode": m, "submit": auto_submit}, msg)
    return msg


@function_tool()
async def antigravity_type_or_edit(
    text: str,
    clear_first: bool = False,
    press_enter: bool = False,
) -> str:
    """Type or paste text/code reliably into the active Antigravity IDE editor or input box."""
    if not text:
        return "Nothing to type."
    blocked = _check_gui_gate(
        f"paste text into Antigravity IDE ({len(text)} chars)",
        "Guide mode: click the target editor line in Antigravity IDE and paste manually.",
    )
    if blocked:
        return blocked

    ok, _ = await asyncio.to_thread(_activate_antigravity_sync, 0.2)
    if not ok:
        return "Antigravity IDE is not currently running."
    await asyncio.to_thread(_paste_text_sync, text, clear_first, press_enter)
    msg = f"Typed {len(text)} characters into Antigravity IDE."
    log_action("antigravity", "type_or_edit", {"chars": len(text), "clear": clear_first}, msg)
    return msg


@function_tool()
async def antigravity_run_terminal_command(
    command: str,
    new_terminal: bool = False,
    auto_run: bool = True,
) -> str:
    """Open Antigravity IDE's integrated terminal and type (or confirm & run) a command."""
    cmd = (command or "").strip()
    if not cmd:
        return "Please say which terminal command to run."
    blocked = _check_gui_gate(
        f"{'run' if auto_run else 'type'} '{cmd}' in Antigravity IDE terminal",
        f"Guide mode: open the terminal in Antigravity IDE (CTRL+`) and run `{cmd}`.",
    )
    if blocked:
        return blocked

    if auto_run:
        approved = await require_confirmation(
            "antigravity_run_terminal_command",
            f"Run in Antigravity IDE terminal: {cmd}",
        )
        if not approved:
            return "Cancelled running the terminal command."

    ok, _ = await asyncio.to_thread(_activate_antigravity_sync, 0.25)
    if not ok:
        return "Antigravity IDE is not currently running."
    chord = (("ctrl", "shift", "`"),) if new_terminal else (("ctrl", "`"),)
    await asyncio.to_thread(_send_chord_sequence, chord)
    await asyncio.sleep(0.45)
    await asyncio.to_thread(_paste_text_sync, cmd, False, auto_run)
    msg = f"{'Ran' if auto_run else 'Typed'} command in Antigravity IDE terminal: {cmd}"
    log_action("antigravity", "terminal_command", {"command": cmd, "auto_run": auto_run}, msg)
    return msg


@function_tool()
async def antigravity_extensions(
    action: str = "list",
    extension_id: str = "",
    show_versions: bool = True,
) -> str:
    """Manage Antigravity IDE extensions via official CLI: `list`, `install`, or `uninstall`."""
    act = (action or "list").strip().lower()
    if act not in ("list", "install", "uninstall"):
        return "Action must be 'list', 'install', or 'uninstall'."
    if is_aborted():
        return "Stopped (abort active)."

    paths = await asyncio.to_thread(find_antigravity_paths)
    cli = paths["ide_cli"]
    if not cli:
        return "Antigravity IDE CLI (`antigravity-ide`) was not found."

    if act == "list":
        cmd = [cli, "--list-extensions"] + (["--show-versions"] if show_versions else [])
        ok, _, out = await asyncio.to_thread(_run_subprocess_sync, cmd, 30.0)
        return _truncate(out) if ok else f"Failed to list extensions: {_truncate(out, 500)}"

    ext = (extension_id or "").strip()
    if not _is_safe_token(ext):
        return "Please provide a valid extension ID (for example `ms-python.python`)."
    if get_mode() == "dry-run":
        return f"Dry-run: would {act} extension '{ext}' in Antigravity IDE."
    if act == "uninstall":
        approved = await require_confirmation(
            "antigravity_extensions", f"Uninstall Antigravity IDE extension '{ext}'?"
        )
        if not approved:
            return f"Cancelled uninstalling extension '{ext}'."

    flag = "--install-extension" if act == "install" else "--uninstall-extension"
    ok, _, out = await asyncio.to_thread(_run_subprocess_sync, [cli, flag, ext], 90.0)
    msg = _truncate(out, 800) if ok else f"Extension {act} failed: {_truncate(out, 500)}"
    log_action("antigravity", f"extension_{act}", {"extension": ext}, msg)
    return msg


def _build_agy_run_args(
    agy_cli: str,
    prompt: str,
    workspace_dir: str = "",
    model: str = "",
    effort: str = "",
    mode: str = "",
    conversation_id: str = "",
    continue_last: bool = False,
    sandbox: bool = True,
    interactive: bool = False,
    remote_control: bool = False,
) -> Tuple[Optional[List[str]], Optional[str]]:
    """Build safe argument list for `agy.exe` (never enables skip-permissions)."""
    cmd = [agy_cli]
    if workspace_dir:
        ws = str(Path(workspace_dir).expanduser())
        if not os.path.isdir(ws):
            return None, f"Workspace directory not found: {workspace_dir}"
        cmd.extend(["--add-dir", ws])
    if model:
        if not _is_safe_token(model):
            return None, "Invalid model name."
        cmd.extend(["--model", model.strip()])
    if effort:
        eff = effort.strip().lower()
        if eff not in _VALID_CLI_EFFORTS:
            return None, f"Effort must be one of: {', '.join(sorted(_VALID_CLI_EFFORTS))}."
        cmd.extend(["--effort", eff])
    if mode:
        m = mode.strip().lower()
        if m not in _VALID_CLI_MODES:
            return None, f"Mode must be one of: {', '.join(sorted(_VALID_CLI_MODES))}."
        cmd.extend(["--mode", m])
    if conversation_id:
        if not _is_safe_token(conversation_id):
            return None, "Invalid conversation ID."
        cmd.extend(["--conversation", conversation_id.strip()])
    elif continue_last:
        cmd.append("--continue")
    if sandbox:
        cmd.append("--sandbox")
    if remote_control and interactive:
        cmd.append("--remote-control")
    if interactive:
        if prompt:
            cmd.extend(["--prompt-interactive", prompt])
    else:
        cmd.extend(["--print", prompt, "--output-format", "text"])
    return cmd, None


@function_tool()
async def antigravity_cli_run(
    prompt: str,
    workspace_dir: str = "",
    model: str = "",
    effort: str = "",
    mode: str = "",
    conversation_id: str = "",
    continue_last: bool = False,
    sandbox: bool = True,
    timeout_s: int = 120,
) -> str:
    """Run a prompt non-interactively through the `agy` CLI (`--print`) and return its response."""
    text = (prompt or "").strip()
    if not text:
        return "Please say what prompt to send to the Antigravity CLI."
    blocked = _check_gui_gate(
        f"run agy CLI prompt: {text[:80]}",
        "Guide mode: run `agy --print \"...\"` in your terminal.",
    )
    if blocked:
        return blocked

    paths = await asyncio.to_thread(find_antigravity_paths)
    agy_cli = paths["agy_cli"]
    if not agy_cli:
        return "Antigravity CLI (`agy`) was not found on this PC."

    cmd, err = _build_agy_run_args(
        agy_cli=agy_cli,
        prompt=text,
        workspace_dir=workspace_dir,
        model=model,
        effort=effort,
        mode=mode,
        conversation_id=conversation_id,
        continue_last=continue_last,
        sandbox=sandbox,
        interactive=False,
    )
    if err or cmd is None:
        return err or "Could not build agy command."

    bounded_timeout = max(15, min(600, int(timeout_s or 120)))
    ok, code, out = await asyncio.to_thread(
        _run_subprocess_sync, cmd, float(bounded_timeout), workspace_dir or None
    )
    log_action("antigravity", "cli_run", {"code": code, "sandbox": sandbox}, _truncate(out, 200))
    if not ok:
        return f"agy CLI failed (code {code}): {_truncate(out, 800)}"
    return _truncate(out or "agy completed with no output.", 2400)


@function_tool()
async def antigravity_cli_launch_interactive(
    workspace_dir: str = "",
    prompt: str = "",
    model: str = "",
    mode: str = "",
    continue_last: bool = False,
    conversation_id: str = "",
    remote_control: bool = False,
) -> str:
    """Launch an interactive `agy` CLI terminal session in a new console window."""
    blocked = _check_gui_gate("launch interactive agy CLI session")
    if blocked:
        return blocked

    paths = await asyncio.to_thread(find_antigravity_paths)
    agy_cli = paths["agy_cli"]
    if not agy_cli:
        return "Antigravity CLI (`agy`) was not found on this PC."

    cmd, err = _build_agy_run_args(
        agy_cli=agy_cli,
        prompt=(prompt or "").strip(),
        workspace_dir=workspace_dir,
        model=model,
        mode=mode,
        conversation_id=conversation_id,
        continue_last=continue_last,
        sandbox=True,
        interactive=True,
        remote_control=remote_control,
    )
    if err or cmd is None:
        return err or "Could not build agy command."

    try:
        with safety_gate.internal_action():
            await asyncio.to_thread(_spawn_detached, cmd, True)
        msg = "Launched interactive Antigravity CLI session."
        log_action("antigravity", "cli_interactive", {"remote": remote_control}, msg)
        return msg
    except Exception as exc:
        return f"Failed to launch interactive agy CLI: {exc}"


@function_tool()
async def antigravity_cli_manage(action: str, args: str = "") -> str:
    """Manage `agy` CLI resources: `models`, `agents`, `mcp_list`, `plugin_list`, `plugin_install`, `plugin_uninstall`, `plugin_enable`, `plugin_disable`, `mcp_enable`, `mcp_disable`, `mcp_remove`, `remote_start`, `remote_status`, `remote_stop`, `changelog`, or `update`."""
    act = (action or "").strip().lower().replace("-", "_").replace(" ", "_")
    spec = _CLI_ALLOWED_MANAGE_ACTIONS.get(act)
    if not spec:
        return "Unsupported action. Allowed: " + ", ".join(sorted(_CLI_ALLOWED_MANAGE_ACTIONS))
    if is_aborted():
        return "Stopped (abort active)."

    subcmd, needs_arg, needs_confirm = spec
    extra: List[str] = []
    if args and args.strip():
        try:
            extra = shlex.split(args.strip(), posix=(os.name != "nt"))
        except ValueError as exc:
            return f"Invalid arguments: {exc}"
        for tok in extra:
            if tok.strip().lower() == "--dangerously-skip-permissions":
                return "Blocked: `--dangerously-skip-permissions` is not allowed."
    if needs_arg and not extra:
        return f"Action '{act}' requires a target name or argument."
    if needs_arg and extra and not _is_safe_token(extra[0]):
        return f"Invalid target name for '{act}'."

    is_mutating = act not in ("models", "agents", "mcp_list", "plugin_list", "remote_status", "changelog")
    if is_mutating and get_mode() == "dry-run":
        return f"Dry-run: would run `agy {' '.join(subcmd + tuple(extra))}`."

    if needs_confirm:
        approved = await require_confirmation(
            "antigravity_cli_manage",
            f"Run `agy {' '.join(subcmd + tuple(extra))}`?",
        )
        if not approved:
            return f"Cancelled `agy {' '.join(subcmd)}`."

    paths = await asyncio.to_thread(find_antigravity_paths)
    agy_cli = paths["agy_cli"]
    if not agy_cli:
        return "Antigravity CLI (`agy`) was not found on this PC."

    cmd = [agy_cli, *subcmd, *extra]
    ok, code, out = await asyncio.to_thread(_run_subprocess_sync, cmd, 60.0)
    log_action("antigravity", f"cli_{act}", {"code": code}, _truncate(out, 200))
    if not ok:
        return f"agy {act} failed (code {code}): {_truncate(out, 600)}"
    return _truncate(out or f"agy {act} succeeded.", 2400)


@function_tool()
async def antigravity_conversations(
    action: str = "list",
    conversation_id: str = "",
    title: str = "",
    prompt: str = "",
    model: str = "flash",
    tags: str = "",
    project_id: str = "",
    archived: Optional[bool] = None,
    pinned: Optional[bool] = None,
    starred: Optional[bool] = None,
    page_size: int = 20,
    include_archived: bool = False,
) -> str:
    """Manage Antigravity conversations via the documented `ConversationService` API (`list`, `get`, `create`, `update`, `delete`) when `ANTIGRAVITY_LS_ADDRESS` and `ANTIGRAVITY_CSRF_TOKEN` are set."""
    if is_aborted():
        return "Stopped (abort active)."
    act = (action or "list").strip().lower()
    _, _, current_id = _conversation_env()
    cid = (conversation_id or "").strip() or (current_id if act in ("get", "update") else "")
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]

    if act == "list":
        payload: Dict[str, Any] = {
            "pageSize": max(1, min(100, int(page_size or 20))),
            "includeArchived": bool(include_archived),
        }
        if project_id:
            payload["projectId"] = project_id.strip()
        if tag_list:
            payload["tags"] = tag_list
        ok, raw = await asyncio.to_thread(_call_conversation_service_sync, "ListConversations", payload)
        return _truncate(raw, 2400) if ok else raw

    if act == "get":
        if not cid:
            return "Please provide a conversation ID."
        ok, raw = await asyncio.to_thread(
            _call_conversation_service_sync, "GetConversation", {"conversationId": cid}
        )
        return _truncate(raw, 2400) if ok else raw

    if act == "create":
        if get_mode() == "dry-run":
            return f"Dry-run: would create Antigravity conversation '{title or 'untitled'}'."
        payload = {"model": (model or "flash").strip()}
        if title:
            payload["title"] = title.strip()
        if project_id:
            payload["projectId"] = project_id.strip()
        if tag_list:
            payload["tags"] = tag_list
        if prompt and prompt.strip():
            payload["prompt"] = [{"text": prompt.strip()}]
        ok, raw = await asyncio.to_thread(_call_conversation_service_sync, "CreateConversation", payload)
        log_action("antigravity", "conversation_create", {"title": title}, _truncate(raw, 200))
        return _truncate(raw, 2000) if ok else raw

    if act == "update":
        if not cid:
            return "Please provide a conversation ID to update."
        annotations: Dict[str, Any] = {}
        if title:
            annotations["title"] = title.strip()
        if archived is not None:
            annotations["archived"] = bool(archived)
        if pinned is not None:
            annotations["pinned"] = bool(pinned)
        if starred is not None:
            annotations["starred"] = bool(starred)
        if tag_list:
            annotations["tags"] = tag_list
        if not annotations:
            return "No conversation annotation fields provided to update."
        if get_mode() == "dry-run":
            return f"Dry-run: would update conversation '{cid}' with {annotations}."
        ok, raw = await asyncio.to_thread(
            _call_conversation_service_sync,
            "UpdateConversation",
            {"conversationId": cid, "annotations": annotations},
        )
        log_action("antigravity", "conversation_update", {"id": cid}, _truncate(raw, 200))
        return _truncate(raw, 2000) if ok else raw

    if act == "delete":
        if not cid:
            return "Please provide a conversation ID to delete."
        if get_mode() == "dry-run":
            return f"Dry-run: would permanently delete conversation '{cid}'."
        approved = await require_confirmation(
            "antigravity_conversations",
            f"Permanently delete Antigravity conversation '{cid}'? This cannot be undone.",
        )
        if not approved:
            return f"Cancelled deleting conversation '{cid}'."
        ok, raw = await asyncio.to_thread(
            _call_conversation_service_sync, "DeleteConversation", {"conversationId": cid}
        )
        log_action("antigravity", "conversation_delete", {"id": cid}, _truncate(raw, 200))
        return f"Deleted conversation '{cid}'." if ok else raw

    return "Action must be 'list', 'get', 'create', 'update', or 'delete'."


__all__ = [
    "ANTIGRAVITY_PROCESS_NAMES",
    "IDE_ACTIONS",
    "IDE_ACTION_ALIASES",
    "find_antigravity_paths",
    "antigravity_status",
    "antigravity_open",
    "antigravity_open_file",
    "antigravity_diff_or_merge",
    "antigravity_remove_folder",
    "antigravity_focus_or_window",
    "antigravity_ide_action",
    "antigravity_command_palette",
    "antigravity_ai_prompt",
    "antigravity_type_or_edit",
    "antigravity_run_terminal_command",
    "antigravity_extensions",
    "antigravity_cli_run",
    "antigravity_cli_launch_interactive",
    "antigravity_cli_manage",
    "antigravity_conversations",
]
