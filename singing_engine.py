"""Production singing engine for Nova on Windows 11 (Python 3.11 + CUDA).

Unified `SingingEngine` providing:
  - Input discovery:
      1. Local music library scanner (ByTune / offline audio) via `rapidfuzz`
      2. Spotify URL bridge via `spotDL`
      3. Universal search & download via `ytmusicapi` + `yt-dlp` (Indian regional & global)
  - Time-synced `.lrc` lyrics via `syncedlyrics` (+ direct LRCLIB fallback)
  - Pipeline 1 (AI Song Cover): `audio-separator` (CUDA MDX-Net/Demucs) ->
    RVC v2 (`ultimate-rvc` / `urvc` CLI / `rvc-python`) -> `pydub`/`ffmpeg` mix
  - Pipeline 2 (Custom Lyrics): local `ACE-Step 1.5` REST API (primary) ->
    `Bark` with `♪` musical note tokens (lightweight fallback)
  - Local SHA-256 cache (`./ai_song_cache/`) for instant replay
  - Async background-thread execution with VRAM cleanup & speakable status callbacks

All heavy libraries are imported lazily so importing this module stays fast and safe
even when optional GPU packages are not yet installed.
"""

from __future__ import annotations

import asyncio
import difflib
import gc
import hashlib
import inspect
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple, Union

import httpx

logger = logging.getLogger("nova.singing_engine")

StatusCallback = Optional[Callable[[str], Union[None, Awaitable[None]]]]

_AUDIO_EXTS = frozenset({".mp3", ".wav", ".flac", ".m4a"})
_SPOTIFY_URL_RE = re.compile(
    r"^(?:https?://open\.spotify\.com/(?:intl-[a-z]{2}/)?(track|album|playlist)/([A-Za-z0-9]+)"
    r"|spotify:(track|album|playlist):([A-Za-z0-9]+))",
    re.I,
)
_LRC_LINE_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_NO_WINDOW_FLAG = 0x08000000 if os.name == "nt" else 0
_LRCLIB_API = "https://lrclib.net/api"
_USER_AGENT = "NovaVoiceAssistant/2.2 (SingingEngine)"


# =============================================================================
# DATA MODELS & CONFIG
# =============================================================================


@dataclass(frozen=True)
class LyricLine:
    """Single timestamped lyric entry parsed from an LRC file."""

    timestamp_s: float
    text: str


@dataclass
class LyricsResult:
    """Time-synced (or plain fallback) lyrics for a track."""

    title: str
    artist: str
    lrc_text: str = ""
    plain_text: str = ""
    source: str = ""
    lrc_path: Optional[Path] = None
    lines: List[LyricLine] = field(default_factory=list)


@dataclass
class LocalTrack:
    """Indexed track discovered in a local music directory."""

    path: Path
    title: str
    artist: str
    searchable: str


@dataclass
class TrackMetadata:
    """Resolved metadata + local `.wav` path for an audio source."""

    source: str  # local | spotify | ytmusic | yt_dlp
    title: str
    artist: str
    audio_path: Path
    duration_s: Optional[int] = None
    video_id: str = ""
    url: str = ""


@dataclass
class SongResult:
    """Final output returned by `sing_song` or `sing_custom_lyrics`."""

    ok: bool
    pipeline: str  # cover | cover_original_vocals | acestep | bark | cache
    output_path: Optional[Path]
    title: str
    artist: str = ""
    source: str = ""
    cached: bool = False
    used_fallback: bool = False
    lyrics: Optional[LyricsResult] = None
    cache_key: str = ""
    elapsed_s: float = 0.0
    warnings: List[str] = field(default_factory=list)
    error: str = ""


@dataclass
class SingingConfig:
    """Runtime configuration for `SingingEngine` (reads env defaults cleanly)."""

    cache_dir: Path = field(
        default_factory=lambda: Path(os.getenv("NOVA_SONG_CACHE_DIR", "./ai_song_cache"))
    )
    local_music_dirs: Tuple[Path, ...] = field(default_factory=lambda: _default_music_dirs())
    rvc_model_path: Optional[Path] = field(
        default_factory=lambda: _env_path("NOVA_RVC_MODEL_PATH")
    )
    rvc_index_path: Optional[Path] = field(
        default_factory=lambda: _env_path("NOVA_RVC_INDEX_PATH")
    )
    rvc_f0_method: str = field(default_factory=lambda: os.getenv("NOVA_RVC_F0", "fcpe"))
    rvc_index_rate: float = 0.75
    rvc_protect: float = 0.33
    separator_model: str = field(
        default_factory=lambda: os.getenv(
            "NOVA_SEPARATOR_MODEL", "UVR-MDX-NET-Inst_HQ_3.onnx"
        )
    )
    vocal_gain_db: float = 1.5
    instrumental_gain_db: float = -2.0
    allow_original_vocal_fallback: bool = True
    ace_step_url: str = field(
        default_factory=lambda: os.getenv("NOVA_ACESTEP_URL", "http://localhost:8001").rstrip("/")
    )
    ace_step_poll_interval_s: float = 2.5
    ace_step_timeout_s: float = 300.0
    bark_default_speaker: str = "v2/en_speaker_9"
    bark_hindi_speaker: str = "v2/hi_speaker_6"
    bark_use_small_models: bool = True  # Fits comfortably in RTX 3050 A VRAM
    fuzzy_match_threshold: float = 72.0
    fetch_lyrics: bool = True
    device: str = "auto"  # auto | cuda | cpu


def _env_path(key: str) -> Optional[Path]:
    raw = os.getenv(key, "").strip()
    return Path(raw).expanduser() if raw else None


def _default_music_dirs() -> Tuple[Path, ...]:
    raw = os.getenv("NOVA_MUSIC_DIRS", "").strip()
    if raw:
        return tuple(Path(p.strip()).expanduser() for p in raw.split(os.pathsep) if p.strip())
    home_music = Path.home() / "Music"
    return (home_music,) if home_music.is_dir() else ()


# =============================================================================
# UTILITY HELPERS
# =============================================================================


def _sanitize_slug(text: str, max_len: int = 48) -> str:
    slug = _SAFE_NAME_RE.sub("_", (text or "song").strip()).strip("_.-")
    return (slug or "song")[:max_len]


