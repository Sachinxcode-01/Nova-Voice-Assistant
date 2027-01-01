import asyncio
import os
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import aiohttp
from livekit.agents import function_tool

_TRANSIENT_HTTP = frozenset({429, 500, 502, 503, 504})
_DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "generated_images"


async def download_file(url: str, output_path: str, timeout: int = 60) -> bool:
    """Fast async image downloader that validates image Content-Type."""
    data, _ = await _fetch_image_bytes(url, timeout=timeout)
    if not data:
        return False
    def _write() -> None:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(data)

    await asyncio.to_thread(_write)
    return True


async def _fetch_image_bytes(
    url: str,
    timeout: int = 40,
) -> tuple[bytes | None, str]:
    """Fetch image bytes with ClientTimeout, content-type check, and HTTP status info."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
            async with session.get(url) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if resp.status != 200:
                    return None, f"http_{resp.status}"
                if ctype and not ctype.startswith("image/"):
                    return None, "non_image"
                data = await resp.read()
                if len(data) < 1500:
                    return None, "empty"
                return data, ctype or "image/jpeg"
    except asyncio.TimeoutError:
        return None, "timeout"
    except Exception:
        return None, "network_error"


def open_image(path: str) -> bool:
    try:
        os.startfile(path)
        return True
    except Exception:
        return False


def format_size(size_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.2f} TB"


@function_tool()
async def generate_ai_image(
    prompt: str,
    output_path: str = "",
    quality: str = "balanced",
    width: int = 1024,
    height: int = 1024,
    model: str = "flux"
) -> str:
    """
    ⚡ Fast AI Image Generator using Pollinations.ai with retry & fallback.
    - English prompt recommended
    - Saves into output/generated_images/ by default
    - Auto-open image
    """

    t0 = time.time()

    try:
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            return "❌ Please enter a valid English prompt."

        # Quality presets
        q = {
            "fast": {"steps": 12, "cfg": 6.5},
            "balanced": {"steps": 20, "cfg": 7.2},
            "quality": {"steps": 32, "cfg": 8.0},
        }.get(quality, {"steps": 20, "cfg": 7.2})

        encoded = quote(clean_prompt)
        w = max(256, min(int(width or 1024), 1536))
        h = max(256, min(int(height or 1024), 1536))
        req_model = (model or "flux").strip().lower()
        candidates = [
            f"https://image.pollinations.ai/prompt/{encoded}?width={w}&height={h}&model={req_model}&steps={q['steps']}&cfg={q['cfg']}&nologo=true",
            f"https://image.pollinations.ai/prompt/{encoded}?width={min(w, 768)}&height={min(h, 768)}&model=turbo&nologo=true",
            f"https://image.pollinations.ai/prompt/{encoded}?width=512&height=512",
        ]

        data: bytes | None = None
        info = ""
        for idx, url in enumerate(candidates):
            data, info = await _fetch_image_bytes(url, timeout=35)
            if data:
                break
            if info in ("http_429", "http_500", "http_502", "http_503", "http_504", "timeout", "non_image"):
                if idx < len(candidates) - 1:
                    await asyncio.sleep(1.0 + idx)
                continue
            break

        if not data:
            if info == "http_503":
                return "Image generator is temporarily overloaded right now (503). Wait a few seconds and try again."
            if info == "http_429":
                return "Image generator hit a rate limit right now. Wait a few seconds and try again."
            if info == "timeout":
                return "Image generation timed out. Try a simpler prompt or lower resolution."
            return "Failed to generate image right now. Please try again in a moment."

        ext = ".jpg" if "jpeg" in info or "jpg" in info else ".png"
        if not output_path:
            _DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            clean = "".join(c for c in clean_prompt[:24] if c.isalnum() or c in " _").strip() or "image"
            output_path = str(_DEFAULT_OUTPUT_DIR / f"{clean}_{datetime.now().strftime('%H%M%S')}{ext}")
        elif not output_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            output_path += ext
        def _save_and_open() -> tuple[bool, int]:
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "wb") as f:
                f.write(data)
            return open_image(output_path), os.path.getsize(output_path)

        opened, file_size = await asyncio.to_thread(_save_and_open)
        dt = time.time() - t0

        return f"""
🎉 **Image Generated Successfully!**

📝 **Prompt:** {clean_prompt}
⚡ **Quality:** {quality}
📏 **Size:** {w}×{h}
⏱️ **Time:** {dt:.1f}s
📦 **File Size:** {format_size(file_size)}
📁 **Saved at:** `{output_path}`
{'🖼️ Opened Automatically!' if opened else '⚠️ Could not auto-open, but file is saved.'}
        """.strip()

    except Exception as e:
        from prompts import format_user_friendly_error

        return format_user_friendly_error(e, "generating the image")
