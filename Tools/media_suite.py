"""Complete Video & Audio Converter Suite for Nova.

Covers video-to-MP3/MP4/MKV/AVI/MOV/WebM/FLV/WMV/GIF/WebP, audio-to-audio
(MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF, AC3), compression, trimming,
merging, muting/replacing/mixing audio, frame extraction, image slideshows,
resize/rotate/flip/speed, subtitles, media inspection, and batch conversion.

Uses the system ``ffmpeg`` / ``ffprobe`` binaries (zero extra Python deps).
Runs blocking media work in ``asyncio.to_thread`` so real-time voice stays
responsive, and falls back to a Tkinter file picker when paths are omitted.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from livekit.agents import function_tool

try:
    import tkinter as tk
    from tkinter import filedialog

    _TK_AVAILABLE = True
except Exception:
    _TK_AVAILABLE = False

# =============================================================================
# CONSTANTS & FORMAT TABLES
# =============================================================================

_VIDEO_EXTS = (
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".webm",
    ".flv",
    ".wmv",
    ".mpeg",
    ".mpg",
    ".3gp",
    ".ts",
    ".m4v",
    ".ogv",
)

_AUDIO_EXTS = (
    ".mp3",
    ".wav",
    ".m4a",
    ".aac",
    ".flac",
    ".ogg",
    ".opus",
    ".wma",
    ".aiff",
    ".aif",
    ".ac3",
    ".amr",
    ".alac",
)

_MEDIA_EXTS = _VIDEO_EXTS + _AUDIO_EXTS
_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")

# Audio codec + container defaults for clean cross-format conversion.
_AUDIO_PROFILES: dict[str, tuple[str, list[str]]] = {
    "mp3": ("libmp3lame", ["-b:a", "192k"]),
    "wav": ("pcm_s16le", []),
    "m4a": ("aac", ["-b:a", "192k", "-movflags", "+faststart"]),
    "aac": ("aac", ["-b:a", "192k"]),
    "flac": ("flac", []),
    "ogg": ("libvorbis", ["-q:a", "5"]),
    "opus": ("libopus", ["-b:a", "128k"]),
    "wma": ("wmav2", ["-b:a", "192k"]),
    "aiff": ("pcm_s16be", []),
    "ac3": ("ac3", ["-b:a", "192k"]),
    "amr": ("libopencore_amrnb", ["-ar", "8000", "-ac", "1", "-b:a", "12.2k"]),
    "alac": ("alac", ["-movflags", "+faststart"]),
}

_AUDIO_EXT_MAP: dict[str, str] = {
    "alac": ".m4a",
    "aif": ".aiff",
}

_VIDEO_PROFILES: dict[str, tuple[str, str]] = {
    "mp4": ("libx264", "aac"),
    "m4v": ("libx264", "aac"),
    "mkv": ("libx264", "aac"),
    "mov": ("libx264", "aac"),
    "avi": ("mpeg4", "libmp3lame"),
    "webm": ("libvpx-vp9", "libopus"),
    "flv": ("flv", "libmp3lame"),
    "wmv": ("wmv2", "wmav2"),
    "mpeg": ("mpeg2video", "mp2"),
    "mpg": ("mpeg2video", "mp2"),
    "3gp": ("libx264", "aac"),
    "ts": ("libx264", "aac"),
    "ogv": ("libtheora", "libvorbis"),
}

_CODEC_ALIASES: dict[str, str] = {
    "h264": "libx264",
    "x264": "libx264",
    "h265": "libx265",
    "hevc": "libx265",
    "x265": "libx265",
    "vp9": "libvpx-vp9",
    "vp8": "libvpx",
    "av1": "libaom-av1",
    "copy": "copy",
}

_RESOLUTION_MAP: dict[str, tuple[int, int]] = {
    "4k": (3840, 2160),
    "2160p": (3840, 2160),
    "1440p": (2560, 1440),
    "1080p": (1920, 1080),
    "720p": (1280, 720),
    "480p": (854, 480),
    "360p": (640, 360),
    "240p": (426, 240),
}

_QUALITY_PRESETS: dict[str, tuple[str, str]] = {
    "fast": ("veryfast", "24"),
    "balanced": ("medium", "23"),
    "quality": ("slow", "19"),
    "small": ("slow", "28"),
}

_COMPRESS_PRESETS: dict[str, tuple[str, str, int, str]] = {
    "low": ("22", "medium", 0, "160k"),
    "medium": ("26", "medium", 1280, "128k"),
    "high": ("30", "slow", 960, "96k"),
    "extreme": ("34", "slow", 640, "64k"),
}

# =============================================================================
# SHARED HELPERS
# =============================================================================


def _downloads_dir() -> Path:
    d = Path.home() / "Downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _unique_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    idx = 1
    while True:
        cand = path.parent / f"{stem}_{idx}{suffix}"
        if not cand.exists():
            return cand
        idx += 1


def _resolve_output_path(
    source_path: str | Path,
    output_path: str = "",
    tag: str = "converted",
    ext: str = ".mp4",
) -> Path:
    if not ext.startswith("."):
        ext = f".{ext}"
    if output_path and output_path.strip():
        out = Path(output_path.strip()).expanduser()
        if out.is_dir():
            base = Path(source_path).stem if source_path else "media"
            return _unique_path(out / f"{base}_{tag}{ext}")
        out.parent.mkdir(parents=True, exist_ok=True)
        return out
    base = Path(source_path).stem if source_path else "media"
    return _unique_path(_downloads_dir() / f"{base}_{tag}{ext}")


def _find_bin(name: str) -> str:
    path = shutil.which(name)
    if path:
        return path
    winget_link = Path.home() / "AppData/Local/Microsoft/WinGet/Links" / f"{name}.exe"
    if winget_link.is_file():
        return str(winget_link)
    raise RuntimeError(
        f"{name} not found on PATH. Install FFmpeg (e.g. `winget install Gyan.FFmpeg`)."
    )


def _run_ffmpeg(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    ff = _find_bin("ffmpeg")
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", *args]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "ffmpeg failed").strip()
        raise RuntimeError(err[-1200:])
    return res


def _probe_json(path: Path) -> dict[str, Any]:
    fp = _find_bin("ffprobe")
    res = subprocess.run(
        [
            fp,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path.name}: {res.stderr.strip()}")
    return json.loads(res.stdout or "{}")


def _fmt_size(num_bytes: int) -> str:
    n = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} GB"


def _fmt_duration(seconds: float) -> str:
    total = max(0.0, float(seconds))
    hrs = int(total // 3600)
    mins = int((total % 3600) // 60)
    secs = total % 60
    if hrs:
        return f"{hrs:02d}:{mins:02d}:{secs:05.2f}"
    return f"{mins:02d}:{secs:05.2f}"


def _pick_file(title: str, filetypes: Sequence[tuple[str, str]]) -> str:
    if not _TK_AVAILABLE:
        return ""
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        p = filedialog.askopenfilename(title=title, filetypes=list(filetypes))
        root.destroy()
        return p or ""
    except Exception:
        return ""


def _pick_files(title: str, filetypes: Sequence[tuple[str, str]]) -> list[str]:
    if not _TK_AVAILABLE:
        return []
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        paths = filedialog.askopenfilenames(title=title, filetypes=list(filetypes))
        root.destroy()
        return list(paths) if paths else []
    except Exception:
        return []


def _split_paths(raw: str | Sequence[str]) -> list[str]:
    if isinstance(raw, (list, tuple)):
        return [str(p).strip().strip('"').strip("'") for p in raw if str(p).strip()]
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(p).strip() for p in parsed if str(p).strip()]
        except ValueError:
            pass
    sep = ";" if ";" in text else ("," if "," in text and not Path(text).exists() else "\n")
    return [p.strip().strip('"').strip("'") for p in text.split(sep) if p.strip()]


def _ensure_input(path: str, title: str = "Select media file", exts: Sequence[str] = _MEDIA_EXTS) -> Path:
    val = (path or "").strip().strip('"').strip("'")
    if not val:
        ft = [("Media files", " ".join(f"*{e}" for e in exts)), ("All files", "*.*")]
        val = _pick_file(title, ft)
    if not val:
        raise ValueError("No file selected.")
    p = Path(val).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    return p


def _ensure_inputs(
    raw: str | Sequence[str], title: str = "Select media files", exts: Sequence[str] = _MEDIA_EXTS
) -> list[Path]:
    items = _split_paths(raw)
    if not items:
        ft = [("Media files", " ".join(f"*{e}" for e in exts)), ("All files", "*.*")]
        items = _pick_files(title, ft)
    if not items:
        raise ValueError("No files selected.")
    out: list[Path] = []
    for item in items:
        p = Path(item).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        out.append(p)
    return out


def _norm_time(value: str | float | None) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    if not re.match(r"^\d+(?::\d{1,2}){0,2}(?:\.\d+)?$", s):
        raise ValueError(f"Invalid timestamp '{s}' (use seconds like '12.5' or 'HH:MM:SS').")
    return s


def _parse_resolution(res: str) -> tuple[int, int] | None:
    s = (res or "").strip().lower()
    if not s or s == "original":
        return None
    if s in _RESOLUTION_MAP:
        return _RESOLUTION_MAP[s]
    m = re.match(r"^(\d{2,5})\s*[x×:]\s*(\d{2,5})$", s)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    raise ValueError(f"Unknown resolution '{res}' (use 1080p, 720p, 480p, 360p, or WxH).")


def _build_atempo_chain(speed: float) -> str:
    """Chain ffmpeg atempo filters (each supports 0.5..2.0) for arbitrary speed."""
    remaining = float(speed)
    parts: list[str] = []
    while remaining > 2.0 + 1e-6:
        parts.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5 - 1e-6:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:.4f}")
    return ",".join(parts)


def _has_stream(info: dict[str, Any], kind: str) -> bool:
    return any(s.get("codec_type") == kind for s in info.get("streams", []))


def _escape_ff_filter_path(path: Path) -> str:
    # FFmpeg filtergraph syntax requires forward slashes and escaped colons/quotes on Windows.
    return str(path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def _run_tool(fn: Callable[..., str], *args: Any, **kwargs: Any) -> str:
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return f"Error: {exc}"


# =============================================================================
# CORE IMPLEMENTATIONS (pure sync helpers for easy testing)
# =============================================================================


def _encode_audio_sync(
    src_path: Path,
    target_format: str,
    output_path: str = "",
    bitrate: str = "",
    sample_rate: int = 0,
    channels: int = 0,
    start: str = "",
    end: str = "",
    volume: float = 1.0,
    normalize: bool = False,
) -> str:
    fmt = (target_format or "mp3").strip().lower().lstrip(".")
    if fmt == "aif":
        fmt = "aiff"
    if fmt not in _AUDIO_PROFILES:
        supported = ", ".join(sorted(_AUDIO_PROFILES))
        raise ValueError(f"Unsupported audio format '{fmt}'. Supported: {supported}")
    codec, defaults = _AUDIO_PROFILES[fmt]
    ext = _AUDIO_EXT_MAP.get(fmt, f".{fmt}")
    out = _resolve_output_path(src_path, output_path, fmt, ext)

    info = _probe_json(src_path)
    if not _has_stream(info, "audio"):
        raise ValueError(f"No audio track found in {src_path.name}.")

    args: list[str] = []
    ss = _norm_time(start)
    to = _norm_time(end)
    if ss:
        args += ["-ss", ss]
    if to:
        args += ["-to", to]
    args += ["-i", str(src_path), "-vn", "-c:a", codec]

    # Apply default bitrate unless caller overrides or codec is lossless PCM/FLAC/ALAC.
    if bitrate and bitrate.strip():
        args += ["-b:a", bitrate.strip()]
    else:
        args += list(defaults)
    if sample_rate and int(sample_rate) > 0:
        args += ["-ar", str(int(sample_rate))]
    if channels and int(channels) > 0:
        args += ["-ac", str(int(channels))]

    filters: list[str] = []
    if abs(float(volume) - 1.0) > 1e-3:
        filters.append(f"volume={max(0.0, float(volume)):.3f}")
    if normalize:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if filters:
        args += ["-af", ",".join(filters)]

    args.append(str(out))
    _run_ffmpeg(args)
    size = out.stat().st_size
    return f"Converted {src_path.name} -> {fmt.upper()} ({_fmt_size(size)}) -> {out}"


def _video_to_audio_sync(
    input_path: str = "",
    output_format: str = "mp3",
    bitrate: str = "",
    sample_rate: int = 0,
    channels: int = 0,
    start: str = "",
    end: str = "",
    normalize: bool = False,
    output_path: str = "",
) -> str:
    src = _ensure_input(input_path, "Select video to extract audio", _MEDIA_EXTS)
    return _encode_audio_sync(
        src,
        output_format,
        output_path=output_path,
        bitrate=bitrate,
        sample_rate=sample_rate,
        channels=channels,
        start=start,
        end=end,
        normalize=normalize,
    )


def _convert_audio_sync(
    input_path: str = "",
    output_format: str = "mp3",
    bitrate: str = "",
    sample_rate: int = 0,
    channels: int = 0,
    volume: float = 1.0,
    normalize: bool = False,
    output_path: str = "",
) -> str:
    src = _ensure_input(input_path, "Select audio file to convert", _AUDIO_EXTS)
    return _encode_audio_sync(
        src,
        output_format,
        output_path=output_path,
        bitrate=bitrate,
        sample_rate=sample_rate,
        channels=channels,
        volume=volume,
        normalize=normalize,
    )


def _convert_video_sync(
    input_path: str = "",
    output_format: str = "mp4",
    quality: str = "balanced",
    codec: str = "",
    resolution: str = "",
    fps: float = 0.0,
    remove_audio: bool = False,
    output_path: str = "",
) -> str:
    fmt = (output_format or "mp4").strip().lower().lstrip(".")
    if fmt == "gif" or fmt == "webp":
        return _video_to_gif_sync(input_path=input_path, output_format=fmt, output_path=output_path)
    if fmt in _AUDIO_PROFILES:
        return _video_to_audio_sync(input_path=input_path, output_format=fmt, output_path=output_path)
    if fmt not in _VIDEO_PROFILES:
        supported = ", ".join(sorted(_VIDEO_PROFILES))
        raise ValueError(f"Unsupported video format '{fmt}'. Supported: {supported}")

    src = _ensure_input(input_path, "Select video to convert", _VIDEO_EXTS)
    out = _resolve_output_path(src, output_path, fmt, f".{fmt}")
    default_vc, default_ac = _VIDEO_PROFILES[fmt]
    vc = _CODEC_ALIASES.get((codec or "").strip().lower(), codec.strip().lower() if codec.strip() else default_vc)
    preset, crf = _QUALITY_PRESETS.get((quality or "balanced").strip().lower(), _QUALITY_PRESETS["balanced"])

    info = _probe_json(src)
    has_audio = _has_stream(info, "audio")

    args = ["-i", str(src), "-c:v", vc]
    if vc != "copy":
        if vc in ("libx264", "libx265"):
            args += ["-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p"]
        elif vc in ("libvpx-vp9", "libvpx"):
            args += ["-crf", crf, "-b:v", "0"]
        elif vc == "mpeg4":
            args += ["-q:v", "5"]
        elif vc == "wmv2":
            args += ["-q:v", "5"]
        elif vc == "flv":
            args += ["-q:v", "5"]
        elif vc == "libtheora":
            args += ["-q:v", "7"]

    vf: list[str] = []
    res_tuple = _parse_resolution(resolution)
    if res_tuple and vc != "copy":
        w, h = res_tuple
        vf.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")
    if fps and float(fps) > 0 and vc != "copy":
        vf.append(f"fps={float(fps):.3f}")
    if vf:
        args += ["-vf", ",".join(vf)]

    if remove_audio or not has_audio:
        args.append("-an")
    else:
        args += ["-c:a", "copy" if vc == "copy" and fmt in ("mp4", "mkv", "mov") else default_ac]
        if default_ac == "aac":
            args += ["-b:a", "192k"]
        elif default_ac == "libmp3lame":
            args += ["-b:a", "192k"]
        elif default_ac == "libopus":
            args += ["-b:a", "128k"]

    if fmt in ("mp4", "mov", "m4v"):
        args += ["-movflags", "+faststart"]

    args.append(str(out))
    _run_ffmpeg(args)
    return f"Converted {src.name} -> {fmt.upper()} ({_fmt_size(out.stat().st_size)}) -> {out}"


def _video_to_gif_sync(
    input_path: str = "",
    output_format: str = "gif",
    start: str = "",
    duration: float = 0.0,
    fps: int = 12,
    width: int = 480,
    output_path: str = "",
) -> str:
    fmt = (output_format or "gif").strip().lower().lstrip(".")
    if fmt not in ("gif", "webp"):
        raise ValueError("output_format must be 'gif' or 'webp'.")
    src = _ensure_input(input_path, "Select video to convert to GIF/WebP", _VIDEO_EXTS)
    out = _resolve_output_path(src, output_path, fmt, f".{fmt}")

    f_fps = max(1, min(30, int(fps)))
    f_w = max(64, min(1920, int(width)))
    time_args: list[str] = []
    ss = _norm_time(start)
    if ss:
        time_args += ["-ss", ss]
    if duration and float(duration) > 0:
        time_args += ["-t", f"{float(duration):.3f}"]

    if fmt == "webp":
        args = [
            *time_args,
            "-i",
            str(src),
            "-vf",
            f"fps={f_fps},scale={f_w}:-1:flags=lanczos",
            "-loop",
            "0",
            "-c:v",
            "libwebp",
            "-q:v",
            "75",
            "-an",
            str(out),
        ]
        _run_ffmpeg(args)
    else:
        with tempfile.TemporaryDirectory() as td:
            palette = Path(td) / "palette.png"
            scale_expr = f"fps={f_fps},scale={f_w}:-1:flags=lanczos"
            _run_ffmpeg([*time_args, "-i", str(src), "-vf", f"{scale_expr},palettegen", str(palette)])
            _run_ffmpeg(
                [
                    *time_args,
                    "-i",
                    str(src),
                    "-i",
                    str(palette),
                    "-lavfi",
                    f"{scale_expr} [x]; [x][1:v] paletteuse=dither=bayer",
                    str(out),
                ]
            )
    return f"Created {fmt.upper()} ({_fmt_size(out.stat().st_size)}) -> {out}"


def _compress_video_sync(
    input_path: str = "",
    level: str = "medium",
    target_mb: float = 0.0,
    codec: str = "h264",
    output_path: str = "",
) -> str:
    src = _ensure_input(input_path, "Select video to compress", _VIDEO_EXTS)
    out = _resolve_output_path(src, output_path, "compressed", ".mp4")
    before = src.stat().st_size
    info = _probe_json(src)
    has_audio = _has_stream(info, "audio")
    vc = _CODEC_ALIASES.get((codec or "h264").strip().lower(), "libx264")
    if vc not in ("libx264", "libx265"):
        vc = "libx264"

    if target_mb and float(target_mb) > 0:
        dur = max(1.0, float(info.get("format", {}).get("duration") or 1.0))
        total_kbps = (float(target_mb) * 8192.0) / dur
        audio_kbps = 96.0 if has_audio else 0.0
        video_kbps = max(100, int(total_kbps - audio_kbps))
        args = [
            "-i",
            str(src),
            "-c:v",
            vc,
            "-b:v",
            f"{video_kbps}k",
            "-maxrate",
            f"{int(video_kbps * 1.3)}k",
            "-bufsize",
            f"{video_kbps * 2}k",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
        ]
        if has_audio:
            args += ["-c:a", "aac", "-b:a", f"{int(audio_kbps)}k"]
        else:
            args.append("-an")
        label = f"target {target_mb:.1f} MB"
    else:
        lvl = (level or "medium").strip().lower()
        crf, preset, max_w, audio_br = _COMPRESS_PRESETS.get(lvl, _COMPRESS_PRESETS["medium"])
        args = ["-i", str(src), "-c:v", vc, "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p"]
        if max_w > 0:
            args += ["-vf", f"scale='min({max_w},iw)':-2"]
        if has_audio:
            args += ["-c:a", "aac", "-b:a", audio_br]
        else:
            args.append("-an")
        label = lvl

    args += ["-movflags", "+faststart", str(out)]
    _run_ffmpeg(args)
    after = out.stat().st_size
    pct = ((before - after) / before * 100.0) if before > 0 else 0.0
    return f"Compressed ({label}): {_fmt_size(before)} -> {_fmt_size(after)} ({pct:.1f}% saved) -> {out}"


def _time_to_seconds(ts: str) -> float:
    parts = [float(p) for p in ts.split(":")]
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    return parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]


def _trim_media_sync(
    input_path: str = "",
    start: str = "0",
    end: str = "",
    duration: float = 0.0,
    accurate: bool = False,
    output_path: str = "",
) -> str:
    src = _ensure_input(input_path, "Select video or audio to trim", _MEDIA_EXTS)
    ss = _norm_time(start) or "0"
    to = _norm_time(end)
    if not to and not (duration and float(duration) > 0):
        raise ValueError("Provide either 'end' timestamp or 'duration' in seconds.")
    ext = src.suffix.lower() or ".mp4"
    out = _resolve_output_path(src, output_path, "trimmed", ext)

    args: list[str] = []
    if not accurate:
        # With -ss before -i, FFmpeg resets timestamps to 0, so pass -t duration.
        args += ["-ss", ss, "-i", str(src)]
        if to:
            seg_len = _time_to_seconds(to) - _time_to_seconds(ss)
            if seg_len <= 0:
                raise ValueError(f"End timestamp ({to}) must be after start ({ss}).")
            args += ["-t", f"{seg_len:.3f}"]
        else:
            args += ["-t", f"{float(duration):.3f}"]
        args += ["-c", "copy", str(out)]
    else:
        args += ["-i", str(src), "-ss", ss]
        if to:
            args += ["-to", to]
        else:
            args += ["-t", f"{float(duration):.3f}"]
        if ext in _AUDIO_PROFILES:
            codec, defaults = _AUDIO_PROFILES[ext.lstrip(".")]
            args += ["-c:a", codec, *defaults]
        else:
            args += ["-c:v", "libx264", "-preset", "fast", "-crf", "22", "-c:a", "aac", "-b:a", "192k"]
        args.append(str(out))

    _run_ffmpeg(args)
    return f"Trimmed {src.name} ({_fmt_size(out.stat().st_size)}) -> {out}"


def _merge_media_sync(
    input_paths: str | Sequence[str] = "",
    output_format: str = "",
    output_path: str = "",
) -> str:
    files = _ensure_inputs(input_paths, "Select media files to merge", _MEDIA_EXTS)
    if len(files) < 2:
        raise ValueError("Provide at least 2 media files to merge.")
    ext = (f".{output_format.strip().lower().lstrip('.')}" if output_format.strip() else files[0].suffix.lower()) or ".mp4"
    out = _resolve_output_path(files[0], output_path, "merged", ext)

    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
        list_file = Path(tf.name)
        for f in files:
            safe = str(f.resolve()).replace("'", r"'\''")
            tf.write(f"file '{safe}'\n")
    try:
        try:
            _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out)])
            return f"Merged {len(files)} file(s) (stream copy) -> {out}"
        except RuntimeError:
            pass

        # Fallback: filter_complex re-encode handles mismatched resolutions/codecs.
        is_audio_only = ext.lstrip(".") in _AUDIO_PROFILES
        args: list[str] = []
        for f in files:
            args += ["-i", str(f)]
        if is_audio_only:
            in_refs = "".join(f"[{i}:a]" for i in range(len(files)))
            args += ["-filter_complex", f"{in_refs}concat=n={len(files)}:v=0:a=1[a]", "-map", "[a]"]
            codec, defaults = _AUDIO_PROFILES[ext.lstrip(".")]
            args += ["-c:a", codec, *defaults, str(out)]
        else:
            first_info = _probe_json(files[0])
            vstream = next((s for s in first_info.get("streams", []) if s.get("codec_type") == "video"), {})
            tw = int(vstream.get("width") or 1280)
            th = int(vstream.get("height") or 720)
            parts: list[str] = []
            refs: list[str] = []
            for i, f in enumerate(files):
                parts.append(
                    f"[{i}:v]scale={tw}:{th}:force_original_aspect_ratio=decrease,"
                    f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v{i}]"
                )
                finfo = _probe_json(f)
                if _has_stream(finfo, "audio"):
                    parts.append(f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
                else:
                    fdur = max(0.1, float(finfo.get("format", {}).get("duration") or 1.0))
                    parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={fdur:.3f}[a{i}]")
                refs.append(f"[v{i}][a{i}]")
            parts.append("".join(refs) + f"concat=n={len(files)}:v=1:a=1[v][a]")
            args += [
                "-filter_complex",
                ";".join(parts),
                "-map",
                "[v]",
                "-map",
                "[a]",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(out),
            ]
        _run_ffmpeg(args)
        return f"Merged {len(files)} file(s) (re-encoded) -> {out}"
    finally:
        list_file.unlink(missing_ok=True)


def _audio_track_action_sync(
    video_path: str = "",
    action: str = "mute",
    audio_path: str = "",
    audio_volume: float = 1.0,
    output_path: str = "",
) -> str:
    src = _ensure_input(video_path, "Select video", _VIDEO_EXTS)
    act = (action or "mute").strip().lower()
    out = _resolve_output_path(src, output_path, act, src.suffix.lower() or ".mp4")

    if act == "mute":
        _run_ffmpeg(["-i", str(src), "-c:v", "copy", "-an", str(out)])
        return f"Muted video -> {out}"

    aud = _ensure_input(audio_path, "Select audio track", _AUDIO_EXTS)
    vol = max(0.0, float(audio_volume))
    if act == "replace":
        _run_ffmpeg(
            [
                "-i",
                str(src),
                "-i",
                str(aud),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-af",
                f"volume={vol:.3f}",
                "-shortest",
                str(out),
            ]
        )
        return f"Replaced audio track -> {out}"

    if act == "mix":
        _run_ffmpeg(
            [
                "-i",
                str(src),
                "-i",
                str(aud),
                "-filter_complex",
                f"[1:a]volume={vol:.3f}[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map",
                "0:v:0",
                "-map",
                "[a]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out),
            ]
        )
        return f"Mixed audio track onto video -> {out}"

    raise ValueError("action must be 'mute', 'replace', or 'mix'.")


def _extract_frames_sync(
    input_path: str = "",
    mode: str = "every_n_sec",
    every_n_sec: float = 5.0,
    at_time: str = "",
    count: int = 5,
    image_format: str = "jpg",
    output_dir: str = "",
) -> str:
    src = _ensure_input(input_path, "Select video to extract frames", _VIDEO_EXTS)
    ext = (image_format or "jpg").strip().lower().lstrip(".")
    if ext not in ("jpg", "jpeg", "png", "webp"):
        raise ValueError("image_format must be 'jpg', 'png', or 'webp'.")
    if ext == "jpeg":
        ext = "jpg"
    out_dir = Path(output_dir).expanduser() if output_dir.strip() else _downloads_dir() / f"{src.stem}_frames"
    out_dir.mkdir(parents=True, exist_ok=True)
    m = (mode or "every_n_sec").strip().lower()

    if m == "at_time" or (at_time and at_time.strip()):
        ts = _norm_time(at_time or "0")
        dest = _unique_path(out_dir / f"{src.stem}_frame.{ext}")
        _run_ffmpeg(["-ss", ts, "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dest)])
        return f"Extracted frame at {ts} -> {dest}"

    if m == "count":
        info = _probe_json(src)
        dur = max(0.5, float(info.get("format", {}).get("duration") or 1.0))
        n = max(1, int(count))
        saved = 0
        for i in range(n):
            t = (dur * i) / max(1, n)
            dest = _unique_path(out_dir / f"{src.stem}_snap{i + 1:03d}.{ext}")
            _run_ffmpeg(["-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dest)])
            saved += 1
        return f"Extracted {saved} snapshot(s) to {out_dir}"

    step = max(0.2, float(every_n_sec))
    pattern = str(out_dir / f"{src.stem}_%04d.{ext}")
    _run_ffmpeg(["-i", str(src), "-vf", f"fps=1/{step:.3f}", "-q:v", "2", pattern])
    saved = len(list(out_dir.glob(f"{src.stem}_*.{ext}")))
    return f"Extracted {saved} frame(s) (every {step:g}s) to {out_dir}"


def _images_to_video_sync(
    image_paths: str | Sequence[str] = "",
    audio_path: str = "",
    seconds_per_image: float = 3.0,
    resolution: str = "1280x720",
    fps: int = 30,
    output_path: str = "",
) -> str:
    imgs = _ensure_inputs(image_paths, "Select images for video slideshow", _IMAGE_EXTS)
    out = _resolve_output_path(imgs[0], output_path, "slideshow", ".mp4")
    res_tuple = _parse_resolution(resolution) or (1280, 720)
    tw, th = res_tuple
    dur = max(0.2, float(seconds_per_image))

    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
        list_file = Path(tf.name)
        for p in imgs:
            safe = str(p.resolve()).replace("'", r"'\''")
            tf.write(f"file '{safe}'\nduration {dur:.3f}\n")
        # Repeat last image so ffmpeg concat honors its duration.
        safe_last = str(imgs[-1].resolve()).replace("'", r"'\''")
        tf.write(f"file '{safe_last}'\n")
    try:
        args = ["-f", "concat", "-safe", "0", "-i", str(list_file)]
        has_aud = bool(audio_path and audio_path.strip())
        if has_aud:
            aud = _ensure_input(audio_path, "Select background audio", _AUDIO_EXTS)
            args += ["-i", str(aud)]
        args += [
            "-vf",
            f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
            "-r",
            str(max(1, min(60, int(fps)))),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-movflags",
            "+faststart",
        ]
        if has_aud:
            args += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
        args.append(str(out))
        _run_ffmpeg(args)
        return f"Created slideshow video from {len(imgs)} image(s) -> {out}"
    finally:
        list_file.unlink(missing_ok=True)


def _transform_video_sync(
    input_path: str = "",
    resolution: str = "",
    rotate: int = 0,
    flip: str = "",
    speed: float = 1.0,
    output_path: str = "",
) -> str:
    src = _ensure_input(input_path, "Select video to transform", _VIDEO_EXTS)
    out = _resolve_output_path(src, output_path, "edited", src.suffix.lower() or ".mp4")
    info = _probe_json(src)
    has_audio = _has_stream(info, "audio")

    vf: list[str] = []
    af: list[str] = []

    rot = int(rotate) % 360
    if rot == 90:
        vf.append("transpose=1")
    elif rot == 180:
        vf.append("transpose=1,transpose=1")
    elif rot == 270:
        vf.append("transpose=2")
    elif rot != 0:
        raise ValueError("rotate must be 0, 90, 180, or 270.")

    fl = (flip or "").strip().lower()
    if fl in ("h", "horizontal"):
        vf.append("hflip")
    elif fl in ("v", "vertical"):
        vf.append("vflip")

    # Apply scale/pad after rotate/flip so the output matches the requested dimensions.
    res_tuple = _parse_resolution(resolution)
    if res_tuple:
        w, h = res_tuple
        vf.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2")

    spd = float(speed)
    if spd <= 0.1 or spd > 10.0:
        raise ValueError("speed must be between 0.1 and 10.0.")
    if abs(spd - 1.0) > 1e-3:
        vf.append(f"setpts=PTS/{spd:.4f}")
        if has_audio:
            af.append(_build_atempo_chain(spd))

    if not vf and not af:
        raise ValueError("Specify at least one transform: resolution, rotate, flip, or speed.")

    args = ["-i", str(src)]
    if vf:
        args += ["-vf", ",".join(vf)]
    if af:
        args += ["-af", ",".join(af)]
    args += ["-c:v", "libx264", "-preset", "fast", "-crf", "22", "-pix_fmt", "yuv420p"]
    if has_audio:
        args += ["-c:a", "aac", "-b:a", "192k"]
    else:
        args.append("-an")
    if out.suffix.lower() in (".mp4", ".mov", ".m4v"):
        args += ["-movflags", "+faststart"]
    args.append(str(out))
    _run_ffmpeg(args)
    return f"Transformed {src.name} ({_fmt_size(out.stat().st_size)}) -> {out}"


def _add_subtitles_sync(
    video_path: str = "",
    subtitle_path: str = "",
    mode: str = "soft",
    output_path: str = "",
) -> str:
    vid = _ensure_input(video_path, "Select video", _VIDEO_EXTS)
    sub = _ensure_input(subtitle_path, "Select subtitle file", (".srt", ".vtt", ".ass"))
    m = (mode or "soft").strip().lower()
    ext = vid.suffix.lower() if m == "soft" and vid.suffix.lower() in (".mp4", ".mkv", ".mov") else ".mkv"
    if m == "burn":
        ext = ".mp4"
    out = _resolve_output_path(vid, output_path, f"sub_{m}", ext)

    if m == "burn":
        esc = _escape_ff_filter_path(sub)
        _run_ffmpeg(
            [
                "-i",
                str(vid),
                "-vf",
                f"subtitles='{esc}'",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "22",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                str(out),
            ]
        )
        return f"Burned subtitles into video -> {out}"

    sub_codec = "mov_text" if out.suffix.lower() in (".mp4", ".mov") else "srt"
    _run_ffmpeg(
        [
            "-i",
            str(vid),
            "-i",
            str(sub),
            "-c:v",
            "copy",
            "-c:a",
            "copy",
            "-c:s",
            sub_codec,
            str(out),
        ]
    )
    return f"Muxed soft subtitles -> {out}"


def _get_media_info_sync(input_path: str = "") -> str:
    src = _ensure_input(input_path, "Select media file to inspect", _MEDIA_EXTS)
    info = _probe_json(src)
    fmt = info.get("format", {})
    dur = float(fmt.get("duration") or 0.0)
    size = int(fmt.get("size") or src.stat().st_size)
    bitrate = int(fmt.get("bit_rate") or 0)
    summary: dict[str, Any] = {
        "file": src.name,
        "format": fmt.get("format_name", ""),
        "duration": _fmt_duration(dur),
        "duration_sec": round(dur, 2),
        "size": _fmt_size(size),
        "bitrate_kbps": round(bitrate / 1000.0, 1) if bitrate else None,
        "video": None,
        "audio": None,
    }
    for s in info.get("streams", []):
        ctype = s.get("codec_type")
        if ctype == "video" and summary["video"] is None:
            fps_val = s.get("r_frame_rate", "")
            if "/" in str(fps_val):
                num, den = fps_val.split("/", 1)
                fps_val = round(float(num) / max(1.0, float(den)), 2)
            summary["video"] = {
                "codec": s.get("codec_name"),
                "width": s.get("width"),
                "height": s.get("height"),
                "fps": fps_val,
                "pix_fmt": s.get("pix_fmt"),
            }
        elif ctype == "audio" and summary["audio"] is None:
            summary["audio"] = {
                "codec": s.get("codec_name"),
                "sample_rate": s.get("sample_rate"),
                "channels": s.get("channels"),
                "bitrate_kbps": round(int(s.get("bit_rate", 0)) / 1000.0, 1) if s.get("bit_rate") else None,
            }
    return json.dumps(summary, indent=2)


def _batch_convert_media_sync(
    input_dir_or_paths: str = "",
    output_format: str = "mp3",
    output_dir: str = "",
    quality: str = "balanced",
    bitrate: str = "",
) -> str:
    raw = (input_dir_or_paths or "").strip()
    target = (output_format or "mp3").strip().lower().lstrip(".")
    files: list[Path] = []
    if raw and Path(raw).expanduser().is_dir():
        folder = Path(raw).expanduser().resolve()
        for p in sorted(folder.iterdir()):
            if p.is_file() and p.suffix.lower() in _MEDIA_EXTS:
                files.append(p)
    else:
        files = _ensure_inputs(raw, "Select media files for batch conversion", _MEDIA_EXTS)

    if not files:
        raise ValueError("No supported media files found.")
    out_dir = Path(output_dir).expanduser() if output_dir.strip() else _downloads_dir() / f"batch_{target}"
    out_dir.mkdir(parents=True, exist_ok=True)

    ok: list[str] = []
    failed: list[str] = []
    for f in files:
        try:
            dest = _unique_path(out_dir / f"{f.stem}{_AUDIO_EXT_MAP.get(target, '.' + target)}")
            if target in _AUDIO_PROFILES:
                _encode_audio_sync(f, target, output_path=str(dest), bitrate=bitrate)
            elif target in ("gif", "webp"):
                _video_to_gif_sync(str(f), output_format=target, output_path=str(dest))
            else:
                _convert_video_sync(str(f), output_format=target, quality=quality, output_path=str(dest))
            ok.append(f.name)
        except Exception as exc:
            failed.append(f"{f.name}: {exc}")

    msg = f"Batch converted {len(ok)}/{len(files)} file(s) to {target.upper()} in {out_dir}"
    if failed:
        msg += "\nFailed:\n- " + "\n- ".join(failed[:10])
    return msg


# =============================================================================
# LIVEKIT @function_tool() WRAPPERS
# =============================================================================


@function_tool()
async def video_to_audio(
    input_path: str = "",
    output_format: str = "mp3",
    bitrate: str = "",
    sample_rate: int = 0,
    channels: int = 0,
    start: str = "",
    end: str = "",
    normalize: bool = False,
    output_path: str = "",
) -> str:
    """Extract/convert audio from a video to MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF, AC3, or ALAC."""
    return await asyncio.to_thread(
        _run_tool,
        _video_to_audio_sync,
        input_path,
        output_format,
        bitrate,
        sample_rate,
        channels,
        start,
        end,
        normalize,
        output_path,
    )


@function_tool()
async def convert_video(
    input_path: str = "",
    output_format: str = "mp4",
    quality: str = "balanced",
    codec: str = "",
    resolution: str = "",
    fps: float = 0.0,
    remove_audio: bool = False,
    output_path: str = "",
) -> str:
    """Convert a video to MP4, MKV, AVI, MOV, WebM, FLV, WMV, MPEG, 3GP, TS, M4V, OGV, GIF, WebP, or any audio format."""
    return await asyncio.to_thread(
        _run_tool,
        _convert_video_sync,
        input_path,
        output_format,
        quality,
        codec,
        resolution,
        fps,
        remove_audio,
        output_path,
    )


@function_tool()
async def convert_audio(
    input_path: str = "",
    output_format: str = "mp3",
    bitrate: str = "",
    sample_rate: int = 0,
    channels: int = 0,
    volume: float = 1.0,
    normalize: bool = False,
    output_path: str = "",
) -> str:
    """Convert an audio file between MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF, AC3, AMR, and ALAC."""
    return await asyncio.to_thread(
        _run_tool,
        _convert_audio_sync,
        input_path,
        output_format,
        bitrate,
        sample_rate,
        channels,
        volume,
        normalize,
        output_path,
    )


@function_tool()
async def video_to_gif(
    input_path: str = "",
    output_format: str = "gif",
    start: str = "",
    duration: float = 0.0,
    fps: int = 12,
    width: int = 480,
    output_path: str = "",
) -> str:
    """Convert a video or clip range into an animated GIF (palette-optimized) or animated WebP."""
    return await asyncio.to_thread(
        _run_tool,
        _video_to_gif_sync,
        input_path,
        output_format,
        start,
        duration,
        fps,
        width,
        output_path,
    )


@function_tool()
async def compress_video(
    input_path: str = "",
    level: str = "medium",
    target_mb: float = 0.0,
    codec: str = "h264",
    output_path: str = "",
) -> str:
    """Compress a video file size (level: 'low', 'medium', 'high', 'extreme', or target_mb)."""
    return await asyncio.to_thread(
        _run_tool,
        _compress_video_sync,
        input_path,
        level,
        target_mb,
        codec,
        output_path,
    )


@function_tool()
async def trim_media(
    input_path: str = "",
    start: str = "0",
    end: str = "",
    duration: float = 0.0,
    accurate: bool = False,
    output_path: str = "",
) -> str:
    """Trim/cut any video or audio file between start and end (or start + duration seconds)."""
    return await asyncio.to_thread(
        _run_tool, _trim_media_sync, input_path, start, end, duration, accurate, output_path
    )


@function_tool()
async def merge_media(
    input_paths: str = "",
    output_format: str = "",
    output_path: str = "",
) -> str:
    """Merge/concatenate multiple video or audio files in order (auto re-encodes if formats differ)."""
    return await asyncio.to_thread(
        _run_tool, _merge_media_sync, input_paths, output_format, output_path
    )


@function_tool()
async def edit_video_audio(
    video_path: str = "",
    action: str = "mute",
    audio_path: str = "",
    audio_volume: float = 1.0,
    output_path: str = "",
) -> str:
    """Mute a video ('mute'), replace its audio track ('replace'), or mix background audio ('mix')."""
    return await asyncio.to_thread(
        _run_tool, _audio_track_action_sync, video_path, action, audio_path, audio_volume, output_path
    )


@function_tool()
async def extract_video_frames(
    input_path: str = "",
    mode: str = "every_n_sec",
    every_n_sec: float = 5.0,
    at_time: str = "",
    count: int = 5,
    image_format: str = "jpg",
    output_dir: str = "",
) -> str:
    """Extract frame screenshots from a video (by interval, exact timestamp, or N evenly spaced snapshots)."""
    return await asyncio.to_thread(
        _run_tool,
        _extract_frames_sync,
        input_path,
        mode,
        every_n_sec,
        at_time,
        count,
        image_format,
        output_dir,
    )


@function_tool()
async def images_to_video(
    image_paths: str = "",
    audio_path: str = "",
    seconds_per_image: float = 3.0,
    resolution: str = "1280x720",
    fps: int = 30,
    output_path: str = "",
) -> str:
    """Create an MP4 slideshow video from images with optional background audio."""
    return await asyncio.to_thread(
        _run_tool,
        _images_to_video_sync,
        image_paths,
        audio_path,
        seconds_per_image,
        resolution,
        fps,
        output_path,
    )


@function_tool()
async def transform_video(
    input_path: str = "",
    resolution: str = "",
    rotate: int = 0,
    flip: str = "",
    speed: float = 1.0,
    output_path: str = "",
) -> str:
    """Resize, rotate (90/180/270), flip ('h'/'v'), or change playback speed (0.1x-10x) of a video."""
    return await asyncio.to_thread(
        _run_tool, _transform_video_sync, input_path, resolution, rotate, flip, speed, output_path
    )


@function_tool()
async def add_subtitles(
    video_path: str = "",
    subtitle_path: str = "",
    mode: str = "soft",
    output_path: str = "",
) -> str:
    """Add .srt/.vtt/.ass subtitles to a video as soft muxed track ('soft') or burned-in ('burn')."""
    return await asyncio.to_thread(
        _run_tool, _add_subtitles_sync, video_path, subtitle_path, mode, output_path
    )


@function_tool()
async def get_media_info(input_path: str = "") -> str:
    """Inspect duration, resolution, FPS, codecs, bitrate, sample rate, and file size of a video/audio file."""
    return await asyncio.to_thread(_run_tool, _get_media_info_sync, input_path)


@function_tool()
async def batch_convert_media(
    input_dir_or_paths: str = "",
    output_format: str = "mp3",
    output_dir: str = "",
    quality: str = "balanced",
    bitrate: str = "",
) -> str:
    """Batch-convert all media files in a folder (or list of paths) to MP3, MP4, WAV, MKV, WebM, GIF, etc."""
    return await asyncio.to_thread(
        _run_tool, _batch_convert_media_sync, input_dir_or_paths, output_format, output_dir, quality, bitrate
    )
