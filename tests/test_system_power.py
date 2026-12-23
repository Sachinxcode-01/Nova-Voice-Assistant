# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Safe mocked unit tests for Tools/system_power_action.py (no real power transitions)."""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import system_power_action as spa
from safety_gate import safety_gate


class TestSystemPowerAction(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_auto = os.environ.get("NOVA_SAFETY_AUTO_APPROVE")
        os.environ["NOVA_SAFETY_AUTO_APPROVE"] = "1"
        safety_gate.set_mode("background")

    def tearDown(self) -> None:
        if self._prev_auto is None:
            os.environ.pop("NOVA_SAFETY_AUTO_APPROVE", None)
        else:
            os.environ["NOVA_SAFETY_AUTO_APPROVE"] = self._prev_auto
        safety_gate.set_mode("background")

    def test_shutdown_restart_hibernate_check_exit_codes(self) -> None:
        with patch.object(spa, "_run_power_cmd", return_value=(0, "")) as run_mock:
            s_ok = asyncio.run(spa.system_power_action("shutdown"))
            self.assertIn("10 सेकंड", s_ok)
            self.assertIn("shutdown", run_mock.call_args[0][0])
            self.assertIn("10", run_mock.call_args[0][0])

            r_ok = asyncio.run(spa.system_power_action("restart"))
            self.assertIn("10 सेकंड", r_ok)

            h_ok = asyncio.run(spa.system_power_action("hibernate"))
            self.assertIn("✅", h_ok)

        # Non-zero exit code must report failure honestly, never ✅
        with patch.object(spa, "_run_power_cmd", return_value=(5, "Access is denied.")):
            s_fail = asyncio.run(spa.system_power_action("shutdown"))
            self.assertIn("❌", s_fail)
            self.assertIn("Access is denied", s_fail)
            h_fail = asyncio.run(spa.system_power_action("hibernate"))
            self.assertIn("❌", h_fail)

    def test_cancel_bypasses_confirmation(self) -> None:
        os.environ.pop("NOVA_SAFETY_AUTO_APPROVE", None)
        safety_gate.set_mode("dry-run")
        with patch.object(spa, "_run_power_cmd", return_value=(0, "")) as run_mock:
            res = asyncio.run(spa.system_power_action("cancel"))
            self.assertIn("✅", res)
            self.assertEqual(run_mock.call_args[0][0], ["shutdown", "/a"])

    def test_sleep_checks_return_value_and_s0_note(self) -> None:
        with patch.object(spa, "_windows_has_s3_sleep", return_value=False), patch(
            "ctypes.windll.powrprof.SetSuspendState", return_value=1
        ):
            res = asyncio.run(spa.system_power_action("sleep"))
            self.assertIn("Modern Standby", res)
            self.assertIn("Hibernate", res)

        with patch.object(spa, "_windows_has_s3_sleep", return_value=True), patch(
            "ctypes.windll.powrprof.SetSuspendState", return_value=0
        ):
            res_fail = asyncio.run(spa.system_power_action("sleep"))
            self.assertIn("❌", res_fail)

    def test_lock_fallback_and_guest_block(self) -> None:
        with patch("ctypes.windll.user32.LockWorkStation", return_value=0), patch.object(
            spa, "_run_power_cmd", return_value=(0, "")
        ) as run_mock:
            res = asyncio.run(spa.system_power_action("lock"))
            self.assertIn("✅", res)
            self.assertEqual(run_mock.call_args[0][0][0], "rundll32.exe")

        with patch.object(spa, "_is_guest_speaker", return_value=(True, "Privacy Shield: guest blocked")):
            blocked = asyncio.run(spa.system_power_action("shutdown"))
            self.assertIn("Privacy Shield", blocked)

    def test_dry_run_blocks_destructive(self) -> None:
        os.environ.pop("NOVA_SAFETY_AUTO_APPROVE", None)
        safety_gate.set_mode("dry-run")
        res = asyncio.run(spa.system_power_action("restart"))
        self.assertIn("dry-run", res.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
