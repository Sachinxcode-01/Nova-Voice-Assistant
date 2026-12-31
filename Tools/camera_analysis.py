"""
Camera Analysis Tool — Ollama + Modern Tkinter UI
==================================================
Clean, flat, modern design — macOS-style window chrome,
step indicators with icons, monospaced log, query display.

Install:
    pip install ollama opencv-python livekit-agents

Pull model:
    ollama pull qwen2.5:2b
"""

import asyncio
import base64
import logging
import os
import cv2
import time
import threading
from typing import Optional
from dataclasses import dataclass, field

import ollama

try:
    from google import genai
    from google.genai import types as genai_types

    _GENAI_OK = True
except ImportError:
    _GENAI_OK = False

try:
    import tkinter as tk
    from tkinter import font as tkfont

    _TK_OK = True
except Exception:
    tk = None  # type: ignore[assignment]
    tkfont = None  # type: ignore[assignment]
    _TK_OK = False

from livekit.agents import function_tool


# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────


@dataclass
class OllamaConfig:
    host: str = field(
        default_factory=lambda: os.getenv("OLLAMA_HOST", "http://localhost:11434")
    )
    model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:2b")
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
    provider: str = field(
        default_factory=lambda: (
            os.getenv("SCREEN_VISION_PROVIDER", "auto").strip().lower()
        )
    )
    temperature: float = 0.4
    max_tokens: int = 1024
    show_ui: bool = field(
        default_factory=lambda: (
            os.getenv("NOVA_CAMERA_UI", "0").strip().lower()
            in ("1", "true", "yes", "on")
        )
    )


@dataclass
class CameraConfig:
    width: int = 1280
    height: int = 720
    warmup_frames: int = 2
    jpeg_quality: int = 90
    device_index: int = 0


# ─────────────────────────────────────────────
# DESIGN TOKENS
# ─────────────────────────────────────────────

C = {
    "bg": "#ffffff",
    "bg2": "#f7f7f5",
    "bg3": "#eeeeec",
    "border": "#e5e5e3",
    "text": "#1a1a1a",
    "muted": "#888780",
    "hint": "#b4b2a9",
    "purple": "#534AB7",
    "purple_bg": "#EEEDFE",
    "purple_text": "#3C3489",
    "purple_border": "#AFA9EC",
    "green": "#3B6D11",
    "green_bg": "#EAF3DE",
    "green_text": "#27500A",
    "green_border": "#97C459",
    "red": "#A32D2D",
    "red_bg": "#FCEBEB",
    "dot_red": "#E24B4A",
    "dot_yellow": "#EF9F27",
    "dot_green": "#639922",
}

STEPS = [
    "Ollama check",
    "Camera open",
    "Warmup frames",
    "Frame capture",
    "Translate query",
    "Ollama inference",
    "Result ready",
]

W, H = 500, 560


# ─────────────────────────────────────────────
# MODERN TKINTER UI
# ─────────────────────────────────────────────


