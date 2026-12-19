"""Offline voice input and barge-in speech output.

* Hold ``Ctrl+Space`` to talk. Recording starts at 16 kHz mono float32.
  Pressing the hotkey immediately stops Nova's speech (barge-in).
* On key release, faster-whisper transcribes locally with ``beam_size=1``
  (CUDA float16 when an NVIDIA GPU is available, else int8 CPU). If
  faster-whisper is not installed, it falls back to Gemini transcription
  using GOOGLE_API_KEY / GEMINI_API_KEY.
* Hotkeys use pynput when available, else a Win32 polling fallback.
* TTS runs in a worker thread (pyttsx3, or Windows SAPI when pyttsx3 is
  missing) so it never blocks the main loop.
"""

from __future__ import annotations

import io
import os
import queue
import subprocess
import threading
import time
import wave
from typing import Optional

try:
    from .config import SAMPLE_RATE, TALK_HOTKEY, WHISPER_MODEL
except ImportError:  # run as a plain script
    from config import SAMPLE_RATE, TALK_HOTKEY, WHISPER_MODEL


class TTSEngine:
    """Non-blocking speaker with an immediate stop for barge-in."""

    def __init__(self) -> None:
        self._queue: "queue.Queue[Optional[tuple[int, str]]]" = queue.Queue()
        self._lock = threading.Lock()
        self._generation = 0
        self._engine = None
        self._proc = None
        self._thread: Optional[threading.Thread] = None
        self._backend = ""

    def _ensure_thread(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._run, name="nova-tts", daemon=True
            )
            self._thread.start()

    def speak(self, text: str) -> None:
        clean = " ".join((text or "").split())
        if not clean:
            return
        self._ensure_thread()
        with self._lock:
            self._generation += 1
            gen = self._generation
        self._queue.put((gen, clean))

    def stop(self) -> None:
        """Stop speech now and drop any queued lines."""
        with self._lock:
            self._generation += 1
            engine = self._engine
            proc = self._proc
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def shutdown(self) -> None:
        self.stop()
        self._queue.put(None)

    def _speak_sapi(self, text: str) -> None:
        if os.name != "nt":
            print(f"Nova: {text}", flush=True)
            return
        safe = text.replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate=1; "
            f"$s.Speak('{safe}')"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-Command", script],
            creationflags=flags,
        )
        self._proc = proc
        try:
            proc.wait()
        finally:
            if self._proc is proc:
                self._proc = None

    def _run(self) -> None:
        engine = None
        try:
            import pyttsx3  # type: ignore[reportMissingModuleSource]
            engine = pyttsx3.init()
            engine.setProperty("rate", 195)
            self._backend = "pyttsx3"
        except Exception:
            engine = None
            self._backend = "sapi" if os.name == "nt" else "print"
        with self._lock:
            self._engine = engine
        while True:
            item = self._queue.get()
            if item is None:
                break
            gen, text = item
            with self._lock:
                if gen != self._generation:
                    continue
            try:
                if engine is not None:
                    engine.say(text)
                    engine.runAndWait()
                else:
                    self._speak_sapi(text)
            except Exception:
                pass


