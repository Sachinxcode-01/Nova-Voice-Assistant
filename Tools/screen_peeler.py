"""Screen Peeler — interactive region snip + multimodal OCR for Nova.

Drag a rectangle over *any* monitor to crop it, extract text/code, copy the
result to the Windows clipboard and hand it back to Nova. Triggered by voice
("snip screen", "extract text from region") or the global hotkey
Ctrl + Alt + X.

Windows-specific edge cases handled:
  * DPI scaling (125%/150% laptops) via per-monitor DPI awareness so the drag
    box and the captured pixels use the same coordinate space.
  * Multi-monitor desktops with negative X/Y offsets (secondary monitor left
    or above the primary) — the overlay spans mss's virtual desktop box.
  * DWM compositing: the overlay is destroyed and we sleep ~60 ms before
    grabbing, so the tint never leaks into the screenshot.
  * Clipboard contention: pyperclip copy is best-effort and never fails the
    whole extraction.
"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

import pyperclip  # Windows clipboard; best-effort — never fails the extraction
from livekit.agents import function_tool

logger = logging.getLogger("nova.screen_peeler")

_HOTKEY = "<ctrl>+<alt>+x"
_LISTENER_STARTED = False
_LISTENER_LOCK = threading.Lock()
_HOTKEY_ENABLED = os.getenv("NOVA_SCREEN_PEELER_HOTKEY", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

# Below this width/height the drag is treated as an accidental micro-click.
_MIN_RECT_PX = 8
# Let DWM finish compositing after the overlay dies so screenshots aren't tinted.
_DWM_SETTLE_S = 0.06
# Characters of extracted text spoken back as a preview.
_OCR_PREVIEW_CHARS = 400
# Guard against overlapping hotkey-triggered snips.
_SNIP_BUSY = threading.Event()


def _ensure_dpi_awareness() -> None:
    """Make screen coordinates match physical pixels on scaled Windows displays.

    SetProcessDpiAwareness(2) = per-monitor DPI aware (correct on
    multi-monitor setups with different scales); falls back to the legacy
    SetProcessDPIAware() on older Windows, and is a no-op everywhere else.
    """
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _virtual_desktop_box() -> dict:
    """Bounding box of *all* monitors (mss monitor 0), including negative X/Y
    offsets when a secondary monitor sits left of or above the primary."""
    import mss

    with mss.MSS() as sct:
        box = sct.monitors[0]
    return {
        "left": box["left"],
        "top": box["top"],
        "width": box["width"],
        "height": box["height"],
    }


def _select_screen_region() -> Optional[tuple[int, int, int, int]]:
    """Borderless, topmost, semi-transparent overlay across the virtual desktop.

    Drag to draw a selection rectangle; release to confirm, Esc / right-click
    to cancel. Returns absolute screen coords (left, top, right, bottom) or
    None on cancel / micro-click.
    """
    import tkinter as tk

    box = _virtual_desktop_box()
    left, top, width, height = box["left"], box["top"], box["width"], box["height"]

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.28)
    root.configure(bg="#1a1a1a")
    # Negative offsets written as "+-1920+-216" parse fine on Windows Tk.
    root.geometry(f"{width}x{height}+{left}+{top}")
    try:
        root.focus_force()
    except Exception:
        pass

    canvas = tk.Canvas(
        root,
        width=width,
        height=height,
        highlightthickness=0,
        bg="#1a1a1a",
        cursor="crosshair",
    )
    canvas.pack(fill="both", expand=True)

    result: dict = {"box": None}
    state: dict = {"start": None, "glow_id": None, "crisp_id": None}

    def _draw(x0: int, y0: int, x1: int, y1: int) -> None:
        cx0, cy0 = x0 - left, y0 - top
        cx1, cy1 = x1 - left, y1 - top
        if state["glow_id"] is None:
            state["glow_id"] = canvas.create_rectangle(
                cx0, cy0, cx1, cy1, outline="#44ffcc", width=4, dash=(6, 4), tags="sel"
            )
            state["crisp_id"] = canvas.create_rectangle(
                cx0, cy0, cx1, cy1, outline="#ffffff", width=2, tags="sel"
            )
        else:
            canvas.coords(state["glow_id"], cx0, cy0, cx1, cy1)
            canvas.coords(state["crisp_id"], cx0, cy0, cx1, cy1)

    def on_press(event) -> None:
        state["start"] = (event.x_root, event.y_root)
        state["glow_id"] = None
        state["crisp_id"] = None

    def on_motion(event) -> None:
        if state["start"] is None:
            return
        _draw(state["start"][0], state["start"][1], event.x_root, event.y_root)

    def on_release(event) -> None:
        if state["start"] is None:
            return
        x0, y0 = state["start"]
        w = abs(event.x_root - x0)
        h = abs(event.y_root - y0)
        if w < _MIN_RECT_PX or h < _MIN_RECT_PX:
            # Accidental micro-click — wipe the ghost rect and keep listening.
            canvas.delete("sel")
            state["start"] = None
            state["glow_id"] = None
            state["crisp_id"] = None
            return
        result["box"] = (
            min(x0, event.x_root),
            min(y0, event.y_root),
            max(x0, event.x_root),
            max(y0, event.y_root),
        )
        root.quit()

    def cancel(_event=None) -> None:
        result["box"] = None
        root.quit()

    root.bind("<ButtonPress-1>", on_press)
    root.bind("<B1-Motion>", on_motion)
    root.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", cancel)
    root.bind("<Button-3>", cancel)  # right-click cancels the snip
    root.mainloop()
    root.destroy()
    return result["box"]


def _capture_region(left: int, top: int, right: int, bottom: int):
    """Grab the cropped box with mss and return a PIL Image in RGB."""
    import mss
    from PIL import Image

    time.sleep(_DWM_SETTLE_S)
    full = _virtual_desktop_box()
    left_px = max(left, full["left"])
    top_px = max(top, full["top"])
    right_px = min(right, full["left"] + full["width"])
    bottom_px = min(bottom, full["top"] + full["height"])
    with mss.MSS() as sct:
        shot = sct.grab(
            {
                "left": left_px,
                "top": top_px,
                "width": max(1, right_px - left_px),
                "height": max(1, bottom_px - top_px),
            }
        )
    return Image.frombytes("RGB", (shot.width, shot.height), shot.rgb)


def _save_temp_png(image) -> str:
    """Save the cropped image to %TEMP% so OCR engines have a file to read."""
    tmp_dir = os.environ.get("TEMP") or str(Path.home())
    fd, path = tempfile.mkstemp(suffix=".png", prefix="nova_peel_", dir=tmp_dir)
    with os.fdopen(fd, "wb") as f:
        image.save(f, "PNG")
    return path


def _extract_with_gemini(image) -> Optional[str]:
    """Tier 1: Gemini Vision extraction. Returns None when offline/unavailable."""
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        prompt = (
            "Extract all text, code, math, or table data from this cropped "
            "screen region accurately. Preserve indentation and formatting. "
            "Return only the extracted content without conversational filler."
        )
        last_err = None
        for model in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
            try:
                resp = client.models.generate_content(
                    model=model, contents=[image, prompt]
                )
                text = (getattr(resp, "text", "") or "").strip()
                if text:
                    return text
            except Exception as exc:
                last_err = exc
                logger.debug("gemini %s extraction failed: %s", model, exc)
        if last_err:
            logger.debug("gemini extraction failed on all models: %s", last_err)
    except Exception as exc:
        logger.debug("gemini extraction unavailable: %s", exc)
    return None


def _extract_with_tesseract(image) -> Optional[str]:
    """Tier 2: local Tesseract OCR fallback (offline, no API key needed)."""
    try:
        import pytesseract

        text = pytesseract.image_to_string(image).strip()
        return text or None
    except Exception as exc:
        logger.debug("tesseract extraction unavailable: %s", exc)
        return None


def _copy_to_clipboard(text: str) -> bool:
    try:
        pyperclip.copy(text)
        return True
    except Exception as exc:
        logger.debug("clipboard copy failed: %s", exc)
        return False


@function_tool()
async def peel_screen_region(mode: str = "auto") -> str:
    """Snip a screen region and extract its text/code to the clipboard.

    Args:
        mode: "auto" (default) — Gemini Vision when GOOGLE_API_KEY is set,
              otherwise Tesseract OCR. "gemini" / "tesseract" force one engine.

    Returns:
        A spoken-friendly summary plus a text preview Nova can read aloud.
    """
    _ensure_dpi_awareness()
    region = await asyncio.to_thread(_select_screen_region)
    if region is None:
        return "❌ Screen snip cancelled (Escape or right-click)."

    left, top, right, bottom = region
    image = await asyncio.to_thread(_capture_region, left, top, right, bottom)

    engine = (mode or "auto").strip().lower()
    text: Optional[str] = None

    if engine in ("auto", "gemini"):
        text = _extract_with_gemini(image)
    if text is None and engine in ("auto", "tesseract"):
        text = _extract_with_tesseract(image)

    if not text:
        engine_name = (
            "Gemini Vision"
            if engine == "gemini"
            else "Tesseract OCR"
            if engine == "tesseract"
            else "Gemini Vision (with Tesseract fallback)"
        )
        return f"⚠️ {engine_name} returned no text from the selected region."

    copied = _copy_to_clipboard(text)
    preview = text[:_OCR_PREVIEW_CHARS]
    if len(text) > _OCR_PREVIEW_CHARS:
        preview += "…"
    lines = len(text.splitlines()) or 1
    status = "✅ Extracted" + (
        " — copied to clipboard" if copied else " (clipboard unavailable)"
    )
    return (
        f"{status} ({lines} lines, {len(text)} chars) from the snipped region.\n"
        f"📋 Preview:\n{preview}"
    )


# ---------------------------------------------------------------------------
# Global hotkey: Ctrl + Alt + X  (daemon thread, started lazily on first use)
# ---------------------------------------------------------------------------


def _ensure_hotkey_listener() -> None:
    """Register Ctrl + Alt + X → peel_screen_region in a daemon thread.

    Started lazily (first call to peel_screen_region) so importing this module
    during tests or headless builds never blocks. Each hotkey press runs the
    full snip in its own worker thread: pynput's listener thread stays free,
    and Tk owns the thread that creates its overlay window.
    """
    global _LISTENER_STARTED
    if not _HOTKEY_ENABLED or os.name != "nt":
        return
    with _LISTENER_LOCK:
        if _LISTENER_STARTED:
            return
        try:
            from pynput import keyboard
        except Exception as exc:
            logger.debug("pynput unavailable; screen peeler hotkey disabled: %s", exc)
            return

        def _trigger() -> None:
            if _SNIP_BUSY.is_set():
                return
            _SNIP_BUSY.set()
            try:
                asyncio.run(peel_screen_region("auto"))
            except Exception as exc:
                logger.debug("hotkey-triggered snip failed: %s", exc)
            finally:
                _SNIP_BUSY.clear()

        def _run() -> None:
            try:
                with keyboard.GlobalHotKeys({_HOTKEY: _trigger}) as listener:
                    listener.join()
            except Exception as exc:
                logger.debug("screen peeler hotkey listener exited: %s", exc)

        thread = threading.Thread(
            target=_run, name="nova-screen-peeler-hotkey", daemon=True
        )
        thread.start()
        _LISTENER_STARTED = True
        print("[screen_peeler] Ctrl + Alt + X hotkey registered", flush=True)


# Start the hotkey listener the first time the tool is invoked (agent.py calls
# this tool, so the listener is live for the whole Nova session).
_ensure_hotkey_listener()

if __name__ == "__main__":
    print(asyncio.run(peel_screen_region("auto")))
