"""Situational friend-roasting and playful native-scolding helper for Nova.

Combines:
- Persistent friend profiles in `nova.db` (`kv` -> `roast_profiles`): aliases /
  STT spelling variants, opt-out list, permanent roastable moments, and recent
  roast angles (anti-repetition).
- Full scans of `nova.db` (`memory`) and `memory.json` (`turns`, +-1 turn context)
  ranked by roastability and recency.
- Multilingual serious-situation & back-off detection plus interruption-streak
  and cooldown tracking so Nova does NOT roast every time.
- Native comic-structure & playful mock-scolding guidance across languages
  without translating English jokes literally.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from typing import Any

from livekit.agents import function_tool

from prompts import _clean_memory_text, _read_store
from Tools.nova_store import (
    _LOCK,
    connect,
    kv_get,
    kv_set,
    log_action,
    looks_secret,
    redact,
    wrap_untrusted,
)

_PROFILES_KV_KEY = "roast_profiles"
_INTERRUPTION_COOLDOWN_S = 90.0
_INTERRUPTION_WINDOW_S = 180.0
_last_interruption_roast_ts: float = 0.0
_interruption_times: deque[float] = deque(maxlen=20)

_MIN_TOKEN_LEN = 3
_MAX_FACTS = 15
_MAX_EXCERPTS = 12
_MAX_EXCERPT_CHARS = 2400
_MAX_ALIASES = 10
_MAX_MOMENTS = 30
_MAX_RECENT_ROASTS = 5
_MAX_PROFILES = 50

_SERIOUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    # English
    re.compile(
        r"\b(?:died|death|passed\s+away|funeral|grief|grieving|hospital|icu|"
        r"accident|emergency|ambulance|heart\s*attack|cancer|suicid\w*|self[- ]harm|"
        r"depress\w*|panic\s+attack|anxiety\s+attack|break\s*up|broke\s+up|"
        r"divorce|heartbreak|heartbroken|crying|sobbing|mental\s+breakdown|"
        r"mourning|bereav\w*|danger|hurt\s+badly|bleeding|police|fire)\b",
        re.IGNORECASE,
    ),
    # Hindi / Hinglish / Punjabi / Marathi / Bengali / Gujarati (Romanized)
    re.compile(
        r"\b(?:udaas|dukhi|ro\s+rah[ai]|rula|guzar\s+gaye|maut|bimar|beemar|"
        r"aspatal|tabiyat\s+kharab|dil\s+toot|pareshan|tention|tension|sad\s+ho|"
        r"nahi\s+raha|nahi\s+rahi|chala\s+gaya|chali\s+gayi|"
        r"mar\s+gaya|mar\s+gayi|bimaar|mritu|shok|kanna|dukh|"
        r"aaj\s+khatam|dard|rona\s+aa)\b",
        re.IGNORECASE,
    ),
    # Telugu / Tamil / Kannada / Malayalam / Spanish (Romanized)
    re.compile(
        r"\b(?:chanipoy\w*|badha\s+ga|edustunn\w*|aasp\w*tri|pramaadam|"
        r"sethut\w*|irandh\w*|azhuv\w*|sogam|valikkudhu|maruthuvamanai|"
        r"sattu\s*hod\w*|aluth\w*|dukkha|bejar|"
        r"marich\w*|karayunn\w*|sankadam|ashupathri|"
        r"muri[oó]|falleci[oó]|funeral|llorando|emergencia|hospitalizado|"
        r"accidente|suicidio|deprimid[oa])\b",
        re.IGNORECASE,
    ),
    # Native scripts (Devanagari, Telugu, Tamil, Kannada, Malayalam, Bengali, Gurmukhi, Gujarati)
    re.compile(
        r"(?:मौत|अस्पताल|बीमार|दुखी|उदास|रो\s*रहा|रो\s*रही|एक्सीडेंट|आपातकाल|"
        r"చనిపో|ఆసుపత్రి|ఏడుస్తు|బాధగా|ప్రమాదం|"
        r"இறந்து|மருத்துவமனை|அழுகு|சோகம்|விபத்து|"
        r"ಸತ್ತು|ಆಸ್ಪತ್ರೆ|ಅಳುತ್ತಿ|ದುಃಖ|ಅಪಘಾತ|"
        r"മരിച്ചു|ആശുപത്രി|കരയുന്നു|സങ്കടം|അപകടം|"
        r"মৃত্যু|হাসপাতাল|কাঁদছে|দুঃখ|"
        r"ਮੌਤ|ਹਸਪਤਾਲ|ਰੋ\s*ਰਿਹਾ|ਉਦਾਸ|"
        r"મૃત્યુ|હોસ્પિટલ|રડે\s*છે|દુઃખી)"
    ),
)

_BACKOFF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:stop\s+roast\w*|don'?t\s+roast|no\s+more\s+roast\w*|not\s+cool|"
        r"too\s+far|okay\s+stop|ok\s+stop|chill\s+bro|leave\s+(?:him|her|me|them)\s+alone|"
        r"bas\s+kar\w*|rehne\s+de|bura\s+lag\w*|mazak\s+nahi|chhod\s+de|"
        r"aapu|niruthu|saaku|mathi|thama|para\s+ya|ya\s+basta)\b",
        re.IGNORECASE,
    ),
)

_ROAST_CUE_RE = re.compile(
    r"\b(?:always|never|promise\w*|fail\w*|late|lost|burn\w*|forgot|forget|"
    r"sleep\w*|slept|excuse\w*|flex\w*|brag\w*|pro|sorry|lied|lie|said|"
    r"crash\w*|broke|wrong|stuck|blame\w*|claim\w*|pretend\w*|noob|skill\s+issue|"
    r"pakka|jhoot\w*|kal\s+se|bhool\w*|so\s+gaya|har\s+gaya|haar|nahi\s+hua|"
    r"bhai|yaar|bro|lol|haha|lmao|rip|clown|drama)\b|!",
    re.IGNORECASE,
)

_FLAVORS: dict[str, str] = {
    "light_tease": (
        "LIGHT TEASE: Warm, grinning friend-group poking. Laugh WITH them, short and breezy."
    ),
    "teasing_comedy": (
        "TEASING COMEDY (funny leg-pulling & masti): Classic friend-group comedy — paint a hilarious "
        "exaggerated scenario, funny nickname, or spot-on comparison from their real habits so everyone "
        "bursts out laughing with zero bitterness."
    ),
    "mock_scold": (
        "MOCK SCOLD (playful native 'daant/taana'): Sound like a dramatic, exasperated close friend "
        "scolding them with fake seriousness — rhetorical questions, exaggerated disbelief, sudden "
        "reality-check punchline. Keep it hilarious and affectionate, never genuinely hateful or threatening."
    ),
    "village_scold": (
        "VILLAGE SCOLD (raw native 'gaav / halli / local' scolding): Go full earthy hometown elder or "
        "brutally honest desi friend mode — rustic metaphors, dramatic exasperation, blunt street-level "
        "scolding rhythm, raw regional idioms, and unfiltered casual adult friend-group cussing/blunt "
        "insults when the moment calls for it. Keep it strictly funny friend-group roasting — NO slurs "
        "(caste, religion, race, gender, disability), NO hate speech, NO threats, and NO sexual or "
        "family-directed abuse."
    ),
    "sarcastic_comeback": (
        "SARCASTIC COMEBACK: Deadpan irony, backhanded praise, or razor-sharp understatement "
        "flipping what they just said right back onto them."
    ),
    "callback_roast": (
        "CALLBACK ROAST: Connect what is happening right now straight to a specific past claim, "
        "excuse, or funny incident from memory with surgical timing."
    ),
}

_NATIVE_STYLE_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("hindi", "hinglish", "urdu", "bhojpuri", "haryanvi", "rajasthani"),
        (
            "Use authentic desi & gaav-style friend-group cadence (taana, raw daant, 'waah bhai waah', "
            "'arey nikamme', 'bheja ghaas charne gaya hai kya', 'laaj-sharam bech khayi kya', "
            "'ye confidence kahan se laate ho') — NOT translated English jokes."
        ),
    ),
    (
        ("kannada",),
        (
            "Use authentic Kannada local/halli buddy-banter and mock-scolding cadence "
            "(exaggerated disbelief, 'yenappa ninna naataka', 'buddhi idya ninige', 'sullu bidappa', "
            "earthy hometown punch timing) — NOT literal English translation."
        ),
    ),
    (
        ("telugu",),
        (
            "Use natural Telugu village/local friend-group punch timing (sharp mock-scolding, "
            "'enti ra idhi', 'nee build-up chusthe', sarcastic exaggeration, movie-style reaction energy) "
            "— NOT literal English translation."
        ),
    ),
    (
        ("tamil",),
        (
            "Use natural Tamil 'kalai' & local oor-style scolding rhythm (sharp teasing, mock disbelief, "
            "'enna da idhu', buddy sarcasm, earthy hometown punchlines) — NOT literal English translation."
        ),
    ),
    (
        ("malayalam",),
        (
            "Use natural Malayalam naadan/local troll and buddy-scolding cadence (exaggerated disbelief, "
            "witty mock-scolding, relaxed hometown sarcasm) — NOT literal English translation."
        ),
    ),
    (
        ("marathi", "bengali", "punjabi", "gujarati"),
        (
            "Use natural regional gaav/local friend-group teasing and raw playful scolding cadence "
            "(warm sarcasm, dramatic rhetorical jabs, earthy idiomatic punchlines) — NOT literal English translation."
        ),
    ),
    (
        ("spanish", "portuguese", "french"),
        (
            "Use natural native colloquial street/hometown banter, playful scolding, and ironic timing — "
            "NOT literal English translation."
        ),
    ),
)


# ---------------------------------------------------------------------------
# Interruption streak & cooldown helpers
# ---------------------------------------------------------------------------


def reset_roast_cooldown() -> None:
    """Reset the interruption-roast cooldown and streak (used by tests/new sessions)."""
    global _last_interruption_roast_ts
    _last_interruption_roast_ts = 0.0
    _interruption_times.clear()


def record_interruption(now: float | None = None) -> int:
    """Record a mid-speech interruption and return the rolling 3-min streak count."""
    ts = time.time() if now is None else float(now)
    _prune_interruptions(ts)
    _interruption_times.append(ts)
    return len(_interruption_times)


def _prune_interruptions(now: float) -> None:
    while _interruption_times and now - _interruption_times[0] > _INTERRUPTION_WINDOW_S:
        _interruption_times.popleft()


def recent_interruption_count(now: float | None = None) -> int:
    """Return how many real mid-speech interruptions occurred in the last 3 minutes."""
    ts = time.time() if now is None else float(now)
    _prune_interruptions(ts)
    return len(_interruption_times)


# ---------------------------------------------------------------------------
# Profile storage (aliases, opt-out, persistent moments, anti-repetition)
# ---------------------------------------------------------------------------


def _load_profiles() -> dict[str, Any]:
    raw = kv_get(_PROFILES_KV_KEY, "")
    if not raw:
        return {"aliases": {}, "opt_out": [], "moments": {}, "recent_roasts": {}}
    try:
        data = json.loads(raw)
    except ValueError:
        return {"aliases": {}, "opt_out": [], "moments": {}, "recent_roasts": {}}
    if not isinstance(data, dict):
        return {"aliases": {}, "opt_out": [], "moments": {}, "recent_roasts": {}}
    return {
        "aliases": data.get("aliases") if isinstance(data.get("aliases"), dict) else {},
        "opt_out": data.get("opt_out") if isinstance(data.get("opt_out"), list) else [],
        "moments": data.get("moments") if isinstance(data.get("moments"), dict) else {},
        "recent_roasts": (
            data.get("recent_roasts")
            if isinstance(data.get("recent_roasts"), dict)
            else {}
        ),
    }


def _save_profiles(profiles: dict[str, Any]) -> None:
    kv_set(_PROFILES_KV_KEY, json.dumps(profiles, ensure_ascii=False))


def _norm_key(name: str) -> str:
    return " ".join((name or "").split()).strip().casefold()


def _resolve_canonical_key(name: str, profiles: dict[str, Any]) -> str:
    key = _norm_key(name)
    if not key:
        return ""
    aliases: dict[str, list[str]] = profiles.get("aliases", {})
    if key in aliases or key in profiles.get("moments", {}) or key in profiles.get("opt_out", []):
        return key
    for canonical, vals in aliases.items():
        if isinstance(vals, list) and any(_norm_key(v) == key for v in vals):
            return _norm_key(canonical)
    return key


def _all_variants_for(person_name: str, canonical: str, profiles: dict[str, Any]) -> list[str]:
    variants: list[str] = []
    seeds = [person_name, canonical]
    for a in profiles.get("aliases", {}).get(canonical, []) or []:
        seeds.append(str(a))
    for seed in seeds:
        for v in _name_variants(seed):
            if v not in variants:
                variants.append(v)
    return variants


# ---------------------------------------------------------------------------
# Matching, situation checks, and native style selection
# ---------------------------------------------------------------------------


def _is_serious_situation(text: str) -> bool:
    """True when the moment is emotionally heavy or urgent — never roast then."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return any(p.search(cleaned) for p in _SERIOUS_PATTERNS)


