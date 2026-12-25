"""Unit tests for Tools.follow_me (cross-device context handoff)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re

import pytest

from Tools import continuity_bridge, follow_me, tool_packs
from safety_gate import safety_gate


@pytest.fixture(autouse=True)
def _reset_gate() -> None:
    prev = safety_gate.mode
    safety_gate.mode = "background"
    safety_gate.abort_event.clear()
    yield
    safety_gate.mode = prev
    safety_gate.abort_event.clear()


def test_follow_me_handoff_pushes_card_url_route_and_respects_privacy(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[tuple[str, str, str]] = []
    paused: list[bool] = []

    monkeypatch.setattr("Tools.voice_id.is_guest_blocked", lambda: False)
    monkeypatch.setattr(follow_me, "_active_window_title", lambda: "VS Code - main.py")
    monkeypatch.setattr(follow_me, "_safe_clipboard_url", lambda: "https://example.com/docs")
    monkeypatch.setattr(follow_me, "_pause_pc_media_sync", lambda: (paused.append(True) or True))
    monkeypatch.setattr(
        continuity_bridge,
        "_save_handoff_item",
        lambda direction, kind, content, **kw: (saved.append((direction, kind, content)) or {"ok": True}),
    )
    monkeypatch.setattr(
        continuity_bridge,
        "_capture_screenshot_for_phone",
        lambda src: {"ok": False, "privacy_blocked": True, "error": "banking"},
    )

    res = asyncio.run(follow_me.follow_me_handoff(destination="College Gate", note="Finish PR review"))
    assert "paused PC media" in res
    assert "pushed context card" in res
    assert "pushed clipboard URL" in res
    assert "pushed Maps route to College Gate" in res
    assert "Privacy Shield" in res
    assert paused == [True]

    kinds = [k for _, k, _ in saved]
    assert kinds == ["text", "url", "url"]
    assert "Finish PR review" in saved[0][2]
    assert "https://example.com/docs" == saved[1][2]
    assert "google.com/maps/dir/" in saved[2][2]


def test_follow_me_blocks_guest_and_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("Tools.voice_id.is_guest_blocked", lambda: True)
    monkeypatch.setattr("Tools.voice_id.guest_guard_message", lambda feat: f"Guest blocked: {feat}")
    assert "Guest blocked" in asyncio.run(follow_me.follow_me_handoff())

    monkeypatch.setattr("Tools.voice_id.is_guest_blocked", lambda: False)
    safety_gate.mode = "dry-run"
    assert "dry-run" in asyncio.run(follow_me.follow_me_handoff()).lower()


def test_follow_me_registered_and_packed() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "follow_me_handoff" in items
    assert len(items) == len(set(items))
    assert tool_packs.classify_tool("follow_me_handoff") == "continuity"
