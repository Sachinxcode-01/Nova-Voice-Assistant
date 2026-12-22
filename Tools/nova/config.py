"""Nova configuration: modes, hotkeys, risky keywords and API keys.

Keys come from the environment (``nova/.env`` or the repo ``.env``).
Never hardcode a key in source code.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
except Exception:  # python-dotenv is optional at import time

    def load_dotenv(*_args, **_kwargs):
        return False


NOVA_DIR = Path(__file__).resolve().parent          # Tools/nova
TOOLS_DIR = NOVA_DIR.parent                          # Tools
REPO_ROOT = NOVA_DIR.parents[1]                      # repo root
# Append, do not prepend: Tools/nova must win when the same module name
# exists at the repo root (e.g. root instant_router.py vs Tools/nova/instant_router.py).
for _p in (str(TOOLS_DIR), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.append(_p)

load_dotenv(NOVA_DIR / ".env")
load_dotenv(REPO_ROOT / ".env")
load_dotenv(REPO_ROOT / "nova_ui" / "livekit.env")

# Operating modes.
MODES = ("dry-run", "background", "drive", "guide")

# Hotkeys and timing.
TALK_HOTKEY = "ctrl+space"
KILL_KEY = "esc"
KILL_WINDOW_S = 1.0
TAKEOVER_MOVE_PX = 8
REPEAT_WINDOW_S = 15.0

# Screen pipeline.
SCREEN_WIDTH = 1280
CAPTURE_MONITOR = 1
CHANGE_THRESHOLD = 2.0
THUMB_SIZE = (64, 36)
JPEG_QUALITY = 70
CAPTURE_FPS = 10.0

# Per-app notes.
MAX_NOTE_APPS = 10
MAX_NOTES_PER_APP = 5

# Voice.
SAMPLE_RATE = 16000
WHISPER_MODEL = "base"

# Words that mark an action as destructive or irreversible.
# These need user confirmation before they run.
RISKY_KEYWORDS = (
    "delete",
    "remove",
    "format",
    "erase",
    "wipe",
    "send",
    "submit",
    "publish",
    "pay",
    "buy",
    "purchase",
    "checkout",
    "order",
    "transfer",
    "password",
    "passcode",
    "credential",
    "shutdown",
    "restart",
    "log off",
    "sleep",
    "close",
    "quit",
    "exit",
    "uninstall",
)


@dataclass
class Config:
    mode: str = "background"
    model: str = "gemini-2.5-flash"
    decider_model: str = "gemini-2.5-flash"
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    screen_width: int = SCREEN_WIDTH
    capture_monitor: int = CAPTURE_MONITOR
    change_threshold: float = CHANGE_THRESHOLD
    repeat_window_s: float = REPEAT_WINDOW_S
    # None = use the shared repo store (memory.json "app_notes" via prompts.py).
    notes_path: Optional[Path] = None
    confirm: bool = True
    voice: bool = False
    language: str = ""
    whisper_model: str = WHISPER_MODEL


def load_config(
    *,
    mode: str | None = None,
    model: str | None = None,
    confirm: bool = True,
    voice: bool = False,
) -> Config:
    """Build a Config from the environment and CLI overrides."""
    chosen_mode = (mode or os.getenv("NOVA_MODE", "background")).strip().lower()
    if chosen_mode not in MODES:
        chosen_mode = "background"

    gemini_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
    )
    openrouter_key = (
        os.getenv("OPENROUTER_API_KEY", "").strip()
        or os.getenv("OPENROUTER_KEY", "").strip()
    )

    default_model = "gemini-2.5-flash"
    if not gemini_key and openrouter_key:
        default_model = "google/gemini-2.5-flash-lite"
    chosen_model = (
        model
        or os.getenv("NOVA_PLANNER_MODEL", "")
        or os.getenv("NOVA_MODEL", "")
        or default_model
    ).strip()

    try:
        threshold = float(os.getenv("NOVA_CHANGE_THRESHOLD", str(CHANGE_THRESHOLD)))
    except ValueError:
        threshold = CHANGE_THRESHOLD

    return Config(
        mode=chosen_mode,
        model=chosen_model,
        decider_model=os.getenv("NOVA_DECIDER_MODEL", "gemini-2.5-flash").strip(),
        gemini_api_key=gemini_key,
        openrouter_api_key=openrouter_key,
        openrouter_base_url=os.getenv(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        ).strip(),
        screen_width=SCREEN_WIDTH,
        capture_monitor=CAPTURE_MONITOR,
        change_threshold=threshold,
        repeat_window_s=REPEAT_WINDOW_S,
        notes_path=(
            Path(os.environ["NOVA_NOTES_PATH"])
            if os.getenv("NOVA_NOTES_PATH", "").strip()
            else None
        ),
        confirm=confirm,
        voice=voice,
        language=os.getenv("NOVA_STT_LANGUAGE", "").strip(),
        whisper_model=os.getenv("NOVA_WHISPER_MODEL", WHISPER_MODEL).strip(),
    )
