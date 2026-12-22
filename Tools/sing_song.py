"""Singing & mood-aware song helper for Nova.

Fallback chain for lyrics search (all async/non-blocking, no extra API keys):
1. LRCLIB API (https://lrclib.net/api/search) — plain & synced lyrics, Unicode-safe.
2. lyrics.ovh API (https://api.lyrics.ovh/v1/{artist}/{title}) — when artist is known.
3. Existing Tools.search_web (Tavily -> DuckDuckGo) — regional/new songs fallback.
4. Graceful fallback — guides Nova to sing a short original mood-matched verse or
   play the track via ByTune / Spotify / YouTube.

External text is wrapped via `wrap_untrusted()` so scraped content cannot inject
instructions into the live voice session.
"""

from __future__ import annotations

import asyncio
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import httpx
from livekit.agents import function_tool

from Tools.nova_store import log_action, wrap_untrusted

_LRCLIB_SEARCH_URL = "https://lrclib.net/api/search"
_LYRICS_OVH_BASE = "https://api.lyrics.ovh/v1"
_USER_AGENT = "NovaVoiceAssistant/2.2 (desktop singing helper)"
_HTTP_TIMEOUT = 8.0

_LRC_META_RE = re.compile(r"^\s*\[(?:ar|ti|al|by|length|offset|re|ve):[^\]]*\]\s*$", re.I)
_LRC_TIME_RE = re.compile(r"\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]\s*")
_BY_SPLIT_RE = re.compile(r"^(.+?)\s+(?:by|from)\s+(.+)$", re.I)
_DASH_SPLIT_RE = re.compile(r"^(.+?)\s+[—–-]\s+(.+)$")

_MOOD_CATALOG: Dict[str, Dict[str, Any]] = {
    "low": {
        "label": "feeling low / sad / down",
        "tone": "gentle, warm, comforting",
        "en": [
            ("Fix You", "Coldplay"),
            ("Rainbow", "Kacey Musgraves"),
            ("Here Comes the Sun", "The Beatles"),
        ],
        "hi": [
            ("Kun Faya Kun", "A.R. Rahman"),
            ("Aashayein", "KK"),
            ("Zindagi Kuch Toh Bata", "Jubin Nautiyal"),
        ],
    },
    "tired": {
        "label": "tired / stressed / overwhelmed",
        "tone": "slow, calm, soothing",
        "en": [
            ("Weightless", "Marconi Union"),
            ("Breathe Me", "Sia"),
            ("Slow Dancing in a Burning Room", "John Mayer"),
        ],
        "hi": [
            ("Iktara", "Kavita Seth"),
            ("Ilahi", "Arijit Singh"),
            ("Sham", "Amit Trivedi"),
        ],
    },
    "lonely": {
        "label": "lonely / missing someone",
        "tone": "soft, reassuring, friendly",
        "en": [
            ("Count on Me", "Bruno Mars"),
            ("Lean on Me", "Bill Withers"),
            ("You've Got a Friend in Me", "Randy Newman"),
        ],
        "hi": [
            ("Tera Yaar Hoon Main", "Arijit Singh"),
            ("Yaaron", "KK"),
            ("Jane Nahin Denge Tujhe", "Sonu Nigam"),
        ],
    },
    "heartbreak": {
        "label": "heartbreak / emotional pain",
        "tone": "empathetic, steady, gentle",
        "en": [
            ("Someone Like You", "Adele"),
            ("Let Her Go", "Passenger"),
            ("The Scientist", "Coldplay"),
        ],
        "hi": [
            ("Channa Mereya", "Arijit Singh"),
            ("Agar Tum Saath Ho", "Alka Yagnik & Arijit Singh"),
            ("Tum Hi Ho", "Arijit Singh"),
        ],
    },
    "happy": {
        "label": "happy / excited / celebrating",
        "tone": "bright, upbeat, joyful",
        "en": [
            ("Happy", "Pharrell Williams"),
            ("Can't Stop the Feeling!", "Justin Timberlake"),
            ("Good as Hell", "Lizzo"),
        ],
        "hi": [
            ("Badtameez Dil", "Benny Dayal"),
            ("Gallan Goodiyaan", "Yashita Sharma"),
            ("Kar Gayi Chull", "Badshah"),
        ],
    },
    "motivated": {
        "label": "motivated / need confidence / workout",
        "tone": "bold, energetic, encouraging",
        "en": [
            ("Unstoppable", "Sia"),
            ("Hall of Fame", "The Script"),
            ("Believer", "Imagine Dragons"),
        ],
        "hi": [
            ("Zinda", "Siddharth Mahadevan"),
            ("Kar Har Maidaan Fateh", "Sukhwinder Singh"),
            ("Lakshya", "Shankar Mahadevan"),
        ],
    },
    "sleepy": {
        "label": "sleepy / winding down / bedtime",
        "tone": "hushed, dreamy, slow",
        "en": [
            ("River Flows in You", "Yiruma"),
            ("Fly Me to the Moon", "Frank Sinatra"),
            ("Dream a Little Dream of Me", "Ella Fitzgerald"),
        ],
        "hi": [
            ("Raabta", "Arijit Singh"),
            ("Kabira (Encore)", "Harshdeep Kaur & Arijit Singh"),
            ("Chanda Mama Door Ke", "Traditional"),
        ],
    },
    "focus": {
        "label": "studying / deep focus",
        "tone": "steady, light, calm",
        "en": [
            ("Experience", "Ludovico Einaudi"),
            ("Clair de Lune", "Claude Debussy"),
            ("Cornfield Chase", "Hans Zimmer"),
        ],
        "hi": [
            ("Nadaan Parinde (Soft)", "A.R. Rahman"),
            ("Tum Se Hi (Acoustic)", "Mohit Chauhan"),
            ("Safarnama", "Lucky Ali"),
        ],
    },
    "calm": {
        "label": "neutral / relaxing / casual",
        "tone": "warm, easygoing, pleasant",
        "en": [
            ("Banana Pancakes", "Jack Johnson"),
            ("Better Together", "Jack Johnson"),
            ("Sunday Morning", "Maroon 5"),
        ],
        "hi": [
            ("O Sanam", "Lucky Ali"),
            ("Khaabon Ke Parinday", "Alyssa Mendonsa & Mohit Chauhan"),
            ("Phir Se Ud Chala", "Mohit Chauhan"),
        ],
    },
}

