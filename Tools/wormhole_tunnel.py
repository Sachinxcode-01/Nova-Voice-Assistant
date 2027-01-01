"""Wormhole Tunnel — expose a local localhost port to the web via cloudflared.

Zero-account public HTTPS tunnels (trycloudflare.com). Every tunnel opening is
gated by safety_gate.require_confirmation because exposing a local server to
the public internet is a real security decision.

Handles missing cloudflared.exe gracefully (winget install instructions
instead of a crash), tracks active tunnels so re-opening the same port returns
the existing URL, and shuts every tunnel down when Nova exits via atexit.
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

import pyperclip
from livekit.agents import function_tool

from safety_gate import require_confirmation

logger = logging.getLogger("nova.wormhole_tunnel")

_URL_RE = re.compile(r"https://[A-Za-z0-9-]+\.trycloudflare\.com")
_START_TIMEOUT_S = 15.0

_ACTIVE_TUNNELS: dict[int, dict] = {}
_TUNNELS_LOCK = threading.Lock()
_SHUTDOWN_HOOK_REGISTERED = False

_CLOUDFLARED_MISSING_MSG = (
    "❌ cloudflared not found.\n"
    "Install it once:    winget install Cloudflare.cloudflared\n"
    "Or place cloudflared.exe at: %LOCALAPPDATA%\\NovaVoiceAssistant\\bin\\cloudflared.exe"
)


def _bin_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovaVoiceAssistant" / "bin"


def _find_cloudflared() -> Optional[str]:
    """Locate cloudflared.exe on PATH or in Nova's local bin folder."""
    for name in ("cloudflared.exe", "cloudflared"):
        found = shutil.which(name)
        if found:
            return found
    bundled = _bin_dir() / "cloudflared.exe"
    if bundled.is_file():
        return str(bundled)
    return None


def _ensure_shutdown_hook() -> None:
    """Register an atexit hook so every tunnel terminates when Nova exits."""
    global _SHUTDOWN_HOOK_REGISTERED
    if _SHUTDOWN_HOOK_REGISTERED:
        return
    try:
        atexit.register(_shutdown_all_tunnels)
        _SHUTDOWN_HOOK_REGISTERED = True
    except Exception as exc:
        logger.debug("could not register wormhole shutdown hook: %s", exc)


def _stop_process(proc: Optional[subprocess.Popen]) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    # taskkill /T /F also pulls down cloudflared's child processes on Windows.
    if os.name == "nt" and proc.pid:
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


def _shutdown_all_tunnels() -> None:
    with _TUNNELS_LOCK:
        targets = list(_ACTIVE_TUNNELS.values())
        _ACTIVE_TUNNELS.clear()
    for entry in targets:
        _stop_process(entry.get("process"))


def _pump_stream(stream, out_queue: "queue.Queue[str]") -> None:
    """Push decoded lines from a subprocess stream into a queue."""
    try:
        for line in iter(stream.readline, b""):
            out_queue.put(line.decode("utf-8", "replace"))
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


