"""Group 2 Companion & Personalization tools for Nova:
- Mood-aware check-ins (work streak & late-night awareness with cooldown)
- Voice Macro / Routine Builder (named desktop routines stored in nova_store)
- Interactive Language / Interview Coach (logs sessions/scores in student_progeess)
"""

from __future__ import annotations

import json
import time
import webbrowser
from datetime import datetime
from typing import Any, Dict, List

from livekit.agents import function_tool

from Tools.nova_store import kv_get, kv_set, log_action

_ROUTINES_KV_KEY = "nova_routines_v1"
_STREAK_STATE: Dict[str, Any] = {
    "started_at": time.monotonic(),
    "last_checkin_at": 0.0,
}

_CHECKIN_COOLDOWN_S = 2700.0  # 45 min cooldown so Nova never nags.


# =============================================================================
# 1. MOOD-AWARE CHECK-INS
# =============================================================================


def _evaluate_checkin(session_minutes: int = 0, hour: int | None = None) -> Dict[str, Any]:
    now_hour = datetime.now().hour if hour is None else int(hour)
    elapsed_min = session_minutes if session_minutes > 0 else int((time.monotonic() - _STREAK_STATE["started_at"]) // 60)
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


@function_tool()
async def check_in_status(session_minutes: int = 0, reset_timer: bool = False) -> str:
    """Check whether the user could use a gentle break, hydration, or calming song check-in."""
    if reset_timer:
        _STREAK_STATE["started_at"] = time.monotonic()
        return "Reset your focus streak timer."
    info = _evaluate_checkin(session_minutes=session_minutes)
    now = time.monotonic()
    if info["should_check_in"] and now - float(_STREAK_STATE["last_checkin_at"]) < _CHECKIN_COOLDOWN_S:
        return f"Already checked in recently ({info['minutes']} min active)."
    if info["should_check_in"]:
        _STREAK_STATE["last_checkin_at"] = now
    return info["suggestion"]


# =============================================================================
# 2. VOICE MACRO / ROUTINE BUILDER
# =============================================================================


def _load_routines() -> Dict[str, List[Dict[str, Any]]]:
    raw = kv_get(_ROUTINES_KV_KEY, "{}")
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _save_routines(routines: Dict[str, List[Dict[str, Any]]]) -> None:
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
    clean_steps: List[Dict[str, Any]] = []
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
    log_action("voice", "save_routine", {"name": key, "steps": len(clean_steps)}, "saved")
    return f"Saved routine '{key}' with {len(clean_steps)} step(s)."


@function_tool()
async def list_routines() -> str:
    """List all saved voice routines/macros."""
    routines = _load_routines()
    if not routines:
        return "You don't have any saved routines yet."
    lines = [f"- {name}: {len(steps)} step(s)" for name, steps in sorted(routines.items())]
    return "Saved routines:\n" + "\n".join(lines)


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

    results: List[str] = []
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

                results.append(str(await control_system_volume(int(val))))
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

_COACH_PROMPTS: Dict[str, str] = {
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
async def start_coach_session(mode: str = "interview", topic: str = "Python", learner_name: str = "User") -> str:
    """Start an interactive mock interview, pronunciation, or language coaching session."""
    m = (mode or "interview").strip().lower()
    if m not in _COACH_PROMPTS:
        m = "interview"
    clean_topic = (topic or "General").strip()
    try:
        from Tools.student_progeess import track_topic

        await track_topic(learner_name, f"{m.title()}: {clean_topic}", subject=m.title())
    except Exception:
        pass
    guidance = _COACH_PROMPTS[m].format(topic=clean_topic)
    return f"Started {m} coaching session on '{clean_topic}' for {learner_name}.\n{guidance}"


@function_tool()
async def record_coach_score(learner_name: str, topic: str, score: int, note: str = "") -> str:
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
