"""Unit tests for Freefall-grade Win32 input, key parsing, scroll math, UIA stale checks, and router.

Run with: python tests/test_win32_input.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Tools"))

import instant_router
import safety_gate
import win32_input as wi
from nova_ui import win32_overlay
from Tools import desktop_control as dc
from Tools.desktop_control import (
    _clean_uia_text,
    _format_verify,
    _is_stale_element,
    click_at,
    drag_mouse,
    move_cursor,
    screen_change_score,
    type_text,
)
from Tools.nova import instant_router as nova_router
from Tools.nova import windows_ui
from Tools.press_key import parse_press_command
from Tools.scroll_content import ScrollController


class TestWin32GeometryAndKeys(unittest.TestCase):
    def test_normalize_absolute_primary_and_negative_secondary(self) -> None:
        self.assertEqual(wi.normalize_absolute(0, 0, 0, 0, 1920, 1080), (0, 0))
        self.assertEqual(wi.normalize_absolute(1919, 1079, 0, 0, 1920, 1080), (65535, 65535))
        # Secondary monitor placed to the left of primary (-1920..1920 = 3840 wide)
        nx, ny = wi.normalize_absolute(-1920, 0, -1920, 0, 3840, 1080)
        self.assertEqual((nx, ny), (0, 0))
        nx2, _ = wi.normalize_absolute(1919, 0, -1920, 0, 3840, 1080)
        self.assertEqual(nx2, 65535)

    def test_map_shot_to_screen_center(self) -> None:
        # 1280x720 screenshot mapped to 1920x1080 display
        x, y = wi.map_shot_to_screen(640, 360, 1280, 720, 0, 0, 1920, 1080)
        self.assertEqual((x, y), (961, 541))

    def test_wheel_notches_never_drops_small_delta(self) -> None:
        self.assertEqual(wi.wheel_notches_from_delta(0), 0)
        self.assertEqual(wi.wheel_notches_from_delta(1), 1)
        self.assertEqual(wi.wheel_notches_from_delta(-1), -1)
        self.assertEqual(wi.wheel_notches_from_delta(0.2), 1)
        self.assertEqual(wi.wheel_notches_from_delta(-240), -2)
        self.assertEqual(wi.wheel_notches_from_delta(360), 3)

    def test_parse_combo_aliases_and_plus(self) -> None:
        self.assertEqual(wi.parse_combo("control+shift+t"), ["ctrl", "shift", "t"])
        self.assertEqual(wi.parse_combo("cmd+d"), ["win", "d"])
        self.assertEqual(wi.parse_combo("ctrl++"), ["ctrl", "+"])
        self.assertEqual(wi.parse_combo("alt+f4"), ["alt", "f4"])
        self.assertEqual(wi.parse_combo("pgdn"), ["pagedown"])
        self.assertIsNone(wi.parse_combo("notarealkey"))

    def test_press_command_preserves_f5_and_ctrl_1(self) -> None:
        self.assertEqual(parse_press_command("f5"), (["f5"], 1))
        self.assertEqual(parse_press_command("press f5"), (["f5"], 1))
        self.assertEqual(parse_press_command("ctrl+1"), (["ctrl", "1"], 1))
        self.assertEqual(parse_press_command("alt+f4"), (["alt", "f4"], 1))
        self.assertEqual(parse_press_command("enter 5 times"), (["enter"], 5))
        self.assertEqual(parse_press_command("tab x3"), (["tab"], 3))


class TestScrollAndUIA(unittest.TestCase):
    def test_scroll_amount_one_not_truncated_to_zero(self) -> None:
        sc = ScrollController()
        self.assertEqual(asyncio.run(sc._calculate_scroll_delta("down", 1)), (0, -1))
        self.assertEqual(asyncio.run(sc._calculate_scroll_delta("up", 1)), (0, 1))
        self.assertEqual(asyncio.run(sc._calculate_scroll_delta("right", 2)), (2, 0))
        self.assertEqual(asyncio.run(sc._calculate_scroll_delta("left", 2)), (-2, 0))

    def test_clean_uia_strips_zero_width_format_chars(self) -> None:
        self.assertEqual(_clean_uia_text("Se\u200bnd\u200c  Now"), "Send Now")

    def test_stale_element_detection(self) -> None:
        ctrl = MagicMock()
        ctrl.element_info.control_type = "Button"
        ctrl.window_text.return_value = "Save"
        rect = MagicMock(left=10, top=20, right=110, bottom=60)
        ctrl.rectangle.return_value = rect

        entry = {"control": ctrl, "type": "Button", "name": "Save", "rect": (10, 20, 100, 40)}
        self.assertFalse(_is_stale_element(entry))

        # Rename makes it stale
        ctrl.window_text.return_value = "Delete"
        self.assertTrue(_is_stale_element(entry))

        # Moved by > 12 px makes it stale
        ctrl.window_text.return_value = "Save"
        ctrl.rectangle.return_value = MagicMock(left=100, top=20, right=200, bottom=60)
        self.assertTrue(_is_stale_element(entry))

    def test_dry_run_guards_new_tools(self) -> None:
        prev = safety_gate.safety_gate.mode
        safety_gate.safety_gate.mode = "dry-run"
        try:
            self.assertIn("Dry-run", asyncio.run(click_at(100, 200)))
            self.assertIn("Dry-run", asyncio.run(move_cursor(100, 200)))
            self.assertIn("Dry-run", asyncio.run(drag_mouse(10, 20, 30, 40)))
            self.assertIn("Dry-run", asyncio.run(type_text("नमस्ते hello")))
        finally:
            safety_gate.safety_gate.mode = prev


class TestRoutersAndNovaCommands(unittest.TestCase):
    def test_root_instant_router_click_page_scroll_lr(self) -> None:
        self.assertEqual(instant_router.match("click").kind, "click")
        self.assertEqual(instant_router.match("double click").amount, 2)
        self.assertEqual(instant_router.match("right click").value, "right")
        self.assertEqual(instant_router.match("page down").value, "pagedown")
        self.assertEqual(instant_router.match("page up").value, "pageup")
        self.assertEqual(instant_router.match("scroll left 2").value, "left")
        self.assertEqual(instant_router.match("scroll right").value, "right")

    def test_nova_instant_router_scroll_sign_convention(self) -> None:
        r = nova_router.InstantRouter(
            screen_size_provider=lambda: (1920, 1080),
            pointer_provider=lambda: (960, 540),
        )
        down = r.match("scroll down 2")
        up = r.match("scroll up 2")
        page_down = r.match("page down")
        assert down is not None and up is not None and page_down is not None
        self.assertLess(down.dy, 0)
        self.assertGreater(up.dy, 0)
        self.assertLess(page_down.dy, 0)

    def test_nova_windows_ui_parses_hold_and_release(self) -> None:
        hold_key = windows_ui.parse_command("hold shift")
        hold_mouse = windows_ui.parse_command("hold mouse right")
        rel_all = windows_ui.parse_command("release all")
        assert hold_key is not None and hold_mouse is not None and rel_all is not None
        self.assertEqual((hold_key.verb, hold_key.text), ("hold", "shift"))
        self.assertEqual((hold_mouse.verb, hold_mouse.text, hold_mouse.button), ("hold", "mouse", "right"))
        self.assertEqual((rel_all.verb, rel_all.text), ("release", "all"))

    def test_display_enumeration_on_windows(self) -> None:
        if os.name == "nt":
            displays = wi.win32_input.list_displays()
            self.assertGreaterEqual(len(displays), 1)
            self.assertGreater(displays[0].width, 0)
            self.assertGreater(displays[0].height, 0)


class TestVerificationAndOverlay(unittest.TestCase):
    def test_screen_change_score_and_format_verify(self) -> None:
        a = bytes([10] * 100)
        b = bytes([10] * 100)
        c = bytes([20] * 100)
        self.assertEqual(screen_change_score(a, b), 0.0)
        self.assertEqual(screen_change_score(a, c), 10.0)
        self.assertIsNone(screen_change_score(None, a))
        self.assertIn("no visible change", _format_verify(a, b))
        self.assertIn("verified: screen changed", _format_verify(a, c))

    def test_stale_element_auto_rematches_unique_control(self) -> None:
        old_ctrl = MagicMock()
        old_ctrl.element_info.control_type = "Button"
        old_ctrl.window_text.return_value = "Moved"
        old_ctrl.rectangle.return_value = MagicMock(left=0, top=0, right=10, bottom=10)

        new_ctrl = MagicMock()
        new_ctrl.is_password.return_value = False
        new_ctrl.element_info.is_password = False
        new_ctrl.element_info.control_type = "Button"
        new_ctrl.window_text.return_value = "Save"
        new_ctrl.rectangle.return_value = MagicMock(left=50, top=50, right=130, bottom=80)

        old_entry = {"control": old_ctrl, "type": "Button", "name": "Save", "rect": (10, 20, 100, 40), "enabled": True}
        fresh_entry = {"control": new_ctrl, "type": "Button", "name": "Save", "rect": (50, 50, 80, 30), "enabled": True}

        dc._last_uia_elements = {1: old_entry}
        with patch.object(dc, "scan_active_window_elements", return_value=({2: fresh_entry}, "")):
            found, err = dc._get_element(1, retry_on_stale=True)
        self.assertEqual(err, "")
        self.assertIs(found, fresh_entry)

    def test_overlay_show_pointer_cue_sets_state(self) -> None:
        shell = win32_overlay.NativeWin32Shell()
        shell.show_pointer_cue(320, 240, kind="guide", label="Save")
        self.assertIsNotNone(shell._cue)
        assert shell._cue is not None
        self.assertEqual((shell._cue["x"], shell._cue["y"], shell._cue["kind"]), (320, 240, "guide"))
        self.assertEqual(shell._cue["label"], "Save")


if __name__ == "__main__":
    unittest.main(verbosity=2)
