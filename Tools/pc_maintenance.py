"""Windows PC maintenance & privacy-safe app-usage tracker for Nova.

- `get_app_usage`: "aaj maine konse apps use kiye?" (stores only exe name, never window titles).
- `close_app`: safely closes user apps (protected Windows processes blocked + confirmation).
- `clean_temp_files`: deletes temp files older than 24 hours (shows size + asks confirmation).
- `list_startup_apps` / `set_startup_app`: inspect or disable Windows Run startup entries.
- `lock_pc`: locks Windows screen immediately.
- `system_health_check`: checks CPU/RAM/disk, .env API key readiness, DB, and locked voice.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sqlite3
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psutil
from livekit.agents import function_tool

from Tools.cloud_router import provider_status
from Tools.nova_store import get_data_dir, log_action

_TRACKER_LOCK = threading.Lock()
_TRACKER_STARTED = False
_CURRENT_APP = ""
_SAMPLE_INTERVAL_S = 5
_IDLE_LIMIT_S = 120

_FRIENDLY_NAMES = {
    "msedge": "Microsoft Edge",
    "chrome": "Google Chrome",
    "firefox": "Firefox",
    "brave": "Brave",
    "code": "VS Code",
    "cursor": "Cursor",
    "windowsterminal": "Windows Terminal",
    "cmd": "Command Prompt",
    "powershell": "PowerShell",
    "pwsh": "PowerShell",
    "explorer": "File Explorer",
    "winword": "Word",
    "excel": "Excel",
    "powerpnt": "PowerPoint",
    "telegram": "Telegram",
    "whatsapp": "WhatsApp",
    "spotify": "Spotify",
    "vlc": "VLC",
    "notepad": "Notepad",
    "discord": "Discord",
    "bytune": "ByTune",
    "loggy3": "Loggy3",
    "obs64": "OBS Studio",
}

_IGNORE_EXES = {
    "lockapp",
    "searchhost",
    "shellexperiencehost",
    "startmenuexperiencehost",
    "applicationframehost",
}

_PROTECTED_PROCS = {
    "system",
    "registry",
    "smss",
    "csrss",
    "wininit",
    "winlogon",
    "services",
    "lsass",
    "svchost",
    "dwm",
    "explorer",
    "fontdrvhost",
    "sihost",
    "ctfmon",
    "conhost",
    "audiodg",
    "memory compression",
    "python",
    "pythonw",
    "node",
    "ollama",
    "novavoiceassistant",
    "msmpeng",
}

_APP_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "calculator": "calculatorapp",
    "calc": "calculatorapp",
    "notepad": "notepad",
    "spotify": "spotify",
    "vlc": "vlc",
    "discord": "discord",
    "telegram": "telegram",
    "whatsapp": "whatsapp",
}


def _usage_db_path() -> Path:
    override = os.getenv("NOVA_APP_USAGE_DB", "").strip()
    return Path(override) if override else get_data_dir() / "app_usage.db"


def _usage_conn() -> sqlite3.Connection:
    path = _usage_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=10)
    con.execute(
        "CREATE TABLE IF NOT EXISTS usage "
        "(day TEXT, app TEXT, seconds INTEGER, PRIMARY KEY (day, app))"
    )
    return con


def _foreground_app_name() -> str | None:
    if sys.platform != "win32":
        return None
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]

    info = _LASTINPUTINFO(cbSize=ctypes.sizeof(_LASTINPUTINFO))
    if user32.GetLastInputInfo(ctypes.byref(info)):
        if (kernel32.GetTickCount() - info.dwTime) / 1000.0 > _IDLE_LIMIT_S:
            return None

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        exe = psutil.Process(pid.value).name()
    except (psutil.Error, ValueError):
        return None
    key = exe.lower().removesuffix(".exe")
    if key in _IGNORE_EXES:
        return None
    return _FRIENDLY_NAMES.get(key, key.replace("_", " ").title())


def _tracker_loop() -> None:
    global _CURRENT_APP
    con = _usage_conn()
    while True:
        try:
            app = _foreground_app_name()
            _CURRENT_APP = app or ""
            if app:
                con.execute(
                    "INSERT INTO usage (day, app, seconds) VALUES (?, ?, ?) "
                    "ON CONFLICT(day, app) DO UPDATE SET seconds = seconds + ?",
                    (date.today().isoformat(), app, _SAMPLE_INTERVAL_S, _SAMPLE_INTERVAL_S),
                )
                con.commit()
        except Exception:
            pass
        time.sleep(_SAMPLE_INTERVAL_S)


def start_app_tracker() -> None:
    """Start the background foreground app-usage sampler once (Windows only)."""
    global _TRACKER_STARTED
    with _TRACKER_LOCK:
        if _TRACKER_STARTED or sys.platform != "win32":
            return
        _TRACKER_STARTED = True
    threading.Thread(target=_tracker_loop, name="nova-app-tracker", daemon=True).start()


def read_app_usage(day: str = "today", top: int = 8) -> dict[str, Any]:
    raw = (day or "today").strip().lower()
    if raw in ("today", "aaj"):
        target = date.today()
    elif raw in ("yesterday", "kal"):
        target = date.today() - timedelta(days=1)
    else:
        try:
            target = date.fromisoformat(raw)
        except ValueError:
            target = date.today()
    with _usage_conn() as con:
        rows = con.execute(
            "SELECT app, seconds FROM usage WHERE day = ? ORDER BY seconds DESC LIMIT ?",
            (target.isoformat(), max(1, min(int(top or 8), 25))),
        ).fetchall()
    return {
        "day": target.isoformat(),
        "total_minutes": round(sum(s for _, s in rows) / 60.0, 1),
        "current_app": _CURRENT_APP or None,
        "apps": [{"app": a, "minutes": round(s / 60.0, 1)} for a, s in rows],
    }


@function_tool()
async def get_app_usage(day: str = "today") -> str:
    """Show how much time was spent in each Windows app ('today', 'aaj', 'yesterday', 'kal', or YYYY-MM-DD)."""
    data = read_app_usage(day=day)
    if not data["apps"]:
        return f"📊 {data['day']} ka koi app-usage data abhi record nahi hua."
    lines = [
        f"📊 App usage ({data['day']} · total {data['total_minutes']} min"
        + (f" · abhi open: {data['current_app']}" if data["current_app"] else "")
        + "):"
    ]
    for item in data["apps"]:
        lines.append(f"• {item['app']}: {item['minutes']} min")
    return "\n".join(lines)


@function_tool()
async def close_app(app_name: str) -> str:
    """Safely close a running user app (asks confirmation first; protected Windows apps blocked)."""
    from safety_gate import guard_action

    raw = (app_name or "").strip().lower().removesuffix(".exe")
    if not raw:
        return "❌ Konsa app band karna hai batao."
    if raw in _PROTECTED_PROCS:
        return f"🔒 '{app_name}' system process hai — isko band nahi kar sakta."

    targets = {_APP_ALIASES.get(raw, raw)}
    for exe, label in _FRIENDLY_NAMES.items():
        if raw in label.lower():
            targets.add(exe)

    matches: list[psutil.Process] = []
    for proc in psutil.process_iter(["name", "username"]):
        exe = (proc.info.get("name") or "").lower().removesuffix(".exe")
        if exe in _PROTECTED_PROCS or not proc.info.get("username"):
            continue
        if exe in targets or (len(raw) >= 4 and raw in exe):
            matches.append(proc)

    if not matches:
        return f"ℹ️ '{app_name}' abhi running nahi mila."

    names = sorted({p.name() for p in matches})
    blocked = await guard_action(
        "close_app", f"Close {', '.join(names)} ({len(matches)} process)? Unsaved work may be lost."
    )
    if blocked:
        return blocked

    closed = 0
    for proc in matches:
        try:
            proc.terminate()
            closed += 1
        except psutil.Error:
            pass
    log_action("voice", "close_app", {"app": app_name}, f"closed={closed}")
    return f"✅ {', '.join(names)} band kar diya ({closed} process)."


def _temp_candidates(max_age_s: float = 86400.0) -> tuple[list[Path], int]:
    cutoff = time.time() - max_age_s
    files: list[Path] = []
    total_bytes = 0
    root = os.getenv("TEMP", "").strip() or os.getenv("TMP", "").strip()
    if root and os.path.isdir(root):
        for dirpath, _, filenames in os.walk(Path(root).resolve()):
            for fname in filenames:
                p = Path(dirpath) / fname
                try:
                    st = p.stat()
                    if st.st_mtime < cutoff:
                        files.append(p)
                        total_bytes += st.st_size
                except OSError:
                    continue
    return files, total_bytes


@function_tool()
async def clean_temp_files() -> str:
    """Clean Windows temp files older than 24 hours (shows size and asks confirmation first)."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("cleaning system temp files")
    from safety_gate import guard_action

    files, total_bytes = _temp_candidates()
    if not files:
        return "✨ Temp folder pehle se hi clean hai!"
    mb = total_bytes / (1024 * 1024)
    blocked = await guard_action(
        "clean_temp_files",
        f"Delete {len(files)} old temp file(s) (~{mb:.1f} MB) older than 24h?",
    )
    if blocked:
        return blocked

    removed = 0
    freed = 0
    for p in files:
        try:
            sz = p.stat().st_size
            p.unlink()
            removed += 1
            freed += sz
        except OSError:
            continue
    log_action("voice", "clean_temp_files", {}, f"removed={removed} freed={freed}")
    return f"✅ Cleanup done! {removed} files hatayi (~{freed / (1024 * 1024):.1f} MB free hua)."


