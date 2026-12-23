# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Leda filler generator, speech_fillers, and HabitEngine."""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import wave
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import speech_fillers
from Tools.habit_engine import HabitEngine, forget_habit, list_learned_habits
from prompts import build_agent_instruction
from scripts import generate_fillers


class TestGenerateFillersAndPlayback(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_filler_catalog_and_wav_wrapping(self) -> None:
        total = sum(len(v) for v in generate_fillers.FILLERS.values())
        self.assertEqual(total, 11)
        out = self.tmp / "vision" / "let_me_look.wav"
        # Raw 16-bit mono PCM (2400 samples = 100ms @ 24kHz)
        generate_fillers._write_pcm_wav(out, b"\x00\x00" * 2400, mime_type="audio/L16;rate=24000")
        self.assertTrue(out.exists())
        with wave.open(str(out), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 24000)

        played: list[Path] = []
        chosen = speech_fillers.play_filler(
            "vision", base_dir=self.tmp, cooldown_s=0.0, player=lambda p: played.append(p)
        )
        self.assertEqual(chosen, out)
        self.assertEqual(played, [out])


class TestHabitEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "habits.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_upsert_anticipation_dismiss_and_forget(self) -> None:
        he = HabitEngine()
        weekday = datetime(2026, 12, 23, 9, 30)  # Wednesday
        weekend = datetime(2026, 12, 26, 9, 30)  # Saturday

        # Record 3 hits -> not yet >= 4
        for _ in range(3):
            he.record_habit_event("app_launch", "VS Code", dt=weekday)
        self.assertEqual(he.get_anticipated_habit_hint(dt=weekday), "")

        # 4th hit -> surfaces anticipation hint within hour ± 1
        he.record_habit_event("app_launch", "VS Code", dt=weekday)
        hint = he.get_anticipated_habit_hint(dt=datetime(2026, 12, 23, 10, 15))
        self.assertIn("[LEARNED HABIT CONTEXT", hint)
        self.assertIn("vs_code", hint)
        self.assertIn("4 times recently", hint)

        # Already suggested this session -> returns ""
        self.assertEqual(he.get_anticipated_habit_hint(dt=weekday), "")

        # Weekend does not match weekday habit
        he.reset_session_suggestions()
        self.assertEqual(he.get_anticipated_habit_hint(dt=weekend), "")

        # Stale (>14 days old) does not match
        stale = weekday + timedelta(days=15)
        self.assertEqual(he.get_anticipated_habit_hint(dt=stale), "")

        # Verify unique index exists
        with sqlite3.connect(os.environ["NOVA_DB_PATH"]) as con:
            idx = con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_user_habits_unique'"
            ).fetchone()
            self.assertIsNotNone(idx)

        # 3 dismissals silence future suggestions
        for _ in range(3):
            he.record_suggestion_dismissed("vs_code")
        he.reset_session_suggestions()
        self.assertEqual(he.get_anticipated_habit_hint(dt=weekday), "")

        # Voice tools list & forget
        listed = asyncio.run(list_learned_habits())
        self.assertIn("vs_code", listed)
        forgot = asyncio.run(forget_habit("vs_code"))
        self.assertIn("Forgot", forgot)
        self.assertIn("haven't learned", asyncio.run(list_learned_habits()))

    def test_prompts_agent_and_spec_wiring(self) -> None:
        instr = build_agent_instruction("")
        self.assertIsInstance(instr, str)
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        for needle in (
            "habit_engine.record_habit_event",
            "habit_engine.record_suggestion_dismissed()",
            "list_learned_habits",
            "forget_habit",
        ):
            self.assertIn(needle, agent_src, msg=needle)

        spec_src = (ROOT / "nova_ui" / "nova.spec").read_text(encoding="utf-8")
        self.assertIn('data(os.path.join(ROOT,    "assets"), "assets")', spec_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
