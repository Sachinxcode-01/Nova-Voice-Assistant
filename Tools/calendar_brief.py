"""Google Calendar (ICS + recurring events) and daily Morning Brief for Nova.

Uses `GOOGLE_CALENDAR_ICS` from `.env` with `icalendar` + `recurring_ical_events`
(and falls back cleanly if a feed is missing). Reminders reuse `Tools/reminder.py`.
"""

from __future__ import annotations

import asyncio
import os
import time
import webbrowser
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, wrap_untrusted

_CAL_CACHE: dict[str, Any] = {"at": 0.0, "cal": None}


def _parse_day(raw: str) -> date:
    s = (raw or "today").strip().lower()
    if s in ("tomorrow", "kal"):
        return date.today() + timedelta(days=1)
    if s in ("yesterday", "parso"):
        return date.today() - timedelta(days=1)
    try:
        return date.fromisoformat(s)
    except ValueError:
        return date.today()


def _load_calendar() -> Any:
    import icalendar

    url = os.getenv("GOOGLE_CALENDAR_ICS", "").strip()
    if not url.startswith("https://"):
        raise RuntimeError(
            "GOOGLE_CALENDAR_ICS set nahi hai — .env mein secret iCal address daalo."
        )
    if _CAL_CACHE["cal"] is None or time.time() - float(_CAL_CACHE["at"]) > 300:
        resp = httpx.get(url, timeout=15, follow_redirects=True)
        resp.raise_for_status()
        _CAL_CACHE["cal"] = icalendar.Calendar.from_ical(resp.content)
        _CAL_CACHE["at"] = time.time()
    return _CAL_CACHE["cal"]


def read_calendar_range(day: str = "today", days: int = 1) -> list[dict[str, str]]:
    import recurring_ical_events

    start_dt = datetime.combine(_parse_day(day), datetime.min.time()).astimezone()
    end_dt = start_dt + timedelta(days=max(1, min(int(days or 1), 7)))
    events: list[dict[str, str]] = []
    for ev in recurring_ical_events.of(_load_calendar()).between(start_dt, end_dt):
        dtstart_prop = ev.get("DTSTART")
        if dtstart_prop is None:
            continue
        dtstart = dtstart_prop.dt
        all_day = not isinstance(dtstart, datetime)
        when = dtstart if all_day else dtstart.astimezone()
        events.append(
            {
                "title": str(ev.get("SUMMARY", "(no title)"))[:120],
                "when": f"{when:%a %d %b}"
                + ("" if all_day else f" {when:%I:%M %p}".replace(" 0", " ")),
                "location": str(ev.get("LOCATION", ""))[:80],
                "_sort": str(when),
            }
        )
    events.sort(key=lambda e: e.pop("_sort"))
    return events


@function_tool()
async def get_calendar_events(day: str = "today", days: int = 1) -> str:
    """Fetch Google Calendar events (supports recurring events) for 'today', 'kal', or YYYY-MM-DD."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("calendar events")
    try:
        items = await asyncio.to_thread(read_calendar_range, day=day, days=days)
        if not items:
            return f"📅 {day} ke liye calendar mein koi event nahi hai."
        return wrap_untrusted("Google Calendar", items)
    except Exception as exc:
        return f"❌ Calendar fetch nahi ho paya: {exc}"


@function_tool()
async def add_calendar_event(title: str, start: str, minutes: int = 30) -> str:
    """Open Google Calendar pre-filled with a new event so the user can review and save."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("adding calendar events")
    clean = (title or "").strip()[:120]
    raw = (start or "").strip().replace("T", " ")
    dt: datetime | None = None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%H:%M"):
        try:
            dt = datetime.strptime(raw[:19], fmt)
            if fmt == "%H:%M":
                dt = datetime.combine(date.today(), dt.time())
                if dt < datetime.now():
                    dt += timedelta(days=1)
            break
        except ValueError:
            continue
    if not clean or dt is None:
        return "❌ Title aur valid start time ('YYYY-MM-DD HH:MM') do."
    end_dt = dt + timedelta(minutes=max(5, min(int(minutes or 30), 480)))
    fmt_gcal = "%Y%m%dT%H%M%S"
    url = (
        "https://calendar.google.com/calendar/render?action=TEMPLATE"
        f"&text={quote(clean)}"
        f"&dates={dt.strftime(fmt_gcal)}/{end_dt.strftime(fmt_gcal)}"
    )
    webbrowser.open(url)
    log_action(
        "voice", "add_calendar_event", {"title": clean, "start": start}, "opened"
    )
    return f"📅 Google Calendar mein '{clean}' open kar diya — Save pe click kar do."