@function_tool()
async def list_startup_apps() -> str:
    """List apps configured to start automatically with Windows (current user Run key)."""
    if sys.platform != "win32":
        return "ℹ️ Startup apps list sirf Windows pe available hai."
    import winreg

    entries: list[str] = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        ) as key:
            idx = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, idx)
                    entries.append(f"• {name}: {str(value)[:80]}")
                    idx += 1
                except OSError:
                    break
    except OSError as exc:
        return f"❌ Startup apps read nahi ho paye: {exc}"
    if not entries:
        return "📋 Koi user startup app registered nahi hai."
    return "🚀 Windows startup apps:\n" + "\n".join(entries)


@function_tool()
async def set_startup_app(name: str, enabled: bool) -> str:
    """Disable (remove) a Windows user startup app entry after confirmation."""
    from safety_gate import guard_action

    if sys.platform != "win32":
        return "ℹ️ Sirf Windows pe supported hai."
    if enabled:
        return "ℹ️ Naya startup entry add karne ke liye exact exe path chahiye — Task Manager → Startup apps use kar lo."
    target = (name or "").strip()
    if not target:
        return "❌ Konsa startup app disable karna hai batao."
    blocked = await guard_action("set_startup_app", f"Disable startup app '{target}'?")
    if blocked:
        return blocked

    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, target)
        log_action("voice", "set_startup_app", {"name": target, "enabled": False}, "ok")
        return f"✅ '{target}' startup se hata diya."
    except FileNotFoundError:
        return f"ℹ️ Startup list mein '{target}' nahi mila."
    except OSError as exc:
        return f"❌ Startup change fail hua: {exc}"


