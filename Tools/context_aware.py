"""Nova context-aware action system.

Learns from user behavior patterns and suggests actions based on:
- Active window / app
- Time of day
- Recent command history
- Voice tone patterns

This module provides:
- Context learning (what the user does in each app)
- Pattern recognition (frequent command sequences)
- Predictive suggestions (what the user likely wants next)
- Smart defaults (pre-fill common actions)
"""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── storage ───────────────────────────────────────────────────────────

_CONTEXT_DIR = Path.home() / "NovaContext"
_CONTEXT_FILE = _CONTEXT_DIR / "context_patterns.json"
_MAX_PATTERNS = 500
_MAX_HISTORY = 200


_CONTEXT_KV_KEY = "context_patterns_v1"


def _load_patterns() -> dict:
    # Prefer unified nova.db; perform one-time migration from legacy JSON file.
    try:
        from Tools.nova_store import kv_get, kv_set

        raw = kv_get(_CONTEXT_KV_KEY)
        if raw:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        if _CONTEXT_FILE.exists():
            legacy = json.loads(_CONTEXT_FILE.read_text(encoding="utf-8"))
            if isinstance(legacy, dict):
                kv_set(_CONTEXT_KV_KEY, json.dumps(legacy, ensure_ascii=False))
                return legacy
    except Exception:
        pass
    try:
        if _CONTEXT_FILE.exists():
            return json.loads(_CONTEXT_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"patterns": [], "app_context": {}, "time_context": {}}


def _save_patterns(data: dict) -> None:
    try:
        from Tools.nova_store import kv_set

        kv_set(_CONTEXT_KV_KEY, json.dumps(data, ensure_ascii=False))
        return
    except Exception:
        pass
    try:
        _CONTEXT_DIR.mkdir(parents=True, exist_ok=True)
        _CONTEXT_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


_APP_ALIASES = (
    ("visual studio code", "VS Code"),
    ("google chrome", "Chrome"),
    ("microsoft edge", "Edge"),
    ("windows terminal", "Terminal"),
    ("powershell", "PowerShell"),
    ("command prompt", "Command Prompt"),
    ("file explorer", "Explorer"),
    ("discord", "Discord"),
    ("telegram", "Telegram"),
    ("spotify", "Spotify"),
    ("vlc media player", "VLC"),
    ("bytune", "ByTune"),
    ("loggy3", "Loggy3"),
    ("notepad", "Notepad"),
    ("excel", "Excel"),
    ("word", "Word"),
    ("powerpoint", "PowerPoint"),
)


def normalize_app_name(window_title: str) -> str:
    """Normalize a noisy desktop window title into a stable application name."""
    raw = " ".join((window_title or "").split()).strip()
    if not raw or raw.lower() == "unknown":
        return "unknown"
    low = raw.lower()
    for needle, label in _APP_ALIASES:
        if needle in low:
            return label
    for sep in (" — ", " - ", " | "):
        if sep in raw:
            tail = raw.rsplit(sep, 1)[-1].strip()
            if tail and len(tail) <= 40:
                return tail
    return raw[:40]