class VoiceController:
    """Hold Ctrl+Space push-to-talk with local faster-whisper STT."""

    def __init__(
        self,
        command_queue: "queue.Queue[str]",
        *,
        sample_rate: int = SAMPLE_RATE,
        model_size: str = WHISPER_MODEL,
        language: str = "",
        tts: Optional[TTSEngine] = None,
    ) -> None:
        self.command_queue = command_queue
        self.sample_rate = sample_rate
        self.model_size = model_size
        self.language = language
        self.tts = tts or TTSEngine()
        self._recording = False
        self._frames: list = []
        self._stream = None
        self._listener = None
        self._poll_thread: Optional[threading.Thread] = None
        self._poll_stop = threading.Event()
        self._ctrl_down = False
        self._space_down = False
        self._whisper = None
        self._whisper_failed = False
        self._whisper_lock = threading.Lock()
        self._transcribe_thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    def start(self) -> None:
        try:
            import sounddevice  # noqa: F401
        except Exception as exc:
            raise RuntimeError(f"sounddevice is missing: {exc}")
        try:
            from pynput import keyboard  # type: ignore[reportMissingModuleSource]

            self._listener = keyboard.Listener(
                on_press=self._on_press, on_release=self._on_release
            )
            self._listener.daemon = True
            self._listener.start()
            print("[voice] Ctrl+Space push-to-talk ready (pynput)", flush=True)
        except Exception:
            self._start_polling_hotkey()

    def _start_polling_hotkey(self) -> None:
        """Win32 polling fallback when pynput is not installed."""
        if os.name != "nt":
            raise RuntimeError("pynput is missing (hotkey fallback needs Windows)")
        import ctypes

        user32 = ctypes.windll.user32
        VK_CONTROL = 0x11
        VK_SPACE = 0x20

        def _down(vk: int) -> bool:
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        def loop() -> None:
            prev_ctrl = prev_space = False
            while not self._poll_stop.is_set():
                time.sleep(0.02)
                try:
                    ctrl = _down(VK_CONTROL)
                    space = _down(VK_SPACE)
                    combo = ctrl and space
                    prev_combo = prev_ctrl and prev_space
                    if combo and not prev_combo and not self._recording:
                        self._ctrl_down, self._space_down = True, True
                        self._begin_talk()
                    elif not combo and prev_combo and self._recording:
                        self._ctrl_down, self._space_down = False, False
                        self._stop_recording()
                        self._finish_utterance()
                    prev_ctrl, prev_space = ctrl, space
                except Exception:
                    pass

        self._poll_stop.clear()
        self._poll_thread = threading.Thread(
            target=loop, name="nova-hotkey-poll", daemon=True
        )
        self._poll_thread.start()
        print("[voice] Ctrl+Space push-to-talk ready (Win32 polling)", flush=True)

    def stop(self) -> None:
        self._stop_recording()
        self._poll_stop.set()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        self.tts.shutdown()

    # ------------------------------------------------------------------
    def _on_press(self, key) -> None:
        from pynput.keyboard import Key  # type: ignore[reportMissingModuleSource]

        if key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r):
            self._ctrl_down = True
        elif key == Key.space:
            self._space_down = True
        if self._ctrl_down and self._space_down and not self._recording:
            self._begin_talk()

    def _on_release(self, key) -> None:
        from pynput.keyboard import Key  # type: ignore[reportMissingModuleSource]

        released_ctrl = key in (Key.ctrl, Key.ctrl_l, Key.ctrl_r)
        if released_ctrl:
            self._ctrl_down = False
        elif key == Key.space:
            self._space_down = False
        if self._recording and (released_ctrl or key == Key.space):
            self._stop_recording()
            self._finish_utterance()

    # ------------------------------------------------------------------
    def _begin_talk(self) -> None:
        # Barge-in: stop any speech immediately.
        try:
            self.tts.stop()
        except Exception:
            pass
        try:
            import sounddevice as sd

            self._frames = []
            self._recording = True
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            self._stream.start()
            print("\n[voice] listening...", flush=True)
        except Exception as exc:
            self._recording = False
            print(f"[voice] cannot record: {exc}", flush=True)

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if self._recording:
            self._frames.append(indata.copy())

    def _stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def _finish_utterance(self) -> None:
        frames = list(self._frames)
        self._frames = []
        if not frames:
            return
        # Transcribe in the background so the hotkey listener stays responsive.
        self._transcribe_thread = threading.Thread(
            target=self._transcribe, args=(frames,), name="nova-whisper", daemon=True
        )
        self._transcribe_thread.start()

    def _get_whisper(self):
        with self._whisper_lock:
            if self._whisper is not None:
                return self._whisper
            from faster_whisper import WhisperModel  # type: ignore[reportMissingModuleSource]

            device, compute_type = "cpu", "int8"
            try:
                import ctranslate2  # type: ignore[reportMissingModuleSource]

                if ctranslate2.get_cuda_device_count() > 0:
                    device, compute_type = "cuda", "float16"
            except Exception:
                pass
            self._whisper = WhisperModel(
                self.model_size, device=device, compute_type=compute_type
            )
            return self._whisper

    def _transcribe_gemini(self, audio) -> str:
        """Fallback STT with Gemini (uses the repo's existing Google key)."""
        import numpy as np
        from google import genai
        from google.genai import types

        key = (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("GOOGLE_API_KEY", "").strip()
        )
        if not key:
            raise RuntimeError(
                "faster-whisper is not installed and GOOGLE_API_KEY/GEMINI_API_KEY is empty"
            )
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm.tobytes())
        model = os.getenv("NOVA_STT_MODEL", "gemini-2.5-flash").strip()
        client = genai.Client(api_key=key)
        response = client.models.generate_content(
            model=model,
            contents=[
                types.Part.from_bytes(data=buf.getvalue(), mime_type="audio/wav"),
                "Transcribe this speech exactly as spoken. Reply with only the "
                "transcript text, no notes or quotes.",
            ],
        )
        return (getattr(response, "text", "") or "").strip()

    def _transcribe(self, frames: list) -> None:
        try:
            import numpy as np

            audio = np.concatenate(frames, axis=0).reshape(-1).astype(np.float32)
        except Exception as exc:
            print(f"[voice] audio error: {exc}", flush=True)
            return
        if audio.size < int(self.sample_rate * 0.2):
            return
        text = ""
        try:
            model = self._get_whisper()
            kwargs = {
                "beam_size": 1,
                "vad_filter": True,
                "word_timestamps": False,
            }
            if self.language:
                kwargs["language"] = self.language
            segments, _info = model.transcribe(audio, **kwargs)
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception:
            # faster-whisper not installed (or failed): use Gemini STT fallback.
            try:
                text = self._transcribe_gemini(audio)
            except Exception as exc:
                print(f"[voice] transcription failed: {exc}", flush=True)
                return
        if text:
            print(f"You: {text}", flush=True)
            self.command_queue.put(text)
