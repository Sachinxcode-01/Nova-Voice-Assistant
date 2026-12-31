"""Unit tests for Phase 13 (Nova Skill Studio) and Phase 14 (Predictive Intelligence)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from Tools import companion_tools as ct
from Tools import habit_engine as he


class TestSkillStudio(unittest.TestCase):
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

    def test_validate_describe_export_import_and_triggers(self) -> None:
        steps = json.dumps(
            [
                {"action": "open_app", "value": "vscode"},
                {"action": "volume", "value": "35"},
                {"action": "open_url", "value": "https://github.com"},
            ]
        )
        asyncio.run(ct.save_routine("focus_dev", steps))

        desc = asyncio.run(ct.test_and_describe_skill("focus_dev"))
        self.assertIn("VALID (3 step(s))", desc)
        self.assertIn("app_launch", desc)

        bundle = asyncio.run(ct.export_skill_bundle("focus_dev", version="1.2.0"))
        parsed = json.loads(bundle)
        self.assertEqual(parsed["schema"], "nova.skill.v1")
        self.assertEqual(parsed["version"], "1.2.0")

        # Reject secrets & non-HTTP URLs inside skill validation.
        with self.assertRaises(ValueError):
            ct.validate_skill_steps([{"action": "open_url", "value": "javascript:alert(1)"}])
        with self.assertRaises(ValueError):
            ct.validate_skill_steps([{"action": "open_app", "value": "password is secret123"}])

        # Import requires approval.
        parsed["name"] = "shared_dev"
        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Denied.")):
            denied = asyncio.run(ct.import_skill_bundle(json.dumps(parsed)))
        self.assertEqual(denied, "Denied.")
        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value=None)):
            ok = asyncio.run(ct.import_skill_bundle(json.dumps(parsed)))
        self.assertIn("Imported skill 'shared_dev'", ok)

        # Event-driven triggers match once and obey cooldown.
        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value=None)):
            reg = asyncio.run(
                ct.register_automation_trigger("morning_dev", "hour_equals", "9", "focus_dev")
            )
        self.assertIn("Registered trigger 'morning_dev'", reg)
        self.assertEqual(ct.evaluate_triggers(hour=9, cooldown_s=3600.0), ["focus_dev"])
        self.assertEqual(ct.evaluate_triggers(hour=9, cooldown_s=3600.0), [])
        self.assertIn("morning_dev", asyncio.run(ct.list_automation_triggers()))
        self.assertIn("Deleted trigger", asyncio.run(ct.delete_automation_trigger("morning_dev")))


class TestPredictiveIntelligence(unittest.TestCase):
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

    def test_feedback_tuning_and_predictive_ranking(self) -> None:
        now = datetime.now()
        for _ in range(5):
            he.habit_engine.record_habit_event("routine", "focus_dev", dt=now)
        he.habit_engine.record_habit_event("routine", "ignored_app", dt=now)
        asyncio.run(he.habit_feedback("ignored_app", accepted=False))

        preds = he.predict_next_actions(limit=5, dt=now)
        self.assertGreaterEqual(len(preds), 1)
        self.assertEqual(preds[0]["target"], "focus_dev")
        self.assertGreater(preds[0]["confidence"], 0.7)

        summary = asyncio.run(he.get_predictive_suggestions(limit=3))
        self.assertIn("focus_dev", summary)

    def test_agent_registers_473_unique_tools(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.DOTALL)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for expected in (
            "test_and_describe_skill",
            "export_skill_bundle",
            "import_skill_bundle",
            "register_automation_trigger",
            "list_automation_triggers",
            "delete_automation_trigger",
            "get_predictive_suggestions",
            "habit_feedback",
        ):
            self.assertIn(expected, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), 512)


if __name__ == "__main__":
    unittest.main(verbosity=2)
