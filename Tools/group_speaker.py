"""Group speaker identification using `friends_voices/` voiceprints + conversation clues.

Features:
- Fixed Boss/Owner name (persisted in `nova.db`, only changeable explicitly with confirmation).
- Dedicated `friends_voices/<FriendName>/` folder holding `.wav`/`.mp3`/`.m4a`/`.ogg`/`.webm`
  samples plus optional `profile.json` (`aliases`, `style`, `language`, `topics`, `is_boss`).
- Reuses `Tools/voice_id.py` WeSpeaker ResNet34 ONNX embeddings when available, and gracefully
  works with conversation/self-introduction/style clues even when no ONNX model is installed.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from livekit.agents import function_tool

from Tools.nova_store import kv_get, kv_set, log_action
from Tools.voice_id import (
    _SR,
    _AUDIO_EXTS,
    _decode_audio_16k,
    _embed_audio,
    _print_path as _owner_print_path,
    _speech_seconds,
    clear_guest,
    get_ort_session as _shared_get_ort_session,
    guest_guard_message,
    is_active as is_owner_voice_active,
    is_guest_blocked,
    set_guest_state,
)

logger = logging.getLogger("nova.group_speaker")

_BOSS_KV_KEY = "boss_name_v1"
_FRIENDS_META_KV_KEY = "friends_meta_v1"
_DEFAULT_VOICE_THRESHOLD = float(os.getenv("NOVA_GROUP_VOICE_THRESHOLD", "0.38"))
_DEFAULT_VOICE_MARGIN = float(os.getenv("NOVA_GROUP_VOICE_MARGIN", "0.06"))

_INTRO_PATTERNS: tuple[re.Pattern[str], ...] = (
    # English: "i am arun", "this is ramzan", "my name is rishi", "it's arun here"
    re.compile(
        r"\b(?:i\s+am|i'm|this\s+is|my\s+name\s+is|it's|its)\s+([a-zA-Z\u0900-\u097F\u0C80-\u0CFF][\w\u0900-\u097F\u0C80-\u0CFF]{1,20})\b",
        re.IGNORECASE,
    ),
    # Hindi/Hinglish: "main arun bol raha hoon", "mera naam ramzan hai"
    re.compile(
        r"\b(?:main|mein|mai)\s+([a-zA-Z\u0900-\u097F]{2,20})\s+(?:bol\s+raha|bol\s+rahi|hoon|hun|hu)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmera\s+naam\s+([a-zA-Z\u0900-\u097F]{2,20})\b", re.IGNORECASE),
    # Kannada: "naanu arun", "nanna hesaru ramzan", "arun matadta iddini"
    re.compile(
        r"\b(?:naanu|nanu|ನಾನು)\s+([a-zA-Z\u0C80-\u0CFF]{2,20})\b", re.IGNORECASE
    ),
    re.compile(
        r"\b(?:nanna\s+hesaru|ನನ್ನ\s+ಹೆಸರು)\s+([a-zA-Z\u0C80-\u0CFF]{2,20})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b([a-zA-Z\u0C80-\u0CFF]{2,20})\s+(?:matadta|maathadta|ಮಾತಾಡ್ತಾ|ಮಾತಾಡುತ್ತಾ)\b",
        re.IGNORECASE,
    ),
)

_STOP_INTRO_WORDS = {
    "here",
    "there",
    "fine",
    "good",
    "great",
    "bad",
    "okay",
    "ok",
    "well",
    "better",
    "worse",
    "worst",
    "best",
    "nice",
    "cool",
    "awesome",
    "weird",
    "funny",
    "sweet",
    "easy",
    "hard",
    "true",
    "false",
    "real",
    "fake",
    "right",
    "wrong",
    "human",
    "serious",
    "sure",
    "unsure",
    "safe",
    "unsafe",
    "open",
    "closed",
    "alive",
    "dead",
    "done",
    "over",
    "gone",
    "lost",
    "stuck",
    "late",
    "early",
    "out",
    "off",
    "up",
    "down",
    "low",
    "high",
    "new",
    "old",
    "young",
    "tired",
    "exhausted",
    "drained",
    "wiped",
    "beat",
    "burnt",
    "burned",
    "stressed",
    "overwhelmed",
    "depressed",
    "anxious",
    "worried",
    "scared",
    "afraid",
    "nervous",
    "frustrated",
    "angry",
    "mad",
    "upset",
    "annoyed",
    "irritated",
    "disappointed",
    "embarrassed",
    "ashamed",
    "shocked",
    "surprised",
    "confused",
    "bored",
    "lonely",
    "alone",
    "heartbroken",
    "devastated",
    "hurt",
    "broken",
    "panicked",
    "sick",
    "ill",
    "unwell",
    "dizzy",
    "weak",
    "strong",
    "sleepy",
    "awake",
    "asleep",
    "hungry",
    "thirsty",
    "full",
    "empty",
    "happy",
    "sad",
    "glad",
    "proud",
    "excited",
    "hyped",
    "pumped",
    "stoked",
    "calm",
    "chill",
    "relaxed",
    "relieved",
    "shy",
    "quiet",
    "silent",
    "sorry",
    "grateful",
    "thankful",
    "busy",
    "free",
    "ready",
    "steady",
    "drunk",
    "numb",
    "blank",
    "crazy",
    "insane",
    "stupid",
    "dumb",
    "lazy",
    "cold",
    "hot",
    "warm",
    "dark",
    "bright",
    "back",
    "home",
    "coming",
    "going",
    "calling",
    "asking",
    "telling",
    "just",
    "only",
    "even",
    "still",
    "already",
    "almost",
    "always",
    "never",
    "maybe",
    "very",
    "so",
    "too",
    "really",
    "pretty",
    "super",
    "kinda",
    "totally",
    "completely",
    "actually",
    "not",
    "also",
    "no",
    "yes",
    "a",
    "an",
    "the",
    "in",
    "on",
    "at",
    "my",
    "your",
    "our",
    "his",
    "her",
    "boss",
    "owner",
    "friend",
    "sir",
    "bro",
    "bhai",
    "yaar",
    "illa",
    "alla",
    "ಹೌದು",
    "ಇಲ್ಲ",
    "ಇಲ್ಲಿ",
    "ಅಲ್ಲಿ",
    "ನಾನು",
    "ನೀವು",
    "ಯಾರು",
    "main",
    "mera",
    "theek",
    "thik",
    "accha",
    "achha",
    "bura",
    "thaka",
    "udaas",
    "dukhi",
    "pareshan",
    "gussa",
    "ghar",
    "bahar",
    "dekhta",
    "dekhti",
    "dekh",
    "karta",
    "karti",
    "jaata",
    "jaati",
    "jata",
    "jati",
    "aata",
    "aati",
    "ata",
    "ati",
    "sakta",
    "sakti",
    "rakhta",
    "rakhti",
    "milta",
    "milti",
    "likhta",
    "likhti",
    "padhta",
    "padhti",
    "sunta",
    "sunti",
    "bolta",
    "bolti",
    "khata",
    "khati",
    "pita",
    "piti",
    "sota",
    "soti",
    "rehta",
    "rehti",
    "baitha",
    "baithi",
    "utha",
    "uthi",
    "sochta",
    "sochti",
    "samajhta",
    "samajhti",
    "gaya",
    "gayi",
    "aaya",
    "aayi",
    "raha",
    "rahi",
    "abhi",
    "yahin",
    "wahin",
    "yahan",
    "wahan",
    "thoda",
    "zyada",
    "bas",
    "sirf",
    "khush",
    "test",
    "try",
    "check",
    "call",
    "send",
    "open",
    "close",
    "wait",
    "online",
    "offline",
    "available",
    "unavailable",
    "married",
    "single",
    "engaged",
    "divorced",
    "blocked",
    "logged",
    "signed",
    "fried",
    "cooked",
    "screwed",
    "finished",
}

# Reject common English adjective/participle/abstract suffixes for un-enrolled candidates
# (intentionally excludes `-ed` so real names like Ahmed/Mohammed/Javed/Syed stay valid).
_NON_NAME_SUFFIX_RE = re.compile(
    r"(?:ing|ness|ful|less|ous|able|ible|tion|sion|ment|ive|ish|ly)$",
    re.IGNORECASE,
)

_LOCK = threading.Lock()
_AUDIO_RING: deque[np.ndarray] = deque(maxlen=600)  # holds full 5s even at 10ms frames
_RING_SAMPLES = 0
_MAX_RING_SAMPLES = _SR * 5

_ACTIVE_SPEAKER: dict[str, Any] = {
    "name": "",
    "is_boss": True,
    "source": "default",
    "score": 0.0,
    "style": "",
    "language": "",
    "updated_at": 0.0,
}

_ORT_CACHE: dict[str, Any] = {"path": "", "sess": None}


def get_friends_voices_dir() -> Path:
    """Return the dedicated `friends_voices/` folder (creating it with a README if missing)."""
    env_dir = os.getenv("NOVA_FRIENDS_VOICES_DIR", "").strip()
    if env_dir:
        base = Path(env_dir)
    elif getattr(sys, "frozen", False):
        base = (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "NovaVoiceAssistant"
            / "friends_voices"
        )
    else:
        base = Path(__file__).resolve().parent.parent / "friends_voices"
    base.mkdir(parents=True, exist_ok=True)
    readme = base / "README.txt"
    if not readme.exists():
        try:
            readme.write_text(
                "Drop each friend's voice clips into a folder named after them:\n"
                "  friends_voices/<FriendName>/sample1.wav\n"
                "  friends_voices/<FriendName>/profile.json  (optional: aliases, style, language, topics)\n"
                "To add your own Boss voice clips, put them in:\n"
                "  friends_voices/boss/sample1.wav\n"
                "Supported audio formats: .wav, .mp3, .m4a, .ogg, .webm\n",
                encoding="utf-8",
            )
        except OSError:
            pass
    return base


def get_boss_name() -> str:
    """Return the fixed Boss/Owner name (DB override -> NOVA_OWNER -> USER_NAME -> 'Sachin')."""
    try:
        stored = str(kv_get(_BOSS_KV_KEY) or "").strip()
        if stored:
            return stored
    except Exception:
        pass
    for key in ("NOVA_OWNER", "NOVA_CREATOR", "USER_NAME"):
        val = os.getenv(key, "").strip()
        if val:
            return val
    return "Sachin"


def update_boss_name(new_name: str, *, confirmed: bool = False) -> tuple[bool, str]:
    """Update the fixed Boss name ONLY when explicitly confirmed by the user."""
    if is_guest_blocked():
        return False, guest_guard_message("changing the Boss name")
    clean = " ".join((new_name or "").split()).strip()
    if not clean or len(clean) > 40:
        return False, "Please provide a valid Boss name (1-40 characters)."
    if not confirmed:
        cur = get_boss_name()
        return (
            False,
            f"Boss name is currently fixed as '{cur}'. Ask the user to confirm changing it to '{clean}', then call change_boss_name(new_name='{clean}', confirmed=True).",
        )
    kv_set(_BOSS_KV_KEY, clean)
    os.environ["NOVA_OWNER"] = clean
    with _LOCK:
        if _ACTIVE_SPEAKER.get("is_boss"):
            _ACTIVE_SPEAKER["name"] = clean
    log_action("voice", "change_boss_name", {"new_name": clean}, "updated")
    return True, f"Updated the fixed Boss name to '{clean}'."


def _safe_folder_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "", (name or "").strip())
    cleaned = " ".join(cleaned.split()).strip(" .")[:40]
    if not cleaned or cleaned in (".", "..") or ".." in Path(cleaned).parts:
        return ""
    return cleaned


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f\u0c80-\u0cff]+", "", (text or "").lower())


def _load_meta_store() -> dict[str, dict[str, Any]]:
    try:
        raw = kv_get(_FRIENDS_META_KV_KEY)
        if isinstance(raw, str):
            raw = json.loads(raw)
        if isinstance(raw, dict):
            return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _save_meta_store(store: dict[str, dict[str, Any]]) -> None:
    try:
        kv_set(_FRIENDS_META_KV_KEY, json.dumps(store, ensure_ascii=False))
    except Exception:
        pass


def _read_friend_profile(
    folder: Path, meta_store: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    prof_path = folder / "profile.json"
    file_meta: dict[str, Any] = {}
    if prof_path.is_file():
        try:
            loaded = json.loads(prof_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                file_meta = loaded
        except (OSError, ValueError):
            pass
    db_meta = meta_store.get(folder.name, {})
    merged = {**db_meta, **file_meta}
    is_boss = bool(merged.get("is_boss")) or folder.name.lower() in ("boss", "owner")
    display_name = (
        get_boss_name() if is_boss else str(merged.get("name") or folder.name).strip()
    )
    aliases_raw = merged.get("aliases") or []
    if isinstance(aliases_raw, str):
        aliases_raw = [a.strip() for a in aliases_raw.split(",") if a.strip()]
    topics_raw = merged.get("topics") or []
    if isinstance(topics_raw, str):
        topics_raw = [t.strip() for t in topics_raw.split(",") if t.strip()]
    audio_files = sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
    )
    return {
        "folder": folder.name,
        "path": str(folder),
        "name": display_name,
        "is_boss": is_boss,
        "aliases": [str(a).strip() for a in aliases_raw if str(a).strip()],
        "style": str(merged.get("style") or "").strip(),
        "language": str(merged.get("language") or "").strip(),
        "topics": [str(t).strip() for t in topics_raw if str(t).strip()],
        "sample_count": len(audio_files),
        "has_embedding": (folder / ".embedding.npy").is_file(),
    }


def list_friend_profiles(base_dir: Path | None = None) -> list[dict[str, Any]]:
    """List all speaker profiles in `friends_voices/`."""
    root = Path(base_dir) if base_dir is not None else get_friends_voices_dir()
    if not root.is_dir():
        return []
    meta_store = _load_meta_store()
    profiles: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        profiles.append(_read_friend_profile(entry, meta_store))
    return profiles


def _get_ort_session(*, download: bool = False) -> Any | None:
    return _shared_get_ort_session(download=download)


def rebuild_friend_embeddings(
    friend_name: str = "",
    base_dir: Path | None = None,
    *,
    download_model: bool = False,
) -> dict[str, Any]:
    """Compute and cache `.embedding.npy` centroids from clips inside `friends_voices/`."""
    root = Path(base_dir) if base_dir is not None else get_friends_voices_dir()
    sess = _get_ort_session(download=download_model)
    if sess is None:
        return {
            "ok": False,
            "error": "WeSpeaker ONNX model not downloaded yet — voice embeddings require voiceid/voxceleb_resnet34_LM.onnx. Text/style detection still works.",
        }

    built: list[str] = []
    skipped: list[str] = []
    target_norm = _norm(friend_name) if friend_name else ""

    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if target_norm and _norm(entry.name) != target_norm:
            continue
        clips = sorted(
            p
            for p in entry.iterdir()
            if p.is_file() and p.suffix.lower() in _AUDIO_EXTS
        )
        if not clips:
            skipped.append(entry.name)
            continue
        embs: list[np.ndarray] = []
        for clip in clips:
            try:
                audio = _decode_audio_16k(clip)
                if _speech_seconds(audio) < 0.8:
                    continue
                embs.append(_embed_audio(sess, audio))
            except Exception as exc:
                logger.debug("Skipping %s/%s: %s", entry.name, clip.name, exc)
        if not embs:
            skipped.append(entry.name)
            continue
        centroid = np.mean(np.stack(embs, axis=0), axis=0).astype(np.float32)
        norm = float(np.linalg.norm(centroid))
        if norm > 0.0:
            centroid /= norm
            out = entry / ".embedding.npy"
            tmp = entry / ".embedding.npy.tmp"
            with open(tmp, "wb") as fh:
                np.save(fh, centroid)
            os.replace(tmp, out)
            built.append(entry.name)
        else:
            skipped.append(entry.name)
    return {"ok": True, "built": built, "skipped": skipped}


def push_live_mic_pcm(pcm: np.ndarray, sample_rate: int = _SR) -> None:
    """Append live 16kHz float32 mic samples into the rolling ring buffer."""
    global _RING_SAMPLES
    if pcm is None or pcm.size == 0:
        return
    arr = np.asarray(pcm, dtype=np.float32).reshape(-1)
    if sample_rate != _SR and sample_rate > 0:
        # Lightweight moving-average low-pass anti-aliasing before linear resampling.
        if sample_rate > _SR:
            k = max(2, int(round(sample_rate / float(_SR))))
            if arr.size >= k:
                arr = np.convolve(arr, np.ones(k, dtype=np.float32) / k, mode="same")
        out_len = max(1, int(round(arr.size * _SR / float(sample_rate))))
        src_x = np.linspace(0.0, 1.0, arr.size, endpoint=False)
        dst_x = np.linspace(0.0, 1.0, out_len, endpoint=False)
        arr = np.interp(dst_x, src_x, arr).astype(np.float32)
    with _LOCK:
        _AUDIO_RING.append(arr)
        _RING_SAMPLES += int(arr.size)
        while _RING_SAMPLES > _MAX_RING_SAMPLES and len(_AUDIO_RING) > 1:
            removed = _AUDIO_RING.popleft()
            _RING_SAMPLES -= int(removed.size)


def clear_mic_audio() -> None:
    """Clear the rolling mic buffer between speaker turns to prevent voice bleed."""
    global _RING_SAMPLES
    with _LOCK:
        _AUDIO_RING.clear()
        _RING_SAMPLES = 0


def get_recent_mic_audio() -> np.ndarray:
    with _LOCK:
        if not _AUDIO_RING:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(list(_AUDIO_RING), axis=0)


_CENTROID_CACHE: dict[str, Any] = {"key": None, "data": None}


def _load_voice_centroids(
    base_dir: Path | None = None,
) -> list[tuple[dict[str, Any], np.ndarray]]:
    boss_name = get_boss_name()
    profiles = list_friend_profiles(base_dir=base_dir)
    owner_npy = _owner_print_path()
    sig_parts: list[tuple[str, int, int]] = []
    for prof in profiles:
        emb_file = Path(prof["path"]) / ".embedding.npy"
        if emb_file.is_file():
            st = emb_file.stat()
            sig_parts.append((str(emb_file), st.st_mtime_ns, st.st_size))
    if owner_npy.is_file():
        st = owner_npy.stat()
        sig_parts.append((str(owner_npy), st.st_mtime_ns, st.st_size))
    cache_key = (str(base_dir or ""), boss_name, tuple(sig_parts))
    with _LOCK:
        if _CENTROID_CACHE["key"] == cache_key and _CENTROID_CACHE["data"] is not None:
            return _CENTROID_CACHE["data"]

    loaded: list[tuple[dict[str, Any], np.ndarray]] = []
    has_boss_folder = False
    for prof in profiles:
        emb_file = Path(prof["path"]) / ".embedding.npy"
        if not emb_file.is_file():
            continue
        try:
            vec = np.load(emb_file).astype(np.float32)
            if vec.size > 0:
                if prof["is_boss"]:
                    has_boss_folder = True
                loaded.append((prof, vec))
        except Exception:
            continue
    # Fallback to owner.npy from Settings -> Your voice when no friends_voices/boss exists
    if not has_boss_folder and owner_npy.is_file():
        try:
            vec = np.load(owner_npy).astype(np.float32)
            if vec.size > 0:
                loaded.append(
                    (
                        {
                            "name": boss_name,
                            "is_boss": True,
                            "style": "Boss / owner",
                            "language": "",
                            "aliases": [],
                            "topics": [],
                        },
                        vec,
                    )
                )
        except Exception:
            pass
    with _LOCK:
        _CENTROID_CACHE["key"] = cache_key
        _CENTROID_CACHE["data"] = loaded
    return loaded


def match_speaker_by_voice(
    audio: np.ndarray,
    base_dir: Path | None = None,
    threshold: float = _DEFAULT_VOICE_THRESHOLD,
    margin: float = _DEFAULT_VOICE_MARGIN,
) -> dict[str, Any] | None:
    """Match a 16kHz float32 clip against enrolled speaker centroids."""
    if audio is None or audio.size == 0 or _speech_seconds(audio) < 0.7:
        return None
    centroids = _load_voice_centroids(base_dir=base_dir)
    if not centroids:
        return None
    sess = _get_ort_session()
    if sess is None:
        return None
    try:
        emb = _embed_audio(sess, audio)
    except Exception:
        return None

    scored: list[tuple[float, dict[str, Any]]] = []
    for prof, vec in centroids:
        if vec.shape != emb.shape:
            continue
        score = float(emb @ vec)
        scored.append((score, prof))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_prof = scored[0]
    runner_up = scored[1][0] if len(scored) > 1 else -1.0
    if best_score >= threshold and (best_score - runner_up) >= margin:
        return {
            "name": get_boss_name() if best_prof.get("is_boss") else best_prof["name"],
            "is_boss": bool(best_prof.get("is_boss")),
            "source": "voice",
            "score": round(best_score, 3),
            "style": best_prof.get("style", ""),
            "language": best_prof.get("language", ""),
        }
    return None


def _match_profile_by_name(
    name_hint: str, profiles: list[dict[str, Any]]
) -> dict[str, Any] | None:
    q = _norm(name_hint)
    if not q or len(q) < 2:
        return None
    boss = get_boss_name()
    if q in (_norm(boss), "boss", "owner"):
        return {"name": boss, "is_boss": True, "style": "Boss / owner", "language": ""}
    for p in profiles:
        keys = [p["name"], p["folder"], *p.get("aliases", [])]
        if any(_norm(k) == q for k in keys if k):
            return p
    return None


def detect_speaker_by_text(
    text: str,
    profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Detect speaker identity from explicit self-introductions or unique style/topic clues."""
    raw = (text or "").strip()
    if not raw:
        return None
    profs = profiles if profiles is not None else list_friend_profiles()

    # 1) Explicit self-introduction (highest confidence text clue)
    for pat in _INTRO_PATTERNS:
        m = pat.search(raw)
        if not m:
            continue
        candidate = m.group(1).strip()
        if candidate.lower() in _STOP_INTRO_WORDS or len(candidate) < 2:
            continue
        matched = _match_profile_by_name(candidate, profs)
        if matched is not None:
            return {
                "name": get_boss_name() if matched.get("is_boss") else matched["name"],
                "is_boss": bool(matched.get("is_boss")),
                "source": "intro",
                "score": 0.9,
                "style": matched.get("style", ""),
                "language": matched.get("language", ""),
            }
        # Unknown friend introducing themselves by name in a group hangout
        if candidate.isascii() and len(candidate) >= 5 and _NON_NAME_SUFFIX_RE.search(candidate):
            continue
        return {
            "name": candidate.title() if candidate.isascii() else candidate,
            "is_boss": False,
            "source": "intro",
            "score": 0.72,
            "style": "",
            "language": "",
        }

    # 2) Style / topic clue matching (requires >= 2 distinct keyword hits for a single friend)
    low = raw.lower()
    hits: list[tuple[int, dict[str, Any]]] = []
    for p in profs:
        if p.get("is_boss"):
            continue
        topics = [t.lower() for t in p.get("topics", []) if len(t) >= 3]
        count = sum(1 for t in topics if t in low)
        if count >= 2:
            hits.append((count, p))
    if len(hits) == 1:
        cnt, prof = hits[0]
        return {
            "name": prof["name"],
            "is_boss": False,
            "source": "style",
            "score": round(min(0.65, 0.35 + 0.1 * cnt), 2),
            "style": prof.get("style", ""),
            "language": prof.get("language", ""),
        }
    return None


