"""Zero-dependency procedural soft UI sound cues for Nova.

Auto-generates 4 warm, low-amplitude (~15-20% volume) 16-bit mono WAV files on
first run inside `assets/sounds/cues/` using only stdlib (`wave`, `math`,
`struct`, `os`, `threading`) and plays them non-blocking via `winsound` on
Windows.

- `listen_start.wav`: rising two-note fifth (440 Hz -> 659 Hz, 180 ms)
- `ack_nod.wav`: soft harmonic pop (520 Hz, 90 ms)
- `proactive_tap.wav`: warm marimba-like tap (392 Hz, 140 ms)
- `night_settle.wav`: gentle descending warm chord (440 Hz -> 330 Hz, 350 ms)
"""

from __future__ import annotations

import logging
import math
import os
import struct
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger("nova.sound_cues")

_ROOT = Path(__file__).resolve().parent.parent
CUES_DIR = _ROOT / "assets" / "sounds" / "cues"
_SAMPLE_RATE = 22050
_SETTING_KEY = "sound_cues_enabled"

CUE_NAMES = ("listen_start", "ack_nod", "proactive_tap", "night_settle")
_NON_ESSENTIAL_CUES = frozenset({"ack_nod", "listen_start"})

_LOCK = threading.Lock()
_LAST_PLAYED: dict[str, float] = {}


def is_sound_cues_enabled() -> bool:
    """Return persisted `sound_cues_enabled` preference (defaults to True)."""
    env_override = os.getenv("NOVA_SOUND_CUES_ENABLED", "").strip().lower()
    if env_override in ("0", "false", "no", "off"):
        return False
    try:
        from Tools.nova_store import kv_get

        raw = kv_get(_SETTING_KEY)
        if raw is not None:
            return raw.strip().lower() not in ("0", "false", "no", "off")
    except Exception:
        pass
    return True


def set_sound_cues_enabled(enabled: bool) -> bool:
    """Persist `sound_cues_enabled` in Nova's SQLite settings store."""
    val = bool(enabled)
    from Tools.nova_store import kv_set

    kv_set(_SETTING_KEY, "1" if val else "0")
    return val


def _synthesize_samples(cue_name: str, sample_rate: int = _SAMPLE_RATE, gain: float = 1.0) -> list[int]:
    """Generate smooth, click-free 16-bit mono PCM samples at ~15-20% peak volume."""
    samples: list[int] = []
    if cue_name == "listen_start":
        # Gentle rising two-note fifth (440 Hz -> 659 Hz, 180 ms total)
        dur = 0.18
        split = 0.085
        n = int(dur * sample_rate)
        phase = 0.0
        for i in range(n):
            t = i / sample_rate
            freq = 440.0 if t < split else 659.25
            phase += 2.0 * math.pi * freq / sample_rate
            env = math.sin(math.pi * (t / dur)) ** 0.75
            sig = 0.85 * math.sin(phase) + 0.15 * math.sin(phase * 2.0)
            samples.append(int(max(-1.0, min(1.0, sig * env * 0.18 * gain)) * 32767))
    elif cue_name == "ack_nod":
        # Ultra-subtle soft pop / harmonic (520 Hz, 90 ms)
        dur = 0.09
        n = int(dur * sample_rate)
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            env = math.sin(math.pi * p) ** 1.2 * math.exp(-p * 2.2)
            sig = 0.8 * math.sin(2.0 * math.pi * 520.0 * t) + 0.2 * math.sin(2.0 * math.pi * 1040.0 * t)
            samples.append(int(max(-1.0, min(1.0, sig * env * 0.16 * gain)) * 32767))
    elif cue_name == "proactive_tap":
        # Warm, soft marimba-like tap (392 Hz, 140 ms)
        dur = 0.14
        n = int(dur * sample_rate)
        for i in range(n):
            t = i / sample_rate
            attack = min(1.0, t / 0.008)
            fade_out = min(1.0, max(0.0, (dur - t) / 0.025))
            env = attack * fade_out * math.exp(-t * 16.0)
            # Marimba-like 1:4 overtone decays faster than fundamental
            sig = 0.82 * math.sin(2.0 * math.pi * 392.0 * t) + 0.18 * math.sin(
                2.0 * math.pi * 1568.0 * t
            ) * math.exp(-t * 36.0)
            samples.append(int(max(-1.0, min(1.0, sig * env * 0.20 * gain)) * 32767))
    else:  # night_settle
        # Gentle descending warm chord (440 Hz -> 330 Hz, 350 ms)
        dur = 0.35
        n = int(dur * sample_rate)
        phase = 0.0
        for i in range(n):
            t = i / sample_rate
            p = t / dur
            env = math.sin(math.pi * p) ** 1.35
            freq = 440.0 + (330.0 - 440.0) * p
            phase += 2.0 * math.pi * freq / sample_rate
            sig = 0.65 * math.sin(phase) + 0.35 * math.sin(phase * 0.75)
            samples.append(int(max(-1.0, min(1.0, sig * env * 0.17 * gain)) * 32767))
    return samples


