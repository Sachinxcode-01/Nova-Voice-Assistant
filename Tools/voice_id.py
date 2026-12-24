"""Owner Voice ID (WeSpeaker ResNet34 ONNX) — Nova sirf owner ki awaaz pe react kare.

Agar model ya voiceprint na ho to safely sabko allow karta hai taaki Nova kabhi
deaf na ho.
"""

from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import threading
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np
from livekit.agents import function_tool

from Tools.nova_store import get_data_dir

logger = logging.getLogger(__name__)

_SR = 16000
_MIN_SPEECH_S = 0.8
_DEFAULT_THRESHOLD = float(os.getenv("NOVA_VOICE_ID_THRESHOLD", "0.38"))
_AUDIO_EXTS = (".webm", ".wav", ".ogg", ".mp3", ".m4a")
_ORT_CACHE: dict[str, Any] = {"path": "", "sess": None}
_ORT_LOCK = threading.Lock()

MODEL_URL = (
    "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM"
    "/resolve/main/voxceleb_resnet34_LM.onnx"
)
MODEL_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
MODEL_SIZE_BYTES = 26530309


def _voice_dir() -> Path:
    d = get_data_dir() / "voiceid"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _model_path() -> Path:
    return _voice_dir() / "voxceleb_resnet34_LM.onnx"


def _print_path() -> Path:
    return _voice_dir() / "owner.npy"


@lru_cache(maxsize=1)
def _mel_bank() -> np.ndarray:
    def mel(f: Any) -> np.ndarray:
        return 1127.0 * np.log(1.0 + np.asarray(f) / 700.0)

    edges = np.linspace(mel(20.0), mel(_SR / 2), 82)
    bins = mel(np.arange(256) * _SR / 512)
    lo, mid, hi = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    up = (bins - lo) / (mid - lo)
    down = (hi - bins) / (hi - mid)
    return np.maximum(0.0, np.minimum(up, down))


def compute_fbank(audio: np.ndarray) -> np.ndarray:
    """Compute (frames, 80) log-mel filterbanks matching Kaldi/WeSpeaker."""
    x = audio.astype(np.float64) * 32768.0
    n = 1 + (len(x) - 400) // 160
    if n <= 0:
        return np.zeros((1, 80), dtype=np.float32)
    frames = x[np.arange(400)[None, :] + 160 * np.arange(n)[:, None]]
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1].copy()
    frames[:, 0] *= 0.03
    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85
    power = np.abs(np.fft.rfft(frames * window, 512)) ** 2
    feats = np.log(np.maximum(power[:, :256] @ _mel_bank().T, 1.19e-7))
    return (feats - feats.mean(axis=0)).astype(np.float32)


def is_model_ready() -> bool:
    return _model_path().is_file() and _model_path().stat().st_size == MODEL_SIZE_BYTES


def is_active() -> bool:
    return _model_path().exists() and _print_path().exists()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def ensure_model(*, download: bool = True, timeout_s: float = 120.0) -> Path:
    """Ensure the WeSpeaker ONNX model exists and matches its pinned SHA-256."""
    dest = _model_path()
    if dest.is_file():
        if _sha256_file(dest) == MODEL_SHA256:
            return dest
        logger.warning("Voice ID model checksum mismatch; removing %s", dest.name)
        dest.unlink(missing_ok=True)

    if not download:
        raise FileNotFoundError("Voice ID ONNX model is not downloaded yet.")

    import httpx

    tmp = dest.with_suffix(".onnx.part")
    digest = hashlib.sha256()
    try:
        with httpx.stream(
            "GET", MODEL_URL, follow_redirects=True, timeout=timeout_s
        ) as resp:
            resp.raise_for_status()
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=262144):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    digest.update(chunk)
        got = digest.hexdigest().lower()
        if got != MODEL_SHA256:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(
                f"Voice ID model SHA-256 mismatch (expected {MODEL_SHA256[:12]}..., got {got[:12]}...)"
            )
        os.replace(tmp, dest)
        return dest
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _resample_1d(audio: np.ndarray, src_sr: int, dst_sr: int = _SR) -> np.ndarray:
    if audio.size == 0 or src_sr == dst_sr:
        return audio.astype(np.float32)
    duration = audio.size / float(src_sr)
    out_len = max(1, int(round(duration * dst_sr)))
    src_x = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    dst_x = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(dst_x, src_x, audio).astype(np.float32)


