"""Live cricket scores, scorecards, match summaries, and alert watcher for Nova.

Primary provider: CricketData.org REST API (`CRICKETDATA_API_KEY` env var).
Secondary / fallback provider: `python-espncricinfo` (supports both legacy 0.5.x
on Python 3.10 and newer 1.x Playwright WebKit builds on Python 3.13+).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from livekit.agents import function_tool

from Tools.nova_store import kv_get, kv_set, log_action

logger = logging.getLogger("nova.live_cricket")

_CRICAPI_BASE = "https://api.cricapi.com/v1"
_HTTP_TIMEOUT_SEC = 12.0
_LIST_CACHE_TTL_SEC = 30.0
_MATCHES_CACHE_TTL_SEC = 300.0
_DETAIL_CACHE_TTL_SEC = 60.0
_SCORECARD_CACHE_TTL_SEC = 120.0
_COMPLETED_CACHE_TTL_SEC = 21600.0  # 6 hours for finished matches
_MAX_MATCHES_CAP = 25
_LOW_QUOTA_THRESHOLD = 15
_SCORECARD_HIT_COST = 10
_MIN_WATCH_INTERVAL_SEC = 120
_MAX_WATCH_INTERVAL_SEC = 900

_KV_CACHE_PREFIX = "cricket_cache:"
_KV_QUOTA_KEY = "cricket_quota"

# Compact alias map so queries like "IND vs AUS" or "RCB" match full/short names.
_TEAM_ALIASES: dict[str, tuple[str, ...]] = {
    "ind": ("india", "ind"),
    "aus": ("australia", "aus"),
    "eng": ("england", "eng"),
    "nz": ("new zealand", "nz"),
    "sa": ("south africa", "rsa", "sa"),
    "pak": ("pakistan", "pak"),
    "sl": ("sri lanka", "sl"),
    "ban": ("bangladesh", "ban"),
    "wi": ("west indies", "wi"),
    "afg": ("afghanistan", "afg"),
    "zim": ("zimbabwe", "zim"),
    "ire": ("ireland", "ire"),
    "ned": ("netherlands", "ned"),
    "sco": ("scotland", "sco"),
    "usa": ("united states", "usa"),
    "uae": ("united arab emirates", "uae"),
    "oma": ("oman", "oma"),
    "nam": ("namibia", "nam"),
    "nep": ("nepal", "nep"),
    "thai": ("thailand", "thai"),
    "uzb": ("uzbekistan", "uzb"),
    "csk": ("chennai super kings", "csk"),
    "mi": ("mumbai indians", "mi"),
    "rcb": ("royal challengers bengaluru", "royal challengers bangalore", "rcb"),
    "kkr": ("kolkata knight riders", "kkr"),
    "srh": ("sunrisers hyderabad", "srh"),
    "rr": ("rajasthan royals", "rr"),
    "dc": ("delhi capitals", "dc"),
    "pbks": ("punjab kings", "pbks"),
    "gt": ("gujarat titans", "gt"),
    "lsg": ("lucknow super giants", "lsg"),
}

# In-memory cache backed by SQLite kv store (Tools/nova_store.py).
_cache: dict[str, tuple[float, float, Any]] = {}  # key -> (wall_ts, ttl, payload)
_quota: dict[str, Any] = {}

# Background pinned-match alert watcher state.
_watch_state: dict[str, Any] = {
    "task": None,
    "match_id": "",
    "match_name": "",
    "interval_sec": 180,
    "last_score": "",
    "last_status": "",
    "last_alert": "",
    "last_checked": "",
    "alerts": [],
    "last_signature": None,
}


def _get_cricketdata_api_key() -> str:
    return (
        os.getenv("CRICKETDATA_API_KEY", "").strip()
        or os.getenv("CRICAPI_KEY", "").strip()
    )


def _clear_cache() -> None:
    _cache.clear()
    _quota.clear()


def _load_quota() -> dict[str, Any]:
    if _quota:
        return dict(_quota)
    with contextlib.suppress(OSError, ValueError, TypeError):
        raw = kv_get(_KV_QUOTA_KEY)
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                _quota.update(parsed)
    return dict(_quota)


def _record_quota(info: Any) -> None:
    if not isinstance(info, dict):
        return
    hits_today = info.get("hitsToday")
    hits_limit = info.get("hitsLimit")
    if hits_today is None and hits_limit is None:
        return
    snapshot = {
        "day": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "hits_today": int(hits_today or 0),
        "hits_limit": int(hits_limit or 100),
        "updated_at": time.time(),
    }
    _quota.clear()
    _quota.update(snapshot)
    with contextlib.suppress(OSError, ValueError, TypeError):
        kv_set(_KV_QUOTA_KEY, json.dumps(snapshot))


def _remaining_quota() -> int | None:
    q = _load_quota()
    if not q or q.get("day") != datetime.now(timezone.utc).strftime("%Y-%m-%d"):
        return None
    return max(0, int(q.get("hits_limit", 100)) - int(q.get("hits_today", 0)))


def _quota_footer_note() -> str:
    rem = _remaining_quota()
    if rem is None:
        return ""
    if rem <= _LOW_QUOTA_THRESHOLD:
        return f" | Quota low: {rem} CricketData hits left today"
    return ""


def _cache_get(key: str, max_ttl: float | None = None) -> Any | None:
    now = time.time()
    entry = _cache.get(key)
    if entry is not None:
        ts, stored_ttl, value = entry
        ttl = min(stored_ttl, max_ttl) if max_ttl is not None else stored_ttl
        if (now - ts) <= ttl:
            return value
        _cache.pop(key, None)

    # Check persistent SQLite kv cache (survives restarts and protects daily quota).
    with contextlib.suppress(OSError, ValueError, TypeError):
        raw = kv_get(f"{_KV_CACHE_PREFIX}{key}")
        if not raw:
            return None
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and "ts" in parsed and "value" in parsed:
            stored_ttl = float(parsed.get("ttl") or 0)
            ttl = min(stored_ttl, max_ttl) if max_ttl is not None else stored_ttl
            ts = float(parsed["ts"])
            if (now - ts) <= ttl:
                _cache[key] = (ts, stored_ttl, parsed["value"])
                return parsed["value"]
    return None


def _cache_set(key: str, value: Any, ttl: float) -> None:
    now = time.time()
    _cache[key] = (now, ttl, value)
    with contextlib.suppress(OSError, ValueError, TypeError):
        kv_set(
            f"{_KV_CACHE_PREFIX}{key}",
            json.dumps({"ts": now, "ttl": ttl, "value": value}, ensure_ascii=False),
        )


def _format_local_time(raw_gmt: str) -> str:
    text = (raw_gmt or "").strip()
    if not text:
        return ""
    try:
        iso = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_dt = dt.astimezone()
        tz_label = local_dt.tzname() or "local"
        if "India" in tz_label:
            tz_label = "IST"
        return local_dt.strftime(f"%d %b %Y, %I:%M %p {tz_label}")
    except ValueError:
        return text


async def _cricapi_get(
    endpoint: str,
    params: dict[str, Any] | None = None,
    *,
    cache_ttl: float = _LIST_CACHE_TTL_SEC,
) -> dict[str, Any]:
    api_key = _get_cricketdata_api_key()
    if not api_key:
        raise RuntimeError("CRICKETDATA_API_KEY is not configured")

    extra = dict(params or {})
    cache_key = f"{endpoint}:{sorted(extra.items())}"
    cached = _cache_get(cache_key, max_ttl=cache_ttl)
    if cached is not None:
        return cached

    query = {"apikey": api_key, **extra}
    async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_SEC) as client:
        resp = await client.get(f"{_CRICAPI_BASE}/{endpoint}", params=query)
        resp.raise_for_status()
        payload = resp.json()

    if not isinstance(payload, dict):
        raise TypeError(f"Unexpected response from CricketData {endpoint}")

    _record_quota(payload.get("info"))

    status = str(payload.get("status") or "").lower()
    if status != "success":
        reason = payload.get("reason") or payload.get("info") or status or "unknown error"
        raise RuntimeError(f"CricketData API error: {reason}")

    # Finished matches stay immutable — keep them cached much longer to save quota.
    data = payload.get("data")
    effective_ttl = cache_ttl
    if isinstance(data, dict) and data.get("matchEnded"):
        effective_ttl = max(cache_ttl, _COMPLETED_CACHE_TTL_SEC)
    _cache_set(cache_key, payload, effective_ttl)
    return payload


def _normalize_cricscore_item(item: dict[str, Any]) -> dict[str, Any]:
    ms = str(item.get("ms") or "").lower()
    if ms not in ("live", "result", "fixture"):
        ms = "other"
    t1 = str(item.get("t1") or "").strip()
    t2 = str(item.get("t2") or "").strip()
    t1s = str(item.get("t1s") or "").strip()
    t2s = str(item.get("t2s") or "").strip()
    return {
        "id": str(item.get("id") or "").strip(),
        "name": f"{t1} vs {t2}".strip(" vs") or str(item.get("series") or "Match"),
        "teams": [t for t in (t1, t2) if t],
        "t1": t1,
        "t2": t2,
        "t1s": t1s,
        "t2s": t2s,
        "series": str(item.get("series") or "").strip(),
        "match_type": str(item.get("matchType") or "").upper(),
        "state": ms,
        "status": str(item.get("status") or "").strip(),
        "date_gmt": str(item.get("dateTimeGMT") or "").strip(),
        "venue": "",
        "toss": "",
        "winner": "",
        "scores": [],
        "batting_highlights": "",
        "bowling_highlights": "",
        "source": "cricketdata",
    }


def _extract_scorecard_highlights(data: dict[str, Any]) -> tuple[str, str]:
    scorecard = data.get("scorecard")
    if not isinstance(scorecard, list):
        return "", ""

    bat_lines: list[str] = []
    bowl_lines: list[str] = []
    for inn in scorecard[:2]:
        if not isinstance(inn, dict):
            continue
        inn_label = str(inn.get("inning") or "").replace(" Inning 1", "").strip()
        batting = [b for b in (inn.get("batting") or []) if isinstance(b, dict)]
        batting.sort(key=lambda b: int(b.get("r") or 0), reverse=True)
        top_bat = []
        for b in batting[:2]:
            name = (b.get("batsman") or {}).get("name") or "Batter"
            r, balls = b.get("r"), b.get("b")
            top_bat.append(f"{name} {r}({balls})" if balls is not None else f"{name} {r}")
        if top_bat:
            prefix = f"{inn_label}: " if inn_label else ""
            bat_lines.append(f"{prefix}{', '.join(top_bat)}")

        bowling = [b for b in (inn.get("bowling") or []) if isinstance(b, dict)]
        bowling.sort(key=lambda b: (int(b.get("w") or 0), -float(b.get("eco") or 99)), reverse=True)
        top_bowl = []
        for b in bowling[:2]:
            name = (b.get("bowler") or {}).get("name") or "Bowler"
            w, r, o = b.get("w"), b.get("r"), b.get("o")
            if r is not None and o is not None:
                top_bowl.append(f"{name} {w}/{r} ({o} ov)")
            else:
                top_bowl.append(f"{name} {w}w")
        if top_bowl:
            prefix = f"{inn_label}: " if inn_label else ""
            bowl_lines.append(f"{prefix}{', '.join(top_bowl)}")

    return " | ".join(bat_lines), " | ".join(bowl_lines)


def _normalize_current_match(item: dict[str, Any]) -> dict[str, Any]:
    started = bool(item.get("matchStarted"))
    ended = bool(item.get("matchEnded"))
    if started and not ended:
        state = "live"
    elif ended:
        state = "result"
    else:
        state = "fixture"
    score_list = item.get("score") if isinstance(item.get("score"), list) else []
    scores = [
        {
            "inning": str(s.get("inning") or "").strip(),
            "r": s.get("r"),
            "w": s.get("w"),
            "o": s.get("o"),
        }
        for s in score_list
        if isinstance(s, dict)
    ]
    teams = [str(t).strip() for t in (item.get("teams") or []) if str(t).strip()]
    toss_winner = str(item.get("tossWinner") or "").strip()
    toss_choice = str(item.get("tossChoice") or "").strip()
    toss = f"{toss_winner} elected to {toss_choice}" if (toss_winner and toss_choice) else toss_winner
    bat_hl, bowl_hl = _extract_scorecard_highlights(item)
    return {
        "id": str(item.get("id") or "").strip(),
        "name": str(item.get("name") or "").strip() or " vs ".join(teams) or "Match",
        "teams": teams,
        "t1": teams[0] if len(teams) > 0 else "",
        "t2": teams[1] if len(teams) > 1 else "",
        "t1s": "",
        "t2s": "",
        "series": "",
        "match_type": str(item.get("matchType") or "").upper(),
        "state": state,
        "status": str(item.get("status") or "").strip(),
        "date_gmt": str(item.get("dateTimeGMT") or item.get("date") or "").strip(),
        "venue": str(item.get("venue") or "").strip(),
        "toss": toss,
        "winner": str(item.get("matchWinner") or "").strip(),
        "scores": scores,
        "batting_highlights": bat_hl,
        "bowling_highlights": bowl_hl,
        "source": "cricketdata",
    }


_STATE_HINT_WORDS: dict[str, str] = {
    "recent": "result",
    "result": "result",
    "results": "result",
    "completed": "result",
    "finished": "result",
    "yesterday": "result",
    "kal": "result",
    "last": "result",
    "latest": "result",
    "previous": "result",
    "upcoming": "fixture",
    "fixture": "fixture",
    "fixtures": "fixture",
    "schedule": "fixture",
    "scheduled": "fixture",
    "tomorrow": "fixture",
    "next": "fixture",
    "live": "live",
    "current": "live",
    "now": "live",
    "ongoing": "live",
}
_WOMEN_OR_YOUTH_RE = re.compile(r"\b(?:women|woman|girls|u-?19|under[- ]?19|indw|rsaw|ausw|engw)\b", re.I)


def _contains_term(term: str, haystack: str) -> bool:
    return bool(re.search(rf"\b{re.escape(term)}\b", haystack))


def _extract_query_and_state_hint(query: str) -> tuple[str, str | None]:
    """Strip state words like 'recent'/'upcoming'/'yesterday' when team tokens are present."""
    raw = " ".join((query or "").lower().split())
    if not raw:
        return "", None
    words = [t for t in re.split(r"[\s,/-]+", raw) if t]
    preferred: str | None = None
    kept: list[str] = []
    for w in words:
        hint = _STATE_HINT_WORDS.get(w)
        if hint and preferred is None:
            preferred = hint
        elif not hint:
            kept.append(w)
    if not kept:
        return raw, preferred
    return " ".join(kept), preferred


def _sort_match_candidates(
    matches: list[dict[str, Any]],
    query: str,
    preferred_state: str | None = None,
) -> list[dict[str, Any]]:
    wants_women_or_youth = bool(_WOMEN_OR_YOUTH_RE.search(query or ""))

    def _rank(m: dict[str, Any]) -> tuple[int, int]:
        state_pen = 0
        if preferred_state and str(m.get("state") or "").lower() != preferred_state:
            state_pen = 1
        label = f"{m.get('name') or ''} {m.get('series') or ''}"
        squad_pen = 1 if (not wants_women_or_youth and _WOMEN_OR_YOUTH_RE.search(label)) else 0
        return (state_pen, squad_pen)

    return sorted(matches, key=_rank)


def _token_matches_haystack(token: str, haystack: str) -> bool:
    if _contains_term(token, haystack):
        return True
    aliases = _TEAM_ALIASES.get(token)
    if aliases:
        return any(_contains_term(a, haystack) for a in aliases)
    # Reverse lookup: full name like "india" matches code "[ind]".
    for code, names in _TEAM_ALIASES.items():
        if token in names and (_contains_term(code, haystack) or any(_contains_term(n, haystack) for n in names)):
            return True
    return False


def _matches_query(match: dict[str, Any], query: str) -> bool:
    q = " ".join((query or "").lower().split())
    if not q:
        return True
    mid = str(match.get("id") or "").lower()
    if q == mid:
        return True
    q_clean, _ = _extract_query_and_state_hint(q)
    haystack = " ".join(
        [
            str(match.get("name") or ""),
            str(match.get("series") or ""),
            str(match.get("venue") or ""),
            str(match.get("status") or ""),
            str(match.get("match_type") or ""),
            " ".join(match.get("teams") or []),
        ]
    ).lower()
    if _contains_term(q_clean, haystack):
        return True
    tokens = [t for t in re.split(r"[\s,/-]+", q_clean) if t and t not in ("vs", "v", "match")]
    return bool(tokens) and all(_token_matches_haystack(tok, haystack) for tok in tokens)


def _format_score_line(match: dict[str, Any]) -> str:
    scores = match.get("scores") or []
    if scores:
        parts = []
        for s in scores:
            r, w, o = s.get("r"), s.get("w"), s.get("o")
            inn = s.get("inning") or "Innings"
            score_txt = f"{r}/{w}" if (r is not None and w is not None) else str(r or "")
            if o is not None:
                score_txt = f"{score_txt} ({o} ov)".strip()
            parts.append(f"{inn}: {score_txt}".strip(": "))
        return " | ".join(parts)

    t1 = match.get("t1") or ""
    t2 = match.get("t2") or ""
    t1s = match.get("t1s") or ""
    t2s = match.get("t2s") or ""
    if t1s or t2s:
        left = f"{t1} {t1s}".strip()
        right = f"{t2} {t2s}".strip()
        return f"{left} vs {right}".strip()
    return ""


def _format_match_entry(match: dict[str, Any], index: int, *, detailed: bool = False) -> str:
    state_label = {
        "live": "LIVE",
        "result": "RESULT",
        "fixture": "UPCOMING",
    }.get(str(match.get("state") or "").lower(), "MATCH")
    fmt = f" [{match['match_type']}]" if match.get("match_type") else ""
    header = f"{index}. [{state_label}]{fmt} {match.get('name', 'Match')}"
    lines = [header]

    score_line = _format_score_line(match)
    if score_line:
        lines.append(f"   Score: {score_line}")
    if match.get("status"):
        lines.append(f"   Status: {match['status']}")
    if detailed:
        if match.get("series"):
            lines.append(f"   Series: {match['series']}")
        if match.get("venue"):
            lines.append(f"   Venue: {match['venue']}")
        if match.get("toss"):
            lines.append(f"   Toss: {match['toss']}")
        if match.get("date_gmt"):
            lines.append(f"   Start: {_format_local_time(match['date_gmt'])}")
        if match.get("batting_highlights"):
            lines.append(f"   Top Batting: {match['batting_highlights']}")
        if match.get("bowling_highlights"):
            lines.append(f"   Top Bowling: {match['bowling_highlights']}")
    elif match.get("state") == "fixture" and match.get("date_gmt"):
        lines.append(f"   Start: {_format_local_time(match['date_gmt'])}")
    return "\n".join(lines)


def _filter_by_status(matches: list[dict[str, Any]], status_filter: str) -> tuple[list[dict[str, Any]], str]:
    sf = (status_filter or "live").strip().lower()
    if sf in ("all", "any"):
        return matches, "all"
    if sf in ("recent", "result", "results", "completed", "finished"):
        return [m for m in matches if m["state"] == "result"], "recent"
    if sf in ("upcoming", "fixture", "fixtures", "schedule", "scheduled"):
        return [m for m in matches if m["state"] == "fixture"], "upcoming"
    return [m for m in matches if m["state"] == "live"], "live"


def _summarize_espn_match(match_obj: Any, match_id: str | int = "") -> dict[str, Any]:
    """Extract normalized match summary from python-espncricinfo 0.5.x or 1.x Match."""
    desc = str(
        getattr(match_obj, "description", None)
        or getattr(match_obj, "match_title", None)
        or f"Match {match_id}"
    ).strip()
    raw_status = str(getattr(match_obj, "status", "") or "").strip()
    current_summary = str(getattr(match_obj, "current_summary", "") or "").strip()
    result = str(getattr(match_obj, "result", "") or "").strip()

    status_low = f"{raw_status} {current_summary} {result}".lower()
    if any(k in status_low for k in ("won", "tied", "draw", "no result", "abandoned", "complete")):
        state = "result"
    elif any(k in status_low for k in ("live", "in progress", "innings", "stumps", "lunch", "tea")):
        state = "live"
    else:
        state = "fixture" if raw_status.lower() in ("fixture", "scheduled") else "live"

    status_text = current_summary or result or raw_status

    batting_highlights = ""
    batting_card = getattr(match_obj, "batting_scorecard", None)
    if isinstance(batting_card, list):
        top_batters: list[str] = []
        for innings in batting_card[:2]:
            if not isinstance(innings, list):
                continue
            batted = [
                b
                for b in innings
                if isinstance(b, dict) and b.get("batted", True) and b.get("runs") is not None
            ]
            batted.sort(key=lambda b: int(b.get("runs") or 0), reverse=True)
            for b in batted[:2]:
                name = b.get("name") or b.get("full_name") or "Batter"
                runs, balls = b.get("runs"), b.get("balls")
                top_batters.append(f"{name} {runs}({balls})" if balls is not None else f"{name} {runs}")
        batting_highlights = ", ".join(top_batters)

    bowling_highlights = ""
    bowling_card = getattr(match_obj, "bowling_scorecard", None)
    if isinstance(bowling_card, list):
        top_bowlers: list[str] = []
        for innings in bowling_card[:2]:
            if not isinstance(innings, list):
                continue
            bowlers = [b for b in innings if isinstance(b, dict) and b.get("wickets") is not None]
            bowlers.sort(key=lambda b: int(b.get("wickets") or 0), reverse=True)
            for b in bowlers[:2]:
                name = b.get("name") or b.get("full_name") or "Bowler"
                wkts = b.get("wickets")
                runs = b.get("runs") or b.get("conceded")
                top_bowlers.append(f"{name} {wkts}/{runs}" if runs is not None else f"{name} {wkts}w")
        bowling_highlights = ", ".join(top_bowlers)

    t1 = str(getattr(match_obj, "team_1_abbreviation", "") or "").strip()
    t2 = str(getattr(match_obj, "team_2_abbreviation", "") or "").strip()
    return {
        "id": str(getattr(match_obj, "match_id", match_id) or ""),
        "name": desc,
        "teams": [t for t in (t1, t2) if t],
        "t1": t1,
        "t2": t2,
        "t1s": "",
        "t2s": "",
        "series": str(getattr(match_obj, "series_name", "") or "").strip(),
        "match_type": str(getattr(match_obj, "match_class", "") or "").upper(),
        "state": state,
        "status": status_text,
        "date_gmt": str(getattr(match_obj, "date", "") or "").strip(),
        "venue": str(getattr(match_obj, "ground_name", "") or "").strip(),
        "toss": "",
        "winner": "",
        "scores": [],
        "batting_highlights": batting_highlights,
        "bowling_highlights": bowling_highlights,
        "source": "espncricinfo",
    }


def _fetch_espncricinfo_matches_sync(max_matches: int) -> list[dict[str, Any]]:
    from espncricinfo.match import Match

    if hasattr(Match, "get_matches_on"):
        refs = Match.get_matches_on()
        if not refs:
            refs = Match.get_recent_matches()
        results: list[dict[str, Any]] = []
        for ref in refs[:max_matches]:
            match_id = (
                ref.match_id
                if hasattr(ref, "match_id")
                else (ref[1] if isinstance(ref, (tuple, list)) and len(ref) > 1 else ref)
            )
            try:
                results.append(_summarize_espn_match(Match(match_id), match_id))
            except Exception as exc:
                logger.debug("Skipping ESPN match %s: %s", match_id, exc)
        return results

    from espncricinfo.summary import Summary

    summary = Summary()
    return [_summarize_espn_match(m, getattr(m, "match_id", "")) for m in summary.matches[:max_matches]]


def _fetch_espncricinfo_single_sync(match_id: int) -> dict[str, Any]:
    from espncricinfo.match import Match

    return _summarize_espn_match(Match(match_id), match_id)


async def _load_cricketdata_matches() -> list[dict[str, Any]]:
    payload = await _cricapi_get("cricScore", cache_ttl=_LIST_CACHE_TTL_SEC)
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return []
    return [_normalize_cricscore_item(it) for it in raw_items if isinstance(it, dict)]


async def _load_extended_matches() -> list[dict[str, Any]]:
    payload = await _cricapi_get("matches", params={"offset": 0}, cache_ttl=_MATCHES_CACHE_TTL_SEC)
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return []
    return [_normalize_current_match(it) for it in raw_items if isinstance(it, dict)]


async def _enrich_with_match_info(
    match: dict[str, Any],
    *,
    include_scorecard: bool = False,
) -> dict[str, Any]:
    mid = match.get("id")
    if not mid:
        return match

    endpoint = "match_info"
    ttl = _DETAIL_CACHE_TTL_SEC
    if include_scorecard and str(match.get("state") or "").lower() != "fixture":
        rem = _remaining_quota()
        if rem is None or rem >= _SCORECARD_HIT_COST:
            endpoint = "match_scorecard"
            ttl = _SCORECARD_CACHE_TTL_SEC
        else:
            logger.info("Skipping match_scorecard (%s hits left); using match_info", rem)
    elif include_scorecard:
        logger.debug("Skipping match_scorecard for upcoming fixture %s", mid)

    try:
        payload = await _cricapi_get(endpoint, params={"id": mid}, cache_ttl=ttl)
        data = payload.get("data")
        if not isinstance(data, dict):
            return match
        enriched = _normalize_current_match(data)
        if not enriched["scores"] and (match.get("t1s") or match.get("t2s")):
            enriched["t1"] = match.get("t1") or enriched["t1"]
            enriched["t2"] = match.get("t2") or enriched["t2"]
            enriched["t1s"] = match.get("t1s", "")
            enriched["t2s"] = match.get("t2s", "")
        if not enriched["series"] and match.get("series"):
            enriched["series"] = match["series"]
        return enriched
    except Exception as exc:
        logger.debug("%s enrichment skipped for %s: %s", endpoint, mid, exc)
        if endpoint == "match_scorecard":
            return await _enrich_with_match_info(match, include_scorecard=False)
        return match


def _extract_alert_signature(match: dict[str, Any]) -> tuple[str, int, int, int]:
    """Return (state, total_runs, total_wickets, innings_count) for change detection."""
    scores = match.get("scores") or []
    total_runs = sum(int(s.get("r") or 0) for s in scores)
    total_wkts = sum(int(s.get("w") or 0) for s in scores)
    return (str(match.get("state") or ""), total_runs, total_wkts, len(scores))


def _detect_match_events(
    prev: tuple[str, int, int, int] | None,
    curr: tuple[str, int, int, int],
    match: dict[str, Any],
) -> list[str]:
    if prev is None:
        return []
    prev_state, prev_runs, prev_wkts, prev_inn = prev
    curr_state, curr_runs, curr_wkts, curr_inn = curr
    events: list[str] = []
    if prev_state != "result" and curr_state == "result":
        events.append(f"Match ended: {match.get('status') or match.get('name')}")
    if curr_inn > prev_inn:
        events.append("New innings started")
    if curr_wkts > prev_wkts:
        delta = curr_wkts - prev_wkts
        events.append(f"WICKET! ({delta} wicket{'s' if delta > 1 else ''} fell)")
    if curr_runs // 50 > prev_runs // 50 and curr_runs > prev_runs:
        events.append(f"Team milestone: crossed {(curr_runs // 50) * 50} total runs")
    return events


async def _poll_watched_match_once() -> str | None:
    mid = str(_watch_state.get("match_id") or "")
    if not mid:
        return None
    base = {
        "id": mid,
        "name": _watch_state.get("match_name") or mid,
        "teams": [],
        "state": "live",
        "scores": [],
        "status": "",
        "source": "cricketdata",
    }
    enriched = await _enrich_with_match_info(base, include_scorecard=False)
    sig = _extract_alert_signature(enriched)
    events = _detect_match_events(_watch_state.get("last_signature"), sig, enriched)

    _watch_state["match_name"] = enriched.get("name") or _watch_state["match_name"]
    _watch_state["last_score"] = _format_score_line(enriched)
    _watch_state["last_status"] = enriched.get("status") or ""
    _watch_state["last_checked"] = datetime.now().strftime("%I:%M:%S %p")
    _watch_state["last_signature"] = sig

    if events:
        msg = f"{_watch_state['match_name']}: {'; '.join(events)}"
        if _watch_state["last_score"]:
            msg += f" ({_watch_state['last_score']})"
        _watch_state["last_alert"] = msg
        _watch_state["alerts"].append(msg)
        del _watch_state["alerts"][:-10]
        log_action("cricket", "watch_alert", {"match_id": mid}, msg)
        return msg
    return None


async def _watch_loop() -> None:
    try:
        while True:
            await asyncio.sleep(int(_watch_state.get("interval_sec") or 180))
            rem = _remaining_quota()
            if rem is not None and rem <= _LOW_QUOTA_THRESHOLD:
                _watch_state["last_alert"] = (
                    f"Auto-stopped cricket watch to save quota ({rem} hits left today)."
                )
                break
            await _poll_watched_match_once()
            sig = _watch_state.get("last_signature")
            if sig and sig[0] == "result":
                break
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        logger.warning("Cricket watch loop stopped: %s", exc)
    finally:
        _watch_state["task"] = None


@function_tool()
async def get_live_cricket_scores(
    query: str = "",
    status_filter: str = "live",
    max_matches: int = 10,
) -> str:
    """Get live cricket scores (and recent/upcoming matches) across matches worldwide.

    Report ONLY the exact teams, status, and start times returned — never mix up Women's/U19
    matches with Men's teams or guess unreturned fixtures.

    Args:
        query: Optional team, alias, tournament, or series filter (e.g., 'IND', 'India', 'RCB', 'BBL').
        status_filter: 'live' (default; falls back to recent results if none are live), 'recent', 'upcoming', or 'all'.
        max_matches: Maximum number of matches to return (1–25, default 10).
    """
    limit = max(1, min(_MAX_MATCHES_CAP, int(max_matches or 10)))
    matches: list[dict[str, Any]] = []
    source_used = "cricketdata"
    errors: list[str] = []

    if _get_cricketdata_api_key():
        try:
            matches = await _load_cricketdata_matches()
        except Exception as exc:
            errors.append(f"CricketData: {exc}")
            logger.warning("CricketData cricScore failed: %s", exc)
    else:
        errors.append("CRICKETDATA_API_KEY not set")

    if not matches:
        source_used = "espncricinfo"
        try:
            matches = await asyncio.to_thread(_fetch_espncricinfo_matches_sync, limit)
        except Exception as exc:
            errors.append(f"ESPNcricinfo: {exc}")
            logger.warning("ESPNcricinfo fallback failed: %s", exc)

    if not matches:
        detail = "; ".join(errors) if errors else "no data returned"
        log_action("cricket", "get_live_cricket_scores", {"query": query, "status": status_filter}, "error")
        return (
            f"Could not fetch live cricket scores right now ({detail}). "
            "Set CRICKETDATA_API_KEY in .env for reliable live scores."
        )

    if query.strip():
        matched = [m for m in matches if _matches_query(m, query)]
        # Fall back to /v1/matches (covers beyond the 7-day cricScore window).
        if not matched and source_used == "cricketdata" and _get_cricketdata_api_key():
            with contextlib.suppress(Exception):
                extended = await _load_extended_matches()
                matched = [m for m in extended if _matches_query(m, query)]
        if not matched:
            log_action("cricket", "get_live_cricket_scores", {"query": query, "status": status_filter}, "empty")
            return f"No cricket matches found matching '{query.strip()}'."
        matches = matched

    filtered, effective_status = _filter_by_status(matches, status_filter)
    note = ""
    if not filtered and effective_status == "live":
        recent = [m for m in matches if m["state"] == "result"]
        upcoming = [m for m in matches if m["state"] == "fixture"]
        if recent:
            filtered = recent
            note = "No matches are live right now — showing recent results instead.\n\n"
        elif upcoming:
            filtered = upcoming
            note = "No matches are live right now — showing upcoming fixtures instead.\n\n"

    shown = _sort_match_candidates(
        filtered,
        query,
        preferred_state=None if effective_status == "all" else (
            "result" if effective_status == "recent" else ("fixture" if effective_status == "upcoming" else "live")
        ),
    )[:limit]
    header_label = {
        "live": "Live Cricket Scores",
        "recent": "Recent Cricket Results",
        "upcoming": "Upcoming Cricket Matches",
        "all": "Cricket Matches (Live, Recent & Upcoming)",
    }.get(effective_status, "Cricket Scores")
    if query.strip():
        header_label += f" — '{query.strip()}'"

    body = "\n\n".join(_format_match_entry(m, idx, detailed=False) for idx, m in enumerate(shown, 1))
    footer = f"\n\n(Showing {len(shown)} of {len(filtered)} matches via {source_used}{_quota_footer_note()})"
    log_action(
        "cricket",
        "get_live_cricket_scores",
        {"query": query, "status": status_filter, "count": len(shown), "source": source_used},
        "ok",
    )
    return f"{header_label}:\n\n{note}{body}{footer}"


@function_tool()
async def get_live_match_summary(
    match_query: str = "",
    source: str = "auto",
    include_scorecard: bool = False,
) -> str:
    """Get a detailed live summary for a specific match or all currently live matches.

    Args:
        match_query: Team name/alias, series, CricketData match UUID, or numeric ESPNcricinfo match ID.
                     Leave empty to summarize all currently live matches (or top recent results).
        source: 'auto' (default), 'cricketdata', or 'espncricinfo'.
        include_scorecard: Set True when user asks for batting/bowling scorecard, top scorers, or toss
                           (costs 10 CricketData hits; only fetched for the first matched match).
    """
    q = (match_query or "").strip()
    src = (source or "auto").strip().lower()
    if src not in ("auto", "cricketdata", "espncricinfo"):
        src = "auto"

    if q.isdigit() and src in ("auto", "espncricinfo"):
        try:
            summary = await asyncio.to_thread(_fetch_espncricinfo_single_sync, int(q))
            log_action("cricket", "get_live_match_summary", {"query": q, "source": "espncricinfo"}, "ok")
            return f"Match Summary (ESPNcricinfo):\n\n{_format_match_entry(summary, 1, detailed=True)}"
        except Exception as exc:
            if src == "espncricinfo":
                log_action("cricket", "get_live_match_summary", {"query": q, "source": "espncricinfo"}, "error")
                return f"Could not load ESPNcricinfo match {q}: {exc}"
            logger.warning("ESPNcricinfo match %s failed, falling back: %s", q, exc)

    if src == "espncricinfo":
        try:
            espn_matches = await asyncio.to_thread(_fetch_espncricinfo_matches_sync, 10)
            if q:
                espn_matches = [m for m in espn_matches if _matches_query(m, q)]
            if not espn_matches:
                return f"No ESPNcricinfo matches found{' for ' + repr(q) if q else ''}."
            body = "\n\n".join(
                _format_match_entry(m, i, detailed=True) for i, m in enumerate(espn_matches[:5], 1)
            )
            log_action("cricket", "get_live_match_summary", {"query": q, "source": "espncricinfo"}, "ok")
            return f"Live Match Summary (ESPNcricinfo):\n\n{body}"
        except Exception as exc:
            log_action("cricket", "get_live_match_summary", {"query": q, "source": "espncricinfo"}, "error")
            return f"Could not fetch ESPNcricinfo summary right now: {exc}"

    matches: list[dict[str, Any]] = []
    if _get_cricketdata_api_key():
        try:
            matches = await _load_cricketdata_matches()
        except Exception as exc:
            logger.warning("CricketData list failed during summary: %s", exc)
            if src == "cricketdata":
                return f"Could not fetch match summary from CricketData: {exc}"

    if not matches and src == "auto":
        try:
            espn_matches = await asyncio.to_thread(_fetch_espncricinfo_matches_sync, 10)
            if q:
                espn_matches = [m for m in espn_matches if _matches_query(m, q)]
            if espn_matches:
                body = "\n\n".join(
                    _format_match_entry(m, i, detailed=True) for i, m in enumerate(espn_matches[:5], 1)
                )
                log_action("cricket", "get_live_match_summary", {"query": q, "source": "espncricinfo"}, "ok")
                return f"Live Match Summary (ESPNcricinfo):\n\n{body}"
        except Exception as exc:
            logger.warning("ESPNcricinfo fallback failed during summary: %s", exc)

    if not matches:
        return "Could not fetch live match summaries right now. Check CRICKETDATA_API_KEY in .env."

    note = ""
    if q:
        q_clean, preferred_state = _extract_query_and_state_hint(q)
        selected = [m for m in matches if _matches_query(m, q_clean)]
        if not selected and _get_cricketdata_api_key():
            with contextlib.suppress(Exception):
                extended = await _load_extended_matches()
                selected = [m for m in extended if _matches_query(m, q_clean)]
        if not selected:
            return f"No match found matching '{q}'."
        selected = _sort_match_candidates(selected, q_clean, preferred_state=preferred_state)
    else:
        selected = [m for m in matches if m["state"] == "live"]
        if not selected:
            selected = [m for m in matches if m["state"] == "result"][:5]
            note = "No matches are live right now — summarizing the latest completed matches.\n\n"
        if not selected:
            selected = matches[:5]

    # Cap scorecard (10 hits) strictly to the first match to protect the 100/day free quota.
    enriched = await asyncio.gather(
        *[
            _enrich_with_match_info(m, include_scorecard=(include_scorecard and i == 0))
            for i, m in enumerate(selected[:5])
        ]
    )
    body = "\n\n".join(_format_match_entry(m, i, detailed=True) for i, m in enumerate(enriched, 1))
    quota_note = _quota_footer_note()
    footer = f"\n\n({quota_note.removeprefix(' | ')})" if quota_note else ""
    log_action(
        "cricket",
        "get_live_match_summary",
        {"query": q, "count": len(enriched), "scorecard": include_scorecard, "source": "cricketdata"},
        "ok",
    )
    return f"Live Match Summary:\n\n{note}{body}{footer}"


@function_tool()
async def watch_cricket_match(
    action: str = "status",
    match_query: str = "",
    interval_sec: int = 180,
) -> str:
    """Pin a live cricket match to watch for wickets, milestones, and results.

    Args:
        action: 'start' to pin and watch a match, 'status' to check current watch/alerts, or 'stop' to cancel.
        match_query: Team name/alias or match ID to watch (required for 'start' unless one match is live).
        interval_sec: Poll interval in seconds (clamped 120–900, default 180 to save daily API quota).
    """
    act = (action or "status").strip().lower()
    if act == "stop":
        task = _watch_state.get("task")
        if isinstance(task, asyncio.Task) and not task.done():
            task.cancel()
        old_name = _watch_state.get("match_name") or ""
        _watch_state.update(
            {
                "task": None,
                "match_id": "",
                "match_name": "",
                "last_signature": None,
            }
        )
        log_action("cricket", "watch_cricket_match", {"action": "stop"}, "ok")
        return f"Stopped watching {old_name}." if old_name else "No cricket match watch was active."

    if act == "start":
        if not _get_cricketdata_api_key():
            return "Cannot start cricket watch: CRICKETDATA_API_KEY is not configured in .env."
        matches = await _load_cricketdata_matches()
        if match_query.strip():
            candidates = [m for m in matches if _matches_query(m, match_query)]
        else:
            candidates = [m for m in matches if m["state"] == "live"]
        if not candidates:
            return f"No matching live cricket match found to watch{' for ' + repr(match_query) if match_query else ''}."

        target = candidates[0]
        old_task = _watch_state.get("task")
        if isinstance(old_task, asyncio.Task) and not old_task.done():
            old_task.cancel()

        interval = max(_MIN_WATCH_INTERVAL_SEC, min(_MAX_WATCH_INTERVAL_SEC, int(interval_sec or 180)))
        _watch_state.update(
            {
                "match_id": target["id"],
                "match_name": target["name"],
                "interval_sec": interval,
                "last_score": _format_score_line(target),
                "last_status": target.get("status") or "",
                "last_alert": "",
                "last_checked": "",
                "alerts": [],
                "last_signature": None,
            }
        )
        await _poll_watched_match_once()
        _watch_state["task"] = asyncio.create_task(_watch_loop())
        log_action(
            "cricket",
            "watch_cricket_match",
            {"action": "start", "match_id": target["id"], "interval_sec": interval},
            "ok",
        )
        return (
            f"Now watching {_watch_state['match_name']} every {interval}s for wickets, 50-run milestones, "
            f"innings breaks, and final result.{_quota_footer_note()}"
        )

    # Default: status
    rem = _remaining_quota()
    quota_str = f"{rem} CricketData hits left today" if rem is not None else "Quota unknown"
    if not _watch_state.get("match_id"):
        return f"No cricket match is currently being watched. ({quota_str})"
    task = _watch_state.get("task")
    active = isinstance(task, asyncio.Task) and not task.done()
    parts = [
        f"Watching: {_watch_state['match_name']} ({'active' if active else 'stopped'})",
        f"Interval: {_watch_state['interval_sec']}s",
    ]
    if _watch_state.get("last_score"):
        parts.append(f"Last score: {_watch_state['last_score']}")
    if _watch_state.get("last_status"):
        parts.append(f"Status: {_watch_state['last_status']}")
    if _watch_state.get("last_alert"):
        parts.append(f"Last alert: {_watch_state['last_alert']}")
    if _watch_state.get("last_checked"):
        parts.append(f"Checked: {_watch_state['last_checked']}")
    parts.append(f"Quota: {quota_str}")
    return "\n".join(parts)
