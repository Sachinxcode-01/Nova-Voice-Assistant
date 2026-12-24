# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for ProactiveObserver, EpisodicMemory, and prompt repair rules."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.episodic_memory import (
    EpisodicMemory,
    episodic_memory,
    mark_story_resolved,
    remember_story_thread,
)
from Tools.proactive_observer import (
    ProactiveObserver,
    proactive_nudge_status,
    set_active_observer,
    set_proactive_nudges,
)
from prompts import build_agent_instruction


class _FakeSession:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.event = threading.Event()

    async def generate_reply(self, instructions: str = "") -> None:
        self.calls.append(instructions)
        self.event.set()


class TestProactiveObserver(unittest.TestCase):
    def setUp(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._loop_thread.start()

    def tearDown(self) -> None:
        set_active_observer(None)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop_thread.join(timeout=2.0)
        self._loop.close()

    def test_startup_grace_and_dwell_trigger_cross_thread(self) -> None:
        clock = {"t": 1000.0}
        sess = _FakeSession()
        state = {
            "title": "agent.py - Visual Studio Code",
            "night": False,
            "busy": False,
            "idle": 5.0,
        }
        obs = ProactiveObserver(
            session=sess,
            loop=self._loop,
            get_active_window_fn=lambda: state["title"],
            is_night_mode_fn=lambda: state["night"],
            is_busy_fn=lambda: state["busy"],
            get_idle_seconds_fn=lambda: state["idle"],
            time_fn=lambda: clock["t"],
        )
        # First tick sets _last_title and _same_window_since
        self.assertIsNone(obs.evaluate_once(now=1000.0))
        # At +599s (within 10-min startup grace) -> no nudge
        self.assertIsNone(obs.evaluate_once(now=1599.0))
        # Busy -> skipped
        state["busy"] = True
        self.assertIsNone(obs.evaluate_once(now=1725.0))
        state["busy"] = False
        # Night mode -> skipped
        state["night"] = True
        self.assertIsNone(obs.evaluate_once(now=1725.0))
        state["night"] = False
        # AFK > 180s -> skipped
        state["idle"] = 200.0
        self.assertIsNone(obs.evaluate_once(now=1725.0))
        state["idle"] = 5.0
        # Disabled -> skipped
        obs.set_enabled(False)
        self.assertIsNone(obs.evaluate_once(now=1725.0))
        obs.set_enabled(True)

        # At +725s (12+ min dwell on VS Code, past 10-min startup grace) -> fires!
        kind = obs.evaluate_once(now=1725.0)
        self.assertEqual(kind, "dwell")
        self.assertTrue(sess.event.wait(timeout=2.0))
        self.assertIn("PROACTIVE SYSTEM EVENT", sess.calls[0])
        self.assertIn("12 minutes", sess.calls[0])
        self.assertIn("under 12 words", sess.calls[0])

        # Cooldown (30 min = 1800s) blocks another nudge
        self.assertIsNone(obs.evaluate_once(now=2000.0))

    def test_marathon_trigger_and_idle_reset(self) -> None:
        sess = _FakeSession()
        state = {"title": "Chrome - Docs", "idle": 10.0}
        obs = ProactiveObserver(
            session=sess,
            loop=self._loop,
            get_active_window_fn=lambda: state["title"],
            is_night_mode_fn=lambda: False,
            is_busy_fn=lambda: False,
            get_idle_seconds_fn=lambda: state["idle"],
            time_fn=lambda: 1000.0,
        )
        # Idle > 10 min resets marathon timer
        state["idle"] = 700.0
        self.assertIsNone(obs.evaluate_once(now=5000.0))
        state["idle"] = 10.0
        # Not yet 90 min from 5000.0
        self.assertIsNone(obs.evaluate_once(now=9000.0))
        # At 5000 + 5400 = 10400 -> marathon fires!
        self.assertEqual(obs.evaluate_once(now=10400.0), "marathon")
        self.assertTrue(sess.event.wait(timeout=2.0))
        self.assertIn("90 minutes", sess.calls[0])

    def test_voice_control_tools(self) -> None:
        sess = _FakeSession()
        obs = ProactiveObserver(
            session=sess,
            loop=self._loop,
            get_active_window_fn=lambda: "Notepad",
            is_night_mode_fn=lambda: False,
            is_busy_fn=lambda: False,
        )
        set_active_observer(obs)
        res_off = asyncio.run(set_proactive_nudges(False))
        self.assertIn("paused", res_off.lower())
        self.assertFalse(obs.enabled)
        res_status = asyncio.run(proactive_nudge_status())
        self.assertIn("paused", res_status.lower())
        res_on = asyncio.run(set_proactive_nudges(True))
        self.assertIn("enabled", res_on.lower())
        self.assertTrue(obs.enabled)

    def test_shared_cooldown_sync_between_observer_and_presence(self) -> None:
        from Tools.proactive_presence import proactive_presence

        clock = {"t": 10_000.0}
        sent: list[str] = []

        async def fake_speak(_sess, msg: str) -> None:
            sent.append(msg)

        loop = asyncio.new_event_loop()
        try:
            obs = ProactiveObserver(
                session=object(),
                loop=loop,
                get_active_window_fn=lambda: "Visual Studio Code",
                is_night_mode_fn=lambda: False,
                is_busy_fn=lambda: False,
                get_idle_seconds_fn=lambda: 0.0,
                speak_fn=fake_speak,
                startup_grace_s=0.0,
                nudge_cooldown_s=1800.0,
                dwell_trigger_s=60.0,
                time_fn=lambda: clock["t"],
            )
            # External nudge from proactive_presence suppresses observer immediately.
            obs.record_nudge_time(clock["t"])
            clock["t"] += 120.0
            self.assertIsNone(obs.evaluate_once(now=clock["t"]))

            # After cooldown expires, observer fires and advances proactive_presence cooldown.
            prev_last = proactive_presence._last_nudge_at
            try:
                proactive_presence._last_nudge_at = 0.0
                clock["t"] += 1800.0
                with (
                    mock.patch.object(obs, "_trigger_nudge", return_value=True),
                    mock.patch("Tools.sound_cues.play_cue"),
                ):
                    self.assertEqual(obs.evaluate_once(now=clock["t"]), "dwell")
                self.assertGreaterEqual(proactive_presence._last_nudge_at, clock["t"])
            finally:
                proactive_presence._last_nudge_at = prev_last
        finally:
            loop.close()


class TestEpisodicMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "ep.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_dedupe_resolve_and_prompt_format(self) -> None:
        mem = EpisodicMemory()
        self.assertEqual(mem.get_recent_context(days=3), "")

        now = time.time()
        id1 = mem.log_episode(
            "LiveKit audio bridge",
            "User was debugging WebRTC audio routing in agent.py.",
            status="open",
            now=now - 3600,
        )
        self.assertGreater(id1, 0)

        # Verify index exists
        with sqlite3.connect(os.environ["NOVA_DB_PATH"]) as con:
            idx = con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_episodic_stories_created_at'"
            ).fetchone()
            self.assertIsNotNone(idx)

        # Similar open topic within 48h updates instead of duplicating
        id2 = mem.log_episode(
            "LiveKit audio bridge",
            "User narrowed WebRTC routing issue down to mic track subscription.",
            status="open",
            now=now,
        )
        self.assertEqual(id1, id2)

        # Secret rejected
        self.assertEqual(
            mem.log_episode("API key", "My key is sk-abcdefghijklmnopqrst", now=now), 0
        )

        ctx = mem.get_recent_context(days=3, limit=5, now=now)
        self.assertIn("[RECENT EPISODIC MEMORY", ctx)
        self.assertIn("[OPEN] LiveKit audio bridge", ctx)
        self.assertIn("mic track subscription", ctx)

        # Prompt builder includes episodic context
        instr = build_agent_instruction("")
        self.assertIn("[RECENT EPISODIC MEMORY", instr)

        # Resolve episode
        self.assertTrue(mem.resolve_episode("LiveKit"))
        ctx_after = mem.get_recent_context(days=3, limit=5, now=now)
        self.assertIn("[RESOLVED] LiveKit audio bridge", ctx_after)

    def test_summarize_session_skips_short_and_saves_valid_json(self) -> None:
        called = {"count": 0}

        def fake_llm(_msgs: list[dict]) -> str:
            called["count"] += 1
            return json.dumps(
                {
                    "topic": "Nova PyInstaller build",
                    "summary": "User fixed missing DLL imports and ran a test build.",
                    "status": "resolved",
                }
            )

        mem = EpisodicMemory(llm_fn=fake_llm)
        short_turns = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hey"},
        ]
        self.assertIsNone(mem.summarize_and_save_session(short_turns))
        self.assertEqual(called["count"], 0)

        turns = [
            {"role": "user", "content": "Help with PyInstaller build"},
            {"role": "assistant", "content": "Sure"},
            {"role": "user", "content": "DLL missing error"},
            {"role": "assistant", "content": "Check hiddenimports"},
            {"role": "user", "content": "Added it"},
            {"role": "user", "content": "Build works now!"},
        ]
        rid = mem.summarize_and_save_session(turns)
        self.assertIsNotNone(rid)
        self.assertEqual(called["count"], 1)
        self.assertIn("Nova PyInstaller build", mem.get_recent_context(days=3))

    def test_voice_tools_and_wiring(self) -> None:
        out_add = asyncio.run(
            remember_story_thread("RAG watcher", "Tuning LanceDB file watcher", "open")
        )
        self.assertIn("Saved story thread", out_add)
        out_res = asyncio.run(mark_story_resolved("RAG watcher"))
        self.assertIn("resolved", out_res.lower())
        _ = episodic_memory

        instr = build_agent_instruction("")
        self.assertIn("[CONVERSATIONAL REPAIR, BARGE-IN & NATURAL SPEECH RULES]", instr)
        self.assertIn("Barge-in recovery", instr)
        self.assertIn("Human speech formatting", instr)
        self.assertIn("[PROACTIVE SYSTEM EVENT]", instr)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        for needle in (
            "human_core.on_session_start(",
            "set_proactive_nudges",
            "proactive_nudge_status",
            "remember_story_thread",
            "mark_story_resolved",
            "episodic_memory.summarize_and_save_session",
        ):
            self.assertIn(needle, agent_src, msg=needle)

        ts_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("episodic_memory.summarize_and_save_session", ts_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