def _sha256_key(*parts: Any) -> str:
    blob = "|".join(str(p or "").strip().lower() for p in parts)
    return hashlib.sha256(blob.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _is_spotify_url(query: str) -> bool:
    return bool(_SPOTIFY_URL_RE.match((query or "").strip()))


def _detect_cuda(requested: str = "auto") -> str:
    """Detect CUDA availability safely without failing when torch is absent."""
    req = (requested or "auto").strip().lower()
    if req in ("cpu", "cuda"):
        return req
    try:
        import torch  # type: ignore[import-not-found]

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def _cleanup_gpu_memory() -> None:
    """Release cached VRAM between heavy pipeline stages (crucial on RTX 3050 A)."""
    gc.collect()
    try:
        import torch  # type: ignore[import-not-found]

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _find_cli(name: str) -> Optional[str]:
    """Find a CLI on PATH or next to the active Python executable (e.g. .venv/Scripts)."""
    found = shutil.which(name)
    if found:
        return found
    scripts_dir = Path(sys.executable).resolve().parent
    for suffix in (".exe", ".cmd", ".bat", ""):
        cand = scripts_dir / f"{name}{suffix}"
        if cand.is_file():
            return str(cand)
    return None


def _find_ffmpeg() -> Optional[str]:
    return _find_cli("ffmpeg")


def _run_subprocess(
    cmd: Sequence[str],
    *,
    cwd: Optional[Path] = None,
    timeout_s: float = 300.0,
) -> subprocess.CompletedProcess[str]:
    """Run an external CLI safely (never shell=True, hides Windows console flash)."""
    return subprocess.run(
        list(cmd),
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        creationflags=_NO_WINDOW_FLAG,
        check=False,
    )


def _convert_to_wav(src: Path, dst: Path, sample_rate: int = 44100) -> Path:
    """Convert any audio file to PCM 16-bit stereo WAV via FFmpeg."""
    if src.suffix.lower() == ".wav" and src.resolve() == dst.resolve():
        return dst
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        if src.suffix.lower() == ".wav":
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            return dst
        raise RuntimeError(
            "FFmpeg is required for audio conversion. Install it with: winget install Gyan.FFmpeg"
        )
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = _run_subprocess(
        [
            ffmpeg,
            "-y",
            "-i",
            str(src),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            str(dst),
        ],
        timeout_s=180.0,
    )
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"FFmpeg conversion failed ({proc.returncode}): {proc.stderr[-300:]}")
    return dst


def parse_lrc(lrc_text: str) -> List[LyricLine]:
    """Parse LRC time-synced lyrics into chronologically sorted `LyricLine` items."""
    out: List[LyricLine] = []
    for raw in (lrc_text or "").splitlines():
        stamps = list(_LRC_LINE_RE.finditer(raw))
        if not stamps:
            continue
        lyric = _LRC_LINE_RE.sub("", raw).strip()
        if not lyric:
            continue
        for m in stamps:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac_raw = m.group(3) or "0"
            frac = int(frac_raw) / (10 ** len(frac_raw))
            out.append(LyricLine(timestamp_s=round(mins * 60 + secs + frac, 3), text=lyric))
    out.sort(key=lambda item: item.timestamp_s)
    return out


def _strip_lrc(lrc_text: str) -> str:
    return "\n".join(line.text for line in parse_lrc(lrc_text))


def _fuzzy_score(query: str, candidate: str) -> float:
    """Fuzzy score in [0, 100] using rapidfuzz when installed, else stdlib difflib."""
    q = (query or "").strip().lower()
    c = (candidate or "").strip().lower()
    if not q or not c:
        return 0.0
    try:
        from rapidfuzz import fuzz  # type: ignore[import-not-found]

        return float(max(fuzz.token_set_ratio(q, c), fuzz.WRatio(q, c)))
    except Exception:
        return difflib.SequenceMatcher(None, q, c).ratio() * 100.0


def _parse_filename_metadata(path: Path) -> Tuple[str, str]:
    """Infer (title, artist) from common 'Artist - Title.mp3' filenames."""
    stem = re.sub(r"[_\s]+", " ", path.stem).strip()
    if " - " in stem:
        left, right = stem.split(" - ", 1)
        return right.strip(), left.strip()
    return stem, ""


def _split_custom_lyrics_chunks(lyrics: str, max_chars: int = 160) -> List[str]:
    """Split lyrics into short Bark-friendly phrases wrapped with ♪ musical tokens."""
    lines = [ln.strip() for ln in (lyrics or "").splitlines() if ln.strip()]
    if not lines:
        return []
    chunks: List[str] = []
    buf: List[str] = []
    buf_len = 0
    for line in lines:
        clean = line.strip("♪").strip()
        if not clean:
            continue
        add_len = len(clean) + (3 if buf else 0)
        if buf and buf_len + add_len > max_chars:
            chunks.append("♪ " + " / ".join(buf) + " ♪")
            buf = [clean]
            buf_len = len(clean)
        else:
            buf.append(clean)
            buf_len += add_len
    if buf:
        chunks.append("♪ " + " / ".join(buf) + " ♪")
    return chunks


# =============================================================================
# MAIN ENGINE
# =============================================================================