def _is_backoff_request(text: str) -> bool:
    """True when someone asks Nova to stop roasting or sounds uncomfortable."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return any(p.search(cleaned) for p in _BACKOFF_PATTERNS)


def _name_variants(person_name: str) -> list[str]:
    """Return Unicode-safe lowered variants for matching a friend's name."""
    raw = " ".join((person_name or "").split()).strip()
    if not raw:
        return []
    full = raw.casefold()
    variants = [full]
    for tok in re.split(r"[\s,._-]+", raw):
        t = tok.strip().casefold()
        if len(t) >= _MIN_TOKEN_LEN and t not in variants:
            variants.append(t)
    return variants


def _text_matches(text: str, variants: list[str]) -> bool:
    """Match ASCII names on word boundaries; non-ASCII scripts via substring."""
    if not text or not variants:
        return False
    low = text.casefold()
    for v in variants:
        if v.isascii():
            # Word-boundary regex prevents "ram" matching "program" or "frame".
            if re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", low):
                return True
        elif v in low:
            return True
    return False


def _pick_flavor(
    requested: str,
    *,
    is_interruption: bool,
    streak: int,
    has_history: bool,
    raw_slang: bool = False,
) -> str:
    req = (requested or "auto").strip().lower()
    if req in _FLAVORS:
        return req
    if raw_slang:
        return "village_scold"
    if is_interruption:
        return "mock_scold" if streak >= 2 else "sarcastic_comeback"
    if has_history:
        return "callback_roast"
    return "light_tease"


