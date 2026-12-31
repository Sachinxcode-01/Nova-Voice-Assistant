"""Group 2 Companion & Personalization tools for Nova:
- Mood-aware check-ins (work streak & late-night awareness with cooldown)
- Voice Macro / Routine Builder (named desktop routines stored in nova_store)
- Interactive Language / Interview Coach (logs sessions/scores in student_progeess)
"""

from __future__ import annotations

import json
import re
import time
import webbrowser
from datetime import datetime
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import (
    kv_get,
    kv_set,
    log_action,
    looks_secret,
    recent_actions,
    redact,
)

_ROUTINES_KV_KEY = "nova_routines_v1"
_CARE_NOTES_KV_KEY = "nova_care_notes_v1"
_MEAL_CARE_KV_KEY = "nova_meal_care_v1"
_STREAK_STATE: dict[str, Any] = {
    "started_at": time.monotonic(),
    "last_checkin_at": 0.0,
}

_CHECKIN_COOLDOWN_S = 2700.0  # 45 min cooldown so Nova never nags.
_CARE_NOTE_TTL_S = 36 * 3600.0  # 36 h window for health/event follow-ups.
_CARE_NOTE_MIN_AGE_S = 900.0  # Wait 15 min before following up naturally.
_CARE_NOTE_MAX = 10

_CARE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "health",
        "Check in warmly on how they're feeling physically and whether they got rest or water.",
        re.compile(
            r"(?:\b(?:headache|migraine|fever|cold|cough|flu|sick|unwell|ill|"
            r"stomach\s*(?:ache|pain|hurts?)|body\s*(?:ache|pain)|back\s*pain|"
            r"chest\s*pain|throat\s*(?:pain|hurts?)|sore\s*throat|dizzy|nausea|"
            r"vomit(?:ing)?|eye\s*strain|eyes?\s*hurt(?:ing)?|doctor|hospital|injured|"
            r"pain\s+in\s+my|"
            r"sir\s*dard|sar\s*dard|bukhar|bukhaar|zukam|zukaam|khansi|bimar|beemar|"
            r"tabiyat\s*(?:kharab|theek\s*nahi)|pet\s*dard|aankh\w*\s*dard|chakk?ar|"
            r"tale\s*novu|thale\s*novu|jwara|kemmu|shardi|hott?e\s*novu|hushar\s*illa)\b|"
            r"(?:सिर\s*दर्द|बुखार|जुकाम|खांसी|बीमार|तबीयत\s*खराब|पेट\s*दर्द|आंख\w*\s*दर्द|"
            r"ತಲೆನೋವು|ಜ್ವರ|ಕೆಮ್ಮು|ಶೀತ|ಹೊಟ್ಟೆ\s*ನೋವು|ಹುಷಾರಿಲ್ಲ))",
            re.IGNORECASE,
        ),
    ),
    (
        "sleep",
        "Ask gently if they managed to get any rest or sleep since they sounded exhausted.",
        re.compile(
            r"(?:\b(?:didn'?t\s+sleep|haven'?t\s+slept|no\s+sleep|can'?t\s+sleep|"
            r"couldn'?t\s+sleep|barely\s+slept|all[- ]nighter|insomnia|slept\s+(?:so\s+)?late|"
            r"awake\s+all\s+night|so\s+sleepy|"
            r"neend\s*nahi|so\s*nahi\s*pay|raat\s*bhar\s*jag|"
            r"nidde\s*(?:bar|illa|maad)|malag\s*illa)\b|"
            r"(?:नींद\s*नहीं|सो\s*नहीं\s*पा|रात\s*भर\s*जाग|ನಿದ್ದೆ\s*ಬರ್ತಿಲ್ಲ|ನಿದ್ದೆ\s*ಇಲ್ಲ))",
            re.IGNORECASE,
        ),
    ),
    (
        "meal",
        "Gently ask if they got a chance to eat something proper yet — no lecturing.",
        re.compile(
            r"(?:\b(?:haven'?t\s+eaten|didn'?t\s+eat|forgot\s+to\s+eat|skipped\s+(?:lunch|dinner|breakfast|meal)|"
            r"so\s+hungry|starving|no\s+time\s+to\s+eat|"
            r"khana\s*nahi\s*khay|bhookh?\s*lag|lunch\s*nahi|dinner\s*nahi|"
            r"oota\s*(?:aag|maad)?\s*illa|hasivu|hasivagide)\b|"
            r"(?:खाना\s*नहीं\s*खाया|भूख\s*लग|ಊಟ\s*ಆಗಿಲ್ಲ|ಊಟ\s*ಮಾಡಿಲ್ಲ|ಹಸಿವು))",
            re.IGNORECASE,
        ),
    ),
    (
        "big_moment",
        "Ask warmly how their important event went or offer calm encouragement if it's still ahead.",
        re.compile(
            r"(?:\b(?:exam\s+tomorrow|have\s+an?\s+exam|interview\s+tomorrow|big\s+interview|"
            r"presentation\s+tomorrow|viva\s+tomorrow|surgery|doctor'?s?\s+appointment|"
            r"results?\s+(?:coming|tomorrow|today)|"
            r"kal\s+(?:exam|interview|paper|test|viva)|aaj\s+(?:exam|interview|result)|"
            r"naale\s+(?:exam|interview)|ivattu\s+(?:exam|interview))\b|"
            r"(?:कल\s*(?:एग्जाम|परीक्षा|इंटरव्यू)|ನಾಳೆ\s*(?:ಪರೀಕ್ಷೆ|ಇಂಟರ್ವ್ಯೂ)))",
            re.IGNORECASE,
        ),
    ),
    (
        "personal",
        "Check in gently and empathetically — remind them you care and are here if they want to talk.",
        re.compile(
            r"(?:\b(?:had\s+a\s+fight|argued\s+with|fight\s+with|parents\s+scolded|"
            r"family\s+problem|broke\s+down|rough\s+night|"
            r"jhagda\s+ho|ladaai\s+ho|ghar\s+mein\s+tension|"
            r"jagalavagide|maneli\s+tension)\b|"
            r"(?:झगड़ा\s*हो|लड़ाई\s*हो|घर\s*में\s*टेंशन|ಜಗಳ|ಮನೆಯಲ್ಲಿ\s*ಟೆನ್ಶನ್))",
            re.IGNORECASE,
        ),
    ),
)

