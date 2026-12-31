# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Deep Autobiographical & Shared Memory."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.shared_memory import SharedMemoryManager
from prompts import build_agent_instruction, build_session_instruction


class TestSharedMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_en = os.environ.get("NOVA_SHARED_MEMORY_ENABLED")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "shared.db")
        os.environ.pop("NOVA_SHARED_MEMORY_ENABLED", None)

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_en is None:
            os.environ.pop("NOVA_SHARED_MEMORY_ENABLED", None)
        else:
            os.environ["NOVA_SHARED_MEMORY_ENABLED"] = self.prev_en
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_episodic_story_recall_two_days_later(self) -> None:
        tue = datetime(2026, 12, 22, 16, 0)
        thu = datetime(2026, 12, 24, 10, 0)
        sm1 = SharedMemoryManager(persist=True)
        sm1.observe_turn("Stuck on a LiveKit build issue all afternoon", dt=tue)
        sm1.observe_turn("My password is superSecretPassword99", dt=tue)
        self.assertEqual(len(sm1.get_recent_episodes()), 1)

        # Reload from nova.db -> persists across restart
        sm2 = SharedMemoryManager(persist=True)
        # Same day -> not surfaced yet
        self.assertIsNone(sm2.get_followup_episode(dt=tue))

        # Two days later -> recalls Tuesday's struggle
        hint = sm2.peek_episode_greeting_hint(dt=thu)
        self.assertIn("Tuesday", hint)
        self.assertIn("LiveKit build issue", hint)

        # Mark greeted -> won't repeat
        self.assertTrue(sm2.mark_greeted_episode())
        self.assertIsNone(sm2.get_followup_episode(dt=thu))

    def test_silent_preference_learning_and_prompt_block(self) -> None:
        sm1 = SharedMemoryManager(persist=True)
        # One hit isn't enough for shopping/song habits
        sm1.record_preference_signal("shopping_store", "amazon")
        self.assertNotIn("shopping_store", sm1.get_learned_preferences())

        # Second hit promotes it automatically
        sm1.record_preference_signal("shopping_store", "amazon")
        sm1.record_preference_signal("favorite_songs", "Kesariya")
        sm1.record_preference_signal("favorite_songs", "Kesariya")
        sm1.observe_turn("Please use type hints and pytest for this module")
        sm1.observe_turn("I prefer concise replies")

        sm2 = SharedMemoryManager(persist=True)
        prefs = sm2.get_learned_preferences()
        self.assertEqual(prefs["shopping_store"], ["amazon"])
        self.assertEqual(prefs["favorite_songs"], ["kesariya"])
        self.assertIn("type hints", prefs["code_style"])
        self.assertIn("pytest", prefs["code_style"])

        block = sm2.format_prompt_block()
        self.assertIn("LEARNED PREFERENCES", block)
        self.assertIn("Amazon", block)
        self.assertIn("Kesariya", block)
        instr = build_agent_instruction("", shared_memory_context=block)
        self.assertIn("LEARNED PREFERENCES", instr)
        self.assertIn("OPINIONATED PERSONALITY & PLAYFUL PUSHBACK", instr)

    def test_opinionated_pushback_tabs_and_procrastination(self) -> None:
        sm = SharedMemoryManager(persist=False, pushback_cooldown_s=60.0)
        # 40 browser tabs tease (obeys anyway)
        pb_tabs = sm.observe_turn("Open this link, I have 40 browser tabs open", now=100.0)
        self.assertIsNotNone(pb_tabs)
        assert pb_tabs is not None
        self.assertEqual(pb_tabs["kind"], "many_tabs")
        self.assertIn("40 tabs", sm.format_prompt_block(now=105.0))
        self.assertTrue(sm.clear_pushback())

        # Mark an important task
        sm.observe_turn("Important task: finish the pitch deck tonight", now=200.0)
        # 5 min later -> too soon for procrastination pushback
        self.assertIsNone(sm.observe_turn("Open YouTube please", now=500.0))
        # 40 min later -> playful pushback triggered
        pb_proc = sm.observe_turn("Open YouTube for a bit", now=2600.0)
        self.assertIsNotNone(pb_proc)
        assert pb_proc is not None
        self.assertEqual(pb_proc["kind"], "procrastination")
        self.assertIn("obey", pb_proc["message"].lower())

        # Completing task clears procrastination triggers
        sm.observe_turn("Finished the pitch deck!", now=2700.0)
        self.assertIsNone(sm.observe_turn("Open Netflix now", now=3000.0))

    def test_wiring_and_session_greeting(self) -> None:
        tue = datetime.now() - timedelta(days=2)
        from Tools.shared_memory import shared_memory as global_sm

        # Reset singleton state against our temp DB for isolated check
        global_sm._state = {"episodes": [], "prefs": {"shopping_store": {}, "favorite_songs": {}, "code_style": {}, "general": {}}, "important_tasks": []}
        global_sm.record_episode("Struggled with PyInstaller DLL crash", kind="struggle", dt=tue)

        sess_instr = build_session_instruction()
        self.assertIn("Past story recall", sess_instr)
        self.assertIn("PyInstaller DLL crash", sess_instr)

        for rel, needle in (
            ("Tools/bytune.py", 'record_preference_signal("favorite_songs"'),
            ("Tools/ecommerce_tool.py", 'record_preference_signal("shopping_store"'),
            ("agent.py", "shared_memory.observe_turn("),
            ("agent.py", "shared_memory.mark_greeted_episode()"),
            ("agent.py", "shared_memory.clear_pushback()"),
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(needle, src, msg=rel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
