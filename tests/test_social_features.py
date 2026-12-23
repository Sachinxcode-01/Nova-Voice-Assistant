# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for banter calibrator, daily rituals, and guest privacy shield."""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import voice_id
from Tools.banter_calibrator import BanterCalibrator, set_banter_mode
from Tools.episodic_memory import episodic_memory, remember_story_thread
from Tools.file_searching import list_folder
from Tools.rituals import DailyRituals, get_ritual_summary, log_daily_win, set_daily_intention
from Tools.send_email import check_email
from prompts import build_agent_instruction


class TestBanterCalibrator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "social.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_weights_clamping_and_reaction_signals(self) -> None:
        bc = BanterCalibrator()
        self.assertEqual(bc.get_banter_level(), "balanced")
        self.assertAlmostEqual(bc.record_reaction("tech_banter", True), 0.58, places=3)
        self.assertAlmostEqual(bc.record_reaction("playful_roast", False), 0.35, places=3)

        # Observe laughter and dismissal cues
        self.assertTrue(bc.observe_reaction_text("haha that was hilarious!", category="dry_wit"))
        self.assertAlmostEqual(bc.get_weights()["dry_wit"], 0.58, places=3)
        self.assertFalse(bc.observe_reaction_text("not now, focus please", category="dry_wit"))
        self.assertAlmostEqual(bc.get_weights()["dry_wit"], 0.43, places=3)

        # Clamp bounds [0.0, 1.0]
        for _ in range(10):
            bc.record_reaction("tech_banter", True)
            bc.record_reaction("playful_roast", False)
        self.assertEqual(bc.get_weights()["tech_banter"], 1.0)
        self.assertEqual(bc.get_weights()["playful_roast"], 0.0)

        # Voice tool changes mode cleanly
        out = asyncio.run(set_banter_mode("playful"))
        self.assertIn("playful", out)
        self.assertEqual(bc.get_banter_level(), "playful")

    def test_hard_room_read_gate(self) -> None:
        bc = BanterCalibrator()
        # High-intensity heavy mood triggers strict serious directive
        d_stress = bc.get_banter_directive("stressed", 0.7, is_night_mode=False)
        self.assertEqual(
            d_stress,
            "[SOCIAL TONE: Serious, supportive, zero sarcasm or roasting. The user needs focus or calm presence.]",
        )
        # Night Mode also forces calm supportive tone
        d_night = bc.get_banter_directive("happy", 0.9, is_night_mode=True)
        self.assertEqual(d_night, d_stress)

        # Normal calm mood reflects preferred category and banter_level
        bc.record_reaction("tech_banter", True)
        d_norm = bc.get_banter_directive("neutral", 0.1, is_night_mode=False)
        self.assertIn("tech_banter", d_norm)
        self.assertIn("banter_level=balanced", d_norm)


class TestDailyRituals(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "rituals.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_morning_evening_windows_and_once_per_day_gating(self) -> None:
        r = DailyRituals()
        morn = datetime(2026, 12, 23, 8, 30)
        midday = datetime(2026, 12, 23, 14, 0)
        eve = datetime(2026, 12, 23, 21, 30)

        # Morning hint appears before intention is set
        self.assertIn("MORNING RITUAL", r.get_ritual_prompt_hint(dt=morn))
        # Disappears once completed today
        r.set_intention("Ship social features", dt=morn)
        self.assertEqual(r.get_ritual_prompt_hint(dt=morn), "")

        # Midday neutral -> empty
        self.assertEqual(r.get_ritual_prompt_hint(dt=midday), "")

        # Evening win-log hint appears before win logged
        self.assertIn("EVENING RITUAL", r.get_ritual_prompt_hint(dt=eve))
        r.log_win("Finished all unit tests", dt=eve)
        self.assertEqual(r.get_ritual_prompt_hint(dt=eve), "")

        # Low mood recalls recent wins for encouragement
        low_hint = r.get_ritual_prompt_hint(dt=midday, mood="frustrated")
        self.assertIn("RECENT WINS", low_hint)
        self.assertIn("Finished all unit tests", low_hint)

        # Voice tools & table verification
        self.assertIn("Locked in", asyncio.run(set_daily_intention("Refactor prompts")))
        self.assertIn("Logged today's win", asyncio.run(log_daily_win("Zero build errors")))
        self.assertIn("Zero build errors", asyncio.run(get_ritual_summary()))

        with sqlite3.connect(os.environ["NOVA_DB_PATH"]) as con:
            tables = {
                row[0]
                for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            self.assertIn("daily_rituals", tables)


class TestGuestPrivacyShield(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "guest.db")
        voice_id.clear_guest()

    def tearDown(self) -> None:
        voice_id.clear_guest()
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_guest_social_framing_and_tool_gates(self) -> None:
        episodic_memory.log_episode("Secret project", "Private architectural plan", "open")
        with patch("Tools.voice_id.is_active", return_value=True):
            msg = asyncio.run(voice_id.register_guest_name("Rahul"))
            self.assertIn("Rahul", msg)
            self.assertTrue(voice_id.is_guest_blocked())

            block = voice_id.format_guest_social_block()
            self.assertIn("[SOCIAL CONTEXT: A guest speaker is talking (Name: Rahul).", block)
            self.assertIn("DO NOT disclose private owner data", block)

            instr = build_agent_instruction("")
            self.assertIn("Name: Rahul", instr)
            # Episodic memory hidden from prompt during guest session
            self.assertEqual(episodic_memory.get_recent_context(days=3), "")

            # Sensitive tools gated
            self.assertIn("Privacy Shield", asyncio.run(check_email()))
            self.assertIn("Privacy Shield", asyncio.run(remember_story_thread("t", "s")))
            self.assertIn("Privacy Shield", asyncio.run(list_folder("desktop")))

        # Owner verified clears guest shield
        voice_id.clear_guest()
        self.assertFalse(voice_id.is_guest_blocked())

    def test_agent_registration_wiring(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        for needle in (
            "set_banter_mode",
            "set_daily_intention",
            "log_daily_win",
            "get_ritual_summary",
            "register_guest_name",
            "banter_calibrator.observe_reaction_text",
        ):
            self.assertIn(needle, agent_src, msg=needle)


if __name__ == "__main__":
    unittest.main(verbosity=2)
