#!/usr/bin/env python3
# =============================================================================
#  Nova Voice Assistant — Silent Background Desktop Runtime & Supervisor
# -----------------------------------------------------------------------------
#  Phase 17: Zero external browser launches (no Chrome/Edge/webbrowser).
#  1. Loads DPAPI vault + env configuration safely
#  2. Enforces single-instance named mutex on Windows
#  3. Starts the internal aiohttp + WebSocket bridge (token_server.py)
#  4. Supervises the LiveKit Python AI agent worker silently (CREATE_NO_WINDOW)
#  5. Runs the offline wake-word & clap engine (wake_engine.py) locally
#  6. Writes rotating, redacted logs (diagnostics_log.py) with no visible CMD
#  7. Supports graceful shutdown via stdin "QUIT", SIGTERM, or /ui/closing
# =============================================================================

from __future__ import annotations

import multiprocessing
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time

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
DATA_DIR = os.environ.get("NOVA_DATA_DIR") or os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
    APP_NAME,
)
LOG_DIR = os.path.join(DATA_DIR, "logs")

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)
if BUNDLE_DIR not in sys.path:
    sys.path.insert(0, BUNDLE_DIR)

_PLACEHOLDER_MARKERS = (
    "your-project",
    "your-livekit-api-secret",
    "xxxxxxxx",
    "changeme",
    "placeholder",
)


def _configure_utf8_streams() -> None:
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
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_configure_utf8_streams()


class _NullStream:
    """No-op stream used when launched silently with no console window."""

    encoding = "utf-8"

    def write(self, data):
        return len(data) if data is not None else 0

    def flush(self):
        return None

    def isatty(self):
        return False


def _install_silent_stream_guard() -> None:
    if sys.stdout is None:
        sys.stdout = _NullStream()
    if sys.stderr is None:
        sys.stderr = _NullStream()


def log(msg: str, level: str = "INFO", source: str = "LAUNCHER") -> None:
    try:
        from diagnostics_log import log_diag

        log_diag(level, source, msg)
    except Exception:
        pass
    try:
        if sys.stdout is not None and getattr(sys.stdout, "isatty", lambda: False)():
            ts = time.strftime("%H:%M:%S")
            sys.stdout.write(f"[{ts}] [{source}] {msg}\n")
            sys.stdout.flush()
    except Exception:
        pass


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
_ERROR_ALREADY_EXISTS = 183


def acquire_app_mutex(name: str = "NovaVoiceAssistantBackendMutex") -> bool:
    """
    Acquire a Windows named mutex for single-instance enforcement.
    Returns True if this process owns the mutex, False if another instance runs.
    """
    global _APP_MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if k32.GetLastError() == _ERROR_ALREADY_EXISTS:
            k32.CloseHandle(handle)
            return False
        _APP_MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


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


def _silent_creationflags() -> int:
    if os.name != "nt":
        return 0
    return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


