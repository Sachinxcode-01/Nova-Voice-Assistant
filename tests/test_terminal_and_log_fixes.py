"""Tests for live-log bug fixes (leaked tool tags, Hindi date guard) and terminal formatter."""

from __future__ import annotations

import ast
from pathlib import Path

from Tools.time_volume_bright import user_explicitly_asked_time
from prompts import sanitize_spoken_reply


def test_sanitize_strips_leaked_tool_calls() -> None:
    raw = "वाह भाई वाह! [log_roast('Sachin', 'failed folder organization')]"
    cleaned = sanitize_spoken_reply(raw)
    assert "log_roast" not in cleaned
    assert "वाह भाई वाह!" in cleaned

    raw2 = "अब तुम्हारे कॉलेज की लेते हैं। [log_roast('Sachin's College', 'rural vs modern')]"
    cleaned2 = sanitize_spoken_reply(raw2)
    assert "log_roast" not in cleaned2
    assert "कॉलेज" in cleaned2

    # Normal sentence untouched
    normal = "हाँ, Wi-Fi ऑन है और कनेक्टेड है।"
    assert sanitize_spoken_reply(normal) == normal


def test_hindi_date_guard_allows_date_questions_and_blocks_noise() -> None:
    assert user_explicitly_asked_time("जून 2026 टू नाउ करंट डेट हाउ मेनी डेज हैपन?")
    assert user_explicitly_asked_time("कितने दिन हो गए?")
    assert user_explicitly_asked_time("आज की तारीख क्या है?")
    assert not user_explicitly_asked_time("Aló")
    assert not user_explicitly_asked_time("Ja.")
    assert not user_explicitly_asked_time("Vão.")
    assert not user_explicitly_asked_time("Hello")


def test_agent_ast_and_banner_helpers_present() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    ast.parse(src)
    assert "_play_nova_startup_animation" in src
    assert "_format_wrapped_turn" in src
    assert "_format_tool_log" in src
    assert "last_logged_nova" in src
    assert "last_tool_at" in src
    assert "╭" in src and "╰" in src
    # Verify get_time_info is no longer sitting at slot #2 as Gemini's default zero-arg fallback
    head = src.split("tool_list = [", 1)[1].split("\n", 6)[:5]
    assert not any("get_time_info" in line for line in head)


def test_truth_verifier_skips_identity_claims() -> None:
    import asyncio
    from Tools import truth_verifier

    res = asyncio.run(truth_verifier.verify_user_claim("You are Sachin."))
    assert "SKIP_TRUTH_CHECK" in res
    assert "Voice ID" in res
    res2 = asyncio.run(truth_verifier.verify_user_claim("hum donon same hai"))
    assert "SKIP_TRUTH_CHECK" in res2
