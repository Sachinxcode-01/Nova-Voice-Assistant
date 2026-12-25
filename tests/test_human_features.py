# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Automated smoke test suite for Nova's unified HumanCore subsystem stack."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import sound_cues, voice_id
from Tools.banter_calibrator import BanterCalibrator
from Tools.episodic_memory import EpisodicMemory
from Tools.habit_engine import HabitEngine
from Tools.human_core import HumanCore
from Tools.rituals import DailyRituals
from Tools.speech_fillers import ZeroLatencyFiller


class TestHumanCorePromptAndPrivacy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "core.db")
        voice_id.clear_guest()

    def tearDown(self) -> None:
        voice_id.clear_guest()
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_human_context_modes_and_budget(self) -> None:
        hc = HumanCore()

        # Normal mode
        normal = hc.build_human_context(is_greeting=False, mood="neutral", intensity=0.1, is_night_mode=False)
        self.assertLessEqual(len(normal), 600)
        self.assertIn("[DELIVERY:", normal)
        self.assertIn("[REPAIR RULES]", normal)
        self.assertIn("[SOCIAL TONE:", normal)

        # Stressed mood enforces serious tone gate
        stressed = hc.build_human_context(is_greeting=False, mood="stressed", intensity=0.8, is_night_mode=False)
        self.assertLessEqual(len(stressed), 600)
        self.assertIn("zero sarcasm or roasting", stressed)

        # Night Mode enforces quiet delivery + serious tone
        night = hc.build_human_context(is_greeting=False, mood="happy", intensity=0.9, is_night_mode=True)
        self.assertLessEqual(len(night), 600)
        self.assertIn("night quiet", night)
        self.assertIn("zero sarcasm or roasting", night)

        # Guest speaker mode enforces privacy shield & hides episodic stories
        EpisodicMemory().log_episode("Private deal", "Confidential contract notes", "open")
        with patch("Tools.voice_id.is_active", return_value=True):
            voice_id.register_guest("Aman")
            guest_ctx = hc.build_human_context(is_greeting=True, mood="neutral", intensity=0.1, is_night_mode=False)
            self.assertLessEqual(len(guest_ctx), 600)
            self.assertIn("Name: Aman", guest_ctx)
            self.assertIn("DO NOT disclose private owner data", guest_ctx)
            self.assertNotIn("Confidential contract", guest_ctx)

    def test_tool_registration_and_nova_spec(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        for tool_name in (
            "set_proactive_nudges",
            "proactive_nudge_status",
            "remember_story_thread",
            "mark_story_resolved",
            "set_banter_mode",
            "set_daily_intention",
            "log_daily_win",
            "get_ritual_summary",
            "register_guest_name",
            "list_learned_habits",
            "forget_habit",
        ):
            self.assertIn(tool_name, agent_src, msg=tool_name)
        for hook in (
            "human_core.on_session_start(",
            "human_core.on_tool_start(",
            "human_core.on_agent_speaking()",
            "human_core.on_session_closing(",
        ):
            self.assertIn(hook, agent_src, msg=hook)

        spec_src = (ROOT / "nova_ui" / "nova.spec").read_text(encoding="utf-8")
        self.assertIn('collect_submodules("Tools")', spec_src)
        self.assertIn('data(os.path.join(ROOT,    "assets"), "assets")', spec_src)
        self.assertTrue((ROOT / "assets" / "fillers").is_dir())
        self.assertTrue((ROOT / "assets" / "sounds" / "cues").is_dir())


class TestConcurrentSqliteAndAudio(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "wal.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_concurrent_writes_under_wal(self) -> None:
        ep = EpisodicMemory()
        bc = BanterCalibrator()
        dr = DailyRituals()
        he = HabitEngine()
        errors: list[Exception] = []

        def _worker(idx: int) -> None:
            try:
                for j in range(6):
                    ep.log_episode(f"Topic {idx}_{j}", f"Summary {idx}_{j}", "open")
                    bc.record_reaction("tech_banter", j % 2 == 0)
                    dr.log_win(f"Win {idx}_{j}")
                    he.record_habit_event("app_launch", f"app_{idx}")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)

        self.assertEqual(errors, [])
        with sqlite3.connect(os.environ["NOVA_DB_PATH"]) as con:
            mode = con.execute("PRAGMA journal_mode;").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")

    def test_sound_cues_and_zero_latency_filler_cooldown_interrupt(self) -> None:
        cues = sound_cues.ensure_all_cues(target_dir=self.tmp / "cues")
        self.assertEqual(len(cues), 4)
        for path in cues.values():
            with wave.open(str(path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertGreater(wf.getnframes(), 0)

        played: list[Path] = []
        filler = ZeroLatencyFiller(cooldown_s=2.0)
        p1 = filler.play_async("vision", now=10.0, player=lambda p: played.append(p))
        self.assertIsNotNone(p1)
        # Inside cooldown -> suppressed
        self.assertIsNone(filler.play_async("search", now=10.5, player=lambda p: played.append(p)))
        # Past cooldown -> plays again
        p2 = filler.play_async("code", now=12.5, player=lambda p: played.append(p))
        self.assertIsNotNone(p2)
        self.assertEqual(len(played), 2)
        # Interrupt sets flag cleanly
        filler.interrupt()
        self.assertTrue(filler.interrupted)

    def test_prompts_include_real_human_thinking_and_talking_context(self) -> None:
        from prompts import build_agent_instruction, build_text_chat_instruction

        voice_instr = build_agent_instruction("")
        self.assertIn("[REAL HUMAN THINKING & TALKING CONTEXT]", voice_instr)
        self.assertIn("Silent room-reading first", voice_instr)
        self.assertIn("Natural thinking cadence", voice_instr)
        self.assertIn("Organic human rhythm", voice_instr)

        text_instr = build_text_chat_instruction(
            "Nova", "Sachin", "Sachin", "Short.", "", ""
        )
        self.assertIn("Think like a real human before replying", text_instr)
        self.assertIn("venting from fix-requests", text_instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
