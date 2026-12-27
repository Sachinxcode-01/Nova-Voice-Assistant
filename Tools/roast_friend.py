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
import os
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
_AUTO_ROAST_DEFAULT_COOLDOWN_S = 45.0
_AUTO_ROAST_BACKOFF_PAUSE_S = 300.0
_AUTO_ROAST_TTL_S = 18.0
_last_interruption_roast_ts: float = 0.0
_interruption_times: deque[float] = deque(maxlen=20)
_last_auto_roast_ts: float = 0.0
_backoff_until_ts: float = 0.0
_active_auto_roast: dict[str, Any] | None = None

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
        r"aapu|niruthu|saaku|mathi|thama|para\s+ya|ya\s+basta)\b|"
        r"^\s*stop(?:[.,!?\s]+(?:it|please|bro|yaar|now|that))*[.!?]*\s*$",
        re.IGNORECASE,
    ),
)

_RELATIONSHIP_RE = re.compile(
    r"(?:\b(?:girlfriend|gf|ex[- ]?gf|ex[- ]?girlfriend|crush|dating|situationship|"
    r"relationship|romance|romantic|valentine|anniversary|proposal|propose|rejected|"
    r"friend[- ]?zone\w*|simping|simp|date\s+night|bandi|bhabhi|pyaar|pyar|"
    r"mohabbat|ishq|shaadi|shadi|patni|biwi|hudugi|preethi|prithi|love\s+life|"
    r"love\s+story|in\s+love|loves\s+\w+)\b|"
    r"गर्लफ्रेंड|क्रश|बंदी|भाभी|प्यार|मोहब्बत|इश्क|शादी|रिश्ता|प्रपोज|"
    r"ಹುಡುಗಿ|ಗರ್ಲ್‌ಫ್ರೆಂಡ್|ಗರ್ಲ್ಫ್ರೆಂಡ್|ಪ್ರೀತಿ|ಕ್ರಶ್|ಮದುವೆ)",
    re.IGNORECASE,
)

_ROAST_CUE_RE = re.compile(
    r"\b(?:always|never|promise\w*|fail\w*|late|lost|burn\w*|forgot|forget|"
    r"sleep\w*|slept|excuse\w*|flex\w*|brag\w*|pro|sorry|lied|lie|said|"
    r"crash\w*|broke|wrong|stuck|blame\w*|claim\w*|pretend\w*|noob|skill\s+issue|"
    r"pakka|jhoot\w*|kal\s+se|bhool\w*|so\s+gaya|har\s+gaya|haar|nahi\s+hua|"
    r"bhai|yaar|bro|lol|haha|lmao|rip|clown|drama)\b|!",
    re.IGNORECASE,
)

# Plain utility/task commands should stay helpful and crisp — never auto-roast them.
_PLAIN_TASK_RE = re.compile(
    r"^(?:(?:hey|ok|okay|nova|please)[,\s]+)*"
    r"(?:open|close|launch|search|google|play|pause|resume|stop|next|previous|"
    r"scroll|click|double\s+click|right\s+click|type|write|press|zoom|switch|"
    r"mute|unmute|volume|brightness|screenshot|screen\s*shot|lock|shutdown|"
    r"restart|sleep\s+pc|set\s+reminder|remind\s+me|weather|time|what\s+time|"
    r"check\s+email|read\s+screen|describe\s+screen|check\s+for\s+errors|"
    r"send\s+(?:email|message|whatsapp)|convert|merge|split|compress|download)\b",
    re.IGNORECASE,
)

_OWNER_THIRD_PERSON_RE = re.compile(
    r"(?:\b(?:your\s+(?:boss|owner|creator|master)|tera\s+(?:boss|malik|owner)|tere\s+(?:boss|malik|owner)|"
    r"tumhara\s+(?:boss|malik|owner)|ninna\s+(?:boss|owner|malik))\b|"
    r"तुम्हारा\s+(?:बॉस|मालिक|ओनर)|तेरा\s+(?:बॉस|मालिक|ओनर)|ನಿನ್ನ\s+(?:ಬಾಸ್|ಓನರ್))",
    re.IGNORECASE,
)