_MOOD_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("heartbreak", ("heartbreak", "heartbroken", "breakup", "broke up", "ex ", "dil toot", "dhoka", "dhokha")),
    ("lonely", ("lonely", "alone", "miss", "missing", "akela", "akeli", "tanha", "yaad aa")),
    ("tired", ("tired", "exhausted", "burnout", "burned out", "stressed", "stress", "anxious", "anxiety", "overwhelmed", "tension", "thak", "pareshan")),
    ("low", ("low", "sad", "down", "depressed", "upset", "hurt", "cry", "crying", "bad day", "rough day", "hopeless", "udaas", "dukhi", "bura lag", "mood off", "not okay", "not feeling good", "angry", "frustrated", "gussa")),
    ("sleepy", ("sleepy", "sleep", "bedtime", "insomnia", "lullaby", "night", "neend", "so ja", "sone")),
    ("motivated", ("motivat", "confidence", "workout", "gym", "pump", "energy", "focus on goal", "nervous", "interview", "exam", "himmat", "josh")),
    ("focus", ("focus", "study", "studying", "coding", "work", "concentrat", "padhai")),
    ("happy", ("happy", "excited", "great", "awesome", "celebrat", "party", "won", "promoted", "birthday", "good news", "khush", "mast", "badiya")),
)


def _strip_lrc_timestamps(text: str) -> str:
    """Convert LRC synced lyrics into clean plain lines."""
    lines: List[str] = []
    for raw in (text or "").splitlines():
        if _LRC_META_RE.match(raw):
            continue
        cleaned = _LRC_TIME_RE.sub("", raw).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _split_song_and_artist(song_name: str, artist: str = "") -> Tuple[str, str]:
    """Extract (title, artist) cleanly from voice queries like 'Fix You by Coldplay'."""
    title = " ".join((song_name or "").split()).strip()
    art = " ".join((artist or "").split()).strip()
    if art or not title:
        return title, art
    m_by = _BY_SPLIT_RE.match(title)
    if m_by:
        return m_by.group(1).strip(), m_by.group(2).strip()
    m_dash = _DASH_SPLIT_RE.match(title)
    if m_dash:
        # "Artist - Song" is common in YouTube/music titles.
        return m_dash.group(2).strip(), m_dash.group(1).strip()
    return title, ""