@function_tool()
async def lock_pc() -> str:
    """Lock the Windows PC screen immediately."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("locking the PC")
    if sys.platform != "win32":
        return "ℹ️ Screen lock sirf Windows pe available hai."
    ctypes.windll.user32.LockWorkStation()
    log_action("voice", "lock_pc", {}, "locked")
    return "🔒 PC lock kar diya."


@function_tool()
async def system_health_check() -> str:
    """Check PC health (CPU, RAM, disk), .env API key readiness, DB, and locked voice."""
    cpu = psutil.cpu_percent(interval=0.2)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.getenv("SystemDrive", "C:\\") or "C:\\")
    status = provider_status()
    ready_llms = [k for k, ok in status["llm"].items() if ok]
    lines = [
        "🩺 Nova System Health Check:",
        f"• CPU: {cpu:.0f}% | RAM: {vm.percent:.0f}% ({vm.used / 1e9:.1f}/{vm.total / 1e9:.1f} GB) | Disk: {disk.percent:.0f}%",
        f"• Voice: Locked to LiveKit Gemini '{status['voice_locked']}'",
        f"• LiveKit ready: {'yes' if status['livekit'] else 'no'}",
        f"• Active LLM keys ({len(ready_llms)}): {', '.join(ready_llms) if ready_llms else 'none (Ollama only)'}",
        f"• Tavily search: {'yes' if status['tavily_search'] else 'fallback (DuckDuckGo)'}",
        f"• Google Calendar ICS: {'yes' if status['google_calendar_ics'] else 'not set'}",
    ]
    return "\n".join(lines)