_INSULT_WORDS_RE = re.compile(
    r"(?:\b(?:idiot|stupid|dumb|loser|useless|trash|garbage|worst|pathetic|clown|joke|fake|"
    r"noob|moron|fool|jerk|sucks?|bad|worst|lazy|worthless|waste|cringe|arrogant|irritating|"
    r"bekar|bekaar|bewakoof|bevkoof|gadha|gadhe|pagal|nikamma|nikamme|nalla|nalli|bakwas|"
    r"kuch\s+nahi\s+aata|kachra|faltu|ghatiya|fattu|dhakkan|chutiya|harami|kamina|kamine|"
    r"ullu|waste\s+body|dadda|bewarsi|moorkha|luchha)\b|"
    r"बेकार|बेवकूफ|गधा|गधे|पागल|निकम्मा|निकम्मे|नल्ला|बकवास|कचरा|फालतू|घटिया|ढक्कन|उल्लू|"
    r"ಬೇವರ್ಸಿ|ದಡ್ಡ|ಮೂರ್ಖ|ವೇಸ್ಟ್|ಕೆಟ್ಟ|ಬೊಗಳೆ)",
    re.IGNORECASE,
)


def _current_boss_name() -> str:
    """Return the fixed Boss/Owner name without failing if group_speaker isn't ready."""
    try:
        from Tools.group_speaker import get_boss_name

        return get_boss_name()
    except Exception:
        return os.getenv("NOVA_OWNER", "Sachin").strip() or "Sachin"


def _is_insulting_owner(text: str, *, is_boss: bool) -> bool:
    """Detect when someone talks badly about or roasts the fixed Boss/Owner."""
    if not text or not _INSULT_WORDS_RE.search(text):
        return False
    # Always catch explicit third-person attacks ("your boss is an idiot", "tera malik bekar hai").
    if _OWNER_THIRD_PERSON_RE.search(text):
        return True
    boss_name = _current_boss_name()
    mentions_owner = bool(
        re.search(rf"\b{re.escape(boss_name)}\b", text, re.IGNORECASE)
        or re.search(r"\b(?:boss|owner)\b", text, re.IGNORECASE)
    )
    if not mentions_owner:
        return False
    # Do not treat the Boss joking about themselves as an attack, unless someone else speaks.
    if is_boss:
        return False
    return True


