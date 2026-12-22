# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Nova's caring & wellbeing follow-up features."""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import companion_tools
from prompts import build_agent_instruction, build_session_instruction


class TestCaringFeatures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "care.db")
        companion_tools._STREAK_STATE["last_checkin_at"] = 0.0

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_capture_care_note_multilingual(self) -> None:
        self.assertEqual(companion_tools.capture_care_note("I have a really bad headache", now=1000)["category"], "health")
        self.assertEqual(companion_tools.capture_care_note("Bahut tez sir dard hai yaar", now=1100)["category"], "health")
        self.assertEqual(companion_tools.capture_care_note("I didn't sleep at all last night", now=1200)["category"], "sleep")
        self.assertEqual(companion_tools.capture_care_note("Haven't eaten anything since morning", now=1300)["category"], "meal")
        self.assertEqual(companion_tools.capture_care_note("Naale exam ide tumba tension", now=1400)["category"], "big_moment")
        self.assertEqual(companion_tools.capture_care_note("ನನಗೆ ಜ್ವರ ಬಂದಿದೆ", now=1500)["category"], "health")
        self.assertEqual(companion_tools.capture_care_note("Had a fight with my friend today", now=1600)["category"], "personal")

    def test_capture_care_note_skips_negation_and_secrets(self) -> None:
        self.assertIsNone(companion_tools.capture_care_note("I have no headache anymore", now=1000))
        self.assertIsNone(companion_tools.capture_care_note("Sir dard nahi hai", now=1000))
        self.assertIsNone(companion_tools.capture_care_note("My headache password: secretValue99", now=1000))
        self.assertIsNone(companion_tools.capture_care_note("Open Chrome please", now=1000))

    def test_care_note_followup_timing_and_expiry(self) -> None:
        t0 = 1_700_000_000.0
        companion_tools.capture_care_note("I have a fever today", now=t0)
        # Too soon (2 min later): should not follow up yet.
        self.assertIsNone(companion_tools.get_due_care_note(min_age_s=900.0, now=t0 + 120))
        # After 20 min: greeting peek finds it, proactive care surfaces and marks it followed up.
        hint = companion_tools.peek_care_greeting_hint(min_age_s=600.0, now=t0 + 1200)
        self.assertIn("fever", hint)
        prompt = companion_tools.get_proactive_care_prompt(session_minutes=15, hour=12, now=t0 + 1200)
        self.assertIsNotNone(prompt)
        assert prompt is not None
        self.assertEqual(prompt["kind"], "care_note:health")
        # Already surfaced — won't nag again.
        self.assertIsNone(companion_tools.get_due_care_note(min_age_s=0.0, now=t0 + 1500))
        # Expired after 36h.
        companion_tools.capture_care_note("Sore throat", now=t0)
        self.assertIsNone(companion_tools.get_due_care_note(min_age_s=0.0, now=t0 + 37 * 3600))

    def test_meal_window_and_cooldown(self) -> None:
        dt_lunch = datetime(2026, 12, 22, 14, 30)
        res = companion_tools.get_proactive_care_prompt(session_minutes=20, hour=14, dt=dt_lunch)
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res["kind"], "meal_time")
        self.assertIn("lunch", res["prompt"].lower())
        # Cooldown blocks immediate second nudge.
        self.assertIsNone(companion_tools.get_proactive_care_prompt(session_minutes=20, hour=14, dt=dt_lunch))
        # Even after cooldown reset, same day's lunch window won't repeat.
        companion_tools._STREAK_STATE["last_checkin_at"] = 0.0
        self.assertIsNone(companion_tools.get_proactive_care_prompt(session_minutes=20, hour=14, dt=dt_lunch))

    def test_emotional_care_and_checkin_tool(self) -> None:
        res = companion_tools.get_proactive_care_prompt(
            session_minutes=15, mood="sad", hour=12, dt=datetime(2026, 12, 22, 12, 0)
        )
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res["kind"], "emotional_care:sad")

        companion_tools.capture_care_note("I have a migraine")
        companion_tools._STREAK_STATE["last_checkin_at"] = 0.0
        tool_out = asyncio.run(companion_tools.check_in_status(session_minutes=20))
        self.assertIn("migraine", tool_out)

    def test_prompts_agent_and_token_server_wiring(self) -> None:
        import time

        companion_tools.capture_care_note("I barely slept last night", now=time.time() - 1200)
        instr = build_agent_instruction("")
        self.assertIn("GENUINE CARING & WELLBEING", instr)

        session_instr = build_session_instruction()
        self.assertIn("Caring context", session_instr)
        self.assertIn("barely slept", session_instr)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("capture_care_note", agent_src)
        self.assertIn("get_proactive_care_prompt", agent_src)
        self.assertIn("[CARE]", agent_src)

        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("capture_care_note", token_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