class AgentSupervisor:
    """Starts, monitors, logs (redacted & rotating), and restarts the AI agent silently."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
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
                    f"Setup pending — missing: {', '.join(missing)}. Add keys in Settings.",
                    level="WARNING",
                    source="AGENT",
                )
                return
            self._spawn_locked()
            if not self._watcher_started:
                self._watcher_started = True
                threading.Thread(target=self._watch_loop, daemon=True).start()

    def _pump_agent_output(self, proc: subprocess.Popen) -> None:
        try:
            assert proc.stdout is not None
            for raw_line in iter(proc.stdout.readline, ""):
                line = raw_line.rstrip("\r\n")
                if not line or line.startswith("[SPECTRUM]"):
                    continue
                low = line.lower()
                if "registered worker" in low or "nova is live" in low:
                    with self._lock:
                        self._status = "live"
                lvl = (
                    "ERROR"
                    if any(tok in low for tok in ("traceback", "critical", "fatal", "exception:"))
                    or ("error" in low and "no error" not in low)
                    or ("failed" in low and "0 failed" not in low)
                    else "INFO"
                )
                log(line, level=lvl, source="AGENT")
        except Exception:
            pass

    def _spawn_locked(self) -> None:
        os.makedirs(LOG_DIR, exist_ok=True)
        if IS_FROZEN:
            cmd = [sys.executable, "--role", "agent"]
            cwd = BUNDLE_DIR
        else:
            cmd = [sys.executable, os.path.join(PROJECT_DIR, "agent.py"), "start"]
            cwd = PROJECT_DIR

        log("Starting Nova LiveKit AI worker silently in background", source="AGENT")
        proc_env = os.environ.copy()
        proc_env["PYTHONUNBUFFERED"] = "1"
        proc_env["PYTHONIOENCODING"] = "utf-8"
        self._proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=proc_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_silent_creationflags(),
        )
        self._status = "running"
        threading.Thread(target=self._pump_agent_output, args=(self._proc,), daemon=True).start()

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
                    log(
                        f"Agent exited ({code}); restarting attempt {self._restarts}/5",
                        level="WARNING",
                        source="AGENT",
                    )
                    self._status = "restarting"
                    wait_s = min(2 * self._restarts, 6)
                else:
                    self._status = "error"
                    log(self._last_error, level="ERROR", source="AGENT")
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
                "restarts": self._restarts,
                "error": self._last_error,
            }

    def _stop_locked(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            _kill_tree(self._proc)
        self._proc = None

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


def wait_for_server(host: str, port: int, timeout: float = 60.0) -> bool:
    import urllib.request

    probe_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    url = f"http://{probe_host}:{port}/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=1.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def run_agent_role() -> None:
    """Entered when launched as `--role agent`."""
    sys.argv = ["agent.py", "start"]
    if BUNDLE_DIR not in sys.path:
        sys.path.insert(0, BUNDLE_DIR)
    import runpy

    agent_path = os.path.join(BUNDLE_DIR, "agent.py")
    try:
        runpy.run_path(agent_path, run_name="__main__")
    except FileNotFoundError:
        runpy.run_module("agent", run_name="__main__")


def _find_native_shell_exe() -> str | None:
    """Locate the packaged native Tauri desktop executable (never a browser)."""
    candidates = [
        os.path.join(EXE_DIR, "NovaVoiceAssistant.exe"),
        os.path.join(PROJECT_DIR, "nova_ui", "src-tauri", "target", "release", "NovaVoiceAssistant.exe"),
        os.path.join(PROJECT_DIR, "nova_ui", "src-tauri", "target", "release", "nova-ultron-desktop.exe"),
    ]
    self_real = os.path.realpath(sys.executable)
    for cand in candidates:
        if os.path.isfile(cand) and os.path.realpath(cand) != self_real:
            return cand
    return None


def _watch_stdin_shutdown(quit_event: threading.Event, on_quit) -> None:
    """Allows the Tauri parent shell to request graceful shutdown over stdin."""
    try:
        if sys.stdin is None or getattr(sys.stdin, "closed", True):
            return
        for line in iter(sys.stdin.readline, ""):
            cmd = line.strip().upper()
            if cmd in ("QUIT", "EXIT", "SHUTDOWN"):
                log("Received graceful shutdown command from desktop shell")
                on_quit()
                return
            if quit_event.is_set():
                return
    except Exception:
        pass


def orchestrate(*, embedded: bool = False) -> None:
    _install_silent_stream_guard()
    if not embedded and not acquire_app_mutex("NovaVoiceAssistantBackendMutex"):
        log("Backend instance already running; exiting duplicate launcher", level="WARNING")
        return

    os.environ.setdefault("NOVA_IPC_TOKEN", secrets.token_urlsafe(32))
    if embedded:
        os.environ["NOVA_EMBEDDED_DESKTOP"] = "1"
    host = os.environ.get("HOST", "127.0.0.1")
    preferred_port = int(os.environ.get("PORT", "8787"))
    port = preferred_port if embedded else _pick_port(host, preferred_port)

    log(f"Starting Nova silent backend runtime on http://{host}:{port} (embedded={embedded})")

    supervisor = AgentSupervisor()
    ts_mod = None
    quit_event = threading.Event()

    def shutdown(*_):
        if quit_event.is_set():
            return
        log("Shutting down Nova background runtime cleanly")
        quit_event.set()
        # Stop agent worker & wake mic FIRST so nothing is orphaned if remote cleanup is slow.
        if ts_mod is not None:
            try:
                setattr(ts_mod, "_SHUTTING_DOWN", True)
                we = getattr(ts_mod, "WAKE_ENGINE", None)
                if we is not None:
                    we.stop()
            except Exception:
                pass
        supervisor.shutdown()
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
                    fut.result(timeout=1.5)
                stop_rag_watcher()
            except Exception:
                pass

    signal.signal(signal.SIGINT, lambda *_: shutdown())
    try:
        signal.signal(signal.SIGTERM, lambda *_: shutdown())
    except Exception:
        pass

    try:
        ts_mod = start_server(host, port, supervisor)
        if not wait_for_server(host, port, timeout=60.0):
            log("Bridge server health check timed out", level="ERROR")
            shutdown()
            return
        if not embedded:
            ts_mod.set_agent_hooks(quit_fn=shutdown)
        supervisor.start_or_restart()
        log("Nova backend runtime is healthy (zero browser/terminal windows)")

        if embedded:
            # Emit a single machine-readable readiness line for the native Tauri host.
            try:
                sys.stdout.write(f"NOVA_READY port={port}\n")
                sys.stdout.flush()
            except Exception:
                pass
            threading.Thread(
                target=_watch_stdin_shutdown,
                args=(quit_event, shutdown),
                daemon=True,
            ).start()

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
                check=False,
                creationflags=_silent_creationflags(),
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
        if role == "backend":
            orchestrate(embedded=True)
            return
    if "--headless" in sys.argv or "--daemon" in sys.argv:
        orchestrate(embedded=True)
        return

    # If a packaged native desktop shell exists alongside this launcher, run it.
    native_exe = _find_native_shell_exe()
    if native_exe:
        subprocess.Popen([native_exe], creationflags=_silent_creationflags())
        return

    # Otherwise start the silent background backend runtime directly (no browser).
    orchestrate(embedded=False)


if __name__ == "__main__":
    main()