def _decode_audio_16k(path: Path) -> np.ndarray:
    """Decode webm/wav/ogg/mp3/m4a to mono float32 PCM at 16 kHz."""
    # Prefer PyAV (already bundled with LiveKit) so no external ffmpeg is needed.
    try:
        import av

        chunks: list[np.ndarray] = []
        with av.open(str(path)) as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=_SR)
            for frame in container.decode(audio=0):
                for out_frame in resampler.resample(frame):
                    chunks.append(out_frame.to_ndarray().reshape(-1))
            for out_frame in resampler.resample(None):
                chunks.append(out_frame.to_ndarray().reshape(-1))
        if chunks:
            return np.concatenate(chunks).astype(np.float32)
    except Exception as exc:
        logger.debug("PyAV decode failed for %s: %s", path.name, exc)

    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            pcm = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        elif sw == 1:
            pcm = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sw}")
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        return _resample_1d(pcm, sr, _SR)

    proc = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            str(_SR),
            "-",
        ],
        capture_output=True,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"Could not decode audio sample: {path.name}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def get_ort_session(*, download: bool = False) -> Any | None:
    """Return a cached CPU ONNX InferenceSession for WeSpeaker ResNet34."""
    try:
        mpath = ensure_model(download=download) if download else _model_path()
    except Exception as exc:
        logger.warning("Voice ID model setup failed: %s", exc)
        return None
    if not mpath.is_file() or mpath.stat().st_size != MODEL_SIZE_BYTES:
        return None
    mstr = str(mpath)
    with _ORT_LOCK:
        if _ORT_CACHE["sess"] is not None and _ORT_CACHE["path"] == mstr:
            return _ORT_CACHE["sess"]
        try:
            import onnxruntime as ort

            sess = ort.InferenceSession(mstr, providers=["CPUExecutionProvider"])
            _ORT_CACHE["path"] = mstr
            _ORT_CACHE["sess"] = sess
            return sess
        except Exception as exc:
            logger.warning("ONNX speaker session unavailable: %s", exc)
            return None


def _trim_silence(audio: np.ndarray) -> np.ndarray:
    """Drop low-energy silence frames before CMN so noise does not skew embeddings."""
    n_frames = len(audio) // 320
    if n_frames <= 0:
        return audio
    frames = audio[: n_frames * 320].reshape(-1, 320)
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    ref = float(np.percentile(rms, 95)) if rms.size else 0.0
    if ref <= 0.0:
        return audio
    thresh = max(0.008, 0.15 * ref)
    keep = frames[rms > thresh]
    if keep.size >= int(0.25 * _SR):
        return keep.reshape(-1).astype(np.float32)
    return audio


def _embed_audio(sess: Any, audio: np.ndarray) -> np.ndarray:
    trimmed = _trim_silence(audio)
    emb = sess.run(None, {"feats": compute_fbank(trimmed)[None]})[0][0]
    norm = float(np.linalg.norm(emb))
    if norm <= 0.0:
        raise ValueError("Zero-norm speaker embedding")
    return (emb / norm).astype(np.float32)


def build_owner_voiceprint(
    sample_dir: Path | None = None,
    *,
    download_model: bool = True,
) -> dict[str, Any]:
    """Download/verify the ONNX model and build owner.npy from recorded samples."""
    vp_dir = Path(sample_dir) if sample_dir is not None else (get_data_dir() / "voiceprint")
    if not vp_dir.is_dir():
        return {"ok": False, "active": False, "error": "No voiceprint sample directory found."}

    samples = sorted(
        p for p in vp_dir.iterdir() if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
    )
    if not samples:
        return {"ok": False, "active": False, "error": "No recorded voice samples found."}

    try:
        model_file = ensure_model(download=download_model)
        import onnxruntime as ort

        sess = ort.InferenceSession(str(model_file), providers=["CPUExecutionProvider"])
    except Exception as exc:
        logger.warning("Voice ID model setup failed: %s", exc)
        return {"ok": False, "active": is_active(), "error": str(exc)}

    embeddings: list[np.ndarray] = []
    skipped: list[str] = []
    for sample in samples:
        try:
            audio = _decode_audio_16k(sample)
            if _speech_seconds(audio) < 0.8:
                skipped.append(sample.name)
                continue
            embeddings.append(_embed_audio(sess, audio))
        except Exception as exc:
            logger.warning("Skipping voice sample %s: %s", sample.name, exc)
            skipped.append(sample.name)

    if not embeddings:
        return {
            "ok": False,
            "active": False,
            "usedSamples": 0,
            "error": "Could not extract enough speech from the recorded clips.",
        }

    centroid = np.mean(np.stack(embeddings, axis=0), axis=0).astype(np.float32)
    norm = float(np.linalg.norm(centroid))
    if norm <= 0.0:
        return {"ok": False, "active": False, "error": "Invalid averaged voiceprint."}
    centroid /= norm

    out_path = _print_path()
    tmp_path = out_path.with_suffix(".npy.tmp")
    with open(tmp_path, "wb") as fh:
        np.save(fh, centroid)
    os.replace(tmp_path, out_path)
    return {
        "ok": True,
        "active": True,
        "sampleCount": len(samples),
        "usedSamples": len(embeddings),
        "skipped": skipped,
        "modelPath": str(model_file),
        "printPath": str(out_path),
    }