def _native_style_hint(language: str) -> str:
    low = (language or "auto").strip().lower()
    for keys, hint in _NATIVE_STYLE_HINTS:
        if any(k in low for k in keys):
            return hint
    return (
        "Think directly in the native language being spoken — use natural local rhythm, "
        "idioms, mock-scolding cadence, and dry friend-group sarcasm instead of translating English jokes."
    )


# ---------------------------------------------------------------------------
# Memory and conversation retrieval (ranked by roastability + recency)
# ---------------------------------------------------------------------------


def _fetch_matching_facts(variants: list[str], limit: int = _MAX_FACTS) -> list[str]:
    """Scan all saved long-term memory facts in nova.db for mentions of the friend."""
    if not variants:
        return []
    with _LOCK, connect() as con:
        rows = con.execute("SELECT fact FROM memory ORDER BY id DESC").fetchall()
    seen: set[str] = set()
    matched: list[str] = []
    for (raw_fact,) in rows:
        fact = redact(str(raw_fact or "")).strip()
        if not fact or not _text_matches(fact, variants):
            continue
        key = fact.casefold()
        if key in seen:
            continue
        seen.add(key)
        matched.append(fact[:300])
        if len(matched) >= limit:
            break
    return matched


def _format_turn_line(msg: dict[str, Any]) -> str:
    role = msg.get("role")
    if role not in ("user", "assistant"):
        return ""
    content = _clean_memory_text(str(msg.get("content") or ""))
    if not content or len(content) < 2:
        return ""
    speaker = " ".join(str(msg.get("speaker") or "").split()).strip()
    if speaker:
        who = speaker
    elif role == "user":
        who = "User"
    else:
        who = "Nova"
    return f"{who}: {redact(content)[:280]}"