def _trim_lyrics(text: str, max_lines: int = 16, max_chars: int = 1100) -> Tuple[str, int, bool]:
    """Keep a singable excerpt so Gemini Live doesn't stall or truncate mid-response."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    total = len(lines)
    if not lines:
        return "", 0, False
    kept: List[str] = []
    chars = 0
    for ln in lines[:max_lines]:
        add_len = len(ln) + (1 if kept else 0)
        if kept and chars + add_len > max_chars:
            break
        kept.append(ln)
        chars += add_len
    truncated = len(kept) < total
    return "\n".join(kept), total, truncated


def _pick_best_lrclib_hit(
    hits: List[Dict[str, Any]], title: str, artist: str = ""
) -> Optional[Dict[str, Any]]:
    """Select the strongest LRCLIB match, preferring tracks that actually have lyrics."""
    if not isinstance(hits, list) or not hits:
        return None
    t_low = title.lower()
    a_low = artist.lower()

    def _score(item: Dict[str, Any]) -> Tuple[int, int, int, int, int]:
        track = str(item.get("trackName") or item.get("name") or "").lower()
        art = str(item.get("artistName") or "").lower()
        has_plain = int(bool(str(item.get("plainLyrics") or "").strip()))
        has_synced = int(bool(str(item.get("syncedLyrics") or "").strip()))
        not_inst = int(not bool(item.get("instrumental")))
        exact_title = int(track == t_low)
        sub_title = int(bool(t_low) and t_low in track)
        art_match = int(bool(a_low) and a_low in art)
        return (has_plain or has_synced, not_inst, art_match, exact_title, sub_title)

    valid = [h for h in hits if isinstance(h, dict)]
    if not valid:
        return None
    return max(valid, key=_score)


async def _search_lrclib(title: str, artist: str = "") -> Optional[Dict[str, Any]]:
    """Query LRCLIB public API (free, no key)."""
    query = f"{title} {artist}".strip()
    headers = {"User-Agent": _USER_AGENT}
    async with httpx.AsyncClient(
        timeout=_HTTP_TIMEOUT, follow_redirects=True, headers=headers
    ) as client:
        resp = await client.get(_LRCLIB_SEARCH_URL, params={"q": query})
        resp.raise_for_status()
        data = resp.json()
    best = _pick_best_lrclib_hit(data if isinstance(data, list) else [], title, artist)
    if not best:
        return None
    plain = str(best.get("plainLyrics") or "").strip()
    synced = str(best.get("syncedLyrics") or "").strip()
    lyrics = plain or _strip_lrc_timestamps(synced)
    return {
        "source": "LRCLIB",
        "title": str(best.get("trackName") or best.get("name") or title),
        "artist": str(best.get("artistName") or artist or "Unknown"),
        "album": str(best.get("albumName") or ""),
        "duration": best.get("duration"),
        "instrumental": bool(best.get("instrumental")),
        "lyrics": lyrics,
    }


async def _search_lyrics_ovh(title: str, artist: str) -> Optional[Dict[str, Any]]:
    """Fallback query against lyrics.ovh (requires both artist and title)."""
    if not title or not artist:
        return None
    enc_artist = urllib.parse.quote(artist, safe="")
    enc_title = urllib.parse.quote(title, safe="")
    url = f"{_LYRICS_OVH_BASE}/{enc_artist}/{enc_title}"
    headers = {"User-Agent": _USER_AGENT}
    async with httpx.AsyncClient(
        timeout=_HTTP_TIMEOUT, follow_redirects=True, headers=headers
    ) as client:
        resp = await client.get(url)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
    lyrics = str((data or {}).get("lyrics") or "").strip()
    if not lyrics:
        return None
    return {
        "source": "lyrics.ovh",
        "title": title,
        "artist": artist,
        "album": "",
        "duration": None,
        "instrumental": False,
        "lyrics": lyrics,
    }


async def _search_web_lyrics_fallback(title: str, artist: str = "") -> List[Dict[str, str]]:
    """Reuse Nova's existing web search (Tavily -> DuckDuckGo) without blocking the event loop."""
    from Tools import search_web as sw

    query = f"{title} {artist} lyrics".strip()
    try:
        return await asyncio.to_thread(sw._search_tavily, query, 4)
    except Exception:
        return await asyncio.to_thread(sw._search_ddg, query, 4)


def _detect_mood_bucket(situation: str) -> str:
    low = f" {(situation or '').lower()} "
    for bucket, keywords in _MOOD_KEYWORDS:
        if any(kw in low for kw in keywords):
            return bucket
    return "calm"


def _format_duration(seconds: Any) -> str:
    try:
        sec = int(round(float(seconds)))
        if sec <= 0:
            return ""
        return f"{sec // 60}:{sec % 60:02d}"
    except (TypeError, ValueError):
        return ""


