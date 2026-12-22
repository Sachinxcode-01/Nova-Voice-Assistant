# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Developer Mode direct app launcher and instant routing."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import instant_router
from Tools import developer_mode
from Tools.voice_enhancer import enhance
from prompts import build_agent_instruction


class TestDeveloperMode(unittest.TestCase):
    def test_command_matching_multilingual_and_negatives(self) -> None:
        positives = [
            "turn on developer mode",
            "Turn on the developer mode please",
            "enable dev mode",
            "start developer mode",
            "activate developer mode",
            "switch to developer mode",
            "developer mode on karo",
            "developer mode chalu karo",
            "developer mode",
            "डेवलपर मोड चालू करो",
            "ಡೆವಲಪರ್ ಮೋಡ್ ಆನ್ ಮಾಡಿ",
        ]
        for phrase in positives:
            self.assertTrue(
                developer_mode.is_developer_mode_command(phrase),
                f"Expected match for: {phrase}",
            )

        negatives = [
            "turn off developer mode",
            "what is developer mode",
            "how to enable developer mode in windows",
            "open chrome",
            "turn on night mode",
        ]
        for phrase in negatives:
            self.assertFalse(
                developer_mode.is_developer_mode_command(phrase),
                f"Unexpected match for: {phrase}",
            )

    def test_voice_enhancer_and_instant_router(self) -> None:
        for phrase in ("turn on developer mode", "Hey Nova, turn on developer mode please"):
            enhanced = enhance(phrase)
            act = instant_router.match(enhanced)
            self.assertIsNotNone(act, f"No instant action for {phrase} -> {enhanced}")
            assert act is not None
            self.assertEqual(act.kind, "developer_mode")

    def test_dry_run_launches_nothing_and_lists_all_apps(self) -> None:
        with mock.patch.object(developer_mode, "get_mode", return_value="dry-run"), mock.patch.object(
            developer_mode, "is_aborted", return_value=False
        ), mock.patch.object(developer_mode, "_spawn_target") as m_spawn:
            res = developer_mode.launch_developer_mode()
        m_spawn.assert_not_called()
        self.assertEqual(
            res["dry_run"],
            ["Antigravity", "ByTune", "Google Chrome", "VS Code", "WhatsApp", "ChatGPT", "Claude AI"],
        )
        summary = developer_mode.format_developer_mode_summary(res)
        self.assertIn("Dry-run", summary)
        for name in res["dry_run"]:
            self.assertIn(name, summary)

    def test_abort_active_launches_nothing(self) -> None:
        with mock.patch.object(developer_mode, "is_aborted", return_value=True), mock.patch.object(
            developer_mode, "_spawn_target"
        ) as m_spawn:
            res = developer_mode.launch_developer_mode()
        m_spawn.assert_not_called()
        self.assertEqual(res["launched"], [])

    def test_skips_already_running_exact_process_names(self) -> None:
        fake_running = {
            "antigravity ide.exe",
            "chrome-native-host.exe",  # must NOT match chrome.exe
            "code-review-graph.exe",   # must NOT match code.exe
            "whatsapp.root.exe",
        }
        with mock.patch.object(developer_mode, "get_mode", return_value="background"), mock.patch.object(
            developer_mode, "is_aborted", return_value=False
        ), mock.patch.object(
            developer_mode, "_running_process_names", return_value=fake_running
        ), mock.patch.object(
            developer_mode, "_resolve_launch_target", return_value=("app_id", "fake.id")
        ), mock.patch.object(developer_mode, "_spawn_target") as m_spawn:
            res = developer_mode.launch_developer_mode()
        self.assertEqual(res["already_running"], ["Antigravity", "WhatsApp"])
        self.assertEqual(
            res["launched"],
            ["ByTune", "Google Chrome", "VS Code", "ChatGPT", "Claude AI"],
        )
        self.assertEqual(m_spawn.call_count, 5)

    def test_execute_instant_calls_tool(self) -> None:
        with mock.patch.object(
            developer_mode, "turn_on_developer_mode", new=mock.AsyncMock(return_value="Developer Mode on.")
        ) as m_tool:
            handled, reply = asyncio.run(instant_router.execute_instant("turn on developer mode"))
        self.assertTrue(handled)
        self.assertEqual(reply, "Developer Mode on.")
        m_tool.assert_awaited_once()

    def test_all_seven_apps_have_launch_target(self) -> None:
        self.assertEqual(len(developer_mode.DEVELOPER_MODE_APPS), 7)
        for app in developer_mode.DEVELOPER_MODE_APPS:
            kind, target = developer_mode._resolve_launch_target(app)
            self.assertIn(kind, ("exe", "app_id"), f"No target for {app.name}")
            self.assertTrue(target, f"Empty target for {app.name}")
            if kind == "exe" and os.name == "nt":
                assert target is not None
                self.assertTrue(os.path.isfile(target), f"Missing exe for {app.name}: {target}")

    def test_agent_and_prompt_wire_developer_mode(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        instr = build_agent_instruction("")
        self.assertIn("turn_on_developer_mode", agent_src)
        self.assertIn("turn_on_developer_mode", instr)
        self.assertIn("turn on developer mode", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