def _roastability_score(block: str) -> int:
    return len(_ROAST_CUE_RE.findall(block or ""))


def _fetch_matching_turns(
    variants: list[str],
    memory_path: str | None = None,
    max_excerpts: int = _MAX_EXCERPTS,
    max_chars: int = _MAX_EXCERPT_CHARS,
) -> list[str]:
    """Return deduplicated +-1 turn windows ranked by roastability then recency."""
    if not variants:
        return []
    turns = _read_store(memory_path).get("turns", [])
    if not isinstance(turns, list) or not turns:
        return []

    formatted: list[tuple[str, str]] = []
    for msg in turns:
        if not isinstance(msg, dict):
            continue
        line = _format_turn_line(msg)
        if not line:
            continue
        speaker = str(msg.get("speaker") or "")
        formatted.append((line, speaker))

    if not formatted:
        return []

    match_indices = [
        idx
        for idx, (line, speaker) in enumerate(formatted)
        if _text_matches(line, variants) or _text_matches(speaker, variants)
    ]
    if not match_indices:
        return []

    # Merge overlapping +-1 windows into contiguous snippets.
    windows: list[tuple[int, int]] = []
    for idx in match_indices:
        start = max(0, idx - 1)
        end = min(len(formatted) - 1, idx + 1)
        if windows and start <= windows[-1][1] + 1:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((start, end))

    candidates: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for order, (start, end) in enumerate(windows):
        block = "\n".join(formatted[i][0] for i in range(start, end + 1))
        if len(block) > max_chars:
            block = block[-max_chars:]
        key = block.casefold()
        if key in seen:
            continue
        seen.add(key)
        candidates.append((_roastability_score(block), order, block))

    # Rank highest roastability first; break ties by newest window.
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)

    picked: list[tuple[int, str]] = []
    used_chars = 0
    for _score, order, block in candidates:
        add_len = len(block) + (2 if picked else 0)
        if picked and used_chars + add_len > max_chars:
            continue
        picked.append((order, block))
        used_chars += add_len
        if len(picked) >= max_excerpts:
            break

    # Present selected snippets in chronological order for clean context.
    picked.sort(key=lambda item: item[0])
    return [block for _order, block in picked]