_AUTO_TRIGGER_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "boast",
        "sarcastic_comeback",
        re.compile(
            r"(?:\b(?:i(?:'m|\s+am)\s+(?:a\s+)?(?:pro|best|legend|king|god|genius|expert|unbeatable)|"
            r"easy\s+win|piece\s+of\s+cake|watch\s+me|i\s+never\s+lose|no\s+chance\s+i\s+lose|"
            r"too\s+good|main\s+(?:pro|best|king)\s+hoon|pakka\s+jeet\w*|kuch\s+nahi\s+hai\s+ye|"
            r"naanu\s+pro|ez\s+pz|flex\w*|brag\w*)\b|"
            r"मैं\s+(?:प्रो|बेस्ट|किंग|लीजेंड)|पक्का\s+जीत|कुछ\s+नहीं\s+है\s+ये|"
            r"ನಾನು\s+ಪ್ರೋ|ನಾನು\s+ಕಿಂಗ್|ಖಂಡಿತ\s+ಗೆಲ್ತೀನಿ)",
            re.IGNORECASE,
        ),
    ),
    (
        "excuse_or_late",
        "mock_scold",
        re.compile(
            r"(?:\b(?:i\s+forgot|forgot\s+again|i(?:'m|\s+am)\s+late|running\s+late|overslept|"
            r"alarm\s+didn'?t|my\s+phone\s+died|stuck\s+in\s+traffic|tomorrow\s+for\s+sure|"
            r"from\s+monday|starting\s+tomorrow|kal\s+se\s+pakka|monday\s+se|bhool\s+gaya|"
            r"bhool\s+gayi|late\s+ho\s+gaya|late\s+ho\s+gayi|so\s+gaya|so\s+gayi|"
            r"5\s+min(?:ute)?\s+aur|naale\s+inda|maretu\s+hode|alarm\s+illa|"
            r"traffic\s+tha|wasn'?t\s+my\s+fault|not\s+my\s+fault|meri\s+galti\s+nahi)\b|"
            r"कल\s+से\s+पक्का|भूल\s+गया|भूल\s+गई|लेट\s+हो\s+गया|लेट\s+हो\s+गई|सो\s+गया|सो\s+गई|"
            r"मेरी\s+गलती\s+नहीं|ट्रैफिक\s+था|5\s+मिनट\s+और|"
            r"ನಾಳೆ\s+ಇಂದ|ಮರೆತು\s+ಹೋದೆ|ಲೇಟ್\s+ಆಯ್ತು|ನಿದ್ರೆ\s+ಮಾಡಿದೆ|ನನ್ನ\s+ತಪ್ಪಲ್ಲ)",
            re.IGNORECASE,
        ),
    ),
    (
        "self_own_fail",
        "teasing_comedy",
        re.compile(
            r"(?:\b(?:burned\s+(?:it|dinner|food|maggi|toast|rice)|i\s+failed|failed\s+again|"
            r"lost\s+again|crashed\s+again|broke\s+it|locked\s+myself\s+out|wrong\s+chat|"
            r"sent\s+to\s+(?:the\s+)?wrong|dropped\s+my|skill\s+issue|noob|"
            r"haar\s+gaya|haar\s+gayi|har\s+gaya|jal\s+gaya|gir\s+gaya|gir\s+gayi|"
            r"barbaad|mess(?:ed)?\s+up|screwed\s+up|oops\s+i)\b|"
            r"हार\s+गया|हार\s+गई|जल\s+गया|गिर\s+गया|गिर\s+गई|फेल\s+हो\s+गया|बर्बाद|"
            r"ಸೋತೆ|ಸೋತು\s+ಹೋದೆ|ಬಿದ್ದು\s+ಹೋದೆ|ಫೇಲ್\s+ಆದೆ|ಸುಟ್ಟು\s+ಹೋಯ್ತು)",
            re.IGNORECASE,
        ),
    ),
    (
        "dramatic_claim",
        "sarcastic_comeback",
        re.compile(
            r"(?:\b(?:i\s+promise|trust\s+me\s+bro|i\s+swear|never\s+happened|"
            r"i\s+never\s+(?:do|did|lie)|kasam\s+se|bharosa\s+kar|jhoot\s+nahi|"
            r"sach\s+bol\s+rah[ai]|sullu\s+alla|nanna\s+mele\s+nambike)\b|"
            r"कसम\s+से|भरोसा\s+कर|झूठ\s+नहीं|सच\s+बोल\s+रहा|सच\s+बोल\s+रही|"
            r"ಸುಳ್ಳು\s+ಅಲ್ಲ|ನನ್ನ\s+ಮೇಲೆ\s+ನಂಬಿಕೆ|ಆಣೆ\s+ಮಾಡ್ತೀನಿ)",
            re.IGNORECASE,
        ),
    ),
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
        "VILLAGE SCOLD (fierce raw native 'gaav / halli / street' scolding): Go full savage, brutally honest, "
        "exasperated hometown elder or ruthless best-friend mode — sharp biting put-downs, earthy rustic metaphors, "
        "dramatic scolding rhythm, devastating rhetorical questions, blunt street-level insults about their brain, "
        "laziness, excuses, or fake confidence, and fierce native idioms that leave the room howling. "
        "Keep it strictly friend-group roasting — NO slurs (caste, religion, race, gender, disability), "
        "NO hate speech, NO threats, and NO sexual or family-directed abuse."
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
            "Use fierce, authentic desi & gaav-style friend-group scolding cadence (sharp taana, full-volume daant, "
            "'waah bhai waah', 'arey nikamme', 'nalla-berozgaar', 'bheja ghaas charne gaya hai kya', "
            "'akkal bech khayi kya', 'dhakkan', 'bewakoof', 'gadha', 'ullu ka pattha', 'chalta-phirta disaster', "
            "'laaj-sharam bech khayi kya', 'muft ki roti todne wala', 'shakal dekhi hai aur attitude dekho', "
            "'ye confidence kahan se laate ho') — ruthless comedic punch timing, NOT translated English jokes."
        ),
    ),
    (
        ("kannada",),
        (
            "Use fierce, authentic Kannada local/halli buddy-banter and sharp scolding cadence "
            "(exaggerated disbelief, 'yenappa ninna naataka', 'buddhi idya ninige', 'taledege yenu illa', "
            "'dodd dabba', 'daddan tara', 'moorkha', 'sullu bidappa', 'kelsa kade gamana illa', "
            "'aame ginta slow', 'neenu waste guru', 'yenu build-up guru ninadu', 'naachike aagilva') "
            "— earthy hometown punch timing, NOT literal English translation."
        ),
    ),
    (
        ("telugu",),
        (
            "Use fierce, natural Telugu village/local friend-group scolding and punch timing "
            "('enti ra idhi', 'nee moham', 'buddhi ledha neeku', 'burra undha ledha', 'waste fellow', "
            "'pichodi laaga', 'sollu aapu', 'overaction tagginchu', 'dabba rayudu', 'nee build-up chusthe', "
            "'chetha excuselu', 'oka pani kuda sarigga cheyalevu') — razor-sharp movie-reaction energy, "
            "NOT literal English translation."
        ),
    ),
    (
        ("tamil",),
        (
            "Use fierce, natural Tamil 'kalai' & local oor-style scolding rhythm "
            "('enna da idhu', 'arivu irukka unakku', 'mandaiyila onnum illaiya', 'loosu maadhiri', "
            "'vetti paya', 'sodhappal raja', 'summa scene podaatha', 'waste case', 'muttaal', "
            "'kathai adikkaatha', 'vekkama illaiya', 'over build-up') — brutal buddy sarcasm and hometown punchlines, "
            "NOT literal English translation."
        ),
    ),
    (
        ("malayalam",),
        (
            "Use fierce, natural Malayalam naadan/local troll and sharp buddy-scolding cadence "
            "('enthuvaaada ithu', 'buddhi ille', 'mandaa', 'veruthe thallalle', 'paavam clown', "
            "'oru kaaryavum sheriyakoola', 'nanam ille', 'scene motham kulamaakki', 'chali adikkalle') "
            "— exaggerated disbelief and relaxed ruthless hometown sarcasm, NOT literal English translation."
        ),
    ),
    (
        ("marathi",),
        (
            "Use fierce, authentic Marathi gaav/street friend-group scolding cadence "
            "('arey yedpat', 'dokyaat bhoosa ahe ka', 'murkh', 'naalayak', 'faaltu build-up nako', "
            "'laaj vaatte ka', 'bhongal kaam', 'ektach hawa') — punchy local sarcasm, NOT literal English translation."
        ),
    ),
    (
        ("bengali",),
        (
            "Use fierce, natural Bengali adda/local scolding cadence "
            "('tor mathay kichhu nei', 'gadha', 'boka', 'lajja kore na', 'ektu besi hoye jacche', "
            "'baje natok bondho kor', 'faaltu kotha') — razor-sharp witty sarcasm, NOT literal English translation."
        ),
    ),
    (
        ("punjabi",),
        (
            "Use fierce, energetic Punjabi pind/street friend-group scolding cadence "
            "('akkal ghaas charan gayi ae', 'o nikammeya', 'khote', 'vehla', 'sharam kar lai', "
            "'bakwas band kar', 'hawa ch udna band kar', 'jhootha') — loud hilarious timing, NOT literal English translation."
        ),
    ),
    (
        ("gujarati",),
        (
            "Use fierce, natural Gujarati friend-group scolding and taana cadence "
            "('tara magaj ma bhusu chhe ke shu', 'doba', 'mukh', 'faaltu vaato bandh kar', "
            "'sharam nathi aavti', 'ek number no vehlo') — punchy local humor, NOT literal English translation."
        ),
    ),
    (
        ("english",),
        (
            "Use savage, deadpan, ruthless close-friend roasting cadence — sharp put-downs like "
            "'walking L', 'zero survival instincts', 'absolute clown behavior', 'delusional', "
            "'built like a beta release', 'all confidence, zero RAM', 'pure audacity', 'embarrassing' "
            "— razor-sharp timing and biting irony."
        ),
    ),
    (
        ("spanish", "portuguese", "french"),
        (
            "Use fierce, natural native colloquial street/hometown banter, biting scolding, and ironic timing "
            "(exasperated disbelief, playful insults like 'cabeza hueca', 'payaso', 'qué vergüenza', "
            "'tonto', 'palhaço', 'ridicule', 'cerveau en pause') — NOT literal English translation."
        ),
    ),
)


