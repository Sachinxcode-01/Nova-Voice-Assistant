"""True offline voice fallback for Nova (instant_router + Ollama + Windows SAPI5 TTS).

Zero new mandatory dependencies:
- LLM: reuses local Ollama (`Tools.cloud_router._call_ollama`)
- Commands: executes zero-LLM `instant_router` actions even if Ollama is stopped
- TTS: Windows SAPI5 (`win32com.client`) with instant interrupt/stop
- STT (optional): `faster_whisper` -> `whisper` -> Windows `System.Speech` fallback
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import tempfile
import threading
import time
import wave
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

import instant_router
from prompts import build_text_chat_instruction, sanitize_spoken_reply
from Tools.cloud_router import _call_ollama

logger = logging.getLogger("nova.offline_voice")

_OFFLINE_ERROR_MARKERS = (
    "429",
    "resource_exhausted",
    "quota",
    "rate limit",
    "too many requests",
    "401",
    "unauthenticated",
    "api_key_invalid",
    "invalid api key",
    "api key not valid",
    "getaddrinfo",
    "name or service",
    "network",
    "offline",
    "connection refused",
    "connection reset",
    "timed out",
    "timeout",
    "unreachable",
)


def is_offline_fallback_enabled() -> bool:
    return os.getenv("NOVA_OFFLINE_VOICE_FALLBACK", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    )


def is_offline_fallback_error(err: Exception | str | None) -> bool:
    """True when an error signals quota, auth, missing key, or network loss."""
    raw = str(err or "").strip().lower()
    if not raw:
        return False
    return any(tok in raw for tok in _OFFLINE_ERROR_MARKERS)


def _ollama_host() -> str:
    return os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def list_ollama_models(host: str | None = None, timeout: float = 1.5) -> list[str]:
    """Return installed Ollama model names, or [] if Ollama is unreachable."""
    base = (host or _ollama_host()).rstrip("/")
    try:
        resp = httpx.get(f"{base}/api/tags", timeout=timeout)
        resp.raise_for_status()
        models = resp.json().get("models") or []
        return [str(m.get("name") or "").strip() for m in models if m.get("name")]
    except Exception:
        return []


def is_ollama_available(host: str | None = None, timeout: float = 1.0) -> bool:
    return bool(list_ollama_models(host=host, timeout=timeout))


def pick_ollama_model(installed: list[str] | None = None) -> str:
    """Pick configured OLLAMA_MODEL / OLLAMA_VISION_MODEL, else first installed model."""
    for env_key in ("OLLAMA_MODEL", "OLLAMA_VISION_MODEL"):
        val = os.getenv(env_key, "").strip()
        if val:
            if installed is None or val in installed:
                return val
    if installed:
        return installed[0]
    return os.getenv("OLLAMA_MODEL", os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:2b")).strip() or "qwen3.5:2b"


def _speak_sapi_blocking(text: str, stop_flag: threading.Event, voice_ref: dict[str, Any]) -> bool:
    """Speak text via Windows SAPI5 (pywin32 COM) with cooperative interruption."""
    if os.name != "nt" or not text.strip():
        return False
    pythoncom = None
    try:
        import pythoncom as _pythoncom
        import win32com.client

        pythoncom = _pythoncom
        pythoncom.CoInitialize()
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voice_ref["speaker"] = speaker
        # Optional speaking rate (-10..10); follows persisted speaking pace unless env overrides.
        try:
            env_rate = os.getenv("NOVA_OFFLINE_TTS_RATE", "").strip()
            if env_rate:
                raw_rate = int(env_rate)
            else:
                from prompts import SPEAKING_PACE_RULES, get_speaking_pace

                raw_rate = SPEAKING_PACE_RULES.get(get_speaking_pace(), ("", -1))[1]
            rate = max(-5, min(5, raw_rate))
            speaker.Rate = rate
        except (ValueError, ImportError):
            pass
        # SVSFlagsAsync = 1, SVSFPurgeBeforeSpeak = 2
        speaker.Speak(text, 1 | 2)
        while not stop_flag.is_set():
            # WaitUntilDone(ms) returns True when speech finished
            if speaker.WaitUntilDone(100):
                return True
        try:
            speaker.Speak("", 1 | 2)
        except Exception:
            pass
        return False
    except Exception as exc:
        logger.debug("SAPI5 TTS unavailable: %s", exc)
        return False
    finally:
        voice_ref["speaker"] = None
        if pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def transcribe_wav(wav_path: str) -> str:
    """Transcribe a short PCM WAV file locally using faster-whisper, whisper, or Windows Speech."""
    if not wav_path or not os.path.isfile(wav_path):
        return ""

    # 1) Optional faster-whisper if user installed it
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        model_name = os.getenv("NOVA_WHISPER_MODEL", "base").strip() or "base"
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, _ = model.transcribe(wav_path, beam_size=1)
        return " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("faster-whisper failed: %s", exc)

    # 2) Optional openai-whisper if user installed it
    try:
        import whisper  # type: ignore[import-not-found]

        model_name = os.getenv("NOVA_WHISPER_MODEL", "base").strip() or "base"
        model = whisper.load_model(model_name)
        res = model.transcribe(wav_path, fp16=False)
        return str(res.get("text") or "").strip()
    except ImportError:
        pass
    except Exception as exc:
        logger.debug("openai-whisper failed: %s", exc)

    # 3) Zero-dependency Windows System.Speech.Recognition fallback
    if os.name == "nt":
        escaped = wav_path.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
            "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
            f"$r.SetInputToWaveFile('{escaped}'); "
            "$res = $r.Recognize(); "
            "if ($res) { Write-Output $res.Text }"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            if proc.returncode == 0:
                return (proc.stdout or "").strip()
        except Exception as exc:
            logger.debug("Windows System.Speech STT failed: %s", exc)
    return ""


def record_utterance_wav(
    stop_event: threading.Event | None = None,
    sample_rate: int = 16000,
    max_seconds: float = 12.0,
    silence_seconds: float = 0.9,
    energy_threshold: float = 0.015,
) -> str | None:
    """Capture one voice utterance via sounddevice energy VAD into a temporary WAV file."""
    try:
        import numpy as np
        import sounddevice as sd  # type: ignore[import-not-found]
    except Exception:
        return None

    chunk_samples = int(sample_rate * 0.1)
    max_chunks = max(1, int(max_seconds / 0.1))
    silence_chunks_limit = max(1, int(silence_seconds / 0.1))
    frames: list[Any] = []
    started = False
    silent_chunks = 0

    try:
        with sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32") as stream:
            for _ in range(max_chunks * 3):
                if stop_event is not None and stop_event.is_set():
                    return None
                data, _ = stream.read(chunk_samples)
                rms = float(np.sqrt(np.mean(np.square(data))))
                if not started:
                    if rms >= energy_threshold:
                        started = True
                        silent_chunks = 0
                        frames.append(data.copy())
                    continue
                frames.append(data.copy())
                if rms < energy_threshold:
                    silent_chunks += 1
                    if silent_chunks >= silence_chunks_limit:
                        break
                else:
                    silent_chunks = 0
                if len(frames) >= max_chunks:
                    break
    except Exception as exc:
        logger.debug("Offline mic capture unavailable: %s", exc)
        return None

    if not frames:
        return None

    audio = np.concatenate(frames, axis=0)
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
    fd, path = tempfile.mkstemp(prefix="nova_offline_", suffix=".wav")
    os.close(fd)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return path


EmitFn = Callable[[dict[str, Any]], Awaitable[None]]


class OfflineVoiceEngine:
    """Manages local instant-command + Ollama + SAPI5 fallback voice turns."""

    def __init__(self, max_history: int = 8) -> None:
        self._max_history = max(2, max_history)
        self._history: list[dict[str, str]] = []
        self._stop_speech = threading.Event()
        self._voice_ref: dict[str, Any] = {"speaker": None}
        self._speech_thread: threading.Thread | None = None
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._ollama_down_until: float = 0.0
        self._last_ollama_notice_at: float = 0.0

    def enqueue_text(self, text: str) -> None:
        clean = (text or "").strip()
        if clean:
            self._queue.put_nowait(clean)

    def stop_speaking(self) -> None:
        self._stop_speech.set()
        speaker = self._voice_ref.get("speaker")
        if speaker is not None:
            try:
                speaker.Speak("", 1 | 2)
            except Exception:
                pass

    def speak_async(self, text: str) -> None:
        clean = sanitize_spoken_reply(text)
        if not clean:
            return
        self.stop_speaking()
        self._stop_speech = threading.Event()
        stop_flag = self._stop_speech
        self._speech_thread = threading.Thread(
            target=_speak_sapi_blocking,
            args=(clean, stop_flag, self._voice_ref),
            daemon=True,
            name="nova-offline-tts",
        )
        self._speech_thread.start()

    def _build_system_prompt(self) -> str:
        name = os.getenv("NOVA_NAME", "Nova").strip() or "Nova"
        creator = os.getenv("NOVA_CREATOR", "Sachin").strip() or "Sachin"
        owner = os.getenv("NOVA_OWNER", creator).strip() or creator
        lan = os.getenv("LAN", "Hindi").strip() or "Hindi"
        return build_text_chat_instruction(
            assistant_name=name,
            creator_name=creator,
            owner_name=owner,
            style_note="You are running in Offline Voice Fallback mode. Keep replies very brief (1-2 spoken sentences).",
            user_note="",
            lang_note=f"Reply naturally in {lan}.",
        )

    async def process_utterance(
        self,
        text: str,
        *,
        speak: bool = True,
        emit: EmitFn | None = None,
    ) -> dict[str, Any]:
        clean = (text or "").strip()
        if not clean:
            return {"text": "", "source": "empty", "model": "", "spoken": False}

        if emit:
            await emit({"type": "transcript", "item": {"who": "user", "text": clean}})
            await emit({"type": "agent_state", "state": "thinking"})

        # 1) Zero-LLM instant commands work even when Ollama is offline
        try:
            handled, reply = await instant_router.execute_instant(clean)
        except Exception:
            handled, reply = False, ""
        if handled:
            final_reply = sanitize_spoken_reply(reply) or "Done."
            source = "instant"
            model_used = "instant_router"
        else:
            # 2) Local Ollama chat fallback
            now = time.monotonic()
            if now < self._ollama_down_until:
                installed = []
            else:
                installed = await asyncio.to_thread(list_ollama_models)
            if not installed:
                # Skip _call_ollama when Ollama is unreachable to avoid repeated connect timeouts.
                self._ollama_down_until = max(self._ollama_down_until, now + 30.0)
                final_reply = (
                    "I'm offline and local Ollama isn't responding right now. "
                    "Simple commands like scroll, tabs, volume, or open app still work."
                )
                source = "fallback"
                model_used = "offline-basic"
                if speak and (now - self._last_ollama_notice_at) < 120.0:
                    speak = False
                elif speak:
                    self._last_ollama_notice_at = now
            else:
                msgs: list[dict[str, Any]] = [
                    {"role": "system", "content": self._build_system_prompt()},
                    *self._history[-self._max_history :],
                    {"role": "user", "content": clean},
                ]
                model_name = pick_ollama_model(installed)
                prev_env = os.environ.get("OLLAMA_MODEL")
                try:
                    if model_name:
                        os.environ["OLLAMA_MODEL"] = model_name
                    raw_reply = await asyncio.to_thread(
                        _call_ollama, msgs, max_tokens=220, timeout=30.0
                    )
                    final_reply = sanitize_spoken_reply(raw_reply)
                    if not final_reply:
                        raise RuntimeError("Empty Ollama reply")
                    self._ollama_down_until = 0.0
                    source = "ollama"
                    model_used = f"ollama/{model_name}"
                    self._history.append({"role": "user", "content": clean})
                    self._history.append({"role": "assistant", "content": final_reply})
                    self._history = self._history[-(self._max_history * 2) :]
                except Exception as exc:
                    logger.debug("Offline Ollama reply failed: %s", exc)
                    self._ollama_down_until = now + 30.0
                    final_reply = (
                        "I'm offline and local Ollama isn't responding right now. "
                        "Simple commands like scroll, tabs, volume, or open app still work."
                    )
                    source = "fallback"
                    model_used = "offline-basic"
                    if speak and (now - self._last_ollama_notice_at) < 120.0:
                        speak = False
                    elif speak:
                        self._last_ollama_notice_at = now
                finally:
                    if prev_env is None:
                        os.environ.pop("OLLAMA_MODEL", None)
                    else:
                        os.environ["OLLAMA_MODEL"] = prev_env

        if emit:
            await emit({"type": "transcript", "item": {"who": "ultron", "text": final_reply}})
            await emit({"type": "agent_state", "state": "speaking" if speak else "idle"})
        if speak:
            self.speak_async(final_reply)
        if emit:
            await emit({"type": "agent_state", "state": "idle"})

        return {
            "text": final_reply,
            "source": source,
            "model": model_used,
            "spoken": bool(speak),
        }

    async def run_loop(
        self,
        emit: EmitFn,
        stop_event: asyncio.Event,
        *,
        reason: str = "Cloud voice unavailable",
        enable_mic: bool = True,
        probe_cloud_cb: Callable[[], bool] | None = None,
        probe_interval_s: float = 60.0,
    ) -> str:
        """Run offline voice loop until stop_event or cloud recovery probe succeeds.

        Returns 'recovered' if probe_cloud_cb returned True, else 'stopped'.
        """
        installed = await asyncio.to_thread(list_ollama_models)
        model_label = f"ollama/{pick_ollama_model(installed)}" if installed else "offline-basic"
        await emit(
            {
                "type": "agent_runtime",
                "livekitConnected": False,
                "aiConnected": bool(installed),
                "offlineFallback": True,
                "voice": "SAPI5-Offline",
                "model": model_label,
            }
        )
        notice = (
            f"Offline voice fallback active ({reason}). "
            + (
                f"Using local {model_label} + instant commands."
                if installed
                else "Ollama not detected — instant desktop commands are still active."
            )
        )
        await emit({"type": "transcript", "item": {"who": "system", "text": notice}})
        await emit({"type": "agent_state", "state": "listening"})

        mic_stop = threading.Event()
        last_probe = time.monotonic()

        try:
            while not stop_event.is_set():
                if (
                    probe_cloud_cb is not None
                    and time.monotonic() - last_probe >= probe_interval_s
                ):
                    last_probe = time.monotonic()
                    try:
                        if await asyncio.to_thread(probe_cloud_cb):
                            await emit(
                                {
                                    "type": "transcript",
                                    "item": {
                                        "who": "system",
                                        "text": "Cloud voice connection restored — reconnecting to Gemini Live.",
                                    },
                                }
                            )
                            return "recovered"
                    except Exception:
                        pass

                # Prefer queued text commands first (instant response)
                try:
                    queued_text = self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    queued_text = ""

                if queued_text:
                    await self.process_utterance(queued_text, speak=True, emit=emit)
                    await emit({"type": "agent_state", "state": "listening"})
                    continue

                if enable_mic:
                    wav_path = await asyncio.to_thread(
                        record_utterance_wav,
                        mic_stop,
                        16000,
                        8.0,
                        0.85,
                    )
                    if wav_path:
                        try:
                            spoken_text = await asyncio.to_thread(transcribe_wav, wav_path)
                        finally:
                            try:
                                os.remove(wav_path)
                            except OSError:
                                pass
                        if spoken_text:
                            await self.process_utterance(spoken_text, speak=True, emit=emit)
                            await emit({"type": "agent_state", "state": "listening"})
                            continue
                await asyncio.sleep(0.25)
        finally:
            mic_stop.set()
            self.stop_speaking()
        return "stopped"


# Singleton helper for token_server / agent reuse
offline_voice_engine = OfflineVoiceEngine()
