"""Group 1 Audio Studio for Nova:
- Voice playback & queue for SingingEngine WAV outputs (with Windows MCI + volume ducking)
- Live Karaoke overlay sync (pairs cached instrumental.wav + parse_lrc() -> win32_overlay)
- Real-time regional translator (faster-whisper on CUDA if installed + translation fallback)
- Meeting & lecture live summarizer (saves summary to memory_bank & actions to reminders)
- Storyteller & audiobook narration (cached WAV + SQLite bookmarks in nova_store)
- Offline focus soundscapes (procedural rain / brown_noise / cafe_hum / soft_pad)
"""

from __future__ import annotations

import asyncio
import ctypes
import hashlib
import json
import logging
import math
import os
import random
import re
import struct
import subprocess
import threading
import time
import wave
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import aiohttp
from livekit.agents import function_tool

from Tools.nova_store import kv_get, kv_set, log_action, wrap_untrusted

logger = logging.getLogger("nova.audio_studio")

_NO_WINDOW_FLAG = 0x08000000 if os.name == "nt" else 0
_SONG_CACHE_DIR = Path(os.getenv("NOVA_SONG_CACHE_DIR", "./ai_song_cache"))
_STORY_CACHE_DIR = _SONG_CACHE_DIR / "stories"
_SOUNDSCAPE_DIR = _SONG_CACHE_DIR / "soundscapes"
_BGM_DIR = _SONG_CACHE_DIR / "bgm"
_MCI_ALIAS = "nova_studio_player"
_BGM_ALIAS = "nova_bgm_player"
_BGM_DEFAULT_VOLUME = 0.30
_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")

_overlay_getter: Optional[Callable[[], Any]] = None


def register_overlay_provider(getter: Callable[[], Any]) -> None:
    """Register the active NativeWin32Shell instance so karaoke lines render on screen."""
    global _overlay_getter
    _overlay_getter = getter


# =============================================================================
# WINDOWS MCI PLAYBACK + VOLUME DUCKING + KARAOKE SYNC
# =============================================================================


def _mci_send(cmd: str) -> str:
    if os.name != "nt":
        return ""
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, 0)
    return buf.value.strip()


def _set_system_duck(duck_ratio: Optional[float]) -> Optional[float]:
    """Lower (or restore) master audio slightly while Nova speaks using pycaw."""
    try:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        iface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = ctypes.cast(iface, ctypes.POINTER(IAudioEndpointVolume))
        current = float(vol.GetMasterVolumeLevelScalar())
        if duck_ratio is not None:
            vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, duck_ratio)), None)
        return current
    except Exception:
        return None


