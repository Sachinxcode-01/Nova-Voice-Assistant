"""
Screen Analysis Tool — Fast Hybrid Vision (Gemini Vision + Local Ollama + OCR)
==============================================================================
Captures the screen silently (before any optional UI opens) using DPI-accurate
`mss` with active-window context, smart resizing, and fast hybrid inference:

1. Primary fast path (when GOOGLE_API_KEY is available and provider is auto/gemini):
   Gemini 2.5 Flash Vision (~0.8-1.5s, multilingual, high code/UI accuracy).
2. Local / Offline fallback (or when SCREEN_VISION_PROVIDER=ollama):
   Local Ollama vision model (auto-detects installed vision models if needed).
3. OCR fallback:
   Tesseract OCR if neither cloud nor local vision is available.
"""

import asyncio
import base64
import io
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
import ollama
import pyautogui
from PIL import Image

try:
    import mss

    _MSS_OK = True
except ImportError:
    _MSS_OK = False

try:
    import pygetwindow as gw

    _GW_OK = True
except ImportError:
    _GW_OK = False

try:
    from google import genai
    from google.genai import types as genai_types

    _GENAI_OK = True
except ImportError:
    _GENAI_OK = False

from livekit.agents import function_tool

logger = logging.getLogger(__name__)

_VISION_CACHE_LOCK = threading.Lock()
_VISION_CACHE: List[Dict[str, Any]] = []
_VISION_CACHE_MAX = 12
_FRAME_CHANGE_THRESHOLD = 2.5


def clear_vision_cache() -> None:
    """Clear incremental screen-change vision cache."""
    with _VISION_CACHE_LOCK:
        _VISION_CACHE.clear()


def _vision_cache_ttl_s() -> float:
    raw = os.getenv("NOVA_VISION_CACHE_TTL_S", "20").strip()
    try:
        return max(0.0, min(300.0, float(raw)))
    except ValueError:
        return 20.0


def _frame_signature(image_bytes: bytes) -> Optional[List[float]]:
    """Compute a tiny 16x9 grayscale signature for fast incremental change detection."""
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L").resize((16, 9), Image.Resampling.BILINEAR)
        return [float(px) for px in img.tobytes()]
    except Exception:
        return None


