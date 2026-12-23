#!/usr/bin/env python3
# =============================================================================
#  Nova · VADRYK  —  Production One-Click Desktop Launcher
# -----------------------------------------------------------------------------
#  1. Loads .env (User AppData -> EXE dir -> bundled livekit.env -> project .env)
#  2. Starts the local desktop bridge server (token_server.py) on a free port
#  3. Starts & supervises the Nova LiveKit agent worker (when keys are present)
#  4. Launches Chrome or Microsoft Edge in native app mode (zero mic/autoplay popups)
#  5. Cleans up server + agent worker automatically when the window closes
# =============================================================================

import multiprocessing
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import quote
from urllib.request import urlopen

multiprocessing.freeze_support()

APP_NAME = "NovaVoiceAssistant"
IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    EXE_DIR = os.path.dirname(sys.executable)
else:
    BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXE_DIR = BUNDLE_DIR

PROJECT_DIR = BUNDLE_DIR if IS_FROZEN else os.path.dirname(BUNDLE_DIR)
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP_NAME)
LOG_DIR = os.path.join(DATA_DIR, "logs")

_PLACEHOLDER_MARKERS = (
    "your-project",
    "your-livekit-api-secret",
    "xxxxxxxx",
    "changeme",
    "placeholder",
)


def _configure_utf8_console() -> None:
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetConsoleOutputCP(65001)
            k32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_configure_utf8_console()

# Live microphone meter line. We clear it with spaces + \r so it works in the
# classic Windows console too, without ANSI escape support.
_SPECTRUM_LOCK = threading.Lock()
_SPECTRUM_ACTIVE = False
_SPECTRUM_LAST_LEN = 0


def _spectrum_raw(stream):
    return getattr(stream, "_nova_raw", stream)


def _spectrum_clear_locked(stream) -> None:
    global _SPECTRUM_ACTIVE, _SPECTRUM_LAST_LEN
    if not _SPECTRUM_ACTIVE:
        return
    raw = _spectrum_raw(stream)
    try:
        raw.write("\r" + (" " * (_SPECTRUM_LAST_LEN + 4)) + "\r")
        raw.flush()
    except Exception:
        pass
    _SPECTRUM_ACTIVE = False
    _SPECTRUM_LAST_LEN = 0


def _clear_spectrum_line() -> None:
    with _SPECTRUM_LOCK:
        _spectrum_clear_locked(sys.stdout)


def _write_spectrum_line(payload: str) -> None:
    global _SPECTRUM_ACTIVE, _SPECTRUM_LAST_LEN
    with _SPECTRUM_LOCK:
        raw = _spectrum_raw(sys.stdout)
        if raw is None:
            return
        try:
            if _SPECTRUM_ACTIVE:
                pad = max(0, _SPECTRUM_LAST_LEN - len(payload)) + 4
                raw.write("\r" + payload + (" " * pad))
            else:
                raw.write("\n" + payload)
                _SPECTRUM_ACTIVE = True
            raw.flush()
            _SPECTRUM_LAST_LEN = max(len(payload), _SPECTRUM_LAST_LEN)
        except Exception:
            pass


class _NullStream:
    """No-op stream used when PyInstaller runs with NOVA_CONSOLE=0 (no console)."""

    encoding = "utf-8"

    def write(self, data):
        return len(data) if data is not None else 0

    def flush(self):
        return None

    def isatty(self):
        return False


class _SpectrumAwareStream:
    """Stdout proxy that removes the live meter before any normal write."""

    def __init__(self, stream):
        object.__setattr__(self, "_nova_raw", stream)

    def write(self, data):
        raw = self._nova_raw
        if raw is None:
            return len(data) if data is not None else 0
        if data and not (isinstance(data, str) and data.startswith("\r")):
            with _SPECTRUM_LOCK:
                _spectrum_clear_locked(self)
        return raw.write(data)

    def flush(self):
        raw = self._nova_raw
        return None if raw is None else raw.flush()

    def __getattr__(self, name):
        raw = self._nova_raw
        if raw is None:
            raise AttributeError(name)
        return getattr(raw, name)


def _install_spectrum_stream_guard() -> None:
    if sys.stdout is None:
        sys.stdout = _NullStream()
    elif not isinstance(sys.stdout, _SpectrumAwareStream):
        sys.stdout = _SpectrumAwareStream(sys.stdout)
    if sys.stderr is None:
        sys.stderr = _NullStream()


