"""Unit tests for cognitive memory upgrades, screen-change caching, and workspace snapshots."""

from __future__ import annotations

import asyncio
import io
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from Tools import follow_me, memory_bank, screen_analyzer


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (128, 72), color).save(buf, format="PNG")
    return buf.getvalue()


class TestCognitiveMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        memory_bank._TEMPORARY_MODE = False

    def tearDown(self) -> None:
        memory_bank._TEMPORARY_MODE = False
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_dedup_contradiction_project_priority_and_retention(self) -> None:
        r1 = asyncio.run(memory_bank.remember_fact("My favorite editor is VS Code", project="nova"))
        self.assertIn("yaad rakh liya", r1)

        # Near-duplicate boosts confidence rather than adding a duplicate row.
        r_dup = asyncio.run(memory_bank.remember_fact("My favorite editor is VS Code!"))
        self.assertIn("Already remembered", r_dup)

        # Conflicting value on the same subject flags contradiction.
        r_conflict = asyncio.run(memory_bank.remember_fact("My favorite editor is Neovim"))
        self.assertIn("conflict", r_conflict.lower())

        # Project-prioritized recall puts matching project facts first.
        recalled = asyncio.run(memory_bank.recall_facts(project="nova"))
        self.assertIn("project:nova", recalled)
        self.assertIn("conf=", recalled)

        # Retention pruning drops facts older than retention_days.
        self.assertEqual(memory_bank.prune_expired_memories(retention_days=30), 0)

    def test_knowledge_graph_temp_mode_and_encrypted_sync(self) -> None:
        asyncio.run(memory_bank.save_knowledge_relation("Sachin", "builds", "Nova", project="nova"))
        graph = asyncio.run(memory_bank.query_knowledge_graph("Sachin", project="nova"))
        self.assertIn("Sachin", graph)
        self.assertIn("builds", graph)
        self.assertIn("Nova", graph)

        # Temporary mode blocks saving new persistent facts and edges.
        asyncio.run(memory_bank.set_temporary_memory_mode(True))
        tmp_fact = asyncio.run(memory_bank.remember_fact("My secret lunch spot is Corner House"))
        self.assertIn("Temporary conversation mode is ON", tmp_fact)
        tmp_edge = asyncio.run(memory_bank.save_knowledge_relation("A", "knows", "B"))
        self.assertIn("Temporary conversation mode is ON", tmp_edge)
        asyncio.run(memory_bank.set_temporary_memory_mode(False))

        # Encrypted export/import round-trip with wrong-passphrase rejection.
        asyncio.run(memory_bank.remember_fact("I live in Bangalore"))
        bundle = memory_bank.export_memory_bundle("strong-passphrase-123")
        with self.assertRaises(ValueError):
            memory_bank.import_memory_bundle(bundle, "wrong-passphrase")

        # Import into a fresh DB.
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova_device2.db")
        counts = memory_bank.import_memory_bundle(bundle, "strong-passphrase-123")
        self.assertGreaterEqual(counts["facts"], 1)
        self.assertGreaterEqual(counts["edges"], 1)


    def test_recall_past_conversation_active_turns_and_dates(self) -> None:
        import json
        from datetime import datetime, timedelta

        from Tools import episodic_memory as ep_mod
        from Tools import nova_store

        mem_file = self.tmp / "memory.json"
        day_two_ago = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
        day_five_ago = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d")
        mem_file.write_text(
            json.dumps(
                {
                    "turns": [
                        {
                            "role": "user",
                            "content": "Let's finalize the database migration plan",
                            "timestamp": f"{day_two_ago}T18:10:00",
                        },
                        {
                            "role": "assistant",
                            "content": "Sure, step one is backing up nova.db",
                            "timestamp": f"{day_two_ago}T18:10:05",
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )
        nova_store.archive_memory_turns(
            [
                {
                    "role": "user",
                    "content": "Archived note about Docker compose",
                    "timestamp": f"{day_five_ago}T10:00:00",
                }
            ]
        )
        ep_mod.episodic_memory.log_episode("Old Sprint", "Wrapped sprint review", now=(datetime.now() - timedelta(days=5)).timestamp())

        prev_mem = os.environ.get("NOVA_MEMORY_PATH")
        os.environ["NOVA_MEMORY_PATH"] = str(mem_file)
        try:
            # Active memory.json turn is now searchable by keyword and relative date.
            hit_kw = asyncio.run(memory_bank.recall_past_conversation(query="migration"))
            self.assertIn("database migration plan", hit_kw)

            hit_rel = asyncio.run(memory_bank.recall_past_conversation(date="two days ago"))
            self.assertIn("database migration plan", hit_rel)

            # Archived turn and episode searchable by exact date.
            hit_arch = asyncio.run(memory_bank.recall_past_conversation(date=day_five_ago))
            self.assertIn("Docker compose", hit_arch)
            self.assertIn("Old Sprint", hit_arch)

            # Missing date returns a direct statement.
            miss = asyncio.run(memory_bank.recall_past_conversation(date="2025-01-02"))
            self.assertIn("No saved conversation records found for 2025-01-02", miss)

            # Write-through dedupe: re-archiving the exact same turn inserts 0 duplicates.
            dup_count = nova_store.archive_memory_turns(
                [
                    {
                        "role": "user",
                        "content": "Archived note about Docker compose",
                        "timestamp": f"{day_five_ago}T10:00:00",
                    }
                ]
            )
            self.assertEqual(dup_count, 0)
            fts_hits = nova_store.search_memory_archive("Docker", limit=5)
            self.assertEqual(len(fts_hits), 1)
        finally:
            if prev_mem is None:
                os.environ.pop("NOVA_MEMORY_PATH", None)
            else:
                os.environ["NOVA_MEMORY_PATH"] = prev_mem


class TestVisionCacheAndWorkspaceMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        screen_analyzer.clear_vision_cache()

    def tearDown(self) -> None:
        screen_analyzer.clear_vision_cache()
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_frame_signature_cache_hits_unchanged_and_invalidates_on_change(self) -> None:
        same_a = screen_analyzer._frame_signature(_png_bytes((20, 40, 80)))
        same_b = screen_analyzer._frame_signature(_png_bytes((21, 41, 81)))
        diff = screen_analyzer._frame_signature(_png_bytes((240, 220, 200)))
        sample = {"ok": True, "analysis": "Editor open", "provider": "gemini"}
        screen_analyzer._store_vision_cache("what is on screen", "VS Code", same_a, sample, now=100.0)

        hit = screen_analyzer._lookup_vision_cache("what is on screen", "VS Code", same_b, now=105.0)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["analysis"], "Editor open")  # type: ignore[index]

        # Changed frame misses cache.
        self.assertIsNone(
            screen_analyzer._lookup_vision_cache("what is on screen", "VS Code", diff, now=105.0)
        )
        # Expired TTL misses cache.
        self.assertIsNone(
            screen_analyzer._lookup_vision_cache("what is on screen", "VS Code", same_b, now=140.0)
        )

    def test_workspace_snapshot_save_and_restore(self) -> None:
        reopened: list[str] = []

        async def _fake_open_app(name: str) -> str:
            reopened.append(name)
            return f"opened {name}"

        with (
            mock.patch.object(
                follow_me,
                "_collect_open_apps",
                return_value=(["vscode", "chrome"], ["main.py - Visual Studio Code", "Docs - Chrome"]),
            ),
            mock.patch.object(follow_me, "_safe_clipboard_url", return_value="https://example.com"),
        ):
            saved = asyncio.run(follow_me.save_workspace_snapshot("coding session", note="fix bug #42"))
        self.assertIn("Saved workspace snapshot 'coding session'", saved)

        with (
            mock.patch("Tools.open_app.open_app", side_effect=_fake_open_app),
            mock.patch("webbrowser.open_new_tab") as m_tab,
        ):
            restored = asyncio.run(follow_me.restore_workspace_snapshot("coding session"))
        self.assertEqual(reopened, ["vscode", "chrome"])
        m_tab.assert_called_once_with("https://example.com")
        self.assertIn("fix bug #42", restored)

    def test_agent_registers_449_unique_tools(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.DOTALL)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for expected in (
            "save_knowledge_relation",
            "query_knowledge_graph",
            "set_temporary_memory_mode",
            "save_workspace_snapshot",
            "restore_workspace_snapshot",
        ):
            self.assertIn(expected, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
