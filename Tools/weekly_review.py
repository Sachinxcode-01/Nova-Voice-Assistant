"""Weekly Review Dashboard combining Focus, Habits, Expenses, Journal, Reminders & GitHub."""

from __future__ import annotations

import contextlib
import html as html_lib
import os
import time
from collections import Counter
from datetime import date, timedelta
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action


def _table_exists(con: Any, name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def _collect_weekly_stats(days: int = 7) -> dict[str, Any]:
    cutoff = time.time() - days * 86400.0
    week_start_iso = (date.today() - timedelta(days=days - 1)).isoformat()

    stats: dict[str, Any] = {
        "days": days,
        "actions": 0,
        "focus_sessions": 0,
        "focus_minutes": 0,
        "habit_checkins": 0,
        "expenses": {},
        "journal_entries": 0,
        "moods": {},
        "open_reminders": 0,
        "github_commits": None,
        "github_streak": None,
        "github_user": "",
    }
    with _LOCK, contextlib.closing(connect()) as con:
        if _table_exists(con, "actions"):
            stats["actions"] = int(
                con.execute("SELECT COUNT(*) FROM actions WHERE ts >= ?", (cutoff,)).fetchone()[0] or 0
            )
        if _table_exists(con, "reminders"):
            stats["open_reminders"] = int(
                con.execute("SELECT COUNT(*) FROM reminders WHERE done = 0").fetchone()[0] or 0
            )
        if _table_exists(con, "focus_sessions"):
            row = con.execute(
                "SELECT COUNT(*), COALESCE(SUM(target_minutes), 0) FROM focus_sessions "
                "WHERE completed = 1 AND started_at >= ?",
                (cutoff,),
            ).fetchone()
            stats["focus_sessions"] = int(row[0] or 0)
            stats["focus_minutes"] = int(row[1] or 0)
        if _table_exists(con, "personal_habit_logs"):
            stats["habit_checkins"] = int(
                con.execute(
                    "SELECT COUNT(*) FROM personal_habit_logs WHERE done = 1 AND day_iso >= ?",
                    (week_start_iso,),
                ).fetchone()[0]
                or 0
            )
        if _table_exists(con, "expenses"):
            rows = con.execute(
                "SELECT currency, COALESCE(SUM(amount), 0) FROM expenses WHERE ts >= ? GROUP BY currency",
                (cutoff,),
            ).fetchall()
            stats["expenses"] = {str(cur): round(float(total), 2) for cur, total in rows}
        if _table_exists(con, "journal_entries"):
            jrows = con.execute(
                "SELECT mood FROM journal_entries WHERE ts >= ?", (cutoff,)
            ).fetchall()
            stats["journal_entries"] = len(jrows)
            stats["moods"] = dict(Counter(str(r[0]) for r in jrows).most_common(4))
    return stats


def _build_weekly_html(stats: dict[str, Any]) -> str:
    exp_txt = (
        ", ".join(f"{cur} {val:,.2f}" for cur, val in (stats.get("expenses") or {}).items())
        or "None"
    )
    mood_txt = (
        ", ".join(f"{m}: {c}" for m, c in (stats.get("moods") or {}).items())
        or "None"
    )
    cards = [
        ("Focus Time", f"{stats['focus_minutes']}m", f"{stats['focus_sessions']} session(s)"),
        ("Habit Check-ins", str(stats["habit_checkins"]), f"last {stats['days']} days"),
        ("Expenses", exp_txt, f"last {stats['days']} days"),
        ("Journal Notes", str(stats["journal_entries"]), mood_txt),
        ("Actions Run", str(stats["actions"]), f"{stats['open_reminders']} open reminder(s)"),
    ]
    if stats.get("github_streak") is not None:
        user_lbl = f"@{stats['github_user']}" if stats.get("github_user") else "GitHub"
        cards.append(
            (
                user_lbl,
                f"{stats['github_streak']}d streak",
                f"{stats['github_commits']} contrib(s) in window",
            )
        )
    cards_html = "".join(
        "<div class='card'>"
        f"<div class='k'>{html_lib.escape(k)}</div>"
        f"<div class='v'>{html_lib.escape(v)}</div>"
        f"<div class='s'>{html_lib.escape(s)}</div></div>"
        for k, v, s in cards
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Nova Weekly Review</title><style>"
        "*{box-sizing:border-box}body{margin:0;padding:16px;background:#0d1117;color:#e6edf3;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:13px}"
        "h1{font-size:16px;margin:0 0 12px;color:#58a6ff}"
        ".grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}"
        ".card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px 12px}"
        ".k{font-size:11px;color:#8b949e}.v{font-size:20px;font-weight:700;margin:3px 0}"
        ".s{font-size:11px;color:#8b949e}"
        "</style></head><body>"
        f"<h1>Nova Weekly Review (last {int(stats['days'])} days)</h1>"
        f"<div class='grid'>{cards_html}</div></body></html>"
    )


@function_tool()
async def weekly_review(
    days: int = 7, open_widget: bool = True, username: str = ""
) -> str:
    """Summarize Focus, Habits, Expenses, Journal, Reminders & GitHub into a report + widget."""
    span = max(1, min(int(days or 7), 90))
    stats = _collect_weekly_stats(days=span)

    if (
        (username or "").strip()
        or os.getenv("GITHUB_USERNAME", "").strip()
        or os.getenv("GITHUB_TOKEN", "").strip()
    ):
        try:
            from Tools.github_profile import (
                _compute_streak,
                _fetch_contributions,
                _resolve_username,
            )

            user = await _resolve_username(username)
            gh_days, _ = await _fetch_contributions(user, use_cache=True)
            gh_stats = _compute_streak(gh_days)
            cutoff_iso = (date.today() - timedelta(days=span - 1)).isoformat()
            window_sum = sum(
                int(d.get("count") or 0)
                for d in gh_days
                if str(d.get("date") or "") >= cutoff_iso
            )
            stats["github_user"] = user
            stats["github_streak"] = gh_stats["current_streak"]
            stats["github_commits"] = window_sum
        except Exception:
            pass

    widget_note = ""
    if open_widget:
        try:
            from Tools.widget_forge import reopen_widget_window, save_widget

            save_widget(
                title="Nova Weekly Review",
                widget_type="custom",
                html_content=_build_weekly_html(stats),
                width=520,
                height=340,
                is_pinned=0,
                widget_id="nova_weekly_review",
            )
            launched = bool(reopen_widget_window("nova_weekly_review").get("launched"))
            widget_note = (
                "\nWidget: Opened nova_weekly_review."
                if launched
                else "\nWidget: Saved nova_weekly_review."
            )
        except Exception:
            widget_note = ""

    exp_txt = (
        ", ".join(f"{cur} {val:,.2f}" for cur, val in stats["expenses"].items())
        or "none"
    )
    mood_txt = (
        ", ".join(f"{m} ({c})" for m, c in stats["moods"].items()) or "none"
    )
    lines = [
        f"Weekly Review (last {span} day(s)):",
        f"- Focus: {stats['focus_sessions']} session(s), {stats['focus_minutes']} min",
        f"- Habits: {stats['habit_checkins']} check-in(s)",
        f"- Expenses: {exp_txt}",
        f"- Journal: {stats['journal_entries']} entry(ies) (moods: {mood_txt})",
        f"- Nova actions: {stats['actions']} | Open reminders: {stats['open_reminders']}",
    ]
    if stats["github_streak"] is not None:
        lines.append(
            f"- GitHub (@{stats['github_user']}): {stats['github_streak']}d streak, "
            f"{stats['github_commits']} contribution(s)"
        )
    log_action("voice", "weekly_review", {"days": span}, "ok")
    return "\n".join(lines) + widget_note