class ContextAwareEngine:
    """Learns user patterns and provides predictive suggestions."""

    def __init__(self):
        self._data = _load_patterns()
        self._recent_commands: deque = deque(maxlen=20)
        self._last_app = ""
        self._last_time = None
        self._session_start = time.time()

    # ── record a command ──────────────────────────────────────────────

    def record_command(self, command: str, app: str = "", success: bool = True) -> None:
        """Record a user command for pattern learning."""
        cmd = command.strip().lower()
        if not cmd:
            return

        # Build context key
        hour = datetime.now().hour
        time_bucket = f"{hour // 4 * 4}-{hour // 4 * 4 + 3}"  # 0-3, 4-7, etc.
        app_key = normalize_app_name(app)

        # Update app context
        app_ctx = self._data.setdefault("app_context", {}).setdefault(app_key, {})
        cmd_count = app_ctx.setdefault("commands", {})
        if not isinstance(cmd_count, dict):
            cmd_count = dict(cmd_count)
            app_ctx["commands"] = cmd_count
        cmd_count[cmd] = cmd_count.get(cmd, 0) + 1

        # Update time context
        time_ctx = self._data.setdefault("time_context", {}).setdefault(time_bucket, {})
        time_cmd_count = time_ctx.setdefault("commands", {})
        if not isinstance(time_cmd_count, dict):
            time_cmd_count = dict(time_cmd_count)
            time_ctx["commands"] = time_cmd_count
        time_cmd_count[cmd] = time_cmd_count.get(cmd, 0) + 1

        # Record full pattern
        pattern = {
            "command": cmd,
            "app": app_key,
            "time_bucket": time_bucket,
            "timestamp": time.time(),
            "success": success,
        }
        patterns = self._data.setdefault("patterns", [])
        patterns.append(pattern)
        if len(patterns) > _MAX_PATTERNS:
            self._data["patterns"] = patterns[-_MAX_PATTERNS:]

        # Update recent commands
        self._recent_commands.append(cmd)

        # Save periodically (every 10 commands)
        if len(self._recent_commands) % 10 == 0:
            _save_patterns(self._data)

    # ── get suggestions ───────────────────────────────────────────────

    def get_suggestions(self, app: str = "", limit: int = 5) -> List[str]:
        """Get suggested commands for the current context."""
        hour = datetime.now().hour
        time_bucket = f"{hour // 4 * 4}-{hour // 4 * 4 + 3}"
        app_key = normalize_app_name(app)

        # Score commands by frequency in current context
        scores: Dict[str, float] = defaultdict(float)

        # App context weight: 0.6
        app_ctx = self._data.get("app_context", {}).get(app_key, {})
        app_cmds = app_ctx.get("commands", {})
        if isinstance(app_cmds, dict):
            for cmd, count in app_cmds.items():
                scores[cmd] += count * 0.6

        # Time context weight: 0.3
        time_ctx = self._data.get("time_context", {}).get(time_bucket, {})
        time_cmds = time_ctx.get("commands", {})
        if isinstance(time_cmds, dict):
            for cmd, count in time_cmds.items():
                scores[cmd] += count * 0.3

        # Recent command boost: 0.1 for commands in recent history
        for cmd in self._recent_commands:
            if cmd in scores:
                scores[cmd] += 0.1

        # Sort and return top suggestions
        sorted_cmds = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return [cmd for cmd, _ in sorted_cmds[:limit]]

    # ── detect patterns (frequent sequences) ──────────────────────────

    def detect_sequences(self, min_freq: int = 3) -> List[Tuple[str, str]]:
        """Detect frequent command sequences (A followed by B)."""
        patterns = self._data.get("patterns", [])
        sequences: Dict[Tuple[str, str], int] = defaultdict(int)

        for i in range(len(patterns) - 1):
            a = patterns[i]["command"]
            b = patterns[i + 1]["command"]
            if a != b:
                sequences[(a, b)] += 1

        # Filter by frequency
        result = [(a, b) for (a, b), count in sequences.items() if count >= min_freq]
        return sorted(result, key=lambda x: sequences[x], reverse=True)[:10]

    # ── predict next command ──────────────────────────────────────────

    def predict_next(self, last_command: str = "") -> Optional[str]:
        """Predict the user's next command based on patterns."""
        normalized = " ".join((last_command or "").split()).strip().lower()
        if not normalized:
            if self._recent_commands:
                normalized = self._recent_commands[-1]
            else:
                return None

        sequences = self.detect_sequences(min_freq=2)
        for (a, b) in sequences:
            if a == normalized:
                return b
        return None

    # ── get smart defaults ────────────────────────────────────────────

    def get_smart_defaults(self, app: str = "") -> Dict[str, Any]:
        """Get smart defaults for the current context."""
        suggestions = self.get_suggestions(app, limit=3)
        prediction = self.predict_next()
        sequences = self.detect_sequences(min_freq=2)

        return {
            "suggestions": suggestions,
            "predicted_next": prediction,
            "frequent_sequences": sequences[:5],
            "session_duration_min": (time.time() - self._session_start) / 60,
        }

    # ── reset ─────────────────────────────────────────────────────────

    def reset(self) -> None:
        """Clear all learned patterns."""
        self._data = {"patterns": [], "app_context": {}, "time_context": {}}
        self._recent_commands.clear()
        _save_patterns(self._data)

    # ── save ──────────────────────────────────────────────────────────

    def save(self) -> None:
        """Persist all learned patterns to disk."""
        _save_patterns(self._data)


# ── global instance ───────────────────────────────────────────────────

context_engine = ContextAwareEngine()


def record_command(command: str, app: str = "", success: bool = True) -> None:
    """Module-level helper."""
    context_engine.record_command(command, app, success)


def get_suggestions(app: str = "", limit: int = 5) -> List[str]:
    """Module-level helper."""
    return context_engine.get_suggestions(app, limit)


def predict_next(last_command: str = "") -> Optional[str]:
    """Module-level helper."""
    return context_engine.predict_next(last_command)


def get_smart_defaults(app: str = "") -> Dict[str, Any]:
    """Module-level helper."""
    return context_engine.get_smart_defaults(app)