class CameraAnalysisUI:
    """
    Clean modern popup — daemon thread, asyncio-safe.
    All updates via root.after(0, fn).
    """

    def __init__(self, query: str, model: str):
        self.query = query
        self.model = model
        self.cancelled = False
        self._root = None
        self._ready = threading.Event()
        self._pbar_w = W - 44

        t = threading.Thread(target=self._build, daemon=True)
        t.start()
        self._ready.wait(timeout=4)

    # ── build window ──────────────────────────────────────────────────────────

    def _build(self):
        root = tk.Tk()
        self._root = root
        root.title("")
        root.geometry(f"{W}x{H}")
        root.resizable(False, False)
        root.configure(bg=C["bg"])

        root.update_idletasks()
        x = (root.winfo_screenwidth() - W) // 2
        y = (root.winfo_screenheight() - H) // 2
        root.geometry(f"{W}x{H}+{x}+{y}")

        # fonts
        self._fb = tkfont.Font(family="Helvetica Neue", size=13, weight="normal")
        self._fbm = tkfont.Font(family="Helvetica Neue", size=12)
        self._fs = tkfont.Font(family="Helvetica Neue", size=10)
        self._fm = tkfont.Font(family="Menlo", size=9)

        self._draw_topbar(root)
        self._draw_body(root)

        self._ready.set()
        root.protocol("WM_DELETE_WINDOW", self._on_cancel)
        root.mainloop()

    def _draw_topbar(self, root):
        bar = tk.Frame(root, bg=C["bg2"], height=44)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        dots_f = tk.Frame(bar, bg=C["bg2"])
        dots_f.place(x=14, rely=0.5, anchor="w")
        for col in [C["dot_red"], C["dot_yellow"], C["dot_green"]]:
            cv = tk.Canvas(
                dots_f, width=12, height=12, bg=C["bg2"], highlightthickness=0
            )
            cv.pack(side="left", padx=3)
            cv.create_oval(1, 1, 11, 11, fill=col, outline="")

        tk.Label(
            bar, text="Camera Analysis", font=self._fb, bg=C["bg2"], fg=C["muted"]
        ).place(relx=0.5, rely=0.5, anchor="center")

        tk.Frame(root, bg=C["border"], height=1).pack(fill="x")

    def _draw_body(self, root):
        body = tk.Frame(root, bg=C["bg"], padx=22, pady=16)
        body.pack(fill="both", expand=True)

        # model row
        mr = tk.Frame(body, bg=C["bg"])
        mr.pack(fill="x", pady=(0, 10))

        dot_c = tk.Canvas(mr, width=8, height=8, bg=C["bg"], highlightthickness=0)
        dot_c.pack(side="left", padx=(0, 6))
        dot_c.create_oval(1, 1, 7, 7, fill=C["dot_green"], outline="")

        tk.Label(
            mr,
            text=self.model,
            font=self._fs,
            bg=C["purple_bg"],
            fg=C["purple_text"],
            padx=9,
            pady=3,
        ).pack(side="left")

        tk.Label(
            mr, text="Ollama", font=self._fs, bg=C["bg2"], fg=C["muted"], padx=9, pady=3
        ).pack(side="left", padx=(5, 0))

        self._step_counter = tk.Label(
            mr, text="Step 0 of 7", font=self._fs, bg=C["bg"], fg=C["hint"]
        )
        self._step_counter.pack(side="right")

        # progress bar
        pb = tk.Canvas(body, height=3, bg=C["bg2"], highlightthickness=0)
        pb.pack(fill="x", pady=(0, 14))
        self._pbar_canvas = pb
        self._pbar_fill = pb.create_rectangle(0, 0, 0, 3, fill=C["purple"], width=0)

        def _on_resize(e):
            self._pbar_w = e.width

        pb.bind("<Configure>", _on_resize)

        # step rows
        sf = tk.Frame(body, bg=C["bg"])
        sf.pack(fill="x", pady=(0, 10))

        self._srows = []
        self._sdots = []
        self._snames = []
        self._sdetails = []

        for name in STEPS:
            row = tk.Frame(sf, bg=C["bg2"])
            row.pack(fill="x", pady=2)

            dc = tk.Canvas(row, width=28, height=28, bg=C["bg2"], highlightthickness=0)
            dc.pack(side="left", padx=(6, 0), pady=3)
            dc.create_oval(5, 5, 23, 23, fill=C["bg3"], outline="", tags="circ")

            nl = tk.Label(row, text=name, font=self._fbm, bg=C["bg2"], fg=C["hint"])
            nl.pack(side="left", padx=(8, 0), pady=4)

            dl = tk.Label(row, text="waiting", font=self._fs, bg=C["bg2"], fg=C["hint"])
            dl.pack(side="right", padx=(0, 10), pady=4)

            self._srows.append(row)
            self._sdots.append(dc)
            self._snames.append(nl)
            self._sdetails.append(dl)

        # log
        log_wrap = tk.Frame(body, bg=C["bg2"])
        log_wrap.pack(fill="x", pady=(0, 10))

        self._log = tk.Text(
            log_wrap,
            height=4,
            font=self._fm,
            bg=C["bg2"],
            fg=C["muted"],
            bd=0,
            relief="flat",
            state="disabled",
            wrap="none",
            padx=10,
            pady=8,
        )
        self._log.pack(fill="x")
        self._log.tag_config("ok", foreground=C["green"])
        self._log.tag_config("active", foreground=C["purple"])
        self._log.tag_config("err", foreground=C["red"])
        self._log.tag_config("dim", foreground=C["hint"])

        # query box
        qf = tk.Frame(body, bg=C["bg2"])
        qf.pack(fill="x", pady=(0, 12))
        tk.Label(
            qf, text="QUERY", font=self._fs, bg=C["bg2"], fg=C["hint"], padx=10, pady=5
        ).pack(side="left")
        q = self.query if len(self.query) <= 54 else self.query[:51] + "…"
        tk.Label(qf, text=q, font=self._fbm, bg=C["bg2"], fg=C["text"], pady=5).pack(
            side="left"
        )

        # cancel
        tk.Button(
            body,
            text="Cancel",
            font=self._fbm,
            bg=C["bg"],
            fg=C["text"],
            activebackground=C["bg2"],
            activeforeground=C["text"],
            bd=1,
            relief="solid",
            highlightbackground=C["border"],
            cursor="hand2",
            command=self._on_cancel,
            width=18,
            pady=6,
        ).pack()

    # ── internal ──────────────────────────────────────────────────────────────

    def _on_cancel(self):
        self.cancelled = True
        if self._root:
            self._root.after(1200, self._root.destroy)

    def _log_add(self, msg: str, tag: str):
        def _do():
            self._log.config(state="normal")
            ts = time.strftime("%H:%M:%S")
            self._log.insert("1.0", f"{ts}  {msg}\n", tag)
            self._log.config(state="disabled")

        if self._root:
            self._root.after(0, _do)

    def _draw_dot(self, dc: tk.Canvas, state: str, bg: str):
        colors = {
            "done": (C["green"], True, False),
            "active": (C["purple"], False, True),
            "error": (C["red"], False, False),
            "idle": (C["bg3"], False, False),
        }
        fill, checkmark, inner = colors.get(state, colors["idle"])
        dc.config(bg=bg)
        dc.delete("all")
        dc.create_oval(5, 5, 23, 23, fill=fill, outline="")
        if checkmark:
            dc.create_line(9, 14, 12, 17, fill="white", width=2, capstyle="round")
            dc.create_line(12, 17, 19, 10, fill="white", width=2, capstyle="round")
        elif inner:
            dc.create_oval(10, 10, 18, 18, fill="white", outline="")

    # ── public API ────────────────────────────────────────────────────────────

    def set_step(self, idx: int, state: str = "active", detail: str = ""):
        if not self._root or self.cancelled:
            return

        style_map = {
            "done": (C["green_bg"], C["green_text"], C["green"]),
            "active": (C["purple_bg"], C["purple_text"], C["purple"]),
            "error": (C["red_bg"], C["red"], C["red"]),
            "idle": (C["bg2"], C["hint"], C["hint"]),
        }

        def _do():
            self._pbar_canvas.coords(
                self._pbar_fill, 0, 0, int(self._pbar_w * idx / len(STEPS)), 3
            )
            self._step_counter.config(text=f"Step {idx} of {len(STEPS)}")

            for i in range(len(STEPS)):
                s = "done" if i < idx else (state if i == idx else "idle")
                bg, fg, dfg = style_map[s]

                self._srows[i].config(bg=bg)
                self._snames[i].config(bg=bg, fg=fg)
                self._sdetails[i].config(bg=bg, fg=dfg)
                self._draw_dot(self._sdots[i], s, bg)

                if i == idx:
                    self._sdetails[i].config(text=detail or "...")
                elif i < idx:
                    cur = self._sdetails[i].cget("text")
                    if cur in ("waiting", "..."):
                        self._sdetails[i].config(text="done")
                else:
                    self._sdetails[i].config(text="waiting")

        self._root.after(0, _do)

    def log(self, msg: str, tag: str = "dim"):
        self._log_add(msg, tag)

    def finish(self, result_preview: str = ""):
        if not self._root:
            return

        def _do():
            self._pbar_canvas.coords(self._pbar_fill, 0, 0, self._pbar_w, 3)
            self._step_counter.config(text=f"Step {len(STEPS)} of {len(STEPS)}")
            if result_preview:
                p = result_preview[:68] + ("…" if len(result_preview) > 68 else "")
                self._log_add("Result: " + p, "ok")
            self._root.after(2200, self._root.destroy)

        self._root.after(0, _do)

    def error(self, msg: str):
        self._log_add("Error: " + msg, "err")
        if self._root:
            self._root.after(2800, self._root.destroy)