def _write_wav(path: Path, samples: list[int], sample_rate: int = _SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def ensure_all_cues(target_dir: Optional[Path] = None) -> dict[str, Path]:
    """Generate any missing procedural WAV cues and return `{name: path}`."""
    folder = CUES_DIR if target_dir is None else Path(target_dir)
    out: dict[str, Path] = {}
    for name in CUE_NAMES:
        wav_path = folder / f"{name}.wav"
        if not wav_path.exists():
            _write_wav(wav_path, _synthesize_samples(name, gain=1.0))
        out[name] = wav_path
    return out


def get_cue_wav(
    cue_name: str, *, quiet: bool = False, target_dir: Optional[Path] = None
) -> Path:
    """Return path to normal or 50%-attenuated Night Mode WAV for `cue_name`."""
    name = cue_name if cue_name in CUE_NAMES else "ack_nod"
    folder = CUES_DIR if target_dir is None else Path(target_dir)
    if not quiet:
        path = folder / f"{name}.wav"
        if not path.exists():
            _write_wav(path, _synthesize_samples(name, gain=1.0))
        return path
    quiet_path = folder / f"{name}_night.wav"
    if not quiet_path.exists():
        _write_wav(quiet_path, _synthesize_samples(name, gain=0.5))
    return quiet_path


def _is_night_mode_active() -> bool:
    try:
        from Tools.night_mode import night_mode

        return bool(night_mode.is_active())
    except Exception:
        return False


def _play_wav_windows(path: Path) -> None:
    if sys.platform != "win32":
        return
    try:
        import winsound

        winsound.PlaySound(
            str(path),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
        )
    except Exception as exc:
        logger.debug("Procedural cue playback failed: %s", exc)


def play_cue(
    cue_name: str,
    respect_night_mode: bool = True,
    *,
    player: Optional[Callable[[str, Path, bool], None]] = None,
    target_dir: Optional[Path] = None,
    min_interval_s: float = 0.25,
) -> Optional[Path]:
    """Play a subtle procedural sound cue asynchronously in a daemon thread.

    Returns the WAV path scheduled, or None if disabled, muted for Night Mode,
    or rate-limited.
    """
    if cue_name not in CUE_NAMES:
        logger.debug("Unknown sound cue requested: %s", cue_name)
        return None
    if not is_sound_cues_enabled():
        return None

    night = bool(respect_night_mode and _is_night_mode_active())
    if night and cue_name in _NON_ESSENTIAL_CUES:
        return None

    now = time.monotonic()
    with _LOCK:
        last = _LAST_PLAYED.get(cue_name, -1e9)
        if min_interval_s > 0.0 and (now - last) < min_interval_s:
            return None
        _LAST_PLAYED[cue_name] = now

    try:
        wav_path = get_cue_wav(cue_name, quiet=night, target_dir=target_dir)
    except Exception as exc:
        logger.debug("Failed to generate cue '%s': %s", cue_name, exc)
        return None

    if player is not None:
        player(cue_name, wav_path, night)
        return wav_path

    threading.Thread(
        target=_play_wav_windows,
        args=(wav_path,),
        name=f"nova-cue-{cue_name}",
        daemon=True,
    ).start()
    return wav_path


def _reset_state_for_tests() -> None:
    with _LOCK:
        _LAST_PLAYED.clear()
