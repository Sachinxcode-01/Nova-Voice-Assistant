"""Unit tests for reminder history persistence, care priority, queued instructions, and bridge events."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from Tools import companion_tools, reminder
from prompts import build_agent_instruction

ROOT = Path(__file__).resolve().parent.parent


class TestReminderHistoryAndImprovements(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_mem = os.environ.get("NOVA_MEMORY_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        os.environ["NOVA_MEMORY_PATH"] = str(self.tmp / "memory.json")
        companion_tools._STREAK_STATE["last_checkin_at"] = 0.0

    def tearDown(self) -> None:
        for k, v in (
            ("NOVA_DB_PATH", self.prev_db),
            ("NOVA_MEMORY_PATH", self.prev_mem),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_reminder_history_saves_set_triggered_and_cancelled_in_db_and_memory_json(
        self,
    ) -> None:
        # 1. Set two reminders
        res1 = asyncio.run(reminder.set_reminder("Drink warm water", "1 seconds"))
        res2 = asyncio.run(reminder.set_reminder("Call Rahul", "30 minutes"))
        self.assertIn("Reminder set ho gaya", res1)
        self.assertIn("Reminder set ho gaya", res2)

        # 2. Wait briefly and trigger the first reminder via pop_due_reminders
        import time

        time.sleep(1.1)
        due = reminder.pop_due_reminders()
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0][1], "Drink warm water")

        # 3. Cancel the second reminder — must STILL stay in history!
        cancelled = asyncio.run(reminder.cancel_reminder("Call Rahul"))
        self.assertIn("history saved", cancelled)

        # Verify SQLite full history
        hist = reminder.get_reminder_history(limit=10)
        statuses = [(h["text"], h["status"]) for h in hist]
        self.assertIn(("Drink warm water", "set"), statuses)
        self.assertIn(("Drink warm water", "triggered"), statuses)
        self.assertIn(("Call Rahul", "set"), statuses)
        self.assertIn(("Call Rahul", "cancelled"), statuses)

        # Verify memory.json mirror preserves full history
        mem = json.loads((self.tmp / "memory.json").read_text(encoding="utf-8"))
        self.assertIn("reminder_history", mem)
        mem_pairs = [(e["text"], e["status"]) for e in mem["reminder_history"]]
        self.assertIn(("Drink warm water", "triggered"), mem_pairs)
        self.assertIn(("Call Rahul", "cancelled"), mem_pairs)

        # Verify tool outputs & prompt memory exposure
        hist_out = asyncio.run(reminder.view_reminder_history(status="cancelled"))
        self.assertIn("Call Rahul", hist_out)
        self.assertNotIn("Drink warm water", hist_out)

        view_out = asyncio.run(reminder.view_reminders(include_history=True))
        self.assertIn("Reminder History", view_out)

        instr = build_agent_instruction("")
        self.assertIn("RECENT REMINDER HISTORY", instr)
        self.assertIn("Drink warm water", instr)
        self.assertIn("view_reminder_history", instr)

    def test_reminder_history_redacts_secrets(self) -> None:
        reminder.record_reminder_history(
            "rem_99", "Use password: SuperSecretValue123", status="set"
        )
        rows = reminder.get_reminder_history(limit=5)
        self.assertNotIn("SuperSecretValue123", rows[0]["text"])
        self.assertIn("[hidden]", rows[0]["text"])

    def test_emotional_care_takes_priority_over_meal_window(self) -> None:
        # 21:35 is inside the late-dinner window; sad mood must win!
        dt_dinner = datetime(2026, 12, 22, 21, 35)
        res = companion_tools.get_proactive_care_prompt(
            session_minutes=15, mood="sad", hour=21, dt=dt_dinner
        )
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res["kind"], "emotional_care:sad")

    def test_agent_and_token_server_improvements_wired(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("async def _queue_instruction_update", agent_src)
        self.assertIn("async def _flush_pending_instruction", agent_src)
        self.assertIn("view_reminder_history", agent_src)
        self.assertIn("NOVA_LATE_NIGHT_MUTE_NOTIFS", agent_src)
        # Only one actual agent.update_instructions(...) call site should remain!
        self.assertEqual(agent_src.count("await agent.update_instructions("), 1)

        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn('elif etype == "emotion_state":', token_src)
        self.assertIn('elif etype == "care_checkin":', token_src)
        self.assertIn('elif etype == "night_mode_state":', token_src)
        self.assertIn("self.last_emotion_state", token_src)

    def test_memory_archive_saves_and_searches_evicted_turns(self) -> None:
        from Tools.nova_store import archive_memory_turns, search_memory_archive

        count = archive_memory_turns(
            [
                {
                    "role": "user",
                    "content": "My favorite hackathon project used password: TopSecretPassword1",
                    "timestamp": "2026-12-01T10:00:00",
                },
                {
                    "role": "assistant",
                    "content": "Sounds awesome!",
                    "timestamp": "2026-12-01T10:00:05",
                },
            ]
        )
        self.assertEqual(count, 2)
        hits = search_memory_archive("hackathon")
        self.assertEqual(len(hits), 1)
        self.assertIn("[hidden]", hits[0]["content"])
        self.assertNotIn("TopSecretPassword1", hits[0]["content"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
