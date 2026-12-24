# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for real-time situational truth verification (Screen + Camera)."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.truth_verifier import (
    TruthVerifier,
    choose_verification_source,
    detect_verifiable_claim,
    parse_verification_response,
)
from prompts import build_agent_instruction


class TestTruthVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.prev_en = os.environ.get("NOVA_TRUTH_CHECK_ENABLED")
        self.prev_cam = os.environ.get("NOVA_TRUTH_CAMERA_ENABLED")
        os.environ.pop("NOVA_TRUTH_CHECK_ENABLED", None)
        os.environ.pop("NOVA_TRUTH_CAMERA_ENABLED", None)

    def tearDown(self) -> None:
        if self.prev_en is None:
            os.environ.pop("NOVA_TRUTH_CHECK_ENABLED", None)
        else:
            os.environ["NOVA_TRUTH_CHECK_ENABLED"] = self.prev_en
        if self.prev_cam is None:
            os.environ.pop("NOVA_TRUTH_CAMERA_ENABLED", None)
        else:
            os.environ["NOVA_TRUTH_CAMERA_ENABLED"] = self.prev_cam

    def test_source_routing_english_hindi_kannada(self) -> None:
        # Digital / screen claims
        self.assertEqual(choose_verification_source("I am coding in VS Code"), "screen")
        self.assertEqual(choose_verification_source("I already closed YouTube"), "screen")
        self.assertEqual(choose_verification_source("Main code kar raha hoon"), "screen")
        self.assertEqual(choose_verification_source("YouTube band kar diya"), "screen")
        self.assertEqual(choose_verification_source("Naanu coding maadthiddini"), "screen")

        # Physical / camera claims
        self.assertEqual(choose_verification_source("I am drinking water"), "camera")
        self.assertEqual(choose_verification_source("I am wearing headphones"), "camera")
        self.assertEqual(choose_verification_source("I am alone right now"), "camera")
        self.assertEqual(choose_verification_source("I put my phone down"), "camera")
        self.assertEqual(choose_verification_source("Main paani pi raha hoon"), "camera")
        self.assertEqual(choose_verification_source("Naanu neeru kudithiddini"), "camera")

        # Dual-context claims (screen first, switch to camera if inconclusive)
        self.assertEqual(choose_verification_source("I am studying"), "both")
        self.assertEqual(choose_verification_source("Main padhai kar raha hoon"), "both")
        self.assertEqual(choose_verification_source("Naanu oodthiddini"), "both")
        self.assertEqual(choose_verification_source("I am doing nothing"), "both")

    def test_detect_verifiable_claim_and_ignore_non_claims(self) -> None:
        # Exact user example
        hit = detect_verifiable_claim("I am studying", "What are you doing?")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit["source"], "both")

        # Short answer after activity question
        hit_short = detect_verifiable_claim("Nothing", "What are you doing?")
        self.assertIsNotNone(hit_short)

        # Short denial after question about physical item
        hit_cam = detect_verifiable_claim("No, I'm not", "Are you on your phone?")
        self.assertIsNotNone(hit_cam)
        assert hit_cam is not None
        self.assertEqual(hit_cam["source"], "camera")

        # Commands, questions, noise, and disabled flag must be ignored
        self.assertIsNone(detect_verifiable_claim("Open YouTube please", "What are you doing?"))
        self.assertIsNone(detect_verifiable_claim("What time is it?", "What are you doing?"))
        self.assertIsNone(detect_verifiable_claim("<noise>", "What are you doing?"))
        self.assertIsNone(detect_verifiable_claim("stop", "What are you doing?"))

        os.environ["NOVA_TRUTH_CHECK_ENABLED"] = "0"
        self.assertIsNone(detect_verifiable_claim("I am studying", "What are you doing?"))

    def test_parse_verification_response_safe_default(self) -> None:
        parsed = parse_verification_response(
            "VERDICT: CONTRADICTED\n"
            "ACTUAL: playing a game on Steam\n"
            "REASON: VALORANT is open fullscreen."
        )
        self.assertEqual(parsed["verdict"], "contradicted")
        self.assertEqual(parsed["actual"], "playing a game on Steam")
        self.assertIn("VALORANT", parsed["reason"])

        # Ambiguous output never falsely accuses user of lying
        ambiguous = parse_verification_response("I can't tell clearly from this image.")
        self.assertEqual(ambiguous["verdict"], "inconclusive")

    def test_gaming_lie_caught_by_screen_without_opening_camera(self) -> None:
        calls: list[str] = []

        async def fake_screen(claim: str, last_q: str) -> dict:
            calls.append("screen")
            return {
                "verdict": "contradicted",
                "actual": "playing a game",
                "reason": "VALORANT is running fullscreen.",
                "ok": True,
            }

        async def fake_camera(claim: str, last_q: str) -> dict:
            calls.append("camera")
            return {"verdict": "inconclusive", "actual": "", "reason": "", "ok": True}

        tv = TruthVerifier(screen_check_fn=fake_screen, camera_check_fn=fake_camera)
        res = asyncio.run(tv.verify_claim("I am studying", last_assistant_text="What are you doing?"))
        self.assertEqual(calls, ["screen"])
        self.assertEqual(res["verdict"], "contradicted")
        self.assertEqual(res["source_used"], "screen analysis")
        self.assertIn("screen analysis", res["text"])
        self.assertIn("playing a game", res["text"])
        self.assertIn("TRUTH CHECK CUE", tv.format_prompt_block())

    def test_real_time_switch_to_camera_when_screen_inconclusive(self) -> None:
        calls: list[str] = []

        async def fake_screen(claim: str, last_q: str) -> dict:
            calls.append("screen")
            return {
                "verdict": "inconclusive",
                "actual": "idle desktop wallpaper",
                "reason": "Desktop is empty.",
                "ok": True,
            }

        async def fake_camera(claim: str, last_q: str) -> dict:
            calls.append("camera")
            return {
                "verdict": "contradicted",
                "actual": "scrolling on your phone",
                "reason": "User is holding and looking at a smartphone.",
                "ok": True,
            }

        tv = TruthVerifier(screen_check_fn=fake_screen, camera_check_fn=fake_camera)
        res = asyncio.run(tv.verify_claim("I am studying", last_assistant_text="What are you doing?"))
        self.assertEqual(calls, ["screen", "camera"])
        self.assertEqual(res["verdict"], "contradicted")
        self.assertEqual(res["source_used"], "camera analysis")
        self.assertIn("camera analysis", res["text"])
        self.assertIn("scrolling on your phone", res["text"])

    def test_physical_claim_checks_camera_directly(self) -> None:
        calls: list[str] = []

        async def fake_screen(claim: str, last_q: str) -> dict:
            calls.append("screen")
            return {"verdict": "inconclusive", "actual": "", "reason": "", "ok": True}

        async def fake_camera(claim: str, last_q: str) -> dict:
            calls.append("camera")
            return {
                "verdict": "matched",
                "actual": "drinking from a water bottle",
                "reason": "Bottle clearly held to lips.",
                "ok": True,
            }

        tv = TruthVerifier(screen_check_fn=fake_screen, camera_check_fn=fake_camera)
        res = asyncio.run(tv.verify_claim("I am drinking water"))
        self.assertEqual(calls, ["camera"])
        self.assertEqual(res["verdict"], "matched")
        self.assertEqual(res["source_used"], "camera analysis")

    def test_privacy_block_and_camera_unavailable_never_accuse(self) -> None:
        async def fake_screen(claim: str, last_q: str) -> dict:
            return {
                "verdict": "inconclusive",
                "actual": "",
                "reason": "Privacy Shield blocked screen upload.",
                "ok": False,
                "privacy_blocked": True,
            }

        async def fake_camera(claim: str, last_q: str) -> dict:
            return {
                "verdict": "inconclusive",
                "actual": "",
                "reason": "Camera unavailable.",
                "ok": False,
            }

        tv = TruthVerifier(screen_check_fn=fake_screen, camera_check_fn=fake_camera)
        res = asyncio.run(tv.verify_claim("I am working"))
        self.assertEqual(res["verdict"], "inconclusive")
        self.assertIn("Do NOT accuse", res["text"])
        self.assertEqual(tv.format_prompt_block(), "")

    def test_duplicate_suppression_when_tool_already_verified(self) -> None:
        now = [100.0]

        async def fake_screen(claim: str, last_q: str) -> dict:
            return {"verdict": "matched", "actual": "coding in VS Code", "reason": "", "ok": True}

        tv = TruthVerifier(screen_check_fn=fake_screen, time_fn=lambda: now[0])
        self.assertFalse(tv.should_skip_auto("I am coding"))
        asyncio.run(tv.verify_claim("I am coding", source="screen", from_tool=True))
        self.assertTrue(tv.was_tool_verified_since(99.0))
        self.assertTrue(tv.should_skip_auto("I am working on something else"))
        now[0] = 120.0
        self.assertFalse(tv.should_skip_auto("I am working on something else"))

    def test_prompt_and_agent_wiring(self) -> None:
        instr = build_agent_instruction(
            "",
            truth_check_context="[TRUTH CHECK CUE]\nVERDICT: CONTRADICTED | SOURCE_USED: screen analysis",
        )
        self.assertIn("REAL-TIME TRUTH VERIFICATION", instr)
        self.assertIn("verify_user_claim", instr)
        self.assertIn("[TRUTH CHECK CUE]", instr)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("verify_user_claim", agent_src)
        self.assertIn("detect_verifiable_claim", agent_src)
        self.assertIn("_run_realtime_truth_check", agent_src)
        self.assertIn("clear_truth_check", agent_src)


if __name__ == "__main__":
    unittest.main()
