"""Full voice-driven Instagram Web controller for Nova.

Reuses Nova's dedicated persistent Edge Playwright profile from
`Tools/browser_control.py` so the user logs in once manually (Nova never asks
for, types, or stores passwords/OTPs, and never bypasses CAPTCHAs or 2FA).

Three focused tools:
- `instagram_navigate`: open Home, Reels, Explore, Messages/DMs, Notifications,
  Profile, Saved, Stories, Search users/pages/hashtags, @username, #hashtag,
  or check login/page status.
- `instagram_reel_action`: play, pause, toggle play, next/scroll down, prev/scroll
  up, restart, mute/unmute, like/unlike, save/unsave, follow, open/close/scroll
  comments, comment (2-step confirmed), copy link, open audio, read caption.
- `instagram_message`: open/read DM inbox or a friend's chat, send a DM
  (2-step confirmed), or share the currently playing Reel/post to a friend
  (2-step confirmed).
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Optional, Sequence
from urllib.parse import quote, urlparse

from livekit.agents import function_tool

from Tools.browser_control import _WORKER, _missing_msg, _playwright_available
from Tools.nova_store import log_action, wrap_untrusted
from safety_gate import safety_gate

logger = logging.getLogger("nova.instagram_control")

_IG_BASE = "https://www.instagram.com"
_IG_HOSTS = frozenset({"instagram.com", "www.instagram.com"})
_HANDLE_RE = re.compile(r"^[a-zA-Z0-9._]{1,60}$")
_STATIC_TARGETS: dict[str, str] = {
    "home": f"{_IG_BASE}/",
    "feed": f"{_IG_BASE}/",
    "reels": f"{_IG_BASE}/reels/",
    "reel": f"{_IG_BASE}/reels/",
    "explore": f"{_IG_BASE}/explore/",
    "messages": f"{_IG_BASE}/direct/inbox/",
    "dm": f"{_IG_BASE}/direct/inbox/",
    "dms": f"{_IG_BASE}/direct/inbox/",
    "inbox": f"{_IG_BASE}/direct/inbox/",
    "notifications": f"{_IG_BASE}/accounts/activity/",
    "activity": f"{_IG_BASE}/accounts/activity/",
    "saved": f"{_IG_BASE}/accounts/saved/",
    "bookmarks": f"{_IG_BASE}/accounts/saved/",
    "stories": f"{_IG_BASE}/",
    "story": f"{_IG_BASE}/",
    "profile": f"{_IG_BASE}/",
    "me": f"{_IG_BASE}/",
    "my_profile": f"{_IG_BASE}/",
}


def _is_allowed_ig_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    return (
        parsed.scheme in ("http", "https")
        and (parsed.hostname or "").lower() in _IG_HOSTS
    )


def _sanitize_handle(raw: str) -> str:
    return (raw or "").strip().lstrip("@#").strip("/ ")


def _resolve_instagram_url(target: str, query: str = "") -> tuple[str, str]:
    """Return `(url, mode)` for a navigation request. Raises ValueError on bad input."""
    t = (target or "home").strip()
    t_low = t.lower()
    q = (query or "").strip()

    if t_low == "status":
        return "", "status"
    if t_low in ("search", "find"):
        if not q:
            return f"{_IG_BASE}/explore/", "search"
        return "", "search"
    if t_low in ("profile", "me", "my_profile"):
        if q:
            handle = _sanitize_handle(q)
            if not _HANDLE_RE.fullmatch(handle):
                raise ValueError(f"Invalid Instagram username '{q}'.")
            return f"{_IG_BASE}/{handle}/", "open"
        return f"{_IG_BASE}/", "my_profile"
    if t_low in ("saved", "bookmarks"):
        return f"{_IG_BASE}/", "saved"
    if t_low in ("stories", "story"):
        return f"{_IG_BASE}/", "story"
    if t_low in _STATIC_TARGETS:
        return _STATIC_TARGETS[t_low], "open"
    if t.startswith(("http://", "https://")):
        if not _is_allowed_ig_url(t):
            raise ValueError("Only instagram.com URLs are allowed.")
        return t, "open"
    if t.startswith("#") or t_low in ("hashtag", "tag"):
        tag = _sanitize_handle(q if t_low in ("hashtag", "tag") else t)
        if not _HANDLE_RE.fullmatch(tag):
            raise ValueError(f"Invalid Instagram hashtag '{tag}'.")
        return f"{_IG_BASE}/explore/tags/{quote(tag)}/", "open"
    if t.startswith("@") or t_low in ("user", "page", "account"):
        handle = _sanitize_handle(q if t_low in ("user", "page", "account") else t)
        if not _HANDLE_RE.fullmatch(handle):
            raise ValueError(f"Invalid Instagram username '{handle}'.")
        return f"{_IG_BASE}/{handle}/", "open"
    if _HANDLE_RE.fullmatch(t):
        return f"{_IG_BASE}/{t}/", "open"
    raise ValueError(
        f"Unknown Instagram target '{target}'. Try home, reels, explore, messages, "
        "notifications, profile, saved, stories, search, @username, or #hashtag."
    )


def _is_guest_blocked(action_desc: str) -> tuple[bool, str]:
    try:
        from Tools.voice_id import guest_guard_message, is_guest_blocked

        if is_guest_blocked():
            return True, guest_guard_message(action_desc)
    except Exception:
        pass
    return False, ""


def _mode_guard(description: str) -> Optional[str]:
    if safety_gate.is_aborted():
        return "🛑 Aborted by user (Esc × 2)."
    mode = getattr(safety_gate, "mode", "background")
    if mode == "dry-run":
        return f"[dry-run] Would {description}."
    if mode == "guide":
        return f"[guide] Please {description} manually in the Instagram window."
    return None


async def _run_on_browser(fn: Any, timeout: float = 30.0) -> Any:
    return await asyncio.to_thread(_WORKER.run, fn, timeout)


def _is_login_required(page: Any) -> bool:
    url = str(getattr(page, "url", "") or "").lower()
    if "/accounts/login" in url or "/challenge/" in url:
        return True
    try:
        return bool(page.locator('input[name="password"], input[type="password"]').first.is_visible(timeout=250))
    except Exception:
        return False


def _login_prompt_msg() -> str:
    return (
        "🔐 Instagram login required in Nova's Edge browser window. "
        "Please sign in manually (including any 2FA/verification), then repeat your command."
    )


def _ensure_on_instagram(page: Any, target_url: str = _IG_BASE + "/") -> None:
    cur = str(getattr(page, "url", "") or "").lower()
    if "instagram.com" not in cur:
        page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
        page.wait_for_timeout(1200)


def _find_visible_aria_button(page: Any, labels: Sequence[str]) -> Optional[Any]:
    """Return the clickable control matching the first aria-label currently inside the viewport."""
    try:
        vh = page.evaluate("() => window.innerHeight || 800")
    except Exception:
        vh = 800

    for label in labels:
        for selector in (
            f'button:has(svg[aria-label="{label}"])',
            f'[role="button"]:has(svg[aria-label="{label}"])',
            f'svg[aria-label="{label}"]',
            f'button[aria-label="{label}"]',
            f'[role="button"][aria-label="{label}"]',
            f'a[aria-label="{label}"]',
        ):
            try:
                loc = page.locator(selector)
                count = min(loc.count(), 25)
                for idx in range(count):
                    el = loc.nth(idx)
                    if not el.is_visible(timeout=150):
                        continue
                    box = el.bounding_box()
                    if box and box["height"] > 0 and -20 <= box["y"] <= vh + 20:
                        return el
            except Exception:
                continue
    return None


def _click_visible_aria(page: Any, labels: Sequence[str], *, timeout: int = 4000) -> bool:
    el = _find_visible_aria_button(page, labels)
    if el is None:
        return False
    el.click(timeout=timeout)
    return True


def _control_active_video(page: Any, op: str) -> str:
    """Execute play/pause/toggle/restart/mute/unmute on the most visible `<video>`."""
    script = """
    (op) => {
      const vids = Array.from(document.querySelectorAll('video'));
      if (!vids.length) return 'no_video';
      const vh = window.innerHeight || 800;
      let best = vids[0];
      let bestVis = -1;
      for (const v of vids) {
        const r = v.getBoundingClientRect();
        const vis = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
        if (vis > bestVis) { bestVis = vis; best = v; }
      }
      if (op === 'play') { best.play().catch(() => {}); return 'playing'; }
      if (op === 'pause') { best.pause(); return 'paused'; }
      if (op === 'toggle_play') {
        if (best.paused) { best.play().catch(() => {}); return 'playing'; }
        best.pause(); return 'paused';
      }
      if (op === 'restart') { best.currentTime = 0; best.play().catch(() => {}); return 'restarted'; }
      if (op === 'mute') { best.muted = true; return 'muted'; }
      if (op === 'unmute') { best.muted = false; return 'unmuted'; }
      return 'unknown';
    }
    """
    return str(page.evaluate(script, op))


@function_tool()
async def instagram_navigate(target: str = "home", query: str = "") -> str:
    """Open Instagram in Nova's dedicated Edge window and navigate or search.

    Args:
        target: One of 'home', 'reels', 'explore', 'messages'/'dm', 'notifications',
                'profile'/'me', 'saved', 'stories', 'search', 'status', '@username',
                '#hashtag', or an instagram.com URL.
        query: Search keyword, username, or hashtag when target is 'search', 'profile',
               'user', 'page', or 'hashtag'.
    """
    if not _playwright_available():
        return _missing_msg()

    blocked_mode = _mode_guard(f"navigate Instagram to '{target}' ({query or 'default'})")
    if blocked_mode:
        return blocked_mode

    try:
        url, mode = _resolve_instagram_url(target, query)
    except ValueError as exc:
        return f"❌ {exc}"

    try:
        def _do(page: Any) -> dict[str, Any]:
            if mode == "status":
                return {
                    "status": "login_required" if _is_login_required(page) else "ok",
                    "url": str(page.url),
                    "title": str(page.title()),
                }

            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1400)
            else:
                _ensure_on_instagram(page)

            if _is_login_required(page):
                return {"status": "login_required", "url": str(page.url)}

            if mode == "my_profile":
                if not _click_visible_aria(page, ("Profile",)):
                    try:
                        page.locator('a[href^="/"]').filter(has_text=re.compile(r"^Profile$", re.I)).first.click(timeout=4000)
                    except Exception:
                        pass
                page.wait_for_timeout(900)
            elif mode == "saved":
                if _click_visible_aria(page, ("Profile",)):
                    page.wait_for_timeout(900)
                try:
                    page.get_by_text("Saved", exact=True).first.click(timeout=3500)
                    page.wait_for_timeout(800)
                except Exception:
                    pass
            elif mode == "story":
                try:
                    page.locator('div[role="button"] canvas, button[aria-label*="Story" i]').first.click(timeout=4000)
                    page.wait_for_timeout(800)
                except Exception:
                    return {"status": "ok", "url": str(page.url), "note": "No story ring found to open."}
            elif mode == "search" and query.strip():
                if not _click_visible_aria(page, ("Search",)):
                    try:
                        page.get_by_text("Search", exact=True).first.click(timeout=3500)
                    except Exception:
                        pass
                page.wait_for_timeout(500)
                inp = page.locator('input[aria-label*="Search" i], input[placeholder*="Search" i]').first
                inp.fill(query.strip(), timeout=6000)
                page.wait_for_timeout(1200)
                results_text = page.evaluate(
                    """() => {
                      const links = Array.from(document.querySelectorAll('a[href^="/"]'))
                        .map(a => (a.innerText || '').replace(/\\s+/g, ' ').trim() + ' -> ' + a.getAttribute('href'))
                        .filter(s => s.length > 5 && !s.startsWith(' -> /direct') && !s.startsWith(' -> /reels'));
                      return Array.from(new Set(links)).slice(0, 10).join('\\n');
                    }"""
                )
                return {
                    "status": "search",
                    "url": str(page.url),
                    "results": results_text or "(no matching results visible)",
                }

            return {"status": "ok", "url": str(page.url), "title": str(page.title())}

        res = await _run_on_browser(_do, timeout=35.0)
        if res.get("status") == "login_required":
            return _login_prompt_msg()
        if res.get("status") == "search":
            log_action("instagram", "search", {"query": query}, "ok")
            return wrap_untrusted(f"instagram search '{query.strip()}'", res.get("results", ""))

        log_action("instagram", "navigate", {"target": target, "query": query, "url": res.get("url")}, "ok")
        extra = f" — {res['note']}" if res.get("note") else ""
        if mode == "status":
            return f"📱 Instagram status: open at {res.get('url')} ({res.get('title', '')})"
        return f"📱 Instagram opened: {res.get('url')}{extra}"
    except Exception as exc:
        logger.warning("Instagram navigate failed: %s", exc)
        return f"❌ Instagram navigation failed: {exc}"


@function_tool()
async def instagram_reel_action(
    action: str = "next",
    count: int = 1,
    text: str = "",
    confirmed: bool = False,
) -> str:
    """Control Instagram Reels and posts playback, scrolling, likes, saves, follows, and comments.

    Args:
        action: One of 'play', 'pause', 'toggle_play', 'next'/'scroll_down',
                'prev'/'scroll_up', 'restart', 'mute', 'unmute', 'like', 'unlike',
                'save', 'unsave', 'follow', 'open_comments', 'close_comments',
                'scroll_comments', 'comment' (requires text + confirmed=True),
                'copy_link', 'open_audio', 'read'.
        count: How many reels to scroll for 'next'/'prev' (clamped 1–10).
        text: Comment body when action='comment'.
        confirmed: Must be True to post a comment (safety 2-step flow).
    """
    if not _playwright_available():
        return _missing_msg()

    act = (action or "next").strip().lower().replace("-", "_").replace(" ", "_")
    steps = max(1, min(10, int(count or 1)))

    # Guest guard for account-mutating social interactions.
    if act in ("like", "unlike", "save", "unsave", "follow", "comment"):
        g_blocked, g_msg = _is_guest_blocked(f"Instagram {act}")
        if g_blocked:
            return g_msg

    # Two-step confirmation before posting a public comment.
    if act == "comment":
        comment_text = (text or "").strip()
        if not comment_text:
            return "❌ Please provide the comment text to post."
        if not confirmed:
            return (
                f"⚠️ Ready to post Instagram comment: \"{comment_text}\". "
                "Ask the user to confirm, then call `instagram_reel_action(action='comment', "
                "text=..., confirmed=True)`."
            )

    blocked_mode = _mode_guard(f"perform Instagram action '{act}'" + (f" ('{text[:60]}')" if text else ""))
    if blocked_mode:
        return blocked_mode

    try:
        def _do(page: Any) -> tuple[str, str]:
            _ensure_on_instagram(page, f"{_IG_BASE}/reels/")
            if _is_login_required(page):
                return "login", _login_prompt_msg()

            if act in ("next", "scroll_down", "skip"):
                for _ in range(steps):
                    page.keyboard.press("ArrowDown")
                    page.wait_for_timeout(350)
                return "ok", f"Scrolled to next reel ({steps}×)."

            if act in ("prev", "previous", "back", "scroll_up"):
                for _ in range(steps):
                    page.keyboard.press("ArrowUp")
                    page.wait_for_timeout(350)
                return "ok", f"Scrolled to previous reel ({steps}×)."

            if act in ("play", "resume", "pause", "stop", "toggle_play", "restart"):
                op = {"resume": "play", "stop": "pause"}.get(act, act)
                state = _control_active_video(page, op)
                if state == "no_video":
                    return "warn", "No visible video/reel found on this page."
                return "ok", f"Reel video: {state}."

            if act in ("mute", "unmute"):
                labels = ("Audio is playing", "Mute", "Toggle audio") if act == "mute" else ("Audio is muted", "Unmute", "Toggle audio")
                clicked = _click_visible_aria(page, labels)
                state = _control_active_video(page, act)
                if clicked or state != "no_video":
                    return "ok", f"Reel audio {act}d."
                return "warn", "Could not find audio control on the current reel."

            if act == "like":
                if _find_visible_aria_button(page, ("Unlike",)) is not None:
                    return "ok", "This reel/post is already liked."
                if _click_visible_aria(page, ("Like",)):
                    return "ok", "Liked the current reel/post."
                return "warn", "Could not find the Like button on screen."

            if act == "unlike":
                if _click_visible_aria(page, ("Unlike",)):
                    return "ok", "Unliked the current reel/post."
                return "ok", "This reel/post was not liked."

            if act in ("save", "bookmark"):
                if _find_visible_aria_button(page, ("Remove",)) is not None:
                    return "ok", "This reel/post is already saved."
                if _click_visible_aria(page, ("Save",)):
                    return "ok", "Saved the current reel/post."
                return "warn", "Could not find the Save button on screen."

            if act in ("unsave", "unbookmark"):
                if _click_visible_aria(page, ("Remove",)):
                    return "ok", "Removed from Saved."
                return "warn", "This reel/post does not look saved."

            if act == "follow":
                try:
                    btn = page.get_by_role("button", name=re.compile(r"^Follow$", re.I)).first
                    if btn.is_visible(timeout=1200):
                        btn.click(timeout=4000)
                        return "ok", "Followed this account."
                except Exception:
                    pass
                return "warn", "Follow button not found (you may already be following)."

            if act in ("open_comments", "comments"):
                if _click_visible_aria(page, ("Comment", "Comments")):
                    page.wait_for_timeout(600)
                    return "ok", "Opened comments."
                return "warn", "Could not find Comments button."

            if act == "close_comments":
                if not _click_visible_aria(page, ("Close",)):
                    page.keyboard.press("Escape")
                return "ok", "Closed comments."

            if act == "scroll_comments":
                page.mouse.wheel(0, 500 * steps)
                return "ok", "Scrolled comments."

            if act == "comment":
                box = page.locator('textarea[placeholder*="comment" i], div[role="textbox"][aria-label*="comment" i]').first
                if not box.is_visible(timeout=800):
                    _click_visible_aria(page, ("Comment", "Comments"))
                    page.wait_for_timeout(700)
                box = page.locator('textarea[placeholder*="comment" i], div[role="textbox"]').first
                box.click(timeout=4000)
                box.fill(text.strip(), timeout=5000)
                page.wait_for_timeout(300)
                post_btn = page.get_by_role("button", name=re.compile(r"^Post$", re.I)).first
                if post_btn.is_visible(timeout=1500):
                    post_btn.click(timeout=4000)
                else:
                    box.press("Enter")
                page.wait_for_timeout(600)
                return "ok", f"Posted comment: \"{text.strip()}\""

            if act in ("copy_link", "share_link"):
                url_now = str(page.url)
                if _click_visible_aria(page, ("Share", "Share post", "Direct")):
                    page.wait_for_timeout(500)
                    try:
                        cp = page.get_by_text("Copy link", exact=False).first
                        if cp.is_visible(timeout=1500):
                            cp.click(timeout=3000)
                    except Exception:
                        pass
                return "ok", f"Current reel/post link: {url_now}"

            if act == "open_audio":
                try:
                    page.locator('a[href*="/reels/audio/"]').first.click(timeout=4000)
                    return "ok", "Opened reel audio page."
                except Exception:
                    return "warn", "No audio link found on this reel."

            if act in ("read", "info", "caption"):
                info = {
                    "url": str(page.url),
                    "text": (page.inner_text("main") or page.inner_text("body") or "")[:1800],
                }
                return "untrusted", wrap_untrusted("instagram reel", info)

            return "error", (
                f"Unknown reel action '{action}'. Use play, pause, toggle_play, next, prev, "
                "restart, mute, unmute, like, unlike, save, unsave, follow, open_comments, "
                "close_comments, scroll_comments, comment, copy_link, open_audio, or read."
            )

        kind, msg = await _run_on_browser(_do, timeout=30.0)
        log_action("instagram", f"reel_{act}", {"count": steps, "confirmed": confirmed}, kind)
        prefix = {"ok": "✅ ", "warn": "⚠️ ", "error": "❌ "}.get(kind, "")
        return f"{prefix}{msg}"
    except Exception as exc:
        logger.warning("Instagram reel action '%s' failed: %s", act, exc)
        return f"❌ Instagram action '{act}' failed: {exc}"


@function_tool()
async def instagram_message(
    recipient: str = "",
    message: str = "",
    share_current: bool = False,
    read_inbox: bool = False,
    confirmed: bool = False,
) -> str:
    """Send Instagram DMs, share the current Reel/post to a friend, or read DMs.

    Args:
        recipient: Friend's Instagram name or @username.
        message: Text message (or optional note when sharing a reel/post).
        share_current: Set True to share the currently open Reel/post to `recipient`.
        read_inbox: Set True to read visible DMs/inbox threads without sending.
        confirmed: Must be True before actually sending a DM or sharing a reel.
    """
    if not _playwright_available():
        return _missing_msg()

    rec = (recipient or "").strip().lstrip("@")
    msg_text = (message or "").strip()

    if read_inbox:
        blocked_mode = _mode_guard("read Instagram DM inbox")
        if blocked_mode:
            return blocked_mode
        try:
            def _read(page: Any) -> tuple[str, str]:
                if not rec and "/direct/" not in str(page.url).lower():
                    page.goto(f"{_IG_BASE}/direct/inbox/", wait_until="domcontentloaded", timeout=25000)
                    page.wait_for_timeout(1400)
                if _is_login_required(page):
                    return "login", _login_prompt_msg()
                body = (page.inner_text("main") or page.inner_text("body") or "")[:2200]
                return "ok", wrap_untrusted("instagram messages", {"url": str(page.url), "text": body})

            kind, payload = await _run_on_browser(_read, timeout=30.0)
            log_action("instagram", "read_inbox", {"recipient": rec}, kind)
            return payload
        except Exception as exc:
            return f"❌ Could not read Instagram inbox: {exc}"

    if not rec:
        return "❌ Please specify the friend's name or @username."

    is_send = bool(share_current or msg_text)
    if is_send:
        g_blocked, g_msg = _is_guest_blocked("sending Instagram messages or sharing reels")
        if g_blocked:
            return g_msg

    if is_send and not confirmed:
        if share_current:
            note_part = f" with note \"{msg_text}\"" if msg_text else ""
            return (
                f"⚠️ Ready to share the current Instagram reel/post with '{rec}'{note_part}. "
                "Ask the user to confirm, then call `instagram_message(recipient=..., message=..., "
                "share_current=True, confirmed=True)`."
            )
        return (
            f"⚠️ Ready to send Instagram DM to '{rec}': \"{msg_text}\". "
            "Ask the user to confirm, then call `instagram_message(recipient=..., message=..., "
            "confirmed=True)`."
        )

    action_label = f"share current reel with '{rec}'" if share_current else (
        f"send DM to '{rec}'" if msg_text else f"open DM chat with '{rec}'"
    )
    blocked_mode = _mode_guard(action_label)
    if blocked_mode:
        return blocked_mode

    try:
        def _send(page: Any) -> tuple[str, str]:
            if _is_login_required(page):
                return "login", _login_prompt_msg()

            if share_current:
                _ensure_on_instagram(page, f"{_IG_BASE}/reels/")
                if not _click_visible_aria(page, ("Share", "Share post", "Direct")):
                    return "warn", "Could not find the Share button on the current reel/post."
                page.wait_for_timeout(800)
                search_box = page.locator('input[name="queryBox"], input[placeholder*="Search" i]').first
                search_box.fill(rec, timeout=6000)
                page.wait_for_timeout(1200)
                page.get_by_text(rec, exact=False).first.click(timeout=5000)
                page.wait_for_timeout(400)
                if msg_text:
                    try:
                        note_box = page.locator('input[placeholder*="Write a message" i], textarea[placeholder*="message" i]').first
                        if note_box.is_visible(timeout=1200):
                            note_box.fill(msg_text, timeout=4000)
                    except Exception:
                        pass
                page.get_by_role("button", name=re.compile(r"^Send$", re.I)).first.click(timeout=5000)
                page.wait_for_timeout(500)
                return "ok", f"Shared the current reel/post with {rec}."

            # Open DM inbox & locate/start chat with recipient.
            if "/direct/" not in str(page.url).lower():
                page.goto(f"{_IG_BASE}/direct/inbox/", wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1500)
            if _is_login_required(page):
                return "login", _login_prompt_msg()

            opened = False
            try:
                thread = page.get_by_text(rec, exact=False).first
                if thread.is_visible(timeout=1500):
                    thread.click(timeout=4000)
                    opened = True
            except Exception:
                opened = False

            if not opened:
                if not _click_visible_aria(page, ("New message",)):
                    try:
                        page.get_by_role("button", name=re.compile(r"Send message", re.I)).first.click(timeout=4000)
                    except Exception:
                        return "warn", "Could not open Instagram New Message dialog."
                page.wait_for_timeout(600)
                sbox = page.locator('input[name="queryBox"], input[placeholder*="Search" i]').first
                sbox.fill(rec, timeout=6000)
                page.wait_for_timeout(1200)
                page.get_by_text(rec, exact=False).first.click(timeout=5000)
                page.wait_for_timeout(400)
                page.get_by_role("button", name=re.compile(r"^(Chat|Next)$", re.I)).first.click(timeout=5000)
                page.wait_for_timeout(800)

            if not msg_text:
                return "ok", f"Opened Instagram chat with {rec}."

            composer = page.locator('div[role="textbox"][aria-label*="Message" i], div[role="textbox"]').first
            composer.click(timeout=5000)
            composer.fill(msg_text, timeout=5000)
            composer.press("Enter")
            page.wait_for_timeout(500)
            return "ok", f"Sent Instagram message to {rec}: \"{msg_text}\""

        kind, msg = await _run_on_browser(_send, timeout=40.0)
        log_action("instagram", "share" if share_current else ("dm" if msg_text else "open_dm"), {"recipient": rec}, kind)
        prefix = {"ok": "✅ ", "warn": "⚠️ "}.get(kind, "")
        return f"{prefix}{msg}"
    except Exception as exc:
        logger.warning("Instagram message/share failed: %s", exc)
        return f"❌ Instagram message/share failed: {exc}"
