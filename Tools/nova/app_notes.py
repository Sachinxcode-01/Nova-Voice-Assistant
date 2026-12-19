"""Per-app notes.

Shares the same store as the live Nova app: the ``app_notes`` dictionary
inside ``memory.json`` (see root ``prompts.py``). A custom ``path`` can
still be given to keep notes in a separate JSON file.

Up to 10 apps and 5 notes per app. A note is only sent to the planner
when that app is the active app.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

try:
    from .config import MAX_NOTE_APPS, MAX_NOTES_PER_APP, REPO_ROOT
except ImportError:  # run as a plain script
    from config import MAX_NOTE_APPS, MAX_NOTES_PER_APP, REPO_ROOT

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _prompts():
    """Root prompts module (memory.json app_notes), or None when unavailable."""
    try:
        import prompts  # type: ignore

        return prompts
    except Exception:
        return None


def _path(path: Optional[Path | str] = None) -> Optional[Path]:
    return Path(path) if path else None


def _key(app: str) -> str:
    name = (app or "").strip().lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return name


def _load_json(path: Optional[Path]) -> dict[str, list[str]]:
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, list[str]] = {}
    for app, notes in data.items():
        if not isinstance(app, str) or not isinstance(notes, list):
            continue
        clean = [str(n).strip() for n in notes if str(n).strip()]
        if clean:
            out[_key(app)] = clean[:MAX_NOTES_PER_APP]
    return out


def _save_json(notes: dict[str, list[str]], path: Optional[Path]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_notes(path: Optional[Path | str] = None) -> dict[str, list[str]]:
    """Return {app: [note, ...]}."""
    p = _path(path)
    if p is not None:
        return _load_json(p)
    prompts = _prompts()
    if prompts is not None:
        return {_key(k): list(v) for k, v in prompts.load_app_notes().items()}
    return {}


def save_notes(notes: dict[str, list[str]], path: Optional[Path | str] = None) -> None:
    p = _path(path)
    if p is not None:
        _save_json(notes, p)
        return
    prompts = _prompts()
    if prompts is not None:
        prompts.save_app_notes(notes)


def notes_for_app(app: str, path: Optional[Path | str] = None) -> list[str]:
    return list(load_notes(path).get(_key(app), []))


def add_note(app: str, note: str, path: Optional[Path | str] = None) -> bool:
    """Add one note for an app. Returns False when a limit is reached."""
    key = _key(app)
    text = " ".join((note or "").split())
    if not key or not text:
        return False
    p = _path(path)
    if p is None:
        prompts = _prompts()
        if prompts is not None:
            return bool(prompts.add_app_note(key, text))
    notes = load_notes(p)
    if key not in notes and len(notes) >= MAX_NOTE_APPS:
        return False
    items = notes.setdefault(key, [])
    if text in items:
        return True
    if len(items) >= MAX_NOTES_PER_APP:
        return False
    items.append(text)
    save_notes(notes, p)
    return True


def remove_note(app: str, note: Optional[str] = None, path: Optional[Path | str] = None) -> bool:
    """Remove one note, or every note for the app when note is None."""
    key = _key(app)
    p = _path(path)
    if p is None:
        prompts = _prompts()
        if prompts is not None:
            return bool(prompts.remove_app_note(key, note))
    notes = load_notes(p)
    if key not in notes:
        return False
    if note is None:
        notes.pop(key, None)
    else:
        target = " ".join(note.split())
        if target not in notes[key]:
            return False
        notes[key].remove(target)
        if not notes[key]:
            notes.pop(key, None)
    save_notes(notes, p)
    return True


def clear_notes(path: Optional[Path | str] = None) -> None:
    save_notes({}, path)


def format_notes(app: str, path: Optional[Path | str] = None) -> str:
    """Prompt block for the active app, or an empty string."""
    items = notes_for_app(app, path)
    if not items:
        return ""
    lines = [f"Notes for {app} (follow these in this app only):"]
    lines.extend(f"- {n}" for n in items)
    return "\n".join(lines)
