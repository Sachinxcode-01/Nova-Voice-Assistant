# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Proactive 'Tap-on-the-Shoulder' Intelligence."""

from __future__ import annotations

import io
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.proactive_presence import (
    ProactivePresenceManager,
    classify_window,
    is_late_night_hour,
    is_screen_frame_blank,
)
from prompts import build_agent_instruction
from win32_polling import get_active_window_info


def _make_jpeg_bytes(*, blank: bool) -> bytes:
    img = Image.new("RGB", (640, 360), (252, 252, 252))
    if not blank:
        draw = ImageDraw.Draw(img)
        for y in range(60, 310, 22):
            draw.rectangle((90, y, 540, y + 10), fill=(25, 25, 25))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


class TestProactiveHelpers(unittest.TestCase):
    def test_classify_window(self) -> None:
        self.assertEqual(classify_window("agent.py - Visual Studio Code"), "ide")
        self.assertEqual(classify_window("Windows PowerShell"), "ide")
        self.assertEqual(classify_window("Zoom Meeting"), "call")
        self.assertEqual(classify_window("Meet.google.com - Chrome"), "call")
        self.assertEqual(classify_window("Microsoft Teams"), "call")
        self.assertEqual(classify_window("Document1 - Microsoft Word"), "doc")
        self.assertEqual(classify_window("Untitled - Notepad"), "doc")
        self.assertEqual(classify_window("Google Docs - Essay"), "doc")
        self.assertEqual(classify_window("YouTube - Chrome"), "other")
        self.assertEqual(classify_window(""), "other")

    def test_is_late_night_hour(self) -> None:
        self.assertTrue(is_late_night_hour(datetime(2026, 12, 23, 22, 0)))
        self.assertTrue(is_late_night_hour(datetime(2026, 12, 23, 1, 30)))
        self.assertTrue(is_late_night_hour(datetime(2026, 12, 23, 4, 59)))
        self.assertFalse(is_late_night_hour(datetime(2026, 12, 23, 5, 0)))
        self.assertFalse(is_late_night_hour(datetime(2026, 12, 23, 14, 0)))
        self.assertFalse(is_late_night_hour(datetime(2026, 12, 23, 21, 59)))

    def test_is_screen_frame_blank(self) -> None:
        self.assertTrue(is_screen_frame_blank(_make_jpeg_bytes(blank=True)))
        self.assertFalse(is_screen_frame_blank(_make_jpeg_bytes(blank=False)))
        self.assertFalse(is_screen_frame_blank(b""))

    def test_get_active_window_info_shape(self) -> None:
        info = get_active_window_info()
        self.assertIn("title", info)
        self.assertIn("idle_s", info)
        self.assertIsInstance(info["title"], str)
        self.assertGreaterEqual(float(info["idle_s"]), 0.0)