# ---------------------------------------------------------------------------
# Interruption streak & cooldown helpers
# ---------------------------------------------------------------------------


def reset_roast_cooldown() -> None:
    """Reset interruption and auto-roast cooldowns/state (used by tests/new sessions)."""
    global _last_interruption_roast_ts, _last_auto_roast_ts, _backoff_until_ts, _active_auto_roast
    _last_interruption_roast_ts = 0.0
    _last_auto_roast_ts = 0.0
    _backoff_until_ts = 0.0
    _active_auto_roast = None
    _interruption_times.clear()


def clear_auto_roast() -> bool:
    """Clear the pending one-shot auto-roast cue; return True if one was active."""
    global _active_auto_roast
    had_cue = _active_auto_roast is not None
    _active_auto_roast = None
    return had_cue


def _auto_roast_cooldown_s() -> float:
    raw = os.getenv("NOVA_AUTO_ROAST_COOLDOWN_SEC", str(_AUTO_ROAST_DEFAULT_COOLDOWN_S)).strip()
    try:
        return max(10.0, min(600.0, float(raw)))
    except ValueError:
        return _AUTO_ROAST_DEFAULT_COOLDOWN_S


def _find_mentioned_tracked_friend(text: str, profiles: dict[str, Any]) -> str:
    """Find a tracked friend (canonical name or alias) mentioned in the current line."""
    if not text:
        return ""
    candidates = sorted(
        set(profiles.get("aliases", {})) | set(profiles.get("moments", {})) | set(profiles.get("opt_out", []))
    )
    for canonical in candidates:
        variants = _all_variants_for(canonical, canonical, profiles)
        if _text_matches(text, variants):
            return canonical
    return ""


