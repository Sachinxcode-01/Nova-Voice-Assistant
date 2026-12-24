"""Ultra-short, varied local thinking & action fillers for slow Nova tools.

Eliminates dead air before local RAG search, Google Maps lookups, or shopping
requests — 100% local (zero cloud latency):
1. Plays a matching `.wav` clip from `assets/fillers/<category>/` via `winsound`
   if present.
2. Otherwise speaks a brief phrase asynchronously via Windows SAPI5 (same COM
   pattern as `Tools/offline_voice.py`) with cooperative cancellation so
   `stop_thinking_filler()` cuts it off immediately when Gemini Live speaks.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("nova.thinking_filler")

_ROOT = Path(__file__).resolve().parent.parent
_ASSETS_FILLERS_DIR = _ROOT / "assets" / "fillers"

FILLER_PHRASES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "en": {
        "rag": ("Hmm, let me check your files...", "Searching your docs...", "One sec, checking..."),
        "maps": ("Checking the route...", "Pulling up the map...", "One sec, looking that up..."),
        "ecommerce": ("Checking prices...", "Looking that up...", "One sec, searching..."),
        "general": ("Hmm, let me check...", "Pulling that up now...", "One sec..."),
    },
    "hi": {
        "rag": ("हम्म, फ़ाइलें देख रही हूँ...", "एक सेकंड, चेक कर रही हूँ...", "अभी निकालती हूँ..."),
        "maps": ("रूट देख रही हूँ...", "एक सेकंड, मैप खोलती हूँ...", "अभी चेक करती हूँ..."),
        "ecommerce": ("दाम देख रही हूँ...", "एक सेकंड, ढूँढ रही हूँ...", "अभी चेक करती हूँ..."),
        "general": ("हम्म, देखती हूँ...", "एक सेकंड...", "अभी निकालती हूँ..."),
    },
    "kn": {
        "rag": ("ಹ್ಮ್, ಫೈಲ್ಸ್ ನೋಡ್ತೀನಿ...", "ಒಂದು ಸೆಕೆಂಡ್, ಚೆಕ್ ಮಾಡ್ತೀನಿ...", "ಈಗ ನೋಡ್ತೀನಿ..."),
        "maps": ("ರೂಟ್ ನೋಡ್ತೀನಿ...", "ಒಂದು ಸೆಕೆಂಡ್, ಮ್ಯಾಪ್ ತೋರಿಸ್ತೀನಿ...", "ಈಗ ಚೆಕ್ ಮಾಡ್ತೀನಿ..."),
        "ecommerce": ("ಬೆಲೆ ನೋಡ್ತೀನಿ...", "ಒಂದು ಸೆಕೆಂಡ್, ಹುಡುಕ್ತೀನಿ...", "ಈಗ ಚೆಕ್ ಮಾಡ್ತೀನಿ..."),
        "general": ("ಹ್ಮ್, ನೋಡ್ತೀನಿ...", "ಒಂದು ಸೆಕೆಂಡ್...", "ಈಗ ತರ್ತೀನಿ..."),
    },
}

_LOCK = threading.Lock()
_LAST_AT: float = -1e9
_LAST_PHRASE: str = ""
_IDX: Dict[Tuple[str, str], int] = {}
_STOP_EVENT = threading.Event()
_VOICE_REF: Dict[str, object] = {"speaker": None}


def _env_enabled() -> bool:
    return os.getenv("NOVA_THINKING_FILLER", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _cooldown_s() -> float:
    raw = os.getenv("NOVA_FILLER_COOLDOWN_SEC", "2.5").strip()
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 2.5


def _resolve_lang(lang: Optional[str] = None) -> str:
    raw = (lang or os.getenv("LAN", "Hindi")).strip().lower()
    if "kannada" in raw or raw in ("kn", "kn-in"):
        return "kn"
    if "english" in raw and "hindi" not in raw:
        return "en"
    if "hindi" in raw or "hinglish" in raw or raw in ("hi", "hi-in"):
        return "hi"
    return "en"


def _suppress_for_context() -> bool:
    try:
        from Tools.proactive_presence import proactive_presence

        if proactive_presence._on_call:
            return True
    except Exception:
        pass
    return False


def _is_night_quiet() -> bool:
    try:
        from Tools.night_mode import night_mode

        return night_mode.is_active()
    except Exception:
        return False


def pick_filler_phrase(category: str = "general", lang: Optional[str] = None) -> str:
    """Pick a short rotating phrase without repeating the previous filler back-to-back."""
    lang_key = _resolve_lang(lang)
    cat_key = category if category in FILLER_PHRASES[lang_key] else "general"
    choices = FILLER_PHRASES[lang_key][cat_key]
    global _LAST_PHRASE
    with _LOCK:
        slot = (lang_key, cat_key)
        idx = _IDX.get(slot, 0)
        phrase = choices[idx % len(choices)]
        if phrase == _LAST_PHRASE and len(choices) > 1:
            idx += 1
            phrase = choices[idx % len(choices)]
        _IDX[slot] = idx + 1
        _LAST_PHRASE = phrase
        return phrase


def _find_local_wav(category: str) -> Optional[Path]:
    folder = _ASSETS_FILLERS_DIR / category
    if not folder.is_dir():
        return None
    wavs: List[Path] = sorted(p for p in folder.glob("*.wav") if p.is_file())
    if not wavs:
        return None
    with _LOCK:
        slot = ("wav", category)
        idx = _IDX.get(slot, 0)
        chosen = wavs[idx % len(wavs)]
        _IDX[slot] = idx + 1
        return chosen


def _play_local_wav_or_sapi(phrase: str, category: str, *, quiet: bool) -> None:
    if sys.platform != "win32":
        return
    wav = _find_local_wav(category)
    if wav is not None:
        try:
            import winsound

            if not _STOP_EVENT.is_set():
                winsound.PlaySound(
                    str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC
                )
            return
        except Exception as exc:
            logger.debug("WAV filler skipped: %s", exc)

    if _STOP_EVENT.is_set():
        return
    # Skip robotic Windows SAPI5 voice by default so it never clashes with Gemini's Leda voice.
    if os.getenv("NOVA_ALLOW_SAPI_FILLER", "0").strip().lower() not in ("1", "true", "yes"):
        return
    co_init = False
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        co_init = True
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        speaker.Rate = 1  # Crisp, brief filler
        speaker.Volume = 45 if quiet else 80
        _VOICE_REF["speaker"] = speaker
        if not _STOP_EVENT.is_set():
            speaker.Speak(phrase, 1)  # SVSFlagsAsync
            while not _STOP_EVENT.is_set():
                if speaker.WaitUntilDone(80):
                    break
            if _STOP_EVENT.is_set():
                speaker.Speak("", 2)  # SVSFPurgeBeforeSpeak
    except Exception as exc:
        logger.debug("SAPI5 filler skipped: %s", exc)
    finally:
        _VOICE_REF["speaker"] = None
        if co_init:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass


def stop_thinking_filler() -> None:
    """Stop any active local filler immediately so it never talks over Gemini Live."""
    _STOP_EVENT.set()
    speaker = _VOICE_REF.get("speaker")
    if speaker is not None:
        try:
            speaker.Speak("", 2)
        except Exception:
            pass
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass


def play_thinking_filler(
    category: str = "general",
    *,
    lang: Optional[str] = None,
    force: bool = False,
    now: Optional[float] = None,
    player: Optional[Callable[[str, str], None]] = None,
) -> Optional[str]:
    """Trigger one ultra-short local filler clip/phrase before a slow tool runs.

    Returns the selected phrase if triggered, or None when disabled, on a call,
    or within cooldown.
    """
    if not force and not _env_enabled():
        return None
    if not force and _suppress_for_context():
        return None

    ts = time.monotonic() if now is None else float(now)
    cd = _cooldown_s()
    global _LAST_AT
    with _LOCK:
        if not force and cd > 0.0 and (ts - _LAST_AT) < cd:
            return None
        _LAST_AT = ts

    phrase = pick_filler_phrase(category=category, lang=lang)
    _STOP_EVENT.clear()

    if player is not None:
        player(phrase, category)
        return phrase

    quiet = _is_night_quiet()
    t = threading.Thread(
        target=_play_local_wav_or_sapi,
        args=(phrase, category),
        kwargs={"quiet": quiet},
        name="nova-thinking-filler",
        daemon=True,
    )
    t.start()
    return phrase


def _reset_state_for_tests() -> None:
    global _LAST_AT, _LAST_PHRASE
    with _LOCK:
        _LAST_AT = -1e9
        _LAST_PHRASE = ""
        _IDX.clear()
    _STOP_EVENT.clear()
