"""Real-time situational truth verification (Screen + Camera) for Nova.

Checks verifiable user claims about what they are doing right now instead of
trusting them blindly:
- Digital / laptop claims -> screen analysis (`Tools.screen_analyzer`).
- Physical / room / body / phone claims -> camera analysis (`Tools.camera_analysis`).
- Ambiguous claims (e.g. "I am studying") -> screen first (fast, no webcam flash);
  if screen is inconclusive, privacy-blocked, or unavailable, seamlessly switches
  to camera analysis.

Never accuses the user of lying unless a vision check explicitly returns
``VERDICT: CONTRADICTED``. Degrades honestly on privacy blocks or missing camera.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any, Callable, Dict, Optional

from livekit.agents import function_tool

logger = logging.getLogger("nova.truth_verifier")

_CLAIM_COOLDOWN_S = 12.0
_TOOL_SUPPRESS_WINDOW_S = 10.0
_CUE_TTL_S = 22.0

_COMMAND_PREFIX_RE = re.compile(
    r"^(?:(?:hey|ok|okay|nova|please)[,\s]+)*"
    r"(?:open|launch|close|start|stop|play|pause|resume|skip|next|previous|search|"
    r"find|list|show|scroll|click|type|write|press|set|cancel|delete|create|"
    r"send|call|remind|schedule|turn\s+(?:on|off)|switch\s+to|mute|unmute|"
    r"zoom|lock|clean|restart|shutdown|check\s+(?:my\s+)?(?:email|mail|inbox|weather|time))\b",
    re.I,
)

_QUESTION_PREFIX_RE = re.compile(
    r"^(?:what|who|when|where|why|how|which|can\s+you|could\s+you|would\s+you|"
    r"do\s+you|did\s+you|are\s+you|is\s+(?:it|there|this)|will\s+you|tell\s+me|"
    r"kya\s+tum|tum\s+kya|neenu\s+yenu)\b",
    re.I,
)

_ACTIVITY_QUESTION_RE = re.compile(
    r"(?:"
    # English
    r"\b(?:what\s+(?:are|r)\s+you\s+doing|what'?re\s+you\s+doing|whatcha\s+doing|"
    r"what\s+are\s+you\s+up\s+to|what'?s\s+on\s+your\s+screen|"
    r"are\s+you\s+(?:really\s+)?(?:studying|working|coding|playing|gaming|watching|"
    r"sleeping|eating|drinking|busy|resting|reading|listening|focusing|"
    r"on\s+your\s+phone|scrolling|paying\s+attention)|"
    r"did\s+you\s+(?:really\s+)?(?:close|stop|quit|finish|put\s+down)|"
    r"still\s+(?:playing|gaming|watching|scrolling|working|studying))\b|"
    # Hindi / Hinglish + Devanagari
    r"\b(?:kya\s+kar\s+rah[eia]|padh\s+rah[eia]|padhai\s+kar\s+rah[eia]|"
    r"kaam\s+kar\s+rah[eia]|khel\s+rah[eia]|dekh\s+rah[eia]|so\s+rah[eia]|"
    r"kha\s+rah[eia]|pi\s+rah[eia])\b|"
    r"(?:क्या\s+कर\s+रहे|क्या\s+कर\s+रही|पढ़\s+रहे|पढ़ाई\s+कर\s+रहे|काम\s+कर\s+रहे|खेल\s+रहे)|"
    # Kannada + script
    r"\b(?:yen\s+maadth?idd\w*|enu\s+maadt?idd\w*|oodth?idd\w*|kelasa\s+maadth?idd\w*|"
    r"aadth?idd\w*|nodth?idd\w*|malagidd\w*)\b|"
    r"(?:ಏನ್\s+ಮಾಡ್ತಿದ್ದ|ಏನು\s+ಮಾಡ್ತಿದ್ದ|ಓದ್ತಿದ್ದ|ಕೆಲಸ\s+ಮಾಡ್ತಿದ್ದ|ಆಡ್ತಿದ್ದ)"
    r")",
    re.I,
)

# Claims that are decisively verifiable via the laptop screen.
_SCREEN_CLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:i(?:'m|\s+am)?\s+(?:not\s+)?(?:just\s+)?(?:only\s+)?"
    r"(?:coding|programming|debugging|typing|browsing|googling|researching|"
    r"editing\s+(?:code|a\s+video|a\s+photo|slides|the\s+doc|document)|"
    r"fixing\s+(?:the\s+|a\s+)?(?:bug|error|code)|"
    r"writing\s+(?:code|an?\s+email|a\s+report|a\s+script)|"
    r"working\s+on\s+(?:my\s+|the\s+)?(?:code|project|repo|slides|presentation|excel|sheet|pdf|doc|document|website|assignment|app)|"
    r"reading\s+(?:a\s+|the\s+)?(?:pdf|doc|document|article|paper|documentation|emails?)|"
    r"watching\s+(?:a\s+|the\s+)?(?:lecture|tutorial|course|coding\s+video|youtube|netflix|movie|anime|video|stream)|"
    r"playing\s+(?:a\s+)?games?|gaming)|"
    r"(?:in|on)\s+(?:vs\s*code|vscode|pycharm|intellij|terminal|powershell|excel|word|powerpoint|chrome|browser|youtube|netflix|steam|discord|notepad|pdf)|"
    r"(?:already\s+|just\s+)?(?:closed|stopped|quit|exited)\s+(?:the\s+|my\s+)?(?:game|youtube|netflix|instagram|reddit|twitter|steam|browser|tab|video|movie|discord)|"
    r"(?:screen\s+is\s+(?:clean|empty|off|locked))|"
    r"(?:no\s+errors?\s+on\s+(?:my\s+)?screen)|"
    r"(?:not\s+on\s+(?:youtube|netflix|instagram|reddit|steam|twitter|twitch|discord|games?)))\b|"
    # Hindi / Hinglish + Devanagari
    r"\b(?:cod(?:e|ing)\s+kar\s+rah[aie]|vs\s*code\s+mein|pdf\s+padh\s+rah[aie]|"
    r"excel\s+pe\s+kaam|youtube\s+band|game\s+band|tab\s+band|band\s+kar\s+diya)\b|"
    r"(?:कोडिंग\s+कर\s+रहा|कोड\s+कर\s+रहा|बंद\s+कर\s+दिया|पीडीएफ\s+पढ़)|"
    # Kannada + script
    r"\b(?:coding\s+maadth?idd\w*|close\s+maadide|band\s+maadide|pdf\s+oodth?idd\w*)\b|"
    r"(?:ಕೋಡಿಂಗ್\s+ಮಾಡ್ತಿದ್ದ|ಕ್ಲೋಸ್\s+ಮಾಡಿದೆ|ಬಂದ್\s+ಮಾಡಿದೆ)"
    r")",
    re.I,
)

# Claims that are decisively verifiable via the webcam (physical / room / body / phone).
_CAMERA_CLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:(?:i(?:'m|\s+am)|i\s+just|i\s+already)\s+(?:not\s+)?(?:just\s+)?"
    r"(?:drinking\s+(?:water|coffee|tea|chai|juice|milk)|having\s+(?:water|tea|coffee|lunch|dinner|breakfast|snacks?|food)|"
    r"eating|sleeping|napping|awake|lying\s+(?:down|in\s+bed)|sitting\s+(?:at\s+my\s+desk|straight|here)|"
    r"standing|walking|exercising|working\s+out|stretching|"
    r"wearing\s+(?:glasses|spectacles|headphones|earphones|earbuds|a?\s*(?:cap|hat|jacket|hoodie|mask|shirt))|"
    r"holding\s+(?:a|an|my|the)\s+\w+|"
    r"alone|by\s+myself|with\s+(?:my\s+)?friends?|smiling|laughing|crying|"
    r"not\s+(?:using|on|holding|looking\s+at)\s+(?:my\s+)?phone|"
    r"on\s+(?:my\s+)?phone|scrolling\s+(?:on\s+)?(?:my\s+)?phone|"
    r"reading\s+(?:a\s+|my\s+)?(?:physical\s+|text\s*)?book|"
    r"writing\s+in\s+(?:a\s+|my\s+)?notebook|"
    r"away\s+from\s+(?:my\s+)?desk|back\s+at\s+(?:my\s+)?desk)|"
    r"(?:put\s+(?:my\s+)?phone\s+(?:down|away))|"
    r"(?:no\s+one(?:'s|\s+is)\s+here|nobody(?:'s|\s+is)\s+here)|"
    r"(?:my\s+(?:eyes\s+are\s+open|room\s+is\s+clean|desk\s+is\s+clean|lights?\s+(?:are|is)\s+(?:on|off))))\b|"
    # Hindi / Hinglish + Devanagari
    r"\b(?:paani\s+pi\s+rah[aie]|pani\s+pee\s+rah[aie]|khana\s+kha\s+rah[aie]|"
    r"so\s+nahi\s+rah[aie]|jaag\s+rah[aie]|akel[aei]\s+hoon|akela\s+hu|"
    r"phone\s+nahi\s+chala\s+rah[aie]|phone\s+rakh\s+diya|headphones?\s+pehn\w*|"
    r"chashma\s+pehn\w*)\b|"
    r"(?:पानी\s+पी\s+रहा|खाना\s+खा\s+रहा|अकेला\s+हूँ|अकेली\s+हूँ|फोन\s+नहीं\s+चला|फोन\s+रख\s+दिया|सो\s+नहीं\s+रहा)|"
    # Kannada + script
    r"\b(?:neeru\s+kudith?idd\w*|oota\s+maadth?idd\w*|malagilla|obba?ne?\s+iddini|"
    r"phone\s+(?:use\s+)?maadth?illa|phone\s+itth?ide)\b|"
    r"(?:ನೀರು\s+ಕುಡಿತಿದ್ದ|ಊಟ\s+ಮಾಡ್ತಿದ್ದ|ಮಲಗಿಲ್ಲ|ಒಬ್ಬನೇ\s+ಇದ್ದೀನಿ|ಫೋನ್\s+ನೋಡ್ತಿಲ್ಲ)"
    r")",
    re.I,
)

# Dual-context claims (could be on laptop OR off-screen -> check screen first, escalate to camera).
_BOTH_CLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:(?:i(?:'m|\s+am)|i\s+was|just|only)\s+(?:not\s+)?"
    r"(?:studying|revising|preparing\s+for\s+(?:my\s+|an?\s+)?exam|doing\s+(?:my\s+)?homework|"
    r"working|reading|writing\s+notes|taking\s+notes|making\s+notes|"
    r"doing\s+nothing|nothing|busy|resting|taking\s+a\s+break|on\s+a\s+break|"
    r"chilling|focusing|concentrating|paying\s+attention|being\s+productive|"
    r"not\s+distracted|not\s+playing|not\s+gaming|not\s+wasting\s+time|"
    r"studying\s+hard|working\s+hard)|"
    r"^\s*(?:studying|working|reading|nothing|just\s+studying|just\s+working|just\s+reading|"
    r"taking\s+a\s+break|resting|homework|revising)\s*[.!]?\s*$)\b|"
    # Hindi / Hinglish + Devanagari
    r"\b(?:padhai\s+kar\s+rah[aie]|padh\s+rah[aie]|kaam\s+kar\s+rah[aie]|"
    r"kuch\s+nahi(?:\s+kar\s+rah[aie])?|rest\s+kar\s+rah[aie]|break\s+le\s+rah[aie]|"
    r"notes\s+likh\s+rah[aie]|timepass\s+nahi|khel\s+nahi\s+rah[aie])\b|"
    r"(?:पढ़ाई\s+कर\s+रहा|पढ़ाई\s+कर\s+रही|पढ़\s+रहा|पढ़\s+रही|काम\s+कर\s+रहा|कुछ\s+नहीं|नोट्स\s+लिख\s+रहा)|"
    # Kannada + script
    r"\b(?:oodth?idd\w*|oodtha\s+idd\w*|study\s+maadth?idd\w*|kelasa\s+maadth?idd\w*|"
    r"yenu\s+illa|rest\s+maadth?idd\w*|notes\s+barith?idd\w*|aadth?illa)\b|"
    r"(?:ಓದ್ತಿದ್ದೀನಿ|ಓದ್ತಿದ್ದೇನೆ|ಕೆಲಸ\s+ಮಾಡ್ತಿದ್ದೀನಿ|ಏನೂ\s+ಇಲ್ಲ|ಆಡ್ತಿಲ್ಲ)"
    r")",
    re.I,
)

# Short negations / denials that often answer "Are you playing/watching/on your phone?"
_SHORT_DENIAL_RE = re.compile(
    r"^\s*(?:no|nope|nah|nahi|nahin|illa|not\s+at\s+all|i'?m\s+not|"
    r"no,?\s+i'?m\s+(?:not|\w+ing))\b",
    re.I,
)

_VERDICT_RE = re.compile(r"VERDICT\s*:\s*(CONTRADICTED|MATCHED|INCONCLUSIVE)", re.I)
_ACTUAL_RE = re.compile(r"ACTUAL\s*:\s*(.+)", re.I)
_REASON_RE = re.compile(r"REASON\s*:\s*(.+)", re.I)


def is_truth_check_enabled() -> bool:
    return os.getenv("NOVA_TRUTH_CHECK_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def is_truth_camera_enabled() -> bool:
    return os.getenv("NOVA_TRUTH_CAMERA_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _normalize_claim_key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9\u0900-\u097f\u0c80-\u0cff\s]+", " ", (text or "").lower()).split())


def is_activity_question(assistant_text: str) -> bool:
    """Return True if the assistant just asked what the user is doing / checked on them."""
    return bool(assistant_text and _ACTIVITY_QUESTION_RE.search(assistant_text))


def choose_verification_source(claim: str, last_assistant_text: str = "") -> str:
    """Choose the right human-like sense for a claim: 'screen', 'camera', or 'both'."""
    text = (claim or "").strip()
    if not text:
        return "both"
    has_screen = bool(_SCREEN_CLAIM_RE.search(text))
    has_camera = bool(_CAMERA_CLAIM_RE.search(text))
    if has_screen and has_camera:
        return "both"
    if has_camera:
        return "camera"
    if has_screen:
        return "screen"
    if _BOTH_CLAIM_RE.search(text):
        return "both"
    # Contextual fallback: check what the assistant just asked about.
    ctx = (last_assistant_text or "").lower()
    if any(
        w in ctx
        for w in (
            "water", "eat", "drink", "sleep", "phone", "headphone", "glasses",
            "desk", "alone", "room", "paani", "khana", "neeru", "oota",
        )
    ):
        return "camera"
    if any(
        w in ctx
        for w in ("screen", "youtube", "game", "tab", "code", "coding", "error", "pdf", "vs code", "laptop")
    ):
        return "screen"
    return "both"


def detect_verifiable_claim(text: str, last_assistant_text: str = "") -> Optional[Dict[str, str]]:
    """Detect if a user utterance makes a verifiable claim about what they are doing.

    Returns ``{"claim": str, "source": "screen"|"camera"|"both", "reason": str}`` or ``None``.
    """
    if not is_truth_check_enabled():
        return None
    clean = " ".join((text or "").split()).strip()
    if not clean or clean.lower() == "<noise>":
        return None
    if sum(1 for ch in clean if ch.isalnum()) < 3:
        return None
    if clean.endswith("?") or _QUESTION_PREFIX_RE.search(clean):
        return None
    if _COMMAND_PREFIX_RE.search(clean):
        return None

    has_explicit = bool(
        _SCREEN_CLAIM_RE.search(clean)
        or _CAMERA_CLAIM_RE.search(clean)
        or _BOTH_CLAIM_RE.search(clean)
    )
    asked = is_activity_question(last_assistant_text)

    if has_explicit:
        source = choose_verification_source(clean, last_assistant_text)
        return {
            "claim": clean,
            "source": source,
            "reason": "explicit_claim",
        }

    # Short direct answers right after "What are you doing?" / "Are you studying?" etc.
    if asked:
        words = clean.split()
        if len(words) <= 14 and (
            _SHORT_DENIAL_RE.match(clean)
            or re.search(r"\b\w+ing\b|\b(?:kar\s+rah|maadth?idd|oodth?idd|yes|yeah|yep|haan)\b", clean, re.I)
            or len(words) <= 4
        ):
            source = choose_verification_source(clean, last_assistant_text)
            return {
                "claim": clean,
                "source": source,
                "reason": "reply_to_activity_question",
            }
    return None


def _build_verify_prompt(claim: str, source_label: str, *, active_window: str = "", last_assistant_text: str = "") -> str:
    ctx_lines = [
        f"You are Nova's real-time lie-detector checking the user's {source_label}.",
        f'User claimed: "{claim}"',
    ]
    if last_assistant_text:
        ctx_lines.append(f'Previous assistant question: "{last_assistant_text[:180]}"')
    if active_window:
        ctx_lines.append(f'Active window title: "{active_window[:160]}"')

    if source_label == "screen":
        guidance = (
            "Judge strictly from what is visibly open on the laptop screen (and active window title). "
            "If the user claimed to be studying/working/coding/reading/not playing/closed YouTube, "
            "but the screen clearly shows a game, YouTube entertainment, Reels/Shorts, Netflix, movies, "
            "social media, or an unrelated distracting app, reply VERDICT: CONTRADICTED. "
            "If the screen clearly supports the claim (e.g., notes, textbook PDF, code editor, lecture, "
            "document, spreadsheet matching the claim), reply VERDICT: MATCHED. "
            "If the screen is blank, idle desktop, locked, or genuinely ambiguous (for example they might "
            "be studying on a physical book off-screen), reply VERDICT: INCONCLUSIVE."
        )
    else:
        guidance = (
            "Judge strictly from what is clearly visible in the webcam photo. "
            "Look at posture, gaze, hands, phone, book/notebook, bottle/cup, food, headphones, glasses, "
            "and people in view. "
            "If the camera clearly contradicts the user's claim (e.g., claimed studying but scrolling a phone "
            "or lying in bed; claimed drinking water but empty-handed; claimed alone but someone is clearly behind them), "
            "reply VERDICT: CONTRADICTED. "
            "If the camera clearly supports the claim, reply VERDICT: MATCHED. "
            "If the frame is dark, blurry, blocked, empty, or genuinely ambiguous, reply VERDICT: INCONCLUSIVE."
        )

    return (
        "\n".join(ctx_lines)
        + "\n"
        + guidance
        + "\n\nRespond strictly in this 3-line format (no markdown, no extra text):\n"
        "VERDICT: CONTRADICTED | MATCHED | INCONCLUSIVE\n"
        "ACTUAL: <5 to 12 plain words describing what you actually see>\n"
        "REASON: <one concise sentence>"
    )


def parse_verification_response(raw_text: str) -> Dict[str, str]:
    """Parse structured vision output safely; defaults to 'inconclusive' when unsure."""
    text = (raw_text or "").strip()
    if not text:
        return {"verdict": "inconclusive", "actual": "", "reason": "No vision response."}

    vm = _VERDICT_RE.search(text)
    verdict = vm.group(1).lower() if vm else "inconclusive"

    am = _ACTUAL_RE.search(text)
    actual = am.group(1).strip().rstrip(".") if am else ""

    rm = _REASON_RE.search(text)
    reason = rm.group(1).strip() if rm else ""

    if not actual and text:
        first_line = next((ln.strip() for ln in text.splitlines() if ln.strip() and not ln.upper().startswith("VERDICT:")), "")
        actual = first_line[:120].rstrip(".")
    return {"verdict": verdict, "actual": actual, "reason": reason}


def _format_verdict_text(result: Dict[str, Any]) -> str:
    """Turn a structured verification dict into crisp LLM guidance."""
    verdict = result.get("verdict", "inconclusive")
    source_used = result.get("source_used", "vision analysis")
    actual = result.get("actual", "").strip()
    claim = result.get("claim", "").strip()
    note = result.get("note", "").strip()

    if verdict == "contradicted":
        obs = actual or "something different"
        return (
            f"VERDICT: CONTRADICTED | SOURCE_USED: {source_used} | "
            f'USER_CLAIMED: "{claim}" | OBSERVED: {obs}\n'
            f"INSTRUCTION: You caught the user telling a lie! Call it out directly, naturally, "
            f"and playfully-firmly like a real human in the active conversation language. "
            f'Explicitly state that you checked by using {source_used} and what you actually saw '
            f'(for example: "You\'re telling me a lie. I have checked by using {source_used}, '
            f'you are {obs}."). Keep it to 1–2 short spoken sentences.'
        )
    if verdict == "matched":
        obs = actual or "matches what they said"
        return (
            f"VERDICT: MATCHED | SOURCE_USED: {source_used} | "
            f'USER_CLAIMED: "{claim}" | OBSERVED: {obs}\n'
            f"INSTRUCTION: The user appears honest. Acknowledge naturally in 1 short sentence "
            f"in the active conversation language (you may briefly note you checked via {source_used})."
        )
    detail = note or actual or "could not clearly confirm from the view"
    return (
        f"VERDICT: INCONCLUSIVE | SOURCE_USED: {source_used} | "
        f'USER_CLAIMED: "{claim}" | DETAIL: {detail}\n'
        "INSTRUCTION: You could NOT verify the claim with certainty. Do NOT accuse the user "
        "of lying and do NOT invent what you saw. Respond honestly and briefly."
    )


async def _default_screen_check(claim: str, last_assistant_text: str = "") -> Dict[str, Any]:
    from Tools.screen_analyzer import _analyzer as screen_analyzer

    # Peek active window metadata quickly inside analyze_detailed so Privacy Shield runs normally.
    active_win = ""
    try:
        from prompts import get_foreground_window_title

        active_win = get_foreground_window_title()
    except Exception:
        active_win = ""

    prompt = _build_verify_prompt(
        claim,
        "screen",
        active_window=active_win,
        last_assistant_text=last_assistant_text,
    )
    res = await screen_analyzer.analyze_detailed(
        query=prompt,
        show_ui=False,
        raw_prompt=True,
    )
    if not res.get("ok"):
        return {
            "verdict": "inconclusive",
            "actual": "",
            "reason": str(res.get("error") or "screen capture failed"),
            "ok": False,
            "privacy_blocked": False,
            "active_window": active_win,
        }
    if res.get("privacy_blocked") and res.get("provider") == "privacy_shield":
        return {
            "verdict": "inconclusive",
            "actual": "",
            "reason": "Privacy Shield blocked screen upload for a sensitive window.",
            "ok": False,
            "privacy_blocked": True,
            "active_window": str(res.get("active_window") or active_win),
        }
    parsed = parse_verification_response(str(res.get("analysis") or ""))
    parsed["ok"] = True
    parsed["privacy_blocked"] = bool(res.get("privacy_blocked"))
    parsed["active_window"] = str(res.get("active_window") or active_win)
    return parsed


async def _default_camera_check(claim: str, last_assistant_text: str = "") -> Dict[str, Any]:
    from Tools.camera_analysis import _analyzer as cam_analyzer

    if not is_truth_camera_enabled():
        return {
            "verdict": "inconclusive",
            "actual": "",
            "reason": "Camera verification is disabled.",
            "ok": False,
        }
    image_bytes = await cam_analyzer.camera.capture(ui=None)
    if not image_bytes:
        return {
            "verdict": "inconclusive",
            "actual": "",
            "reason": "Camera unavailable or permission denied.",
            "ok": False,
        }
    prompt = _build_verify_prompt(
        claim,
        "camera",
        last_assistant_text=last_assistant_text,
    )
    raw = await cam_analyzer.analyze(prompt, image_bytes, raw_prompt=True)
    if raw.lower().startswith(("camera vision requires", "openrouter camera vision error", "gemini camera vision error", "ollama error")):
        return {
            "verdict": "inconclusive",
            "actual": "",
            "reason": raw[:200],
            "ok": False,
        }
    parsed = parse_verification_response(raw)
    parsed["ok"] = True
    return parsed


class TruthVerifier:
    """Thread-safe real-time situational claim verifier with anti-duplicate guards."""

    def __init__(
        self,
        *,
        screen_check_fn: Optional[Callable[[str, str], Any]] = None,
        camera_check_fn: Optional[Callable[[str, str], Any]] = None,
        claim_cooldown_s: float = _CLAIM_COOLDOWN_S,
        cue_ttl_s: float = _CUE_TTL_S,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._screen_check = screen_check_fn or _default_screen_check
        self._camera_check = camera_check_fn or _default_camera_check
        self._claim_cooldown_s = float(claim_cooldown_s)
        self._cue_ttl_s = float(cue_ttl_s)
        self._time_fn = time_fn

        self._lock = threading.Lock()
        self._in_flight: bool = False
        self._last_verify_at: float = 0.0
        self._last_tool_verify_at: float = 0.0
        self._last_claim_key: str = ""
        self._last_result: Optional[Dict[str, Any]] = None
        self._active_cue: Optional[Dict[str, Any]] = None
        self._active_cue_at: float = 0.0

    def is_in_flight(self) -> bool:
        with self._lock:
            return self._in_flight

    def was_tool_verified_since(self, started_at: float) -> bool:
        with self._lock:
            return self._last_tool_verify_at >= started_at

    def should_skip_auto(self, claim: str) -> bool:
        now = self._time_fn()
        key = _normalize_claim_key(claim)
        with self._lock:
            if self._in_flight:
                return True
            if self._last_tool_verify_at and (now - self._last_tool_verify_at) < _TOOL_SUPPRESS_WINDOW_S:
                return True
            if key and key == self._last_claim_key and (now - self._last_verify_at) < self._claim_cooldown_s:
                return True
            return False

    def clear_cue(self) -> bool:
        with self._lock:
            had = self._active_cue is not None
            self._active_cue = None
            self._active_cue_at = 0.0
            return had

    def format_prompt_block(self) -> str:
        now = self._time_fn()
        with self._lock:
            cue = self._active_cue
            cue_at = self._active_cue_at
            if not cue:
                return ""
            if (now - cue_at) > self._cue_ttl_s:
                self._active_cue = None
                self._active_cue_at = 0.0
                return ""
            return "[TRUTH CHECK CUE]\n" + _format_verdict_text(cue)

    async def verify_claim(
        self,
        claim: str,
        source: str = "auto",
        last_assistant_text: str = "",
        *,
        force: bool = False,
        from_tool: bool = False,
        store_cue: bool = True,
    ) -> Dict[str, Any]:
        """Verify ``claim`` using screen analysis, camera analysis, or real-time switch."""
        clean_claim = " ".join((claim or "").split()).strip()
        if not clean_claim:
            return {
                "verdict": "inconclusive",
                "source_used": "none",
                "claim": "",
                "actual": "",
                "note": "No claim provided.",
                "text": _format_verdict_text(
                    {"verdict": "inconclusive", "source_used": "none", "claim": "", "note": "No claim provided."}
                ),
            }

        req_source = (source or "auto").strip().lower()
        if req_source not in ("auto", "screen", "camera", "both"):
            req_source = "auto"
        routed = (
            choose_verification_source(clean_claim, last_assistant_text)
            if req_source == "auto"
            else req_source
        )

        now = self._time_fn()
        key = _normalize_claim_key(clean_claim)
        with self._lock:
            if not force and self._in_flight:
                return {
                    "verdict": "inconclusive",
                    "source_used": "busy",
                    "claim": clean_claim,
                    "actual": "",
                    "note": "Verification already in progress.",
                    "skipped": True,
                }
            self._in_flight = True
            self._last_claim_key = key
            self._last_verify_at = now
            if from_tool:
                self._last_tool_verify_at = now

        try:
            screen_res: Optional[Dict[str, Any]] = None
            cam_res: Optional[Dict[str, Any]] = None

            if routed in ("screen", "both"):
                try:
                    screen_res = await self._screen_check(clean_claim, last_assistant_text)
                except Exception as exc:
                    logger.debug("Truth screen check failed: %s", exc)
                    screen_res = {"verdict": "inconclusive", "actual": "", "reason": str(exc), "ok": False}

            # Real-time situational switch:
            # - If routed == "camera", go straight to camera.
            # - If routed == "both" and screen was decisive (contradicted or matched), stop here (fast, no webcam flash).
            # - If routed == "both" and screen was inconclusive/blocked/failed, switch to camera analysis.
            need_camera = routed == "camera" or (
                routed == "both"
                and (screen_res is None or screen_res.get("verdict") == "inconclusive")
                and is_truth_camera_enabled()
            )
            if need_camera:
                try:
                    cam_res = await self._camera_check(clean_claim, last_assistant_text)
                except Exception as exc:
                    logger.debug("Truth camera check failed: %s", exc)
                    cam_res = {"verdict": "inconclusive", "actual": "", "reason": str(exc), "ok": False}

            result = self._merge_results(clean_claim, routed, screen_res, cam_res)
            result["text"] = _format_verdict_text(result)
            with self._lock:
                self._last_result = dict(result)
                self._last_verify_at = self._time_fn()
                if from_tool:
                    self._last_tool_verify_at = self._last_verify_at
                if store_cue and result.get("verdict") == "contradicted":
                    self._active_cue = dict(result)
                    self._active_cue_at = self._last_verify_at
            return result
        finally:
            with self._lock:
                self._in_flight = False

    @staticmethod
    def _merge_results(
        claim: str,
        routed: str,
        screen_res: Optional[Dict[str, Any]],
        cam_res: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        s_verdict = (screen_res or {}).get("verdict", "inconclusive")
        c_verdict = (cam_res or {}).get("verdict", "inconclusive")

        if s_verdict == "contradicted" and c_verdict == "contradicted":
            return {
                "verdict": "contradicted",
                "source_used": "screen and camera analysis",
                "routed": routed,
                "claim": claim,
                "actual": screen_res.get("actual") or cam_res.get("actual") or "",
                "reason": screen_res.get("reason") or cam_res.get("reason") or "",
            }
        if s_verdict == "contradicted":
            return {
                "verdict": "contradicted",
                "source_used": "screen analysis",
                "routed": routed,
                "claim": claim,
                "actual": (screen_res or {}).get("actual", ""),
                "reason": (screen_res or {}).get("reason", ""),
            }
        if c_verdict == "contradicted":
            return {
                "verdict": "contradicted",
                "source_used": "camera analysis",
                "routed": routed,
                "claim": claim,
                "actual": (cam_res or {}).get("actual", ""),
                "reason": (cam_res or {}).get("reason", ""),
            }
        if s_verdict == "matched" and c_verdict == "matched":
            return {
                "verdict": "matched",
                "source_used": "screen and camera analysis",
                "routed": routed,
                "claim": claim,
                "actual": (screen_res or {}).get("actual") or (cam_res or {}).get("actual") or "",
                "reason": (screen_res or {}).get("reason") or (cam_res or {}).get("reason") or "",
            }
        if s_verdict == "matched":
            return {
                "verdict": "matched",
                "source_used": "screen analysis",
                "routed": routed,
                "claim": claim,
                "actual": (screen_res or {}).get("actual", ""),
                "reason": (screen_res or {}).get("reason", ""),
            }
        if c_verdict == "matched":
            return {
                "verdict": "matched",
                "source_used": "camera analysis",
                "routed": routed,
                "claim": claim,
                "actual": (cam_res or {}).get("actual", ""),
                "reason": (cam_res or {}).get("reason", ""),
            }

        # Both inconclusive / blocked / unavailable.
        if screen_res is not None and cam_res is not None:
            src_used = "screen and camera analysis"
        elif screen_res is not None:
            src_used = "screen analysis"
        elif cam_res is not None:
            src_used = "camera analysis"
        else:
            src_used = "vision analysis"
        notes = [
            str(r.get("reason") or "").strip()
            for r in (screen_res, cam_res)
            if r and str(r.get("reason") or "").strip()
        ]
        return {
            "verdict": "inconclusive",
            "source_used": src_used,
            "routed": routed,
            "claim": claim,
            "actual": (screen_res or {}).get("actual") or (cam_res or {}).get("actual") or "",
            "note": "; ".join(notes)[:240] or "View was inconclusive.",
            "privacy_blocked": bool((screen_res or {}).get("privacy_blocked")),
        }


truth_verifier = TruthVerifier()


def format_truth_check_block() -> str:
    return truth_verifier.format_prompt_block()


def clear_truth_check() -> bool:
    return truth_verifier.clear_cue()


@function_tool()
async def verify_user_claim(claim: str, source: str = "auto") -> str:
    """Verify a concrete claim the USER made about what THEY are doing right now.

    ONLY call when the user explicitly claims a verifiable screen or physical state
    (e.g. "I am studying", "I closed YouTube", "I am drinking water").
    NEVER call for meta-questions about Nova's honesty or capabilities (e.g. "can you tell the truth?"),
    and NEVER invent a claim the user did not actually say.

    Automatically picks screen analysis, camera analysis, or switches from screen to camera
    depending on the situation.

    Args:
        claim: Exact verifiable claim the user just made.
        source: "auto" (recommended), "screen", "camera", or "both".
    """
    if not is_truth_check_enabled():
        return "Truth verification is currently disabled."
    # Identity claims ("I am Sachin", "you are Sachin") should use Voice ID, never slow screen analysis.
    if re.search(
        r"\b(?:i\s+am|i'?m|you\s+are|we\s+are\s+the\s+same|main\s+hi|hum\s+donon?\s+same)\b",
        (claim or "").strip(),
        re.I,
    ) and not re.search(
        r"\b(?:studying|reading|coding|working|playing|watching|eating|drinking|holding|sitting|closed|opened|sleeping)\b",
        (claim or "").strip(),
        re.I,
    ):
        return (
            "SKIP_TRUTH_CHECK: Identity claims are verified by Voice ID (voice_id_status), "
            "not screen or camera analysis. Answer naturally using Voice ID instead."
        )
    res = await truth_verifier.verify_claim(
        claim=claim,
        source=source,
        from_tool=True,
        store_cue=False,
    )
    return str(res.get("text") or "VERDICT: INCONCLUSIVE | Could not verify right now.")