# ─────────────────────────────────────────────
# TRANSLATION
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
        import aiohttp

        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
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
# CAMERA
# ─────────────────────────────────────────────


class CameraCapture:
    def __init__(self, config: Optional[CameraConfig] = None):
        self.config = config or CameraConfig()

    async def capture(self, ui: Optional[CameraAnalysisUI] = None) -> Optional[bytes]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync, ui)

    def _open_camera(self):
        # On Windows, CAP_DSHOW opens webcams in ~1s vs 20-30s for default MSMF.
        if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
            cap = cv2.VideoCapture(self.config.device_index, cv2.CAP_DSHOW)
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                cap.release()
        return cv2.VideoCapture(self.config.device_index)

    def _sync(self, ui: Optional[CameraAnalysisUI] = None) -> Optional[bytes]:
        cap = None
        try:
            cap = self._open_camera()
            if not cap or not cap.isOpened():
                if ui:
                    ui.log("Camera device not found", "err")
                return None

            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.height)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if ui:
                ui.log(
                    f"Camera opened ({self.config.width}x{self.config.height})", "ok"
                )

            for i in range(self.config.warmup_frames):
                cap.read()
                if ui:
                    ui.set_step(
                        2, "active", f"frame {i + 1}/{self.config.warmup_frames}"
                    )
                    if ui.cancelled:
                        return None

            if ui:
                ui.log(f"Warmup done ({self.config.warmup_frames} frames)", "ok")

            ret, frame = cap.read()
            if not ret or frame is None:
                if ui:
                    ui.log("Frame read failed", "err")
                return None

            params = [cv2.IMWRITE_JPEG_QUALITY, self.config.jpeg_quality]
            ok, enc = cv2.imencode(".jpg", frame, params)
            if ok:
                kb = len(enc.tobytes()) // 1024
                if ui:
                    ui.log(f"Captured ~{kb} KB JPEG", "ok")
                return enc.tobytes()
            return None

        except Exception as e:
            if ui:
                ui.log(f"Camera error: {e}", "err")
            return None
        finally:
            if cap:
                cap.release()