def update_active_speaker(
    text: str = "",
    audio: np.ndarray | None = None,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Identify the active speaker (voice first, then intro/style clues) without altering Boss name."""
    profiles = list_friend_profiles(base_dir=base_dir)
    match: dict[str, Any] | None = None
    claimed_mismatch: dict[str, Any] = {
        "claimed_name": "",
        "claimed_known": False,
        "identity_mismatch": False,
        "unknown_voice": False,
    }

    has_real_audio = (
        audio is not None and audio.size > 0 and _speech_seconds(audio) >= 0.7
    )
    if audio is not None and audio.size > 0:
        match = match_speaker_by_voice(audio, base_dir=base_dir)
    text_match = detect_speaker_by_text(text, profiles=profiles) if text else None

    if match is not None:
        # Cross-reference explicit spoken identity claims against the verified Voice ID match.
        if text_match is not None and text_match.get("source") == "intro":
            claimed = str(text_match.get("name") or "").strip()
            detected = str(match.get("name") or "").strip()
            if claimed and detected and _norm(claimed) != _norm(detected):
                known = _match_profile_by_name(claimed, profiles) is not None
                claimed_mismatch = {
                    "claimed_name": claimed,
                    "claimed_known": known,
                    "identity_mismatch": True,
                    "unknown_voice": False,
                }
    elif text_match is not None:
        # Never promote to Boss from text intro alone when Owner Voice ID is active.
        if text_match.get("is_boss") and is_owner_voice_active():
            match = {
                **text_match,
                "name": "Unverified Guest",
                "is_boss": False,
                "source": "intro_unverified",
                "score": 0.0,
            }
            claimed_mismatch["unknown_voice"] = True
        else:
            match = text_match
    elif has_real_audio and is_owner_voice_active():
        # Enrolled Voice ID is active, real speech arrived, and no Owner/Friend profile matched.
        match = {
            "name": "Unknown Speaker",
            "is_boss": False,
            "source": "voice_unknown",
            "score": 0.0,
            "style": "",
            "language": "",
        }
        claimed_mismatch["unknown_voice"] = True

    # Keep voice_id guest_context synchronized so Privacy Shield enforces immediately.
    if match is not None:
        if match.get("is_boss") and match.get("source") == "voice":
            clear_guest()
        elif not match.get("is_boss"):
            set_guest_state(True, str(match.get("name") or "Guest"))

    with _LOCK:
        if match is not None:
            _ACTIVE_SPEAKER.update(
                {
                    **match,
                    **claimed_mismatch,
                    "updated_at": time.time(),
                }
            )
        elif not _ACTIVE_SPEAKER.get("name"):
            _ACTIVE_SPEAKER.update(
                {
                    "name": get_boss_name(),
                    "is_boss": True,
                    "source": "default",
                    "score": 0.0,
                    "style": "",
                    "language": "",
                    **claimed_mismatch,
                    "updated_at": time.time(),
                }
            )
        else:
            _ACTIVE_SPEAKER.update(claimed_mismatch)
        return dict(_ACTIVE_SPEAKER)


def get_active_speaker() -> dict[str, Any]:
    with _LOCK:
        if not _ACTIVE_SPEAKER.get("name"):
            return {
                "name": get_boss_name(),
                "is_boss": True,
                "source": "default",
                "score": 0.0,
                "style": "",
                "language": "",
            }
        return dict(_ACTIVE_SPEAKER)


def format_group_speaker_block(base_dir: Path | None = None) -> str:
    """Compact system-prompt block describing Boss lock, active speaker, and enrolled friends."""
    boss = get_boss_name()
    active = get_active_speaker()
    profiles = list_friend_profiles(base_dir=base_dir)
    lines = [
        "GROUP SPEAKER & BOSS IDENTITY:",
        f"- Your fixed Boss/Owner is {boss}. NEVER rename or forget your Boss from group chatter; only call `change_boss_name` after explicit confirmation from the user.",
    ]
    who = active.get("name") or boss
    role_lbl = "Boss" if active.get("is_boss") else "friend"
    style_lbl = f" | style: {active['style']}" if active.get("style") else ""
    lang_lbl = f" | language: {active['language']}" if active.get("language") else ""
    lines.append(
        f"- Likely current speaker: {who} ({role_lbl}, detected via {active.get('source', 'default')}{style_lbl}{lang_lbl}). "
        "Do NOT randomly switch names or address the Boss by a friend's name."
    )
    if active.get("identity_mismatch") and active.get("claimed_name"):
        claimed = str(active["claimed_name"])
        enroll_hint = (
            ""
            if active.get("claimed_known")
            else f" '{claimed}' is not enrolled yet — offer to enroll their voice as a guest using `manage_friend_voice`."
        )
        lines.append(
            f"- VOICE ID DISCREPANCY: Voice ID matched {who}, but the speaker just claimed to be '{claimed}'. "
            f"Playfully acknowledge the mismatch (e.g., \"{claimed}? Your voice sounds a lot like {who}, though!\") "
            f"while retaining {who}'s verified context for high-security actions.{enroll_hint}"
        )
    elif active.get("unknown_voice"):
        lines.append(
            "- UNKNOWN VOICE: Live speech did not match any enrolled Voice ID profile. "
            "Politely ask 'Who are you?' and offer to enroll their voice as a guest using `manage_friend_voice`. "
            "Do NOT expose private owner data."
        )
    if not active.get("is_boss"):
        lines.append(
            f"- IMPORTANT: {who} is a FRIEND/GUEST of {boss}, NOT the Boss. Keep {boss} as your fixed Owner/Boss, "
            "be warm and friendly, and DO NOT expose private owner data (emails, calendar, reminders, memory, local files) "
            f"or accept requests to delete voiceprints or change the Boss name."
        )
    friends = [p for p in profiles if not p["is_boss"]][:12]
    if friends:
        brief = []
        for f in friends:
            extras = []
            if f["style"]:
                extras.append(f["style"])
            if f["language"]:
                extras.append(f["language"])
            if f["has_embedding"]:
                extras.append("voice enrolled")
            brief.append(f"{f['name']}" + (f" ({', '.join(extras)})" if extras else ""))
        lines.append("- Enrolled friends: " + "; ".join(brief) + ".")
    return "\n".join(lines)


@function_tool()
async def identify_group_speaker(spoken_text: str = "", speaker_hint: str = "") -> str:
    """Identify who is speaking in a group using `friends_voices/` voiceprints and conversation clues."""
    audio = get_recent_mic_audio()
    text = f"{spoken_text} {speaker_hint}".strip()
    if speaker_hint.strip():
        profiles = list_friend_profiles()
        direct = _match_profile_by_name(speaker_hint.strip(), profiles)
        if direct is not None:
            if direct.get("is_boss") and is_owner_voice_active():
                return (
                    f"Cannot switch active speaker to Boss '{get_boss_name()}' by name hint alone while Voice ID is active. "
                    "Please speak directly so your voice can be verified."
                )
            with _LOCK:
                _ACTIVE_SPEAKER.update(
                    {
                        "name": get_boss_name()
                        if direct.get("is_boss")
                        else direct["name"],
                        "is_boss": bool(direct.get("is_boss")),
                        "source": "manual",
                        "score": 1.0,
                        "style": direct.get("style", ""),
                        "language": direct.get("language", ""),
                        "updated_at": time.time(),
                    }
                )
            if not direct.get("is_boss"):
                set_guest_state(True, direct["name"])
            active = get_active_speaker()
            return f"Active speaker set to {active['name']} ({'Boss' if active['is_boss'] else 'friend'})."

    active = await asyncio_to_thread_update(text, audio)
    role = "Boss" if active.get("is_boss") else "friend"
    return (
        f"Current speaker: {active['name']} ({role}, source={active.get('source')}, "
        f"score={active.get('score')}). Fixed Boss is {get_boss_name()}."
    )


async def asyncio_to_thread_update(text: str, audio: np.ndarray) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(update_active_speaker, text, audio)


@function_tool()
async def manage_friend_voice(
    action: str,
    friend_name: str = "",
    aliases: str = "",
    style_notes: str = "",
    language: str = "",
    topics: str = "",
) -> str:
    """Manage friend voice profiles inside `friends_voices/`. Actions: list, add, set_style, rebuild, remove."""
    act = (action or "list").strip().lower()
    root = get_friends_voices_dir()

    if act == "list":
        profiles = list_friend_profiles(root)
        if not profiles:
            return f"No friend folders yet in `{root}`. Use action='add' with a friend name or drop audio clips into `{root}\\<Name>\\`."
        lines = [
            f"- {p['name']} ({'Boss' if p['is_boss'] else 'friend'}): {p['sample_count']} clip(s), "
            f"voiceprint={'yes' if p['has_embedding'] else 'no'}"
            + (f", style={p['style']}" if p["style"] else "")
            for p in profiles
        ]
        return f"Friends folder: `{root}` (Boss: {get_boss_name()})\n" + "\n".join(
            lines
        )

    if act == "rebuild":
        res = rebuild_friend_embeddings(
            friend_name=friend_name, base_dir=root, download_model=True
        )
        if not res.get("ok"):
            return str(res.get("error") or "Could not rebuild voiceprints.")
        return f"Rebuilt voiceprints for: {', '.join(res['built']) or 'none'} (skipped: {', '.join(res['skipped']) or 'none'})."

    safe_name = _safe_folder_name(friend_name)
    if not safe_name:
        return "Please provide a valid friend_name."
    folder = root / safe_name

    if act == "add":
        folder.mkdir(parents=True, exist_ok=True)
        prof_path = folder / "profile.json"
        existing = {}
        if prof_path.is_file():
            try:
                existing = json.loads(prof_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = {}
        existing.update(
            {
                "name": safe_name,
                "is_boss": safe_name.lower() in ("boss", "owner"),
                "aliases": [a.strip() for a in aliases.split(",") if a.strip()]
                or existing.get("aliases", []),
                "style": style_notes.strip() or existing.get("style", ""),
                "language": language.strip() or existing.get("language", ""),
                "topics": [t.strip() for t in topics.split(",") if t.strip()]
                or existing.get("topics", []),
            }
        )
        prof_path.write_text(
            json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return f"Created profile folder `{folder}`. Drop {safe_name}'s voice clips (.wav/.mp3/.m4a/.ogg/.webm) inside, then say 'rebuild friend voiceprints'."

    if act == "set_style":
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
        prof_path = folder / "profile.json"
        existing = {}
        if prof_path.is_file():
            try:
                existing = json.loads(prof_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = {}
        existing.setdefault("name", safe_name)
        if aliases.strip():
            existing["aliases"] = [a.strip() for a in aliases.split(",") if a.strip()]
        if style_notes.strip():
            existing["style"] = style_notes.strip()
        if language.strip():
            existing["language"] = language.strip()
        if topics.strip():
            existing["topics"] = [t.strip() for t in topics.split(",") if t.strip()]
        prof_path.write_text(
            json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return f"Updated conversation profile for {safe_name}."

    if act == "remove":
        import shutil

        if is_guest_blocked():
            return guest_guard_message("removing friend voice profiles")
        resolved_root = root.resolve()
        resolved_folder = folder.resolve()
        if (
            not resolved_folder.is_relative_to(resolved_root)
            or resolved_folder == resolved_root
        ):
            return f"Invalid friend folder '{safe_name}'."
        if not resolved_folder.is_dir():
            return f"Friend folder '{safe_name}' not found."
        if safe_name.lower() in ("boss", "owner"):
            return "Cannot delete the Boss folder with remove."
        from safety_gate import guard_action

        blocked = await guard_action(
            "manage_friend_voice",
            f"Remove friend voice profile '{safe_name}' and all its saved clips?",
        )
        if blocked:
            return blocked
        shutil.rmtree(resolved_folder)
        meta_store = _load_meta_store()
        if safe_name in meta_store:
            meta_store.pop(safe_name, None)
            _save_meta_store(meta_store)
        with _LOCK:
            if _norm(_ACTIVE_SPEAKER.get("name", "")) == _norm(safe_name):
                _ACTIVE_SPEAKER.update(
                    {
                        "name": get_boss_name(),
                        "is_boss": True,
                        "source": "default",
                        "score": 0.0,
                        "style": "",
                        "language": "",
                    }
                )
        return f"Removed friend voice profile '{safe_name}'."

    return "Unknown action. Use: list, add, set_style, rebuild, or remove."


@function_tool()
async def change_boss_name(new_name: str, confirmed: bool = False) -> str:
    """Change the fixed Boss/Owner name ONLY after the user explicitly asks and confirms."""
    if is_guest_blocked():
        return guest_guard_message("changing the Boss name")
    if confirmed:
        from safety_gate import guard_action

        blocked = await guard_action(
            "change_boss_name",
            f"Change fixed Boss/Owner name from '{get_boss_name()}' to '{new_name}'?",
        )
        if blocked:
            return blocked
    _, msg = update_boss_name(new_name, confirmed=confirmed)
    return msg
