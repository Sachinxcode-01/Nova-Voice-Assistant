"""GitHub Profile Analysis, Streak Reminders, PR/Issue Watch & Contribution Heatmap.

All five GitHub features in one module reusing Nova's existing building blocks:
- `httpx` for async REST + GraphQL calls (with short SQLite TTL caching)
- `Tools.nova_store` for WAL SQLite persistence, secret redaction & untrusted wrapping
- `Tools.reminder.set_reminder` for daily commit-streak reminders
- `Tools.widget_forge` for offline floating SVG contribution-heatmap widgets
"""

from __future__ import annotations

import contextlib
import html as html_lib
import json
import logging
import os
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Optional

import httpx
from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, redact, wrap_untrusted

logger = logging.getLogger(__name__)

_API_BASE = "https://api.github.com"
_GRAPHQL_URL = "https://api.github.com/graphql"
_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_CACHE_TTL_SEC = 300.0
_MAX_LANGUAGE_REPOS = 15

_GITHUB_SCHEMA = """
CREATE TABLE IF NOT EXISTS github_seen_items (
    item_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT,
    url TEXT,
    seen_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS github_cache (
    cache_key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    fetched_at REAL NOT NULL
);
"""

_LEARNING_RESOURCES: dict[str, list[str]] = {
    "Python": [
        "Real Python guides (realpython.com)",
        "Python Docs tutorial & typing docs (docs.python.org/3/tutorial/)",
        "FastAPI / pytest best practices (roadmap.sh/python)",
    ],
    "TypeScript": [
        "TypeScript Handbook (typescriptlang.org/docs/handbook/)",
        "Total TypeScript tutorials (totaltypescript.com)",
        "TypeScript roadmap (roadmap.sh/typescript)",
    ],
    "JavaScript": [
        "javascript.info modern JS guide",
        "MDN Web Docs JavaScript guide (developer.mozilla.org)",
        "You Don't Know JS Yet (github.com/getify/You-Dont-Know-JS)",
    ],
    "Go": [
        "A Tour of Go (go.dev/tour/)",
        "Effective Go (go.dev/doc/effective_go)",
        "Go by Example (gobyexample.com)",
    ],
    "Rust": [
        "The Rust Programming Language Book (doc.rust-lang.org/book/)",
        "Rustlings interactive exercises (github.com/rust-lang/rustlings)",
        "Rust by Example (doc.rust-lang.org/rust-by-example/)",
    ],
    "Kotlin": [
        "Kotlin Docs & Koans (kotlinlang.org/docs/home.html)",
        "Android Developers Kotlin basics (developer.android.com/kotlin)",
    ],
    "Java": [
        "dev.java official learning path",
        "Effective Java & roadmap.sh/java",
    ],
    "C++": [
        "learncpp.com modern C++ guide",
        "cppreference.com standard library reference",
    ],
    "C": [
        "Beej's Guide to C Programming (beej.us/guide/bgc/)",
        "cppreference.com C language docs",
    ],
    "C#": [
        "Microsoft Learn C# path (learn.microsoft.com/dotnet/csharp/)",
        "roadmap.sh/aspnet-core",
    ],
    "HTML": [
        "MDN HTML & accessibility guide (developer.mozilla.org)",
        "web.dev Learn HTML (web.dev/learn/html/)",
    ],
    "CSS": [
        "web.dev Learn CSS (web.dev/learn/css/)",
        "CSS-Tricks complete Flexbox & Grid guides",
    ],
    "SQL": [
        "SQLBolt interactive lessons (sqlbolt.com)",
        "Use The Index, Luke (use-the-index-luke.com)",
    ],
    "Shell": [
        "ShellCheck wiki & best practices (shellcheck.net)",
        "The Linux Command Line (linuxcommand.org)",
    ],
    "Dart": [
        "Dart Language Tour (dart.dev/language)",
        "Flutter Codelabs (docs.flutter.dev/codelabs)",
    ],
    "Swift": [
        "The Swift Programming Language (docs.swift.org/swift-book/)",
        "Hacking with Swift 100 Days (hackingwithswift.com)",
    ],
    "Ruby": [
        "Ruby official docs & TryRuby (ruby-lang.org)",
        "The Odin Project Ruby track",
    ],
    "PHP": [
        "PHP The Right Way (phptherightway.com)",
        "Laracasts PHP basics",
    ],
}


def _ensure_tables() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_GITHUB_SCHEMA)


def _get_cache(key: str, max_age: float = _CACHE_TTL_SEC) -> Any | None:
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute(
            "SELECT payload, fetched_at FROM github_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
    if not row:
        return None
    payload, fetched_at = row
    if (time.time() - float(fetched_at)) > max_age:
        return None
    try:
        return json.loads(payload)
    except Exception:
        return None


def _set_cache(key: str, data: Any) -> None:
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO github_cache (cache_key, payload, fetched_at) VALUES (?, ?, ?)",
            (key, json.dumps(data), time.time()),
        )


def _get_token() -> str:
    return os.getenv("GITHUB_TOKEN", "").strip()


def _headers(token: str = "") -> dict[str, str]:
    tok = token or _get_token()
    hdrs = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Nova-Voice-Assistant",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if tok:
        hdrs["Authorization"] = f"Bearer {tok}"
    return hdrs


