# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for intelligent Night Mode (22:00–00:00), overrides, and restoration."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.night_mode import (
    NightModeManager,
    is_scheduled_window,
    parse_night_mode_command,
)
from prompts import build_agent_instruction, build_text_chat_instruction


class TestNightModeScheduleAndCommands(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_start = os.environ.get("NOVA_NIGHT_START")
        self._prev_end = os.environ.get("NOVA_NIGHT_END")
        self._prev_enabled = os.environ.get("NOVA_NIGHT_MODE_ENABLED")
        os.environ.pop("NOVA_NIGHT_START", None)
        os.environ.pop("NOVA_NIGHT_END", None)
        os.environ.pop("NOVA_NIGHT_MODE_ENABLED", None)

    def tearDown(self) -> None:
        for k, v in (
            ("NOVA_NIGHT_START", self._prev_start),
            ("NOVA_NIGHT_END", self._prev_end),
            ("NOVA_NIGHT_MODE_ENABLED", self._prev_enabled),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_default_schedule_10pm_to_12am(self) -> None:
        self.assertFalse(is_scheduled_window(datetime(2026, 12, 22, 21, 59)))
        self.assertTrue(is_scheduled_window(datetime(2026, 12, 22, 22, 0)))
        self.assertTrue(is_scheduled_window(datetime(2026, 12, 22, 23, 30)))
        self.assertTrue(is_scheduled_window(datetime(2026, 12, 22, 23, 59)))
        self.assertFalse(is_scheduled_window(datetime(2026, 12, 23, 0, 0)))
        self.assertFalse(is_scheduled_window(datetime(2026, 12, 23, 1, 30)))
        self.assertFalse(is_scheduled_window(datetime(2026, 12, 22, 12, 0)))

    def test_custom_wraparound_window(self) -> None:
        self.assertTrue(is_scheduled_window(datetime(2026, 12, 22, 23, 0), start_min=22 * 60, end_min=6 * 60))
        self.assertTrue(is_scheduled_window(datetime(2026, 12, 23, 5, 59), start_min=22 * 60, end_min=6 * 60))
        self.assertFalse(is_scheduled_window(datetime(2026, 12, 23, 6, 0), start_min=22 * 60, end_min=6 * 60))

    def test_voice_override_commands_multilingual(self) -> None:
        self.assertEqual(parse_night_mode_command("Turn on night mode"), "on")
        self.assertEqual(parse_night_mode_command("Enable sleep mode"), "on")
        self.assertEqual(parse_night_mode_command("Night mode chalu karo"), "on")
        self.assertEqual(parse_night_mode_command("रात्रि मोड चालू करो"), "on")
        self.assertEqual(parse_night_mode_command("ನೈಟ್ ಮೋಡ್ ಆನ್ ಮಾಡಿ"), "on")

        self.assertEqual(parse_night_mode_command("Turn off night mode"), "off")
        self.assertEqual(parse_night_mode_command("Switch to normal mode"), "off")
        self.assertEqual(parse_night_mode_command("Night mode band karo"), "off")
        self.assertEqual(parse_night_mode_command("नाइट मोड बंद करो"), "off")
        self.assertEqual(parse_night_mode_command("ನೈಟ್ ಮೋಡ್ ಆಫ್ ಮಾಡಿ"), "off")

        self.assertEqual(parse_night_mode_command("Night mode auto"), "auto")
        self.assertEqual(parse_night_mode_command("Reset night mode"), "auto")
        self.assertEqual(parse_night_mode_command("Is night mode on?"), "status")
        self.assertEqual(parse_night_mode_command("Night mode status"), "status")
        self.assertIsNone(parse_night_mode_command("Open Chrome please"))


class TestNightModeManager(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_vol = os.environ.get("NOVA_NIGHT_VOLUME")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "night.db")
        os.environ.pop("NOVA_NIGHT_VOLUME", None)

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_vol is None:
            os.environ.pop("NOVA_NIGHT_VOLUME", None)
        else:
            os.environ["NOVA_NIGHT_VOLUME"] = self.prev_vol
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_auto_enter_and_seamless_restore_with_volume(self) -> None:
        os.environ["NOVA_NIGHT_VOLUME"] = "25"
        vol_state = {"level": 70}
        mgr = NightModeManager(
            persist=True,
            volume_getter=lambda: vol_state["level"],
            volume_setter=lambda v: (vol_state.__setitem__("level", v) or True),
        )
        normal_cfg = {"notifications_enabled": True, "idle_after": 120.0, "idle_max": 2}

        # Before 10 PM -> normal
        st, trans, restored = mgr.evaluate(datetime(2026, 12, 22, 21, 59), normal_settings=normal_cfg)
        self.assertFalse(st.active)
        self.assertIsNone(trans)
        self.assertEqual(vol_state["level"], 70)

        # At 10:00 PM -> enters Night Mode, ducks volume, saves normal settings
        st, trans, restored = mgr.evaluate(datetime(2026, 12, 22, 22, 0), normal_settings=normal_cfg)
        self.assertTrue(st.active)
        self.assertEqual(st.reason, "scheduled")
        self.assertEqual(trans, "entered")
        self.assertEqual(vol_state["level"], 25)
        self.assertIn("NIGHT MODE ACTIVE", mgr.format_prompt_block())

        # At 12:00 AM -> exits Night Mode, restores exact volume & normal settings
        st, trans, restored = mgr.evaluate(datetime(2026, 12, 23, 0, 0), normal_settings=normal_cfg)
        self.assertFalse(st.active)
        self.assertEqual(trans, "exited")
        self.assertEqual(vol_state["level"], 70)
        assert restored is not None
        self.assertEqual(restored["idle_after"], 120.0)
        self.assertTrue(restored["notifications_enabled"])
        self.assertEqual(mgr.format_prompt_block(), "")

    def test_manual_override_off_for_tonight_resets_next_day(self) -> None:
        mgr = NightModeManager(persist=True)
        # Enter automatically at 10:10 PM
        mgr.evaluate(datetime(2026, 12, 22, 22, 10))
        self.assertTrue(mgr.is_active())

        # User overrides OFF at 10:15 PM
        st, trans, _, msg = mgr.set_override("off", dt=datetime(2026, 12, 22, 22, 15))
        self.assertFalse(st.active)
        self.assertEqual(trans, "exited")
        self.assertIn("normal", msg.lower())

        # Still inside tonight's window at 11:30 PM -> stays OFF
        st, _, _ = mgr.evaluate(datetime(2026, 12, 22, 23, 30))
        self.assertFalse(st.active)

        # Past midnight -> override clears back to auto
        st, _, _ = mgr.evaluate(datetime(2026, 12, 23, 0, 5))
        self.assertFalse(st.active)
        self.assertEqual(st.override, "auto")

        # Tomorrow at 10:00 PM -> automatically activates again!
        st, trans, _ = mgr.evaluate(datetime(2026, 12, 23, 22, 0))
        self.assertTrue(st.active)
        self.assertEqual(trans, "entered")
        self.assertEqual(st.reason, "scheduled")

    def test_manual_override_on_early_clears_after_midnight(self) -> None:
        mgr = NightModeManager(persist=True)
        st, trans, _, _ = mgr.set_override("on", dt=datetime(2026, 12, 22, 20, 30))
        self.assertTrue(st.active)
        self.assertEqual(trans, "entered")
        self.assertEqual(st.reason, "manual_on")

        # Passes through scheduled window
        st, _, _ = mgr.evaluate(datetime(2026, 12, 22, 22, 30))
        self.assertTrue(st.active)

        # Exits automatically after midnight
        st, trans, _ = mgr.evaluate(datetime(2026, 12, 23, 0, 1))
        self.assertFalse(st.active)
        self.assertEqual(trans, "exited")
        self.assertEqual(st.override, "auto")

    def test_prompts_agent_and_token_server_wiring(self) -> None:
        mgr = NightModeManager(persist=False)
        mgr.evaluate(datetime(2026, 12, 22, 22, 30))
        block = mgr.format_prompt_block()

        instr = build_agent_instruction("", night_context=block)
        self.assertIn("NIGHT MODE ACTIVE", instr)
        self.assertIn("soft, hushed, warm, calming", instr)

        txt_instr = build_text_chat_instruction(
            "Nova", "Sachin", "Sachin", "Short.", "", "", night_context=block
        )
        self.assertIn("NIGHT MODE ACTIVE", txt_instr)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("from Tools.night_mode import night_mode, parse_night_mode_command", agent_src)
        self.assertIn("_handle_night_mode_voice_cmd", agent_src)
        self.assertIn("[NIGHT SILENCED]", agent_src)
        self.assertIn("night_mode_state", agent_src)
        self.assertIn('NOVA_AFFECTIVE_DIALOG", "0"', agent_src)

        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("parse_night_mode_command", token_src)
        self.assertIn("night_context=night_context", token_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
