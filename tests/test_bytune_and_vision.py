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

    def test_select_result_play_button_ignores_playlist_and_sidebar(self) -> None:
        items = [
            {"type": "Button", "name": "Playlists", "cy": 160, "cx": 90},
            {"type": "Button", "name": "Playlist", "cy": 280, "cx": 420},
            {"type": "Button", "name": "Play Liked Songs", "cy": 210, "cx": 300},
            {"type": "Button", "name": "Play Downloads", "cy": 220, "cx": 300},
            {"type": "Button", "name": "Play all your local music", "cy": 230, "cx": 300},
            {"type": "Button", "name": "Play queue", "cy": 240, "cx": 300},
            {"type": "Button", "name": "Play", "cy": 745, "cx": 600},  # player bar
            {"type": "Button", "name": "Play", "cy": 280, "cx": 330},  # Top result song Play pill
        ]
        chosen = bytune._select_result_play_button(items, "Kesariya", top=0, bottom=800)
        self.assertIsNotNone(chosen)
        assert chosen is not None
        self.assertEqual((chosen["name"], chosen["cx"], chosen["cy"]), ("Play", 330, 280))

        # When a matching 'Play <title>' button exists, prefer it over generic 'Play'.
        items.append({"type": "Button", "name": "Play Kesariya", "cy": 360, "cx": 350})
        chosen_exact = bytune._select_result_play_button(items, "Kesariya", top=0, bottom=800)
        self.assertIsNotNone(chosen_exact)
        assert chosen_exact is not None
        self.assertEqual(chosen_exact["name"], "Play Kesariya")

    def test_select_result_ignores_play_next_and_uses_starboy_row(self) -> None:
        # Real buttons captured from live ByTune 1.3.x 'Starboy' search results
        live_items = [
            {"type": "Button", "name": "Play next", "cy": 265, "cx": 1307},
            {"type": "Button", "name": "Add to queue", "cy": 265, "cx": 1342},
            {"type": "Button", "name": "More options for Starboy (feat. Daft Punk)", "cy": 265, "cx": 1411},
            {"type": "Button", "name": "Play next", "cy": 346, "cx": 1307},
            {"type": "Button", "name": "More options for Die For You", "cy": 347, "cx": 1411},
            {"type": "Button", "name": "Play", "cy": 955, "cx": 966},  # player bar
        ]
        # Must NOT misclick 'Play next' or player-bar 'Play'
        self.assertIsNone(bytune._select_result_play_button(live_items, "Starboy", top=1, bottom=1034))
        target = bytune._select_result_song_row_target(
            live_items, "Starboy", left=1, top=1, bottom=1034, right=1932
        )
        self.assertIsNotNone(target)
        assert target is not None
        cx, cy, title = target
        self.assertEqual(cy, 265)
        self.assertIn("Starboy", title)
        self.assertGreater(cx, 430)
        self.assertLess(cx, 1200)

    def test_liked_songs_nav_and_play_helpers(self) -> None:
        items = [
            {"type": "Button", "name": "Add to Liked Songs", "cy": 745, "cx": 260},
            {"type": "Button", "name": "Remove from Liked Songs", "cy": 300, "cx": 600},
            {"type": "Button", "name": "Play Liked Songs", "cy": 260, "cx": 360},
            {"type": "Button", "name": "Liked Songs", "cy": 200, "cx": 110},
        ]
        nav = bytune._find_matching_control(
            items, lambda it: bytune._is_liked_songs_nav_item(it, top=0, bottom=800)
        )
        self.assertIsNotNone(nav)
        assert nav is not None
        self.assertEqual(nav["name"], "Liked Songs")

        play_btn = bytune._select_liked_songs_play_button(
            items, shuffle=False, top=0, bottom=800, allow_generic_play=False
        )
        self.assertIsNotNone(play_btn)
        assert play_btn is not None
        self.assertEqual(play_btn["name"], "Play Liked Songs")

        # Fallback generic 'Play' works only when explicitly enabled after navigation
        only_generic = [
            {"type": "Button", "name": "Play", "cy": 260, "cx": 360},
            {"type": "Button", "name": "Play", "cy": 745, "cx": 600},  # player bar
        ]
        self.assertIsNone(
            bytune._select_liked_songs_play_button(
                only_generic, shuffle=False, top=0, bottom=800, allow_generic_play=False
            )
        )
        fallback = bytune._select_liked_songs_play_button(
            only_generic, shuffle=False, top=0, bottom=800, allow_generic_play=True
        )
        self.assertIsNotNone(fallback)
        assert fallback is not None
        self.assertEqual(fallback["cy"], 260)

    def test_uia_helpers_use_provider_side_filters(self) -> None:
        from unittest import mock

        calls = []

        class FakeUiaWin:
            def descendants(self, **kwargs):
                calls.append(kwargs)
                return []

        with mock.patch.object(bytune, "_get_bytune_uia_window_sync", return_value=FakeUiaWin()):
            bytune._scan_uia_controls_sync(object(), max_nodes=50, budget_s=1.0, control_types=("Button", "Edit"))
            self.assertEqual(calls, [{"control_type": "Button"}, {"control_type": "Edit"}])

            calls.clear()
            bytune._find_uia_by_title_sync(object(), r"(?i).*liked songs.*", control_types=("Button", "Text"), budget_s=1.0)
            self.assertEqual(
                calls,
                [
                    {"title_re": r"(?i).*liked songs.*", "control_type": "Button"},
                    {"title_re": r"(?i).*liked songs.*", "control_type": "Text"},
                ],
            )

    def test_get_bytune_window_ignores_ide_titles(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        fake_wins = [
            SimpleNamespace(title="Extracted - Antigravity IDE - Diff: bytune.py", _hWnd=1, width=1200, height=800),
            SimpleNamespace(title="bytune.py - Visual Studio Code", _hWnd=2, width=1200, height=800),
        ]
        with mock.patch.object(bytune.gw, "getAllWindows", return_value=fake_wins), mock.patch.object(
            bytune, "_is_bytune_process", return_value=False
        ):
            self.assertIsNone(bytune._get_bytune_window_sync())
        real_win = SimpleNamespace(title="ByTune", _hWnd=3, width=1000, height=700)
        with mock.patch.object(bytune.gw, "getAllWindows", return_value=fake_wins + [real_win]), mock.patch.object(
            bytune, "_is_bytune_process", side_effect=lambda h: h == 3
        ):
            self.assertIs(bytune._get_bytune_window_sync(), real_win)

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
            "bytune_is_liked",
            "bytune_like_song",
            "bytune_lyrics",
            "bytune_toggle_shuffle",
            "bytune_toggle_repeat",
            "bytune_open_queue",
            "bytune_mute",
            "bytune_seek",
        ):
            self.assertIn(tool_name, src, f"Missing {tool_name} registration in agent.py")
        self.assertNotIn('tool_choice="none"', src)
        self.assertIn("_speak_instruction", src)

    def test_openrouter_vision_defaults_and_retired_model_skip(self) -> None:
        prev = os.environ.get("OPENROUTER_VISION_MODEL")
        try:
            os.environ.pop("OPENROUTER_VISION_MODEL", None)
            self.assertEqual(
                screen_analyzer.VisionConfig().openrouter_model,
                "google/gemini-2.5-flash-lite",
            )
            self.assertEqual(
                camera_analysis.OllamaConfig().openrouter_model,
                "google/gemini-2.5-flash-lite",
            )
            os.environ["OPENROUTER_VISION_MODEL"] = "google/gemini-2.5-flash"
            sa = screen_analyzer.HybridScreenAnalyzer()
            ca = camera_analysis.OllamaVisionAnalyzer()
            self.assertNotIn("google/gemini-2.5-flash", sa._openrouter_candidates())
            self.assertNotIn("google/gemini-2.5-flash", ca._openrouter_candidates())
            self.assertEqual(sa._openrouter_candidates()[0], "google/gemini-2.5-flash-lite")
            self.assertEqual(ca._openrouter_candidates()[0], "google/gemini-2.5-flash-lite")
        finally:
            if prev is None:
                os.environ.pop("OPENROUTER_VISION_MODEL", None)
            else:
                os.environ["OPENROUTER_VISION_MODEL"] = prev

    def test_sanitize_spoken_reply_strips_labels_keeps_natural_speech(self) -> None:
        from prompts import sanitize_spoken_reply

        self.assertEqual(sanitize_spoken_reply("Greeting: Hey Sachin!"), "Hey Sachin!")
        self.assertEqual(sanitize_spoken_reply("Satisfaction. All set now."), "All set now.")
        self.assertEqual(sanitize_spoken_reply("[Greeting] Good morning!"), "Good morning!")
        self.assertEqual(sanitize_spoken_reply("(Satisfaction) Done."), "Done.")
        self.assertEqual(
            sanitize_spoken_reply("Good morning! It is a greeting. How are you?"),
            "Good morning! It is a greeting. How are you?",
        )
        self.assertEqual(
            sanitize_spoken_reply("It is a greeting, good morning!"),
            "good morning!",
        )
        self.assertEqual(
            sanitize_spoken_reply("Good morning, Sachin! What are we working on?"),
            "Good morning, Sachin! What are we working on?",
        )
        # Leaked Gemini Live affective-dialog tokens must be stripped completely.
        self.assertEqual(
            sanitize_spoken_reply("emotion_user\nconfusion<ctrl95>emotion_model\nconcentration<ctrl95] Play ho raha hai."),
            "Play ho raha hai.",
        )
        self.assertEqual(
            sanitize_spoken_reply("emotion_user satisfaction<ctrl95>emotion_model joy<ctrl95>All set!"),
            "All set!",
        )
        self.assertEqual(
            sanitize_spoken_reply("emotion_user calm दोनों एनालिसिस हो गए हैं।"),
            "दोनों एनालिसिस हो गए हैं।",
        )
        self.assertEqual(sanitize_spoken_reply("emotion_user"), "")
        self.assertEqual(sanitize_spoken_reply("emotion_user calmness emotion_model joy"), "")
        self.assertEqual(
            sanitize_spoken_reply("Warm-up exercises reduce stiffness."),
            "Warm-up exercises reduce stiffness.",
        )
        self.assertEqual(
            sanitize_spoken_reply("Action-packed films"),
            "Action-packed films",
        )
        self.assertEqual(sanitize_spoken_reply("Greeting - Hello"), "Hello")

    def test_agent_disables_affective_dialog_and_uses_fast_live_model(self) -> None:
        src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn('NOVA_AFFECTIVE_DIALOG", "0"', src)
        self.assertIn("enable_affective_dialog=affective", src)
        self.assertIn("gemini-3.1-flash-live-preview", src)
        self.assertIn("_print_startup_panel", src)
        self.assertIn("_print_chat_summary", src)

    def test_notification_monitor_prefers_fast_wpndatabase(self) -> None:
        from unittest import mock
        from Tools import notification_monitor

        sample = [{"app": "Test", "title": "Hi", "body": "Body", "time": "12:00 PM", "id": "1"}]
        with mock.patch.object(notification_monitor, "_read_wpndatabase", return_value=sample):
            self.assertEqual(notification_monitor.get_active_notifications(), sample)

    def test_screen_prompt_distinguishes_diffs_from_live_errors(self) -> None:
        sa = screen_analyzer.HybridScreenAnalyzer()
        prompt = sa._build_prompt("check for errors", {"active_window": "Antigravity IDE", "width": 1280, "height": 720})
        self.assertIn("code diffs", prompt)
        self.assertIn("old scrolled-up", prompt)


if __name__ == "__main__":
    unittest.main()