# ─────────────────────────────────────────────
# ANALYZER
# ─────────────────────────────────────────────

_OPENROUTER_FALLBACK_MODELS = (
    "google/gemini-2.5-flash-lite",
    "google/gemini-3.1-flash-lite",
    "google/gemini-3.5-flash-lite",
)
_RETIRED_OPENROUTER_MODELS = frozenset({"google/gemini-2.5-flash"})
_logger = logging.getLogger(__name__)


class OllamaVisionAnalyzer:
    def __init__(
        self,
        ollama_config: Optional[OllamaConfig] = None,
        camera_config: Optional[CameraConfig] = None,
    ):
        self.cfg = ollama_config or OllamaConfig()
        self.camera = CameraCapture(camera_config)
        self.client = ollama.Client(host=self.cfg.host)
        self._gemini_client = None
        self._gemini_key = ""
        self._http_client = None
        self._working_openrouter_model = ""

    def is_running(self) -> bool:
        try:
            self.client.list()
            return True
        except Exception:
            return False

    def list_models(self) -> list[str]:
        try:
            return [m.model for m in self.client.list().models]
        except Exception:
            return []

    def _openrouter_key(self) -> str:
        return (
            os.getenv("OPENROUTER_API_KEY", "") or os.getenv("OPENROUTER_KEY", "")
        ).strip()

    def _openrouter_candidates(self) -> list[str]:
        configured = (
            os.getenv("OPENROUTER_VISION_MODEL", self.cfg.openrouter_model) or ""
        ).strip()
        raw = [self._working_openrouter_model, configured, *_OPENROUTER_FALLBACK_MODELS]
        out: list[str] = []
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

    def _infer_openrouter(
        self, query: str, image_bytes: bytes, raw_prompt: bool = False
    ) -> str:
        api_key = self._openrouter_key()
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY not configured")
        base_url = (
            os.getenv("OPENROUTER_BASE_URL", self.cfg.openrouter_base_url).strip()
            or "https://openrouter.ai/api/v1"
        )
        url = base_url.rstrip("/") + "/chat/completions"
        prompt = (
            query
            if raw_prompt
            else (
                "Look at this camera image and answer directly in 1 to 2 concise spoken sentences. "
                "No markdown or labels.\n"
                f"User question: {query}"
            )
        )
        b64 = base64.b64encode(image_bytes).decode("ascii")
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        client = self._get_http_client()
        max_tokens = min(int(self.cfg.max_tokens), 256)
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
                    last_err = RuntimeError(
                        f"HTTP {resp.status_code} ({model_name}): {resp.text[:200]}"
                    )
                    _logger.warning(
                        "OpenRouter camera model %s failed (%s), trying next",
                        model_name,
                        resp.status_code,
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
                    return text
                last_err = RuntimeError(
                    f"OpenRouter camera vision returned empty response ({model_name})"
                )
            except Exception as exc:
                last_err = exc
                _logger.warning("OpenRouter camera model %s error: %s", model_name, exc)
                continue
        raise RuntimeError(
            f"OpenRouter camera vision failed: {last_err or 'no working model'}"
        )

    def _get_gemini_client(self):
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if not _GENAI_OK or not api_key:
            return None
        if self._gemini_client is None or self._gemini_key != api_key:
            try:
                self._gemini_client = genai.Client(
                    api_key=api_key,
                    http_options=genai_types.HttpOptions(timeout=25000),
                )
            except Exception:
                self._gemini_client = genai.Client(api_key=api_key)
            self._gemini_key = api_key
        return self._gemini_client

    def _infer_gemini(
        self, query: str, image_bytes: bytes, raw_prompt: bool = False
    ) -> str:
        client = self._get_gemini_client()
        if client is None:
            raise RuntimeError("GOOGLE_API_KEY not configured")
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
        prompt = (
            query
            if raw_prompt
            else (
                "You are Nova's real-time webcam vision module. Look at this camera image and answer concisely and naturally "
                "(1 to 3 spoken sentences, no markdown).\n"
                f"User question: {query}"
            )
        )
        last_err: Optional[Exception] = None
        for model_name in candidates:
            cfg_kwargs = {
                "temperature": self.cfg.temperature,
                "max_output_tokens": self.cfg.max_tokens,
            }
            if "2.5" in model_name:
                try:
                    cfg_kwargs["thinking_config"] = genai_types.ThinkingConfig(
                        thinking_budget=0
                    )
                except Exception:
                    pass
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[
                        genai_types.Part.from_bytes(
                            data=image_bytes, mime_type="image/jpeg"
                        ),
                        prompt,
                    ],
                    config=genai_types.GenerateContentConfig(**cfg_kwargs),
                )
                txt = (getattr(resp, "text", None) or "").strip()
                if txt:
                    return txt
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                if any(
                    tok in msg
                    for tok in (
                        "400",
                        "404",
                        "429",
                        "503",
                        "504",
                        "invalid_argument",
                        "unavailable",
                        "deadline",
                        "timeout",
                        "timed out",
                        "not found",
                    )
                ):
                    continue
                raise
        if last_err:
            raise last_err
        raise RuntimeError("Gemini Vision returned empty response")

    def _infer_ollama(self, query: str, image_bytes: bytes) -> str:
        try:
            r = self.client.chat(
                model=self.cfg.model,
                messages=[
                    {
                        "role": "user",
                        "content": query,
                        "images": [image_bytes],
                    }
                ],
                options={
                    "temperature": self.cfg.temperature,
                    "num_predict": self.cfg.max_tokens,
                },
            )
            return r.message.content.strip()
        except ollama.ResponseError as e:
            if "not found" in str(e).lower():
                return f"Model '{self.cfg.model}' not found. Run: ollama pull {self.cfg.model}"
            return f"Ollama error: {e}"
        except Exception as e:
            return f"Error: {e}"

    def _infer(self, query: str, image_bytes: bytes, raw_prompt: bool = False) -> str:
        provider = (
            os.getenv("SCREEN_VISION_PROVIDER", self.cfg.provider).strip().lower()
            or "auto"
        )
        has_openrouter = bool(self._openrouter_key())
        has_gemini = bool(_GENAI_OK and os.getenv("GOOGLE_API_KEY", "").strip())

        if provider in ("auto", "openrouter") and has_openrouter:
            try:
                return self._infer_openrouter(query, image_bytes, raw_prompt=raw_prompt)
            except Exception as or_err:
                _logger.warning(
                    "OpenRouter camera vision failed, trying fallback: %s", or_err
                )
                if provider == "openrouter" and not self.is_running():
                    return f"OpenRouter camera vision error: {or_err}"

        if provider in ("auto", "gemini") and has_gemini:
            try:
                return self._infer_gemini(query, image_bytes, raw_prompt=raw_prompt)
            except Exception as gem_err:
                if provider == "gemini" and not self.is_running():
                    return f"Gemini camera vision error: {gem_err}"

        # Local Ollama stays fixed as offline/fallback engine.
        if self.is_running():
            return self._infer_ollama(query, image_bytes)

        return (
            "Camera vision requires OPENROUTER_API_KEY (or GOOGLE_API_KEY) "
            f"or local Ollama running with '{self.cfg.model}'."
        )

    async def analyze(
        self, query: str, image_bytes: bytes, raw_prompt: bool = False
    ) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._infer, query, image_bytes, raw_prompt
        )

    async def analyze_image_bytes(self, query: str, image_bytes: bytes) -> str:
        if not image_bytes:
            return "No camera image provided."
        if not is_english(query):
            query = await translate_to_english(query) or query
        return await self.analyze(query, image_bytes)

    async def run_with_ui(self, query: str) -> str:
        use_ui = self.cfg.show_ui and _TK_OK
        ui = CameraAnalysisUI(query=query, model=self.cfg.model) if use_ui else None

        try:
            provider = (
                os.getenv("SCREEN_VISION_PROVIDER", self.cfg.provider).strip().lower()
                or "auto"
            )
            has_openrouter = bool(self._openrouter_key())
            has_gemini = bool(_GENAI_OK and os.getenv("GOOGLE_API_KEY", "").strip())

            if ui:
                ui.set_step(0, "active", "checking engine...")
                ui.log("Checking vision engine...", "active")

            if provider == "ollama" and not self.is_running():
                if ui:
                    ui.set_step(0, "error", "not found")
                    ui.error("Ollama not running")
                return f"Ollama not running.\nStart: ollama serve\nPull: ollama pull {self.cfg.model}"

            if not has_openrouter and not has_gemini and not self.is_running():
                if ui:
                    ui.set_step(0, "error", "no engine")
                    ui.error("No vision engine")
                return (
                    "Camera analysis needs OPENROUTER_API_KEY (or GOOGLE_API_KEY) "
                    f"or local Ollama running ({self.cfg.model})."
                )

            if ui:
                engine_lbl = (
                    "OpenRouter"
                    if (provider in ("auto", "openrouter") and has_openrouter)
                    else (
                        "Gemini"
                        if (provider in ("auto", "gemini") and has_gemini)
                        else "Ollama"
                    )
                )
                ui.set_step(0, "done", engine_lbl)
                ui.set_step(1, "active", "opening...")
                ui.set_step(2, "active", "settling...")

            image_bytes = await self.camera.capture(ui)

            if ui and ui.cancelled:
                return "Cancelled."

            if not image_bytes:
                if ui:
                    ui.set_step(1, "error", "failed")
                    ui.error("Camera not available")
                return "Camera capture failed — check webcam permissions or close apps using the camera."

            if ui:
                ui.set_step(
                    1, "done", f"{self.camera.config.width}×{self.camera.config.height}"
                )
                ui.set_step(2, "done", f"{self.camera.config.warmup_frames} frames")
                ui.set_step(3, "done", "captured")
                ui.set_step(4, "active", "checking...")

            if not is_english(query) and (
                provider == "ollama" or (not has_openrouter and not has_gemini)
            ):
                query = await translate_to_english(query) or query

            if ui:
                ui.set_step(4, "done", "ready")
                ui.set_step(5, "active", "analyzing...")

            t0 = time.time()
            result = await self.analyze(query, image_bytes)
            elapsed = f"{round(time.time() - t0, 1)}s"

            if ui:
                ui.set_step(5, "done", elapsed)
                ui.set_step(6, "done", "complete")
                ui.finish(result_preview=result)

            return result

        except Exception as e:
            if ui:
                ui.error(str(e))
            logging.getLogger(__name__).warning("Camera analysis failed: %s", e)
            from prompts import format_user_friendly_error

            return format_user_friendly_error(e, "looking through your camera")


