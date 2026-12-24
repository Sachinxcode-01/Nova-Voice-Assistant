import os
import json
import shutil
import asyncio
import aiohttp
import webbrowser
import urllib.parse
from pathlib import Path
from typing import Literal
from livekit.agents import function_tool
import logging

logger = logging.getLogger(__name__)

_AUDIO_FORMATS = {"mp3", "m4a", "wav", "flac", "opus", "ogg"}
_VIDEO_FORMATS = {"mp4", "mkv", "webm"}
_HEIGHT_MAP = {
    "4k": 2160,
    "2160p": 2160,
    "1440p": 1440,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
    "360p": 360,
    "240p": 240,
}


def _find_ffmpeg_dir() -> str | None:
    path = shutil.which("ffmpeg")
    if path:
        return str(Path(path).parent)
    winget = Path.home() / "AppData/Local/Microsoft/WinGet/Links/ffmpeg.exe"
    if winget.is_file():
        return str(winget.parent)
    return None


def _normalize_target(url_or_query: str) -> str:
    target = (url_or_query or "").strip()
    if not target:
        raise ValueError("Provide a YouTube URL or search query.")
    parsed = urllib.parse.urlparse(target)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return target
    if parsed.scheme and parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
    return f"ytsearch1:{target}"


def _build_ydl_opts(
    output_dir: Path,
    quality: str = "best",
    output_format: str = "mp4",
    playlist: bool = False,
    subtitles: bool = False,
    bitrate: str = "192",
) -> dict:
    fmt = (output_format or "mp4").strip().lower().lstrip(".")
    q = (quality or "best").strip().lower()
    is_audio = fmt in _AUDIO_FORMATS or q == "audio"
    if is_audio and fmt not in _AUDIO_FORMATS:
        fmt = "mp3"
    if not is_audio and fmt not in _VIDEO_FORMATS:
        supported = ", ".join(sorted(_VIDEO_FORMATS | _AUDIO_FORMATS))
        raise ValueError(f"Unsupported format '{fmt}'. Supported: {supported}")

    opts: dict = {
        "outtmpl": str(output_dir / "%(title).150B [%(id)s].%(ext)s"),
        "noplaylist": not playlist,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "retries": 3,
        "fragment_retries": 3,
    }
    ff_dir = _find_ffmpeg_dir()
    if ff_dir:
        opts["ffmpeg_location"] = ff_dir

    if is_audio:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": str(bitrate).rstrip("kK") or "192",
            }
        ]
    else:
        height = _HEIGHT_MAP.get(q)
        if height:
            opts["format"] = (
                f"bestvideo[height<={height}]+bestaudio/best[height<={height}]/best"
            )
        else:
            opts["format"] = "bestvideo+bestaudio/best"
        opts["merge_output_format"] = fmt

    if subtitles:
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = True
        opts["subtitleslangs"] = ["en", "en-orig", "hi"]
        opts["subtitlesformat"] = "srt/best"

    return opts


def _fmt_duration(seconds: float | int | None) -> str:
    if not seconds:
        return "unknown"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _download_youtube_sync(
    url_or_query: str,
    quality: str = "best",
    output_format: str = "mp4",
    playlist: bool = False,
    subtitles: bool = False,
    bitrate: str = "192",
    output_dir: str = "",
) -> str:
    import yt_dlp

    target = _normalize_target(url_or_query)
    dest_dir = (
        Path(output_dir).expanduser()
        if output_dir and output_dir.strip()
        else Path.home() / "Downloads" / "YouTube"
    )
    dest_dir.mkdir(parents=True, exist_ok=True)
    opts = _build_ydl_opts(
        dest_dir,
        quality=quality,
        output_format=output_format,
        playlist=playlist,
        subtitles=subtitles,
        bitrate=bitrate,
    )
    downloaded_paths: list[str] = []
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=True)
        if not info:
            raise RuntimeError("No video found for the given URL or query.")
        entries = info.get("entries") if "entries" in info else [info]
        entries = [e for e in (entries or []) if e]
        for entry in entries:
            req = entry.get("requested_downloads") or []
            if req and req[0].get("filepath"):
                downloaded_paths.append(req[0]["filepath"])
            else:
                downloaded_paths.append(ydl.prepare_filename(entry))

    count = len(downloaded_paths)
    if count == 0:
        return f"Finished download to {dest_dir}"
    if count == 1:
        p = Path(downloaded_paths[0])
        if not p.exists():
            # Postprocessor changes extension (e.g. .webm -> .mp3).
            alt = p.with_suffix(f".{(output_format or 'mp4').strip().lower().lstrip('.')}")
            if alt.exists():
                p = alt
        size_mb = p.stat().st_size / (1024 * 1024) if p.exists() else 0.0
        return f"Downloaded: {p.name} ({size_mb:.1f} MB) -> {p}"
    return f"Downloaded {count} item(s) to {dest_dir}"