@function_tool()
async def open_wormhole(port: int) -> str:
    """Expose localhost:<port> to a public HTTPS URL via cloudflared.

    Args:
        port: Local port the dev server is already listening on (e.g. 3000).

    Returns:
        The public trycloudflare.com URL (copied to the clipboard), or a
        refusal / error message.
    """
    try:
        port = int(port)
    except (TypeError, ValueError):
        return "❌ Invalid port number."
    if not (1 <= port <= 65535):
        return "❌ Port must be between 1 and 65535."

    # Safety gate: exposing a local server to the public internet needs consent.
    if not await require_confirmation(
        "open_wormhole",
        f"Expose localhost:{port} to a public HTTPS URL (trycloudflare.com)?",
    ):
        return f"⚠️ Wormhole to port {port} cancelled — not confirmed."

    with _TUNNELS_LOCK:
        entry = _ACTIVE_TUNNELS.get(port)
        if entry is not None and entry.get("process") is not None and entry["process"].poll() is None:
            return (
                f"✅ Tunnel already open for port {port}:\n"
                f"{entry['url']}  →  http://localhost:{port}"
            )
        _ACTIVE_TUNNELS.pop(port, None)

    exe = _find_cloudflared()
    if exe is None:
        return _CLOUDFLARED_MISSING_MSG

    def _start_and_wait() -> tuple[Optional[subprocess.Popen], Optional[str], list[str], Optional[Exception]]:
        try:
            p = subprocess.Popen(
                [exe, "tunnel", "--url", f"http://localhost:{port}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                # Detached console window on Windows — Nova stays windowless.
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except Exception as e:
            return None, None, [], e

        out_queue: queue.Queue[str] = queue.Queue()
        threading.Thread(target=_pump_stream, args=(p.stdout, out_queue), daemon=True).start()
        threading.Thread(target=_pump_stream, args=(p.stderr, out_queue), daemon=True).start()

        found_url: Optional[str] = None
        deadline = time.monotonic() + _START_TIMEOUT_S
        diag: list[str] = []
        while time.monotonic() < deadline:
            if p.poll() is not None and out_queue.empty():
                break
            try:
                line = out_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            diag.append(line.strip())
            match = _URL_RE.search(line)
            if match:
                found_url = match.group(0)
                break
        return p, found_url, diag, None

    proc, url, diagnostic, start_err = await asyncio.to_thread(_start_and_wait)
    if start_err is not None:
        if isinstance(start_err, FileNotFoundError):
            return _CLOUDFLARED_MISSING_MSG
        return f"❌ Failed to start cloudflared: {start_err}"
    assert proc is not None

    if url is None:
        _stop_process(proc)
        tail = "\n".join(diagnostic[-5:]) if diagnostic else "<no output from cloudflared>"
        return (
            f"❌ cloudflared did not return a public URL within {_START_TIMEOUT_S}s.\n{tail}"
        )

    _ensure_shutdown_hook()
    entry = {"process": proc, "url": url, "port": port, "started_at": time.time()}
    with _TUNNELS_LOCK:
        _ACTIVE_TUNNELS[port] = entry

    try:
        pyperclip.copy(url)
        clipboard_note = " (copied to clipboard)"
    except Exception as exc:
        logger.debug("could not copy wormhole URL to clipboard: %s", exc)
        clipboard_note = ""

    return (
        f"✅ Wormhole open: {url} → http://localhost:{port}{clipboard_note}\n"
        f"Say 'close wormhole port {port}' to shut it down; all tunnels close when Nova exits."
    )


@function_tool()
async def close_wormhole(port: int = 0) -> str:
    """Close a specific tunnel, or every active tunnel when port == 0."""
    with _TUNNELS_LOCK:
        if port == 0:
            targets = list(_ACTIVE_TUNNELS.items())
            _ACTIVE_TUNNELS.clear()
        else:
            entry = _ACTIVE_TUNNELS.pop(port, None)
            targets = [(port, entry)] if entry is not None else []

    if not targets:
        where = "tunnels" if port == 0 else f"tunnel on port {port}"
        return f"⚠️ No active {where} to close."

    stopped = []
    for p, entry in targets:
        _stop_process(entry.get("process"))
        stopped.append(str(p))

    return (
        f"🔒 Closed {'tunnels' if len(stopped) > 1 else 'tunnel'} for port"
        + ("s" if len(stopped) > 1 else "")
        + f": {', '.join(stopped)}."
    )


@function_tool()
async def list_wormholes() -> str:
    """List all active tunnels with their public URLs and uptime."""
    with _TUNNELS_LOCK:
        tunnels = sorted(_ACTIVE_TUNNELS.items())
    if not tunnels:
        return "🕳️ No active wormhole tunnels."
    lines = [f"🕳️ Active wormhole tunnels ({len(tunnels)}):"]
    now = time.time()
    for port, entry in tunnels:
        url = entry.get("url", "<starting…>")
        age = int(now - float(entry.get("started_at", now)))
        lines.append(f"  • localhost:{port} → {url}  (up {age}s)")
    return "\n".join(lines)


if __name__ == "__main__":
    print(_CLOUDFLARED_MISSING_MSG)
