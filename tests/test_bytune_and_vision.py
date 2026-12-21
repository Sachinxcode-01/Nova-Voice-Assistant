"""Regression tests for ByTune controls, non-blocking media tools, vision defaults, and agent latency."""

from __future__ import annotations

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import bytune, camera_analysis, screen_analyzer  # noqa: E402


class TestByTuneControls(unittest.TestCase):
    def test_shortcuts_match_verified_bytune_bundle(self) -> None:
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["search"], ("ctrl", "f"))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["next"], ("shift", "right"))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["previous"], ("shift", "left"))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["play_pause"], ("space",))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["lyrics"], ("l",))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["shuffle"], ("s",))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["repeat"], ("r",))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["queue"], ("q",))
        self.assertEqual(bytune.BYTUNE_SHORTCUTS["mute"], ("m",))

    def test_find_bytune_exe_uses_env_override(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            prev = os.environ.get("BYTUNE_EXE_PATH")
            os.environ["BYTUNE_EXE_PATH"] = tmp_path
            self.assertEqual(bytune._find_bytune_exe(), tmp_path)
        finally:
            if prev is None:
                os.environ.pop("BYTUNE_EXE_PATH", None)
            else:
                os.environ["BYTUNE_EXE_PATH"] = prev
            os.unlink(tmp_path)

    def test_select_best_like_button_prefers_player_bar(self) -> None:
        items = [
            {"type": "Button", "name": "Like", "cy": 240, "cx": 500},
            {"type": "Button", "name": "Add to Liked Songs", "cy": 740, "cx": 300},
        ]
        chosen = bytune._select_best_like_button(items, win_bottom=800)
        self.assertIsNotNone(chosen)
        assert chosen is not None
        self.assertEqual(chosen["cy"], 740)

    def test_player_bar_area_excludes_search_results(self) -> None:
        self.assertFalse(bytune._is_player_bar_area({"cy": 320}, win_bottom=800))
        self.assertTrue(bytune._is_player_bar_area({"cy": 750}, win_bottom=800))

    def test_no_hardcoded_developer_paths_or_async_time_sleep(self) -> None:
        targets = [
            ROOT / "Tools" / "bytune.py",
            ROOT / "Tools" / "spotify.py",
            ROOT / "Tools" / "vlc.py",
            ROOT / "Tools" / "discord.py",
            ROOT / "Tools" / "loggy3.py",
        ]
        for path in targets:
            src = path.read_text(encoding="utf-8")
            self.assertNotIn(r"C:\Users\kalin", src, f"Hardcoded user path in {path.name}")
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.AsyncFunctionDef):
                    for sub in ast.walk(node):
                        if (
                            isinstance(sub, ast.Call)
                            and isinstance(sub.func, ast.Attribute)
                            and isinstance(sub.func.value, ast.Name)
                            and sub.func.value.id == "time"
                            and sub.func.attr == "sleep"
                        ):
                            self.fail(
                                f"Blocking time.sleep() inside async def {node.name} in {path.name}"
                            )


class TestVisionAndAgentDefaults(unittest.TestCase):
    def test_vision_models_default_away_from_deprecated_25_flash(self) -> None:
        prev = os.environ.pop("GEMINI_VISION_MODEL", None)
        try:
            self.assertEqual(screen_analyzer.VisionConfig().gemini_model, "gemini-3.5-flash-lite")
            self.assertEqual(camera_analysis.OllamaConfig().gemini_model, "gemini-3.5-flash-lite")
        finally:
            if prev is not None:
                os.environ["GEMINI_VISION_MODEL"] = prev

    def test_agent_keeps_locked_voice_and_tuned_interruption(self) -> None:
        src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn('_LOCKED_GEMINI_VOICE = "Leda"', src)
        self.assertIn("START_SENSITIVITY_LOW", src)
        self.assertIn('"min_duration": 0.45', src)
        self.assertIn("user_final_at", src)
        for tool_name in (
            "bytune_like_song",
            "bytune_lyrics",
            "bytune_toggle_shuffle",
            "bytune_toggle_repeat",
            "bytune_open_queue",
            "bytune_mute",
            "bytune_seek",
        ):
            self.assertIn(tool_name, src, f"Missing {tool_name} registration in agent.py")


if __name__ == "__main__":
    unittest.main()