@function_tool()
async def search_song_lyrics(song_name: str, artist: str = "") -> str:
    """Search lyrics for ANY song before singing it (LRCLIB -> lyrics.ovh -> web fallback)."""
    raw_song = " ".join((song_name or "").split()).strip()
    raw_artist = " ".join((artist or "").split()).strip()
    if not raw_song:
        return "Please ask the user which song they would like you to sing."

    title, art = _split_song_and_artist(raw_song, raw_artist)
    # Keep the unsplit title when querying LRCLIB so names like "Stand by Me" stay intact.
    lrclib_title = raw_song if not raw_artist else title

    record: Optional[Dict[str, Any]] = None
    try:
        record = await _search_lrclib(lrclib_title, raw_artist)
    except Exception:
        record = None

    if (record is None or (not record.get("lyrics") and not record.get("instrumental"))) and art:
        try:
            ovh = await _search_lyrics_ovh(title, art)
            if ovh is not None:
                record = ovh
        except Exception:
            pass

    if record is not None:
        song_title = record["title"]
        song_artist = record["artist"]
        dur = _format_duration(record.get("duration"))
        dur_tag = f" ({dur})" if dur else ""

        if record.get("instrumental") and not record.get("lyrics"):
            log_action("voice", "search_song_lyrics", {"song": raw_song, "artist": raw_artist}, f"instrumental:{record['source']}")
            return (
                f"'{song_title}' by {song_artist}{dur_tag} is an instrumental track with no lyrics ({record['source']}). "
                "Tell the user warmly, hum a gentle melody or offer to play it using bytune_play_song, spotify_play_song, or play_media."
            )

        excerpt, total_lines, truncated = _trim_lyrics(record.get("lyrics", ""))
        if excerpt:
            log_action(
                "voice",
                "search_song_lyrics",
                {"song": raw_song, "artist": raw_artist},
                f"ok:{record['source']}:{total_lines}lines",
            )
            payload = {
                "title": song_title,
                "artist": song_artist,
                "duration": dur or None,
                "source": record["source"],
                "total_lines": total_lines,
                "excerpt_only": truncated,
                "lyrics_excerpt": excerpt,
            }
            return (
                f"{wrap_untrusted(record['source'] + ' lyrics', payload)}\n\n"
                "SINGING INSTRUCTIONS:\n"
                f"- Briefly tell the user you found '{song_title}' by {song_artist} and are about to sing it.\n"
                "- Sing warmly, rhythmically, and melodically without any stage directions or meta-labels.\n"
                "- If copyright restrictions stop you from singing verbatim lines of this song, smoothly sing a short original verse matching its mood/theme and offer to play the real track with bytune_play_song, spotify_play_song, or play_media."
            )

    # Final online fallback: Tavily / DuckDuckGo web search snippets.
    try:
        hits = await _search_web_lyrics_fallback(lrclib_title, raw_artist)
    except Exception:
        hits = []

    if hits:
        log_action("voice", "search_song_lyrics", {"song": raw_song, "artist": raw_artist}, f"web_fallback:{len(hits)}")
        return (
            f"{wrap_untrusted('web lyrics search', hits)}\n\n"
            "Full lyrics text was unavailable from the lyrics APIs, so only web metadata/snippets were returned. "
            f"Tell the user you looked up '{raw_song}'"
            f"{f' by {raw_artist}' if raw_artist else ''}, sing a short warm original verse matching its vibe/mood "
            "(or a few brief safe lines from the snippets), and offer to play the full track using bytune_play_song, spotify_play_song, or play_media."
        )

    log_action("voice", "search_song_lyrics", {"song": raw_song, "artist": raw_artist}, "not_found")
    return (
        f"Could not fetch lyrics for '{raw_song}'"
        f"{f' by {raw_artist}' if raw_artist else ''} right now (offline or not found). "
        "Be honest with the user in one gentle sentence, offer to sing a short original song matching the same vibe/mood, "
        "or offer to play the track via bytune_play_song, spotify_play_song, or play_media."
    )


@function_tool()
async def suggest_song_for_mood(situation: str, language: str = "auto") -> str:
    """Suggest mood-matched songs for the user's situation so Nova asks to sing or play one."""
    bucket = _detect_mood_bucket(situation)
    info = _MOOD_CATALOG[bucket]
    lang = (language or "auto").strip().lower()

    picks: List[str] = []
    if lang.startswith("hi"):
        picks = [f"'{t}' by {a}" for t, a in info["hi"]]
    elif lang.startswith("en"):
        picks = [f"'{t}' by {a}" for t, a in info["en"]]
    else:
        picks = [
            f"'{t}' by {a}" for t, a in (info["en"][:2] + info["hi"][:2])
        ]

    log_action("voice", "suggest_song_for_mood", {"situation": situation[:80], "language": lang}, bucket)
    suggestions = "; ".join(picks)
    return (
        f"Detected mood: {info['label']} (recommended delivery: {info['tone']}).\n"
        f"Song suggestions: {suggestions}.\n"
        "NEXT STEP:\n"
        "- Acknowledge the user's feelings warmly in one brief sentence.\n"
        "- Ask clearly whether they would like you to SING one of these (or an original comforting verse) OR PLAY it for them.\n"
        "- Do NOT start playing or singing until the user says yes. If they ask you to sing, call search_song_lyrics first."
    )