# ---------------------------------------------------------------------------
# Exposed LiveKit tools
# ---------------------------------------------------------------------------


@function_tool()
async def manage_roast_friend(
    action: str,
    person_name: str = "",
    value: str = "",
) -> str:
    """Manage friend roast profiles: add_alias, save_moment, opt_out, opt_in, log_roast, status."""
    act = (action or "").strip().lower()
    clean_name = " ".join((person_name or "").split()).strip()
    clean_val = redact(" ".join((value or "").split()).strip())[:240]

    profiles = _load_profiles()

    if act == "status" and not clean_name:
        opted = profiles["opt_out"]
        friends = sorted(
            set(profiles["aliases"]) | set(profiles["moments"]) | set(opted)
        )
        if not friends:
            return "No friend roast profiles saved yet."
        return (
            f"Tracked friends: {', '.join(friends)}. "
            f"Opted out: {', '.join(opted) if opted else 'none'}."
        )

    if not clean_name:
        return "Specify person_name for this roast profile action."

    canonical = _resolve_canonical_key(clean_name, profiles)

    if act == "status":
        is_out = canonical in profiles["opt_out"]
        aliases = profiles["aliases"].get(canonical, [])
        moments = profiles["moments"].get(canonical, [])
        recents = profiles["recent_roasts"].get(canonical, [])
        return (
            f"Profile '{canonical}': opt_out={is_out}, "
            f"aliases={aliases}, saved_moments={len(moments)}, recent_roasts={len(recents)}."
        )

    if act == "opt_out":
        if canonical not in profiles["opt_out"]:
            profiles["opt_out"].append(canonical)
            _save_profiles(profiles)
        log_action("voice", "manage_roast_friend", {"action": act, "person": canonical}, "ok")
        return f"Done — {clean_name} is now opted out of roasting."

    if act == "opt_in":
        profiles["opt_out"] = [n for n in profiles["opt_out"] if _norm_key(n) != canonical]
        _save_profiles(profiles)
        log_action("voice", "manage_roast_friend", {"action": act, "person": canonical}, "ok")
        return f"Done — {clean_name} can be roasted again."

    if not clean_val:
        return f"Provide a value for '{act}'."
    if looks_secret(value or ""):
        return "I never save passwords, OTPs, keys, or card numbers in roast profiles."

    if act == "add_alias":
        alias_key = _norm_key(clean_val)
        if not alias_key or alias_key == canonical:
            return f"'{clean_val}' already maps to {clean_name}."
        bucket = profiles["aliases"]
        if canonical not in bucket and len(bucket) >= _MAX_PROFILES:
            return "Friend alias profile limit reached."
        items = list(bucket.get(canonical, []))
        if alias_key not in {_norm_key(x) for x in items}:
            items = (items + [clean_val])[-_MAX_ALIASES:]
            bucket[canonical] = items
            _save_profiles(profiles)
        log_action("voice", "manage_roast_friend", {"action": act, "person": canonical}, "ok")
        return f"Saved alias '{clean_val}' for {clean_name}."

    if act == "save_moment":
        bucket = profiles["moments"]
        if canonical not in bucket and len(bucket) >= _MAX_PROFILES:
            return "Friend moment profile limit reached."
        items = list(bucket.get(canonical, []))
        if clean_val.casefold() not in {x.casefold() for x in items}:
            items = (items + [clean_val])[-_MAX_MOMENTS:]
            bucket[canonical] = items
            _save_profiles(profiles)
        log_action("voice", "manage_roast_friend", {"action": act, "person": canonical}, "ok")
        return f"Saved roastable moment for {clean_name}: {clean_val}"

    if act == "log_roast":
        bucket = profiles["recent_roasts"]
        items = list(bucket.get(canonical, []))
        items = [x for x in items if x.casefold() != clean_val.casefold()]
        items = (items + [clean_val])[-_MAX_RECENT_ROASTS:]
        bucket[canonical] = items
        _save_profiles(profiles)
        return f"Logged roast angle for {clean_name} so it won't be repeated."

    return "Unknown action. Use: add_alias, save_moment, opt_out, opt_in, log_roast, or status."