def _quick_weather(city: str) -> str:
    if not city:
        return "City set nahi hai (NOVA_HOME_CITY ya memory mein bata do)."
    try:
        geo = httpx.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "en"},
            timeout=10,
        ).json()
        results = geo.get("results") or []
        if not results:
            return f"Weather place nahi mila: {city}"
        place = results[0]
        wx = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto",
                "forecast_days": 1,
            },
            timeout=10,
        ).json()
        cur = wx.get("current", {})
        daily = wx.get("daily", {})
        return (
            f"{place.get('name', city)}: {cur.get('temperature_2m')}°C "
            f"(max {daily.get('temperature_2m_max', ['?'])[0]}°C, "
            f"rain chance {daily.get('precipitation_probability_max', ['?'])[0]}%)"
        )
    except Exception as exc:
        return f"Weather unavailable: {type(exc).__name__}"


@function_tool()
async def get_morning_brief(city: str = "") -> str:
    """Get a complete morning briefing: weather, calendar, reminders, unread email, and top news."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("personal morning brief")
    import asyncio

    target_city = (
        city or os.getenv("NOVA_HOME_CITY", "") or os.getenv("USER_CITY", "")
    ).strip()
    weather_txt = await asyncio.to_thread(_quick_weather, target_city)
    sections = [
        f"☀️ Good morning! ({datetime.now().strftime('%A, %d %b %Y')})",
        f"🌤️ Weather: {weather_txt}",
    ]

    try:
        ev = await asyncio.to_thread(read_calendar_range, "today", 1)
        sections.append(
            "📅 Calendar: "
            + (
                "; ".join(f"{e['when']} — {e['title']}" for e in ev[:5])
                if ev
                else "Aaj koi event nahi."
            )
        )
    except Exception as exc:
        sections.append(f"📅 Calendar: {exc}")

    def _load_rem_rows():
        with _LOCK, connect() as con:
            return con.execute(
                "SELECT due, text FROM reminders WHERE done = 0 ORDER BY due ASC LIMIT 5"
            ).fetchall()

    rem_rows = await asyncio.to_thread(_load_rem_rows)
    if rem_rows:
        rem_txt = "; ".join(
            f"{datetime.fromtimestamp(due).strftime('%I:%M %p').lstrip('0')} — {txt}"
            for due, txt in rem_rows
        )
        sections.append(f"⏰ Reminders: {rem_txt}")
    else:
        sections.append("⏰ Reminders: Clear.")

    try:
        from Tools.send_email import fetch_unread_gmail

        mail = await asyncio.to_thread(fetch_unread_gmail, limit=3)
        if mail["messages"]:
            mail_txt = "; ".join(
                f"{m['from']}: {m['subject']}" for m in mail["messages"]
            )
            sections.append(f"📧 Unread Mail ({mail['unread_total']}): {mail_txt}")
        else:
            sections.append("📧 Unread Mail: Inbox clean!")
    except Exception:
        sections.append("📧 Unread Mail: Gmail IMAP credentials set nahi hain.")

    try:
        import feedparser

        feed = await asyncio.to_thread(
            feedparser.parse, "https://feeds.bbci.co.uk/news/world/asia/india/rss.xml"
        )
        tops = "; ".join(
            e.get("title", "") for e in (feed.entries or [])[:3] if e.get("title")
        )
        if tops:
            sections.append(f"📰 Top India News: {tops}")
    except Exception:
        pass

    if os.getenv("GITHUB_USERNAME", "").strip() or os.getenv("GITHUB_TOKEN", "").strip():
        try:
            from Tools.github_profile import (
                _compute_streak,
                _fetch_contributions,
                _fetch_pending_items,
                _resolve_username,
            )

            gh_user = await _resolve_username()
            gh_days, _ = await _fetch_contributions(gh_user, use_cache=True)
            gh_stats = _compute_streak(gh_days)
            gh_pending = await _fetch_pending_items(gh_user, include_authored=True)
            today_txt = (
                "done today" if gh_stats["committed_today"] else "no commit yet today"
            )
            sections.append(
                f"🐙 GitHub (@{gh_user}): {gh_stats['current_streak']}d streak ({today_txt}) "
                f"| {len(gh_pending)} open PR/issue(s)"
            )
        except Exception:
            pass

    return "\n".join(sections)


@function_tool()
async def get_productivity_summary(period: str = "daily") -> str:
    """Summarize real actions, completed tasks, reminders, and API usage for daily/weekly/monthly."""
    key = (period or "daily").strip().lower()
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(key, 1)
    cutoff = time.time() - days * 86400.0

    def _query() -> dict[str, Any]:
        with _LOCK, connect() as con:
            actions_cnt = int(
                con.execute("SELECT COUNT(*) FROM actions WHERE ts >= ?", (cutoff,)).fetchone()[0]
                or 0
            )
            top_tools = con.execute(
                "SELECT tool, COUNT(*) c FROM actions WHERE ts >= ? GROUP BY tool ORDER BY c DESC LIMIT 5",
                (cutoff,),
            ).fetchall()
            rem_open = int(
                con.execute("SELECT COUNT(*) FROM reminders WHERE done = 0").fetchone()[0] or 0
            )
            api_calls = 0
            api_ok = 0
            try:
                api_calls, api_ok = con.execute(
                    "SELECT COUNT(*), COALESCE(SUM(ok), 0) FROM api_usage WHERE ts >= ?",
                    (cutoff,),
                ).fetchone()
            except Exception:
                pass
            plans_done = 0
            try:
                plans_done = int(
                    con.execute(
                        "SELECT COUNT(*) FROM task_plans WHERE status = 'completed' AND updated_ts >= ?",
                        (cutoff,),
                    ).fetchone()[0]
                    or 0
                )
            except Exception:
                pass
        return {
            "actions": actions_cnt,
            "top_tools": [(str(t), int(c)) for t, c in top_tools],
            "open_reminders": rem_open,
            "api_calls": int(api_calls or 0),
            "api_ok": int(api_ok or 0),
            "plans_done": plans_done,
        }

    data = await asyncio.to_thread(_query)
    label = key if key in ("daily", "weekly", "monthly") else "daily"
    top_txt = (
        ", ".join(f"{name} ({cnt})" for name, cnt in data["top_tools"])
        if data["top_tools"]
        else "none yet"
    )
    api_txt = (
        f"{data['api_ok']}/{data['api_calls']} succeeded"
        if data["api_calls"]
        else "no cloud API calls recorded"
    )
    log_action("productivity", "get_productivity_summary", {"period": label}, f"actions={data['actions']}")
    return (
        f"Productivity Summary ({label}, last {days} day(s)):\n"
        f"- Actions executed: {data['actions']}\n"
        f"- Autonomous goal plans completed: {data['plans_done']}\n"
        f"- Open reminders: {data['open_reminders']}\n"
        f"- API reliability: {api_txt}\n"
        f"- Top tools: {top_txt}"
    )
