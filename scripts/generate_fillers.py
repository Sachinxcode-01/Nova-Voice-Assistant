#!/usr/bin/env python3
"""One-time Leda-voice micro-filler `.wav` generator for Nova.

Uses `GOOGLE_API_KEY` (from `.env` or environment) and the `google-genai` SDK
to generate 11 short, casual filler clips saved to `assets/fillers/<category>/`
at 24000 Hz, 16-bit mono PCM WAV so they seamlessly match Nova's live Gemini
`Leda` voice.

Usage:
    .venv\\Scripts\\python.exe scripts/generate_fillers.py
    .venv\\Scripts\\python.exe scripts/generate_fillers.py --force
"""

from __future__ import annotations

import argparse
import io
import os
import re
import sys
import time
import wave
from pathlib import Path
from typing import Dict, Tuple

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = ROOT / "assets" / "fillers"

VOICE_NAME = "Leda"
SAMPLE_RATE = 24000
STYLE_INSTRUCTION = (
    "Speak naturally, briefly, and casually like a helpful Indian-English friend—no extra words."
)

FILLERS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "vision": (
        ("let_me_look.wav", "Hmm, let me take a quick look."),
        ("checking_screen.wav", "Checking your screen now."),
        ("one_sec_looking.wav", "One sec, looking at that."),
    ),
    "search": (
        ("hmm_let_me_check.wav", "Hmm, let me check that for you."),
        ("pulling_that_up.wav", "Pulling that up now."),
        ("give_me_a_sec.wav", "Give me just a second."),
    ),
    "code": (
        ("looking_at_code.wav", "Let me trace through that."),
        ("checking_that_now.wav", "Checking that right now."),
    ),
    "general": (
        ("hmm.wav", "Hmm, one moment."),
        ("on_it.wav", "On it."),
        ("just_a_moment.wav", "Just a second."),
    ),
}

# Candidate Gemini TTS models (tried in order if a model ID is unavailable).
TTS_MODELS = (
    os.getenv("NOVA_TTS_MODEL", "").strip(),
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-pro-preview-tts",
)


def _write_pcm_wav(path: Path, raw_bytes: bytes, mime_type: str = "") -> None:
    """Save WAV bytes directly if already RIFF/WAVE, else wrap raw 16-bit mono PCM."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        path.write_bytes(raw_bytes)
        return
    sr = SAMPLE_RATE
    if "rate=" in mime_type.lower():
        try:
            rate_str = mime_type.lower().split("rate=", 1)[1].split(";", 1)[0].strip()
            sr = int(rate_str)
        except ValueError:
            sr = SAMPLE_RATE
    # Ensure even byte count for 16-bit PCM.
    if len(raw_bytes) % 2 == 1:
        raw_bytes = raw_bytes[:-1]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(raw_bytes)
    path.write_bytes(buf.getvalue())


def _synthesize_one(client: object, models: list[str], phrase: str) -> tuple[bytes, str, str]:
    from google.genai import types

    prompt = f"{STYLE_INSTRUCTION} Say exactly: {phrase}"
    last_err: Exception | None = None
    for model_name in models:
        try:
            resp = client.models.generate_content(  # type: ignore[attr-defined]
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=VOICE_NAME
                            )
                        )
                    ),
                ),
            )
            candidates = getattr(resp, "candidates", None) or []
            for cand in candidates:
                content = getattr(cand, "content", None)
                parts = getattr(content, "parts", None) or []
                for part in parts:
                    inline = getattr(part, "inline_data", None)
                    data = getattr(inline, "data", None) if inline else None
                    if data:
                        mime = str(getattr(inline, "mime_type", "") or "")
                        return bytes(data), mime, model_name
            last_err = RuntimeError(f"Empty audio response from {model_name}")
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            low = msg.lower()
            if "429" in low or "resource_exhausted" in low:
                m = re.search(r"retry\s+in\s+([\d.]+)s", low)
                wait_s = min(65.0, float(m.group(1)) + 2.0) if m else 25.0
                print(f"[WAIT] Rate limit on {model_name}; retrying in {wait_s:.0f}s...")
                time.sleep(wait_s)
                # Retry same model once after backoff before moving on.
                resp = client.models.generate_content(  # type: ignore[attr-defined]
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=VOICE_NAME
                                )
                            )
                        ),
                    ),
                )
                candidates = getattr(resp, "candidates", None) or []
                for cand in candidates:
                    content = getattr(cand, "content", None)
                    parts = getattr(content, "parts", None) or []
                    for part in parts:
                        inline = getattr(part, "inline_data", None)
                        data = getattr(inline, "data", None) if inline else None
                        if data:
                            mime = str(getattr(inline, "mime_type", "") or "")
                            return bytes(data), mime, model_name
            if any(tok in low for tok in ("404", "not_found", "not found", "not supported")):
                continue
            raise
    raise RuntimeError(f"TTS generation failed: {last_err or 'no model succeeded'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Nova Leda micro-filler WAV clips.")
    parser.add_argument("--force", action="store_true", help="Regenerate existing WAV files.")
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env")
    if os.getenv("GOOGLE_API_KEY", "").strip() and os.getenv("GEMINI_API_KEY", "").strip():
        os.environ.pop("GEMINI_API_KEY", None)
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GOOGLE_API_KEY not found in .env or environment.", file=sys.stderr)
        return 1

    from google import genai

    client = genai.Client(api_key=api_key)
    models = [m for m in TTS_MODELS if m]

    total = sum(len(items) for items in FILLERS.values())
    generated = 0
    skipped = 0
    failed = 0

    for category, items in FILLERS.items():
        for filename, phrase in items:
            out_path = OUT_ROOT / category / filename
            if out_path.exists() and not args.force:
                print(f"[SKIP] {category}/{filename} (already exists)")
                skipped += 1
                continue
            try:
                audio_bytes, mime, used_model = _synthesize_one(client, models, phrase)
                _write_pcm_wav(out_path, audio_bytes, mime_type=mime)
                kb = max(1, out_path.stat().st_size // 1024)
                print(f"[OK]   {category}/{filename} ({kb} KB, model={used_model}, voice={VOICE_NAME})")
                generated += 1
            except Exception as exc:
                print(f"[FAIL] {category}/{filename}: {exc}", file=sys.stderr)
                failed += 1

    present = sum(1 for c, items in FILLERS.items() for fn, _ in items if (OUT_ROOT / c / fn).exists())
    print(
        f"\nDone: {present}/{total} clips present "
        f"(generated={generated}, skipped={skipped}, failed={failed})."
    )
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