_CARE_NEG_RE = re.compile(
    r"(?:\b(?:no|not|never|didn'?t\s+have|don'?t\s+have|gone|better\s+now|cured|recovered|"
    r"no\s+more|nahi|nahin|theek\s+ho|illa)\b|नहीं|ठीक\s*हो|ಇಲ್ಲ)",
    re.IGNORECASE,
)


# =============================================================================
# 1. MOOD-AWARE CHECK-INS
# =============================================================================


def _evaluate_checkin(
    session_minutes: int = 0, hour: int | None = None
) -> dict[str, Any]:
    now_hour = datetime.now().hour if hour is None else int(hour)
    elapsed_min = (
        session_minutes
        if session_minutes > 0
        else int((time.monotonic() - _STREAK_STATE["started_at"]) // 60)
    )
    is_late = 0 <= now_hour < 5
    long_streak = elapsed_min >= 90

    if is_late and long_streak:
        return {
            "should_check_in": True,
            "reason": "late_night_and_long_streak",
            "minutes": elapsed_min,
            "suggestion": (
                f"It's past midnight and you've been going for about {elapsed_min} minutes. "
                "Want to wrap up soon, grab some water, or have me sing/play something calming?"
            ),
        }
    if is_late:
        return {
            "should_check_in": True,
            "reason": "late_night",
            "minutes": elapsed_min,
            "suggestion": (
                "It's pretty late — how are you holding up? I can queue a calm song or help you finish up quickly."
            ),
        }
    if long_streak:
        return {
            "should_check_in": True,
            "reason": "long_streak",
            "minutes": elapsed_min,
            "suggestion": (
                f"You've been focused for about {elapsed_min} minutes straight. "
                "Want a quick 5-minute stretch break or a light track?"
            ),
        }
    return {
        "should_check_in": False,
        "reason": "healthy_pace",
        "minutes": elapsed_min,
        "suggestion": f"You've been active for about {elapsed_min} minutes — pace looks great!",
    }


def _load_care_notes(now: float | None = None) -> list[dict[str, Any]]:
    ts = time.time() if now is None else float(now)
    raw = kv_get(_CARE_NOTES_KV_KEY, "[]")
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    active = [
        item
        for item in items
        if isinstance(item, dict)
        and (ts - float(item.get("ts") or 0.0)) <= _CARE_NOTE_TTL_S
        and str(item.get("text") or "").strip()
    ]
    return active[-_CARE_NOTE_MAX:]


def _save_care_notes(notes: list[dict[str, Any]]) -> None:
    kv_set(_CARE_NOTES_KV_KEY, json.dumps(notes[-_CARE_NOTE_MAX:], ensure_ascii=False))


def _is_care_negated(text: str, start: int, end: int) -> bool:
    from Tools.emotion_engine import is_negated_around

    return is_negated_around(
        text, start, end, extra_after=r"theek\s+ho|ठीक\s*हो"
    ) or bool(
        re.search(
            r"(?:\b(?:no|gone|better\s+now|cured|recovered|no\s+more)\b)",
            text[max(0, start - 16) : start],
            re.IGNORECASE,
        )
    )


def capture_care_note(
    text: str, now: float | None = None
) -> dict[str, Any] | None:
    """Save a lightweight caring follow-up note when the user shares pain, fatigue, skipped meals, or big events."""
    clean = " ".join((text or "").split()).strip()
    if not clean or len(clean) < 4 or looks_secret(clean):
        return None
    ts = time.time() if now is None else float(now)
    matched: tuple[str, str, str] | None = None
    for category, hint, pattern in _CARE_PATTERNS:
        m = pattern.search(clean)
        if not m:
            continue
        # Only apply negation check to health/personal notes so "didn't sleep" / "haven't eaten" still match.
        if category in ("health", "personal") and _is_care_negated(
            clean, m.start(), m.end()
        ):
            continue
        matched = (category, hint, redact(clean)[:140])
        break
    if matched is None:
        return None
    category, hint, snippet = matched
    notes = _load_care_notes(now=ts)
    # Deduplicate same category within 2 hours so repeated complaints update instead of flooding.
    for existing in notes:
        if (
            existing.get("category") == category
            and (ts - float(existing.get("ts") or 0.0)) < 7200.0
        ):
            existing["text"] = snippet
            existing["ts"] = ts
            existing["followed_up"] = False
            _save_care_notes(notes)
            return existing
    entry = {
        "category": category,
        "hint": hint,
        "text": snippet,
        "ts": ts,
        "followed_up": False,
    }
    notes.append(entry)
    _save_care_notes(notes)
    return entry


def get_due_care_note(
    min_age_s: float = _CARE_NOTE_MIN_AGE_S,
    mark_surfaced: bool = False,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Return the latest active care note ready for a gentle follow-up."""
    ts = time.time() if now is None else float(now)
    notes = _load_care_notes(now=ts)
    due = [
        n
        for n in notes
        if not n.get("followed_up") and (ts - float(n.get("ts") or 0.0)) >= min_age_s
    ]
    if not due:
        return None
    target = due[-1]
    if mark_surfaced:
        target["followed_up"] = True
        _save_care_notes(notes)
    return target


def peek_care_greeting_hint(
    min_age_s: float = 600.0, now: float | None = None
) -> str:
    """Short caring context line for session greeting when the user previously shared a concern."""
    note = get_due_care_note(min_age_s=min_age_s, mark_surfaced=False, now=now)
    if not note:
        return ""
    return (
        f'Earlier the user mentioned ({note["category"]}): "{note["text"]}". '
        f"{note['hint']} Keep it gentle, brief, and natural in your greeting."
    )


def _check_meal_window(
    dt: datetime | None = None, record: bool = False
) -> str | None:
    """Return a gentle meal reminder prompt once per lunch/dinner window per day."""
    now_dt = datetime.now() if dt is None else dt
    minutes = now_dt.hour * 60 + now_dt.minute
    slot = ""
    msg = ""
    if 14 * 60 <= minutes <= 15 * 60 + 30:
        slot = "lunch"
        msg = "It's getting late for lunch — gently and warmly ask if they've eaten something yet."
    elif 21 * 60 + 30 <= minutes <= 23 * 60:
        slot = "dinner"
        msg = "It's getting late for dinner — gently ask if they've had something to eat or need a quick break."
    if not slot:
        return None
    day_key = f"{now_dt.strftime('%Y-%m-%d')}:{slot}"
    if kv_get(_MEAL_CARE_KV_KEY, "") == day_key:
        return None
    if record:
        kv_set(_MEAL_CARE_KV_KEY, day_key)
    return msg


def get_proactive_care_prompt(
    session_minutes: int = 0,
    mood: str = "neutral",
    hour: int | None = None,
    dt: datetime | None = None,
    now: float | None = None,
) -> dict[str, str] | None:
    """Return one cooldown-guarded proactive caring check-in instruction, or None."""
    mono_now = time.monotonic()
    last_at = float(_STREAK_STATE["last_checkin_at"])
    if last_at > 0.0 and mono_now - last_at < _CHECKIN_COOLDOWN_S:
        return None

    # 1. Highest priority: remember what they personally shared earlier.
    due_note = get_due_care_note(
        min_age_s=_CARE_NOTE_MIN_AGE_S, mark_surfaced=True, now=now
    )
    if due_note is not None:
        _STREAK_STATE["last_checkin_at"] = mono_now
        return {
            "kind": f"care_note:{due_note['category']}",
            "prompt": (
                f'Earlier the user mentioned ({due_note["category"]}): "{due_note["text"]}". '
                f"{due_note['hint']} Speak one short, genuinely caring sentence like a close human who remembered."
            ),
        }

    # 2. Gentle late-night / long-streak hydration & rest check-in.
    info = _evaluate_checkin(session_minutes=session_minutes, hour=hour)
    if info["should_check_in"]:
        _STREAK_STATE["last_checkin_at"] = mono_now
        return {
            "kind": str(info["reason"]),
            "prompt": (
                f"Caring wellbeing cue: {info['suggestion']} "
                "Say this warmly in your own natural words (one short sentence, not preachy or nagging)."
            ),
        }

    # 3. Emotional care takes priority over routine meal nudges when user is hurting/stressed/tired.
    if mood in ("heartbreak", "sad", "lonely", "anxious", "stressed", "tired", "frustrated", "angry"):
        _STREAK_STATE["last_checkin_at"] = mono_now
        comfort = (
            "gently ask how they're holding up and softly offer a short break or calming music if they'd like"
            if mood in ("stressed", "tired", "anxious", "sad", "frustrated")
            else "remind them you're right here and there's no rush"
        )
        return {
            "kind": f"emotional_care:{mood}",
            "prompt": (
                "The user seemed to be having a heavy moment before going quiet. "
                f"Check in very softly and warmly — {comfort}, without being intrusive or repetitive."
            ),
        }

    # 4. Gentle meal-time check (once per lunch/dinner window per day).
    meal_msg = _check_meal_window(dt=dt, record=True)
    if meal_msg:
        _STREAK_STATE["last_checkin_at"] = mono_now
        return {"kind": "meal_time", "prompt": meal_msg}
    return None


@function_tool()
async def check_in_status(session_minutes: int = 0, reset_timer: bool = False) -> str:
    """Check whether the user could use a gentle break, hydration, meal, care-note, or calming song check-in."""
    if reset_timer:
        _STREAK_STATE["started_at"] = time.monotonic()
        return "Reset your focus streak timer."
    info = _evaluate_checkin(session_minutes=session_minutes)
    now = time.monotonic()
    note = get_due_care_note(min_age_s=0.0, mark_surfaced=False)
    note_line = (
        f'\nRemembered care note ({note["category"]}): "{note["text"]}" — {note["hint"]}'
        if note
        else ""
    )
    if (
        info["should_check_in"]
        and float(_STREAK_STATE["last_checkin_at"]) > 0.0
        and now - float(_STREAK_STATE["last_checkin_at"]) < _CHECKIN_COOLDOWN_S
    ):
        return f"Already checked in recently ({info['minutes']} min active).{note_line}"
    if info["should_check_in"]:
        _STREAK_STATE["last_checkin_at"] = now
    return info["suggestion"] + note_line


# =============================================================================
# 2. VOICE MACRO / ROUTINE BUILDER
# =============================================================================


def _load_routines() -> dict[str, list[dict[str, Any]]]:
    raw = kv_get(_ROUTINES_KV_KEY, "{}")
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _save_routines(routines: dict[str, list[dict[str, Any]]]) -> None:
    kv_set(_ROUTINES_KV_KEY, json.dumps(routines, ensure_ascii=False))


@function_tool()
async def save_routine(name: str, steps_json: str) -> str:
    """Save a named voice macro/routine.

    `steps_json` is a JSON list of step objects, e.g.:
    `[{"action":"open_app","value":"vscode"},{"action":"soundscape","value":"lofi"},{"action":"open_url","value":"https://github.com"}]`
    """
    key = (name or "").strip().lower()
    if not key:
        return "Please provide a name for this routine."
    try:
        steps = json.loads(steps_json)
    except ValueError as exc:
        return f"Invalid steps JSON: {exc}"
    if not isinstance(steps, list) or not steps:
        return "steps_json must be a non-empty JSON list of action objects."

    allowed = {"open_app", "open_url", "press_key", "volume", "soundscape", "play_song"}
    clean_steps: list[dict[str, Any]] = []
    for step in steps[:12]:
        if not isinstance(step, dict):
            continue
        act = str(step.get("action", "")).strip().lower()
        val = str(step.get("value", "")).strip()
        if act in allowed and val:
            clean_steps.append({"action": act, "value": val})
    if not clean_steps:
        return f"No valid steps found. Allowed actions: {', '.join(sorted(allowed))}."

    routines = _load_routines()
    routines[key] = clean_steps
    _save_routines(routines)
    log_action(
        "voice", "save_routine", {"name": key, "steps": len(clean_steps)}, "saved"
    )
    return f"Saved routine '{key}' with {len(clean_steps)} step(s)."


@function_tool()
async def list_routines() -> str:
    """List all saved voice routines/macros."""
    routines = _load_routines()
    if not routines:
        return "You don't have any saved routines yet."
    lines = [
        f"- {name}: {len(steps)} step(s)" for name, steps in sorted(routines.items())
    ]
    return "Saved routines:\n" + "\n".join(lines)


_LEARN_ACTION_MAP = {
    "open_app": ("open_app", ("app_name", "name", "app")),
    "open_url": ("open_url", ("url",)),
    "press_key": ("press_key", ("key", "keys")),
    "control_system_volume": ("volume", ("volume_level", "level")),
    "toggle_soundscape": ("soundscape", ("kind",)),
    "play_generated_song": ("play_song", ("query",)),
}


@function_tool()
async def learn_workflow_from_actions(
    name: str,
    max_recent: int = 20,
    dry_run: bool = False,
) -> str:
    """Convert recent successful user-approved actions into a reusable saved routine skill.

    Args:
        name: Name for the reusable workflow routine.
        max_recent: How many recent logged actions to inspect (default 20).
        dry_run: Preview extracted steps without saving or asking approval.
    """
    key = (name or "").strip().lower()
    if not key:
        return "Please provide a name for the workflow skill."

    rows = recent_actions(limit=max(1, min(int(max_recent or 20), 100)))
    learned: list[dict[str, Any]] = []
    # rows come newest-first; reverse so workflow replays chronologically.
    for row in reversed(rows):
        tool = str(row.get("tool") or "").strip()
        result = str(row.get("result") or "")
        if tool not in _LEARN_ACTION_MAP:
            continue
        if result.lower().startswith(("error", "failed", "cancelled", "blocked", "skipped")):
            continue
        try:
            args = json.loads(str(row.get("args") or "{}"))
        except ValueError:
            continue
        if not isinstance(args, dict):
            continue
        routine_act, arg_keys = _LEARN_ACTION_MAP[tool]
        val = ""
        for ak in arg_keys:
            raw_v = args.get(ak)
            if raw_v is not None and str(raw_v).strip():
                val = str(raw_v).strip()
                break
        if not val or looks_secret(val):
            continue
        if routine_act == "open_url" and not val.lower().startswith(("http://", "https://")):
            continue
        step = {"action": routine_act, "value": val}
        if learned and learned[-1] == step:
            continue
        learned.append(step)
        if len(learned) >= 12:
            break

    if not learned:
        return "No repeatable safe workflow actions were found in recent history yet."

    preview = ", ".join(f"{s['action']}({s['value']})" for s in learned)
    if dry_run:
        return f"Preview workflow '{key}' ({len(learned)} step(s)): {preview}"

    from safety_gate import guard_action

    blocked = await guard_action(
        "learn_workflow_from_actions",
        f"Save learned workflow '{key}' with {len(learned)} step(s): {preview}?",
    )
    if blocked:
        return blocked

    routines = _load_routines()
    routines[key] = learned
    _save_routines(routines)
    log_action("voice", "learn_workflow_from_actions", {"name": key, "steps": len(learned)}, "saved")
    return f"Learned workflow skill '{key}' with {len(learned)} step(s): {preview}"


@function_tool()
async def delete_routine(name: str) -> str:
    """Delete a saved voice routine by name."""
    key = (name or "").strip().lower()
    routines = _load_routines()
    if key not in routines:
        return f"Routine '{key}' not found."
    routines.pop(key, None)
    _save_routines(routines)
    return f"Deleted routine '{key}'."


@function_tool()
async def run_routine(name: str) -> str:
    """Run a saved voice routine/macro sequentially."""
    key = (name or "").strip().lower()
    routines = _load_routines()
    steps = routines.get(key)
    if not steps:
        return f"Routine '{key}' not found. Say list routines to see available ones."

    from safety_gate import get_mode, is_aborted

    if is_aborted():
        return "Stopped (abort active)."
    if get_mode() == "dry-run":
        return f"Dry-run: routine '{key}' would run {len(steps)} step(s): {steps}"

    results: list[str] = []
    for step in steps:
        act, val = step["action"], step["value"]
        try:
            if act == "open_app":
                from Tools.open_app import open_app

                results.append(str(await open_app(val)))
            elif act == "open_url":
                if val.lower().startswith(("http://", "https://")):
                    webbrowser.open_new_tab(val)
                    results.append(f"Opened {val}")
                else:
                    results.append(f"Skipped non-http URL: {val}")
            elif act == "press_key":
                from Tools.press_key import press_key

                results.append(str(await press_key(val)))
            elif act == "volume":
                from Tools.time_volume_bright import control_system_volume

                results.append(str(await control_system_volume(volume_level=int(val))))
            elif act == "soundscape":
                from Tools.audio_studio import toggle_soundscape

                results.append(str(await toggle_soundscape(kind=val, action="start")))
            elif act == "play_song":
                from Tools.audio_studio import play_generated_song

                results.append(str(await play_generated_song(query=val)))
        except Exception as exc:
            results.append(f"{act}({val}) failed: {exc}")

    log_action("voice", "run_routine", {"name": key}, f"{len(results)} steps")
    return f"Ran routine '{key}':\n" + "\n".join(f"- {r}" for r in results)


# =============================================================================
# 3. INTERACTIVE LANGUAGE / INTERVIEW COACH
# =============================================================================

_COACH_PROMPTS: dict[str, str] = {
    "interview": (
        "Ask one realistic technical or behavioral interview question at a time on '{topic}'. "
        "Wait for the user's answer, give concise constructive feedback (clarity, depth, structure), "
        "score 1–10, and log the score with record_coach_score."
    ),
    "pronunciation": (
        "Coach the user on clear pronunciation, pacing, and phrasing in '{topic}'. "
        "Give one short sentence to repeat, listen carefully, gently point out any word to improve, "
        "and log progress with record_coach_score."
    ),
    "language": (
        "Run a friendly conversational drill in '{topic}' (switching smoothly with English hints when stuck). "
        "Keep turns short and natural, and log progress with record_coach_score."
    ),
}


@function_tool()
async def start_coach_session(
    mode: str = "interview", topic: str = "Python", learner_name: str = "User"
) -> str:
    """Start an interactive mock interview, pronunciation, or language coaching session."""
    m = (mode or "interview").strip().lower()
    if m not in _COACH_PROMPTS:
        m = "interview"
    clean_topic = (topic or "General").strip()
    try:
        from Tools.student_progeess import track_topic

        await track_topic(
            learner_name, f"{m.title()}: {clean_topic}", subject=m.title()
        )
    except Exception:
        pass
    guidance = _COACH_PROMPTS[m].format(topic=clean_topic)
    return f"Started {m} coaching session on '{clean_topic}' for {learner_name}.\n{guidance}"


@function_tool()
async def record_coach_score(
    learner_name: str, topic: str, score: int, note: str = ""
) -> str:
    """Record a coaching score (1-10) and feedback note into student progress tracking."""
    clamped = max(1, min(10, int(score)))
    entry = f"Score: {clamped}/10" + (f" — {note.strip()}" if note.strip() else "")
    try:
        from Tools.student_progeess import add_topic_note

        res = await add_topic_note(learner_name, topic, entry)
        return f"Recorded {entry}. {res}"
    except Exception as exc:
        kv_set(f"coach_{learner_name.lower()}_{int(time.time())}", f"{topic}: {entry}")
        return f"Saved score locally ({entry}); progress sync skipped: {exc}"


# =============================================================================
# 4. NOVA SKILL STUDIO (VALIDATION, DOCS, SHAREABLE BUNDLES & TRIGGERS)
# =============================================================================

_TRIGGERS_KV_KEY = "nova_triggers_v1"
_SKILL_SCHEMA = "nova.skill.v1"
_SKILL_ALLOWED_ACTIONS = {
    "open_app": "app_launch",
    "open_url": "network_browser",
    "press_key": "keyboard_input",
    "volume": "system_audio",
    "soundscape": "media_audio",
    "play_song": "media_audio",
}


def validate_skill_steps(steps: Any) -> tuple[list[dict[str, str]], list[str]]:
    """Validate skill steps, reject secrets/non-HTTP URLs, and return (clean_steps, permissions)."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("Skill steps must be a non-empty list.")
    clean: list[dict[str, str]] = []
    perms: set[str] = set()
    for idx, step in enumerate(steps[:12], 1):
        if not isinstance(step, dict):
            raise ValueError(f"Step {idx} must be an object.")
        act = str(step.get("action") or "").strip().lower()
        val = str(step.get("value") or "").strip()
        if act not in _SKILL_ALLOWED_ACTIONS:
            raise ValueError(f"Step {idx}: unsupported action '{act}'.")
        if not val:
            raise ValueError(f"Step {idx}: empty value for '{act}'.")
        if looks_secret(val):
            raise ValueError(f"Step {idx}: secrets/passwords/OTPs are not allowed inside skills.")
        if act == "open_url" and not val.lower().startswith(("http://", "https://")):
            raise ValueError(f"Step {idx}: open_url must start with http:// or https://.")
        if act == "volume":
            lvl = int(val)
            if not 0 <= lvl <= 100:
                raise ValueError(f"Step {idx}: volume must be between 0 and 100.")
            val = str(lvl)
        clean.append({"action": act, "value": val[:240]})
        perms.add(_SKILL_ALLOWED_ACTIONS[act])
    return clean, sorted(perms)


@function_tool()
async def test_and_describe_skill(name: str) -> str:
    """Validate a saved skill/routine, list required permissions, and generate dry-run docs."""
    key = (name or "").strip().lower()
    steps = _load_routines().get(key)
    if not steps:
        return f"Skill '{key}' not found."
    try:
        clean, perms = validate_skill_steps(steps)
    except ValueError as exc:
        return f"Skill '{key}' FAILED validation: {exc}"
    lines = [
        f"Skill '{key}' — VALID ({len(clean)} step(s))",
        f"Permissions: {', '.join(perms)}",
        "Dry-run plan:",
    ]
    for idx, step in enumerate(clean, 1):
        lines.append(f"  {idx}. {step['action']} → {step['value']}")
    return "\n".join(lines)


@function_tool()
async def export_skill_bundle(name: str, version: str = "1.0.0") -> str:
    """Export a validated skill/routine as a shareable versioned JSON bundle (no secrets)."""
    key = (name or "").strip().lower()
    steps = _load_routines().get(key)
    if not steps:
        return f"Skill '{key}' not found."
    try:
        clean, perms = validate_skill_steps(steps)
    except ValueError as exc:
        return f"Cannot export invalid skill '{key}': {exc}"
    bundle = {
        "schema": _SKILL_SCHEMA,
        "name": key,
        "version": (version or "1.0.0").strip()[:24],
        "permissions": perms,
        "steps": clean,
    }
    return json.dumps(bundle, ensure_ascii=False)


@function_tool()
async def import_skill_bundle(bundle_json: str) -> str:
    """Validate and import a shareable `nova.skill.v1` JSON skill bundle after explicit approval."""
    from safety_gate import guard_action

    try:
        data = json.loads(bundle_json)
    except ValueError as exc:
        return f"Invalid skill bundle JSON: {exc}"
    if not isinstance(data, dict) or data.get("schema") != _SKILL_SCHEMA:
        return f"Unsupported skill schema (expected '{_SKILL_SCHEMA}')."
    key = str(data.get("name") or "").strip().lower()[:48]
    if not key:
        return "Skill bundle is missing 'name'."
    try:
        clean, perms = validate_skill_steps(data.get("steps"))
    except ValueError as exc:
        return f"Skill validation failed: {exc}"

    blocked = await guard_action(
        "import_skill_bundle",
        f"Import skill '{key}' ({len(clean)} step(s), permissions: {', '.join(perms)})?",
    )
    if blocked:
        return blocked
    routines = _load_routines()
    routines[key] = clean
    _save_routines(routines)
    log_action("skills", "import_skill_bundle", {"name": key, "perms": perms}, "imported")
    return f"Imported skill '{key}' v{data.get('version', '1.0.0')} ({len(clean)} step(s))."


def _load_triggers() -> dict[str, dict[str, Any]]:
    raw = kv_get(_TRIGGERS_KV_KEY, "{}")
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _save_triggers(triggers: dict[str, dict[str, Any]]) -> None:
    kv_set(_TRIGGERS_KV_KEY, json.dumps(triggers, ensure_ascii=False))


@function_tool()
async def register_automation_trigger(
    trigger_id: str,
    condition_type: str,
    condition_value: str,
    routine_name: str,
) -> str:
    """Register an event-driven trigger (`hour_equals`, `window_class`, `app_opened`) → saved skill."""
    from safety_gate import guard_action

    tid = re.sub(r"[^a-z0-9_-]+", "_", (trigger_id or "").strip().lower()).strip("_")[:40]
    ctype = (condition_type or "").strip().lower()
    cval = (condition_value or "").strip().lower()[:60]
    rname = (routine_name or "").strip().lower()
    if not (tid and cval and rname):
        return "Provide trigger_id, condition_value, and routine_name."
    if ctype not in ("hour_equals", "window_class", "app_opened"):
        return "condition_type must be one of: hour_equals, window_class, app_opened."
    if ctype == "hour_equals":
        try:
            hr = int(cval)
            if not 0 <= hr <= 23:
                raise ValueError("hour out of range")
            cval = str(hr)
        except ValueError:
            return "hour_equals value must be an integer 0..23."
    if rname not in _load_routines():
        return f"Routine '{rname}' not found — save or import it first."

    blocked = await guard_action(
        "register_automation_trigger",
        f"Allow trigger '{tid}' ({ctype}={cval}) to run skill '{rname}'?",
    )
    if blocked:
        return blocked
    triggers = _load_triggers()
    triggers[tid] = {
        "condition_type": ctype,
        "condition_value": cval,
        "routine_name": rname,
        "last_fired": 0.0,
    }
    _save_triggers(triggers)
    log_action("skills", "register_trigger", {"id": tid, "ctype": ctype, "routine": rname}, "saved")
    return f"Registered trigger '{tid}': when {ctype}={cval} → run '{rname}'."


@function_tool()
async def list_automation_triggers() -> str:
    """List configured event-driven automation triggers."""
    triggers = _load_triggers()
    if not triggers:
        return "No automation triggers registered yet."
    lines = [
        f"- {tid}: when {t['condition_type']}={t['condition_value']} → {t['routine_name']}"
        for tid, t in sorted(triggers.items())
    ]
    return "Automation triggers:\n" + "\n".join(lines)


@function_tool()
async def delete_automation_trigger(trigger_id: str) -> str:
    """Delete a registered event-driven automation trigger."""
    tid = (trigger_id or "").strip().lower()
    triggers = _load_triggers()
    if tid not in triggers:
        return f"Trigger '{tid}' not found."
    triggers.pop(tid, None)
    _save_triggers(triggers)
    return f"Deleted trigger '{tid}'."


def evaluate_triggers(
    *,
    hour: int | None = None,
    window_class: str = "",
    app_opened: str = "",
    cooldown_s: float = 3600.0,
) -> list[str]:
    """Return routine names whose triggers match the current event (respects per-trigger cooldown)."""
    triggers = _load_triggers()
    now = time.time()
    matched: list[str] = []
    dirty = False
    for cfg in triggers.values():
        if now - float(cfg.get("last_fired") or 0.0) < cooldown_s:
            continue
        ct = cfg.get("condition_type")
        cv = str(cfg.get("condition_value") or "").lower()
        hit = (
            (ct == "hour_equals" and hour is not None and str(int(hour)) == cv)
            or (ct == "window_class" and window_class and window_class.lower() == cv)
            or (ct == "app_opened" and app_opened and cv in app_opened.lower())
        )
        if hit:
            cfg["last_fired"] = now
            dirty = True
            matched.append(str(cfg["routine_name"]))
    if dirty:
        _save_triggers(triggers)
    return matched
