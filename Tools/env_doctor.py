"""Nova Env & Health Doctor — checks config presence (never values), DB & optional deps."""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import os
import shutil

import httpx
from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, get_db_path, log_action

_REQUIRED_KEYS = ("GOOGLE_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
_OPTIONAL_KEYS = (
    "GROQ_API_KEY",
    "TAVILY_API_KEY",
    "OPENROUTER_API_KEY",
    "GITHUB_USERNAME",
    "GITHUB_TOKEN",
    "GOOGLE_CALENDAR_ICS",
    "GMAIL_ID",
    "APP_PASS",
    "CRICKETDATA_API_KEY",
)
_OPTIONAL_MODULES = ("httpx", "cv2", "mss", "pyperclip", "pytesseract", "playwright", "ollama")
_OPTIONAL_BINARIES = ("git", "ffmpeg", "tesseract")


def _check_db() -> tuple[bool, str]:
    db_path = get_db_path()
    try:
        with _LOCK, contextlib.closing(connect()) as con:
            integrity = str(con.execute("PRAGMA integrity_check").fetchone()[0])
            tables = int(
                con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            )
        return integrity.lower() == "ok", f"{db_path.name}: {integrity} ({tables} tables)"
    except Exception as exc:
        return False, f"{db_path.name}: error ({type(exc).__name__})"


def _check_env_group(keys: tuple[str, ...]) -> list[str]:
    present = [k for k in keys if os.getenv(k, "").strip()]
    missing = [k for k in keys if not os.getenv(k, "").strip()]
    parts = []
    if present:
        parts.append(f"set ({len(present)}): {', '.join(present)}")
    if missing:
        parts.append(f"missing ({len(missing)}): {', '.join(missing)}")
    return parts


async def _check_network_probes() -> list[str]:
    notes: list[str] = []
    ollama_host = (os.getenv("OLLAMA_HOST", "http://localhost:11434") or "").rstrip("/")
    async with httpx.AsyncClient(timeout=4.0) as cli:
        try:
            r = await cli.get(f"{ollama_host}/api/tags")
            notes.append(f"Ollama ({ollama_host}): HTTP {r.status_code}")
        except Exception:
            notes.append(f"Ollama ({ollama_host}): offline")
        try:
            r = await cli.get("https://api.github.com/rate_limit")
            notes.append(f"GitHub API: HTTP {r.status_code}")
        except Exception:
            notes.append("GitHub API: unreachable")
    return notes


@function_tool()
async def run_env_doctor(check_network: bool = False) -> str:
    """Check .env key presence (never prints secrets), DB integrity, and optional dependencies."""
    db_ok, db_msg = await asyncio.to_thread(_check_db)
    req_lines = _check_env_group(_REQUIRED_KEYS)
    opt_lines = _check_env_group(_OPTIONAL_KEYS)
    mods_ok = [m for m in _OPTIONAL_MODULES if importlib.util.find_spec(m) is not None]
    mods_missing = [m for m in _OPTIONAL_MODULES if importlib.util.find_spec(m) is None]
    bins_ok = [b for b in _OPTIONAL_BINARIES if shutil.which(b)]
    bins_missing = [b for b in _OPTIONAL_BINARIES if not shutil.which(b)]

    lines = [
        "Nova Env & Health Doctor:",
        f"- SQLite DB: {'OK' if db_ok else 'FAIL'} — {db_msg}",
        f"- Required keys: {' | '.join(req_lines)}",
        f"- Optional keys: {' | '.join(opt_lines)}",
        f"- Python modules: {len(mods_ok)}/{len(_OPTIONAL_MODULES)} ready"
        + (f" (missing: {', '.join(mods_missing)})" if mods_missing else ""),
        f"- CLI binaries: {len(bins_ok)}/{len(_OPTIONAL_BINARIES)} on PATH"
        + (f" (missing: {', '.join(bins_missing)})" if bins_missing else ""),
    ]
    if check_network:
        for note in await _check_network_probes():
            lines.append(f"- Network: {note}")
    log_action("voice", "run_env_doctor", {"db_ok": db_ok, "net": check_network}, "ok")
    return "\n".join(lines)