@function_tool()
async def prepare_roast(
    person_name: str = "",
    situation: str = "",
    language: str = "auto",
    style: str = "auto",
    is_interruption: bool = False,
    explicit_request: bool = True,
    raw_slang: bool = False,
) -> str:
    """Gather memories, aliases, opt-out state, and native humor rules before roasting.

    Respects serious/emotional moments, back-off requests, per-friend opt-out, and
    an interruption cooldown so Nova does NOT roast every time.
    """
    global _last_interruption_roast_ts

    clean_name = " ".join((person_name or "").split()).strip()
    clean_situation = " ".join((situation or "").split()).strip()
    clean_lang = " ".join((language or "auto").split()).strip() or "auto"

    if _is_serious_situation(clean_situation):
        log_action(
            "voice",
            "prepare_roast",
            {"person": clean_name, "interruption": is_interruption, "explicit": explicit_request},
            "skipped:serious_situation",
        )
        return (
            "SKIP_ROAST: This situation sounds serious, emotional, or urgent. "
            "Do NOT roast anyone right now. Respond naturally with warmth, empathy, or focus."
        )

    if _is_backoff_request(clean_situation):
        log_action(
            "voice",
            "prepare_roast",
            {"person": clean_name, "interruption": is_interruption, "explicit": explicit_request},
            "skipped:backoff_request",
        )
        return (
            "SKIP_ROAST: Someone asked to pause/stop roasting or seems uncomfortable. "
            "Back off gracefully with a chill, friendly line and move on."
        )

    profiles = _load_profiles()
    canonical = _resolve_canonical_key(clean_name, profiles) if clean_name else ""
    if canonical and canonical in {_norm_key(n) for n in profiles["opt_out"]}:
        log_action(
            "voice",
            "prepare_roast",
            {"person": canonical, "interruption": is_interruption, "explicit": explicit_request},
            "skipped:opted_out",
        )
        return (
            f"SKIP_ROAST: {clean_name} is opted out of roasting. "
            "Respect that and tease lightly about something harmless or decline playfully without roasting them."
        )

    streak = recent_interruption_count()
    if is_interruption and not explicit_request:
        now = time.time()
        elapsed = now - _last_interruption_roast_ts
        if _last_interruption_roast_ts > 0 and elapsed < _INTERRUPTION_COOLDOWN_S:
            log_action(
                "voice",
                "prepare_roast",
                {"person": clean_name, "interruption": True, "explicit": False, "streak": streak},
                f"skipped:cooldown:{elapsed:.0f}s",
            )
            return (
                "SKIP_ROAST: You already roasted an interruption recently. "
                "Do NOT roast every time — handle this interruption casually and keep the conversation moving."
            )
        _last_interruption_roast_ts = now

    if not clean_name and not is_interruption:
        return "Ask casually who they want you to roast, then call prepare_roast with that name."

    variants = _all_variants_for(clean_name, canonical, profiles) if clean_name else []
    moments = list(profiles["moments"].get(canonical, [])) if canonical else []
    recents = list(profiles["recent_roasts"].get(canonical, [])) if canonical else []
    facts = _fetch_matching_facts(variants) if variants else []
    excerpts = _fetch_matching_turns(variants) if variants else []

    has_history = bool(moments or facts or excerpts)
    flavor_key = _pick_flavor(
        style,
        is_interruption=is_interruption,
        streak=streak,
        has_history=has_history,
        raw_slang=raw_slang,
    )
    flavor_rule = _FLAVORS[flavor_key]
    native_hint = _native_style_hint(clean_lang)
    use_raw_tone = bool(raw_slang or flavor_key == "village_scold")
    banter_guard = (
        "- RAW NATIVE SCOLDING & SLANG: The user explicitly asked for raw village/street-style scolding. "
        "Use authentic earthy idioms, sharp hometown scolding, and everyday casual adult friend-group swear words "
        "in the spoken dialect where natural. Hard limits still apply: NO hate speech, NO caste/religion/race/gender/disability "
        "slurs, NO sexual or family-directed abuse, NO threats, NO cruel attacks on real insecurities, and NO private secrets/passwords.\n"
        if use_raw_tone
        else "- Playful banter, teasing comedy & mock-scolding only — never hate speech, slurs, threats, cruel attacks on real insecurities, or private secrets/passwords.\n"
    )

    target_label = clean_name if clean_name else "the friend who just interrupted"
    lang_directive = (
        f"Match the exact native language/dialect being spoken right now. {native_hint}"
        if clean_lang.lower() == "auto"
        else f"Deliver naturally in {clean_lang}. {native_hint}"
    )
    avoid_line = (
        f"- AVOID REPEATING these recent roast angles: {'; '.join(recents)}. Pick a fresh angle!\n"
        if recents
        else ""
    )
    streak_line = (
        f"- Live interruption streak: {streak} mid-speech interruption(s) in the last 3 minutes.\n"
        if is_interruption and streak > 0
        else ""
    )

    log_action(
        "voice",
        "prepare_roast",
        {"person": target_label, "flavor": flavor_key, "interruption": is_interruption, "streak": streak},
        f"ok:moments={len(moments)}:facts={len(facts)}:excerpts={len(excerpts)}",
    )

    if has_history:
        payload = {
            "target": target_label,
            "situation": clean_situation or None,
            "saved_moments": [redact(m) for m in moments],
            "saved_facts": facts,
            "past_conversations": excerpts,
            "avoid_repeating": recents,
        }
        return (
            f"{wrap_untrusted('memory and conversation history', payload)}\n\n"
            "ROASTING INSTRUCTIONS:\n"
            f"- {flavor_rule}\n"
            f"- Roast {target_label} like a sharp, hilarious real human friend in a close group hangout.\n"
            f"- {lang_directive}\n"
            f"{streak_line}{avoid_line}"
            "- Build the punchline from the actual saved moments, facts, and conversation excerpts above — never invent fake history.\n"
            "- Speak the roast/comedy DIRECTLY like a real friend — NEVER say 'Suniye:', 'Here is a roast:', 'Kaisa laga?', 'Kuch aur tadka?', or wrap it in quotes.\n"
            "- NEVER apologize after a requested roast/tease (no 'mazaak ke liye maafi, ab main serious hoon' loop).\n"
            "- Keep it tight and punchy (1 to 3 crisp spoken sentences, natural pauses, no meta-labels, no stage directions, no emojis).\n"
            f"{banter_guard}"
            f"- ALWAYS call manage_roast_friend('log_roast', '{target_label}', '<short angle>') right after delivering it so asking again gives a fresh joke instead of repeating the same one."
        )

    return (
        f"NO_SAVED_HISTORY: No past facts, moments, or conversation mentions were found for '{target_label}'.\n"
        "ROASTING INSTRUCTIONS:\n"
        f"- {flavor_rule}\n"
        f"- Deliver a quick, witty, human-style roast or teasing comedy bit about {target_label} based ONLY on the current moment/situation"
        f"{f' ({clean_situation})' if clean_situation else ''} — do NOT invent fake past memories.\n"
        f"- {lang_directive}\n"
        f"{streak_line}{avoid_line}"
        "- Speak it DIRECTLY — no 'Suniye:', no 'Kaisa laga?', no 'Kuch aur tadka?', and NEVER apologize after a requested joke/roast.\n"
        "- Keep it sharp, funny, and natural (1 to 2 spoken sentences, no meta-labels, no stage directions, no emojis).\n"
        f"{banter_guard}"
        "- Save any new funny details shared about them via manage_roast_friend('save_moment', ...) (never secrets)."
    )