def _get_youtube_info_sync(url_or_query: str) -> str:
    import yt_dlp

    target = _normalize_target(url_or_query)
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": "in_playlist",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False)
    if not info:
        raise RuntimeError("No metadata found.")
    if "entries" in info and info["entries"]:
        info = next((e for e in info["entries"] if e), info)
    heights = sorted(
        {
            int(f["height"])
            for f in (info.get("formats") or [])
            if f.get("height") and f.get("vcodec") not in (None, "none")
        },
        reverse=True,
    )
    summary = {
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "duration": _fmt_duration(info.get("duration")),
        "views": info.get("view_count"),
        "upload_date": info.get("upload_date"),
        "url": info.get("webpage_url") or info.get("url"),
        "available_resolutions": [f"{h}p" for h in heights[:8]],
    }
    return json.dumps(summary, indent=2, ensure_ascii=False)


@function_tool()
async def download_youtube(
    url_or_query: str,
    quality: str = "best",
    output_format: str = "mp4",
    playlist: bool = False,
    subtitles: bool = False,
    bitrate: str = "192",
    output_dir: str = "",
) -> str:
    """Download a YouTube video/audio (or search query) to Downloads/YouTube.

    Args:
        url_or_query: YouTube URL (watch/shorts/youtu.be/playlist) or search phrase.
        quality: 'best', '4k', '1440p', '1080p', '720p', '480p', '360p', or 'audio'.
        output_format: 'mp4', 'mkv', 'webm', 'mp3', 'm4a', 'wav', 'flac', 'opus', or 'ogg'.
        playlist: True to download an entire playlist; False downloads only the single video.
        subtitles: True to also download English/auto .srt subtitles.
        bitrate: Audio bitrate in kbps (e.g. '128', '192', '320') for audio formats.
        output_dir: Optional custom destination folder (default: ~/Downloads/YouTube).
    """
    if not (url_or_query or "").strip():
        return (
            "Sure — just tell me the YouTube link or the song/video name you want to download, "
            "and I'll grab it right away."
        )
    try:
        return await asyncio.to_thread(
            _download_youtube_sync,
            url_or_query,
            quality,
            output_format,
            playlist,
            subtitles,
            bitrate,
            output_dir,
        )
    except Exception as exc:
        logger.error("YouTube download failed: %s", exc)
        return f"Error downloading from YouTube: {exc}"


@function_tool()
async def get_youtube_info(url_or_query: str) -> str:
    """Fetch YouTube video title, channel, duration, views, and available resolutions without downloading."""
    if not (url_or_query or "").strip():
        return "Just give me a YouTube link or video name and I'll look up its details."
    try:
        return await asyncio.to_thread(_get_youtube_info_sync, url_or_query)
    except Exception as exc:
        logger.error("YouTube info failed: %s", exc)
        return f"Error fetching YouTube info: {exc}"


@function_tool()
async def play_media(media_name: str, media_type: Literal["song", "video"] = "song") -> str:
    """
    Plays media content from YouTube.

    Args:
        media_name: Name of song/video to search
        media_type: Content type - 'song' or 'video' (default: 'song')

    Behavior:
        - Uses YouTube Data API if YOUTUBE_API_KEY is set (reads at call time)
        - Falls back to browser search if no key or API fails

    Returns:
        str: Confirmation message with title or error
    """
    try:
        print(f"🎵 Playing media: {media_name} (type: {media_type})")

        api_key = os.getenv("YOUTUBE_API_KEY", "").strip()

        # Build search query with proper URL encoding
        encoded_query = urllib.parse.quote_plus(media_name)

        if not api_key:
            # No API key - fall back to browser search
            search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
            await asyncio.to_thread(webbrowser.open, search_url)
            return f"Opening YouTube for '{media_name}'..."

        # Use YouTube Data API
        # Search type based on media_type
        search_type = "video"  # Always video for playback

        api_url = (
            f"https://www.googleapis.com/youtube/v3/search"
            f"?part=snippet&q={encoded_query}&type={search_type}"
            f"&maxResults=1&key={api_key}"
        )

        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(api_url) as response:
                data = await response.json()

        items = data.get("items", [])
        if items:
            video = items[0]
            video_id = video.get("id", {}).get("videoId")

            if video_id:
                title = video.get("snippet", {}).get("title", media_name)
                watch_url = f"https://www.youtube.com/watch?v={video_id}"
                await asyncio.to_thread(webbrowser.open, watch_url)
                return f"🎵 Now playing: {title}"

        # No results - fall back to browser search
        search_url = f"https://www.youtube.com/results?search_query={encoded_query}"
        await asyncio.to_thread(webbrowser.open, search_url)
        return f"Opening YouTube for '{media_name}'..."

    except aiohttp.ClientError as e:
        logger.error(f"Network error: {e}")
        # Fall back to browser search on network error
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(media_name)}"
        await asyncio.to_thread(webbrowser.open, search_url)
        return f"Opening YouTube for '{media_name}'..."

    except Exception as e:
        logger.error(f"Media error: {e}")
        return f"❌ Error playing media: {str(e)}"