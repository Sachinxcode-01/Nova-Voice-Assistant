"""Developer Mode launcher — opens Nova's coding & AI workspace apps directly.

Launches desktop executables via ``os.startfile`` and Store/AppX apps via
``explorer.exe shell:AppsFolder\\<AppID>`` (no slow Start Menu typing).
Skips apps that are already running and respects ``safety_gate`` dry-run/abort.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from livekit.agents import function_tool

from Tools.nova_store import log_action

try:
    from safety_gate import get_mode, is_aborted, safety_gate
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


@dataclass(frozen=True)
class DevApp:
    name: str
    process_names: Tuple[str, ...]
    exe_candidates: Callable[[], List[str]] = lambda: []
    app_ids: Tuple[str, ...] = ()


def _env_path(var: str, *parts: str) -> str:
    base = os.environ.get(var, "").strip()
    return os.path.join(base, *parts) if base else ""


def _antigravity_candidates() -> List[str]:
    return [
        p
        for p in (
            _env_path("LOCALAPPDATA", "Programs", "Antigravity IDE", "Antigravity IDE.exe"),
            _env_path("LOCALAPPDATA", "Programs", "Antigravity", "Antigravity.exe"),
        )
        if p
    ]


def _bytune_candidates() -> List[str]:
    try:
        from Tools.bytune import _find_bytune_exe

        found = _find_bytune_exe()
        if found:
            return [found]
    except Exception:
        pass
    return [
        p
        for p in (
            _env_path("LOCALAPPDATA", "Programs", "ByTune", "ByTune.exe"),
            _env_path("ProgramFiles", "ByTune", "ByTune.exe"),
        )
        if p
    ]


def _chrome_candidates() -> List[str]:
    return [
        p
        for p in (
            _env_path("ProgramFiles", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("ProgramFiles(x86)", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe"),
        )
        if p
    ]


def _vscode_candidates() -> List[str]:
    which_code = shutil.which("code") or ""
    return [
        p
        for p in (
            _env_path("LOCALAPPDATA", "Programs", "Microsoft VS Code", "Code.exe"),
            _env_path("ProgramFiles", "Microsoft VS Code", "Code.exe"),
            _env_path("ProgramFiles(x86)", "Microsoft VS Code", "Code.exe"),
            which_code if which_code.lower().endswith(".exe") else "",
        )
        if p
    ]


DEVELOPER_MODE_APPS: Tuple[DevApp, ...] = (
    DevApp(
        name="Antigravity",
        process_names=("antigravity ide.exe", "antigravity.exe"),
        exe_candidates=_antigravity_candidates,
        app_ids=("Google.AntigravityIDE", "Google.Antigravity"),
    ),
    DevApp(
        name="ByTune",
        process_names=("bytune.exe",),
        exe_candidates=_bytune_candidates,
        app_ids=("com.bytune.music",),
    ),
    DevApp(
        name="Google Chrome",
        process_names=("chrome.exe",),
        exe_candidates=_chrome_candidates,
        app_ids=("Chrome",),
    ),
    DevApp(
        name="VS Code",
        process_names=("code.exe",),
        exe_candidates=_vscode_candidates,
        app_ids=("Microsoft.VisualStudioCode",),
    ),
    DevApp(
        name="WhatsApp",
        process_names=("whatsapp.root.exe", "whatsapp.exe"),
        app_ids=("5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App",),
    ),
    DevApp(
        name="ChatGPT",
        process_names=("chatgpt classic.exe", "chatgpt.exe"),
        app_ids=("OpenAI.ChatGPT-Desktop_2p2nqsd0c76g0!ChatGPT",),
    ),
    DevApp(
        name="Claude AI",
        process_names=("claude.exe",),
        app_ids=("Claude_pzs8sxrjxfjjc!Claude",),
    ),
)

_DEV_MODE_CMD_RE = re.compile(
    r"^(?:(?:hey\s+nova|ok(?:ay)?\s+nova|nova|please|can\s+you|could\s+you)[,\s]+)*"
    r"(?:(?:turn\s+on|enable|start|activate|launch|open|switch\s+to|enter)\s+"
    r"(?:the\s+|my\s+)?(?:developer|dev)\s*mode|"
    r"(?:developer|dev)\s*mode(?:\s+(?:on|enable|start|activate|chalu|shuru|karo|lagao|madu|maadi))*|"
    r"(?:डेवलपर|देव)\s*मोड\s*(?:चालू|ऑन|शुरू)(?:\s*(?:करो|कर\s*दो|कीजिए))?|"
    r"(?:ಡೆವಲಪರ್)\s*ಮೋಡ್\s*(?:ಆನ್|ಚಾಲು|ಶುರು)(?:\s*(?:ಮಾಡಿ|ಮಾಡು))?)"
    r"(?:\s+please)?\s*[.!]?\s*$",
    re.I,
)


def is_developer_mode_command(text: str) -> bool:
    """Return True when ``text`` asks to turn on Developer Mode."""
    clean = " ".join((text or "").split()).strip()
    if not clean or len(clean) > 120:
        return False
    return bool(_DEV_MODE_CMD_RE.search(clean))


def _running_process_names() -> set[str]:
    try:
        import psutil

        return {
            (p.info.get("name") or "").lower()
            for p in psutil.process_iter(["name"])
            if p.info.get("name")
        }
    except Exception:
        return set()


def _resolve_launch_target(app: DevApp) -> Tuple[Optional[str], Optional[str]]:
    """Return ``('exe', path)`` or ``('app_id', id)`` or ``(None, None)``."""
    for path in app.exe_candidates():
        if path and os.path.isfile(path):
            return "exe", path
    if app.app_ids:
        return "app_id", app.app_ids[0]
    return None, None


def _spawn_target(kind: str, target: str) -> None:
    if kind == "exe":
        if os.name == "nt" and hasattr(os, "startfile"):
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], close_fds=True)
    elif kind == "app_id":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"], close_fds=True)


def launch_developer_mode(apps: Optional[Iterable[DevApp]] = None) -> Dict[str, List[str]]:
    """Launch all Developer Mode apps that are not already running."""
    targets = tuple(DEVELOPER_MODE_APPS if apps is None else apps)
    result: Dict[str, List[str]] = {
        "launched": [],
        "already_running": [],
        "failed": [],
        "dry_run": [],
    }
    if is_aborted():
        return result

    if get_mode() == "dry-run":
        result["dry_run"] = [a.name for a in targets]
        return result

    running = _running_process_names()
    with safety_gate.internal_action():
        for app in targets:
            if is_aborted():
                break
            if any(proc in running for proc in app.process_names):
                result["already_running"].append(app.name)
                continue
            kind, target = _resolve_launch_target(app)
            if not kind or not target:
                result["failed"].append(app.name)
                continue
            try:
                _spawn_target(kind, target)
                result["launched"].append(app.name)
            except Exception:
                result["failed"].append(app.name)
    return result


def format_developer_mode_summary(res: Dict[str, List[str]]) -> str:
    if res.get("dry_run"):
        return "Dry-run: Developer Mode would open " + ", ".join(res["dry_run"]) + "."
    parts: List[str] = []
    if res.get("launched"):
        parts.append("Opened " + ", ".join(res["launched"]))
    if res.get("already_running"):
        parts.append("already running: " + ", ".join(res["already_running"]))
    if res.get("failed"):
        parts.append("couldn't open: " + ", ".join(res["failed"]))
    if not parts:
        return "Stopped (abort active)."
    return "Developer Mode on — " + "; ".join(parts) + "."


@function_tool()
async def turn_on_developer_mode() -> str:
    """Turn on Developer Mode by directly opening Antigravity, ByTune, Google Chrome, VS Code, WhatsApp, ChatGPT, and Claude AI."""
    if is_aborted():
        return "⛔ Stopped (abort active)."
    res = await asyncio.to_thread(launch_developer_mode)
    summary = format_developer_mode_summary(res)
    log_action("desktop", "turn_on_developer_mode", "{}", summary)
    return summary