_HEAVY_MOODS = frozenset({"heartbreak", "sad", "lonely", "anxious", "stressed", "angry", "frustrated"})


def evaluate_auto_roast(
    text: str,
    *,
    speaker_name: str = "",
    is_boss: bool = False,
    is_interruption: bool = False,
    language: str = "auto",
    mood: str = "",
    now: float | None = None,
) -> dict[str, Any] | None:
    """Analyze a live utterance and arm a one-shot situational roast cue if it fits.

    Returns the triggered cue dict or `None` when Nova should stay normal.
    """
    global _last_auto_roast_ts, _last_interruption_roast_ts, _backoff_until_ts, _active_auto_roast

    ts = time.time() if now is None else float(now)
    mode = get_auto_roast_mode()
    if mode == "off":
        _active_auto_roast = None
        return None

    clean = " ".join((text or "").split()).strip()
    if not clean and not is_interruption:
        return None

    # Safety gates always win.
    if _is_serious_situation(clean):
        _active_auto_roast = None
        return None
    if _is_backoff_request(clean):
        _active_auto_roast = None
        _backoff_until_ts = ts + _AUTO_ROAST_BACKOFF_PAUSE_S
        return None
    if ts < _backoff_until_ts:
        return None
    if not is_interruption and _PLAIN_TASK_RE.match(clean):
        return None

    defend_owner = (not is_interruption) and _is_insulting_owner(clean, is_boss=is_boss)
    # Respect unified banter_calibrator level (off suppresses auto-roasting; subtle softens tone).
    banter_level = "balanced"
    try:
        from Tools.banter_calibrator import banter_calibrator

        banter_level = banter_calibrator.get_banter_level()
    except Exception:
        banter_level = "balanced"
    if not defend_owner and banter_level == "off":
        _active_auto_roast = None
        return None
    # Never roast or mock-scold when the active mood is heavy/stressed (except loyal owner defense).
    if not defend_owner and (mood or "").strip().lower() in _HEAVY_MOODS:
        _active_auto_roast = None
        return None

    # Cooldown prevents spam — Nova picks moments like a real friend (defend_owner fires immediately).
    env_cooldown = os.getenv("NOVA_AUTO_ROAST_COOLDOWN_SEC", "").strip()
    default_cd = _AUTO_ROAST_MODE_COOLDOWNS.get(mode, _AUTO_ROAST_DEFAULT_COOLDOWN_S)
    cooldown_s = (
        _INTERRUPTION_COOLDOWN_S
        if is_interruption
        else (_auto_roast_cooldown_s() if env_cooldown else default_cd)
    )
    last_ts = _last_interruption_roast_ts if is_interruption else _last_auto_roast_ts
    if not defend_owner and last_ts > 0 and (ts - last_ts) < cooldown_s:
        return None

    profiles = _load_profiles()
    mentioned = _find_mentioned_tracked_friend(clean, profiles)
    # Never auto-roast or interruption-roast the owner/Boss (only roast everyone else).
    if is_boss and not mentioned and not defend_owner:
        _active_auto_roast = None
        return None
    raw_target = mentioned or " ".join((speaker_name or "").split()).strip()
    canonical = _resolve_canonical_key(raw_target, profiles) if raw_target else ""
    if not defend_owner and canonical and canonical in {_norm_key(n) for n in profiles["opt_out"]}:
        return None

    trigger = ""
    flavor_key = ""
    streak = recent_interruption_count(ts)

    if defend_owner:
        trigger = "defend_owner"
        flavor_key = "village_scold"
    elif is_interruption:
        trigger = "interruption"
        flavor_key = "mock_scold" if streak >= 2 else "sarcastic_comeback"
    else:
        for trig_name, trig_flavor, pat in _AUTO_TRIGGER_PATTERNS:
            if pat.search(clean):
                trigger = trig_name
                flavor_key = trig_flavor
                break

    variants = _all_variants_for(raw_target, canonical, profiles) if raw_target else []
    moments = list(profiles["moments"].get(canonical, []))[-3:] if canonical else []
    facts = _fetch_matching_facts(variants, limit=2) if variants else []
    recents = list(profiles["recent_roasts"].get(canonical, [])) if canonical else []

    # Callback trigger: tracked friend with real saved moments/facts + roastable cue in live turn.
    if not trigger and canonical and (moments or facts) and _ROAST_CUE_RE.search(clean):
        trigger = "memory_callback"
        flavor_key = "callback_roast"

    if not trigger:
        return None

    # Adjust flavor by active runtime mode while keeping Boss banter affectionate.
    if defend_owner:
        flavor_key = "village_scold"
    elif (mode == "chill" or banter_level == "subtle") and flavor_key in ("mock_scold", "village_scold"):
        flavor_key = "light_tease"
    elif mode == "savage" and not (is_boss and not mentioned):
        flavor_key = "village_scold" if trigger in ("excuse_or_late", "self_own_fail", "interruption") else flavor_key
    elif is_boss and not mentioned and flavor_key == "mock_scold":
        flavor_key = "teasing_comedy"

    target_label = ("the speaker" if defend_owner and is_boss else raw_target) or "the speaker"
    cue: dict[str, Any] = {
        "target": target_label,
        "canonical": canonical if not (defend_owner and is_boss) else "",
        "is_boss": False if defend_owner else bool(is_boss and not mentioned),
        "trigger": trigger,
        "flavor": flavor_key,
        "language": language or "auto",
        "utterance": redact(clean)[:180],
        "moments": [redact(m)[:160] for m in moments],
        "facts": facts,
        "avoid_repeating": recents,
        "streak": streak if is_interruption else 0,
        "expires_at": ts + _AUTO_ROAST_TTL_S,
    }
    _active_auto_roast = cue
    _last_auto_roast_ts = ts
    if is_interruption:
        _last_interruption_roast_ts = ts
    log_action(
        "voice",
        "auto_roast_trigger",
        {"target": target_label, "trigger": trigger, "flavor": flavor_key},
        "armed",
    )
    return dict(cue)