class SingingEngine:
    """Async, GPU-aware AI singing engine for desktop voice assistants.

    Heavy operations execute on a single dedicated worker thread so:
      1. The assistant's voice/UI asyncio loop never blocks.
      2. Sequential CUDA jobs never contend for RTX 3050 A VRAM.
    """

    def __init__(self, config: Optional[SingingConfig] = None) -> None:
        self.config = config or SingingConfig()
        self.device = _detect_cuda(self.config.device)

        # Cache layout
        self.cache_dir = Path(self.config.cache_dir)
        self.downloads_dir = self.cache_dir / "downloads"
        self.stems_dir = self.cache_dir / "stems"
        self.covers_dir = self.cache_dir / "covers"
        self.custom_dir = self.cache_dir / "custom"
        self.lyrics_dir = self.cache_dir / "lyrics"
        self.index_path = self.cache_dir / "index.json"
        for d in (
            self.downloads_dir,
            self.stems_dir,
            self.covers_dir,
            self.custom_dir,
            self.lyrics_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

        # Single worker serializes GPU access (avoids CUDA OOM on 4-6 GB laptops).
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="singing-gpu")
        self._local_index: List[LocalTrack] = []
        self._local_scanned = False
        self._index: Dict[str, Dict[str, Any]] = self._load_cache_index()

        logger.info("SingingEngine ready (device=%s, cache=%s)", self.device, self.cache_dir)

    def shutdown(self) -> None:
        """Stop the background worker thread cleanly on app exit."""
        self._executor.shutdown(wait=False, cancel_futures=True)

    # -------------------------------------------------------------------------
    # STATUS & CACHE HELPERS
    # -------------------------------------------------------------------------

    async def _emit(self, callback: StatusCallback, message: str) -> None:
        logger.info("[SingingEngine] %s", message)
        if callback is None:
            return
        try:
            maybe = callback(message)
            if inspect.isawaitable(maybe):
                await maybe
        except Exception as exc:
            logger.debug("Status callback error ignored: %s", exc)

    def _load_cache_index(self) -> Dict[str, Dict[str, Any]]:
        if not self.index_path.is_file():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_cache_entry(self, key: str, meta: Dict[str, Any]) -> None:
        self._index[key] = meta
        try:
            _atomic_write_text(
                self.index_path, json.dumps(self._index, indent=2, ensure_ascii=False)
            )
        except OSError as exc:
            logger.warning("Failed to persist cache index: %s", exc)

    def _lookup_cache(self, key: str) -> Optional[SongResult]:
        entry = self._index.get(key)
        if not entry:
            return None
        out = Path(str(entry.get("output_path", "")))
        if not out.is_file() or out.stat().st_size == 0:
            return None
        lyrics: Optional[LyricsResult] = None
        lrc_path_str = entry.get("lrc_path")
        if lrc_path_str:
            lp = Path(str(lrc_path_str))
            if lp.is_file():
                lrc_txt = lp.read_text(encoding="utf-8", errors="replace")
                lyrics = LyricsResult(
                    title=str(entry.get("title", "")),
                    artist=str(entry.get("artist", "")),
                    lrc_text=lrc_txt,
                    plain_text=_strip_lrc(lrc_txt),
                    source="cache",
                    lrc_path=lp,
                    lines=parse_lrc(lrc_txt),
                )
        return SongResult(
            ok=True,
            pipeline="cache",
            output_path=out,
            title=str(entry.get("title", "")),
            artist=str(entry.get("artist", "")),
            source=str(entry.get("source", "cache")),
            cached=True,
            used_fallback=bool(entry.get("used_fallback", False)),
            lyrics=lyrics,
            cache_key=key,
            warnings=list(entry.get("warnings") or []),
        )

    def _cover_cache_key(self, query: str, pitch_shift: int) -> str:
        return _sha256_key(
            "cover",
            query,
            pitch_shift,
            str(self.config.rvc_model_path or "no_rvc"),
            self.config.separator_model,
            self.config.vocal_gain_db,
            self.config.instrumental_gain_db,
        )

    def _custom_cache_key(self, lyrics: str, style_prompt: str, duration_s: int) -> str:
        return _sha256_key("custom", lyrics, style_prompt, duration_s, self.config.ace_step_url)

    async def _run_bg(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, lambda: fn(*args, **kwargs))

    # -------------------------------------------------------------------------
    # A. SONG DISCOVERY & AUDIO FETCHING
    # -------------------------------------------------------------------------

    def _scan_local_library_sync(self, refresh: bool = False) -> List[LocalTrack]:
        if self._local_scanned and not refresh:
            return self._local_index
        tracks: List[LocalTrack] = []
        for root in self.config.local_music_dirs:
            if not root.is_dir():
                continue
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in _AUDIO_EXTS:
                    continue
                title, artist = _parse_filename_metadata(path)
                searchable = f"{title} {artist} {path.parent.name}".strip()
                tracks.append(
                    LocalTrack(path=path, title=title, artist=artist, searchable=searchable)
                )
        self._local_index = tracks
        self._local_scanned = True
        return tracks

    async def scan_local_library(self, refresh: bool = False) -> List[LocalTrack]:
        """Scan configured local music folders (e.g., ByTune / offline downloads)."""
        return await asyncio.to_thread(self._scan_local_library_sync, refresh)

    def _match_local_track_sync(self, query: str) -> Optional[LocalTrack]:
        tracks = self._scan_local_library_sync()
        if not tracks:
            return None
        best_track: Optional[LocalTrack] = None
        best_score = 0.0
        for track in tracks:
            score = max(
                _fuzzy_score(query, track.title),
                _fuzzy_score(query, track.searchable),
            )
            if score > best_score:
                best_score = score
                best_track = track
        if best_track and best_score >= self.config.fuzzy_match_threshold:
            logger.info("Matched local track '%s' (score=%.1f)", best_track.path.name, best_score)
            return best_track
        return None

    def _download_spotify_sync(self, spotify_url: str, key: str) -> TrackMetadata:
        """Resolve a Spotify track/playlist URL via `spotdl` and return a local `.wav`."""
        url = spotify_url.strip()
        if not _is_spotify_url(url):
            raise ValueError(f"Unsupported Spotify URL: {url}")
        spotdl_bin = _find_cli("spotdl")
        if not spotdl_bin:
            raise RuntimeError("spotDL is not installed. Run: pip install spotdl")
        if not _find_ffmpeg():
            raise RuntimeError("FFmpeg is required by spotDL. Run: winget install Gyan.FFmpeg")

        target_dir = self.downloads_dir / f"sp_{key}"
        target_dir.mkdir(parents=True, exist_ok=True)
        existing = sorted(target_dir.glob("*.wav"))
        if existing:
            wav = existing[0]
            title, artist = _parse_filename_metadata(wav)
            return TrackMetadata("spotify", title, artist, wav, url=url)

        cmd = [
            spotdl_bin,
            "download",
            url,
            "--format",
            "wav",
            "--output",
            str(target_dir / "{artists} - {title}.{output-ext}"),
        ]
        proc = _run_subprocess(cmd, cwd=target_dir, timeout_s=240.0)
        wavs = sorted(target_dir.glob("*.wav"))
        if not wavs:
            # Fallback: grab any audio produced and convert via ffmpeg.
            others = [p for p in sorted(target_dir.iterdir()) if p.suffix.lower() in _AUDIO_EXTS]
            if not others:
                raise RuntimeError(
                    f"spotDL failed to fetch '{url}' ({proc.returncode}): {proc.stderr[-300:]}"
                )
            wav = _convert_to_wav(others[0], target_dir / f"{others[0].stem}.wav")
        else:
            wav = wavs[0]

        title, artist = _parse_filename_metadata(wav)
        return TrackMetadata("spotify", title, artist, wav, url=url)

    def _search_ytmusic_sync(self, query: str) -> Optional[Dict[str, Any]]:
        """Find best official audio match on YouTube Music (great for Indian regional songs)."""
        try:
            from ytmusicapi import YTMusic  # type: ignore[import-not-found]
        except Exception as exc:
            logger.debug("ytmusicapi unavailable: %s", exc)
            return None
        try:
            yt = YTMusic()
            hits = yt.search(query=query, filter="songs", limit=5) or []
            if not hits:
                hits = yt.search(query=query, filter="videos", limit=5) or []
            for hit in hits:
                vid = hit.get("videoId")
                if not vid:
                    continue
                artists = ", ".join(
                    str(a.get("name", "")) for a in (hit.get("artists") or []) if a.get("name")
                )
                return {
                    "video_id": str(vid),
                    "title": str(hit.get("title") or query),
                    "artist": artists,
                    "duration_s": hit.get("duration_seconds"),
                    "url": f"https://music.youtube.com/watch?v={vid}",
                }
        except Exception as exc:
            logger.warning("ytmusicapi search failed: %s", exc)
        return None

    def _download_ytdlp_sync(
        self,
        query_or_url: str,
        key: str,
        *,
        hint_title: str = "",
        hint_artist: str = "",
        duration_s: Optional[int] = None,
        video_id: str = "",
    ) -> TrackMetadata:
        """Download bestaudio via `yt-dlp` and convert to 44.1 kHz `.wav` via FFmpeg."""
        try:
            import yt_dlp  # type: ignore[import-not-found]
        except Exception as exc:
            raise RuntimeError("yt-dlp is not installed. Run: pip install yt-dlp") from exc

        ffmpeg = _find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError(
                "FFmpeg is required by yt-dlp to output .wav. Run: winget install Gyan.FFmpeg"
            )

        out_base = self.downloads_dir / f"yt_{key}"
        out_wav = out_base.with_suffix(".wav")
        if out_wav.is_file() and out_wav.stat().st_size > 0:
            return TrackMetadata(
                source="ytmusic" if video_id else "yt_dlp",
                title=hint_title or query_or_url,
                artist=hint_artist,
                audio_path=out_wav,
                duration_s=duration_s,
                video_id=video_id,
                url=query_or_url if query_or_url.startswith("http") else "",
            )

        target = (
            query_or_url
            if query_or_url.startswith(("http://", "https://"))
            else f"ytsearch1:{query_or_url} official audio"
        )
        ydl_opts: Dict[str, Any] = {
            "format": "bestaudio/best",
            "outtmpl": str(out_base) + ".%(ext)s",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "wav",
                    "preferredquality": "0",
                }
            ],
            "postprocessor_args": ["-ar", "44100", "-ac", "2"],
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target, download=True)

        if isinstance(info, dict) and "entries" in info and info["entries"]:
            info = info["entries"][0]
        if not out_wav.is_file():
            matches = sorted(self.downloads_dir.glob(f"yt_{key}.*"))
            if not matches:
                raise RuntimeError(f"yt-dlp did not produce audio for '{query_or_url}'.")
            out_wav = _convert_to_wav(matches[0], out_wav)

        title = hint_title or str((info or {}).get("title") or query_or_url)
        artist = hint_artist or str((info or {}).get("artist") or (info or {}).get("uploader") or "")
        dur = duration_s or (info or {}).get("duration")
        vid = video_id or str((info or {}).get("id") or "")
        url = str((info or {}).get("webpage_url") or "")
        return TrackMetadata(
            source="ytmusic" if video_id else "yt_dlp",
            title=title,
            artist=artist,
            audio_path=out_wav,
            duration_s=int(dur) if dur else None,
            video_id=vid,
            url=url,
        )

    async def _resolve_audio(
        self, query: str, key: str, on_status_update: StatusCallback
    ) -> TrackMetadata:
        clean = (query or "").strip()
        if not clean:
            raise ValueError("Song query cannot be empty.")

        # 1. Spotify URL bridge (spotDL)
        if _is_spotify_url(clean):
            await self._emit(on_status_update, "Resolving Spotify link and fetching track...")
            return await asyncio.to_thread(self._download_spotify_sync, clean, key)

        # 2. Local music library (ByTune / offline MP3/WAV/FLAC/M4A)
        await self._emit(on_status_update, "Checking your local music library...")
        local = await asyncio.to_thread(self._match_local_track_sync, clean)
        if local is not None:
            cached_wav = self.downloads_dir / f"local_{key}.wav"
            wav = await asyncio.to_thread(_convert_to_wav, local.path, cached_wav)
            return TrackMetadata("local", local.title, local.artist, wav)

        # 3. Universal search via ytmusicapi + download via yt-dlp
        await self._emit(on_status_update, f"Fetching track '{clean}'...")
        yt_hit = await asyncio.to_thread(self._search_ytmusic_sync, clean)
        if yt_hit:
            return await asyncio.to_thread(
                self._download_ytdlp_sync,
                yt_hit["url"],
                key,
                hint_title=yt_hit["title"],
                hint_artist=yt_hit["artist"],
                duration_s=yt_hit["duration_s"],
                video_id=yt_hit["video_id"],
            )
        return await asyncio.to_thread(self._download_ytdlp_sync, clean, key)

    # -------------------------------------------------------------------------
    # B. TIME-SYNCED LYRICS (.lrc)
    # -------------------------------------------------------------------------

    def _fetch_lyrics_sync(
        self, title: str, artist: str = "", duration_s: Optional[int] = None
    ) -> Optional[LyricsResult]:
        clean_title = (title or "").strip()
        if not clean_title:
            return None
        key = _sha256_key("lrc", clean_title, artist)
        lrc_file = self.lyrics_dir / f"{_sanitize_slug(clean_title)}_{key}.lrc"
        if lrc_file.is_file():
            txt = lrc_file.read_text(encoding="utf-8", errors="replace")
            if txt.strip():
                return LyricsResult(
                    title=clean_title,
                    artist=artist,
                    lrc_text=txt,
                    plain_text=_strip_lrc(txt),
                    source="cache",
                    lrc_path=lrc_file,
                    lines=parse_lrc(txt),
                )

        query = f"{clean_title} {artist}".strip()
        lrc_text: Optional[str] = None
        source = ""

        # Primary: syncedlyrics (LRCLIB + NetEase + Musixmatch)
        try:
            import syncedlyrics  # type: ignore[import-not-found]

            res = syncedlyrics.search(query, providers=["Lrclib", "NetEase", "Musixmatch"])
            if res and res.strip():
                lrc_text = res.strip()
                source = "syncedlyrics"
        except Exception as exc:
            logger.debug("syncedlyrics lookup skipped: %s", exc)

        # Direct fallback: LRCLIB REST API
        if not lrc_text:
            try:
                with httpx.Client(
                    timeout=8.0,
                    follow_redirects=True,
                    headers={"User-Agent": _USER_AGENT},
                ) as client:
                    params: Dict[str, Any] = {"q": query}
                    if artist:
                        params["track_name"] = clean_title
                        params["artist_name"] = artist
                        if duration_s:
                            params["duration"] = duration_s
                        r = client.get(f"{_LRCLIB_API}/get", params=params)
                        if r.status_code == 200:
                            item = r.json()
                            lrc_text = (item.get("syncedLyrics") or item.get("plainLyrics") or "").strip()
                            source = "lrclib"
                    if not lrc_text:
                        r = client.get(f"{_LRCLIB_API}/search", params={"q": query})
                        if r.status_code == 200:
                            items = r.json() or []
                            for item in items:
                                cand = (item.get("syncedLyrics") or item.get("plainLyrics") or "").strip()
                                if cand:
                                    lrc_text = cand
                                    source = "lrclib"
                                    break
            except Exception as exc:
                logger.debug("LRCLIB direct lookup failed: %s", exc)

        if not lrc_text:
            return None

        _atomic_write_text(lrc_file, lrc_text)
        lines = parse_lrc(lrc_text)
        plain = _strip_lrc(lrc_text) if lines else lrc_text
        return LyricsResult(
            title=clean_title,
            artist=artist,
            lrc_text=lrc_text if lines else "",
            plain_text=plain,
            source=source,
            lrc_path=lrc_file,
            lines=lines,
        )

    async def fetch_synced_lyrics(
        self, title: str, artist: str = "", duration_s: Optional[int] = None
    ) -> Optional[LyricsResult]:
        """Fetch time-synced `.lrc` lyrics for karaoke display / line-by-line sync."""
        return await asyncio.to_thread(self._fetch_lyrics_sync, title, artist, duration_s)

    # -------------------------------------------------------------------------
    # C. PIPELINE 1 — EXISTING SONG AI COVER (Separate -> RVC v2 -> Mix)
    # -------------------------------------------------------------------------

    def _separate_stems_sync(self, audio_path: Path, key: str) -> Tuple[Path, Path]:
        """Separate `audio_path` into `(vocals.wav, instrumental.wav)` via `audio-separator`."""
        stem_dir = self.stems_dir / key
        vocals_out = stem_dir / "vocals.wav"
        inst_out = stem_dir / "instrumental.wav"
        if vocals_out.is_file() and inst_out.is_file():
            return vocals_out, inst_out

        stem_dir.mkdir(parents=True, exist_ok=True)
        try:
            from audio_separator.separator import Separator  # type: ignore[import-not-found]
        except Exception as exc:
            raise RuntimeError(
                "audio-separator is not installed. Run: pip install audio-separator[gpu]"
            ) from exc

        separator = Separator(output_dir=str(stem_dir), output_format="WAV")
        separator.load_model(model_filename=self.config.separator_model)
        produced = separator.separate(str(audio_path))
        _cleanup_gpu_memory()

        paths = [Path(p) if Path(p).is_absolute() else stem_dir / p for p in produced]
        vocal_cand = next((p for p in paths if "(vocals)" in p.name.lower() or "vocal" in p.name.lower()), None)
        inst_cand = next(
            (
                p
                for p in paths
                if p != vocal_cand
                and any(tok in p.name.lower() for tok in ("instrumental", "no_vocals", "no vocal", "other"))
            ),
            None,
        )
        if vocal_cand is None or inst_cand is None:
            raise RuntimeError(f"Could not identify vocal/instrumental stems from: {[p.name for p in paths]}")

        if vocal_cand.resolve() != vocals_out.resolve():
            shutil.move(str(vocal_cand), str(vocals_out))
        if inst_cand.resolve() != inst_out.resolve():
            shutil.move(str(inst_cand), str(inst_out))
        return vocals_out, inst_out

    def _convert_vocals_rvc_sync(
        self, vocals_path: Path, out_path: Path, pitch_shift: int
    ) -> Tuple[Path, bool, str]:
        """Run RVC v2 voice conversion. Returns `(path, converted, warning)`."""
        model_path = self.config.rvc_model_path
        if model_path is None or not model_path.is_file():
            msg = "No RVC .pth voice model configured (set NOVA_RVC_MODEL_PATH)."
            if self.config.allow_original_vocal_fallback:
                return vocals_path, False, msg
            raise RuntimeError(msg)

        index_path = (
            str(self.config.rvc_index_path)
            if self.config.rvc_index_path and self.config.rvc_index_path.is_file()
            else ""
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        errors: List[str] = []

        # Attempt 1: ultimate-rvc Python VoiceConverter API
        try:
            from ultimate_rvc.rvc.infer.infer import VoiceConverter  # type: ignore[import-not-found]

            converter = VoiceConverter()
            converter.convert_audio(
                audio_input_path=str(vocals_path),
                audio_output_path=str(out_path),
                model_path=str(model_path),
                index_path=index_path,
                pitch=int(pitch_shift),
                f0_method=self.config.rvc_f0_method,
                index_rate=self.config.rvc_index_rate,
                protect=self.config.rvc_protect,
            )
            _cleanup_gpu_memory()
            if out_path.is_file() and out_path.stat().st_size > 0:
                return out_path, True, ""
        except Exception as exc:
            errors.append(f"ultimate-rvc API: {exc}")

        # Attempt 2: rvc-python lightweight API
        try:
            from rvc_python.infer import RVCInference  # type: ignore[import-not-found]

            rvc = RVCInference(device=f"{self.device}:0" if self.device == "cuda" else "cpu")
            rvc.load_model(str(model_path))
            rvc.set_params(
                f0method=self.config.rvc_f0_method,
                f0up_key=int(pitch_shift),
                index_rate=self.config.rvc_index_rate,
                protect=self.config.rvc_protect,
            )
            rvc.infer_file(str(vocals_path), str(out_path))
            _cleanup_gpu_memory()
            if out_path.is_file() and out_path.stat().st_size > 0:
                return out_path, True, ""
        except Exception as exc:
            errors.append(f"rvc-python API: {exc}")

        # Attempt 3: `urvc` CLI fallback
        urvc_bin = _find_cli("urvc")
        if urvc_bin:
            cmd = [
                urvc_bin,
                "cli",
                "audio",
                "convert",
                str(vocals_path),
                str(model_path),
                "--output-path",
                str(out_path),
                "--n-semitones",
                str(int(pitch_shift)),
                "--f0-method",
                self.config.rvc_f0_method,
            ]
            proc = _run_subprocess(cmd, timeout_s=300.0)
            _cleanup_gpu_memory()
            if proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0:
                return out_path, True, ""
            errors.append(f"urvc CLI ({proc.returncode}): {proc.stderr[-200:]}")

        err_msg = "RVC conversion unavailable (" + "; ".join(errors) + ")"
        if self.config.allow_original_vocal_fallback:
            logger.warning("%s — falling back to original vocals.", err_msg)
            return vocals_path, False, err_msg
        raise RuntimeError(err_msg)

    def _mix_stems_sync(self, vocals_path: Path, inst_path: Path, out_path: Path) -> Path:
        """Mix vocals and instrumental cleanly at configured dB levels."""
        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            from pydub import AudioSegment  # type: ignore[import-not-found]

            vocals = AudioSegment.from_file(str(vocals_path)) + self.config.vocal_gain_db
            inst = AudioSegment.from_file(str(inst_path)) + self.config.instrumental_gain_db
            # Match lengths gracefully without chopping trailing fade-outs.
            base, overlay = (inst, vocals) if len(inst) >= len(vocals) else (vocals, inst)
            mixed = base.overlay(overlay)
            if mixed.max_dBFS > -0.5:
                mixed = mixed.apply_gain(-0.5 - mixed.max_dBFS)
            mixed.export(str(out_path), format="wav")
            return out_path
        except Exception as exc:
            logger.debug("pydub mix failed (%s), falling back to FFmpeg amix.", exc)

        ffmpeg = _find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("Neither pydub nor FFmpeg is available for audio mixing.")
        v_gain = f"{self.config.vocal_gain_db}dB"
        i_gain = f"{self.config.instrumental_gain_db}dB"
        proc = _run_subprocess(
            [
                ffmpeg,
                "-y",
                "-i",
                str(vocals_path),
                "-i",
                str(inst_path),
                "-filter_complex",
                f"[0:a]volume={v_gain}[v];[1:a]volume={i_gain}[i];"
                "[v][i]amix=inputs=2:duration=longest:normalize=0[out]",
                "-map",
                "[out]",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "44100",
                str(out_path),
            ],
            timeout_s=180.0,
        )
        if proc.returncode != 0 or not out_path.is_file():
            raise RuntimeError(f"FFmpeg mixing failed ({proc.returncode}): {proc.stderr[-300:]}")
        return out_path

    # -------------------------------------------------------------------------
    # D. PIPELINE 2 — CUSTOM LYRICS (ACE-Step 1.5 -> Bark ♪ Fallback)
    # -------------------------------------------------------------------------

    def _generate_acestep_sync(
        self, lyrics: str, style_prompt: str, duration_s: int, out_wav: Path
    ) -> Path:
        """Call local ACE-Step 1.5 async task API (`http://localhost:8001`)."""
        base = self.config.ace_step_url
        with httpx.Client(timeout=30.0) as client:
            health = client.get(f"{base}/health", timeout=2.5)
            health.raise_for_status()

            payload = {
                "prompt": style_prompt or "expressive warm pop vocal with soft acoustic backing",
                "lyrics": lyrics,
                "tags": style_prompt or "vocal, melodic, studio quality",
                "duration": max(10, min(240, int(duration_s))),
            }
            submit = client.post(f"{base}/release_task", json=payload)
            submit.raise_for_status()
            submit_json = submit.json()
            task_id = (
                submit_json.get("data", {}).get("task_id")
                if isinstance(submit_json.get("data"), dict)
                else submit_json.get("task_id")
            )
            if not task_id:
                raise RuntimeError(f"ACE-Step did not return a task_id: {submit_json}")

            deadline = time.monotonic() + self.config.ace_step_timeout_s
            audio_remote_path: Optional[str] = None
            while time.monotonic() < deadline:
                poll = client.post(f"{base}/query_result", json={"task_ids": [task_id]})
                poll.raise_for_status()
                items = (poll.json().get("data") or [])
                entry = items[0] if items else {}
                status = entry.get("status")
                if status == 1:
                    audio_remote_path = entry.get("audio_path")
                    break
                if status == 2:
                    raise RuntimeError(f"ACE-Step task failed: {entry.get('error', 'unknown')}")
                time.sleep(self.config.ace_step_poll_interval_s)

            if not audio_remote_path:
                raise TimeoutError("ACE-Step generation timed out.")

            audio_resp = client.get(
                f"{base}/v1/audio", params={"path": audio_remote_path}, timeout=60.0
            )
            audio_resp.raise_for_status()

            raw_ext = Path(urllib.parse.urlparse(audio_remote_path).path).suffix or ".mp3"
            tmp_raw = out_wav.with_suffix(raw_ext)
            tmp_raw.parent.mkdir(parents=True, exist_ok=True)
            tmp_raw.write_bytes(audio_resp.content)

        if tmp_raw.suffix.lower() != ".wav":
            _convert_to_wav(tmp_raw, out_wav)
            try:
                tmp_raw.unlink(missing_ok=True)
            except OSError:
                pass
        else:
            tmp_raw.replace(out_wav)
        return out_wav

    def _generate_bark_sync(self, lyrics: str, style_prompt: str, out_wav: Path) -> Path:
        """Lightweight fallback using Suno Bark with ♪ musical note tokens."""
        try:
            import numpy as np  # type: ignore[import-not-found]
            from bark import SAMPLE_RATE, generate_audio, preload_models  # type: ignore[import-not-found]
            from scipy.io.wavfile import write as write_wav  # type: ignore[import-not-found]
        except Exception as exc:
            raise RuntimeError(
                "Bark fallback is not installed. Run: "
                "pip install git+https://github.com/suno-ai/bark.git scipy"
            ) from exc

        if self.config.bark_use_small_models:
            os.environ.setdefault("SUNO_USE_SMALL_MODELS", "True")
        if self.device == "cpu":
            os.environ.setdefault("SUNO_OFFLOAD_CPU", "True")

        preload_models()
        speaker = (
            self.config.bark_hindi_speaker
            if _DEVANAGARI_RE.search(lyrics) or "hindi" in (style_prompt or "").lower()
            else self.config.bark_default_speaker
        )
        chunks = _split_custom_lyrics_chunks(lyrics)
        if not chunks:
            raise ValueError("Custom lyrics are empty.")

        silence = np.zeros(int(SAMPLE_RATE * 0.25), dtype=np.float32)
        pieces: List[Any] = []
        for idx, chunk in enumerate(chunks):
            wav_arr = generate_audio(chunk, history_prompt=speaker)
            pieces.append(np.asarray(wav_arr, dtype=np.float32))
            if idx < len(chunks) - 1:
                pieces.append(silence)

        combined = np.concatenate(pieces)
        peak = float(np.max(np.abs(combined))) or 1.0
        if peak > 1.0:
            combined = combined / peak
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        write_wav(str(out_wav), SAMPLE_RATE, np.int16(combined * 32767))
        _cleanup_gpu_memory()
        return out_wav

    # -------------------------------------------------------------------------
    # PUBLIC ASYNC METHODS
    # -------------------------------------------------------------------------

    async def sing_song(
        self,
        query: str,
        *,
        pitch_shift: int = 0,
        force_refresh: bool = False,
        on_status_update: StatusCallback = None,
    ) -> SongResult:
        """Pipeline 1: Discover, download, separate, convert voice (RVC), mix & cache."""
        started = time.monotonic()
        clean_query = (query or "").strip()
        if not clean_query:
            return SongResult(
                ok=False,
                pipeline="cover",
                output_path=None,
                title="",
                error="Please tell me which song to sing.",
            )

        key = self._cover_cache_key(clean_query, pitch_shift)
        if not force_refresh:
            await self._emit(on_status_update, "Checking my song cache...")
            cached = self._lookup_cache(key)
            if cached is not None:
                cached.elapsed_s = round(time.monotonic() - started, 2)
                await self._emit(on_status_update, "Found it in my cache! Ready to sing!")
                return cached

        warnings: List[str] = []
        lyrics_task: Optional[asyncio.Task[Optional[LyricsResult]]] = None
        try:
            track = await self._resolve_audio(clean_query, key, on_status_update)

            # Kick off synced lyrics lookup concurrently with GPU stem separation.
            lyrics_task = (
                asyncio.create_task(
                    self.fetch_synced_lyrics(track.title, track.artist, track.duration_s)
                )
                if self.config.fetch_lyrics
                else None
            )

            await self._emit(on_status_update, "Separating vocals and backing music...")
            vocals_wav, inst_wav = await self._run_bg(
                self._separate_stems_sync, track.audio_path, key
            )

            await self._emit(on_status_update, "Warming up my voice...")
            converted_out = self.stems_dir / key / "converted_vocals.wav"
            final_vocals, converted, rvc_warn = await self._run_bg(
                self._convert_vocals_rvc_sync, vocals_wav, converted_out, pitch_shift
            )
            if rvc_warn:
                warnings.append(rvc_warn)
                await self._emit(
                    on_status_update,
                    "No custom voice model ready yet, using original vocals with the backing track.",
                )

            await self._emit(on_status_update, "Mixing vocals and music together...")
            out_wav = self.covers_dir / f"{_sanitize_slug(track.title)}_{key}.wav"
            await self._run_bg(self._mix_stems_sync, final_vocals, inst_wav, out_wav)

            lyrics: Optional[LyricsResult] = None
            if lyrics_task is not None:
                try:
                    lyrics = await lyrics_task
                except Exception as lrc_exc:
                    warnings.append(f"Lyrics fetch failed: {lrc_exc}")

            pipeline = "cover" if converted else "cover_original_vocals"
            self._save_cache_entry(
                key,
                {
                    "title": track.title,
                    "artist": track.artist,
                    "source": track.source,
                    "pipeline": pipeline,
                    "output_path": str(out_wav),
                    "lrc_path": str(lyrics.lrc_path) if lyrics and lyrics.lrc_path else None,
                    "used_fallback": not converted,
                    "warnings": warnings,
                    "created_at": time.time(),
                },
            )
            await self._emit(on_status_update, "Ready to sing!")
            return SongResult(
                ok=True,
                pipeline=pipeline,
                output_path=out_wav,
                title=track.title,
                artist=track.artist,
                source=track.source,
                cached=False,
                used_fallback=not converted,
                lyrics=lyrics,
                cache_key=key,
                elapsed_s=round(time.monotonic() - started, 2),
                warnings=warnings,
            )
        except Exception as exc:
            if lyrics_task is not None and not lyrics_task.done():
                lyrics_task.cancel()
            logger.exception("sing_song failed for '%s'", clean_query)
            await self._emit(on_status_update, f"Sorry, I couldn't prepare that song: {exc}")
            return SongResult(
                ok=False,
                pipeline="cover",
                output_path=None,
                title=clean_query,
                cache_key=key,
                elapsed_s=round(time.monotonic() - started, 2),
                warnings=warnings,
                error=str(exc),
            )

    async def sing_custom_lyrics(
        self,
        lyrics: str,
        style_prompt: str = "",
        *,
        duration_s: int = 30,
        force_refresh: bool = False,
        on_status_update: StatusCallback = None,
    ) -> SongResult:
        """Pipeline 2: Generate original singing audio from custom user lyrics.

        Primary: Local ACE-Step 1.5 REST server (`http://localhost:8001`).
        Fallback: Suno Bark with `♪` musical note tokens.
        """
        started = time.monotonic()
        clean_lyrics = (lyrics or "").strip()
        if not clean_lyrics:
            return SongResult(
                ok=False,
                pipeline="acestep",
                output_path=None,
                title="",
                error="Custom lyrics cannot be empty.",
            )

        clean_style = (style_prompt or "").strip()
        key = self._custom_cache_key(clean_lyrics, clean_style, duration_s)
        if not force_refresh:
            await self._emit(on_status_update, "Checking my song cache...")
            cached = self._lookup_cache(key)
            if cached is not None:
                cached.elapsed_s = round(time.monotonic() - started, 2)
                await self._emit(on_status_update, "Found your custom song in cache! Ready to sing!")
                return cached

        title = clean_lyrics.splitlines()[0][:40].strip() or "Custom Song"
        out_wav = self.custom_dir / f"{_sanitize_slug(title)}_{key}.wav"
        warnings: List[str] = []

        # Primary: ACE-Step 1.5
        try:
            await self._emit(on_status_update, "Composing your song with ACE-Step...")
            await self._run_bg(
                self._generate_acestep_sync, clean_lyrics, clean_style, duration_s, out_wav
            )
            self._save_cache_entry(
                key,
                {
                    "title": title,
                    "artist": "Nova (Original)",
                    "source": "acestep",
                    "pipeline": "acestep",
                    "output_path": str(out_wav),
                    "lrc_path": None,
                    "used_fallback": False,
                    "warnings": warnings,
                    "created_at": time.time(),
                },
            )
            await self._emit(on_status_update, "Ready to sing!")
            return SongResult(
                ok=True,
                pipeline="acestep",
                output_path=out_wav,
                title=title,
                artist="Nova (Original)",
                source="acestep",
                cached=False,
                used_fallback=False,
                cache_key=key,
                elapsed_s=round(time.monotonic() - started, 2),
                warnings=warnings,
            )
        except Exception as ace_exc:
            warnings.append(f"ACE-Step unavailable: {ace_exc}")
            logger.info("ACE-Step failed (%s); falling back to Bark.", ace_exc)

        # Fallback: Bark with ♪ note tokens
        try:
            await self._emit(
                on_status_update, "ACE-Step isn't running, warming up Bark backup voice..."
            )
            await self._run_bg(self._generate_bark_sync, clean_lyrics, clean_style, out_wav)
            self._save_cache_entry(
                key,
                {
                    "title": title,
                    "artist": "Nova (Original)",
                    "source": "bark",
                    "pipeline": "bark",
                    "output_path": str(out_wav),
                    "lrc_path": None,
                    "used_fallback": True,
                    "warnings": warnings,
                    "created_at": time.time(),
                },
            )
            await self._emit(on_status_update, "Ready to sing!")
            return SongResult(
                ok=True,
                pipeline="bark",
                output_path=out_wav,
                title=title,
                artist="Nova (Original)",
                source="bark",
                cached=False,
                used_fallback=True,
                cache_key=key,
                elapsed_s=round(time.monotonic() - started, 2),
                warnings=warnings,
            )
        except Exception as bark_exc:
            warnings.append(f"Bark fallback failed: {bark_exc}")
            await self._emit(on_status_update, f"Couldn't generate custom song: {bark_exc}")
            return SongResult(
                ok=False,
                pipeline="bark",
                output_path=None,
                title=title,
                cache_key=key,
                elapsed_s=round(time.monotonic() - started, 2),
                warnings=warnings,
                error=f"Both ACE-Step and Bark failed: {'; '.join(warnings)}",
            )

    def get_cache_summary(self) -> Dict[str, Any]:
        """Return lightweight stats about `./ai_song_cache/` for diagnostics or UI."""
        valid = 0
        total_bytes = 0
        for meta in self._index.values():
            p = Path(str(meta.get("output_path", "")))
            if p.is_file():
                valid += 1
                total_bytes += p.stat().st_size
        return {
            "device": self.device,
            "cache_dir": str(self.cache_dir.resolve()),
            "cached_songs": valid,
            "cache_size_mb": round(total_bytes / (1024 * 1024), 2),
            "rvc_model_configured": bool(
                self.config.rvc_model_path and self.config.rvc_model_path.is_file()
            ),
            "ffmpeg_available": bool(_find_ffmpeg()),
            "local_music_dirs": [str(d) for d in self.config.local_music_dirs],
        }


__all__ = [
    "LocalTrack",
    "LyricLine",
    "LyricsResult",
    "SingingConfig",
    "SingingEngine",
    "SongResult",
    "parse_lrc",
]


if __name__ == "__main__":
    # Minimal smoke check (no downloads or GPU required).
    cfg = SingingConfig()
    sample_lrc = "[00:01.50] Hello world\n[00:05.25] ♪ Sing along ♪\n"
    parsed = parse_lrc(sample_lrc)
    assert len(parsed) == 2 and parsed[0].timestamp_s == 1.5
    assert _is_spotify_url("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b")
    assert not _is_spotify_url("https://evil.example.com/track/123")
    chunks = _split_custom_lyrics_chunks("Line one\nLine two")
    assert chunks and chunks[0].startswith("♪ ") and chunks[0].endswith(" ♪")
    print("singing_engine self-check OK:", asdict(SongResult(True, "cache", None, "demo")))
