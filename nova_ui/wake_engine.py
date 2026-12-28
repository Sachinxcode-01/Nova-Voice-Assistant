#!/usr/bin/env python3
"""
Phase 18 — Lightweight, Offline Intelligent Wake & Clap Activation Engine.

Key guarantees:
  - 100% local processing: never uploads continuous microphone audio.
  - Real-time acoustic clap detector using NumPy DSP (crest factor, attack/decay
    envelope, broadband spectral flatness, high-frequency ratio, adaptive noise
    floor, speaker-playback ducking, and typing/music rejection).
  - Double-clap activation is enabled by default to minimize false triggers.
  - Pluggable offline wake-word detection: uses local OpenWakeWord / ONNX model
    when installed in %LOCALAPPDATA%\\NovaVoiceAssistant\\models, with honest
    status reporting and uninterrupted command extraction ("Hey Nova, open VS Code").
  - Explicit privacy stop: stops and closes the audio capture stream whenever
    wake detection is disabled, privacy-paused, or Nova exits.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 16000
FRAME_SAMPLES = 512  # 32 ms @ 16 kHz
HOP_SECONDS = FRAME_SAMPLES / SAMPLE_RATE

_WAKE_PHRASE_RE = re.compile(
    r"^\s*(?:hey|hi|ok(?:ay)?|yo)?[\s,]*nova[\s,:!\-—]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def extract_wake_command(transcript: str) -> tuple[bool, str]:
    """
    Detect an uninterrupted wake phrase such as "Hey Nova, open VS Code" and
    return ``(matched, trailing_command)``.
    """
    text = (transcript or "").strip()
    if not text:
        return False, ""
    m = _WAKE_PHRASE_RE.match(text)
    if not m:
        return False, ""
    return True, m.group(1).strip()


def _default_data_dir() -> Path:
    return Path(
        os.environ.get("NOVA_DATA_DIR")
        or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "NovaVoiceAssistant")
    )


def _clamp_float(val: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        v = float(val)
        return max(lo, min(hi, v))
    except (TypeError, ValueError):
        return fallback


@dataclass
class WakeConfig:
    enabled: bool = True
    wake_word_enabled: bool = True
    clap_mode: str = "double"  # "off" | "single" | "double"
    wake_sensitivity: float = 0.6  # 0.1..1.0
    clap_sensitivity: float = 0.6  # 0.1..1.0
    microphone_id: str | None = None
    activation_sound: bool = True
    echo_suppression: bool = True
    noise_suppression: bool = True
    privacy_paused: bool = False
    cooldown_s: float = 2.0
    standby_timeout_s: float = 25.0
    double_clap_min_s: float = 0.12
    double_clap_max_s: float = 0.68
    wake_phrase: str = "Hey Nova"

    def normalized(self) -> "WakeConfig":
        mode = str(self.clap_mode or "double").strip().lower()
        if mode not in ("off", "single", "double"):
            mode = "double"
        return WakeConfig(
            enabled=bool(self.enabled),
            wake_word_enabled=bool(self.wake_word_enabled),
            clap_mode=mode,
            wake_sensitivity=_clamp_float(self.wake_sensitivity, 0.1, 1.0, 0.6),
            clap_sensitivity=_clamp_float(self.clap_sensitivity, 0.1, 1.0, 0.6),
            microphone_id=str(self.microphone_id).strip() if self.microphone_id else None,
            activation_sound=bool(self.activation_sound),
            echo_suppression=bool(self.echo_suppression),
            noise_suppression=bool(self.noise_suppression),
            privacy_paused=bool(self.privacy_paused),
            cooldown_s=_clamp_float(self.cooldown_s, 0.5, 15.0, 2.0),
            standby_timeout_s=_clamp_float(self.standby_timeout_s, 5.0, 180.0, 25.0),
            double_clap_min_s=_clamp_float(self.double_clap_min_s, 0.08, 0.35, 0.12),
            double_clap_max_s=_clamp_float(self.double_clap_max_s, 0.35, 1.2, 0.68),
            wake_phrase=str(self.wake_phrase or "Hey Nova").strip()[:40] or "Hey Nova",
        )


@dataclass
class ClapCandidate:
    timestamp: float
    confidence: float
    peak: float
    rms: float
    crest: float
    hf_ratio: float
    flatness: float
    snr_db: float


@dataclass
class AcousticClapDetector:
    """
    Pure-NumPy real-time acoustic clap recognizer.

    Discrimination rules that reject non-clap sounds:
      1. Peak & adaptive SNR gate -> rejects quiet room noise and distant hum.
      2. Crest factor (peak / rms) & sharp transient rise -> rejects sustained
         music, speech, fans, and bass beats.
      3. Broadband energy ratio in 1.2 kHz..6.5 kHz & spectral flatness ->
         rejects low-frequency thuds, desk bumps, tonal beeps, and narrow-band
         mechanical clicks.
      4. Decay check -> rejects sustained sounds that stay loud >160 ms after
         the impulse peak.
      5. Rapid-fire typing suppressor -> ignores impulses repeating faster than
         ``double_clap_min_s`` with keystroke-like low peak/energy.
      6. Speaker-playback ducking gate -> raises threshold dynamically when Nova
         is actively speaking.
    """

    sample_rate: int = SAMPLE_RATE
    mode: str = "double"
    sensitivity: float = 0.6
    cooldown_s: float = 2.0
    double_min_s: float = 0.12
    double_max_s: float = 0.68
    echo_suppression: bool = True

    _noise_rms: float = field(default=0.008, init=False)
    _prev_rms: float = field(default=0.008, init=False)
    _last_impulse_ts: float = field(default=-10.0, init=False)
    _pending_first_clap: ClapCandidate | None = field(default=None, init=False)
    _last_trigger_ts: float = field(default=-10.0, init=False)
    _decay_check: ClapCandidate | None = field(default=None, init=False)
    _decay_frames_seen: int = field(default=0, init=False)
    _recent_impulses: deque[float] = field(default_factory=lambda: deque(maxlen=8), init=False)

    def reset(self) -> None:
        self._pending_first_clap = None
        self._decay_check = None
        self._decay_frames_seen = 0
        self._recent_impulses.clear()
        self._last_impulse_ts = -10.0
        self._last_trigger_ts = -10.0
        self._prev_rms = 0.008
        self._noise_rms = 0.008

    def _thresholds(self, assistant_speaking: bool) -> tuple[float, float, float, float]:
        # Higher sensitivity -> lower peak/SNR/crest thresholds.
        s = _clamp_float(self.sensitivity, 0.1, 1.0, 0.6)
        min_peak = 0.34 - (s * 0.18)  # 0.322 (low sens) .. 0.16 (high sens)
        min_crest = 5.0 - (s * 1.4)  # 4.86 .. 3.6
        min_snr_db = 19.0 - (s * 6.0)  # 18.4 .. 13.0 dB
        min_hf_ratio = 0.34 - (s * 0.08)  # 0.332 .. 0.26
        if assistant_speaking and self.echo_suppression:
            min_peak *= 1.65
            min_crest += 1.2
            min_snr_db += 5.0
        return min_peak, min_crest, min_snr_db, min_hf_ratio

    def _spectral_features(self, samples: np.ndarray) -> tuple[float, float]:
        n = samples.shape[0]
        if n < 64:
            return 0.0, 0.0
        window = np.hanning(n).astype(np.float32)
        mag = np.abs(np.fft.rfft(samples * window)) + 1e-8
        power = mag * mag
        freqs = np.fft.rfftfreq(n, d=1.0 / self.sample_rate)

        total = float(np.sum(power)) + 1e-12
        band_mask = (freqs >= 1200.0) & (freqs <= 6500.0)
        hf_ratio = float(np.sum(power[band_mask])) / total if np.any(band_mask) else 0.0

        # Spectral flatness in speech/clap band (250 Hz..7000 Hz)
        flat_mask = (freqs >= 250.0) & (freqs <= 7000.0)
        sub = power[flat_mask] if np.any(flat_mask) else power
        geo_mean = float(np.exp(np.mean(np.log(sub + 1e-12))))
        arith_mean = float(np.mean(sub)) + 1e-12
        flatness = max(0.0, min(1.0, geo_mean / arith_mean))
        return hf_ratio, flatness

    def _emit_candidate(self, cand: ClapCandidate) -> dict[str, Any] | None:
        if cand.timestamp - self._last_trigger_ts < self.cooldown_s:
            self._pending_first_clap = None
            return None

        if self.mode == "single":
            self._last_trigger_ts = cand.timestamp
            self._pending_first_clap = None
            return {
                "trigger": "single_clap",
                "confidence": round(cand.confidence, 3),
                "snrDb": round(cand.snr_db, 1),
                "peak": round(cand.peak, 3),
                "crest": round(cand.crest, 2),
                "hfRatio": round(cand.hf_ratio, 3),
                "timestamp": cand.timestamp,
            }

        # Double-clap mode (default)
        first = self._pending_first_clap
        if first is not None:
            dt = cand.timestamp - first.timestamp
            if self.double_min_s <= dt <= self.double_max_s:
                self._last_trigger_ts = cand.timestamp
                self._pending_first_clap = None
                conf = min(1.0, (first.confidence + cand.confidence) * 0.5 + 0.08)
                return {
                    "trigger": "double_clap",
                    "confidence": round(conf, 3),
                    "gapMs": round(dt * 1000.0, 1),
                    "snrDb": round(max(first.snr_db, cand.snr_db), 1),
                    "peak": round(max(first.peak, cand.peak), 3),
                    "crest": round(max(first.crest, cand.crest), 2),
                    "hfRatio": round(max(first.hf_ratio, cand.hf_ratio), 3),
                    "timestamp": cand.timestamp,
                }
            if dt > self.double_max_s:
                self._pending_first_clap = cand
                return None
            # dt < double_min_s -> bounce/echo or typing burst; ignore
            return None

        self._pending_first_clap = cand
        return None

    def process_frame(
        self,
        frame: np.ndarray,
        *,
        timestamp: float | None = None,
        assistant_speaking: bool = False,
    ) -> dict[str, Any] | None:
        if self.mode == "off":
            return None
        now = time.monotonic() if timestamp is None else float(timestamp)
        samples = np.asarray(frame, dtype=np.float32).reshape(-1)
        if samples.size == 0:
            return None
        # Remove DC offset
        samples = samples - float(np.mean(samples))

        rms = float(np.sqrt(np.mean(samples * samples))) + 1e-7
        peak = float(np.max(np.abs(samples)))
        crest = peak / rms
        noise_floor = max(0.004, self._noise_rms)
        snr_db = 20.0 * float(np.log10(max(peak, 1e-6) / noise_floor))

        # Expire stale pending first clap
        if self._pending_first_clap is not None and (now - self._pending_first_clap.timestamp) > self.double_max_s:
            self._pending_first_clap = None

        # Verify decay of a pending impulse candidate (rejects music/sustained noise)
        event: dict[str, Any] | None = None
        if self._decay_check is not None:
            self._decay_frames_seen += 1
            if rms > self._decay_check.rms * 1.15 and self._decay_frames_seen <= 4:
                # Energy stayed high or grew -> sustained sound, not a sharp clap!
                self._decay_check = None
                self._decay_frames_seen = 0
            elif self._decay_frames_seen >= 2:
                # Energy decayed properly within ~64ms -> confirmed crisp clap impulse
                confirmed = self._decay_check
                self._decay_check = None
                self._decay_frames_seen = 0
                event = self._emit_candidate(confirmed)

        min_peak, min_crest, min_snr_db, min_hf_ratio = self._thresholds(assistant_speaking)

        # Sharp transient rise relative to preceding frame RMS
        rise_ratio = peak / max(self._prev_rms, noise_floor, 0.005)
        is_impulse = (
            peak >= min_peak
            and crest >= min_crest
            and snr_db >= min_snr_db
            and rise_ratio >= 5.0
            and (now - self._last_impulse_ts) >= 0.085
        )

        if is_impulse:
            hf_ratio, flatness = self._spectral_features(samples)
            # Claps are broadband mid-high transients; pure tones/typing/thuds fail here.
            is_clap_spectrum = hf_ratio >= min_hf_ratio and flatness >= 0.08
            # Rapid typing guard: >= 4 impulses inside 0.75s with low-moderate peak
            self._recent_impulses.append(now)
            burst_count = sum(1 for t in self._recent_impulses if now - t <= 0.75)
            is_typing_burst = burst_count >= 4 and peak < 0.55

            if is_clap_spectrum and not is_typing_burst:
                self._last_impulse_ts = now
                score = (
                    min(1.0, (peak - min_peak) / 0.45 + 0.35) * 0.35
                    + min(1.0, (crest - min_crest) / 6.0 + 0.35) * 0.25
                    + min(1.0, hf_ratio / 0.7) * 0.25
                    + min(1.0, flatness / 0.45) * 0.15
                )
                cand = ClapCandidate(
                    timestamp=now,
                    confidence=max(0.05, min(1.0, score)),
                    peak=peak,
                    rms=rms,
                    crest=crest,
                    hf_ratio=hf_ratio,
                    flatness=flatness,
                    snr_db=snr_db,
                )
                # Confirm decay across the next ~64ms so sustained audio doesn't trigger.
                self._decay_check = cand
                self._decay_frames_seen = 0

        # Slow adaptive noise-floor tracking (ignore loud impulses so floor stays clean)
        if peak < max(min_peak * 0.85, noise_floor * 4.0):
            alpha = 0.03 if rms > self._noise_rms else 0.08
            self._noise_rms = (1.0 - alpha) * self._noise_rms + alpha * rms
        self._prev_rms = 0.6 * self._prev_rms + 0.4 * rms

        return event


class OfflineWakeWordDetector:
    """
    Lightweight offline wake-word detector ("Hey Nova").

    Uses local OpenWakeWord/ONNX models if present in
    ``%LOCALAPPDATA%\\NovaVoiceAssistant\\models``. When no custom neural wake
    model is bundled, reports ``backend="standby-dsp"`` honestly and falls back
    to local transcript/command wake matching without uploading raw audio.
    """

    def __init__(self, models_dir: Path | None = None, sensitivity: float = 0.6) -> None:
        self.models_dir = models_dir or (_default_data_dir() / "models")
        self.sensitivity = sensitivity
        self.backend = "unavailable"
        self.model_path: str | None = None
        self._oww_model = None
        self._init_backend()

    def _init_backend(self) -> None:
        # 1) Prefer custom hey_nova.onnx with openwakeword if installed & present
        custom_candidates = [
            self.models_dir / "hey_nova.onnx",
            self.models_dir / "nova.onnx",
        ]
        found_onnx = next((p for p in custom_candidates if p.is_file()), None)
        if found_onnx is not None:
            try:
                from openwakeword.model import Model as OWWModel  # type: ignore

                self._oww_model = OWWModel(wakeword_models=[str(found_onnx)], inference_framework="onnx")
                self.backend = "openwakeword-onnx"
                self.model_path = str(found_onnx)
                return
            except Exception:
                self._oww_model = None
        self.backend = "dsp+transcript-local"
        self.model_path = None

    def process_pcm(self, pcm_float: np.ndarray, *, threshold: float | None = None) -> dict[str, Any] | None:
        if self._oww_model is None:
            return None
        try:
            pcm_i16 = np.clip(pcm_float * 32767.0, -32768, 32767).astype(np.int16)
            preds = self._oww_model.predict(pcm_i16)
            cutoff = max(0.25, min(0.9, 0.85 - (self.sensitivity if threshold is None else threshold) * 0.5))
            for name, score in (preds or {}).items():
                val = float(score)
                if val >= cutoff:
                    return {
                        "trigger": "wake_word",
                        "model": str(name),
                        "confidence": round(val, 3),
                        "command": "",
                    }
        except Exception:
            return None
        return None


_MIC_CACHE: dict[str, Any] = {"at": 0.0, "devices": []}
_MIC_CACHE_TTL_S = 15.0


def list_input_microphones(*, force: bool = False) -> list[dict[str, Any]]:
    """Return available physical input microphones without opening streams (cached 15s)."""
    now = time.monotonic()
    if not force and _MIC_CACHE["devices"] and (now - _MIC_CACHE["at"]) < _MIC_CACHE_TTL_S:
        return list(_MIC_CACHE["devices"])
    devices: list[dict[str, Any]] = []
    try:
        import sounddevice as sd

        default_in = None
        try:
            default_in = sd.default.device[0]
        except Exception:
            pass
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels") or 0) > 0:
                name = str(dev.get("name") or f"Microphone {idx}")
                devices.append(
                    {
                        "id": str(idx),
                        "name": name,
                        "channels": int(dev.get("max_input_channels") or 1),
                        "sampleRate": int(dev.get("default_samplerate") or SAMPLE_RATE),
                        "isDefault": idx == default_in,
                    }
                )
    except Exception:
        pass
    _MIC_CACHE["at"] = now
    _MIC_CACHE["devices"] = devices
    return list(devices)


def play_activation_chime(data_dir: Path | None = None) -> bool:
    """Play a gentle local activation chime asynchronously on Windows."""
    candidates = [
        Path(__file__).resolve().parent.parent / "assets" / "sounds" / "cues" / "listen_start.wav",
        Path(__file__).resolve().parent.parent / "assets" / "sounds" / "chime.wav",
    ]
    wav = next((p for p in candidates if p.is_file()), None)
    if wav is None or os.name != "nt":
        return False
    try:
        import winsound

        winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return True
    except Exception:
        return False


class WakeActivationEngine:
    """
    Coordinated offline wake-word & clap activation service.

    Manages:
      - Audio capture lifecycle (strictly stopped when disabled/paused/quit)
      - Intelligent microphone handoff between standby wake and active voice
      - Cooldowns, speaker-playback suppression, and history persistence
      - Thread-safe callback emission to token_server WebSocket hub
    """

    def __init__(
        self,
        *,
        on_wake: Callable[[dict[str, Any]], None] | None = None,
        data_dir: Path | None = None,
        history_limit: int = 100,
    ) -> None:
        self._lock = threading.Lock()
        self._on_wake = on_wake
        self._data_dir = data_dir
        self._history: deque[dict[str, Any]] = deque(maxlen=history_limit)
        self._config = self._load_config()
        self._load_history()

        self._clap = AcousticClapDetector(
            mode=self._config.clap_mode,
            sensitivity=self._config.clap_sensitivity,
            cooldown_s=self._config.cooldown_s,
            double_min_s=self._config.double_clap_min_s,
            double_max_s=self._config.double_clap_max_s,
            echo_suppression=self._config.echo_suppression,
        )
        self._wake_word = OfflineWakeWordDetector(
            models_dir=self._base_dir() / "models",
            sensitivity=self._config.wake_sensitivity,
        )

        self._stream = None
        self._capturing = False
        self._handoff_mode = "standby"  # "standby" | "active"
        self._assistant_speaking = False
        self._last_wake_ts = 0.0
        self._last_error: str | None = None
        self._stopped = False

    def _base_dir(self) -> Path:
        return self._data_dir if self._data_dir is not None else _default_data_dir()

    def _config_path(self) -> Path:
        return self._base_dir() / "wake_config.json"

    def _history_path(self) -> Path:
        return self._base_dir() / "wake_history.json"

    def _load_config(self) -> WakeConfig:
        p = self._config_path()
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    valid = {k: v for k, v in raw.items() if k in WakeConfig.__dataclass_fields__}
                    return WakeConfig(**valid).normalized()
            except Exception:
                pass
        return WakeConfig()

    def _atomic_write_json(self, p: Path, payload: Any) -> None:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, p)
        except Exception:
            pass

    def _save_config(self) -> None:
        self._atomic_write_json(self._config_path(), asdict(self._config))

    def _load_history(self) -> None:
        p = self._history_path()
        if p.is_file():
            try:
                items = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(items, list):
                    for item in items[-self._history.maxlen :]:
                        if isinstance(item, dict):
                            self._history.append(item)
            except Exception:
                pass

    def _save_history(self) -> None:
        self._atomic_write_json(self._history_path(), list(self._history))

    def _should_capture_locked(self) -> bool:
        return (
            not self._stopped
            and self._config.enabled
            and not self._config.privacy_paused
            and self._handoff_mode == "standby"
            and (self._config.clap_mode != "off" or self._config.wake_word_enabled)
        )

    def _sync_stream_locked(self) -> None:
        want = self._should_capture_locked()
        if want and not self._capturing:
            self._open_stream_locked()
        elif not want and self._capturing:
            self._close_stream_async_safe()

    def _close_stream_async_safe(self) -> None:
        # Detach stream handle under lock; stop/close outside lock to prevent PortAudio AB-BA deadlock.
        stream = self._stream
        self._stream = None
        self._capturing = False
        self._clap.reset()
        if stream is not None:
            def _closer():
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass

            threading.Thread(target=_closer, daemon=True).start()

    def _open_stream_locked(self) -> None:
        self._last_error = None
        try:
            import sounddevice as sd

            dev_idx: int | None = None
            if self._config.microphone_id is not None and str(self._config.microphone_id).isdigit():
                dev_idx = int(self._config.microphone_id)

            def _cb(indata, _frames, _time_info, status):
                if status:
                    return
                try:
                    mono = np.asarray(indata[:, 0], dtype=np.float32)
                    self.feed_audio_frame(mono)
                except Exception:
                    pass

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=FRAME_SAMPLES,
                device=dev_idx,
                callback=_cb,
            )
            self._stream.start()
            self._capturing = True
        except Exception as exc:
            self._stream = None
            self._capturing = False
            self._last_error = str(exc)

    def _close_stream_locked(self) -> None:
        self._close_stream_async_safe()

    def start(self) -> None:
        with self._lock:
            self._stopped = False
            self._sync_stream_locked()

    def stop(self) -> None:
        """Stop microphone capture completely (called on explicit quit)."""
        with self._lock:
            self._stopped = True
            self._close_stream_locked()

    def set_handoff(self, mode: str, *, assistant_speaking: bool | None = None) -> dict[str, Any]:
        norm = "active" if str(mode or "").strip().lower() == "active" else "standby"
        with self._lock:
            self._handoff_mode = norm
            if assistant_speaking is not None:
                self._assistant_speaking = bool(assistant_speaking)
            self._sync_stream_locked()
            return self.state_locked()

    def set_assistant_speaking(self, speaking: bool) -> None:
        with self._lock:
            self._assistant_speaking = bool(speaking)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            current = asdict(self._config)
            for k, v in (patch or {}).items():
                if k in current:
                    current[k] = v
            prev_mic = self._config.microphone_id
            self._config = WakeConfig(**current).normalized()
            self._clap.mode = self._config.clap_mode
            self._clap.sensitivity = self._config.clap_sensitivity
            self._clap.cooldown_s = self._config.cooldown_s
            self._clap.double_min_s = self._config.double_clap_min_s
            self._clap.double_max_s = self._config.double_clap_max_s
            self._clap.echo_suppression = self._config.echo_suppression
            self._wake_word.sensitivity = self._config.wake_sensitivity
            self._save_config()

            if prev_mic != self._config.microphone_id and self._capturing:
                self._close_stream_locked()
            self._sync_stream_locked()
            return self.state_locked()

    def _record_and_emit(self, event: dict[str, Any], *, play_sound: bool = True) -> dict[str, Any]:
        now_wall = int(time.time() * 1000)
        entry = {
            "id": f"wake-{now_wall}-{len(self._history)}",
            "ts": now_wall,
            "trigger": str(event.get("trigger") or "wake_word"),
            "confidence": float(event.get("confidence") or 1.0),
            "command": str(event.get("command") or ""),
            "gapMs": event.get("gapMs"),
            "snrDb": event.get("snrDb"),
            "source": "offline-local",
        }
        with self._lock:
            self._history.append(entry)
            hist_snapshot = list(self._history)
            self._last_wake_ts = time.monotonic()
            want_sound = play_sound and self._config.activation_sound
            cb = self._on_wake

        def _post_emit():
            self._atomic_write_json(self._history_path(), hist_snapshot)
            if want_sound:
                play_activation_chime(self._base_dir())
            if cb is not None:
                try:
                    cb(entry)
                except Exception:
                    pass

        threading.Thread(target=_post_emit, daemon=True).start()
        return entry

    def feed_audio_frame(self, frame: np.ndarray, *, timestamp: float | None = None) -> dict[str, Any] | None:
        """Process a single 16 kHz mono float32 frame offline."""
        with self._lock:
            if self._stopped or not self._config.enabled or self._config.privacy_paused:
                return None
            if self._handoff_mode != "standby":
                return None
            now = time.monotonic() if timestamp is None else float(timestamp)
            if now - self._last_wake_ts < self._config.cooldown_s:
                return None
            speaking = self._assistant_speaking
            clap_mode = self._config.clap_mode
            want_ww = self._config.wake_word_enabled

        if clap_mode != "off":
            clap_ev = self._clap.process_frame(frame, timestamp=now, assistant_speaking=speaking)
            if clap_ev is not None:
                return self._record_and_emit(clap_ev)

        if want_ww and not speaking:
            ww_ev = self._wake_word.process_pcm(frame)
            if ww_ev is not None:
                return self._record_and_emit(ww_ev)
        return None

    def process_local_transcript(self, text: str) -> dict[str, Any] | None:
        """Check a local transcript for an uninterrupted 'Hey Nova, ...' command."""
        with self._lock:
            if not self._config.enabled or self._config.privacy_paused or not self._config.wake_word_enabled:
                return None
        matched, command = extract_wake_command(text)
        if not matched:
            return None
        return self._record_and_emit(
            {"trigger": "wake_word", "confidence": 0.95, "command": command}
        )

    def trigger_test(self, trigger: str = "double_clap", command: str = "") -> dict[str, Any]:
        return self._record_and_emit(
            {"trigger": trigger, "confidence": 1.0, "command": command}
        )

    def get_history(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            lim = max(1, min(int(limit or 50), self._history.maxlen or 100))
            return list(reversed(list(self._history)))[:lim]

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()
            self._save_history()

    def state_locked(self, *, include_mics: bool = True) -> dict[str, Any]:
        return {
            "enabled": self._config.enabled,
            "capturing": self._capturing,
            "privacyPaused": self._config.privacy_paused,
            "handoffMode": self._handoff_mode,
            "assistantSpeaking": self._assistant_speaking,
            "wakeBackend": self._wake_word.backend,
            "wakeModelPath": self._wake_word.model_path,
            "offlineOnly": True,
            "lastError": self._last_error,
            "config": asdict(self._config),
            "microphones": list_input_microphones() if include_mics else [],
            "historyCount": len(self._history),
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            snap = self.state_locked(include_mics=False)
        snap["microphones"] = list_input_microphones()
        return snap