def log(msg: str, icon: str = "✨") -> None:
    ts = time.strftime("%H:%M:%S")
    _clear_spectrum_line()
    print(f"\n[{ts}] {icon} [LAUNCHER] {msg}", flush=True)


def _is_placeholder(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    return any(marker in v for marker in _PLACEHOLDER_MARKERS)


def load_env_files() -> None:
    if BUNDLE_DIR not in sys.path:
        sys.path.insert(0, BUNDLE_DIR)
    try:
        from security_vault import (
            get_or_create_device_id,
            harden_directory_acl,
            load_vault_secrets,
            migrate_plaintext_env_secrets,
            refresh_windows_env,
        )

        harden_directory_acl(DATA_DIR)
        refresh_windows_env()
        if IS_FROZEN:
            migrate_plaintext_env_secrets(os.path.join(DATA_DIR, ".env"), data_dir=DATA_DIR)
        for k, v in load_vault_secrets(data_dir=DATA_DIR).items():
            if k and not _is_placeholder(v) and _is_placeholder(os.environ.get(k, "")):
                os.environ[k] = v
        if not os.environ.get("NOVA_ROOM"):
            dev_id = get_or_create_device_id(DATA_DIR)
            os.environ["NOVA_ROOM"] = f"nova-{dev_id}"
            os.environ.setdefault("NOVA_AGENT_NAME", f"nova-agent-{dev_id}")
    except Exception:
        pass

    candidates = [
        os.path.join(EXE_DIR, ".env"),
        os.path.join(DATA_DIR, ".env"),
        os.path.join(EXE_DIR, "livekit.env"),
        os.path.join(BUNDLE_DIR, "livekit.env"),
        os.path.join(BUNDLE_DIR, ".env"),
        os.path.join(PROJECT_DIR, ".env"),
    ]
    seen = set()
    for path in candidates:
        if not path or path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, val = line.partition("=")
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key and not _is_placeholder(val) and _is_placeholder(os.environ.get(key, "")):
                        os.environ[key] = val
        except OSError:
            pass


_APP_MUTEX_HANDLE = None


def _acquire_app_mutex() -> None:
    """Register a Windows named mutex so the installer detects running instances."""
    global _APP_MUTEX_HANDLE
    if os.name != "nt":
        return
    try:
        import ctypes

        _APP_MUTEX_HANDLE = ctypes.windll.kernel32.CreateMutexW(None, False, "NovaVoiceAssistantAppMutex")
    except Exception:
        pass


def _pick_port(host: str, preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 20)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return preferred


def _missing_agent_credentials() -> list[str]:
    needed = ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "GOOGLE_API_KEY")
    return [k for k in needed if _is_placeholder(os.environ.get(k, ""))]


def _has_agent_credentials() -> bool:
    return len(_missing_agent_credentials()) == 0


