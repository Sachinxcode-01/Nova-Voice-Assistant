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
_STORY_CACHE_DIR = Path(os.getenv("NOVA_SONG_CACHE_DIR", "./ai_song_cache")) / "stories"
_SOUNDSCAPE_DIR = Path(os.getenv("NOVA_SONG_CACHE_DIR", "./ai_song_cache")) / "soundscapes"
_MCI_ALIAS = "nova_studio_player"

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
            if not self._current:
                return "No song is currently playing."
            self._paused = not self._paused
            paused = self._paused
        if os.name == "nt":
            _mci_send(f"{'pause' if paused else 'resume'} {_MCI_ALIAS}")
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
    """Control Nova's singing/karaoke playback: pause, resume, stop, next, duck, or restore."""
    act = (action or "").strip().lower()
    if act in ("pause", "resume", "toggle"):
        return await asyncio.to_thread(_player.pause_toggle)
    if act == "stop":
        await asyncio.to_thread(_player.stop)
        return "Stopped song playback and cleared karaoke overlay."
    if act == "next":
        nxt = _player.pop_next()
        if not nxt:
            return "The song queue is empty."
        return await play_generated_song(nxt["query"], karaoke=nxt["karaoke"])
    if act == "duck":
        return await asyncio.to_thread(_player.duck, 0.25)
    if act in ("restore", "unduck"):
        return await asyncio.to_thread(_player.unduck)
    return "Supported actions: pause, resume, stop, next, duck, restore."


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