def format_auto_roast_block(now: float | None = None) -> str:
    """Return a concise one-shot prompt block for an active real-time roast cue."""
    global _active_auto_roast
    cue = _active_auto_roast
    if not cue:
        return ""
    ts = time.time() if now is None else float(now)
    if ts >= float(cue.get("expires_at", 0.0)):
        _active_auto_roast = None
        return ""

    flavor_rule = _FLAVORS.get(str(cue.get("flavor", "")), _FLAVORS["light_tease"])
    native_hint = _native_style_hint(str(cue.get("language", "auto")))
    target = str(cue.get("target") or "the speaker")
    boss_note = (
        " (DEFEND THE BOSS — someone talked badly about your Owner! Fire back HARD right now with a savage, razor-sharp comeback: flip it onto them — 'what about you, what are you even doing?' — in authentic raw friend-group roasting style.)"
        if cue.get("trigger") == "defend_owner"
        else " (Playful cheeky banter with the Boss — affectionate and sharp, never disrespectful.)"
        if cue.get("is_boss")
        else ""
    )
    lines = [
        "AUTO-ROAST CUE (THIS TURN ONLY — weave naturally into your reply, skip if the mood just turned serious):",
        f"- Target: {target}{boss_note} | Moment: {cue['trigger']}",
        f"- Style: {flavor_rule}",
        f"- Native Rhythm: {native_hint}",
    ]
    if cue.get("streak"):
        lines.append(f"- Interruption streak: {cue['streak']} cut-in(s) in the last 3 minutes.")
    if cue.get("utterance"):
        lines.append(f"- Trigger line (read-only): {cue['utterance']}")
    if cue.get("moments") or cue.get("facts"):
        mem_bits = [f"moment: {m}" for m in cue.get("moments", [])] + [
            f"fact: {f}" for f in cue.get("facts", [])
        ]
        lines.append(f"- Real memory callbacks (read-only, never invent extra facts): {' | '.join(mem_bits[:4])}")
    if cue.get("avoid_repeating"):
        lines.append(f"- Do NOT repeat these angles: {'; '.join(cue['avoid_repeating'])}")
    lines.append(
        "- Deliver ONE crisp, hilarious spoken line directly like a close friend — no intro ('Here is a roast:', "
        "'Kaisa laga?'), no apology loop, no hate speech/slurs/threats/secrets. Answer any real question briefly right after."
    )
    return "\n".join(lines)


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


