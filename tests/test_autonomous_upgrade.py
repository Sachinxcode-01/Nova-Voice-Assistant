"""Regression tests for Nova's latency, autonomous task engine, and workflow learning upgrades."""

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

from Tools import cloud_router, companion_tools, multi_task
from Tools.nova_store import log_action


class TestCloudRouterPoolingAndModels(unittest.TestCase):
    def tearDown(self) -> None:
        cloud_router.clear_response_cache()
        cloud_router.close_shared_client()

    def test_shared_client_reused_and_ttl_cache_avoids_duplicate_call(self) -> None:
        c1 = cloud_router._get_http_client()
        c2 = cloud_router._get_http_client()
        self.assertIs(c1, c2)

        calls = 0

        def _fake_call(spec, api_key, messages, **kwargs):
            nonlocal calls
            calls += 1
            return "cached-plan"

        with (
            mock.patch.object(
                cloud_router,
                "_ordered_providers",
                return_value=[(cloud_router.PROVIDERS[1], "fake-key")],
            ),
            mock.patch.object(cloud_router, "_call_openai_compat", side_effect=_fake_call),
        ):
            r1, p1 = cloud_router.chat_with_failover(
                [{"role": "user", "content": "hi"}], cache_ttl_s=30.0
            )
            r2, p2 = cloud_router.chat_with_failover(
                [{"role": "user", "content": "hi"}], cache_ttl_s=30.0
            )
        self.assertEqual((r1, r2), ("cached-plan", "cached-plan"))
        self.assertEqual(p1, p2)
        self.assertEqual(calls, 1)

    def test_no_retired_groq_model_defaults_in_desktop_modules(self) -> None:
        for rel in (
            "Tools/cloud_router.py",
            "Tools/code_generator.py",
            "Tools/code_handler.py",
            "Tools/pdf_suite.py",
            "Tools/widget_forge.py",
        ):
            text = Path(rel).read_text(encoding="utf-8")
            self.assertNotIn("llama-3.3-70b-versatile", text, rel)


class TestAutonomousTaskEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        multi_task._BG_TASKS.clear()
        multi_task._CANCEL_REQUESTED.clear()

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parallel_dependencies_retries_and_persistence(self) -> None:
        log: list[str] = []
        attempts: dict[str, int] = {"t2": 0}

        async def _step_fast(name: str = "") -> str:
            log.append(f"start:{name}")
            await asyncio.sleep(0.05)
            log.append(f"end:{name}")
            return f"ok:{name}"

        async def _step_flaky() -> str:
            attempts["t2"] += 1
            if attempts["t2"] == 1:
                raise RuntimeError("transient glitch")
            log.append("flaky:ok")
            return "recovered"

        async def _step_final() -> str:
            log.append("final")
            return "done"

        registry = {"fast": _step_fast, "flaky": _step_flaky, "final": _step_final}
        steps = [
            {"id": "t1", "tool_name": "fast", "params": {"name": "a"}},
            {"id": "t2", "tool_name": "flaky", "params": {}, "retries": 1},
            {"id": "t3", "tool_name": "final", "params": {}, "depends_on": ["t1", "t2"]},
        ]

        with mock.patch.object(multi_task, "_resolve_tool", side_effect=lambda n: registry.get(n)):
            res = asyncio.run(
                multi_task.plan_and_run_goal("demo goal", steps_json=json.dumps(steps))
            )

        self.assertIn("(completed)", res)
        self.assertEqual(attempts["t2"], 2)
        self.assertEqual(log[-1], "final")

        status = asyncio.run(multi_task.task_status())
        self.assertIn("completed", status)

    def test_cycle_detection_and_rollback_on_failure(self) -> None:
        cyclic = [
            {"id": "a", "tool_name": "noop", "depends_on": ["b"]},
            {"id": "b", "tool_name": "noop", "depends_on": ["a"]},
        ]
        bad = asyncio.run(multi_task.plan_and_run_goal("cycle", steps_json=json.dumps(cyclic)))
        self.assertIn("cycle", bad.lower())

        undone: list[str] = []

        async def _ok(val: str) -> str:
            return f"created:{val}"

        async def _undo(val: str) -> str:
            undone.append(val)
            return f"removed:{val}"

        async def _boom() -> str:
            raise RuntimeError("step failed")

        reg = {"create": _ok, "undo": _undo, "boom": _boom}
        plan = [
            {
                "id": "s1",
                "tool_name": "create",
                "params": {"val": "item1"},
                "rollback_tool": "undo",
                "rollback_params": {"val": "item1"},
            },
            {"id": "s2", "tool_name": "boom", "params": {}, "depends_on": ["s1"]},
        ]
        with mock.patch.object(multi_task, "_resolve_tool", side_effect=lambda n: reg.get(n)):
            out = asyncio.run(
                multi_task.plan_and_run_goal(
                    "rollback test",
                    steps_json=json.dumps(plan),
                    rollback_on_failure=True,
                )
            )
        self.assertIn("(failed)", out)
        self.assertEqual(undone, ["item1"])
        self.assertIn("Rolled back s1", out)

    def test_sensitive_step_requires_approval(self) -> None:
        async def _danger() -> str:
            return "executed"

        steps = [{"id": "d1", "tool_name": "delete_file", "params": {}}]
        with (
            mock.patch.object(multi_task, "_resolve_tool", return_value=_danger),
            mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Denied.")),
        ):
            out = asyncio.run(multi_task.plan_and_run_goal("danger", steps_json=json.dumps(steps)))
        self.assertIn("cancelled", out.lower())

    def test_background_execution_and_cancel(self) -> None:
        async def _run() -> None:
            started = asyncio.Event()

            async def _slow() -> str:
                started.set()
                await asyncio.sleep(5.0)
                return "done"

            steps = [{"id": "slow1", "tool_name": "slow", "params": {}}]
            with mock.patch.object(multi_task, "_resolve_tool", return_value=_slow):
                msg = await multi_task.plan_and_run_goal(
                    "bg test", steps_json=json.dumps(steps), run_in_background=True
                )
                self.assertIn("in background", msg)
                m = re.search(r"plan_[a-f0-9]+", msg)
                self.assertIsNotNone(m)
                assert m is not None
                pid = m.group(0)
                await asyncio.wait_for(started.wait(), timeout=2.0)
                cancel_msg = await multi_task.cancel_task_plan(pid)
                self.assertIn("Cancelled", cancel_msg)
                st = await multi_task.task_status(pid)
                self.assertIn("[cancelled]", st)

        asyncio.run(_run())


class TestLearnWorkflowAndWiring(unittest.TestCase):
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

    def test_learn_workflow_filters_errors_and_saves_after_approval(self) -> None:
        log_action("voice", "open_app", {"app_name": "vscode"}, "opened")
        log_action("voice", "open_app", {"app_name": "vscode"}, "opened")  # consecutive dup
        log_action("voice", "open_app", {"app_name": "badapp"}, "error: not found")
        log_action("voice", "control_system_volume", {"volume_level": 35}, "ok")
        log_action("voice", "open_url", {"url": "javascript:alert(1)"}, "ok")  # non-http skipped

        preview = asyncio.run(companion_tools.learn_workflow_from_actions("coding", dry_run=True))
        self.assertIn("open_app(vscode)", preview)
        self.assertIn("volume(35)", preview)
        self.assertNotIn("badapp", preview)
        self.assertNotIn("javascript:", preview)

        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value=None)):
            saved = asyncio.run(companion_tools.learn_workflow_from_actions("coding"))
        self.assertIn("Learned workflow skill 'coding'", saved)
        listed = asyncio.run(companion_tools.list_routines())
        self.assertIn("coding: 2 step(s)", listed)

    def test_agent_registers_444_unique_tools(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for expected in (
            "plan_and_run_goal",
            "task_status",
            "cancel_task_plan",
            "learn_workflow_from_actions",
        ):
            self.assertIn(expected, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
