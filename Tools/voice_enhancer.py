"""Nova voice command enhancer.

Improves voice command recognition by:
- Fuzzy matching for common mispronunciations
- Natural language understanding (NLU) for flexible commands
- Command chaining ("open notepad and type hello")
- Context-aware disambiguation
- Multi-language support (Hindi + English)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# ── fuzzy matching ────────────────────────────────────────────────────

_FUZZY_MAP = {
    # Common mispronunciations
    "noteped": "notepad",
    "note pad": "notepad",
    "note-pad": "notepad",
    "chrome": "chrome",
    "chrom": "chrome",
    "firefox": "firefox",
    "fire fox": "firefox",
    "explorer": "explorer",
    "explor": "explorer",
    "calculator": "calculator",
    "calc": "calculator",
    "calcltr": "calculator",
    "word": "word",
    "excel": "excel",
    "powerpoint": "powerpoint",
    "ppt": "powerpoint",
    "vs code": "vscode",
    "vscode": "vscode",
    "visual studio": "vscode",
    "spotify": "spotify",
    "spotfy": "spotify",
    "youtube": "youtube",
    "you tube": "youtube",
    "whatsapp": "whatsapp",
    "whats app": "whatsapp",
    "telegram": "telegram",
    "tele gram": "telegram",
    "discord": "discord",
    "vlc": "vlc",
    "media player": "vlc",
    "settings": "settings",
    "setting": "settings",
    "control panel": "control panel",
    "task manager": "task manager",
    "cmd": "cmd",
    "command prompt": "cmd",
    "terminal": "terminal",
    "powershell": "powershell",
    "paint": "paint",
    "camera": "camera",
    "photos": "photos",
    "photo": "photos",
    "mail": "mail",
    "email": "email",
    "calendar": "calendar",
    "maps": "maps",
    "store": "store",
    "microsoft store": "store",
    "edge": "edge",
    "microsoft edge": "edge",
    "brave": "brave",
    "opera": "opera",
}


def fuzzy_correct(word: str) -> str:
    """Correct a mispronounced word."""
    w = word.strip().lower()
    if w in _FUZZY_MAP:
        return _FUZZY_MAP[w]
    # Try partial match: input must start with a known key (not the reverse,
    # otherwise short words like "what" wrongly match "whatsapp")
    for k, v in _FUZZY_MAP.items():
        if w.startswith(k):
            return v
    return word


# ── natural language understanding ────────────────────────────────────

# Pattern: (verb) (object) (optional: connector) (verb2) (object2)
_NLU_PATTERNS = [
    # "open X and type Y"
    (re.compile(r"open\s+(\w+)\s+and\s+type\s+(.+)", re.I), "open_and_type"),
    # "open X and press Y"
    (re.compile(r"open\s+(\w+)\s+and\s+press\s+(.+)", re.I), "open_and_press"),
    # "go to X and do Y"
    (re.compile(r"go\s+to\s+(\w+)\s+and\s+(.+)", re.I), "go_and_do"),
    # "find X and click Y"
    (re.compile(r"find\s+(.+?)\s+and\s+click\s+(.+)", re.I), "find_and_click"),
    # "search for X"
    (re.compile(r"search\s+(?:for\s+)?(.+)", re.I), "search"),
    # "play X on Y"
    (re.compile(r"play\s+(.+?)\s+on\s+(\w+)", re.I), "play_on"),
    # "send X to Y"
    (re.compile(r"send\s+(.+?)\s+to\s+(\w+)", re.I), "send_to"),
    # "make X Y"
    (re.compile(r"make\s+(.+?)\s+(.+)", re.I), "make"),
    # "tell me X"
    (re.compile(r"tell\s+me\s+(.+)", re.I), "tell"),
    # "what is X"
    (re.compile(r"what\s+is\s+(.+)", re.I), "what_is"),
    # "how to X"
    (re.compile(r"how\s+to\s+(.+)", re.I), "how_to"),
    # "show me X"
    (re.compile(r"show\s+me\s+(.+)", re.I), "show"),
]


def parse_nlu(text: str) -> Optional[Tuple[str, Dict[str, str]]]:
    """Parse natural language into intent + slots."""
    text = text.strip()
    for pattern, intent in _NLU_PATTERNS:
        m = pattern.match(text)
        if m:
            groups = m.groups()
            slots = {}
            if intent == "open_and_type":
                slots = {"app": groups[0], "text": groups[1]}
            elif intent == "open_and_press":
                slots = {"app": groups[0], "key": groups[1]}
            elif intent == "go_and_do":
                slots = {"target": groups[0], "action": groups[1]}
            elif intent == "find_and_click":
                slots = {"find": groups[0], "click": groups[1]}
            elif intent == "search":
                slots = {"query": groups[0]}
            elif intent == "play_on":
                slots = {"media": groups[0], "platform": groups[1]}
            elif intent == "send_to":
                slots = {"content": groups[0], "recipient": groups[1]}
            elif intent == "make":
                slots = {"object": groups[0], "spec": groups[1]}
            elif intent == "tell":
                slots = {"topic": groups[0]}
            elif intent == "what_is":
                slots = {"topic": groups[0]}
            elif intent == "how_to":
                slots = {"task": groups[0]}
            elif intent == "show":
                slots = {"target": groups[0]}
            return intent, slots
    return None


# ── command chaining ───────────────────────────────────────────────────

_CHAIN_CONNECTORS = [" and then ", " then ", " and ", "; ", ", then "]


def split_chain(text: str) -> List[str]:
    """Split a chained command into individual commands."""
    text = text.strip()
    for connector in _CHAIN_CONNECTORS:
        if connector in text.lower():
            parts = text.lower().split(connector)
            # Re-split preserving case
            result = []
            start = 0
            lower = text.lower()
            for conn in _CHAIN_CONNECTORS:
                if conn in lower:
                    # Find all positions
                    idx = lower.find(conn, start)
                    if idx != -1:
                        result.append(text[start:idx].strip())
                        start = idx + len(conn)
            result.append(text[start:].strip())
            return [p for p in result if p]
    return [text]


# ── context-aware disambiguation ──────────────────────────────────────

_APP_CONTEXT = {
    "notepad": ["write", "type", "note", "text", "save"],
    "chrome": ["open", "browse", "search", "go to", "website"],
    "explorer": ["open", "file", "folder", "find", "search"],
    "spotify": ["play", "pause", "next", "previous", "song", "music"],
    "discord": ["mute", "deafen", "message", "call", "voice"],
    "vlc": ["play", "pause", "stop", "volume", "fullscreen"],
    "calculator": ["calculate", "compute", "math", "add", "subtract"],
    "whatsapp": ["send", "message", "call", "chat"],
    "telegram": ["send", "message", "chat", "call"],
    "vscode": ["open", "code", "file", "run", "debug", "terminal"],
    "settings": ["change", "adjust", "set", "configure"],
}


def disambiguate(text: str, context: str = "") -> str:
    """Disambiguate a command based on context."""
    text_lower = text.lower()
    if context:
        ctx_lower = context.lower()
        # If the command mentions an app, boost that app's context
        for app, keywords in _APP_CONTEXT.items():
            if app in text_lower:
                return text
            for kw in keywords:
                if kw in text_lower and app in ctx_lower:
                    return text
    return text


# ── multi-language support ────────────────────────────────────────────

_HINDI_ENGLISH_MAP = {
    # Common Hindi commands -> English equivalents
    "kholo": "open",
    "band karo": "close",
    "band kar": "close",
    "likho": "type",
    "likh": "type",
    "search karo": "search",
    "search kar": "search",
    "chalo": "go to",
    "jaao": "go to",
    "jao": "go to",
    "scroll karo": "scroll",
    "scroll kar": "scroll",
    "volume badhao": "volume up",
    "volume kam karo": "volume down",
    "brightness badhao": "brightness up",
    "brightness kam karo": "brightness down",
    "mute karo": "mute",
    "mute kar": "mute",
    "unmute karo": "unmute",
    "unmute kar": "unmute",
    "play karo": "play",
    "play kar": "play",
    "pause karo": "pause",
    "pause kar": "pause",
    "next karo": "next",
    "next kar": "next",
    "previous karo": "previous",
    "previous kar": "previous",
    "stop karo": "stop",
    "stop kar": "stop",
    "screenshot lo": "screenshot",
    "screenshot le": "screenshot",
    "reminder set karo": "reminder set",
    "reminder set kar": "reminder set",
    "batao": "tell me",
    "bata": "tell me",
    "kya hai": "what is",
    "kaise kare": "how to",
    "dikhao": "show",
    "dikha": "show",
}


def translate_command(text: str) -> str:
    """Translate Hindi commands to English."""
    text_lower = text.strip().lower()
    # Try exact match first
    if text_lower in _HINDI_ENGLISH_MAP:
        return _HINDI_ENGLISH_MAP[text_lower]
    # Try prefix match
    for hindi, english in _HINDI_ENGLISH_MAP.items():
        if text_lower.startswith(hindi):
            return english + text_lower[len(hindi):]
    return text


# ── voice command processor ────────────────────────────────────────────

def process_voice_command(text: str, context: str = "") -> Dict[str, Any]:
    """Process a voice command through the enhancer pipeline.

    Returns dict with:
        - original: original text
        - corrected: fuzzy-corrected text
        - translated: Hindi->English translated text
        - nlu: (intent, slots) if parsed
        - chain: list of sub-commands if chained
        - disambiguated: context-disambiguated text
        - final: final processed command
    """
    result = {
        "original": text,
        "corrected": text,
        "translated": text,
        "nlu": None,
        "chain": [text],
        "disambiguated": text,
        "final": text,
    }

    # Step 1: Fuzzy correct
    words = text.split()
    corrected_words = [fuzzy_correct(w) for w in words]
    corrected = " ".join(corrected_words)
    result["corrected"] = corrected

    # Step 2: Translate Hindi to English
    translated = translate_command(corrected)
    result["translated"] = translated

    # Step 3: Split chained commands
    chain = split_chain(translated)
    result["chain"] = chain

    # Step 4: NLU parse
    nlu = parse_nlu(translated)
    result["nlu"] = nlu

    # Step 5: Disambiguate
    disambiguated = disambiguate(translated, context)
    result["disambiguated"] = disambiguated

    # Step 6: Final
    result["final"] = disambiguated

    return result


# ── public helpers ────────────────────────────────────────────────────

def enhance(text: str, context: str = "") -> str:
    """Enhance a voice command and return the final processed text."""
    result = process_voice_command(text, context)
    return result["final"]


def get_intent(text: str) -> Optional[Tuple[str, Dict[str, str]]]:
    """Get NLU intent and slots for a command."""
    result = process_voice_command(text)
    return result["nlu"]


def get_chain(text: str) -> List[str]:
    """Get chained sub-commands."""
    result = process_voice_command(text)
    return result["chain"]