def _signature_diff(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or not a:
        return 255.0
    return sum(abs(x - y) for x, y in zip(a, b)) / float(len(a))


def _lookup_vision_cache(
    query: str, active_window: str, sig: Optional[List[float]], *, now: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    ttl = _vision_cache_ttl_s()
    if ttl <= 0 or sig is None:
        return None
    ts = time.monotonic() if now is None else float(now)
    q_key = re.sub(r"\s+", " ", (query or "").strip().lower())
    win_key = (active_window or "").strip().lower()
    with _VISION_CACHE_LOCK:
        _VISION_CACHE[:] = [e for e in _VISION_CACHE if ts - e["ts"] < ttl]
        for entry in reversed(_VISION_CACHE):
            if (
                entry["query"] == q_key
                and entry["window"] == win_key
                and _signature_diff(entry["sig"], sig) < _FRAME_CHANGE_THRESHOLD
            ):
                return dict(entry["result"])
    return None


def _store_vision_cache(
    query: str,
    active_window: str,
    sig: Optional[List[float]],
    result: Dict[str, Any],
    *,
    now: Optional[float] = None,
) -> None:
    if _vision_cache_ttl_s() <= 0 or sig is None or not result.get("ok"):
        return
    ts = time.monotonic() if now is None else float(now)
    q_key = re.sub(r"\s+", " ", (query or "").strip().lower())
    win_key = (active_window or "").strip().lower()
    with _VISION_CACHE_LOCK:
        _VISION_CACHE.append(
            {"ts": ts, "query": q_key, "window": win_key, "sig": sig, "result": dict(result)}
        )
        if len(_VISION_CACHE) > _VISION_CACHE_MAX:
            del _VISION_CACHE[:-_VISION_CACHE_MAX]


# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────


@dataclass
class VisionConfig:
    provider: str = field(
        default_factory=lambda: (
            os.getenv("SCREEN_VISION_PROVIDER", "auto").strip().lower()
        )
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv(
            "GEMINI_VISION_MODEL", "gemini-3.5-flash-lite"
        )
    )
    openrouter_model: str = field(
        default_factory=lambda: os.getenv(
            "OPENROUTER_VISION_MODEL", "google/gemini-2.5-flash-lite"
        )
    )
    openrouter_base_url: str = field(
        default_factory=lambda: os.getenv(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        )
    )
    ollama_host: str = field(
        default_factory=lambda: os.getenv("OLLAMA_HOST", "http://localhost:11434")
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:2b")
    )
    temperature: float = 0.2
    max_tokens: int = 1024
    show_ui: bool = field(
        default_factory=lambda: (
            os.getenv("NOVA_SCREEN_UI", "0").strip().lower()
            in ("1", "true", "yes", "on")
        )
    )


@dataclass
class ScreenConfig:
    region: Optional[Tuple[int, int, int, int]] = None  # (x, y, width, height)
    monitor_index: int = 1  # 1 = primary monitor, 0 = virtual all-monitors
    max_dimension: int = 1600
    jpeg_quality: int = 85


# ─────────────────────────────────────────────
# OPTIONAL DARK STATUS UI (off by default for instant focus-free response)
# ─────────────────────────────────────────────

C = {
    "bg": "#12070C",
    "bg2": "#1D0B14",
    "border": "#3A1426",
    "text": "#FFE7EE",
    "muted": "#C58EA0",
    "accent": "#FF2E6E",
    "green": "#37E29A",
    "red": "#FF6B7A",
}

STEPS = [
    "Capture screen",
    "Select vision engine",
    "Analyze content",
    "Complete",
]


class ScreenAnalysisUI:
    """Optional non-intrusive dark status window shown only when NOVA_SCREEN_UI=1."""

    def __init__(self, query: str, model: str, screenshot_info: str = ""):
        self.query = query
        self.model = model
        self.screenshot_info = screenshot_info
        self.cancelled = False
        self._root = None
        self._ready = threading.Event()
        self._labels: List[Any] = []
        self._status_lbl = None

        t = threading.Thread(target=self._build, daemon=True)
        t.start()
        self._ready.wait(timeout=2.5)

    def _build(self):
        import tkinter as tk

        root = tk.Tk()
        self._root = root
        root.title("Nova Screen Analysis")
        w, h = 440, 260
        root.geometry(f"{w}x{h}")
        root.resizable(False, False)
        root.configure(bg=C["bg"])
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass

        root.update_idletasks()
        x = max(20, root.winfo_screenwidth() - w - 28)
        y = 32
        root.geometry(f"{w}x{h}+{x}+{y}")

        tk.Label(
            root,
            text=f"SCREEN VISION  •  {self.model}",
            font=("Segoe UI", 10, "bold"),
            bg=C["bg"],
            fg=C["accent"],
        ).pack(anchor="w", padx=18, pady=(14, 4))

        if self.screenshot_info:
            tk.Label(
                root,
                text=self.screenshot_info,
                font=("Consolas", 9),
                bg=C["bg"],
                fg=C["muted"],
            ).pack(anchor="w", padx=18, pady=(0, 8))

        for name in STEPS:
            lbl = tk.Label(
                root,
                text=f"○  {name}",
                font=("Segoe UI", 10),
                bg=C["bg2"],
                fg=C["muted"],
                anchor="w",
                padx=12,
                pady=4,
            )
            lbl.pack(fill="x", padx=18, pady=2)
            self._labels.append(lbl)

        self._status_lbl = tk.Label(
            root,
            text=(self.query[:58] + "…") if len(self.query) > 58 else self.query,
            font=("Segoe UI", 9),
            bg=C["bg"],
            fg=C["text"],
        )
        self._status_lbl.pack(anchor="w", padx=18, pady=(8, 4))

        self._ready.set()
        root.protocol("WM_DELETE_WINDOW", self._on_cancel)
        root.mainloop()

    def _on_cancel(self):
        self.cancelled = True
        if self._root:
            try:
                self._root.destroy()
            except Exception:
                pass

    def set_step(self, idx: int, state: str = "active", detail: str = ""):
        if not self._root or self.cancelled:
            return

        def _do():
            for i, lbl in enumerate(self._labels):
                if i < idx:
                    lbl.config(text=f"✓  {STEPS[i]}", fg=C["green"])
                elif i == idx:
                    sym = (
                        "●" if state == "active" else ("✓" if state == "done" else "✕")
                    )
                    col = (
                        C["accent"]
                        if state == "active"
                        else (C["green"] if state == "done" else C["red"])
                    )
                    suffix = f"  ({detail})" if detail else ""
                    lbl.config(text=f"{sym}  {STEPS[i]}{suffix}", fg=col)
                else:
                    lbl.config(text=f"○  {STEPS[i]}", fg=C["muted"])

        try:
            self._root.after(0, _do)
        except Exception:
            pass

    def log(self, msg: str, tag: str = "dim"):
        if not self._root or not self._status_lbl:
            return

        def _do():
            if self._status_lbl:
                self._status_lbl.config(text=msg[:66])

        try:
            self._root.after(0, _do)
        except Exception:
            pass

    def finish(self, result_preview: str = ""):
        if not self._root:
            return

        def _do():
            self.set_step(len(STEPS) - 1, "done", "ready")
            if self._root:
                self._root.after(900, self._root.destroy)

        try:
            self._root.after(0, _do)
        except Exception:
            pass

    def error(self, msg: str):
        self.log(f"Error: {msg}", "err")
        if self._root:
            try:
                self._root.after(1600, self._root.destroy)
            except Exception:
                pass


# ─────────────────────────────────────────────
# TRANSLATION HELPER (for local Ollama models)
# ─────────────────────────────────────────────


def is_english(text: str) -> bool:
    try:
        return all(ord(c) < 128 or c.isspace() or c in ".,!?;:'\"()" for c in text)
    except Exception:
        return True


async def translate_to_english(text: str) -> str:
    if not text.strip() or is_english(text):
        return text
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
            url = "https://translate.googleapis.com/translate_a/single"
            params = {"client": "gtx", "sl": "auto", "tl": "en", "dt": "t", "q": text}
            async with s.get(url, params=params) as r:
                if r.status == 200:
                    data = await r.json()
                    t = "".join(p[0] for p in data[0] if p[0])
                    if t:
                        return t
    except Exception:
        pass
    return text


# ─────────────────────────────────────────────
# DPI-ACCURATE SCREEN CAPTURE
# ─────────────────────────────────────────────


def _get_active_window_title() -> str:
    if not _GW_OK:
        return ""
    try:
        win = gw.getActiveWindow()
        return (win.title or "").strip() if win else ""
    except Exception:
        return ""


# ─────────────────────────────────────────────
# PRE-VISION PRIVACY SHIELD (blocks cloud uploads on sensitive windows)
# ─────────────────────────────────────────────

_PRIVACY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "password manager",
        re.compile(
            r"\b(?:1password|bitwarden|keepass\w*|lastpass|dashlane|nordpass|proton\s*pass|"
            r"password\s+manager|saved\s+passwords|google\s+password|apple\s+passwords)\b",
            re.I,
        ),
    ),
    (
        "banking or payment screen",
        re.compile(
            r"\b(?:net\s*banking|online\s+banking|hdfc|icici|axis\s+bank|kotak|sbi|"
            r"razorpay|paytm|phonepe|google\s+pay|gpay|paypal|stripe|upi|"
            r"checkout|credit\s+card|debit\s+card|card\s+details|"
            r"coinbase|binance|zerodha|groww|upstox|demat|wallet)\b",
            re.I,
        ),
    ),
    (
        "login or authentication screen",
        re.compile(
            r"\b(?:log\s*in|sign\s*in|enter\s+password|forgot\s+password|reset\s+password|"
            r"change\s+password|two[- ]factor|2fa|mfa|otp|verification\s+code|"
            r"authenticate|api\s+keys?|credentials|private\s+browsing|incognito|inprivate)\b",
            re.I,
        ),
    ),
)


def is_sensitive_screen(window_title: str) -> Optional[str]:
    """Return a short reason when cloud screenshot upload should be blocked, else None."""
    if os.getenv("NOVA_PRIVACY_SHIELD", "1").strip().lower() in (
        "0",
        "false",
        "no",
        "off",
    ):
        return None
    title = (window_title or "").strip()
    if not title:
        return None
    for label, pattern in _PRIVACY_PATTERNS:
        if pattern.search(title):
            return label
    extra_raw = os.getenv("NOVA_PRIVACY_KEYWORDS", "").strip()
    if extra_raw:
        low = title.lower()
        for kw in (part.strip().lower() for part in extra_raw.split(",")):
            if kw and kw in low:
                return f"protected window ('{kw}')"
    return None


