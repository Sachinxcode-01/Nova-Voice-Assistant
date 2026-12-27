"""Tests for DB schema migrations, WAL-safe backups, cloud router telemetry/dedup, and productivity summary."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from Tools import calendar_brief, cloud_router, nova_store


class TestDatabaseMigrationsAndBackup(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        nova_store._INITIALIZED_DBS.clear()

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_version_2_and_backup_recovery(self) -> None:
        with nova_store.connect() as con:
            ver = con.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(ver, nova_store.SCHEMA_VERSION)
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("api_usage", tables)
            con.execute("INSERT INTO memory (fact, ts) VALUES (?, ?)", ("Backup check", time.time()))

        bak = nova_store.backup_database(self.tmp / "backup.db")
        self.assertTrue(bak.is_file())
        with sqlite3.connect(str(bak)) as bcon:
            facts = [r[0] for r in bcon.execute("SELECT fact FROM memory").fetchall()]
        self.assertEqual(facts, ["Backup check"])


class TestCloudRouterEnterpriseFeatures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        nova_store._INITIALIZED_DBS.clear()
        cloud_router.clear_response_cache()
        cloud_router._PROVIDER_METRICS.clear()
        cloud_router._COOLDOWN_UNTIL.clear()
        cloud_router._FAIL_COUNTS.clear()

    def tearDown(self) -> None:
        cloud_router.clear_response_cache()
        cloud_router.close_shared_client()
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_inflight_dedup_analytics_and_complexity_order(self) -> None:
        calls = 0

        def _slow_call(spec, api_key, messages, **kwargs):
            nonlocal calls
            calls += 1
            time.sleep(0.08)
            return "deduped-ok"

        results: list[tuple[str, str]] = []
        with (
            mock.patch.object(
                cloud_router,
                "_ordered_providers",
                return_value=[(cloud_router.PROVIDERS[1], "fake-key")],
            ),
            mock.patch.object(cloud_router, "_call_openai_compat", side_effect=_slow_call),
        ):
            def _worker() -> None:
                results.append(
                    cloud_router.chat_with_failover(
                        [{"role": "user", "content": "same prompt"}],
                        complexity="fast",
                    )
                )

            t1 = threading.Thread(target=_worker)
            t2 = threading.Thread(target=_worker)
            t1.start()
            t2.start()
            t1.join(timeout=5)
            t2.join(timeout=5)

        self.assertEqual(calls, 1)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0][0], "deduped-ok")
        stats = cloud_router.get_usage_analytics()
        self.assertEqual(stats["groq"]["calls"], 1)
        self.assertEqual(stats["groq"]["ok"], 1)
        self.assertFalse(stats["groq"]["circuit_open"])

        # Complexity ordering prefers anthropic for deep and groq for fast when keys are set.
        env = {"GROQ_API_KEY": "g-key", "ANTHROPIC_API_KEY": "a-key", "NOVA_BRAIN_PROVIDER": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(cloud_router._ordered_providers(complexity="fast")[0][0].name, "groq")
            self.assertEqual(cloud_router._ordered_providers(complexity="deep")[0][0].name, "anthropic")


class TestProductivityAndCi(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        nova_store._INITIALIZED_DBS.clear()

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_productivity_summary_uses_real_sqlite_counts(self) -> None:
        nova_store.log_action("voice", "open_app", {"app": "vscode"}, "ok")
        nova_store.log_action("voice", "open_app", {"app": "chrome"}, "ok")
        cloud_router._record_metric("groq", "qwen/qwen3.8-27b", True, 120)
        summary = asyncio.run(calendar_brief.get_productivity_summary("weekly"))
        self.assertIn("Actions executed: 2", summary)
        self.assertIn("1/1 succeeded", summary)
        self.assertIn("open_app (2)", summary)

    def test_ci_workflow_exists_and_tool_count_463(self) -> None:
        ci = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("ruff check", ci)
        self.assertIn(
            "ruff check --select E402,E701,E702,E741,F401,F821,F841,I001,UP006,UP035,UP045,FURB167,RUF010,RUF046,PLW1510,SIM102",
            ci,
        )
        self.assertIn("py_compile", ci)

        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("get_productivity_summary", items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), 463)

    def test_temp_memory_enforcement_and_task_recovery_and_strict_backend_auth(self) -> None:
        from Tools import episodic_memory, memory_bank, multi_task, shared_memory

        # Temporary memory mode blocks episodic_memory & shared_memory persistence too.
        memory_bank._TEMPORARY_MODE = True
        try:
            ep = episodic_memory.EpisodicMemory()
            self.assertEqual(ep.log_episode("secret topic", "should not persist"), 0)
            self.assertFalse(ep.resolve_episode("secret"))

            sm = shared_memory.SharedMemoryManager(persist=True)
            with mock.patch.object(shared_memory, "kv_set") as m_set:
                sm.record_episode("working on secret feature")
                m_set.assert_not_called()
        finally:
            memory_bank._TEMPORARY_MODE = False

        # recover_interrupted_plans marks stale 'running' plans/tasks as failed-recoverable.
        multi_task._persist_plan(
            "plan_crash",
            "interrupted demo",
            [{"id": "t1", "tool_name": "noop", "params": {}, "depends_on": [], "max_retries": 0, "rollback_tool": "", "rollback_params": {}}],
            rollback_on_failure=False,
        )
        multi_task._update_plan_status("plan_crash", "running")
        multi_task._update_task_row("plan_crash", "t1", status="running")
        recovered = multi_task.recover_interrupted_plans()
        self.assertEqual(recovered, 1)
        st = asyncio.run(multi_task.task_status("plan_crash"))
        self.assertIn("[failed]", st)
        self.assertIn("Interrupted by restart", st)

        # nova_backend fails closed with 503 when NOVA_REQUIRE_AUTH=1 and PIN is unset.
        from fastapi import HTTPException
        from nova_backend import main as backend_main

        dummy_req = mock.Mock()
        dummy_req.headers = {}
        with mock.patch.dict(os.environ, {"NOVA_REQUIRE_AUTH": "1", "NOVA_ACCESS_PIN": ""}, clear=False):
            with self.assertRaises(HTTPException) as ctx:
                backend_main._require_access(dummy_req)
            self.assertEqual(ctx.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main(verbosity=2)
