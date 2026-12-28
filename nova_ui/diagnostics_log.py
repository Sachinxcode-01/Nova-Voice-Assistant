#!/usr/bin/env python3
"""
Rotating, redacted diagnostics logger with an in-memory searchable ring buffer.

All log messages pass through ``Tools.nova_store.redact`` (with a defensive
fallback regex redactor if imported standalone) before hitting disk or the UI.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MiB per file
BACKUP_COUNT = 5
RING_CAPACITY = 2000

_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

_FALLBACK_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"(?i)['\"]?(api[_-]?key|token|secret|password|passwd|app_pass)['\"]?\s*[:=]\s*['\"]?[^\s'\",}]{4,}"),
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._-]{12,}"),
)

_REDACT_CACHE: dict[str, Any] = {"loaded": False, "fn": None}


def _load_redact_fn():
    if _REDACT_CACHE["loaded"]:
        return _REDACT_CACHE["fn"]
    _REDACT_CACHE["loaded"] = True
    try:
        from Tools.nova_store import redact as store_redact

        _REDACT_CACHE["fn"] = store_redact
    except Exception:
        _REDACT_CACHE["fn"] = None
    return _REDACT_CACHE["fn"]


def redact_text(text: str) -> str:
    """Redact API keys, tokens, passwords, and env secret values from log text."""
    s = str(text or "")
    if not s:
        return ""
    store_redact = _load_redact_fn()
    if store_redact is not None:
        try:
            s = store_redact(s)
        except Exception:
            pass
    for pat in _FALLBACK_PATTERNS:
        s = pat.sub("[hidden]", s)
    return s


def get_log_dir() -> Path:
    data_dir = os.environ.get("NOVA_DATA_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "NovaVoiceAssistant",
    )
    return Path(data_dir) / "logs"


class _RedactingRotatingHandler(RotatingFileHandler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = redact_text(self.format(record))
            stream = self.stream
            if stream is None:
                self.stream = self._open()
                stream = self.stream
            if self.shouldRollover(record):
                self.doRollover()
                stream = self.stream
            stream.write(msg + self.terminator)
            self.flush()
        except Exception:
            self.handleError(record)


class DiagnosticsLogHub:
    """Thread-safe rotating file logger + searchable in-memory ring buffer."""

    def __init__(
        self,
        log_dir: Path | None = None,
        *,
        max_bytes: int = MAX_LOG_BYTES,
        backup_count: int = BACKUP_COUNT,
        ring_capacity: int = RING_CAPACITY,
    ) -> None:
        self._lock = threading.Lock()
        self._ring: deque[dict[str, Any]] = deque(maxlen=ring_capacity)
        self._seq = 0
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        self._override_dir = log_dir
        self._handler: _RedactingRotatingHandler | None = None
        self._handler_dir: Path | None = None
        self._logger = logging.getLogger("nova.diagnostics")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False

    def log_dir(self) -> Path:
        return self._override_dir if self._override_dir is not None else get_log_dir()

    def _ensure_handler_locked(self) -> None:
        target_dir = self.log_dir()
        if self._handler is not None and self._handler_dir == target_dir:
            return
        if self._handler is not None:
            try:
                self._logger.removeHandler(self._handler)
                self._handler.close()
            except Exception:
                pass
            self._handler = None
        target_dir.mkdir(parents=True, exist_ok=True)
        log_file = target_dir / "nova_desktop.log"
        handler = _RedactingRotatingHandler(
            str(log_file),
            maxBytes=self._max_bytes,
            backupCount=self._backup_count,
            encoding="utf-8",
            delay=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        self._logger.addHandler(handler)
        self._handler = handler
        self._handler_dir = target_dir

    def record(self, level: str, source: str, message: str) -> dict[str, Any]:
        lvl = (level or "INFO").strip().upper()
        if lvl == "WARN":
            lvl = "WARNING"
        if lvl not in _LEVELS:
            lvl = "INFO"
        src = (source or "CORE").strip().upper()[:24]
        clean_msg = redact_text(message).strip()
        ts_ms = int(time.time() * 1000)
        ts_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts_ms / 1000.0))

        with self._lock:
            self._seq += 1
            entry = {
                "id": self._seq,
                "ts": ts_ms,
                "time": ts_iso,
                "level": lvl,
                "source": src,
                "message": clean_msg,
            }
            self._ring.append(entry)
            try:
                self._ensure_handler_locked()
                if self._handler is not None:
                    line = f"{ts_iso} [{lvl:<7}] [{src}] {clean_msg}"
                    rec = logging.LogRecord("nova.diagnostics", getattr(logging, lvl, logging.INFO), "", 0, line, (), None)
                    self._handler.emit(rec)
            except Exception:
                pass
            return entry

    def query(
        self,
        *,
        q: str = "",
        level: str = "",
        source: str = "",
        limit: int = 250,
    ) -> list[dict[str, Any]]:
        query_low = (q or "").strip().lower()
        lvl_up = (level or "").strip().upper()
        if lvl_up == "WARN":
            lvl_up = "WARNING"
        src_up = (source or "").strip().upper()
        lim = max(1, min(int(limit or 250), RING_CAPACITY))

        with self._lock:
            items = list(self._ring)

        out: list[dict[str, Any]] = []
        for entry in reversed(items):
            if lvl_up and lvl_up != "ALL" and entry["level"] != lvl_up:
                continue
            if src_up and src_up != "ALL" and src_up not in entry["source"]:
                continue
            if query_low:
                hay = f"{entry['source']} {entry['level']} {entry['message']}".lower()
                if query_low not in hay:
                    continue
            out.append(entry)
            if len(out) >= lim:
                break
        return out

    def list_files(self) -> list[dict[str, Any]]:
        d = self.log_dir()
        if not d.is_dir():
            return []
        files: list[dict[str, Any]] = []
        for path in d.glob("*.log*"):
            try:
                if not path.is_file():
                    continue
                st = path.stat()
                files.append(
                    {
                        "name": path.name,
                        "sizeBytes": int(st.st_size),
                        "modifiedAt": int(st.st_mtime * 1000),
                    }
                )
            except OSError:
                continue
        files.sort(key=lambda item: item["modifiedAt"], reverse=True)
        return files

    def rotate_now(self) -> bool:
        with self._lock:
            try:
                self._ensure_handler_locked()
                if self._handler is not None:
                    self._handler.doRollover()
                return True
            except Exception:
                return False

    def clear_ring(self) -> None:
        with self._lock:
            self._ring.clear()

    def close(self) -> None:
        with self._lock:
            if self._handler is not None:
                try:
                    self._logger.removeHandler(self._handler)
                    self._handler.close()
                except Exception:
                    pass
                self._handler = None
                self._handler_dir = None


DIAG_LOG = DiagnosticsLogHub()


def log_diag(level: str, source: str, message: str) -> dict[str, Any]:
    return DIAG_LOG.record(level, source, message)