_AUTO_ROAST_MODES = frozenset({"on", "off", "chill", "savage"})
_AUTO_ROAST_MODE_COOLDOWNS = {
    "on": _AUTO_ROAST_DEFAULT_COOLDOWN_S,
    "chill": 120.0,
    "savage": 20.0,
}


def _load_profiles() -> dict[str, Any]:
    raw = kv_get(_PROFILES_KV_KEY, "")
    base: dict[str, Any] = {
        "aliases": {},
        "opt_out": [],
        "moments": {},
        "recent_roasts": {},
        "auto_mode": "on",
    }
    if not raw:
        return base
    try:
        data = json.loads(raw)
    except ValueError:
        return base
    if not isinstance(data, dict):
        return base
    mode = str(data.get("auto_mode") or "on").strip().lower()
    return {
        "aliases": data.get("aliases") if isinstance(data.get("aliases"), dict) else {},
        "opt_out": data.get("opt_out") if isinstance(data.get("opt_out"), list) else [],
        "moments": data.get("moments") if isinstance(data.get("moments"), dict) else {},
        "recent_roasts": (
            data.get("recent_roasts")
            if isinstance(data.get("recent_roasts"), dict)
            else {}
        ),
        "auto_mode": mode if mode in _AUTO_ROAST_MODES else "on",
    }


def get_auto_roast_mode() -> str:
    """Return active runtime auto-roast mode: 'on' | 'off' | 'chill' | 'savage'."""
    if os.getenv("NOVA_AUTO_ROAST", "1").strip().lower() in ("0", "false", "no"):
        return "off"
    return str(_load_profiles().get("auto_mode") or "on")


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