class TestProactivePresenceManager(unittest.TestCase):
    def setUp(self) -> None:
        self._env_backup = {
            k: os.environ.get(k)
            for k in (
                "NOVA_PROACTIVE_ENABLED",
                "NOVA_PROACTIVE_AUTO_VOLUME",
                "NOVA_PROACTIVE_CALL_VOLUME",
                "NOVA_PROACTIVE_LATE_VOLUME",
            )
        }
        os.environ.pop("NOVA_PROACTIVE_ENABLED", None)
        os.environ.pop("NOVA_PROACTIVE_AUTO_VOLUME", None)
        os.environ.pop("NOVA_PROACTIVE_CALL_VOLUME", None)
        os.environ.pop("NOVA_PROACTIVE_LATE_VOLUME", None)

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_stuck_on_same_terminal_error_fires_once(self) -> None:
        mgr = ProactivePresenceManager(
            error_stuck_s=600.0,
            nudge_cooldown_s=300.0,
            sensitive_checker=lambda _: False,
            volume_getter=lambda: 50,
            volume_setter=lambda _: True,
        )
        day = datetime(2026, 12, 23, 14, 0)
        err = {"snippet": "ModuleNotFoundError: No module named 'foo'", "detected_at": 1000.0}

        # At 1000s (just detected) -> no nudge
        r1 = mgr.tick(window_title="Windows PowerShell", error_info=err, dt=day, now=1000.0)
        self.assertEqual(r1.nudges, [])

        # At 1500s (8.3 min) -> still no nudge
        r2 = mgr.tick(window_title="Windows PowerShell", error_info=err, dt=day, now=1500.0)
        self.assertEqual(r2.nudges, [])

        # At 1605s (10 min+) -> fires error_stuck nudge
        r3 = mgr.tick(window_title="Windows PowerShell", error_info=err, dt=day, now=1605.0)
        self.assertEqual(len(r3.nudges), 1)
        self.assertEqual(r3.nudges[0]["kind"], "error_stuck")
        self.assertIn("error", r3.nudges[0]["prompt"].lower())

        # Same error again later -> does NOT nag twice
        r4 = mgr.tick(window_title="Windows PowerShell", error_info=err, dt=day, now=2500.0)
        self.assertEqual(r4.nudges, [])

    def test_blank_doc_late_night_respects_daytime_and_privacy(self) -> None:
        blank_state = {"is_blank": True}
        mgr = ProactivePresenceManager(
            blank_doc_s=300.0,
            nudge_cooldown_s=60.0,
            blank_doc_checker=lambda: blank_state["is_blank"],
            sensitive_checker=lambda t: "bank" in t.lower(),
            volume_getter=lambda: 50,
            volume_setter=lambda _: True,
        )
        late = datetime(2026, 12, 23, 23, 30)
        day = datetime(2026, 12, 23, 14, 0)

        # Daytime -> never triggers
        mgr.tick(window_title="Document1 - Microsoft Word", dt=day, now=100.0)
        r_day = mgr.tick(window_title="Document1 - Microsoft Word", dt=day, now=500.0)
        self.assertEqual(r_day.nudges, [])

        # Sensitive window -> skipped
        mgr.tick(window_title="Bank Statement - Microsoft Word", dt=late, now=600.0)
        r_priv = mgr.tick(window_title="Bank Statement - Microsoft Word", dt=late, now=1000.0)
        self.assertEqual(r_priv.nudges, [])

        # Late night blank doc (even if user paused typing for 320s) -> triggers once
        mgr.tick(window_title="Essay - Google Docs", dt=late, now=2000.0, idle_s=10.0)
        r_late = mgr.tick(window_title="Essay - Google Docs", dt=late, now=2320.0, idle_s=320.0)
        self.assertEqual(len(r_late.nudges), 1)
        self.assertEqual(r_late.nudges[0]["kind"], "blank_doc_late")

        # Doesn't repeat on same document
        r_dup = mgr.tick(window_title="Essay - Google Docs", dt=late, now=2900.0, idle_s=10.0)
        self.assertEqual(r_dup.nudges, [])

    def test_smart_break_after_heavy_ide_and_long_call_with_grace(self) -> None:
        vol = {"level": 70}
        mgr = ProactivePresenceManager(
            ide_burst_min_s=2700.0,
            call_burst_min_s=1500.0,
            burst_grace_s=90.0,
            nudge_cooldown_s=60.0,
            focus_enter_s=1200.0,
            encouragement_after_s=99999.0,
            sensitive_checker=lambda _: False,
            volume_getter=lambda: vol["level"],
            volume_setter=lambda v: (vol.__setitem__("level", v) or True),
        )
        day = datetime(2026, 12, 23, 15, 0)

        # Heavy IDE burst: 50 min
        mgr.tick(window_title="agent.py - Visual Studio Code", dt=day, now=0.0)
        r_mid = mgr.tick(window_title="agent.py - Visual Studio Code", dt=day, now=3000.0)
        self.assertTrue(r_mid.focus_mode)
        self.assertIn("focus_entered", r_mid.transitions)
        # Active talking by default: focus mode alone does not silence Nova unless asked.
        self.assertFalse(mgr.should_suppress_idle())
        mgr.set_user_quiet(True)
        self.assertTrue(mgr.should_suppress_idle())
        mgr.set_user_quiet(False)
        self.assertFalse(mgr.should_suppress_idle())

        # Brief Alt-Tab (30s < 90s grace) -> does NOT close burst
        r_tab = mgr.tick(window_title="YouTube - Chrome", dt=day, now=3030.0)
        self.assertEqual(r_tab.nudges, [])

        # Leave IDE past grace window -> triggers break_after_ide nudge
        r_done = mgr.tick(window_title="YouTube - Chrome", dt=day, now=3100.0)
        self.assertEqual(len(r_done.nudges), 1)
        self.assertEqual(r_done.nudges[0]["kind"], "break_after_ide")

        # Long call burst: enters call -> ducks volume 70 -> 20, suppresses nudges
        r_call_start = mgr.tick(window_title="Zoom Meeting", dt=day, now=4000.0)
        self.assertTrue(r_call_start.on_call)
        self.assertIn("call_entered", r_call_start.transitions)
        self.assertEqual(vol["level"], 20)
        self.assertTrue(mgr.should_suppress_idle())

        mgr.tick(window_title="Zoom Meeting", dt=day, now=5800.0)  # 30 min call
        # Brief switch away (20s) -> stays on call & stays ducked
        r_call_hold = mgr.tick(window_title="File Explorer", dt=day, now=5820.0)
        self.assertTrue(r_call_hold.on_call)
        self.assertEqual(vol["level"], 20)

        # Call closed past grace -> restores volume 70 & emits break_after_call nudge
        r_call_end = mgr.tick(window_title="File Explorer", dt=day, now=5900.0)
        self.assertFalse(r_call_end.on_call)
        self.assertIn("call_exited", r_call_end.transitions)
        self.assertEqual(vol["level"], 70)
        self.assertEqual(len(r_call_end.nudges), 1)
        self.assertEqual(r_call_end.nudges[0]["kind"], "break_after_call")

    def test_late_coding_quiet_mode_and_manual_night_off_respect(self) -> None:
        vol = {"level": 60}
        mgr = ProactivePresenceManager(
            focus_enter_s=60.0,
            encouragement_after_s=180.0,
            burst_grace_s=30.0,
            nudge_cooldown_s=60.0,
            sensitive_checker=lambda _: False,
            volume_getter=lambda: vol["level"],
            volume_setter=lambda v: (vol.__setitem__("level", v) or True),
        )
        late = datetime(2026, 12, 23, 23, 15)

        # Manual Night Mode OFF -> respected, no auto late-coding softening/ducking
        r_off = mgr.tick(
            window_title="main.py - Visual Studio Code",
            dt=late,
            now=0.0,
            night_mode_override="force_off",
            night_mode_active=False,
        )
        self.assertFalse(r_off.late_coding_quiet)
        self.assertEqual(vol["level"], 60)

        # Auto Night Mode -> enters late-coding quiet & ducks volume to 25
        r_on = mgr.tick(
            window_title="main.py - Visual Studio Code",
            dt=late,
            now=10.0,
            night_mode_override="auto",
            night_mode_active=False,
        )
        self.assertTrue(r_on.late_coding_quiet)
        self.assertIn("late_coding_entered", r_on.transitions)
        self.assertEqual(vol["level"], 25)
        block = mgr.format_prompt_block()
        self.assertIn("SILENT CO-WORKING PRESENCE", block)
        self.assertIn("Late-night coding", block)

        # Deep focus encouragement fires once after encouragement_after_s
        r_enc = mgr.tick(
            window_title="main.py - Visual Studio Code",
            dt=late,
            now=200.0,
            night_mode_override="auto",
            night_mode_active=False,
        )
        self.assertTrue(r_enc.focus_mode)
        self.assertEqual([n["kind"] for n in r_enc.nudges], ["focus_encouragement"])

        # Prompt wiring includes proactive context
        instr = build_agent_instruction("", proactive_context=block)
        self.assertIn("SILENT CO-WORKING PRESENCE", instr)

        # Restore volume cleanly on shutdown
        mgr.restore_volume()
        self.assertEqual(vol["level"], 60)

    def test_agent_wiring_present(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("from Tools.proactive_presence import is_proactive_enabled, proactive_presence", agent_src)
        self.assertIn("from win32_polling import get_active_window_info", agent_src)
        self.assertIn("proactive_presence.tick", agent_src)
        self.assertIn("proactive_presence.should_suppress_idle()", agent_src)
        self.assertIn("proactive_presence.restore_volume()", agent_src)
        self.assertIn("error_watcher.start()", agent_src)
        self.assertIn("proactive_nudge", agent_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
