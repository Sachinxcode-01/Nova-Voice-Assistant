"""Subtle organic UI sounds for Nova (pure stdlib — zero extra deps).

Generates gentle, low-volume `.wav` cues lazily once into `assets/sounds/`
(or plays your own custom `.wav` if you place one there):
- `chime`: soft bell dyad when Nova notices something / nudges proactively
- `sleep`: gentle descending warm hum/sigh when entering Night Mode
- `wake`: soft ascending two-note chime when exiting Night Mode
- `notice`: mellow single tap for subtle state transitions

Played asynchronously via `winsound` on Windows (cooldown-guarded, muted on
calls, disabled via `NOVA_UI_SOUNDS=0`).
"""

from __future__ import annotations

import logging
import math
import os
import random
import struct
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("nova.ui_sounds")

_ROOT = Path(__file__).resolve().parent.parent
_SOUNDS_DIR = _ROOT / "assets" / "sounds"
_SAMPLE_RATE = 22050
_VALID_CUES = frozenset({"chime", "sleep", "wake", "notice"})

_LOCK = threading.Lock()
_LAST_PLAYED: float = -1e9


def _env_enabled() -> bool:
    return os.getenv("NOVA_UI_SOUNDS", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _cooldown_s() -> float:
    raw = os.getenv("NOVA_UI_SOUND_COOLDOWN_SEC", "1.5").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 1.5


def synthesize_cue_pcm(cue: str, sample_rate: int = _SAMPLE_RATE) -> bytes:
    """Render a soft, organic 16-bit mono PCM waveform for `cue`."""
    kind = cue if cue in _VALID_CUES else "notice"
    rng = random.Random(42)
    frames: list[int] = []

    if kind == "chime":
        dur = 0.45
        n = int(dur * sample_rate)
        for i in range(n):
            t = i / sample_rate
            attack = min(1.0, t / 0.018)
            env = attack * math.exp(-t * 6.2)
            # Soft C5 + G5 bell dyad
            sig = 0.65 * math.sin(2.0 * math.pi * 523.25 * t)
            sig += 0.35 * math.sin(2.0 * math.pi * 783.99 * t)
            frames.append(int(max(-1.0, min(1.0, sig * env * 0.18)) * 32767))
    elif kind == "sleep":
        dur = 0.90
        n = int(dur * sample_rate)
        phase = 0.0
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            # Smooth breath-like envelope with gentle descending warm hum (F4 -> C4)
            env = math.sin(math.pi * p) ** 1.6
            freq = 349.23 + (261.63 - 349.23) * (p ** 0.85)
            phase += 2.0 * math.pi * freq / sample_rate
            hum = 0.72 * math.sin(phase) + 0.16 * math.sin(phase * 0.5)
            # Tiny airy sigh texture
            breath = (rng.random() * 2.0 - 1.0) * 0.08 * math.sin(math.pi * p) ** 2
            frames.append(int(max(-1.0, min(1.0, (hum + breath) * env * 0.15)) * 32767))
    elif kind == "wake":
        dur = 0.48
        n = int(dur * sample_rate)
        for i in range(n):
            t = i / sample_rate
            attack = min(1.0, t / 0.025)
            env = attack * math.exp(-t * 4.8)
            # Gentle ascending fifth C4 -> G4
            f = 261.63 if t < 0.14 else 392.00
            sig = 0.8 * math.sin(2.0 * math.pi * f * t) + 0.2 * math.sin(2.0 * math.pi * (f * 2.0) * t)
            frames.append(int(max(-1.0, min(1.0, sig * env * 0.15)) * 32767))
    else:  # notice
        dur = 0.24
        n = int(dur * sample_rate)
        for i in range(n):
            t = i / sample_rate
            attack = min(1.0, t / 0.012)
            env = attack * math.exp(-t * 11.5)
            sig = math.sin(2.0 * math.pi * 880.0 * t)
            frames.append(int(max(-1.0, min(1.0, sig * env * 0.12)) * 32767))

    return struct.pack(f"<{len(frames)}h", *frames)


def ensure_cue_wav(cue: str, target_dir: Optional[Path] = None) -> Path:
    """Return path to `cue.wav`, generating it gently if missing."""
    kind = cue if cue in _VALID_CUES else "notice"
    folder = _SOUNDS_DIR if target_dir is None else target_dir
    folder.mkdir(parents=True, exist_ok=True)
    wav_path = folder / f"{kind}.wav"
    if not wav_path.exists():
        pcm = synthesize_cue_pcm(kind)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(_SAMPLE_RATE)
            wf.writeframes(pcm)
    return wav_path


def _is_on_call() -> bool:
    try:
        from Tools.proactive_presence import proactive_presence

        return bool(proactive_presence._on_call)
    except Exception:
        return False


def _play_wav_async(path: Path) -> None:
    if sys.platform != "win32":
        return
    try:
        import winsound

        winsound.PlaySound(
            str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        )
    except Exception as exc:
        logger.debug("UI sound playback skipped: %s", exc)


def play_ui_sound(
    cue: str,
    *,
    force: bool = False,
    now: Optional[float] = None,
    player: Optional[Callable[[str, Path], None]] = None,
) -> Optional[Path]:
    """Play a subtle non-blocking UI sound cue; returns WAV path or None if skipped."""
    if not force and not _env_enabled():
        return None
    if not force and _is_on_call():
        return None
    kind = cue if cue in _VALID_CUES else "notice"
    ts = time.monotonic() if now is None else float(now)
    cd = _cooldown_s()
    global _LAST_PLAYED
    with _LOCK:
        if not force and cd > 0.0 and (ts - _LAST_PLAYED) < cd:
            return None
        _LAST_PLAYED = ts

    try:
        wav_path = ensure_cue_wav(kind)
    except Exception as exc:
        logger.debug("UI sound generation failed: %s", exc)
        return None

    if player is not None:
        player(kind, wav_path)
        return wav_path

    threading.Thread(
        target=_play_wav_async,
        args=(wav_path,),
        name="nova-ui-sound",
        daemon=True,
    ).start()
    return wav_path


def _reset_state_for_tests() -> None:
    global _LAST_PLAYED
    with _LOCK:
        _LAST_PLAYED = -1e9