class _StudioPlayer:
    """Thread-safe local WAV/MP3 player with queue and live karaoke sync."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: deque[Dict[str, Any]] = deque()
        self._current: Optional[Dict[str, Any]] = None
        self._paused = False
        self._bgm_current: Optional[Dict[str, Any]] = None
        self._bgm_volume: float = _BGM_DEFAULT_VOLUME
        self._bgm_paused = False
        self._ducked_prev_vol: Optional[float] = None
        self._karaoke_stop = threading.Event()
        self._karaoke_thread: Optional[threading.Thread] = None
        self._engine: Any = None

    def get_engine(self):
        if self._engine is None:
            from singing_engine import SingingEngine

            self._engine = SingingEngine()
        return self._engine

    def play_file(
        self,
        audio_path: Path,
        *,
        title: str = "",
        lrc_lines: Optional[List[Any]] = None,
        karaoke: bool = False,
    ) -> None:
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")
        self.stop()
        with self._lock:
            self._current = {
                "path": str(path),
                "title": title or path.stem,
                "karaoke": karaoke,
                "started_at": time.monotonic(),
            }
            self._paused = False
        if os.name == "nt":
            safe = str(path.resolve()).replace('"', "")
            _mci_send(f'close {_MCI_ALIAS}')
            _mci_send(f'open "{safe}" type mpegvideo alias {_MCI_ALIAS}')
            _mci_send(f'play {_MCI_ALIAS}')
        if karaoke and lrc_lines:
            self._start_karaoke_sync(lrc_lines)

    def _start_karaoke_sync(self, lrc_lines: List[Any]) -> None:
        self._karaoke_stop.clear()

        def _sync() -> None:
            t0 = time.monotonic()
            idx = 0
            total = len(lrc_lines)
            while not self._karaoke_stop.is_set() and idx < total:
                elapsed = time.monotonic() - t0
                line = lrc_lines[idx]
                if elapsed >= float(getattr(line, "timestamp_s", 0.0)):
                    nxt = lrc_lines[idx + 1].text if idx + 1 < total else ""
                    dur = (
                        max(1.5, float(lrc_lines[idx + 1].timestamp_s) - float(line.timestamp_s))
                        if idx + 1 < total
                        else 5.0
                    )
                    shell = _overlay_getter() if _overlay_getter else None
                    if shell is not None and hasattr(shell, "show_karaoke_line"):
                        try:
                            shell.show_karaoke_line(line.text, next_line=nxt, duration=dur)
                        except Exception:
                            pass
                    else:
                        logger.info("[KARAOKE] %s", line.text)
                    idx += 1
                self._karaoke_stop.wait(0.08)

        self._karaoke_thread = threading.Thread(target=_sync, name="nova-karaoke-sync", daemon=True)
        self._karaoke_thread.start()

    def pause_toggle(self) -> str:
        with self._lock:
            has_song = self._current is not None
            has_bgm = self._bgm_current is not None
            if not has_song and not has_bgm:
                return "No song is currently playing."
            if has_song:
                self._paused = not self._paused
                paused = self._paused
            else:
                self._bgm_paused = not self._bgm_paused
                paused = self._bgm_paused
        if os.name == "nt":
            if has_song:
                _mci_send(f"{'pause' if paused else 'resume'} {_MCI_ALIAS}")
            if has_bgm:
                _mci_send(f"{'pause' if paused else 'resume'} {_BGM_ALIAS}")
        return "Paused song playback." if paused else "Resumed song playback."

    def stop(self) -> None:
        self._karaoke_stop.set()
        if _overlay_getter is not None:
            shell = _overlay_getter()
            if shell is not None and hasattr(shell, "clear_karaoke"):
                try:
                    shell.clear_karaoke()
                except Exception:
                    pass
        if os.name == "nt":
            _mci_send(f"stop {_MCI_ALIAS}")
            _mci_send(f"close {_MCI_ALIAS}")
        with self._lock:
            self._current = None
            self._paused = False
        self.stop_bgm()

    def _apply_bgm_volume_unlocked(self, vol: float) -> None:
        clamped = max(0.05, min(1.0, float(vol)))
        self._bgm_volume = clamped
        if os.name == "nt":
            _mci_send(f"setaudio {_BGM_ALIAS} volume to {int(round(clamped * 1000))}")

    def play_bgm(
        self,
        audio_path: Path,
        *,
        title: str = "",
        source: str = "bgm",
        volume: Optional[float] = None,
        loop: bool = True,
    ) -> None:
        """Play soft backing music / karaoke instrumental on a dedicated MCI channel."""
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError(f"BGM file not found: {path}")
        self.stop_bgm()
        target_vol = _BGM_DEFAULT_VOLUME if volume is None else float(volume)
        with self._lock:
            self._bgm_current = {
                "path": str(path),
                "title": title or path.stem,
                "source": source,
                "started_at": time.monotonic(),
            }
            self._bgm_paused = False
            self._bgm_volume = max(0.05, min(1.0, target_vol))
            mci_vol = int(round(self._bgm_volume * 1000))
        if os.name == "nt":
            safe = str(path.resolve()).replace('"', "")
            _mci_send(f"close {_BGM_ALIAS}")
            _mci_send(f'open "{safe}" type mpegvideo alias {_BGM_ALIAS}')
            _mci_send(f"setaudio {_BGM_ALIAS} volume to {mci_vol}")
            _mci_send(f"play {_BGM_ALIAS}{' repeat' if loop else ''}")

    def set_bgm_volume(self, volume: float) -> float:
        with self._lock:
            self._apply_bgm_volume_unlocked(volume)
            return self._bgm_volume

    def adjust_bgm_volume(self, delta: float) -> float:
        with self._lock:
            self._apply_bgm_volume_unlocked(self._bgm_volume + delta)
            return self._bgm_volume

    def pause_bgm_toggle(self) -> Optional[bool]:
        with self._lock:
            if not self._bgm_current:
                return None
            self._bgm_paused = not self._bgm_paused
            paused = self._bgm_paused
        if os.name == "nt":
            _mci_send(f"{'pause' if paused else 'resume'} {_BGM_ALIAS}")
        return paused

    def stop_bgm(self) -> bool:
        if os.name == "nt":
            _mci_send(f"stop {_BGM_ALIAS}")
            _mci_send(f"close {_BGM_ALIAS}")
        with self._lock:
            had = self._bgm_current is not None
            self._bgm_current = None
            self._bgm_paused = False
        return had

    def is_bgm_playing(self) -> bool:
        with self._lock:
            return self._bgm_current is not None and not self._bgm_paused

    def get_bgm_info(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._bgm_current) if self._bgm_current else None

    def enqueue(self, item: Dict[str, Any]) -> int:
        with self._lock:
            self._queue.append(item)
            return len(self._queue)

    def pop_next(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._queue.popleft() if self._queue else None

    def duck(self, ratio: float = 0.3) -> str:
        prev = _set_system_duck(ratio)
        if prev is not None and self._ducked_prev_vol is None:
            self._ducked_prev_vol = prev
        return "Ducked audio volume."

    def unduck(self) -> str:
        if self._ducked_prev_vol is not None:
            _set_system_duck(self._ducked_prev_vol)
            self._ducked_prev_vol = None
        return "Restored audio volume."


_player = _StudioPlayer()


def stop_all_audio() -> None:
    """Stop active singing, BGM, karaoke overlay, and ambient soundscapes immediately."""
    try:
        _player.stop()
    except Exception:
        pass
    if os.name == "nt":
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass


# =============================================================================
# REAL SONG BGM / KARAOKE INSTRUMENTAL ENGINE (NO GPU DEPS REQUIRED)
# =============================================================================

_BGM_MOOD_PRESETS: Dict[str, Dict[str, Any]] = {
    "heartbreak_ballad": {
        "bpm": 68,
        "chords": [(220.0, 261.63, 329.63), (174.61, 220.0, 261.63), (130.81, 196.0, 261.63), (196.0, 246.94, 293.66)],
        "style": "piano_pad",
    },
    "romantic_soft": {
        "bpm": 80,
        "chords": [(261.63, 329.63, 392.0, 493.88), (220.0, 261.63, 329.63, 392.0), (174.61, 220.0, 261.63, 329.63), (196.0, 246.94, 293.66, 392.0)],
        "style": "warm_keys",
    },
    "sufi_soulful": {
        "bpm": 72,
        "chords": [(146.83, 220.0, 293.66), (146.83, 220.0, 329.63), (130.81, 196.0, 261.63), (146.83, 220.0, 293.66)],
        "style": "drone_pad",
    },
    "sad_comfort": {
        "bpm": 70,
        "chords": [(164.81, 196.0, 246.94), (130.81, 196.0, 261.63), (196.0, 246.94, 293.66), (146.83, 220.0, 293.66)],
        "style": "piano_pad",
    },
    "upbeat_party": {
        "bpm": 112,
        "chords": [(196.0, 246.94, 293.66), (146.83, 220.0, 293.66), (164.81, 196.0, 246.94), (130.81, 196.0, 261.63)],
        "style": "pop_pulse",
    },
    "anthem_energetic": {
        "bpm": 108,
        "chords": [(220.0, 261.63, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (164.81, 207.65, 246.94)],
        "style": "driving_pulse",
    },
    "lullaby_dreamy": {
        "bpm": 64,
        "chords": [(174.61, 220.0, 261.63), (146.83, 174.61, 220.0), (233.08, 293.66, 349.23), (130.81, 196.0, 261.63)],
        "style": "music_box",
    },
    "groovy_acoustic": {
        "bpm": 90,
        "chords": [(146.83, 220.0, 293.66), (220.0, 277.18, 329.63), (246.94, 293.66, 369.99), (196.0, 246.94, 293.66)],
        "style": "warm_keys",
    },
}


def _bgm_slug(text: str, max_len: int = 40) -> str:
    slug = _SAFE_SLUG_RE.sub("_", (text or "song").strip()).strip("_.-")
    return (slug or "song")[:max_len]


def _bgm_cache_key(title: str, artist: str = "") -> str:
    blob = f"{(title or '').strip().lower()}|{(artist or '').strip().lower()}"
    return hashlib.sha256(blob.encode("utf-8", errors="ignore")).hexdigest()[:14]


def _score_karaoke_entry(entry: Dict[str, Any], title: str, artist: str = "") -> int:
    """Rank YouTube results to pick genuine karaoke/instrumental BGM over full vocals."""
    cand_title = str(entry.get("title") or "").lower()
    channel = str(entry.get("uploader") or entry.get("channel") or "").lower()
    dur = entry.get("duration")
    score = 0

    strong_pos = ("karaoke", "instrumental", "no vocal", "without vocal", "minus one", "backing track", "off vocal")
    soft_pos = ("bgm", "background music", "acoustic karaoke", "piano cover", "guitar karaoke", "unplugged instrumental")
    has_inst = any(tok in cand_title for tok in strong_pos)
    if has_inst:
        score += 6
    if any(tok in cand_title for tok in soft_pos):
        score += 3
    if not has_inst and any(tok in cand_title for tok in ("official video", "official music video", "full song", "jukebox", "audio song")):
        score -= 6
    if not has_inst and "lyrical" in cand_title:
        score -= 4

    title_words = [w for w in re.split(r"\W+", (title or "").lower()) if len(w) >= 2]
    if title_words:
        matches = sum(1 for w in title_words if w in cand_title)
        score += min(5, matches * 2)
    artist_words = [w for w in re.split(r"\W+", (artist or "").lower()) if len(w) >= 3]
    if artist_words and any(w in cand_title or w in channel for w in artist_words):
        score += 2

    if isinstance(dur, (int, float)):
        if 45 <= dur <= 600:
            score += 2
        elif dur < 30 or dur > 900:
            score -= 5
    return score


def _find_cached_bgm_sync(title: str, artist: str = "") -> Optional[Path]:
    """Check cached karaoke BGM files and SingingEngine separated instrumental stems."""
    key = _bgm_cache_key(title, artist)
    slug = _bgm_slug(title).lower()
    if _BGM_DIR.is_dir():
        for ext in (".wav", ".m4a", ".mp3"):
            for p in sorted(_BGM_DIR.glob(f"*_{key}{ext}")):
                if p.is_file() and p.stat().st_size > 2000:
                    return p

    # Reuse high-quality separated instrumental stem from SingingEngine cache if present.
    index_path = _SONG_CACHE_DIR / "index.json"
    if index_path.is_file():
        try:
            idx = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(idx, dict):
                for cache_key, meta in idx.items():
                    if not isinstance(meta, dict):
                        continue
                    m_title = str(meta.get("title") or "").lower()
                    if slug and slug.replace("_", " ") in m_title:
                        inst = _SONG_CACHE_DIR / "stems" / str(cache_key) / "instrumental.wav"
                        if inst.is_file() and inst.stat().st_size > 2000:
                            return inst
        except Exception:
            pass
    return None


def _bgm_max_cache_mb() -> float:
    raw = os.getenv("NOVA_BGM_CACHE_MAX_MB", "500").strip() or "500"
    try:
        return max(50.0, float(raw))
    except ValueError:
        return 500.0


def _prune_bgm_cache_sync(max_mb: Optional[float] = None) -> int:
    """LRU-prune cached karaoke BGM files (keeping small mood_*.wav loops) above max_mb."""
    if not _BGM_DIR.is_dir():
        return 0
    limit_bytes = int((_bgm_max_cache_mb() if max_mb is None else max(1.0, float(max_mb))) * 1024 * 1024)
    files = [
        p
        for p in _BGM_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in (".wav", ".m4a", ".mp3") and not p.name.startswith("mood_")
    ]
    total = sum(p.stat().st_size for p in files)
    if total <= limit_bytes:
        return 0
    files.sort(key=lambda p: p.stat().st_mtime)  # oldest first
    removed = 0
    for p in files:
        if total <= limit_bytes:
            break
        try:
            sz = p.stat().st_size
            p.unlink()
            total -= sz
            removed += 1
        except OSError:
            pass
    return removed


def get_bgm_cache_status_sync() -> Dict[str, Any]:
    if not _BGM_DIR.is_dir():
        return {"tracks": 0, "size_mb": 0.0, "max_mb": _bgm_max_cache_mb()}
    files = [
        p
        for p in _BGM_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in (".wav", ".m4a", ".mp3") and not p.name.startswith("mood_")
    ]
    total = sum(p.stat().st_size for p in files)
    return {
        "tracks": len(files),
        "size_mb": round(total / (1024 * 1024), 1),
        "max_mb": _bgm_max_cache_mb(),
    }


def clear_bgm_cache_sync() -> int:
    """Remove all cached karaoke BGM files (stops active BGM first)."""
    _player.stop_bgm()
    if not _BGM_DIR.is_dir():
        return 0
    removed = 0
    for p in list(_BGM_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in (".wav", ".m4a", ".mp3") and not p.name.startswith("mood_"):
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def _download_karaoke_bgm_sync(title: str, artist: str = "") -> Optional[Path]:
    """Fetch a real karaoke/instrumental BGM track via yt-dlp + FFmpeg (no GPU needed)."""
    try:
        import yt_dlp  # type: ignore[import-not-found]
    except Exception:
        return None
    import shutil

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None

    _BGM_DIR.mkdir(parents=True, exist_ok=True)
    key = _bgm_cache_key(title, artist)
    out_base = _BGM_DIR / f"{_bgm_slug(title)}_{key}"
    out_wav = out_base.with_suffix(".wav")
    if out_wav.is_file() and out_wav.stat().st_size > 2000:
        return out_wav

    search_q = f"ytsearch5:{title} {artist} karaoke instrumental".strip()
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}) as ydl:
            info = ydl.extract_info(search_q, download=False)
        entries = [e for e in ((info or {}).get("entries") or []) if isinstance(e, dict) and e.get("url") or e.get("id")]
        if not entries:
            return None
        best = max(entries, key=lambda e: _score_karaoke_entry(e, title, artist))
        best_score = _score_karaoke_entry(best, title, artist)
        if best_score < 4:
            logger.info("No confident karaoke match for '%s' (best score=%d)", title, best_score)
            return None
        url = best.get("url") or f"https://www.youtube.com/watch?v={best['id']}"
        if not str(url).startswith("http"):
            url = f"https://www.youtube.com/watch?v={url}"

        ydl_opts: Dict[str, Any] = {
            "format": "bestaudio/best",
            "outtmpl": str(out_base) + ".%(ext)s",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 12,
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "wav", "preferredquality": "0"}
            ],
            "postprocessor_args": ["-ar", "44100", "-ac", "2", "-t", "300"],
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        if out_wav.is_file() and out_wav.stat().st_size > 2000:
            _prune_bgm_cache_sync()
            return out_wav
        matches = sorted(_BGM_DIR.glob(f"{_bgm_slug(title)}_{key}.*"))
        if matches:
            _prune_bgm_cache_sync()
            return matches[0]
        return None
    except Exception as exc:
        logger.debug("Karaoke BGM download skipped for '%s': %s", title, exc)
        return None


def _generate_mood_bgm_wav(bgm_mood: str = "groovy_acoustic", sample_rate: int = 22050) -> Path:
    """Synthesize a warm, seamless musical chord progression loop matching the song's mood/tempo."""
    import numpy as np

    preset = _BGM_MOOD_PRESETS.get(bgm_mood, _BGM_MOOD_PRESETS["groovy_acoustic"])
    _BGM_DIR.mkdir(parents=True, exist_ok=True)
    wav_path = _BGM_DIR / f"mood_{bgm_mood if bgm_mood in _BGM_MOOD_PRESETS else 'groovy_acoustic'}.wav"
    if wav_path.is_file() and wav_path.stat().st_size > 2000:
        return wav_path

    bpm = float(preset["bpm"])
    chords = preset["chords"]
    style = preset["style"]
    bar_s = (60.0 / bpm) * 4.0  # 1 bar = 4 beats
    total_s = bar_s * len(chords)
    n_total = int(round(total_s * sample_rate))
    mix = np.zeros(n_total, dtype=np.float32)

    for idx, freqs in enumerate(chords):
        start = int(round(idx * bar_s * sample_rate))
        end = n_total if idx == len(chords) - 1 else int(round((idx + 1) * bar_s * sample_rate))
        n = max(1, end - start)
        t = np.arange(n, dtype=np.float32) / float(sample_rate)

        # Warm harmonic pad / Rhodes-like voicing
        if style == "drone_pad":
            attack = np.minimum(1.0, t / 0.35)
            release = np.minimum(1.0, (t[-1] - t) / 0.45) if n > 1 else 1.0
            env = attack * release
            sway = 0.80 + 0.20 * np.sin(2.0 * np.pi * 0.4 * t)
            chord_sig = sum(
                (0.32 if i == 0 else 0.16) * (np.sin(2 * np.pi * f * t) + 0.22 * np.sin(4 * np.pi * f * t))
                for i, f in enumerate(freqs)
            ) * env * sway
        elif style == "music_box":
            chord_sig = np.zeros(n, dtype=np.float32)
            step = max(1, n // 4)
            for j, f in enumerate(freqs):
                s0 = j * step
                sub_t = np.arange(n - s0, dtype=np.float32) / float(sample_rate)
                bell = np.exp(-2.2 * sub_t) * (np.sin(2 * np.pi * f * 2 * sub_t) + 0.3 * np.sin(2 * np.pi * f * sub_t))
                chord_sig[s0:] += 0.24 * bell
            pad = np.sin(2 * np.pi * (freqs[0] * 0.5) * t) * 0.18
            chord_sig += pad
        else:
            attack = np.minimum(1.0, t / 0.06)
            decay = np.exp(-0.55 * t) if style in ("piano_pad", "warm_keys") else 0.82
            tail = np.minimum(1.0, (t[-1] - t) / 0.12) if n > 1 else 1.0
            env = attack * decay * tail
            chord_sig = sum(
                (0.30 if i == 0 else 0.17)
                * (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t) + 0.08 * np.sin(6 * np.pi * f * t))
                for i, f in enumerate(freqs)
            ) * env
            # Subtle bass root for fullness
            chord_sig += 0.20 * np.sin(2 * np.pi * (freqs[0] * 0.5) * t) * np.minimum(1.0, t / 0.05) * tail

        # Soft rhythmic pulse for upbeat/anthem tracks
        if style in ("pop_pulse", "driving_pulse"):
            beat_freq = bpm / 60.0
            phase = (t * beat_freq) % 1.0
            kick = np.sin(2 * np.pi * (55.0 + 65.0 * np.exp(-28.0 * phase)) * phase / beat_freq) * np.exp(-16.0 * phase)
            chord_sig = chord_sig * (0.78 + 0.22 * np.sin(2 * np.pi * beat_freq * 0.5 * t) ** 2) + 0.22 * kick

        mix[start:end] += chord_sig

    peak = float(np.max(np.abs(mix))) or 1.0
    norm = (mix / peak) * 0.65
    # Smooth loop boundary fade (30ms) to avoid clicks.
    fade = min(int(sample_rate * 0.03), len(norm) // 8)
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        norm[:fade] *= ramp
        norm[-fade:] *= ramp[::-1]

    pcm = np.int16(np.clip(norm, -1.0, 1.0) * 32767)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return wav_path


def resolve_song_bgm_sync(
    title: str,
    artist: str = "",
    bgm_mood: str = "groovy_acoustic",
    allow_download: bool = True,
) -> Dict[str, Any]:
    """Find best BGM: cached real karaoke/stem -> YouTube karaoke (yt-dlp) -> musical mood loop."""
    cached = _find_cached_bgm_sync(title, artist)
    if cached is not None:
        return {"path": cached, "source": "cache", "label": f"cached instrumental for '{title}'"}

    if allow_download:
        downloaded = _download_karaoke_bgm_sync(title, artist)
        if downloaded is not None:
            return {"path": downloaded, "source": "karaoke", "label": f"karaoke/instrumental track for '{title}'"}

    mood_wav = _generate_mood_bgm_wav(bgm_mood)
    return {
        "path": mood_wav,
        "source": "mood_bgm",
        "label": f"{bgm_mood.replace('_', ' ')} musical backing loop",
    }


def start_song_bgm_sync(
    title: str,
    artist: str = "",
    bgm_mood: str = "groovy_acoustic",
    volume: float = _BGM_DEFAULT_VOLUME,
    allow_download: bool = True,
) -> Dict[str, Any]:
    """Resolve and immediately start BGM playback underneath Nova's voice."""
    info = resolve_song_bgm_sync(title, artist, bgm_mood=bgm_mood, allow_download=allow_download)
    _player.play_bgm(
        info["path"],
        title=title or bgm_mood,
        source=info["source"],
        volume=volume,
        loop=True,
    )
    return info


@function_tool()
async def play_song_bgm(song_name: str, artist: str = "", mood: str = "groovy_acoustic", volume: float = 0.30) -> str:
    """Play a song's real karaoke/instrumental BGM softly underneath Nova's voice (falls back to mood chords)."""
    clean = (song_name or "").strip()
    if not clean:
        return "Tell me which song's background music to play."
    try:
        info = await asyncio.to_thread(
            start_song_bgm_sync,
            clean,
            artist.strip(),
            bgm_mood=(mood or "groovy_acoustic").strip(),
            volume=max(0.05, min(0.85, float(volume))),
            allow_download=True,
        )
        log_action("voice", "play_song_bgm", {"song": clean, "artist": artist, "mood": mood}, info["source"])
        return f"Playing soft {info['label']} at {int(round(max(0.05, min(0.85, float(volume))) * 100))}% volume."
    except Exception as exc:
        return f"Could not start background music: {exc}"


@function_tool()
async def stop_song_bgm() -> str:
    """Stop the background music / karaoke instrumental track."""
    stopped = await asyncio.to_thread(_player.stop_bgm)
    return "Stopped the background music." if stopped else "No background music is currently playing."


@function_tool()
async def play_generated_song(query: str, karaoke: bool = False, pitch_shift: int = 0) -> str:
    """Generate/load a song via SingingEngine (cache-first) and play it with optional live karaoke overlay."""
    clean = (query or "").strip()
    if not clean:
        return "Please tell me which song to play or sing."
    try:
        path = Path(clean)
        if path.is_file():
            await asyncio.to_thread(_player.play_file, path, title=path.stem)
            return f"Playing local track '{path.stem}'."

        engine = _player.get_engine()
        res = await engine.sing_song(clean, pitch_shift=pitch_shift)
        if not res.ok or res.output_path is None:
            # When optional GPU stem separation isn't installed, fall back cleanly to
            # real YouTube karaoke/instrumental BGM + synced LRC desktop overlay.
            if "audio-separator" in str(res.error).lower() or karaoke:
                bgm_info = await asyncio.to_thread(resolve_song_bgm_sync, clean, "", "groovy_acoustic", True)
                lrc_lines = []
                if karaoke:
                    try:
                        lrc_res = await engine.fetch_synced_lyrics(clean, "")
                        lrc_lines = lrc_res.lines if lrc_res else []
                    except Exception:
                        lrc_lines = []
                await asyncio.to_thread(
                    _player.play_file,
                    bgm_info["path"],
                    title=clean,
                    lrc_lines=lrc_lines,
                    karaoke=karaoke,
                )
                log_action("voice", "play_generated_song", {"query": clean, "karaoke": karaoke}, f"fallback:{bgm_info['source']}")
                extra = " with live karaoke lyrics" if karaoke and lrc_lines else ""
                return f"Playing {bgm_info['label']}{extra}. (Install requirements_singing.txt for RVC voice-cover rendering.)"
            return f"Couldn't prepare '{clean}': {res.error}"

        play_path = res.output_path
        lrc_lines = res.lyrics.lines if res.lyrics else []
        if karaoke and res.cache_key:
            inst_path = engine.stems_dir / res.cache_key / "instrumental.wav"
            if inst_path.is_file():
                play_path = inst_path

        await asyncio.to_thread(
            _player.play_file,
            play_path,
            title=res.title,
            lrc_lines=lrc_lines,
            karaoke=karaoke,
        )
        log_action("voice", "play_generated_song", {"query": clean, "karaoke": karaoke}, res.pipeline)
        extra = " (karaoke overlay on)" if karaoke and lrc_lines else ""
        src = "from cache" if res.cached else f"via {res.pipeline}"
        return f"Now playing '{res.title}' {src}{extra}."
    except Exception as exc:
        return f"Playback error: {exc}"


@function_tool()
async def sing_custom_song(lyrics: str, style_prompt: str = "", duration_s: int = 30) -> str:
    """Generate original singing vocals + music from custom lyrics (ACE-Step -> Bark) and play it."""
    clean = (lyrics or "").strip()
    if not clean:
        return "Please share the lyrics you'd like me to sing."
    engine = _player.get_engine()
    res = await engine.sing_custom_lyrics(clean, style_prompt=style_prompt, duration_s=duration_s)
    if not res.ok or res.output_path is None:
        return f"Couldn't generate custom song: {res.error}"
    await asyncio.to_thread(_player.play_file, res.output_path, title=res.title)
    return f"Playing your custom song '{res.title}' (via {res.pipeline})."


@function_tool()
async def queue_song(query: str, karaoke: bool = False) -> str:
    """Add a song request to Nova's singing playback queue."""
    clean = (query or "").strip()
    if not clean:
        return "Tell me which song to add to the queue."
    pos = _player.enqueue({"query": clean, "karaoke": bool(karaoke)})
    return f"Added '{clean}' to your song queue (position {pos})."


@function_tool()
async def control_song_playback(action: str = "pause") -> str:
    """Control Nova's singing, BGM, and karaoke playback: pause, resume, stop, bgm_stop, louder, softer, next, duck, or restore."""
    act = (action or "").strip().lower()
    if act in ("pause", "resume", "toggle"):
        return await asyncio.to_thread(_player.pause_toggle)
    if act == "stop":
        await asyncio.to_thread(stop_all_audio)
        return "Stopped song playback, background music, and cleared karaoke overlay."
    if act in ("bgm_stop", "stop_bgm", "music_off"):
        stopped = await asyncio.to_thread(_player.stop_bgm)
        return "Stopped background music." if stopped else "No background music was playing."
    if act in ("louder", "volume_up", "bgm_up"):
        new_vol = await asyncio.to_thread(_player.adjust_bgm_volume, 0.12)
        return f"Background music volume set to {int(round(new_vol * 100))}%."
    if act in ("softer", "quieter", "volume_down", "bgm_down"):
        new_vol = await asyncio.to_thread(_player.adjust_bgm_volume, -0.12)
        return f"Background music volume set to {int(round(new_vol * 100))}%."
    if act == "next":
        nxt = _player.pop_next()
        if not nxt:
            return "The song queue is empty."
        return await play_generated_song(nxt["query"], karaoke=nxt["karaoke"])
    if act == "duck":
        return await asyncio.to_thread(_player.duck, 0.25)
    if act in ("restore", "unduck"):
        return await asyncio.to_thread(_player.unduck)
    if act in ("cache_status", "cache_info"):
        st = await asyncio.to_thread(get_bgm_cache_status_sync)
        return f"BGM cache has {st['tracks']} track(s), {st['size_mb']} MB / {int(st['max_mb'])} MB max."
    if act in ("clear_cache", "clean_cache"):
        removed = await asyncio.to_thread(clear_bgm_cache_sync)
        return f"Cleared {removed} cached BGM track(s)."
    return "Supported actions: pause, resume, stop, bgm_stop, louder, softer, next, duck, restore, cache_status, clear_cache."


# =============================================================================
# REAL-TIME REGIONAL TRANSLATOR (faster-whisper CUDA + free gtx fallback)
# =============================================================================


def _transcribe_audio_sync(audio_path: Path, language: Optional[str] = None) -> Dict[str, Any]:
    """Transcribe audio locally via faster-whisper (CUDA INT8/float16 when available)."""
    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    device = "cpu"
    compute = "int8"
    try:
        import torch  # type: ignore[import-not-found]

        if torch.cuda.is_available():
            device = "cuda"
            compute = "float16"
    except Exception:
        pass
    model_size = os.getenv("NOVA_WHISPER_MODEL", "small").strip() or "small"
    model = WhisperModel(model_size, device=device, compute_type=compute)
    segments, info = model.transcribe(str(audio_path), language=language or None)
    text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
    return {
        "text": text,
        "language": getattr(info, "language", language or "auto"),
        "duration_s": round(float(getattr(info, "duration", 0.0)), 1),
    }


async def _translate_text_gtx(text: str, target_lang: str = "en", source_lang: str = "auto") -> str:
    url = "https://translate.googleapis.com/translate_a/single"
    params = {"client": "gtx", "sl": source_lang, "tl": target_lang, "dt": "t", "q": text}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        async with session.get(url, params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()
            return "".join(part[0] for part in data[0] if part and part[0]).strip()


@function_tool()
async def translate_text_or_audio(text_or_audio_path: str, target_lang: str = "en") -> str:
    """Translate text or an audio file across Hindi, Kannada, Tamil, Telugu, English, and global languages."""
    raw = (text_or_audio_path or "").strip()
    if not raw:
        return "Provide text or an audio file path to translate."
    tgt = (target_lang or "en").strip().lower()
    src_text = raw
    detected = "auto"

    p = Path(raw)
    if p.is_file():
        try:
            tr = await asyncio.to_thread(_transcribe_audio_sync, p)
            src_text = tr["text"]
            detected = tr["language"]
        except Exception as exc:
            return (
                f"Audio transcription needs faster-whisper installed (pip install faster-whisper). Error: {exc}"
            )
    if not src_text:
        return "No speech text detected to translate."
    try:
        translated = await _translate_text_gtx(src_text, target_lang=tgt, source_lang="auto")
    except Exception as exc:
        return f"Translation failed: {exc}"
    return f"[{detected} -> {tgt}] {translated}"


# =============================================================================
# MEETING & LECTURE LIVE SUMMARIZER
# =============================================================================


def _extract_summary_and_actions(transcript: str) -> Dict[str, Any]:
    """Fast local heuristic extractor (decisions + action items without needing cloud LLM)."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", transcript) if len(s.strip()) > 12]
    action_re = re.compile(
        r"\b(todo|action item|need to|will send|follow up|deadline|submit|schedule|remind|call|email|fix)\b",
        re.I,
    )
    actions = [s[:180] for s in sentences if action_re.search(s)][:6]
    key_points = sentences[:5]
    return {"summary": key_points, "actions": actions}


@function_tool()
async def summarize_meeting(audio_path_or_transcript: str, save_actions: bool = True) -> str:
    """Transcribe (optional) and summarize a meeting/lecture recording, saving action items as reminders."""
    raw = (audio_path_or_transcript or "").strip()
    if not raw:
        return "Provide a recording path or meeting transcript to summarize."

    transcript = raw
    p = Path(raw)
    if p.is_file():
        if p.suffix.lower() in (".txt", ".md"):
            transcript = p.read_text(encoding="utf-8", errors="replace")
        else:
            try:
                tr = await asyncio.to_thread(_transcribe_audio_sync, p)
                transcript = tr["text"]
            except Exception as exc:
                return f"Could not transcribe audio (install faster-whisper): {exc}"

    extracted = _extract_summary_and_actions(transcript)
    saved_count = 0
    if save_actions and extracted["actions"]:
        from Tools.nova_store import connect

        now = time.time()
        with connect() as con:
            for item in extracted["actions"][:5]:
                con.execute(
                    "INSERT INTO reminders (due, text, done, created_ts) VALUES (?, ?, 0, ?)",
                    (now + 3600, f"Meeting action: {item}", now),
                )
                saved_count += 1

    log_action("voice", "summarize_meeting", {"len": len(transcript)}, f"{saved_count} actions")
    lines = ["Meeting Summary:"]
    for pt in extracted["summary"]:
        lines.append(f"- {pt}")
    if extracted["actions"]:
        lines.append("\nAction Items:")
        for act in extracted["actions"]:
            lines.append(f"- {act}")
        if saved_count:
            lines.append(f"\nSaved {saved_count} action item(s) as reminders (due in 1 hour).")
    return wrap_untrusted("meeting summary", "\n".join(lines))


# =============================================================================
# STORYTELLER & AUDIOBOOK MODE (cached local WAV + SQLite bookmarks)
# =============================================================================


def _synthesize_sapi_wav_sync(text: str, out_wav: Path) -> Path:
    """Synthesize narration offline using Windows built-in System.Speech (zero extra deps)."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        raise RuntimeError("Built-in offline narration currently targets Windows SAPI.")
    txt_file = out_wav.with_suffix(".txt")
    txt_file.write_text(text[:25000], encoding="utf-8")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{str(out_wav).replace(chr(39), chr(39)*2)}'); "
        f"$t = Get-Content -Raw -Encoding UTF8 '{str(txt_file).replace(chr(39), chr(39)*2)}'; "
        "$s.Speak($t); $s.Dispose()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=_NO_WINDOW_FLAG,
        check=False,
    )
    txt_file.unlink(missing_ok=True)
    if proc.returncode != 0 or not out_wav.is_file():
        raise RuntimeError(f"Offline narration failed: {proc.stderr[-200:]}")
    return out_wav


@function_tool()
async def narrate_story_or_pdf(text_or_path: str, title: str = "Story", chunk_index: int = -1) -> str:
    """Narrate text or a PDF/TXT file offline, cache audio, and remember your bookmark chapter."""
    raw = (text_or_path or "").strip()
    if not raw:
        return "Share text or a file path to narrate."

    content = raw
    p = Path(raw)
    if p.is_file():
        title = title if title != "Story" else p.stem
        if p.suffix.lower() == ".pdf":
            try:
                import pdfplumber

                with pdfplumber.open(str(p)) as pdf:
                    content = "\n".join((page.extract_text() or "") for page in pdf.pages)
            except Exception as exc:
                return f"Could not read PDF: {exc}"
        else:
            content = p.read_text(encoding="utf-8", errors="replace")

    # Split into ~1,200 char chapters for easy bookmark resume.
    chunks = [content[i : i + 1200].strip() for i in range(0, len(content), 1200) if content[i : i + 1200].strip()]
    if not chunks:
        return "No readable text found to narrate."

    bm_key = "story_bm_" + hashlib.sha256(title.lower().encode("utf-8")).hexdigest()[:12]
    if chunk_index < 0:
        saved = kv_get(bm_key, "0")
        try:
            idx = max(0, min(len(chunks) - 1, int(saved or "0")))
        except ValueError:
            idx = 0
    else:
        idx = max(0, min(len(chunks) - 1, int(chunk_index)))

    digest = hashlib.sha256(f"{title}|{idx}|{chunks[idx]}".encode("utf-8")).hexdigest()[:14]
    wav_path = _STORY_CACHE_DIR / f"{digest}.wav"
    if not wav_path.is_file():
        try:
            await asyncio.to_thread(_synthesize_sapi_wav_sync, chunks[idx], wav_path)
        except Exception as exc:
            return f"Narration failed: {exc}"

    kv_set(bm_key, str(idx + 1 if idx + 1 < len(chunks) else 0))
    await asyncio.to_thread(_player.play_file, wav_path, title=f"{title} (Part {idx + 1}/{len(chunks)})")
    return f"Narrating '{title}' part {idx + 1} of {len(chunks)}. Next resume starts at part {(idx + 1) % len(chunks) + 1}."


# =============================================================================
# OFFLINE FOCUS SOUNDSCAPES (procedural WAV loops — zero internet/copyright)
# =============================================================================


def _generate_soundscape_wav(kind: str, duration_s: int = 8, sample_rate: int = 22050) -> Path:
    """Synthesize a smooth seamless looping ambient WAV offline using stdlib only."""
    _SOUNDSCAPE_DIR.mkdir(parents=True, exist_ok=True)
    wav_path = _SOUNDSCAPE_DIR / f"{kind}.wav"
    if wav_path.is_file() and wav_path.stat().st_size > 1000:
        return wav_path

    n = sample_rate * duration_s
    rng = random.Random(42)
    frames = bytearray()
    last = 0.0
    for i in range(n):
        t = i / sample_rate
        white = rng.uniform(-1.0, 1.0)
        if kind == "rain":
            last = 0.85 * last + 0.15 * white
            val = 0.25 * last + 0.05 * white
        elif kind == "cafe":
            last = 0.94 * last + 0.06 * white
            murmur = 0.08 * math.sin(2 * math.pi * 110 * t) * (0.5 + 0.5 * math.sin(2 * math.pi * 0.35 * t))
            val = 0.28 * last + murmur
        elif kind == "lofi":
            chord = (
                0.08 * math.sin(2 * math.pi * 220 * t)
                + 0.06 * math.sin(2 * math.pi * 261.63 * t)
                + 0.05 * math.sin(2 * math.pi * 329.63 * t)
            )
            last = 0.92 * last + 0.08 * white
            val = chord * (0.75 + 0.25 * math.sin(2 * math.pi * 0.25 * t)) + 0.05 * last
        else:  # brown_noise
            last = max(-1.0, min(1.0, last + 0.02 * white))
            val = 0.32 * last
        sample = max(-32767, min(32767, int(val * 16000)))
        frames += struct.pack("<h", sample)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return wav_path


@function_tool()
async def toggle_soundscape(kind: str = "rain", action: str = "start") -> str:
    """Start or stop offline focus soundscapes: rain, brown_noise, cafe, or lofi."""
    k = (kind or "rain").strip().lower()
    if k not in ("rain", "brown_noise", "cafe", "lofi"):
        k = "rain"
    act = (action or "start").strip().lower()
    if act in ("stop", "off", "mute"):
        if os.name == "nt":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        return "Stopped ambient soundscape."

    wav_path = await asyncio.to_thread(_generate_soundscape_wav, k)
    if os.name == "nt":
        try:
            import winsound

            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
        except Exception as exc:
            return f"Could not play soundscape: {exc}"
    return f"Playing offline '{k}' focus soundscape in a seamless loop."
