"""Daily standup generator combining GitHub, local git log, calendar, and reminders."""

from __future__ import annotations

import asyncio
import contextlib
import os
import subprocess
from pathlib import Path

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, redact


def _recent_local_commits(repo_path: str = ".", limit: int = 8) -> list[str]:
    root = Path(repo_path or ".").expanduser().resolve()
    if not (root / ".git").exists():
        return []
    try:
        proc = subprocess.run(
            ["git", "log", "--since=24 hours ago", "--oneline", f"-n{max(1, min(limit, 20))}"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            return []
        return [redact(ln.strip()) for ln in proc.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def _open_reminders(limit: int = 5) -> list[str]:
    try:
        with _LOCK, contextlib.closing(connect()) as con:
            rows = con.execute(
                "SELECT text FROM reminders WHERE done = 0 ORDER BY due ASC LIMIT ?",
                (max(1, min(limit, 10)),),
            ).fetchall()
        return [str(r[0]) for r in rows if r and r[0]]
    except Exception:
        return []


@function_tool()
async def generate_daily_standup(username: str = "", repo_path: str = ".") -> str:
    """Generate a concise Yesterday / Today / Blockers standup from GitHub, git, calendar & reminders."""
    yesterday: list[str] = []
    today: list[str] = []
    blockers: list[str] = []

    local_commits = await asyncio.to_thread(_recent_local_commits, repo_path)
    for c in local_commits[:5]:
        yesterday.append(f"Commit: {c}")

    gh_configured = bool(
        (username or "").strip()
        or os.getenv("GITHUB_USERNAME", "").strip()
        or os.getenv("GITHUB_TOKEN", "").strip()
    )
    if gh_configured:
        try:
            from Tools.github_profile import (
                _fetch_pending_items,
                _fetch_public_events,
                _resolve_username,
                _summarize_events,
            )

            user = await _resolve_username(username)
            events = await _fetch_public_events(user, max_pages=1)
            for line in _summarize_events(events, limit=5):
                yesterday.append(line)
            pending = await _fetch_pending_items(user, include_authored=True)
            for it in pending[:5]:
                label = "Review PR" if it["kind"] == "review" else it["kind"].replace("_", " ").title()
                entry = f"{label}: {it['repo']}#{it['number']} {it['title']}"
                if it["kind"] in ("review", "assigned"):
                    blockers.append(entry)
                else:
                    today.append(entry)
        except Exception as exc:
            blockers.append(f"GitHub sync skipped: {redact(str(exc))[:100]}")

    try:
        from Tools.calendar_brief import read_calendar_range

        cal = await asyncio.to_thread(read_calendar_range, "today", 1)
        for ev in (cal or [])[:4]:
            today.append(f"Event ({ev.get('when', 'today')}): {ev.get('title', '')}")
    except Exception:
        pass

    for rem in _open_reminders(limit=5):
        today.append(f"Reminder: {rem}")

    y_txt = "\n".join(f"- {x}" for x in yesterday[:8]) or "- (no commits or GitHub activity found)"
    t_txt = "\n".join(f"- {x}" for x in today[:8]) or "- (no calendar events or open reminders)"
    b_txt = "\n".join(f"- {x}" for x in blockers[:6]) or "- None"

    log_action("voice", "generate_daily_standup", {"repo": repo_path}, "ok")
    return f"Daily Standup:\n\nYesterday:\n{y_txt}\n\nToday:\n{t_txt}\n\nBlockers:\n{b_txt}"
