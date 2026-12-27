"""Convert photos into neat, human-style pencil, charcoal, or ink sketches.

Uses local OpenCV + Pillow + NumPy processing (zero cloud uploads, handles
EXIF orientation, RGBA transparency, and Unicode Windows paths safely).
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from livekit.agents import function_tool
from PIL import Image, ImageOps

from prompts import format_user_friendly_error
from Tools.nova_store import log_action

SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
)
VALID_STYLES: frozenset[str] = frozenset({"pencil", "charcoal", "ink"})
_DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "sketches"
_MAX_LONG_SIDE = 2400


def _load_rgb_array(src: Path) -> np.ndarray:
    """Load an image with EXIF orientation applied and alpha flattened onto white."""
    with Image.open(src) as img:
        oriented = ImageOps.exif_transpose(img)
        if oriented.mode in ("RGBA", "LA") or (
            oriented.mode == "P" and "transparency" in oriented.info
        ):
            rgba = oriented.convert("RGBA")
            canvas = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            rgb = Image.alpha_composite(canvas, rgba).convert("RGB")
        else:
            rgb = oriented.convert("RGB")
        w, h = rgb.size
        long_side = max(w, h)
        if long_side > _MAX_LONG_SIDE:
            scale = _MAX_LONG_SIDE / float(long_side)
            rgb = rgb.resize(
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                Image.Resampling.LANCZOS,
            )
        return np.asarray(rgb, dtype=np.uint8)


def _odd_kernel(value: int, low: int = 11, high: int = 51) -> int:
    k = max(low, min(high, int(value)))
    return k if k % 2 == 1 else k + 1


def _render_sketch(gray: np.ndarray, style: str) -> np.ndarray:
    """Apply artistic edge/shading filters mimicking a hand-drawn sketch."""
    h, w = gray.shape[:2]
    longest = max(h, w)
    smooth = cv2.bilateralFilter(gray, d=7, sigmaColor=45, sigmaSpace=45)

    edge_block = _odd_kernel(int(longest * 0.015), low=7, high=21)
    if style == "ink":
        denoised = cv2.medianBlur(smooth, 3)
        ink = cv2.adaptiveThreshold(
            denoised,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            edge_block,
            7,
        )
        return ink

    blur_k = _odd_kernel(int(longest * 0.03), low=15, high=51)
    inverted = 255 - smooth
    blurred = cv2.GaussianBlur(inverted, (blur_k, blur_k), 0)
    dodge = cv2.divide(smooth, 255 - blurred, scale=256).astype(np.float32)

    edges = cv2.adaptiveThreshold(
        smooth,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        edge_block,
        6,
    ).astype(np.float32)

    rng = np.random.default_rng(42)
    if style == "charcoal":
        shaded = 255.0 * np.power(np.clip(dodge / 255.0, 0.0, 1.0), 1.3)
        combined = 0.68 * shaded + 0.32 * edges
        grain = rng.normal(0.0, 6.0, size=gray.shape)
    else:
        combined = 0.78 * dodge + 0.22 * edges
        grain = rng.normal(0.0, 3.2, size=gray.shape)

    return np.clip(combined + grain, 0, 255).astype(np.uint8)


def convert_photo_to_sketch(
    image_path: str | Path,
    output_path: str | Path = "",
    style: str = "pencil",
) -> Path:
    """Convert a raster photo into a PNG human-style sketch and return the output Path."""
    src = Path(image_path).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"Image not found: {src}")
    if src.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
        raise ValueError(f"Unsupported image format: {src.suffix or 'unknown'}")

    chosen = (style or "pencil").strip().lower()
    if chosen not in VALID_STYLES:
        chosen = "pencil"

    rgb = _load_rgb_array(src)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sketch = _render_sketch(gray, chosen)

    if output_path and str(output_path).strip():
        dest = Path(output_path).expanduser()
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = _DEFAULT_OUTPUT_DIR / f"{src.stem}_{chosen}_sketch_{stamp}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(sketch, mode="L").save(dest, format="PNG")
    return dest.resolve()


def _pick_image_dialog() -> str:
    """Open a topmost file picker in a worker thread and always destroy Tk."""
    from tkinter import Tk, filedialog

    root = Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        return filedialog.askopenfilename(
            title="Select a Photo to Convert to Sketch",
            filetypes=[("Image Files", "*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff")],
        )
    finally:
        root.destroy()


def _open_sketch(path: Path) -> bool:
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
    except Exception:
        pass
    return False


@function_tool()
async def photo_to_sketch(
    image_path: str = "",
    style: str = "pencil",
    open_result: bool = True,
) -> str:
    """Convert an uploaded or local photo into a neat hand-drawn sketch.

    Args:
        image_path: Path to the photo. Leave blank to open a file picker dialog.
        style: Sketch look — 'pencil' (default), 'charcoal', or 'ink'.
        open_result: Open the finished sketch image automatically when done.
    """
    try:
        selected = (image_path or "").strip().strip('"')
        if not selected:
            selected = await asyncio.to_thread(_pick_image_dialog)
            if not selected:
                return "Cancelled — no photo was selected."

        chosen = (style or "pencil").strip().lower()
        if chosen not in VALID_STYLES:
            chosen = "pencil"

        out = await asyncio.to_thread(convert_photo_to_sketch, selected, "", chosen)
        opened = await asyncio.to_thread(_open_sketch, out) if open_result else False
        log_action(
            "tools",
            "photo_to_sketch",
            {"style": chosen, "opened": opened},
            str(out.name),
        )
        suffix = " I've opened it for you." if opened else ""
        return f"Done — turned that photo into a {chosen} sketch saved at {out}.{suffix}"
    except Exception as exc:
        log_action("tools", "photo_to_sketch", {"style": style}, f"error:{type(exc).__name__}")
        return format_user_friendly_error(exc, "converting that photo into a sketch")
