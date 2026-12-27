"""Web search for Nova — Tavily API primary, DuckDuckGo HTML fallback, browser optional.

Seedha titles/snippets/links laata hai taaki Nova bol kar answer de sake.
Agar user ko browser mein kholna ho to `open_in_browser=True` pass karo.
"""

from __future__ import annotations

import asyncio
import html
import os
import re
import urllib.parse
import webbrowser

import httpx
from livekit.agents import function_tool

from Tools.nova_store import log_action, wrap_untrusted


def _search_tavily(query: str, max_results: int = 5) -> list[dict[str, str]]:
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY not set")
    resp = httpx.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": max_results,
            "include_answer": False,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return [
        {
            "title": str(item.get("title", ""))[:120],
            "url": str(item.get("url", "")),
            "snippet": str(item.get("content", ""))[:260],
        }
        for item in (resp.json().get("results") or [])[:max_results]
    ]


def _search_ddg(query: str, max_results: int = 5) -> list[dict[str, str]]:
    resp = httpx.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query},
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        timeout=15,
        follow_redirects=True,
    )
    resp.raise_for_status()
    blocks = re.findall(
        r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        resp.text,
        re.S,
    )
    snippets = re.findall(
        r'class="result__snippet"[^>]*>(.*?)</(?:a|div)>',
        resp.text,
        re.S,
    )
    results: list[dict[str, str]] = []
    for idx, (href, raw_title) in enumerate(blocks[:max_results]):
        title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        snip = html.unescape(re.sub(r"<[^>]+>", "", snippets[idx] if idx < len(snippets) else "")).strip()
        results.append({"title": title[:120], "url": html.unescape(href), "snippet": snip[:260]})
    return results


_UNEXPECTED_STT_SCRIPT_RE = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff]"
)
_BLOCKED_SEARCH_TRIVIA = frozenset(
    {
        "today's date",
        "todays date",
        "current date",
        "current time",
        "what time is it",
        "what is the time",
        "how to greet like a friend",
    }
)


def is_foreign_stt_noise(text: str, lan: str | None = None) -> bool:
    """True when transcript contains CJK/Hangul/Cyrillic/Arabic STT noise during HI/KN/EN use."""
    raw = (text or "").strip()
    if not raw or not _UNEXPECTED_STT_SCRIPT_RE.search(raw):
        return False
    active = (os.getenv("LAN", "Hindi") if lan is None else lan).strip().lower()
    if not active:
        return True
    return any(tok in active for tok in ("hindi", "hinglish", "kannada", "english")) or active in ("hi", "hi-in", "kn", "kn-in", "en", "en-in", "en-us")


@function_tool()
async def search_web(query: str, open_in_browser: bool = False) -> str:
    """Search the web and return live results (Tavily + DDG fallback), or open in browser.

    ONLY call when the user explicitly asks to search or look up real-time/external info.
    NEVER call for date/time ('today's date'), greetings ('how to greet'), background chatter,
    single syllables, or garbled foreign-script STT noise.
    """
    q = (query or "").strip()
    if not q:
        return "❌ Search query khaali hai."

    if open_in_browser:
        url = f"https://www.bing.com/search?q={urllib.parse.quote_plus(q)}"
        try:
            await asyncio.to_thread(webbrowser.open_new_tab, url)
            return f"✅ '{q}' ke liye browser mein search open kar diya hai."
        except Exception as exc:
            return f"❌ Browser open karne mein error: {exc}"

    if q.lower().strip(" ?.!") in _BLOCKED_SEARCH_TRIVIA:
        return "No web search needed — ignore unrelated trivia/noise or use get_time_info only if explicitly asked."

    try:
        import time as _time
        from Tools.time_volume_bright import _LAST_USER_UTTERANCE

        last_txt = str(_LAST_USER_UTTERANCE.get("text") or "")
        last_at = float(_LAST_USER_UTTERANCE.get("at") or 0.0)
        if last_txt and (_time.monotonic() - last_at) <= 15.0 and is_foreign_stt_noise(last_txt):
            return "No web search requested — ignore background STT noise and stay silent."
    except Exception:
        pass

    from Tools.human_core import human_core

    human_core.on_tool_start("search_web", {"query": q})
    source = "Tavily"
    try:
        hits = await asyncio.to_thread(_search_tavily, q)
    except Exception:
        source = "DuckDuckGo"
        try:
            hits = await asyncio.to_thread(_search_ddg, q)
        except Exception:
            url = f"https://www.bing.com/search?q={urllib.parse.quote_plus(q)}"
            await asyncio.to_thread(webbrowser.open_new_tab, url)
            return f"⚠️ Live search fail hua, isliye '{q}' browser mein khol diya."

    await asyncio.to_thread(
        log_action, "voice", "search_web", {"query": q, "source": source}, f"{len(hits)} hits"
    )
    if not hits:
        return f"ℹ️ '{q}' ke liye koi result nahi mila."
    return wrap_untrusted(f"{source} web search", hits)
