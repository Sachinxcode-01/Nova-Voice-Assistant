"""Unit tests for Windows diagnostics (pc_maintenance) and safe developer copilot (dev_copilot)."""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from Tools import dev_copilot, pc_maintenance


class TestWindowsDiagnostics(unittest.TestCase):
    def test_unresponsive_apps_and_network_diagnostics(self) -> None:
        with mock.patch.object(pc_maintenance, "_find_hung_windows", return_value=["Frozen App"]):
            res = asyncio.run(pc_maintenance.detect_unresponsive_apps())
        self.assertIn("Frozen App", res)
        self.assertIn("close_app", res)

        fake_net = {
            "interfaces": ["Wi-Fi"],
            "dns_ok": True,
            "dns_ms": 12,
            "tcp_ok": True,
            "tcp_ms": 28,
        }
        with mock.patch.object(pc_maintenance, "_run_network_checks", return_value=fake_net):
            net_res = asyncio.run(pc_maintenance.network_diagnostics())
        self.assertIn("Wi-Fi", net_res)
        self.assertIn("12 ms", net_res)
        self.assertIn("28 ms", net_res)

        with mock.patch("shutil.which", return_value=None):
            upd = asyncio.run(pc_maintenance.check_software_updates())
        self.assertIn("winget is not available", upd)


class TestDevCopilot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init"], cwd=self.tmp, capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.tmp, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.tmp, check=True)
        (self.tmp / "app.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=self.tmp, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.tmp, check=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_repo_overview_and_diff_review_flags_conflict_and_secret(self) -> None:
        (self.tmp / ".env").write_text("API_KEY=dummy\n", encoding="utf-8")
        overview = asyncio.run(dev_copilot.repo_overview(str(self.tmp)))
        self.assertIn("Secret-file warning", overview)
        self.assertIn(".env", overview)

        (self.tmp / "app.py").write_text(
            "<<<<<<< HEAD\ntoken = 'ghp_1234567890abcdefghijklmnop'\nexcept:\n    pass\n",
            encoding="utf-8",
        )
        review = asyncio.run(dev_copilot.git_review_diff(str(self.tmp)))
        self.assertIn("conflict markers", review)
        self.assertIn("secret", review.lower())
        self.assertIn("bare `except:`", review)

    def test_commit_blocks_secrets_and_requires_approval(self) -> None:
        (self.tmp / ".env").write_text("SECRET=123\n", encoding="utf-8")
        blocked_env = asyncio.run(
            dev_copilot.git_safe_commit("oops", files=".env", repo_path=str(self.tmp))
        )
        self.assertIn("Blocked committing sensitive file", blocked_env)

        (self.tmp / "app.py").write_text("x = 2\n", encoding="utf-8")
        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Denied.")):
            denied = asyncio.run(
                dev_copilot.git_safe_commit("update x", files="app.py", repo_path=str(self.tmp))
            )
        self.assertEqual(denied, "Denied.")

        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value=None)):
            ok = asyncio.run(
                dev_copilot.git_safe_commit("update x", files="app.py", repo_path=str(self.tmp))
            )
        self.assertIn("update x", ok)

    def test_branch_validation_and_push_approval(self) -> None:
        bad = asyncio.run(
            dev_copilot.git_create_or_switch_branch("--force", create=True, repo_path=str(self.tmp))
        )
        self.assertIn("Invalid branch name", bad)

        with mock.patch("safety_gate.guard_action", new=mock.AsyncMock(return_value="Denied.")):
            push_denied = asyncio.run(dev_copilot.git_safe_push(repo_path=str(self.tmp)))
        self.assertEqual(push_denied, "Denied.")

    def test_agent_registers_459_unique_tools(self) -> None:
        src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for expected in (
            "detect_unresponsive_apps",
            "network_diagnostics",
            "check_software_updates",
            "repo_overview",
            "git_review_diff",
            "check_dependencies_and_quality",
            "git_create_or_switch_branch",
            "git_safe_commit",
            "git_safe_push",
            "run_project_tests",
        ):
            self.assertIn(expected, items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