def _speech_seconds(audio: np.ndarray) -> float:
    frames = audio[: len(audio) // 320 * 320].reshape(-1, 320)
    if not len(frames):
        return 0.0
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    ref = float(np.percentile(rms, 95)) if rms.size else 0.0
    if ref <= 0.0:
        return 0.0
    # Absolute RMS floor prevents quiet hiss passing as speech; 95th percentile resists single claps.
    thresh = max(0.008, 0.15 * ref)
    return float((rms > thresh).sum() * 0.02)


def verify_owner(audio: np.ndarray) -> bool:
    """Return True unless Voice ID is active and clip clearly does not match owner."""
    if not is_active() or _speech_seconds(audio) < _MIN_SPEECH_S:
        return True
    try:
        sess = get_ort_session(download=False)
        if sess is None:
            return True
        emb = _embed_audio(sess, audio)
        owner = np.load(_print_path())
        score = float(emb @ owner)
        matched = score >= _DEFAULT_THRESHOLD
        set_guest_state(not matched)
        return matched
    except Exception as exc:
        logger.warning("Voice ID check skipped: %s", exc)
        return True


@dataclass
class GuestContext:
    """Tracks whether an unenrolled guest speaker is currently talking."""

    is_guest_speaker: bool = False
    guest_name: Optional[str] = None


_GUEST_LOCK = threading.Lock()
guest_context = GuestContext()


def set_guest_state(is_guest: bool, name: Optional[str] = None) -> GuestContext:
    with _GUEST_LOCK:
        guest_context.is_guest_speaker = bool(is_guest)
        if name is not None:
            clean = " ".join(name.split()).strip()[:40]
            guest_context.guest_name = clean or None
        elif not is_guest:
            guest_context.guest_name = None
        return GuestContext(
            is_guest_speaker=guest_context.is_guest_speaker,
            guest_name=guest_context.guest_name,
        )


def register_guest(name: str) -> Optional[str]:
    clean = " ".join((name or "").split()).strip()[:40]
    if not clean:
        return None
    set_guest_state(True, clean)
    return clean


def clear_guest() -> None:
    set_guest_state(False, None)


def is_guest_blocked() -> bool:
    """True only when Voice ID is enrolled/active AND current speaker is a guest."""
    if not is_active():
        return False
    with _GUEST_LOCK:
        return bool(guest_context.is_guest_speaker)


def guest_guard_message(action: str = "private owner data") -> str:
    with _GUEST_LOCK:
        who = guest_context.guest_name or "a guest"
    return (
        f"Privacy Shield: I can't access {action} while talking to {who} — "
        "please let the verified owner ask directly."
    )


def format_guest_social_block() -> str:
    """Prompt framing & privacy shield injected when an enrolled guest speaks."""
    if not is_guest_blocked():
        return ""
    with _GUEST_LOCK:
        gname = guest_context.guest_name or "Unknown Guest"
    return (
        f"[SOCIAL CONTEXT: A guest speaker is talking (Name: {gname}). "
        "Be friendly, witty, and welcoming, but DO NOT disclose private owner data "
        "such as emails, calendar events, reminders, episodic memory notes, or local "
        "files unless the verified owner explicitly asks.]"
    )


@function_tool()
async def register_guest_name(name: str) -> str:
    """Register the name of a friend or guest currently talking with Nova."""
    saved = register_guest(name)
    if not saved:
        return "Please tell me the guest's name."
    return f"Hey {saved}, nice to meet you! Keeping owner-private data protected while we chat."


def forget_voiceprint() -> bool:
    path = _print_path()
    had = path.exists()
    path.unlink(missing_ok=True)
    return had


@function_tool()
async def voice_id_status() -> str:
    """Check whether owner Voice ID verification is enrolled and active."""
    enrolled_dir = get_data_dir() / "voiceprint"
    has_samples = enrolled_dir.exists() and any(enrolled_dir.iterdir())
    if is_active():
        return f"🔐 Voice ID active hai (threshold {_DEFAULT_THRESHOLD:.2f})."
    if has_samples:
        return f"ℹ️ Voice samples saved hain; ONNX model file (`{_model_path()}`) enroll hone pe active hoga."
    return "ℹ️ Voice ID abhi enrolled nahi hai — Settings → Your voice se record kar sakte ho."


@function_tool()
async def forget_my_voice() -> str:
    """Remove the saved Voice ID print so Nova listens to any voice again."""
    if is_guest_blocked():
        return guest_guard_message("deleting the owner's voiceprint")
    from safety_gate import guard_action

    blocked = await guard_action(
        "forget_my_voice",
        "Delete the owner's saved Voice ID print (owner.npy)?",
    )
    if blocked:
        return blocked
    if forget_voiceprint():
        clear_guest()
        return "✅ Done — voiceprint hata diya, ab main sabki awaaz sununga."
    return "ℹ️ Abhi koi saved voiceprint nahi mila."