def _clean_username(raw: str) -> str:
    user = (raw or "").strip().lstrip("@")
    if not user:
        return ""
    if not _USERNAME_RE.match(user):
        raise ValueError(f"Invalid GitHub username: {user!r}")
    return user


def _fmt_http_error(resp: httpx.Response) -> str:
    if resp.status_code == 401:
        return "GitHub token invalid or expired (401). Check GITHUB_TOKEN in .env."
    if resp.status_code == 403 and resp.headers.get("X-RateLimit-Remaining") == "0":
        return "GitHub API rate limit reached (403). Add GITHUB_TOKEN in .env for higher limits."
    if resp.status_code == 404:
        return "GitHub user or resource not found (404)."
    return f"GitHub API error ({resp.status_code}): {redact(resp.text[:160])}"


async def _resolve_username(
    username: str = "", client: Optional[httpx.AsyncClient] = None
) -> str:
    direct = _clean_username(username or os.getenv("GITHUB_USERNAME", ""))
    if direct:
        return direct
    token = _get_token()
    if not token:
        raise ValueError(
            "Set GITHUB_USERNAME (or GITHUB_TOKEN) in .env, or pass a GitHub username."
        )
    cached = _get_cache("auth_user", max_age=3600.0)
    if isinstance(cached, str) and _USERNAME_RE.match(cached):
        return cached
    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await cli.get(f"{_API_BASE}/user", headers=_headers(token))
        if resp.status_code != 200:
            raise RuntimeError(_fmt_http_error(resp))
        login = _clean_username(str(resp.json().get("login") or ""))
        if not login:
            raise RuntimeError("Could not determine GitHub login from GITHUB_TOKEN.")
        _set_cache("auth_user", login)
        return login
    finally:
        if own:
            await cli.aclose()


