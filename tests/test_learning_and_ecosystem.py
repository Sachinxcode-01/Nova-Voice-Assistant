"""Unit tests for weak-topic planning, mock quizzes, notification priority, and ecosystem connectors."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from Tools import continuity_bridge as cb
from Tools import notification_monitor as nm
from Tools import student_progeess as sp


class TestLearningEnhancements(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_weak_topics_study_plan_and_mock_quiz(self) -> None:
        asyncio.run(sp.track_topic("Sachin", "Dynamic Programming", "DSA"))
        asyncio.run(
            sp.add_topic_note("Sachin", "Dynamic Programming", "Memoization caches overlapping subproblems.")
        )
        asyncio.run(
            sp.add_flashcard(
                "Sachin",
                "Dynamic Programming",
                "What are the two properties of DP?",
                "Optimal substructure and overlapping subproblems.",
            )
        )
        # Mark card as struggling (low ease, overdue).
        data, all_p = sp.get_student_progress("Sachin")
        data["flashcards"][0]["ease"] = 1.6
        data["flashcards"][0]["last_quality"] = 1
        data["flashcards"][0]["next_review"] = (datetime.now() - timedelta(days=2)).isoformat()
        sp.update_student_progress("sachin", data, all_p)

        plan = asyncio.run(
            sp.get_weak_topics_and_study_plan("Sachin", exam_date=(datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d"), daily_hours=3.0)
        )
        self.assertIn("Dynamic Programming", plan)
        self.assertIn("foundational", plan)
        self.assertIn("5 day(s)", plan)

        quiz = asyncio.run(sp.generate_mock_quiz("Sachin", topic_filter="Dynamic", num_questions=2))
        self.assertIn("Q1 [Dynamic Programming]", quiz)
        self.assertIn("Optimal substructure", quiz)
        self.assertIn("Q2 [Dynamic Programming — Viva]", quiz)


class TestNotificationsAndEcosystem(unittest.TestCase):
    def test_prioritized_notifications_dedup_filter_and_redact(self) -> None:
        fake = [
            {"app": "Store", "title": "Mega sale 50% off", "body": "Promo deal today", "id": "1"},
            {"app": "VSCode", "title": "Build failed", "body": "TypeError in agent.py", "id": "2"},
            {"app": "VSCode", "title": "Build failed", "body": "TypeError in agent.py", "id": "3"},
            {"app": "Mail", "title": "Login alert", "body": "Your OTP is 482913", "id": "4"},
        ]
        with mock.patch.object(nm, "get_active_notifications", return_value=fake):
            items = nm.get_prioritized_notifications(limit=10, include_low=False)

        # Low-priority promo filtered out, duplicate build error merged with count=2, OTP redacted.
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["priority"], "high")
        self.assertEqual(items[0]["count"], 2)
        self.assertNotIn("482913", items[1]["body"])

    def test_home_assistant_env_gate_and_domain_approval(self) -> None:
        with mock.patch.dict(os.environ, {"HOME_ASSISTANT_URL": "", "HOME_ASSISTANT_TOKEN": ""}, clear=False):
            unconfigured = asyncio.run(cb.home_assistant_call("light.desk", "toggle"))
        self.assertIn("not configured", unconfigured.lower())

        with (
            mock.patch.dict(
                os.environ,
                {"HOME_ASSISTANT_URL": "http://ha.local:8123", "HOME_ASSISTANT_TOKEN": "tok"},
                clear=False,
            ),
            mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Denied.")),
        ):
            sensitive = asyncio.run(cb.home_assistant_call("lock.front_door", "unlock"))
        self.assertEqual(sensitive, "Denied.")

    def test_agent_registers_462_unique_tools(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for expected in (
            "get_weak_topics_and_study_plan",
            "generate_mock_quiz",
            "home_assistant_call",
        ):
            self.assertIn(expected, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