def _extract_relationship_context(
    moments: list[str], facts: list[str], excerpts: list[str]
) -> list[str]:
    """Return deduplicated saved entries referencing a friend's girlfriend/relationship."""
    seen: set[str] = set()
    found: list[str] = []
    for item in (*moments, *facts, *excerpts):
        text = redact(str(item or "")).strip()
        if not text or not _RELATIONSHIP_RE.search(text):
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        found.append(text[:280])
        if len(found) >= 6:
            break
    return found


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
    """Manage friend roast profiles & auto-roast mode: add_alias, save_moment, opt_out, opt_in, log_roast, auto_on, auto_off, chill, savage, status."""
    act = (action or "").strip().lower()
    clean_name = " ".join((person_name or "").split()).strip()
    clean_val = redact(" ".join((value or "").split()).strip())[:240]

    profiles = _load_profiles()

    mode_map = {
        "auto_on": "on",
        "on": "on",
        "normal": "on",
        "auto_off": "off",
        "off": "off",
        "chill": "chill",
        "savage": "savage",
    }
    if act in mode_map:
        new_mode = mode_map[act]
        profiles["auto_mode"] = new_mode
        _save_profiles(profiles)
        if new_mode == "off":
            clear_auto_roast()
        log_action("voice", "manage_roast_friend", {"action": act, "mode": new_mode}, "ok")
        labels = {
            "on": "Auto-roast mode is ON (normal 45s cooldown, adapts to the conversation).",
            "off": "Auto-roast mode is OFF for now. Explicit 'roast <name>' requests still work.",
            "chill": "Auto-roast mode set to CHILL (lighter teasing, 2-minute cooldown).",
            "savage": "Auto-roast mode set to SAVAGE (fiercer native scolding, 20s cooldown; hard safety limits still active).",
        }
        return labels[new_mode]

    if act == "status" and not clean_name:
        opted = profiles["opt_out"]
        friends = sorted(
            set(profiles["aliases"]) | set(profiles["moments"]) | set(opted)
        )
        mode = get_auto_roast_mode()
        if not friends:
            return f"Auto-roast mode: {mode}. No friend roast profiles saved yet."
        return (
            f"Auto-roast mode: {mode}. Tracked friends: {', '.join(friends)}. "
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
    boss_name = _current_boss_name()
    boss_norm = _norm_key(boss_name)
    name_norm = _norm_key(clean_name)
    if (name_norm and name_norm in {boss_norm, "boss", "owner"}) or (
        canonical and canonical == boss_norm
    ):
        log_action(
            "voice",
            "prepare_roast",
            {"person": clean_name or boss_name, "interruption": is_interruption, "explicit": explicit_request},
            "skipped:boss_protected",
        )
        return (
            f"SKIP_ROAST: Never roast {boss_name} (the Boss/owner). "
            "Only friends and guests can be roasted — respond warmly and respectfully instead."
        )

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
        relationship_context = _extract_relationship_context(moments, facts, excerpts)
        payload = {
            "target": target_label,
            "situation": clean_situation or None,
            "saved_moments": [redact(m) for m in moments],
            "saved_facts": facts,
            "past_conversations": excerpts,
            "avoid_repeating": recents,
        }
        if relationship_context:
            payload["relationship_context"] = relationship_context
        relationship_line = (
            "- GIRLFRIEND / RELATIONSHIP ANGLE: Incorporate the saved girlfriend/relationship details from "
            "`relationship_context` into the roast naturally — tease ONLY the friend about their simping, excuses, "
            "texting, or love-life drama. NEVER insult, demean, or make sexual/abusive jokes about the girlfriend or family.\n"
            if relationship_context
            else ""
        )
        return (
            f"{wrap_untrusted('memory and conversation history', payload)}\n\n"
            "ROASTING INSTRUCTIONS:\n"
            f"- {flavor_rule}\n"
            f"- Roast {target_label} like a sharp, hilarious real human friend in a close group hangout.\n"
            f"- {lang_directive}\n"
            f"{streak_line}{avoid_line}{relationship_line}"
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
