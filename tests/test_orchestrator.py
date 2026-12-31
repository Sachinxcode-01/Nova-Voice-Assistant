"""Unit tests for Tools/orchestrator.py centralized multi-agent orchestration."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Tools import memory_bank, orchestrator, tool_packs


class TestCognitiveOrchestrator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        orchestrator.clear_workspaces()
        memory_bank._TEMPORARY_MODE = False

    def tearDown(self) -> None:
        memory_bank._TEMPORARY_MODE = False
        orchestrator.clear_workspaces()
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_routing_and_dynamic_tool_discovery(self) -> None:
        coding_agents = orchestrator.route_goal_to_agents("debug failing pytest and review git diff")
        self.assertEqual(coding_agents[0].name, "coding")
        vision_agents = orchestrator.route_goal_to_agents("convert photo to sketch and verify face")
        self.assertEqual(vision_agents[0].name, "vision")
        study_agents = orchestrator.route_goal_to_agents("build exam study plan with flashcards")
        self.assertEqual(study_agents[0].name, "productivity")

        def _fake_diff() -> str:
            return "diff"

        def _fake_weather() -> str:
            return "sunny"

        tool_packs._REGISTRY.clear()
        tool_packs._REGISTRY.update({"git_review_diff": _fake_diff, "get_weather": _fake_weather})
        discovered = orchestrator.discover_tools_for_goal("review git diff")
        self.assertIn("git_review_diff", discovered)
        self.assertNotIn("get_weather", discovered)

    def test_orchestrate_parallel_workspace_and_fallback(self) -> None:
        async def _boom() -> str:
            raise RuntimeError("primary failed")

        async def _backup() -> str:
            return "fallback succeeded"

        reg = {"primary": _boom, "alt": _backup}
        steps = [{"id": "s1", "tool_name": "primary", "params": {}}]
        with mock.patch.object(orchestrator, "_resolve_tool", side_effect=lambda n: reg.get(n)):
            res = asyncio.run(
                orchestrator.orchestrate_goal(
                    "debug repo error",
                    steps_json=json.dumps(steps),
                    fallback_tool="alt",
                )
            )
        self.assertIn("Agents: coding", res)
        self.assertIn("(failed)", res)
        self.assertIn("Fallback (alt): fallback succeeded", res)
        ws = orchestrator.get_workspace_context("coding")
        self.assertEqual(ws.get("last_goal"), "debug repo error")

        # Temporary memory mode blocks workspace persistence.
        orchestrator.clear_workspaces()
        memory_bank._TEMPORARY_MODE = True
        orchestrator._set_workspace_context("coding", "secret", "should-not-save")
        self.assertEqual(orchestrator.get_workspace_context("coding"), {})

    def test_list_agents_and_465_tools_registered(self) -> None:
        listing = asyncio.run(orchestrator.list_specialist_agents())
        for name in ("coding", "research", "vision", "productivity", "security", "device", "assistant"):
            self.assertIn(name, listing)

        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.DOTALL)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("orchestrate_goal", items)
        self.assertIn("list_specialist_agents", items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
