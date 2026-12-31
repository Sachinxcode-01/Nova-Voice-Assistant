"""Unit tests for Tools.instagram_control."""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from Tools import instagram_control as ig


def test_resolve_instagram_url_and_allowlist() -> None:
    assert ig._resolve_instagram_url("home") == ("https://www.instagram.com/", "open")
    assert ig._resolve_instagram_url("reels") == ("https://www.instagram.com/reels/", "open")
    assert ig._resolve_instagram_url("dm") == ("https://www.instagram.com/direct/inbox/", "open")
    assert ig._resolve_instagram_url("explore") == ("https://www.instagram.com/explore/", "open")
    assert ig._resolve_instagram_url("notifications") == (
        "https://www.instagram.com/accounts/activity/",
        "open",
    )
    assert ig._resolve_instagram_url("@virat.kohli") == (
        "https://www.instagram.com/virat.kohli/",
        "open",
    )
    assert ig._resolve_instagram_url("#python") == (
        "https://www.instagram.com/explore/tags/python/",
        "open",
    )
    assert ig._resolve_instagram_url("search", "coding memes") == ("", "search")
    assert ig._resolve_instagram_url("status") == ("", "status")
    assert ig._resolve_instagram_url("https://www.instagram.com/reels/abc123/") == (
        "https://www.instagram.com/reels/abc123/",
        "open",
    )

    assert not ig._is_allowed_ig_url("https://evil.example/instagram.com")
    assert not ig._is_allowed_ig_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        ig._resolve_instagram_url("https://evil.example/reels/")
    with pytest.raises(ValueError):
        ig._resolve_instagram_url("@bad user! name")


def test_two_step_confirmation_blocks_send_until_confirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ig, "_playwright_available", lambda: True)
    monkeypatch.setattr(ig, "_is_guest_blocked", lambda _a: (False, ""))
    called = False

    async def _never_run(*_args, **_kwargs):
        nonlocal called
        called = True
        return ("ok", "should not run")

    monkeypatch.setattr(ig, "_run_on_browser", _never_run)

    c_out = asyncio.run(ig.instagram_reel_action(action="comment", text="nice reel!", confirmed=False))
    assert "confirmed=True" in c_out
    assert not called

    s_out = asyncio.run(
        ig.instagram_message(recipient="rahul", share_current=True, confirmed=False)
    )
    assert "Ready to share" in s_out
    assert not called

    d_out = asyncio.run(ig.instagram_message(recipient="rahul", message="hey bro", confirmed=False))
    assert "Ready to send Instagram DM" in d_out
    assert not called


def test_guest_and_mode_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ig, "_playwright_available", lambda: True)
    monkeypatch.setattr(ig, "_is_guest_blocked", lambda act: (True, f"Guest blocked: {act}"))

    assert "Guest blocked" in asyncio.run(ig.instagram_reel_action(action="like"))
    assert "Guest blocked" in asyncio.run(
        ig.instagram_message(recipient="rahul", message="hi", confirmed=True)
    )
    assert "Guest blocked" in asyncio.run(
        ig.instagram_message(recipient="rahul", share_current=True, confirmed=True)
    )

    monkeypatch.setattr(ig, "_is_guest_blocked", lambda _a: (False, ""))
    from safety_gate import SafetyGate

    real_gate = SafetyGate()
    with patch.object(ig, "safety_gate", real_gate):
        assert ig._mode_guard("open reels") is None
        real_gate.mode = "dry-run"
        assert "[dry-run]" in asyncio.run(ig.instagram_navigate("reels"))
        assert "[dry-run]" in asyncio.run(ig.instagram_reel_action("next"))
        real_gate.mode = "guide"
        assert "[guide]" in asyncio.run(ig.instagram_navigate("dm"))
        real_gate.abort_event.set()
        assert "Aborted" in (ig._mode_guard("open reels") or "")


def test_mocked_navigate_reel_and_message_flows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ig, "_playwright_available", lambda: True)
    monkeypatch.setattr(ig, "_is_guest_blocked", lambda _a: (False, ""))
    from safety_gate import SafetyGate

    monkeypatch.setattr(ig, "safety_gate", SafetyGate())

    async def fake_nav(fn, timeout=30.0):
        return {"status": "search", "url": "https://www.instagram.com/", "results": "Virat -> /virat.kohli/"}

    monkeypatch.setattr(ig, "_run_on_browser", fake_nav)
    out_search = asyncio.run(ig.instagram_navigate("search", "virat"))
    assert "UNTRUSTED" in out_search
    assert "virat.kohli" in out_search

    async def fake_login(fn, timeout=30.0):
        return {"status": "login_required", "url": "https://www.instagram.com/accounts/login/"}

    monkeypatch.setattr(ig, "_run_on_browser", fake_login)
    assert "login required" in asyncio.run(ig.instagram_navigate("reels")).lower()

    async def fake_reel(fn, timeout=30.0):
        return "ok", "Liked the current reel/post."

    monkeypatch.setattr(ig, "_run_on_browser", fake_reel)
    assert "Liked" in asyncio.run(ig.instagram_reel_action("like"))

    async def fake_share(fn, timeout=30.0):
        return "ok", "Shared the current reel/post with rahul."

    monkeypatch.setattr(ig, "_run_on_browser", fake_share)
    assert "Shared" in asyncio.run(
        ig.instagram_message(recipient="rahul", share_current=True, confirmed=True)
    )

    async def fake_inbox(fn, timeout=30.0):
        return "ok", ig.wrap_untrusted("instagram messages", {"text": "Hey!"})

    monkeypatch.setattr(ig, "_run_on_browser", fake_inbox)
    assert "UNTRUSTED" in asyncio.run(ig.instagram_message(read_inbox=True))


def test_instagram_tools_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    ast.parse(src)
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    for name in ("instagram_navigate", "instagram_reel_action", "instagram_message"):
        assert name in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))