class AgentSupervisor:
    """Starts, monitors, and cleanly restarts the Nova agent worker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._logf = None
        self._stopping = False
        self._last_error: str | None = None
        self._status = "idle"
        self._restarts = 0
        self._watcher_started = False

    def start_or_restart(self) -> None:
        try:
            from security_vault import refresh_windows_env

            refresh_windows_env()
        except Exception:
            pass
        with self._lock:
            self._stop_locked()
            self._restarts = 0
            self._last_error = None
            missing = _missing_agent_credentials()
            if missing:
                self._status = "needs_setup"
                log(
                    f"Setup pending — missing: {', '.join(missing)}. "
                    "Add GOOGLE_API_KEY in Windows Environment Variables or UI Settings -> Save & Re-check.",
                    icon="⏳",
                )
                return
            self._spawn_locked()
            if not self._watcher_started:
                self._watcher_started = True
                threading.Thread(target=self._watch_loop, daemon=True).start()

    def _clear_spectrum_line(self) -> None:
        _clear_spectrum_line()

    def _pump_agent_output(self, proc: subprocess.Popen, logf) -> None:
        try:
            assert proc.stdout is not None
            for raw_line in iter(proc.stdout.readline, ""):
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                if line.startswith("[SPECTRUM]"):
                    payload = line[len("[SPECTRUM]"):].strip()
                    try:
                        is_tty = bool(sys.stdout.isatty())
                    except Exception:
                        is_tty = False
                    if payload and is_tty:
                        _write_spectrum_line(payload)
                    continue
                try:
                    logf.write(line + "\n")
                    logf.flush()
                except Exception:
                    pass
                low = line.lower()
                if "registered worker" in low or "nova is live" in low:
                    self._status = "live"
                ts = time.strftime("%H:%M:%S")
                self._clear_spectrum_line()
                if any(tag in line for tag in ("[CHAT ", "[TOOL]", "[CONTROL]", "💬", "🧑", "🤖", "🛠️")):
                    print(f"\n{line}", flush=True)
                elif any(tok in low for tok in ("error", "exception", "traceback", "failed", "critical")):
                    sys.stderr.write(f"\n[{ts}] ❌ [AGENT ERROR] {line}\n")
                    sys.stderr.flush()
                elif "registered worker" in low:
                    print(f"\n[{ts}] 🟢 [AGENT] Worker registered & LIVE on LiveKit Cloud!", flush=True)
                elif "nova is live" in low:
                    print(f"\n[{ts}] 🎙️ [AGENT] {line}", flush=True)
                else:
                    print(f"[{ts}] 🚀 [AGENT] {line}", flush=True)
        except Exception:
            pass
        finally:
            self._clear_spectrum_line()
            try:
                logf.close()
            except Exception:
                pass

    def _spawn_locked(self) -> None:
        os.makedirs(LOG_DIR, exist_ok=True)
        log_path = os.path.join(LOG_DIR, "agent.log")
        logf = open(log_path, "a", encoding="utf-8", errors="replace")
        logf.write(f"\n===== agent start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        logf.flush()
        self._logf = logf

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        if IS_FROZEN:
            cmd = [sys.executable, "--role", "agent"]
            cwd = BUNDLE_DIR
        else:
            cmd = [sys.executable, os.path.join(PROJECT_DIR, "agent.py"), "start"]
            cwd = PROJECT_DIR

        log(f"Starting Nova Voice worker (live terminal + log -> {log_path})", icon="🚀")
        proc_env = os.environ.copy()
        proc_env["PYTHONUNBUFFERED"] = "1"
        proc_env["PYTHONIOENCODING"] = "utf-8"
        self._proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        self._status = "running"
        threading.Thread(target=self._pump_agent_output, args=(self._proc, logf), daemon=True).start()

    def _watch_loop(self) -> None:
        healthy_since: float | None = None
        while not self._stopping:
            time.sleep(2.0)
            wait_s = 0.0
            with self._lock:
                if self._stopping:
                    break
                if self._proc is None:
                    healthy_since = None
                    continue
                code = self._proc.poll()
                if code is None:
                    if healthy_since is None:
                        healthy_since = time.monotonic()
                    elif self._restarts > 0 and time.monotonic() - healthy_since >= 60.0:
                        self._restarts = 0
                    continue
                healthy_since = None
                self._last_error = f"Agent exited with code {code}"
                if _has_agent_credentials() and self._restarts < 5:
                    self._restarts += 1
                    log(f"Agent exited ({code}); restarting attempt {self._restarts}/5...")
                    self._status = "restarting"
                    wait_s = min(2 * self._restarts, 6)
                else:
                    self._status = "error"
            if wait_s > 0:
                time.sleep(wait_s)
                with self._lock:
                    if not self._stopping and (self._proc is None or self._proc.poll() is not None):
                        self._spawn_locked()

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            if not _has_agent_credentials():
                st = "needs_setup"
            elif running:
                st = "live" if self._status == "live" else "running"
            else:
                st = self._status
            return {
                "running": running,
                "status": st,
                "error": self._last_error,
            }

    def _stop_locked(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            _kill_tree(self._proc)
        self._proc = None
        if self._logf is not None:
            try:
                self._logf.close()
            except Exception:
                pass
            self._logf = None

    def shutdown(self) -> None:
        self._stopping = True
        with self._lock:
            self._stop_locked()
            self._status = "stopped"


def start_server(host: str, port: int, supervisor: AgentSupervisor):
    if BUNDLE_DIR not in sys.path:
        sys.path.insert(0, BUNDLE_DIR)
    os.environ["HOST"] = host
    os.environ["PORT"] = str(port)
    os.environ["NO_BROWSER"] = "1"
    os.environ["NOVA_BRIDGE_URL"] = f"http://{host}:{port}"
    import token_server as ts

    ts.HOST = host
    ts.PORT = port
    ts.set_agent_hooks(status_fn=supervisor.status, restart_fn=supervisor.start_or_restart)
    ts.run_in_thread(host, port)
    return ts


def wait_for_server(host: str, port: int, timeout: float = 8.0) -> bool:
    url = f"http://{host}:{port}/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def run_agent_role() -> None:
    """Entered when frozen exe is launched as `NovaAssistant.exe --role agent`."""
    sys.argv = ["agent.py", "start"]
    if BUNDLE_DIR not in sys.path:
        sys.path.insert(0, BUNDLE_DIR)
    import runpy

    agent_path = os.path.join(BUNDLE_DIR, "agent.py")
    try:
        runpy.run_path(agent_path, run_name="__main__")
    except FileNotFoundError:
        runpy.run_module("agent", run_name="__main__")


def find_app_browser() -> tuple[str | None, str]:
    """Locate Chrome first, then Microsoft Edge (pre-installed on Windows 10/11)."""
    cands: list[tuple[str, str]] = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            cands.append((os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"), "Chrome"))
            cands.append((os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"), "Edge"))

    if os.name == "nt":
        try:
            import winreg

            for exe_name, label in (("chrome.exe", "Chrome"), ("msedge.exe", "Edge")):
                for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(
                            hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
                        ) as k:
                            val, _ = winreg.QueryValueEx(k, None)
                            if val:
                                cands.append((val, label))
                    except OSError:
                        pass
        except Exception:
            pass

    for path, label in cands:
        if path and os.path.isfile(path):
            return path, label
    return None, ""


def _is_first_run(cli_first_run: bool = False) -> bool:
    if cli_first_run:
        return True
    done_env = os.environ.get("NOVA_TOUR_DONE", "").strip().lower()
    if done_env in ("1", "true", "yes"):
        return False
    return not os.path.isfile(os.path.join(DATA_DIR, "setup_complete"))


def launch_desktop_window(host: str, port: int, room: str, identity: str, first_run: bool = False):
    setup_qs = "&setup=1" if first_run else ""
    url = (
        f"http://{host}:{port}/ultron?autoconnect=1{setup_qs}"
        f"&room={quote(room, safe='')}&identity={quote(identity, safe='')}"
    )
    browser_exe, browser_name = find_app_browser()
    profile = os.path.join(DATA_DIR, f"{browser_name.lower() or 'browser'}-profile")
    os.makedirs(profile, exist_ok=True)

    if not browser_exe:
        log("Chrome/Edge not found — opening default browser (mic prompt may appear).")
        import webbrowser

        webbrowser.open(url)
        return None

    args = [
        browser_exe,
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--autoplay-policy=no-user-gesture-required",
        "--use-fake-ui-for-media-stream",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        "--start-maximized",
        "--disable-features=Translate,MediaRouter",
    ]
    log(f"Opening {browser_name} UI window -> {url}", icon="🌐")
    return subprocess.Popen(args)


def orchestrate(cli_first_run: bool = False) -> None:
    _install_spectrum_stream_guard()
    _acquire_app_mutex()
    # Share a single ephemeral IPC token between token_server and spawned agent worker.
    os.environ.setdefault("NOVA_IPC_TOKEN", secrets.token_urlsafe(32))
    host = os.environ.get("HOST", "127.0.0.1")
    preferred_port = int(os.environ.get("PORT", "8787"))
    port = _pick_port(host, preferred_port)
    room = os.environ.get("NOVA_ROOM", "nova-room")
    identity = os.environ.get("NOVA_IDENTITY", os.environ.get("USER_NAME", "operator") or "operator")

    print("=" * 70, flush=True)
    print("  🚀 NOVA VOICE ASSISTANT  —  Built by Sachin", flush=True)
    print("  🌐 UI: Chrome / Browser App   |   🖥️ Terminal: Live Chats, UI Changes & Logs", flush=True)
    print("=" * 70, flush=True)

    supervisor = AgentSupervisor()
    browser_proc = None
    ts_mod = None
    win32_shell = None
    quit_event = threading.Event()

    def reopen_window():
        nonlocal browser_proc
        if browser_proc is None or browser_proc.poll() is not None:
            browser_proc = launch_desktop_window(host, port, room, identity)

    def shutdown(*_):
        log("shutting down…")
        quit_event.set()
        if win32_shell:
            win32_shell.stop()
        if browser_proc and browser_proc.poll() is None:
            try:
                browser_proc.terminate()
            except Exception:
                pass
        if ts_mod and getattr(ts_mod, "HUB", None) and ts_mod.HUB.loop and ts_mod.HUB.loop.is_running():
            try:
                import asyncio

                from Tools.local_rag_tool import stop_rag_watcher
                from Tools.remote_bridge import remote_bridge

                loop = ts_mod.HUB.loop
                try:
                    same_loop = asyncio.get_running_loop() is loop
                except RuntimeError:
                    same_loop = False
                if same_loop:
                    loop.create_task(remote_bridge.stop())
                else:
                    fut = asyncio.run_coroutine_threadsafe(remote_bridge.stop(), loop)
                    fut.result(timeout=2.0)
                stop_rag_watcher()
            except Exception:
                pass
        supervisor.shutdown()

    signal.signal(signal.SIGINT, lambda *_: (shutdown(), sys.exit(0)))
    try:
        signal.signal(signal.SIGTERM, lambda *_: (shutdown(), sys.exit(0)))
    except Exception:
        pass

    try:
        ts_mod = start_server(host, port, supervisor)
        wait_for_server(host, port)

        try:
            from win32_overlay import NativeWin32Shell

            icon_cand = os.path.join(PROJECT_DIR, "assets", "icon_nova.ico")
            win32_shell = NativeWin32Shell(
                icon_path=icon_cand if os.path.isfile(icon_cand) else None,
                on_open_ultron=reopen_window,
                on_toggle_wake=lambda v: ts_mod.HUB.broadcast_sync({"type": "tray_toggle", "key": "wakeWord", "value": v}),
                on_toggle_private_voice=lambda v: ts_mod.HUB.broadcast_sync({"type": "tray_toggle", "key": "privateVoice", "value": v}),
                on_toggle_pilot=lambda v: ts_mod.HUB.broadcast_sync({"type": "tray_toggle", "key": "pilot", "value": v}),
                on_support=lambda: (reopen_window(), ts_mod.HUB.broadcast_sync({"type": "open_support"})),
                on_quit=shutdown,
            )
            ts_mod.set_agent_hooks(win32_shell=win32_shell, open_window_fn=reopen_window, quit_fn=shutdown)
            win32_shell.start()
        except Exception as exc:
            log(f"Native Win32 overlay skipped: {exc}")

        supervisor.start_or_restart()
        first_run = _is_first_run(cli_first_run)
        launch_t = time.monotonic()
        browser_proc = launch_desktop_window(host, port, room, identity, first_run=first_run)
        ui_url = (
            f"http://{host}:{port}/ultron?autoconnect=1"
            f"{'&setup=1' if first_run else ''}"
            f"&room={quote(room, safe='')}&identity={quote(identity, safe='')}"
        )
        log(f"UI Active -> {ui_url}", icon="🌐")

        if browser_proc is not None:
            log("Live terminal ready — streaming voice & text chats, UI changes, tools, and errors.", icon="🟢")
            log("Closing the browser UI window will automatically close this terminal.", icon="👋")
            while not quit_event.is_set():
                if browser_proc.poll() is not None:
                    # Chrome can hand off to an existing Chrome process within 4s;
                    # in that case rely on token_server's /ui/closing & WS disconnect watchdog.
                    if time.monotonic() - launch_t < 4.0:
                        log("Browser attached to main Chrome window; monitoring active UI tab for auto-close.", icon="🔗")
                        browser_proc = None
                    else:
                        log("Browser UI window closed — shutting down NovaVoiceAssistant...", icon="👋")
                        break
                time.sleep(0.35)
        else:
            log("Monitoring browser UI session. Close browser tab/window or Ctrl+C to exit.", icon="🌐")
            while not quit_event.is_set():
                time.sleep(0.35)
    except KeyboardInterrupt:
        pass
    finally:
        shutdown()


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> None:
    load_env_files()
    if "--role" in sys.argv:
        i = sys.argv.index("--role")
        role = sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
        if role == "agent":
            run_agent_role()
            return
    orchestrate(cli_first_run="--first-run" in sys.argv)


if __name__ == "__main__":
    main()