# ─────────────────────────────────────────────
# SINGLETON + LIVEKIT TOOLS
# ─────────────────────────────────────────────

_analyzer = OllamaVisionAnalyzer()


@function_tool()
async def camera_analysis(query: str) -> str:
    """
    Capture a photo from the webcam and analyze what is physically in front of the camera.
    ONLY call when the user explicitly asks to look through the webcam or verify something
    physically in front of them (e.g. 'check my camera', 'what am I holding', 'do I look tired').
    Never call for screen questions, software features, or unrelated chat.

    Args:
        query: What to look for in the webcam image (any language).

    Returns:
        Text description or answer from the vision model.
    """
    from Tools.human_core import human_core

    human_core.on_tool_start("camera_analysis", {"query": query})
    return await _analyzer.run_with_ui(query)


def _build_deep_object_prompt(focus: str = "") -> str:
    extra = (focus or "").strip()[:240]
    focus_line = f"User focus: {extra}\n" if extra else ""
    return (
        "Analyze the main object(s) physically visible in this webcam photo beyond simple identification.\n"
        f"{focus_line}"
        "Respond concisely with these sections:\n"
        "1. Identity & Context — what it is, likely material/category/condition if clearly visible, and typical use case. "
        "Explicitly state uncertainty if fine labels, model numbers, or small defects are unreadable.\n"
        "2. Care & Maintenance — practical cleaning, storage, handling, or upkeep instructions.\n"
        "3. Usage Tips — 2-3 helpful tips or common mistakes to avoid.\n"
        "4. Safety Notes — only if relevant (electronics, sharp tools, chemicals, food, plants, medicine); never fabricate specs."
    )


