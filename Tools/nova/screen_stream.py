"""Background change-gated screen capture.

Captures the primary monitor in a daemon thread. A small 64x36 thumbnail
is compared with the previous frame. Only when the mean absolute pixel
difference is above the threshold does it encode a new 1280px-wide JPEG.
"""

from __future__ import annotations

import io
import threading
import time
from typing import Optional

try:
    from .config import (
        CAPTURE_FPS,
        CAPTURE_MONITOR,
        CHANGE_THRESHOLD,
        JPEG_QUALITY,
        SCREEN_WIDTH,
        THUMB_SIZE,
    )
except ImportError:  # run as a plain script
    from config import (
        CAPTURE_FPS,
        CAPTURE_MONITOR,
        CHANGE_THRESHOLD,
        JPEG_QUALITY,
        SCREEN_WIDTH,
        THUMB_SIZE,
    )


class ScreenStream:
    """Keeps the newest changed screen frame as JPEG bytes."""

    def __init__(
        self,
        monitor: int = CAPTURE_MONITOR,
        width: int = SCREEN_WIDTH,
        threshold: float = CHANGE_THRESHOLD,
        fps: float = CAPTURE_FPS,
        jpeg_quality: int = JPEG_QUALITY,
    ):
        self.monitor = monitor
        self.width = width
        self.threshold = threshold
        self.interval = 1.0 / max(1.0, fps)
        self.jpeg_quality = jpeg_quality
        self._frame: Optional[bytes] = None
        self._frame_at: float = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._warned = False

    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    def get_frame(self) -> Optional[bytes]:
        """Newest changed JPEG frame, or None before the first capture."""
        with self._lock:
            return self._frame

    def frame_age(self) -> float:
        with self._lock:
            if not self._frame_at:
                return float("inf")
            return time.monotonic() - self._frame_at

    # ------------------------------------------------------------------
    def _loop(self) -> None:
        try:
            import mss
            import numpy as np
            from PIL import Image
        except Exception as exc:
            if not self._warned:
                self._warned = True
                print(
                    f"[screen] capture disabled, missing package: {exc}",
                    flush=True,
                )
            return
        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                index = self.monitor if 0 <= self.monitor < len(monitors) else 1
                mon = monitors[index]
                previous = None
                while not self._stop.is_set():
                    started = time.monotonic()
                    try:
                        shot = sct.grab(mon)
                        img = Image.frombytes("RGB", shot.size, shot.rgb)
                        thumb = img.resize(THUMB_SIZE, Image.BILINEAR)
                        small = np.asarray(thumb, dtype=np.float32)
                        changed = previous is None
                        if previous is not None:
                            diff = float(np.mean(np.abs(small - previous)))
                            changed = diff > self.threshold
                        previous = small
                        if changed:
                            if self.width and img.width != self.width:
                                new_h = max(
                                    1, int(round(img.height * self.width / img.width))
                                )
                                img = img.resize((self.width, new_h), Image.BILINEAR)
                            buf = io.BytesIO()
                            img.save(buf, format="JPEG", quality=self.jpeg_quality)
                            with self._lock:
                                self._frame = buf.getvalue()
                                self._frame_at = time.monotonic()
                    except Exception:
                        # Transient capture errors (lock screen, display change) are fine.
                        pass
                    elapsed = time.monotonic() - started
                    self._stop.wait(max(0.0, self.interval - elapsed))
        except Exception as exc:
            if not self._warned:
                self._warned = True
                print(f"[screen] capture stopped: {exc}", flush=True)