# ─────────────────────────────────────────────
# CHANGE-GATED FRAME STREAM (64x36 diff, 1280px JPEG)
# ─────────────────────────────────────────────


class ChangeGatedScreenStream:
    """Daemon mss capture loop that re-encodes only when the screen changes.

    Every tick grabs the primary monitor, downsamples it to 64x36, and
    computes the mean absolute pixel difference against the last accepted
    frame. A new 1280px-wide JPEG is encoded only when the difference is
    above ``threshold`` (default 2.0), so vision queries read the latest
    frame with zero screenshot wait.
    """

    def __init__(
        self,
        monitor_index: int = 1,
        width: int = 1280,
        threshold: float = 2.0,
        fps: float = 10.0,
        jpeg_quality: int = 85,
    ):
        self.monitor_index = monitor_index
        self.width = width
        self.threshold = threshold
        self.interval = 1.0 / max(1.0, fps)
        self.jpeg_quality = jpeg_quality
        self._lock = threading.Lock()
        self._frame: Optional[bytes] = None
        self._meta: Dict[str, Any] = {}
        self._frame_at: float = 0.0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._encode_count = 0
        self._warned = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name="nova-screen-stream", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def get_frame(self) -> Optional[Tuple[bytes, Dict[str, Any]]]:
        """Newest changed frame as (jpeg_bytes, meta) or None."""
        with self._lock:
            if self._frame is None:
                return None
            meta = dict(self._meta)
            meta["stream_age_s"] = (
                round(time.monotonic() - self._frame_at, 2) if self._frame_at else 0.0
            )
            return self._frame, meta

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return {"encodes": self._encode_count, "has_frame": self._frame is not None}

    def _loop(self) -> None:
        try:
            import mss
            import numpy as np
            from PIL import Image
        except Exception as exc:
            if not self._warned:
                self._warned = True
                logger.warning(f"Screen stream disabled, missing package: {exc}")
            return
        try:
            with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as sct:
                idx = self.monitor_index
                if idx < 1 or idx >= len(sct.monitors):
                    idx = 1 if len(sct.monitors) > 1 else 0
                mon = sct.monitors[idx]
                previous = None
                while not self._stop.is_set():
                    started = time.monotonic()
                    try:
                        raw = sct.grab(mon)
                        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                        small = np.asarray(
                            img.resize((64, 36), Image.BILINEAR), dtype=np.float32
                        )
                        changed = previous is None
                        if previous is not None:
                            diff = float(np.mean(np.abs(small - previous)))
                            changed = diff > self.threshold
                        previous = small
                        if changed:
                            orig_w, orig_h = img.size
                            if self.width and orig_w != self.width:
                                new_h = max(1, int(round(orig_h * self.width / orig_w)))
                                out_img = img.resize(
                                    (self.width, new_h), Image.BILINEAR
                                )
                            else:
                                out_img = img
                            buf = io.BytesIO()
                            out_img.save(buf, format="JPEG", quality=self.jpeg_quality)
                            data = buf.getvalue()
                            meta = {
                                "active_window": _get_active_window_title(),
                                "width": out_img.size[0],
                                "height": out_img.size[1],
                                "orig_width": orig_w,
                                "orig_height": orig_h,
                                "kb": max(1, len(data) // 1024),
                            }
                            with self._lock:
                                self._frame = data
                                self._meta = meta
                                self._frame_at = time.monotonic()
                                self._encode_count += 1
                    except Exception:
                        # Transient capture errors (lock screen, display change) are fine.
                        pass
                    elapsed = time.monotonic() - started
                    self._stop.wait(max(0.0, self.interval - elapsed))
        except Exception as exc:
            if not self._warned:
                self._warned = True
                logger.warning(f"Screen stream stopped: {exc}")


_stream_lock = threading.Lock()
_shared_stream: Optional[ChangeGatedScreenStream] = None


def _stop_shared_stream() -> None:
    global _shared_stream
    with _stream_lock:
        if _shared_stream is not None:
            _shared_stream.stop()
            _shared_stream = None


def get_screen_stream() -> ChangeGatedScreenStream:
    """Start (once) and return the shared change-gated capture stream."""
    global _shared_stream
    with _stream_lock:
        if _shared_stream is None:
            import atexit

            _shared_stream = ChangeGatedScreenStream()
            _shared_stream.start()
            atexit.register(_stop_shared_stream)
        return _shared_stream


def latest_screen_frame() -> Optional[Tuple[bytes, Dict[str, Any]]]:
    """Newest streamed screen frame (usable for visual queries / video frames)."""
    return get_screen_stream().get_frame()


class ScreenCapture:
    def __init__(self, config: Optional[ScreenConfig] = None):
        self.config = config or ScreenConfig()

    async def capture(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        return await asyncio.to_thread(self._sync_capture)

    def _sync_capture(self) -> Tuple[Optional[bytes], Dict[str, Any]]:
        meta: Dict[str, Any] = {
            "active_window": _get_active_window_title(),
            "width": 0,
            "height": 0,
            "kb": 0,
        }
        try:
            # Fast path: use the latest change-gated frame when no custom region is set.
            if _MSS_OK and not self.config.region:
                cached = get_screen_stream().get_frame()
                if cached is not None:
                    data, cmeta = cached
                    meta.update(
                        {
                            "active_window": _get_active_window_title(),
                            "width": cmeta.get("width", 0),
                            "height": cmeta.get("height", 0),
                            "orig_width": cmeta.get(
                                "orig_width", cmeta.get("width", 0)
                            ),
                            "orig_height": cmeta.get(
                                "orig_height", cmeta.get("height", 0)
                            ),
                            "kb": max(1, len(data) // 1024),
                            "stream_age_s": cmeta.get("stream_age_s", 0.0),
                        }
                    )
                    return data, meta

            img: Optional[Image.Image] = None

            if _MSS_OK:
                with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as sct:
                    if self.config.region:
                        x, y, w, h = self.config.region
                        mon = {
                            "left": int(x),
                            "top": int(y),
                            "width": int(w),
                            "height": int(h),
                        }
                    else:
                        idx = self.config.monitor_index
                        if idx < 0 or idx >= len(sct.monitors):
                            idx = 1 if len(sct.monitors) > 1 else 0
                        mon = sct.monitors[idx]
                    raw = sct.grab(mon)
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            else:
                region = self.config.region
                img = pyautogui.screenshot(region=region)
                if img.mode != "RGB":
                    img = img.convert("RGB")

            orig_w, orig_h = img.size
            meta["orig_width"] = orig_w
            meta["orig_height"] = orig_h

            # Downscale ultra-high-res screens for fast vision inference while keeping text legible
            max_dim = self.config.max_dimension
            if max_dim and max(orig_w, orig_h) > max_dim:
                scale = max_dim / float(max(orig_w, orig_h))
                nw = max(1, int(round(orig_w * scale)))
                nh = max(1, int(round(orig_h * scale)))
                img = img.resize((nw, nh), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            img.save(
                buf, format="JPEG", quality=self.config.jpeg_quality, optimize=True
            )
            data = buf.getvalue()

            meta["width"], meta["height"] = img.size
            meta["kb"] = max(1, len(data) // 1024)
            return data, meta
        except Exception as e:
            logger.error(f"Screen capture failed: {e}")
            meta["error"] = str(e)
            return None, meta

    @staticmethod
    def format_info(meta: Dict[str, Any]) -> str:
        w = meta.get("orig_width") or meta.get("width") or 0
        h = meta.get("orig_height") or meta.get("height") or 0
        kb = meta.get("kb", 0)
        win = meta.get("active_window", "")
        base = f"{w}×{h} • {kb} KB"
        if win:
            short_win = win[:32] + "…" if len(win) > 32 else win
            return f"{base} • {short_win}"
        return base


# ─────────────────────────────────────────────
# HYBRID ANALYZER (Gemini Vision + Ollama + OCR)
# ─────────────────────────────────────────────

_PREFERRED_OLLAMA_VISION = (
    "qwen3.5:2b",
    "qwen2.5vl",
    "llama3.2-vision",
    "llava",
    "moondream",
    "minicpm-v",
    "bakllava",
)


_OPENROUTER_FALLBACK_MODELS = (
    "google/gemini-2.5-flash-lite",
    "google/gemini-3.1-flash-lite",
    "google/gemini-3.5-flash-lite",
)
_RETIRED_OPENROUTER_MODELS = frozenset({"google/gemini-2.5-flash"})


class HybridScreenAnalyzer:
    def __init__(
        self,
        vision_config: Optional[VisionConfig] = None,
        screen_config: Optional[ScreenConfig] = None,
    ):
        self.cfg = vision_config or VisionConfig()
        self.capture = ScreenCapture(screen_config)
        self._ollama_client: Optional[ollama.Client] = None
        self._gemini_client: Optional[Any] = None
        self._gemini_key: str = ""
        self._http_client: Optional[Any] = None
        self._working_openrouter_model: str = ""

    def _get_gemini_client(self):
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if not _GENAI_OK or not api_key:
            raise RuntimeError(
                "Gemini Vision unavailable (missing google-genai or GOOGLE_API_KEY)"
            )
        if self._gemini_client is None or api_key != self._gemini_key:
            self._gemini_key = api_key
            self._gemini_client = genai.Client(api_key=api_key)
        return self._gemini_client

    def _get_ollama_client(self) -> ollama.Client:
        host = os.getenv("OLLAMA_HOST", self.cfg.ollama_host)
        if self._ollama_client is None or host != self.cfg.ollama_host:
            self.cfg.ollama_host = host
            self._ollama_client = ollama.Client(host=host)
        return self._ollama_client

    def is_ollama_running(self) -> bool:
        try:
            self._get_ollama_client().list()
            return True
        except Exception:
            return False

    def list_ollama_models(self) -> List[str]:
        try:
            return [m.model for m in self._get_ollama_client().list().models]
        except Exception:
            return []

    def _pick_ollama_model(self) -> Optional[str]:
        models = self.list_ollama_models()
        if not models:
            return None
        if self.cfg.ollama_model in models:
            return self.cfg.ollama_model
        for pref in _PREFERRED_OLLAMA_VISION:
            for m in models:
                if pref in m.lower():
                    return m
        return models[0]

    def _build_prompt(self, query: str, meta: Dict[str, Any]) -> str:
        active_win = meta.get("active_window") or "Unknown"
        res = f"{meta.get('orig_width', meta.get('width', 0))}x{meta.get('orig_height', meta.get('height', 0))}"
        return (
            "Analyze this desktop screenshot accurately and concisely.\n"
            f"Active window title: {active_win}\n"
            f"Screen resolution: {res}\n"
            f"User request: {query}\n\n"
            "Rules:\n"
            "- Answer directly based only on what is clearly visible on screen.\n"
            "- Read exact error messages, code, numbers, URLs, or UI labels when relevant.\n"
            "- Distinguish active runtime errors (red dialogs, failed commands, live crashes) from static code diffs, comments, or old scrolled-up terminal/chat logs.\n"
            "- Reply in 1 to 3 natural spoken sentences (more only if asked to read all text/code). No markdown or labels."
        )

    def _openrouter_key(self) -> str:
        return (
            os.getenv("OPENROUTER_API_KEY", "") or os.getenv("OPENROUTER_KEY", "")
        ).strip()

    def _openrouter_candidates(self) -> List[str]:
        configured = (
            os.getenv("OPENROUTER_VISION_MODEL", self.cfg.openrouter_model) or ""
        ).strip()
        raw = [self._working_openrouter_model, configured, *_OPENROUTER_FALLBACK_MODELS]
        out: List[str] = []
        for model in raw:
            if not model or model in _RETIRED_OPENROUTER_MODELS or model in out:
                continue
            out.append(model)
        return out or list(_OPENROUTER_FALLBACK_MODELS)

    def _get_http_client(self):
        if self._http_client is None:
            import httpx

            self._http_client = httpx.Client(
                timeout=httpx.Timeout(18.0, connect=5.0),
            )
        return self._http_client

    def _resolve_max_tokens(self, prompt: str) -> int:
        configured = max(1, int(self.cfg.max_tokens))
        low = prompt.lower()
        req_text = (
            low.split("user request:", 1)[1].split("\n\nrules:", 1)[0]
            if "user request:" in low
            else low
        )
        full_markers = (
            "all text",
            "read all",
            "full text",
            "every line",
            "extract all",
            "visible text",
            "transcript",
            "code",
            "stack trace",
            "traceback",
            "everything currently visible",
        )
        if any(m in req_text for m in full_markers):
            return configured
        return min(configured, 512)

    def _infer_openrouter(self, prompt: str, image_bytes: bytes) -> Tuple[str, str]:
        api_key = self._openrouter_key()
        if not api_key:
            raise RuntimeError("OpenRouter unavailable (missing OPENROUTER_API_KEY)")
        base_url = (
            os.getenv("OPENROUTER_BASE_URL", self.cfg.openrouter_base_url).strip()
            or "https://openrouter.ai/api/v1"
        )
        url = base_url.rstrip("/") + "/chat/completions"
        b64 = base64.b64encode(image_bytes).decode("ascii")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        client = self._get_http_client()
        max_tokens = self._resolve_max_tokens(prompt)
        last_err: Optional[Exception] = None
        for model_name in self._openrouter_candidates():
            payload = {
                "model": model_name,
                "temperature": self.cfg.temperature,
                "max_tokens": max_tokens,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                            },
                        ],
                    }
                ],
            }
            try:
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code in (404, 429, 502, 503, 504):
                    detail = resp.text[:200]
                    last_err = RuntimeError(
                        f"HTTP {resp.status_code} ({model_name}): {detail}"
                    )
                    logger.warning(
                        f"OpenRouter model {model_name} failed ({resp.status_code}), trying next"
                    )
                    continue
                resp.raise_for_status()
                data = resp.json()
                content = (
                    (data.get("choices") or [{}])[0]
                    .get("message", {})
                    .get("content", "")
                )
                if isinstance(content, list):
                    content = "".join(
                        p.get("text", "") for p in content if isinstance(p, dict)
                    )
                text = str(content or "").strip()
                if text:
                    self._working_openrouter_model = model_name
                    self.cfg.openrouter_model = model_name
                    return text, model_name
                last_err = RuntimeError(
                    f"OpenRouter Vision returned empty response ({model_name})"
                )
            except Exception as exc:
                last_err = exc
                logger.warning(f"OpenRouter model {model_name} error: {exc}")
                continue
        raise RuntimeError(
            f"OpenRouter Vision failed: {last_err or 'no working model'}"
        )

    def _infer_gemini(self, prompt: str, image_bytes: bytes) -> Tuple[str, str]:
        client = self._get_gemini_client()
        primary = (
            os.getenv("GEMINI_VISION_MODEL", self.cfg.gemini_model).strip()
            or "gemini-3.5-flash-lite"
        )
        candidates = [primary]
        for fallback in (
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
            "gemini-3.5-flash",
        ):
            if fallback not in candidates:
                candidates.append(fallback)

        max_tokens = self._resolve_max_tokens(prompt)
        last_err: Optional[Exception] = None
        for model_name in candidates:
            cfg_kwargs: Dict[str, Any] = {
                "temperature": self.cfg.temperature,
                "max_output_tokens": max_tokens,
            }
            if hasattr(genai_types, "AutomaticFunctionCallingConfig"):
                try:
                    cfg_kwargs["automatic_function_calling"] = (
                        genai_types.AutomaticFunctionCallingConfig(disable=True)
                    )
                except Exception:
                    pass
            if "2.5" in model_name:
                try:
                    cfg_kwargs["thinking_config"] = genai_types.ThinkingConfig(
                        thinking_budget=0
                    )
                except Exception:
                    pass
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=[
                        genai_types.Part.from_bytes(
                            data=image_bytes, mime_type="image/jpeg"
                        ),
                        prompt,
                    ],
                    config=genai_types.GenerateContentConfig(**cfg_kwargs),
                )
                text = (getattr(response, "text", None) or "").strip()
                if text:
                    self.cfg.gemini_model = model_name
                    return text, model_name
            except Exception as exc:
                last_err = exc
                err_low = str(exc).lower()
                if any(
                    tok in err_low
                    for tok in ("404", "not_found", "no longer available")
                ):
                    continue
                raise
        raise RuntimeError(f"Gemini Vision failed: {last_err or 'empty response'}")

    def _infer_ollama(self, prompt: str, image_bytes: bytes, model_name: str) -> str:
        r = self._get_ollama_client().chat(
            model=model_name,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_bytes],
                }
            ],
            options={
                "temperature": self.cfg.temperature,
                "num_predict": self.cfg.max_tokens,
            },
        )
        return (r.message.content or "").strip()

    def _infer_ocr_fallback(self, image_bytes: bytes) -> str:
        import pytesseract

        tess_default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.name == "nt" and os.path.exists(tess_default):
            pytesseract.pytesseract.tesseract_cmd = tess_default
        img = Image.open(io.BytesIO(image_bytes))
        text = pytesseract.image_to_string(img).strip()
        if not text:
            return "Screen captured, but no readable text was detected via OCR."
        return f"Extracted screen text (OCR fallback):\n{text[:3000]}"

    async def analyze_detailed(
        self,
        query: str = "What's visible on my screen right now?",
        provider_override: Optional[str] = None,
        show_ui: Optional[bool] = None,
        raw_prompt: bool = False,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()

        # 1. Capture silently BEFORE any status window opens
        image_bytes, meta = await self.capture.capture()
        if not image_bytes:
            return {
                "ok": False,
                "error": f"Screenshot capture failed: {meta.get('error', 'unknown error')}",
                "analysis": "Screenshot capture failed. Check display permissions.",
            }

        info_str = self.capture.format_info(meta)
        use_ui = self.cfg.show_ui if show_ui is None else show_ui
        provider_pref = (
            (
                provider_override
                or os.getenv("SCREEN_VISION_PROVIDER", self.cfg.provider)
            )
            .strip()
            .lower()
        )
        privacy_reason = is_sensitive_screen(meta.get("active_window", ""))
        frame_sig = _frame_signature(image_bytes)
        if privacy_reason is None and provider_override is None:
            cached = _lookup_vision_cache(query, meta.get("active_window", ""), frame_sig)
            if cached is not None:
                cached["cache_hit"] = True
                cached["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
                return cached
        has_openrouter = bool(self._openrouter_key()) and privacy_reason is None
        has_gemini = (
            bool(_GENAI_OK and os.getenv("GOOGLE_API_KEY", "").strip())
            and privacy_reason is None
        )

        ui = None
        if use_ui:
            if provider_pref in ("auto", "openrouter") and has_openrouter:
                model_badge = os.getenv(
                    "OPENROUTER_VISION_MODEL", self.cfg.openrouter_model
                )
            elif provider_pref in ("auto", "gemini") and has_gemini:
                model_badge = self.cfg.gemini_model
            else:
                model_badge = (
                    "privacy-local" if privacy_reason else self.cfg.ollama_model
                )
            ui = ScreenAnalysisUI(
                query=query, model=model_badge, screenshot_info=info_str
            )
            ui.set_step(0, "done", f"{meta['kb']} KB")

        try:
            prompt = query if raw_prompt else self._build_prompt(query, meta)
            used_provider = ""
            used_model = ""
            result_text = ""
            errors: List[str] = []

            if privacy_reason:
                logger.info(
                    "Privacy Shield skipped cloud upload (%s): %s",
                    privacy_reason,
                    meta.get("active_window", ""),
                )
                errors.append(f"Privacy Shield blocked cloud upload ({privacy_reason})")

            # Path A: OpenRouter Vision (primary cloud vision when OPENROUTER_API_KEY is set)
            if provider_pref in ("auto", "openrouter") and has_openrouter:
                or_model = os.getenv(
                    "OPENROUTER_VISION_MODEL", self.cfg.openrouter_model
                )
                if ui:
                    ui.set_step(1, "done", "OpenRouter")
                    ui.set_step(2, "active", or_model)
                try:
                    result_text, used_model = await asyncio.to_thread(
                        self._infer_openrouter, prompt, image_bytes
                    )
                    used_provider = "openrouter"
                except Exception as ore:
                    logger.warning(f"OpenRouter Vision failed, trying fallback: {ore}")
                    errors.append(f"OpenRouter: {ore}")

            # Path B: Gemini Vision fallback
            if not result_text and provider_pref in ("auto", "gemini") and has_gemini:
                gem_model = os.getenv("GEMINI_VISION_MODEL", self.cfg.gemini_model)
                if ui:
                    ui.set_step(1, "done", "Gemini Vision")
                    ui.set_step(2, "active", gem_model)
                try:
                    result_text, used_model = await asyncio.to_thread(
                        self._infer_gemini, prompt, image_bytes
                    )
                    used_provider = "gemini"
                except Exception as ge:
                    logger.warning(f"Gemini Vision failed, trying local fallback: {ge}")
                    errors.append(f"Gemini: {ge}")

            # Path C: Local Ollama Vision (fixed local engine)
            if not result_text and provider_pref in ("auto", "ollama"):
                if ui:
                    ui.set_step(1, "active", "Ollama")
                ollama_model = await asyncio.to_thread(self._pick_ollama_model)
                if ollama_model:
                    if ui:
                        ui.set_step(1, "done", ollama_model)
                        ui.set_step(2, "active", ollama_model)
                    en_query = (
                        query
                        if is_english(query)
                        else (await translate_to_english(query) or query)
                    )
                    en_prompt = (
                        en_query if raw_prompt else self._build_prompt(en_query, meta)
                    )
                    try:
                        result_text = await asyncio.to_thread(
                            self._infer_ollama, en_prompt, image_bytes, ollama_model
                        )
                        used_provider = "ollama"
                        used_model = ollama_model
                    except Exception as oe:
                        logger.warning(f"Ollama Vision failed: {oe}")
                        errors.append(f"Ollama: {oe}")
                else:
                    errors.append("Ollama not running or no vision model installed")

            # Path C: OCR Fallback
            if not result_text:
                try:
                    result_text = await asyncio.to_thread(
                        self._infer_ocr_fallback, image_bytes
                    )
                    used_provider = "ocr"
                    used_model = "tesseract"
                except Exception as te:
                    errors.append(f"OCR: {te}")

            elapsed_ms = int((time.perf_counter() - t0) * 1000)

            if not result_text:
                if privacy_reason and provider_pref in ("openrouter", "gemini"):
                    return {
                        "ok": True,
                        "privacy_blocked": True,
                        "provider": "privacy_shield",
                        "model": "local-shield",
                        "elapsed_ms": elapsed_ms,
                        "active_window": meta.get("active_window", ""),
                        "analysis": (
                            f"Privacy Shield skipped uploading this screenshot to the cloud because a {privacy_reason} is focused. "
                            "Switch to a non-sensitive window or use local Ollama/OCR if you want local-only reading."
                        ),
                    }
                err_summary = " | ".join(errors) or "No vision engine available."
                if ui:
                    ui.error(err_summary)
                detail = err_summary[:260]
                return {
                    "ok": False,
                    "error": err_summary,
                    "analysis": (
                        f"Screen analysis failed ({detail}). "
                        "Check your internet/model settings or start Ollama with a vision model."
                    ),
                    "elapsed_ms": elapsed_ms,
                    "active_window": meta.get("active_window", ""),
                }

            try:
                from Tools.nova_store import redact as _redact

                result_text = _redact(result_text)
            except Exception:
                pass

            if ui:
                ui.set_step(2, "done", f"{elapsed_ms} ms")
                ui.finish(result_preview=result_text)

            # Compact thumbnail for UI preview (360px wide)
            thumb_b64 = ""
            try:
                thumb = Image.open(io.BytesIO(image_bytes))
                thumb.thumbnail((420, 260), Image.Resampling.LANCZOS)
                tbuf = io.BytesIO()
                thumb.save(tbuf, format="JPEG", quality=70)
                thumb_b64 = base64.b64encode(tbuf.getvalue()).decode("ascii")
            except Exception:
                pass

            payload = {
                "ok": True,
                "analysis": result_text,
                "provider": used_provider,
                "model": used_model,
                "privacy_blocked": privacy_reason is not None,
                "elapsed_ms": elapsed_ms,
                "active_window": meta.get("active_window", ""),
                "resolution": f"{meta.get('orig_width', meta.get('width', 0))}x{meta.get('orig_height', meta.get('height', 0))}",
                "kb": meta.get("kb", 0),
                "thumbnail_b64": thumb_b64,
            }
            if privacy_reason is None:
                _store_vision_cache(query, meta.get("active_window", ""), frame_sig, payload)
            return payload

        except Exception as e:
            if ui:
                ui.error(str(e))
            logger.warning("Screen analysis failed: %s", e)
            from prompts import format_user_friendly_error

            return {
                "ok": False,
                "error": str(e),
                "analysis": format_user_friendly_error(e, "reading your screen"),
            }

    async def run(self, query: str) -> str:
        res = await self.analyze_detailed(query=query)
        return res.get("analysis", "Screen analysis failed.")


# ─────────────────────────────────────────────
# SINGLETON + LIVEKIT TOOLS
# ─────────────────────────────────────────────

_analyzer = HybridScreenAnalyzer()


@function_tool()
async def analyze_screen(query: str = "What's visible on my screen?") -> str:
    """
    Captures the user's current screen and analyzes it in real time using fast
    Gemini Vision (with automatic local Ollama & OCR fallback).

    Args:
        query: What to look for, read, debug, or explain on the screen (any language).

    Returns:
        Clear analysis of the visible screen content.
    """
    from Tools.human_core import human_core

    human_core.on_tool_start("analyze_screen", {"query": query})
    return await _analyzer.run(query)


@function_tool()
async def read_screen_text(query: str = "Read all text visible on screen") -> str:
    """
    Reads and extracts visible text from the current screen using vision/OCR.
    """
    return await _analyzer.run(
        f"{query}. Extract all clearly visible text, preserving key headings, errors, and window context."
    )


@function_tool()
async def describe_screen() -> str:
    """
    Gives a detailed overview of what is currently open and happening on the screen.
    """
    return await _analyzer.run(
        "Describe everything currently visible on this screen, including open apps, active window content, and key details."
    )


@function_tool()
async def check_for_errors() -> str:
    """
    Checks the current screen for error messages, tracebacks, warnings, or alerts and explains how to fix them.
    """
    return await _analyzer.run(
        "Inspect this screen carefully for any ACTIVE error messages, stack traces, warnings, dialogs, or alerts. "
        "Do NOT report code diffs, error-handling source code, comments, or old scrolled-up chat/terminal logs as live crashes — "
        "if an error appears only inside an IDE diff or old scrollback, say clearly it looks like past log text/code rather than an active crash. "
        "Quote the exact live error if present and briefly explain the fix. If none, say the screen looks clean."
    )


_CODE_GOAL_INSTRUCTIONS: Dict[str, str] = {
    "bugs": "Prioritize syntax errors, runtime bugs, off-by-one/null issues, and exact fixes.",
    "optimize": "Prioritize time/space complexity improvements, redundant work, and cleaner idioms.",
    "explain": "Briefly explain what the visible code does, its data flow, and any subtle gotchas.",
    "refactor": "Suggest minimal structural improvements for readability and maintainability.",
    "review": "Cover both active bugs/errors and the highest-impact optimizations or refactorings.",
}


def _build_code_assistant_prompt(goal: str = "review") -> str:
    raw = (goal or "review").strip().lower()
    mode = raw if raw in _CODE_GOAL_INSTRUCTIONS else "review"
    extra = (
        ""
        if raw in _CODE_GOAL_INSTRUCTIONS or not raw
        else f"Additional user goal: {goal.strip()[:200]}\n"
    )
    return (
        "Act as a senior code reviewer inspecting the code visible on this screen.\n"
        f"Mode: {mode}. {_CODE_GOAL_INSTRUCTIONS[mode]}\n"
        f"{extra}"
        "Respond concisely with:\n"
        "1. Scope — language, file/tab name if visible, and note explicitly if lines are truncated or scrolled off-screen.\n"
        "2. Bugs / Errors — quote exact visible line(s) for any real bugs or compiler/linter squiggles; distinguish code diffs from active crashes.\n"
        "3. Optimizations & Fixes — numbered high-value improvements with short drop-in snippets and 1-line rationale each.\n"
        "Do NOT invent unseen imports, functions, or surrounding context."
    )


def _build_screen_context_prompt(task: str = "") -> str:
    extra = (task or "").strip()[:240]
    task_line = f"User goal: {extra}\n" if extra else ""
    return (
        "Analyze the spatial and functional relationships between elements visible on this screen "
        "to support smarter automation (read-only analysis — do not claim actions were executed).\n"
        f"{task_line}"
        "Respond concisely with:\n"
        "1. Layout & Active Context — active window, secondary panes/tabs/dialogs/terminals, and current state.\n"
        "2. Element Relationships — how visible elements connect (e.g., terminal error -> editor line, form field -> validation message, source -> destination pane).\n"
        "3. Suggested Next Steps — short ordered automation plan naming the target app/UI control and why. "
        "Flag any irreversible actions (delete, send, pay, push) as requiring user confirmation.\n"
        "If nothing relevant to the user goal is visible, state that clearly."
    )


@function_tool()
async def analyze_screen_code(goal: str = "review") -> str:
    """
    Analyze code currently open on screen to spot bugs/errors, suggest optimizations,
    and provide concise drop-in fixes.

    Args:
        goal: Focus mode ('review', 'bugs', 'optimize', 'explain', 'refactor') or a short custom goal.
    """
    from Tools.human_core import human_core

    human_core.on_tool_start("analyze_screen_code", {"goal": goal})
    return await _analyzer.run(_build_code_assistant_prompt(goal))


@function_tool()
async def understand_screen_context(task: str = "") -> str:
    """
    Interpret how different elements, panes, and windows on screen relate to each other
    and propose a read-only next-step automation plan.

    Args:
        task: Optional user objective to tailor the element relationships and next steps.
    """
    from Tools.human_core import human_core

    human_core.on_tool_start("understand_screen_context", {"task": task})
    return await _analyzer.run(_build_screen_context_prompt(task))


def _build_checklist_widget_html(title: str, items: List[str]) -> str:
    import html as html_lib

    safe_title = html_lib.escape(title or "Nova Checklist")
    rows = "".join(
        "<label class='row'>"
        f"<input type='checkbox' data-idx='{i}'><span>{html_lib.escape(item)}</span></label>"
        for i, item in enumerate(items)
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{safe_title}</title>"
        "<style>"
        "*{box-sizing:border-box}body{margin:0;padding:14px;background:#0d1117;color:#e6edf3;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:13px}"
        "h1{font-size:15px;margin:0 0 10px;font-weight:600;color:#58a6ff}"
        ".row{display:flex;gap:8px;align-items:flex-start;padding:7px 8px;margin-bottom:5px;"
        "background:#161b22;border:1px solid #30363d;border-radius:6px;cursor:pointer}"
        ".row input:checked+span{text-decoration:line-through;color:#8b949e}"
        "</style></head><body>"
        f"<h1>{safe_title}</h1>{rows}"
        "<script>"
        "const key='nova_cl_'+document.title;"
        "const st=JSON.parse(localStorage.getItem(key)||'{}');"
        "document.querySelectorAll('input[data-idx]').forEach(el=>{"
        "const i=el.dataset.idx;el.checked=!!st[i];"
        "el.onchange=()=>{st[i]=el.checked;localStorage.setItem(key,JSON.stringify(st));};"
        "});"
        "</script></body></html>"
    )


@function_tool()
async def pin_analysis_as_widget(
    title: str, items_text: str, open_widget: bool = True
) -> str:
    """Turn a vision/code checklist (newline or semicolon separated) into a floating offline widget."""
    raw_items = [
        re.sub(r"^[\s\-*\d.)]+", "", part).strip()[:200]
        for part in re.split(r"[\n;]+", items_text or "")
    ]
    items = [it for it in raw_items if it][:20]
    if not items:
        return "Provide at least one checklist item to pin as a widget."
    clean_title = (title or "Nova Checklist").strip()[:80] or "Nova Checklist"
    from Tools.widget_forge import reopen_widget_window, save_widget

    wid = f"vis_{re.sub(r'[^A-Za-z0-9_-]', '_', clean_title.lower())[:36] or 'list'}"
    html = _build_checklist_widget_html(clean_title, items)
    save_widget(
        title=clean_title,
        widget_type="checklist",
        html_content=html,
        width=360,
        height=min(560, 120 + len(items) * 44),
        is_pinned=1,
        widget_id=wid,
    )
    launched = bool(reopen_widget_window(wid).get("launched")) if open_widget else False
    action = "Opened" if launched else "Saved"
    return f"{action} checklist widget '{clean_title}' ({wid}) with {len(items)} item(s)."


@function_tool()
async def execute_screen_step(instruction: str, confirmed: bool = False) -> str:
    """Preview a screen-context automation step, or approve it via safety_gate before handoff."""
    clean = (instruction or "").strip()[:240]
    if not clean:
        return "Specify which screen step you want to preview or run."
    if not confirmed:
        plan = await _analyzer.run(_build_screen_context_prompt(clean))
        return (
            f"Step preview (NOT executed yet):\n{plan}\n\n"
            "To proceed, confirm with the user and call execute_screen_step with confirmed=True "
            "(then run the exact UI action tool such as press_element/type_element/click_on_screen_text)."
        )
    from safety_gate import guard_action

    blocked = await guard_action("execute_screen_step", f"Execute screen step: {clean}")
    if blocked:
        return blocked
    return (
        f"Approved via safety_gate: '{clean}'. "
        "Proceed using inspect_active_window + press_element/type_element or click_on_screen_text."
    )


@function_tool()
async def list_available_models() -> str:
    """List available screen vision engines (OpenRouter, Gemini Vision, local Ollama)."""
    lines = []
    has_or = bool(_analyzer._openrouter_key())
    or_model = os.getenv("OPENROUTER_VISION_MODEL", _analyzer.cfg.openrouter_model)
    lines.append(
        f"OpenRouter Vision ({or_model}): {'ready' if has_or else 'needs OPENROUTER_API_KEY'}"
    )
    has_gemini = bool(_GENAI_OK and os.getenv("GOOGLE_API_KEY", "").strip())
    lines.append(
        f"Gemini Vision ({_analyzer.cfg.gemini_model}): {'ready' if has_gemini else 'needs GOOGLE_API_KEY'}"
    )
    models = _analyzer.list_ollama_models()
    if models:
        lines.append("Local Ollama models: " + ", ".join(models))
    else:
        lines.append("Local Ollama: not running or no models installed")
    return "\n".join(lines)


@function_tool()
async def switch_vision_model(model_name: str) -> str:
    """
    Switch active screen vision provider or model at runtime.

    Args:
        model_name: 'openrouter', 'gemini', 'auto', 'vendor/model' (OpenRouter),
                    or a local Ollama model name (e.g. 'qwen3.5:2b', 'llava').
    """
    name = model_name.strip()
    low = name.lower()
    if low in ("auto", "openrouter", "gemini"):
        _analyzer.cfg.provider = low
        os.environ["SCREEN_VISION_PROVIDER"] = low
        return f"Screen vision provider switched to: {low}"
    if "/" in name:
        _analyzer.cfg.openrouter_model = name
        _analyzer.cfg.provider = "openrouter"
        os.environ["OPENROUTER_VISION_MODEL"] = name
        os.environ["SCREEN_VISION_PROVIDER"] = "openrouter"
        return f"Switched screen vision to OpenRouter model: {name}"

    available = _analyzer.list_ollama_models()
    if name not in available:
        return (
            f"'{name}' not found in local Ollama.\n"
            f"Pull with: ollama pull {name}\n"
            f"Available: {', '.join(available) or 'none'}"
        )
    _analyzer.cfg.ollama_model = name
    _analyzer.cfg.provider = "ollama"
    os.environ["SCREEN_VISION_PROVIDER"] = "ollama"
    return f"Switched screen vision to local Ollama model: {name}"


@function_tool()
async def set_capture_region(x: int, y: int, width: int, height: int) -> str:
    """
    Set a specific screen region (x, y, width, height) for screen capture.
    """
    sw, sh = pyautogui.size()
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > sw or y + height > sh:
        return f"Invalid region. Screen size is {sw}x{sh}."
    _analyzer.capture.config.region = (x, y, width, height)
    return f"Capture region set to ({x}, {y}, {width}x{height})."


@function_tool()
async def clear_capture_region() -> str:
    """Clear the capture region so the full primary screen is captured."""
    _analyzer.capture.config.region = None
    return "Capture region cleared — full screen will be captured."
