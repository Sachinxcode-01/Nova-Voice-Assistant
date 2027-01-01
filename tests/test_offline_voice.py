"""Unit tests for Tools/offline_voice.py (offline fallback, instant routing, Ollama, recovery)."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import offline_voice as ov


class TestOfflineVoiceHelpers(unittest.TestCase):
    def test_error_classifier(self) -> None:
        self.assertTrue(ov.is_offline_fallback_error("HTTP 429 Too Many Requests"))
        self.assertTrue(ov.is_offline_fallback_error("RESOURCE_EXHAUSTED quota"))
        self.assertTrue(ov.is_offline_fallback_error("API_KEY_INVALID"))
        self.assertTrue(ov.is_offline_fallback_error("getaddrinfo failed"))
        self.assertTrue(ov.is_offline_fallback_error("Connection refused"))
        self.assertFalse(ov.is_offline_fallback_error("ValueError: bad argument"))
        self.assertFalse(ov.is_offline_fallback_error(""))

    def test_pick_ollama_model_prefers_installed_env_then_first(self) -> None:
        prev = os.environ.get("OLLAMA_MODEL")
        try:
            os.environ["OLLAMA_MODEL"] = "missing:latest"
            self.assertEqual(ov.pick_ollama_model(["llama3.2:3b", "qwen3.5:2b"]), "llama3.2:3b")
            os.environ["OLLAMA_MODEL"] = "qwen3.5:2b"
            self.assertEqual(ov.pick_ollama_model(["llama3.2:3b", "qwen3.5:2b"]), "qwen3.5:2b")
            self.assertEqual(ov.pick_ollama_model([]), "qwen3.5:2b")
        finally:
            if prev is None:
                os.environ.pop("OLLAMA_MODEL", None)
            else:
                os.environ["OLLAMA_MODEL"] = prev

    def test_list_ollama_models_handles_offline(self) -> None:
        fake_resp = MagicMock()
        fake_resp.json.return_value = {"models": [{"name": "qwen3.5:2b"}, {"name": "phi3:mini"}]}
        fake_resp.raise_for_status.return_value = None
        with patch.object(ov.httpx, "get", return_value=fake_resp):
            self.assertEqual(ov.list_ollama_models(), ["qwen3.5:2b", "phi3:mini"])
            self.assertTrue(ov.is_ollama_available())

        with patch.object(ov.httpx, "get", side_effect=OSError("refused")):
            self.assertEqual(ov.list_ollama_models(), [])
            self.assertFalse(ov.is_ollama_available())


class TestOfflineVoiceEngine(unittest.TestCase):
    def test_instant_command_bypasses_ollama(self) -> None:
        engine = ov.OfflineVoiceEngine()
        events: list[dict] = []

        async def _emit(ev: dict) -> None:
            events.append(ev)

        with (
            patch.object(ov.instant_router, "execute_instant", new=AsyncMock(return_value=(True, "Scrolled down."))),
            patch.object(ov, "_call_ollama") as mock_ollama,
        ):
            res = asyncio.run(engine.process_utterance("scroll down", speak=False, emit=_emit))

        self.assertEqual(res["source"], "instant")
        self.assertEqual(res["text"], "Scrolled down.")
        mock_ollama.assert_not_called()
        self.assertTrue(any(e.get("type") == "transcript" for e in events))

    def test_ollama_reply_sanitized_and_stored_in_history(self) -> None:
        engine = ov.OfflineVoiceEngine()
        with (
            patch.object(ov.instant_router, "execute_instant", new=AsyncMock(return_value=(False, ""))),
            patch.object(ov, "list_ollama_models", return_value=["qwen3.5:2b"]),
            patch.object(ov, "_call_ollama", return_value="(laughs) Greeting: Hello there!"),
        ):
            res = asyncio.run(engine.process_utterance("hi", speak=False))

        self.assertEqual(res["source"], "ollama")
        self.assertEqual(res["model"], "ollama/qwen3.5:2b")
        self.assertEqual(res["text"], "Hello there!")
        self.assertEqual(len(engine._history), 2)

    def test_graceful_fallback_when_ollama_down(self) -> None:
        engine = ov.OfflineVoiceEngine()
        with (
            patch.object(ov.instant_router, "execute_instant", new=AsyncMock(return_value=(False, ""))),
            patch.object(ov, "list_ollama_models", return_value=[]),
            patch.object(ov, "_call_ollama", side_effect=OSError("connection refused")) as mock_ollama,
        ):
            res = asyncio.run(engine.process_utterance("explain gravity", speak=False))

        self.assertEqual(res["source"], "fallback")
        self.assertIn("simple commands", res["text"].lower())
        mock_ollama.assert_not_called()

    def test_run_loop_emits_runtime_and_recovers_on_cloud_probe(self) -> None:
        engine = ov.OfflineVoiceEngine()
        events: list[dict] = []
        stop_ev = asyncio.Event()

        async def _emit(ev: dict) -> None:
            events.append(ev)

        engine.enqueue_text("time kya hai")
        with (
            patch.object(ov, "list_ollama_models", return_value=["qwen3.5:2b"]),
            patch.object(ov.instant_router, "execute_instant", new=AsyncMock(return_value=(True, "3:00 PM"))),
            patch.object(engine, "speak_async"),
        ):
            outcome = asyncio.run(
                engine.run_loop(
                    emit=_emit,
                    stop_event=stop_ev,
                    reason="HTTP 429",
                    enable_mic=False,
                    probe_cloud_cb=lambda: True,
                    probe_interval_s=0.0,
                )
            )

        self.assertEqual(outcome, "recovered")
        runtime_events = [e for e in events if e.get("type") == "agent_runtime"]
        self.assertEqual(len(runtime_events), 1)
        self.assertTrue(runtime_events[0]["offlineFallback"])
        self.assertEqual(runtime_events[0]["voice"], "SAPI5-Offline")


if __name__ == "__main__":
    unittest.main(verbosity=2)
