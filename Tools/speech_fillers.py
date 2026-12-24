"""Local Leda-voice micro-filler playback module (`assets/fillers/<category>/*.wav`).

Plays pre-generated `.wav` clips created by `scripts/generate_fillers.py`
non-blocking via `winsound` on Windows (and delegates to `Tools.thinking_filler`
for shared category lookup/fallback when a category folder is empty).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional

logger = logging.getLogger("nova.speech_fillers")

_ROOT = Path(__file__).resolve().parent.parent
FILLERS_DIR = _ROOT / "assets" / "fillers"

_LOCK = threading.Lock()
_IDX: dict[str, int] = {}
_LAST_AT: float = -1e9


def list_filler_clips(category: str = "general", *, base_dir: Optional[Path] = None) -> List[Path]:
    """Return sorted `.wav` clips available for `category`."""
    root = FILLERS_DIR if base_dir is None else Path(base_dir)
    folder = root / (category or "general").strip().lower()
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.wav") if p.is_file() and p.stat().st_size > 44)


def pick_filler_clip(
    category: str = "general",
    *,
    lang: str = "",
    base_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Select the next rotating `.wav` clip for `category` (prefers `lang` subfolder when present)."""
    root = FILLERS_DIR if base_dir is None else Path(base_dir)
    cat = (category or "general").strip().lower()
    lang_code = (lang or "").strip().lower()[:2]
    clips: List[Path] = []
    cache_key = cat
    if lang_code and (root / lang_code).is_dir():
        lang_root = root / lang_code
        clips = list_filler_clips(cat, base_dir=lang_root)
        if clips:
            cache_key = f"{lang_code}:{cat}"
        elif cat != "general":
            clips = list_filler_clips("general", base_dir=lang_root)
            if clips:
                cache_key = f"{lang_code}:general"
    if not clips:
        clips = list_filler_clips(cat, base_dir=root)
        if not clips and cat != "general":
            cat = "general"
            clips = list_filler_clips(cat, base_dir=root)
        cache_key = cat
    if not clips:
        return None
    with _LOCK:
        idx = _IDX.get(cache_key, 0)
        chosen = clips[idx % len(clips)]
        _IDX[cache_key] = idx + 1
        return chosen


def _play_wav_async(path: Path) -> None:
    if sys.platform != "win32":
        return
    try:
        import winsound

        winsound.PlaySound(
            str(path),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
        )
    except Exception as exc:
        logger.debug("Filler playback failed for %s: %s", path.name, exc)


def play_filler(
    category: str = "general",
    *,
    lang: str = "",
    base_dir: Optional[Path] = None,
    cooldown_s: float = 2.0,
    player: Optional[Callable[[Path], None]] = None,
) -> Optional[Path]:
    """Play a rotating pre-generated Leda `.wav` clip without blocking."""
    if os.getenv("NOVA_SPEECH_FILLERS", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    now = time.monotonic()
    global _LAST_AT
    with _LOCK:
        if cooldown_s > 0.0 and (now - _LAST_AT) < cooldown_s:
            return None
        _LAST_AT = now

    clip = pick_filler_clip(category, lang=lang, base_dir=base_dir)
    if clip is None:
        return None
    if player is not None:
        player(clip)
        return clip
    threading.Thread(
        target=_play_wav_async,
        args=(clip,),
        name=f"nova-filler-{category}",
        daemon=True,
    ).start()
    return clip


def stop_filler() -> None:
    """Immediately stop any active `.wav` filler playback."""
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass


class ZeroLatencyFiller:
    """Stateful wrapper providing cooldown-guarded async filler playback and interrupt."""

    def __init__(self, *, cooldown_s: float = 2.0, base_dir: Optional[Path] = None) -> None:
        self._cooldown_s = max(0.0, float(cooldown_s))
        self._base_dir = base_dir
        self._lock = threading.Lock()
        self._last_at: float = -1e9
        self._interrupted = False

    def play_async(
        self,
        category: str = "general",
        *,
        lang: str = "",
        now: Optional[float] = None,
        player: Optional[Callable[[Path], None]] = None,
    ) -> Optional[Path]:
        if os.getenv("NOVA_SPEECH_FILLERS", "1").strip().lower() in ("0", "false", "no", "off"):
            return None
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._cooldown_s > 0.0 and (ts - self._last_at) < self._cooldown_s:
                return None
            self._last_at = ts
            self._interrupted = False

        clip = pick_filler_clip(category, lang=lang, base_dir=self._base_dir)
        if clip is None:
            return None
        if player is not None:
            player(clip)
            return clip
        threading.Thread(
            target=_play_wav_async,
            args=(clip,),
            name=f"nova-filler-{category}",
            daemon=True,
        ).start()
        return clip

    def interrupt(self) -> None:
        with self._lock:
            self._interrupted = True
        stop_filler()

    @property
    def interrupted(self) -> bool:
        with self._lock:
            return self._interrupted


zero_latency_filler = ZeroLatencyFiller()