def _parse_iso_day(raw: str) -> Optional[date]:
    try:
        return datetime.strptime((raw or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _compute_streak(
    days: list[dict[str, Any]], *, today: Optional[date] = None
) -> dict[str, Any]:
    """Compute current/longest streaks and activity pattern stats from daily counts."""
    ref_today = today or date.today()
    counts: dict[date, int] = {}
    for entry in days:
        d = _parse_iso_day(str(entry.get("date") or ""))
        if d is None:
            continue
        counts[d] = counts.get(d, 0) + max(0, int(entry.get("count") or 0))

    total = sum(counts.values())
    active_dates = sorted(d for d, c in counts.items() if c > 0)
    today_count = counts.get(ref_today, 0)
    committed_today = today_count > 0

    # Current streak stays intact until midnight if yesterday had activity.
    cursor = ref_today if committed_today else (ref_today - timedelta(days=1))
    current_streak = 0
    while counts.get(cursor, 0) > 0:
        current_streak += 1
        cursor -= timedelta(days=1)

    longest_streak = 0
    run = 0
    prev: Optional[date] = None
    for d in active_dates:
        if prev is not None and (d - prev).days == 1:
            run += 1
        else:
            run = 1
        if run > longest_streak:
            longest_streak = run
        prev = d

    weekday_totals: dict[str, int] = defaultdict(int)
    month_totals: dict[str, int] = defaultdict(int)
    for d, c in counts.items():
        if c > 0:
            weekday_totals[d.strftime("%A")] += c
            month_totals[d.strftime("%Y-%m")] += c

    busiest_weekday = (
        max(weekday_totals.items(), key=lambda kv: kv[1])[0] if weekday_totals else "N/A"
    )
    peak_month = (
        max(month_totals.items(), key=lambda kv: kv[1])[0] if month_totals else "N/A"
    )
    peak_day_entry = max(
        ((d, c) for d, c in counts.items() if c > 0),
        key=lambda kv: kv[1],
        default=None,
    )
    peak_day = (
        {"date": peak_day_entry[0].isoformat(), "count": peak_day_entry[1]}
        if peak_day_entry is not None
        else None
    )

    return {
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "committed_today": committed_today,
        "today_count": today_count,
        "total_contributions": total,
        "active_days": len(active_dates),
        "busiest_weekday": busiest_weekday,
        "peak_month": peak_month,
        "peak_day": peak_day,
        "month_totals": dict(sorted(month_totals.items())),
    }


def _events_to_daily_counts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert GitHub REST events into approximate daily contribution counts."""
    by_day: Counter[str] = Counter()
    for ev in events:
        if not isinstance(ev, dict):
            continue
        day = str(ev.get("created_at") or "")[:10]
        if not _parse_iso_day(day):
            continue
        etype = str(ev.get("type") or "")
        payload = ev.get("payload") or {}
        if etype == "PushEvent":
            # GitHub occasionally omits commits list; fall back to size or 1 push.
            n = payload.get("size")
            if n is None:
                n = len(payload.get("commits") or []) or 1
            by_day[day] += max(1, int(n))
        elif etype in {
            "PullRequestEvent",
            "PullRequestReviewEvent",
            "IssuesEvent",
            "IssueCommentEvent",
            "CreateEvent",
            "ReleaseEvent",
        }:
            by_day[day] += 1
    return [{"date": d, "count": c} for d, c in sorted(by_day.items())]


def _summarize_events(events: list[dict[str, Any]], limit: int = 10) -> list[str]:
    """Turn raw GitHub events into concise human-readable activity lines."""
    lines: list[str] = []
    for ev in events:
        if len(lines) >= max(1, min(limit, 30)):
            break
        if not isinstance(ev, dict):
            continue
        etype = str(ev.get("type") or "")
        repo = str((ev.get("repo") or {}).get("name") or "unknown/repo")
        payload = ev.get("payload") or {}
        day = str(ev.get("created_at") or "")[:10]
        if etype == "PushEvent":
            ref = str(payload.get("ref") or "").replace("refs/heads/", "")
            commits = payload.get("size")
            if commits is None:
                commits = len(payload.get("commits") or []) or 1
            branch = f" ({ref})" if ref else ""
            lines.append(f"[{day}] Pushed {commits} commit(s) to {repo}{branch}")
        elif etype == "PullRequestEvent":
            action = str(payload.get("action") or "updated")
            pr = payload.get("pull_request") or {}
            title = str(pr.get("title") or "").strip()[:80]
            suffix = f": {title}" if title else ""
            lines.append(f"[{day}] PR {action} in {repo}{suffix}")
        elif etype == "PullRequestReviewEvent":
            pr = payload.get("pull_request") or {}
            num = pr.get("number")
            label = f"#{num}" if num else "PR"
            lines.append(f"[{day}] Reviewed {label} in {repo}")
        elif etype == "IssuesEvent":
            action = str(payload.get("action") or "updated")
            issue = payload.get("issue") or {}
            title = str(issue.get("title") or "").strip()[:80]
            suffix = f": {title}" if title else ""
            lines.append(f"[{day}] Issue {action} in {repo}{suffix}")
        elif etype == "IssueCommentEvent":
            issue = payload.get("issue") or {}
            num = issue.get("number")
            lines.append(f"[{day}] Commented on #{num or '?'} in {repo}")
        elif etype == "CreateEvent":
            rtype = str(payload.get("ref_type") or "ref")
            ref = str(payload.get("ref") or "")
            label = f" {ref}" if ref else ""
            lines.append(f"[{day}] Created {rtype}{label} in {repo}")
        elif etype == "ReleaseEvent":
            rel = payload.get("release") or {}
            tag = str(rel.get("tag_name") or "release")
            lines.append(f"[{day}] Published release {tag} in {repo}")
        elif etype == "ForkEvent":
            lines.append(f"[{day}] Forked {repo}")
        elif etype == "WatchEvent":
            lines.append(f"[{day}] Starred {repo}")
    return lines


def _suggest_resources(language: str) -> list[str]:
    if language in _LEARNING_RESOURCES:
        return _LEARNING_RESOURCES[language]
    slug = re.sub(r"[^a-z0-9]+", "-", language.lower()).strip("-")
    return [
        f"Official {language} documentation",
        f"Roadmap & practice projects (roadmap.sh/{slug})" if slug else "roadmap.sh",
    ]


def _contribution_level(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 3:
        return min(4, count)
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.50:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def _build_heatmap_html(
    username: str,
    days: list[dict[str, Any]],
    stats: dict[str, Any],
    source_note: str,
    *,
    today: Optional[date] = None,
) -> str:
    """Build a self-contained offline dark HTML widget with inline SVG heatmap & monthly bars."""
    ref_today = today or date.today()
    counts: dict[date, int] = {}
    for entry in days:
        d = _parse_iso_day(str(entry.get("date") or ""))
        if d is not None:
            counts[d] = counts.get(d, 0) + max(0, int(entry.get("count") or 0))

    # Align grid to full weeks (Sunday=0 .. Saturday=6) ending on ref_today.
    num_weeks = 53 if len(counts) > 100 else 14
    end_sunday_offset = (ref_today.weekday() + 1) % 7
    grid_end = ref_today + timedelta(days=(6 - end_sunday_offset))
    grid_start = grid_end - timedelta(days=num_weeks * 7 - 1)
    max_count = max(counts.values(), default=0)

    palette = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    cell = 11
    gap = 3
    step = cell + gap
    svg_w = num_weeks * step + 28
    svg_h = 7 * step + 24

    rects: list[str] = []
    cur = grid_start
    for w in range(num_weeks):
        for r in range(7):
            if cur <= ref_today:
                c = counts.get(cur, 0)
                lvl = _contribution_level(c, max_count)
                x = 24 + w * step
                y = 16 + r * step
                tip = html_lib.escape(
                    f"{cur.isoformat()}: {c} contribution{'s' if c != 1 else ''}"
                )
                rects.append(
                    f"<rect x='{x}' y='{y}' width='{cell}' height='{cell}' rx='2' "
                    f"fill='{palette[lvl]}'><title>{tip}</title></rect>"
                )
            cur += timedelta(days=1)

    day_labels = [(1, "M"), (3, "W"), (5, "F")]
    labels_svg = "".join(
        f"<text x='4' y='{16 + row * step + 9}' fill='#8b949e' font-size='9'>{lbl}</text>"
        for row, lbl in day_labels
    )

    months = list((stats.get("month_totals") or {}).items())[-12:]
    bar_max = max((v for _, v in months), default=1) or 1
    bar_w = max(18, min(38, int(520 / max(1, len(months))) - 6))
    bar_gap = 6
    bars_svg_parts: list[str] = []
    for idx, (ym, val) in enumerate(months):
        bh = max(4, int((val / bar_max) * 58))
        bx = idx * (bar_w + bar_gap) + 6
        by = 64 - bh
        safe_ym = html_lib.escape(ym)
        bars_svg_parts.append(
            f"<rect x='{bx}' y='{by}' width='{bar_w}' height='{bh}' rx='3' fill='#39d353'>"
            f"<title>{safe_ym}: {val}</title></rect>"
            f"<text x='{bx + bar_w / 2:.1f}' y='78' text-anchor='middle' fill='#8b949e' font-size='9'>"
            f"{html_lib.escape(ym[5:])}</text>"
        )
    bars_w = max(200, len(months) * (bar_w + bar_gap) + 12)

    safe_user = html_lib.escape(username)
    safe_note = html_lib.escape(source_note)
    today_badge = "Done today" if stats.get("committed_today") else "No commit yet today"
    badge_color = "#39d353" if stats.get("committed_today") else "#f0883e"

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>GitHub Contributions - @{safe_user}</title>"
        "<style>"
        "*{box-sizing:border-box}"
        "body{margin:0;padding:16px;background:#0d1117;color:#e6edf3;"
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;font-size:13px}"
        ".hdr{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}"
        ".hdr h1{font-size:16px;margin:0;font-weight:600}"
        f".badge{{padding:3px 9px;border-radius:999px;font-size:11px;background:#161b22;border:1px solid {badge_color};color:{badge_color}}}"
        ".stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:14px}"
        ".card{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:8px 10px}"
        ".k{font-size:11px;color:#8b949e}.v{font-size:18px;font-weight:700;margin-top:2px}"
        ".panel{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:10px;margin-bottom:10px;overflow-x:auto}"
        ".ptitle{font-size:11px;color:#8b949e;margin-bottom:6px;display:flex;justify-content:space-between}"
        ".legend{display:flex;align-items:center;gap:4px;font-size:10px;color:#8b949e}"
        ".sw{width:10px;height:10px;border-radius:2px;display:inline-block}"
        ".note{font-size:11px;color:#8b949e;margin-top:4px}"
        "</style></head><body>"
        f"<div class='hdr'><h1>@{safe_user} &middot; GitHub Activity</h1><span class='badge'>{today_badge}</span></div>"
        "<div class='stats'>"
        f"<div class='card'><div class='k'>Current Streak</div><div class='v'>{stats['current_streak']}d</div></div>"
        f"<div class='card'><div class='k'>Longest Streak</div><div class='v'>{stats['longest_streak']}d</div></div>"
        f"<div class='card'><div class='k'>Total</div><div class='v'>{stats['total_contributions']}</div></div>"
        f"<div class='card'><div class='k'>Busiest Day</div><div class='v' style='font-size:14px;padding-top:4px'>{html_lib.escape(str(stats['busiest_weekday']))}</div></div>"
        "</div>"
        "<div class='panel'>"
        "<div class='ptitle'><span>Contribution Heatmap</span>"
        "<span class='legend'>Less "
        + "".join(f"<i class='sw' style='background:{c}'></i>" for c in palette)
        + " More</span></div>"
        f"<svg width='{svg_w}' height='{svg_h}' viewBox='0 0 {svg_w} {svg_h}' role='img' aria-label='GitHub contribution heatmap'>"
        f"{labels_svg}{''.join(rects)}</svg></div>"
        "<div class='panel'><div class='ptitle'><span>Monthly Trend</span>"
        f"<span>Peak: {html_lib.escape(str(stats['peak_month']))}</span></div>"
        f"<svg width='{bars_w}' height='84' viewBox='0 0 {bars_w} 84' role='img' aria-label='Monthly contributions bar chart'>"
        f"{''.join(bars_svg_parts)}</svg></div>"
        f"<div class='note'>{safe_note}</div></body></html>"
    )


async def _fetch_public_events(
    username: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
    max_pages: int = 3,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    cache_key = f"events:{username.lower()}:{max_pages}"
    if use_cache:
        cached = _get_cache(cache_key)
        if isinstance(cached, list):
            return cached
    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    events: list[dict[str, Any]] = []
    try:
        hdrs = _headers()
        endpoint = "events" if _get_token() else "events/public"
        for page in range(1, max(1, min(max_pages, 3)) + 1):
            resp = await cli.get(
                f"{_API_BASE}/users/{username}/{endpoint}",
                params={"per_page": 100, "page": page},
                headers=hdrs,
            )
            if resp.status_code != 200:
                if page == 1:
                    raise RuntimeError(_fmt_http_error(resp))
                break
            batch = resp.json()
            if not isinstance(batch, list) or not batch:
                break
            events.extend(batch)
            if len(batch) < 100:
                break
    finally:
        if own:
            await cli.aclose()
    if use_cache:
        _set_cache(cache_key, events)
    return events


async def _fetch_contributions(
    username: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
    use_cache: bool = True,
) -> tuple[list[dict[str, Any]], str]:
    """Fetch daily contribution counts via GraphQL (with token) or public events fallback."""
    token = _get_token()
    cache_key = f"contrib:{username.lower()}:{'gql' if token else 'ev'}"
    if use_cache:
        cached = _get_cache(cache_key)
        if isinstance(cached, dict) and isinstance(cached.get("days"), list):
            return cached["days"], str(cached.get("source_note") or "")

    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    try:
        if token:
            query = """
            query($login: String!) {
              user(login: $login) {
                contributionsCollection {
                  contributionCalendar {
                    weeks {
                      contributionDays { date contributionCount }
                    }
                  }
                }
              }
            }
            """
            resp = await cli.post(
                _GRAPHQL_URL,
                json={"query": query, "variables": {"login": username}},
                headers=_headers(token),
            )
            if resp.status_code != 200:
                raise RuntimeError(_fmt_http_error(resp))
            body = resp.json()
            if body.get("errors"):
                msg = str((body["errors"][0] or {}).get("message") or "GraphQL error")
                raise RuntimeError(f"GitHub GraphQL error: {redact(msg)}")
            user_node = (body.get("data") or {}).get("user")
            if not user_node:
                raise RuntimeError(f"GitHub user @{username} not found.")
            weeks = (
                user_node.get("contributionsCollection", {})
                .get("contributionCalendar", {})
                .get("weeks", [])
            )
            days = [
                {
                    "date": str(d.get("date") or ""),
                    "count": int(d.get("contributionCount") or 0),
                }
                for w in weeks
                for d in (w.get("contributionDays") or [])
            ]
            note = "Source: GitHub GraphQL contribution calendar (last 365 days)."
        else:
            events = await _fetch_public_events(
                username, client=cli, max_pages=3, use_cache=use_cache
            )
            days = _events_to_daily_counts(events)
            note = (
                "Source: Public GitHub events (last ~90 days / 300 events max). "
                "Add GITHUB_TOKEN in .env for the full 365-day contribution calendar."
            )
    finally:
        if own:
            await cli.aclose()

    if use_cache:
        _set_cache(cache_key, {"days": days, "source_note": note})
    return days, note


async def _fetch_language_totals(
    username: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
    max_repos: int = _MAX_LANGUAGE_REPOS,
    use_cache: bool = True,
) -> tuple[list[tuple[str, int, float]], int]:
    """Aggregate language byte totals across the user's most recently pushed non-fork repos."""
    cache_key = f"langs:{username.lower()}:{max_repos}"
    if use_cache:
        cached = _get_cache(cache_key)
        if isinstance(cached, dict) and isinstance(cached.get("items"), list):
            items = [(str(a), int(b), float(c)) for a, b, c in cached["items"]]
            return items, int(cached.get("repo_count") or 0)

    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    try:
        hdrs = _headers()
        resp = await cli.get(
            f"{_API_BASE}/users/{username}/repos",
            params={"per_page": 50, "sort": "pushed", "direction": "desc", "type": "owner"},
            headers=hdrs,
        )
        if resp.status_code != 200:
            raise RuntimeError(_fmt_http_error(resp))
        repos = [
            r
            for r in (resp.json() if isinstance(resp.json(), list) else [])
            if isinstance(r, dict) and not r.get("fork")
        ][:max_repos]

        totals: Counter[str] = Counter()
        for repo in repos:
            full_name = str(repo.get("full_name") or "")
            if not full_name or "/" not in full_name:
                continue
            lresp = await cli.get(
                f"{_API_BASE}/repos/{full_name}/languages",
                headers=hdrs,
            )
            if lresp.status_code == 200 and isinstance(lresp.json(), dict):
                for lang, nbytes in lresp.json().items():
                    if isinstance(nbytes, (int, float)) and nbytes > 0:
                        totals[str(lang)] += int(nbytes)
            elif repo.get("language"):
                totals[str(repo["language"])] += 1
    finally:
        if own:
            await cli.aclose()

    grand_total = sum(totals.values()) or 1
    items = [
        (lang, nbytes, round((nbytes / grand_total) * 100.0, 1))
        for lang, nbytes in totals.most_common()
    ]
    if use_cache:
        _set_cache(cache_key, {"items": items, "repo_count": len(repos)})
    return items, len(repos)


async def _fetch_pending_items(
    username: str,
    *,
    include_authored: bool = True,
    client: Optional[httpx.AsyncClient] = None,
) -> list[dict[str, str]]:
    """Query pending PR reviews, assigned PRs/issues, and optionally open authored items."""
    token = _get_token()
    queries: list[tuple[str, str]] = []
    if token:
        queries.append(("review", f"is:open is:pr review-requested:{username}"))
        queries.append(("assigned", f"is:open assignee:{username}"))
    if include_authored or not token:
        queries.append(("authored_pr", f"is:open is:pr author:{username}"))
        queries.append(("authored_issue", f"is:open is:issue author:{username}"))

    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    seen_urls: set[str] = set()
    items: list[dict[str, str]] = []
    try:
        hdrs = _headers(token)
        for kind, q in queries:
            resp = await cli.get(
                f"{_API_BASE}/search/issues",
                params={"q": q, "per_page": 10, "sort": "updated"},
                headers=hdrs,
            )
            if resp.status_code != 200:
                if not items:
                    raise RuntimeError(_fmt_http_error(resp))
                continue
            for it in (resp.json().get("items") or []):
                if not isinstance(it, dict):
                    continue
                url = str(it.get("html_url") or "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                repo_url = str(it.get("repository_url") or "")
                repo_name = "/".join(repo_url.split("/")[-2:]) if "/" in repo_url else ""
                items.append(
                    {
                        "key": f"{kind}:{url}",
                        "kind": kind,
                        "number": str(it.get("number") or ""),
                        "repo": repo_name,
                        "title": str(it.get("title") or "").strip()[:120],
                        "url": url,
                        "updated_at": str(it.get("updated_at") or "")[:10],
                    }
                )
    finally:
        if own:
            await cli.aclose()
    return items


def _mark_seen_batch(items: list[dict[str, str]]) -> tuple[list[dict[str, str]], bool]:
    """Record items in github_seen_items. Returns (new_items, was_first_seed)."""
    _ensure_tables()
    now = time.time()
    with _LOCK, contextlib.closing(connect()) as con, con:
        existing_count = int(
            con.execute(
                "SELECT COUNT(*) FROM github_seen_items WHERE kind != 'streak'"
            ).fetchone()[0]
        )
        known = {
            row[0]
            for row in con.execute("SELECT item_key FROM github_seen_items").fetchall()
        }
        new_items: list[dict[str, str]] = []
        for it in items:
            key = it["key"]
            if key not in known:
                new_items.append(it)
                con.execute(
                    "INSERT OR IGNORE INTO github_seen_items "
                    "(item_key, kind, title, url, seen_at) VALUES (?, ?, ?, ?, ?)",
                    (key, it["kind"], it.get("title", ""), it.get("url", ""), now),
                )
    return new_items, existing_count == 0


def _claim_daily_streak_alert(username: str, day_iso: str) -> bool:
    """Return True once per (username, day) when a streak reminder should fire."""
    _ensure_tables()
    key = f"streak:{username.lower()}:{day_iso}"
    with _LOCK, contextlib.closing(connect()) as con, con:
        row = con.execute(
            "SELECT 1 FROM github_seen_items WHERE item_key = ?", (key,)
        ).fetchone()
        if row:
            return False
        con.execute(
            "INSERT INTO github_seen_items (item_key, kind, title, url, seen_at) "
            "VALUES (?, 'streak', ?, '', ?)",
            (key, f"Streak reminder for {username} ({day_iso})", time.time()),
        )
    return True


async def check_github_updates_once(
    username: str = "",
    *,
    client: Optional[httpx.AsyncClient] = None,
    today: Optional[date] = None,
    now_hour: Optional[int] = None,
) -> list[dict[str, str]]:
    """Background watcher tick: detect new pending PRs/issues and optional streak nudge."""
    if os.getenv("NOVA_GITHUB_WATCH_ENABLED", "1").strip().lower() in (
        "0",
        "false",
        "no",
    ):
        return []
    if not (username or os.getenv("GITHUB_USERNAME", "").strip() or _get_token()):
        return []

    user = await _resolve_username(username, client=client)
    alerts: list[dict[str, str]] = []

    pending = await _fetch_pending_items(user, include_authored=False, client=client)
    new_items, seeded = _mark_seen_batch(pending)
    if not seeded:
        for it in new_items[:5]:
            alerts.append(
                {
                    "type": "pending",
                    "title": it["title"],
                    "repo": it["repo"],
                    "kind": it["kind"],
                    "url": it["url"],
                    "message": (
                        f"New GitHub {it['kind'].replace('_', ' ')} in "
                        f"{it['repo'] or 'a repo'}: {it['title']}"
                    ),
                }
            )

    try:
        remind_hour = int(os.getenv("NOVA_GITHUB_STREAK_REMINDER_HOUR", "20") or "20")
    except ValueError:
        remind_hour = 20
    cur_hour = datetime.now().hour if now_hour is None else now_hour
    ref_today = today or date.today()
    if cur_hour >= remind_hour:
        days, _ = await _fetch_contributions(user, client=client, use_cache=True)
        stats = _compute_streak(days, today=ref_today)
        if stats["current_streak"] > 0 and not stats["committed_today"]:
            if _claim_daily_streak_alert(user, ref_today.isoformat()):
                alerts.append(
                    {
                        "type": "streak",
                        "title": f"Keep your {stats['current_streak']}-day streak alive",
                        "repo": "",
                        "kind": "streak",
                        "url": f"https://github.com/{user}",
                        "message": (
                            f"GitHub streak reminder for @{user}: you have a "
                            f"{stats['current_streak']}-day streak and no commits logged yet today."
                        ),
                    }
                )
    return alerts


# ---------------------------------------------------------------------------
# LiveKit Voice Tools (registered in agent.py)
# ---------------------------------------------------------------------------


@function_tool()
async def github_commit_streak(
    username: str = "", set_daily_reminder_time: str = ""
) -> str:
    """Track GitHub daily commit streak and optionally schedule a streak reminder."""
    try:
        user = await _resolve_username(username)
        days, note = await _fetch_contributions(user)
        stats = _compute_streak(days)
        status = (
            f"Committed today ({stats['today_count']} contribution(s))"
            if stats["committed_today"]
            else "No commit logged yet today"
        )
        lines = [
            f"GitHub Streak for @{user}:",
            f"- Current streak: {stats['current_streak']} day(s)",
            f"- Longest streak: {stats['longest_streak']} day(s)",
            f"- Today: {status}",
            f"- Total contributions: {stats['total_contributions']} across {stats['active_days']} active day(s)",
        ]
        if stats.get("peak_day"):
            pd = stats["peak_day"]
            lines.append(f"- Peak day: {pd['date']} ({pd['count']} contribution(s))")
        lines.append(note)
        if set_daily_reminder_time.strip():
            from Tools.reminder import set_reminder

            rem_text = f"Push a GitHub commit to keep @{user}'s coding streak alive!"
            rem_res = await set_reminder(
                rem_text, time_duration=set_daily_reminder_time.strip(), reminder_type="github_streak"
            )
            lines.append(f"Reminder: {rem_res}")
        log_action("voice", "github_commit_streak", {"user": user}, "ok")
        return "\n".join(lines)
    except Exception as exc:
        return f"Could not check GitHub streak: {redact(str(exc))}"


@function_tool()
async def github_language_insights(username: str = "", top_n: int = 5) -> str:
    """Analyze most used GitHub languages and suggest tailored learning resources."""
    try:
        user = await _resolve_username(username)
        items, repo_count = await _fetch_language_totals(user)
        if not items:
            return f"No language data found in @{user}'s non-fork repositories."
        top = items[: max(1, min(int(top_n), 10))]
        lines = [
            f"Top GitHub languages for @{user} (from {repo_count} recent non-fork repo(s)):"
        ]
        for idx, (lang, _, pct) in enumerate(top, start=1):
            resources = "; ".join(_suggest_resources(lang)[:2])
            lines.append(f"{idx}. {lang} ({pct}%) — Learn: {resources}")
        log_action("voice", "github_language_insights", {"user": user}, "ok")
        return "\n".join(lines)
    except Exception as exc:
        return f"Could not analyze GitHub languages: {redact(str(exc))}"


@function_tool()
async def github_recent_activity(username: str = "", limit: int = 10) -> str:
    """Summarize recent GitHub repository activity (pushes, PRs, issues, releases)."""
    try:
        user = await _resolve_username(username)
        events = await _fetch_public_events(user, max_pages=1)
        summary = _summarize_events(events, limit=limit)
        if not summary:
            return f"No recent GitHub activity found for @{user}."
        out = f"Recent GitHub activity for @{user}:\n" + "\n".join(f"- {s}" for s in summary)
        log_action("voice", "github_recent_activity", {"user": user}, "ok")
        return wrap_untrusted("github", out)
    except Exception as exc:
        return f"Could not fetch recent GitHub activity: {redact(str(exc))}"


@function_tool()
async def github_pending_items(
    username: str = "", include_authored: bool = True
) -> str:
    """Check pending GitHub pull requests (reviews/authored) and open issues."""
    try:
        user = await _resolve_username(username)
        items = await _fetch_pending_items(user, include_authored=include_authored)
        if not items:
            return f"No open pending PRs or issues found for @{user}."
        labels = {
            "review": "Review requested PR",
            "assigned": "Assigned item",
            "authored_pr": "Open PR",
            "authored_issue": "Open issue",
        }
        lines = [f"Pending GitHub items for @{user} ({len(items)}):"]
        for it in items[:15]:
            tag = labels.get(it["kind"], it["kind"])
            repo = f"{it['repo']}#{it['number']}" if it["repo"] else f"#{it['number']}"
            lines.append(f"- [{tag}] {repo}: {it['title']} ({it['url']})")
        log_action("voice", "github_pending_items", {"user": user, "count": len(items)}, "ok")
        return wrap_untrusted("github", "\n".join(lines))
    except Exception as exc:
        return f"Could not check pending GitHub items: {redact(str(exc))}"


@function_tool()
async def github_visualize_contributions(
    username: str = "", open_widget: bool = True
) -> str:
    """Create and open a floating offline SVG contribution-heatmap widget for GitHub."""
    try:
        user = await _resolve_username(username)
        days, note = await _fetch_contributions(user)
        stats = _compute_streak(days)
        widget_html = _build_heatmap_html(user, days, stats, note)

        from Tools.widget_forge import reopen_widget_window, save_widget

        safe_user = re.sub(r"[^A-Za-z0-9_-]", "_", user)[:40] or "user"
        wid = f"gh_{safe_user}"
        record = save_widget(
            title=f"GitHub Contributions - @{user}",
            widget_type="custom",
            html_content=widget_html,
            width=860,
            height=380,
            is_pinned=0,
            widget_id=wid,
        )
        launched = False
        if open_widget:
            launched = bool(reopen_widget_window(wid).get("launched"))
        log_action("voice", "github_visualize_contributions", {"user": user, "wid": wid}, "ok")
        status = (
            f"Opened heatmap widget ({record['widget_id']})."
            if launched
            else f"Saved heatmap widget ({record['widget_id']})."
        )
        return (
            f"{status}\n"
            f"- Streak: {stats['current_streak']}d current / {stats['longest_streak']}d longest\n"
            f"- Total: {stats['total_contributions']} contributions across {stats['active_days']} active day(s)\n"
            f"- Pattern: busiest on {stats['busiest_weekday']}, peak month {stats['peak_month']}\n"
            f"{note}"
        )
    except Exception as exc:
        return f"Could not visualize GitHub contributions: {redact(str(exc))}"


_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def _clean_repo(raw: str) -> str:
    repo = (raw or "").strip().strip("/")
    if not _REPO_RE.match(repo) or ".." in repo:
        raise ValueError(f"Invalid repository slug (expected owner/repo): {raw!r}")
    return repo


async def _fetch_pr_summary(
    repo: str,
    number: int,
    *,
    client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    own = client is None
    cli = client or httpx.AsyncClient(timeout=15.0)
    try:
        hdrs = _headers()
        pr_resp = await cli.get(f"{_API_BASE}/repos/{repo}/pulls/{number}", headers=hdrs)
        if pr_resp.status_code != 200:
            raise RuntimeError(_fmt_http_error(pr_resp))
        pr = pr_resp.json()
        head_sha = str(((pr.get("head") or {}).get("sha")) or "")
        checks: list[dict[str, str]] = []
        if head_sha:
            cr = await cli.get(
                f"{_API_BASE}/repos/{repo}/commits/{head_sha}/check-runs",
                params={"per_page": 30},
                headers=hdrs,
            )
            if cr.status_code == 200 and isinstance(cr.json(), dict):
                for run in (cr.json().get("check_runs") or []):
                    if isinstance(run, dict):
                        checks.append(
                            {
                                "name": str(run.get("name") or "check"),
                                "status": str(run.get("status") or ""),
                                "conclusion": str(run.get("conclusion") or ""),
                            }
                        )
        return {
            "repo": repo,
            "number": number,
            "title": str(pr.get("title") or "").strip(),
            "state": "merged" if pr.get("merged") else str(pr.get("state") or "open"),
            "draft": bool(pr.get("draft")),
            "author": str((pr.get("user") or {}).get("login") or "unknown"),
            "head": str((pr.get("head") or {}).get("ref") or ""),
            "base": str((pr.get("base") or {}).get("ref") or ""),
            "additions": int(pr.get("additions") or 0),
            "deletions": int(pr.get("deletions") or 0),
            "changed_files": int(pr.get("changed_files") or 0),
            "mergeable": pr.get("mergeable"),
            "url": str(pr.get("html_url") or f"https://github.com/{repo}/pull/{number}"),
            "checks": checks,
        }
    finally:
        if own:
            await cli.aclose()


@function_tool()
async def github_pr_summary(repo: str, number: int) -> str:
    """Summarize a GitHub pull request's diff stats, branch state, and CI check status."""
    try:
        slug = _clean_repo(repo)
        pr_num = int(number)
        if pr_num <= 0:
            return "PR number must be a positive integer."
        info = await _fetch_pr_summary(slug, pr_num)
        checks = info["checks"]
        failed = [c["name"] for c in checks if c["conclusion"] in ("failure", "timed_out", "cancelled")]
        passed = sum(1 for c in checks if c["conclusion"] == "success")
        pending = sum(1 for c in checks if c["status"] != "completed")
        if checks:
            ci_line = f"{passed} passed, {len(failed)} failed, {pending} running (of {len(checks)})"
            if failed:
                ci_line += f" — failing: {', '.join(failed[:5])}"
        else:
            ci_line = "No check-runs reported"
        draft_tag = " (draft)" if info["draft"] else ""
        text = (
            f"PR {slug}#{info['number']}: {info['title']}\n"
            f"- State: {info['state']}{draft_tag} | Author: @{info['author']}\n"
            f"- Branch: {info['head']} -> {info['base']}\n"
            f"- Diff: +{info['additions']} / -{info['deletions']} across {info['changed_files']} file(s)\n"
            f"- CI: {ci_line}\n"
            f"- URL: {info['url']}"
        )
        log_action("voice", "github_pr_summary", {"repo": slug, "pr": pr_num}, "ok")
        return wrap_untrusted("github", text)
    except Exception as exc:
        return f"Could not summarize PR: {redact(str(exc))}"


@function_tool()
async def github_draft_issue(
    repo: str, title: str, body: str = "", confirmed: bool = False
) -> str:
    """Preview (and optionally create after confirmation) a GitHub issue/bug report."""
    try:
        slug = _clean_repo(repo)
        clean_title = (title or "").strip()[:180]
        if not clean_title:
            return "Issue title cannot be empty."
        clean_body = redact((body or "").strip())[:4000]
        if not confirmed:
            return (
                f"GitHub Issue Draft (preview — NOT created yet):\n"
                f"- Repo: {slug}\n"
                f"- Title: {clean_title}\n"
                f"- Body:\n{clean_body or '(no body)'}\n\n"
                "Ask the user to confirm, then call github_draft_issue with confirmed=True."
            )
        token = _get_token()
        if not token:
            return "Creating a GitHub issue requires GITHUB_TOKEN in .env."
        from safety_gate import guard_action

        blocked = await guard_action(
            "github_draft_issue", f"Create GitHub issue in {slug}: {clean_title}"
        )
        if blocked:
            return blocked
        async with httpx.AsyncClient(timeout=15.0) as cli:
            resp = await cli.post(
                f"{_API_BASE}/repos/{slug}/issues",
                json={"title": clean_title, "body": clean_body},
                headers=_headers(token),
            )
        if resp.status_code not in (200, 201):
            return _fmt_http_error(resp)
        data = resp.json()
        url = str(data.get("html_url") or "")
        num = data.get("number")
        log_action("voice", "github_draft_issue", {"repo": slug, "issue": num}, "created")
        return f"Created GitHub issue {slug}#{num}: {clean_title}\n{url}"
    except Exception as exc:
        return f"Could not draft/create GitHub issue: {redact(str(exc))}"
