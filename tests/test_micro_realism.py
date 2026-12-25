# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Micro-Conversational Realism (fillers, repair, dynamic pacing)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import thinking_filler
from Tools.emotion_engine import DYNAMIC_PACING_RULES, EmotionEngine
from Tools.human_presence import detect_correction, human_presence
from prompts import build_agent_instruction, build_text_chat_instruction


class TestThinkingFillers(unittest.TestCase):
    def setUp(self) -> None:
        thinking_filler._reset_state_for_tests()
        self._env_backup = {
            k: os.environ.get(k)
            for k in ("NOVA_THINKING_FILLER", "NOVA_FILLER_COOLDOWN_SEC", "LAN")
        }
        os.environ.pop("NOVA_THINKING_FILLER", None)
        os.environ["NOVA_FILLER_COOLDOWN_SEC"] = "2.5"
        os.environ["LAN"] = "English"

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        thinking_filler._reset_state_for_tests()

    def test_rotation_and_no_back_to_back_repeat(self) -> None:
        p1 = thinking_filler.pick_filler_phrase("rag", lang="English")
        p2 = thinking_filler.pick_filler_phrase("rag", lang="English")
        p3 = thinking_filler.pick_filler_phrase("rag", lang="English")
        self.assertNotEqual(p1, p2)
        self.assertNotEqual(p2, p3)
        self.assertIn("ह", thinking_filler.pick_filler_phrase("maps", lang="Hindi"))
        self.assertTrue(thinking_filler.pick_filler_phrase("ecommerce", lang="Kannada"))

    def test_cooldown_and_env_disable(self) -> None:
        played: list[tuple[str, str]] = []
        player = lambda phrase, cat: played.append((phrase, cat))  # noqa: E731

        r1 = thinking_filler.play_thinking_filler("rag", now=10.0, player=player)
        self.assertIsNotNone(r1)
        self.assertEqual(len(played), 1)
        self.assertEqual(played[0][1], "rag")

        # Inside 2.5s cooldown -> suppressed
        self.assertIsNone(
            thinking_filler.play_thinking_filler("maps", now=11.0, player=player)
        )
        # Past cooldown -> plays again
        r2 = thinking_filler.play_thinking_filler("maps", now=13.0, player=player)
        self.assertIsNotNone(r2)
        self.assertEqual(len(played), 2)

        # Disabled via env -> skipped
        os.environ["NOVA_THINKING_FILLER"] = "0"
        self.assertIsNone(
            thinking_filler.play_thinking_filler("ecommerce", now=20.0, player=player)
        )

    def test_suppress_on_call_and_stop(self) -> None:
        from Tools.proactive_presence import proactive_presence

        played: list[tuple[str, str]] = []
        prev = proactive_presence._on_call
        try:
            proactive_presence._on_call = True
            self.assertIsNone(
                thinking_filler.play_thinking_filler(
                    "rag", now=100.0, player=lambda p, c: played.append((p, c))
                )
            )
            self.assertEqual(played, [])
        finally:
            proactive_presence._on_call = prev

        # stop_thinking_filler sets the cooperative cancel flag cleanly
        thinking_filler.stop_thinking_filler()
        self.assertTrue(thinking_filler._STOP_EVENT.is_set())


class TestCorrectionAndDynamicPacing(unittest.TestCase):
    def test_detect_correction_multilingual(self) -> None:
        self.assertTrue(detect_correction("No, the other one"))
        self.assertTrue(detect_correction("Not that tab please"))
        self.assertTrue(detect_correction("I meant the second file"))
        self.assertTrue(detect_correction("Nahi wo nahi, dusra wala"))
        self.assertTrue(detect_correction("नहीं वो नहीं"))
        self.assertTrue(detect_correction("Adu alla, bere ondu"))
        self.assertFalse(detect_correction("Open Chrome please"))
        self.assertFalse(detect_correction("What time is it?"))

    def test_correction_guidance_and_prompt_rules(self) -> None:
        block = human_presence.format_presence_block(correction_needed=True)
        self.assertIn("SELF-CORRECTION PIVOT", block)
        self.assertIn("second tab", block)

        instr = build_agent_instruction("", presence_context=block)
        self.assertIn("CONVERSATIONAL REPAIR, BARGE-IN & NATURAL SPEECH RULES", instr)
        self.assertIn("Oh, my bad", instr)

        txt = build_text_chat_instruction("Nova", "Sachin", "Sachin", "Short.", "", "")
        self.assertIn("No, the other one", txt)

    def test_dynamic_speech_pacing_in_emotion_engine(self) -> None:
        eng = EmotionEngine(persist=False)
        eng.observe_text("OMG I got the job!! So excited!", now=100.0, hour=14)
        exc_pace = eng.delivery_pacing()
        self.assertIn("energetic", exc_pace)
        self.assertIn("unhurried", exc_pace)
        exc_block = eng.format_prompt_block()
        self.assertIn("Pacing:", exc_block)
        self.assertIn("energetic", exc_block)

        eng.observe_text("I'm exhausted and so stressed today", now=120.0, hour=22)
        str_pace = eng.delivery_pacing()
        self.assertIn("slower", str_pace)
        self.assertIn("softer", str_pace)
        self.assertIn("short", str_pace)
        str_block = eng.format_prompt_block()
        self.assertIn("Pacing:", str_block)
        self.assertLess(len(str_block), 850)

        self.assertIn("sad", DYNAMIC_PACING_RULES)
        self.assertIn("excited", DYNAMIC_PACING_RULES)

    def test_slow_tools_and_agent_wiring(self) -> None:
        for rel in (
            "Tools/local_rag_tool.py",
            "Tools/google_maps_tool.py",
            "Tools/ecommerce_tool.py",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("play_thinking_filler", src, msg=rel)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("stop_thinking_filler()", agent_src)
        self.assertIn("detect_correction(txt)", agent_src)
        self.assertIn("correction_needed=True", agent_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
