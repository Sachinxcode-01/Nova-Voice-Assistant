# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Pre-Vision Privacy Shield, Audio Studio, Companion Tools, and Power Tools."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import audio_studio, companion_tools, power_tools, screen_analyzer
from prompts import build_agent_instruction


class TestPrivacyShield(unittest.TestCase):
    def test_detects_banking_password_and_login_windows(self) -> None:
        self.assertIsNotNone(screen_analyzer.is_sensitive_screen("Bitwarden - Chrome"))
        self.assertIsNotNone(screen_analyzer.is_sensitive_screen("HDFC NetBanking - Login"))
        self.assertIsNotNone(screen_analyzer.is_sensitive_screen("Sign in - Google Accounts"))
        self.assertIsNotNone(screen_analyzer.is_sensitive_screen("Paytm Checkout | UPI"))
        self.assertIsNone(screen_analyzer.is_sensitive_screen("agent.py - Visual Studio Code"))
        self.assertIsNone(screen_analyzer.is_sensitive_screen("blogging tips - Chrome"))

    def test_privacy_shield_blocks_cloud_vision_calls(self) -> None:
        analyzer = screen_analyzer.HybridScreenAnalyzer()
        fake_meta = {"active_window": "1Password Vault", "kb": 12, "width": 800, "height": 600}
        with mock.patch.object(
            analyzer.capture, "capture", new=mock.AsyncMock(return_value=(b"\xff\xd8fake", fake_meta))
        ), mock.patch.object(analyzer, "_openrouter_key", return_value="sk-or-test"), mock.patch.dict(
            os.environ, {"GOOGLE_API_KEY": "AIzaTestKey", "SCREEN_VISION_PROVIDER": "gemini"}
        ), mock.patch.object(analyzer, "_infer_openrouter") as m_or, mock.patch.object(
            analyzer, "_infer_gemini"
        ) as m_gem:
            res = asyncio.run(analyzer.analyze_detailed("What is on screen?", show_ui=False))
        m_or.assert_not_called()
        m_gem.assert_not_called()
        self.assertTrue(res["privacy_blocked"])
        self.assertEqual(res["provider"], "privacy_shield")
        self.assertIn("Privacy Shield", res["analysis"])


class TestAudioStudioCompanionAndPowerTools(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_sc = audio_studio._SOUNDSCAPE_DIR
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        audio_studio._SOUNDSCAPE_DIR = self.tmp / "soundscapes"

    def tearDown(self) -> None:
        audio_studio._SOUNDSCAPE_DIR = self.prev_sc
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_soundscape_generates_valid_wav(self) -> None:
        wav_path = audio_studio._generate_soundscape_wav("lofi", duration_s=1, sample_rate=8000)
        self.assertTrue(wav_path.is_file())
        with wave.open(str(wav_path), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getframerate(), 8000)
            self.assertEqual(wf.getnframes(), 8000)

    def test_meeting_summary_extracts_and_saves_reminders(self) -> None:
        transcript = (
            "We reviewed the Q4 release checklist today. "
            "Action item: Rahul will send the updated API docs tomorrow. "
            "We need to schedule the deployment dry run."
        )
        res = asyncio.run(audio_studio.summarize_meeting(transcript, save_actions=True))
        self.assertIn("Action Items", res)
        self.assertIn("Saved 2 action item", res)

    def test_song_queue_and_playback_control(self) -> None:
        msg = asyncio.run(audio_studio.queue_song("Kesariya", karaoke=True))
        self.assertIn("position", msg)
        nxt = audio_studio._player.pop_next()
        self.assertIsNotNone(nxt)
        assert nxt is not None
        self.assertTrue(nxt["karaoke"])

    def test_checkin_late_night_and_long_streak(self) -> None:
        late = companion_tools._evaluate_checkin(session_minutes=120, hour=2)
        self.assertTrue(late["should_check_in"])
        self.assertEqual(late["reason"], "late_night_and_long_streak")
        ok = companion_tools._evaluate_checkin(session_minutes=20, hour=14)
        self.assertFalse(ok["should_check_in"])

    def test_routine_save_list_run_dry_run_delete(self) -> None:
        from safety_gate import get_mode, set_mode

        steps = json.dumps([{"action": "open_app", "value": "notepad"}])
        self.assertIn("Saved routine", asyncio.run(companion_tools.save_routine("coding", steps)))
        self.assertIn("coding", asyncio.run(companion_tools.list_routines()))
        prev_mode = get_mode()
        try:
            set_mode("dry-run")
            run_out = asyncio.run(companion_tools.run_routine("coding"))
            self.assertIn("Dry-run", run_out)
        finally:
            set_mode(prev_mode)
        self.assertIn("Deleted", asyncio.run(companion_tools.delete_routine("coding")))

    def test_clipboard_history_skips_secrets_and_searches(self) -> None:
        self.assertFalse(power_tools.save_clipboard_entry("my password: superSecret99!"))
        self.assertFalse(power_tools.save_clipboard_entry("Your OTP is 739104"))
        self.assertTrue(power_tools.save_clipboard_entry("https://github.com/example/nova-docs"))
        found = asyncio.run(power_tools.search_clipboard_history("nova-docs"))
        self.assertIn("nova-docs", found)
        self.assertNotIn("superSecret99", found)

    def test_error_watcher_extracts_python_traceback(self) -> None:
        ocr = "PS C:\\proj> python app.py\nTraceback (most recent call last):\n  File app.py, line 12\nModuleNotFoundError: No module named 'foo'"
        snippet = power_tools._extract_error_snippet(ocr)
        self.assertIsNotNone(snippet)
        assert snippet is not None
        self.assertIn("Traceback", snippet)

    def test_agent_and_prompt_wire_all_new_tools(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        instr = build_agent_instruction("")
        for name in (
            "play_generated_song",
            "sing_custom_song",
            "toggle_soundscape",
            "translate_text_or_audio",
            "summarize_meeting",
            "narrate_story_or_pdf",
            "check_in_status",
            "save_routine",
            "start_coach_session",
            "search_clipboard_history",
            "start_error_watcher",
            "start_telegram_bridge",
        ):
            self.assertIn(name, agent_src, f"Missing {name} in agent.py")
            self.assertIn(name, instr, f"Missing {name} in prompts.py")
        self.assertIn("Pre-Vision Privacy Shield", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