@function_tool()
async def deep_object_analysis(focus: str = "") -> str:
    """
    Capture a webcam photo and perform deep object analysis: identity, context,
    care/maintenance instructions, usage tips, and relevant safety notes.
    ONLY call when the user explicitly asks to inspect a physical object via webcam.

    Args:
        focus: Optional question or aspect to focus on (e.g. 'how to clean it', 'is this plant healthy').
    """
    from Tools.human_core import human_core

    human_core.on_tool_start("deep_object_analysis", {"focus": focus})
    return await _analyzer.run_with_ui(_build_deep_object_prompt(focus))


@function_tool()
async def list_available_models() -> str:
    """List all models available in local Ollama installation."""
    models = _analyzer.list_models()
    if not models:
        return "No models found or Ollama is not running. Run: ollama serve"
    return "Available:\n" + "\n".join(f"  {m}" for m in models)


@function_tool()
async def switch_vision_model(model_name: str) -> str:
    """
    Switch active Ollama vision model at runtime.

    Args:
        model_name: e.g. 'llava', 'moondream', 'qwen2.5:2b'
    """
    available = _analyzer.list_models()
    if model_name not in available:
        return (
            f"'{model_name}' not found locally.\n"
            f"Pull: ollama pull {model_name}\n"
            f"Available: {', '.join(available) or 'none'}"
        )
    _analyzer.cfg.model = model_name
    return f"Switched to: {model_name}"
