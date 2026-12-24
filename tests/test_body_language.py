# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Subtle Visual & Audio Body Language."""

from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import ui_sounds
from nova_ui.win32_overlay import NativeWin32Shell, compute_orb_lean


class TestUiSounds(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        ui_sounds._reset_state_for_tests()
        self._env_backup = {
            k: os.environ.get(k) for k in ("NOVA_UI_SOUNDS", "NOVA_UI_SOUND_COOLDOWN_SEC")
        }
        os.environ.pop("NOVA_UI_SOUNDS", None)
        os.environ["NOVA_UI_SOUND_COOLDOWN_SEC"] = "1.5"

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        ui_sounds._reset_state_for_tests()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_synthesize_all_cues_soft_and_valid_wav(self) -> None:
        for cue in ("chime", "sleep", "wake", "notice"):
            path = ui_sounds.ensure_cue_wav(cue, target_dir=self.tmp)
            self.assertTrue(path.exists())
            with wave.open(str(path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                raw = wf.readframes(wf.getnframes())
            samples = struct.unpack(f"<{len(raw) // 2}h", raw)
            self.assertGreater(len(samples), 2000)
            peak = max(abs(s) for s in samples) / 32767.0
            # Soft organic levels — well under harsh system beep volume
            self.assertGreater(peak, 0.05)
            self.assertLess(peak, 0.35)

    def test_cooldown_env_disable_and_call_mute(self) -> None:
        played: list[str] = []
        player = lambda cue, _p: played.append(cue)  # noqa: E731

        self.assertIsNotNone(ui_sounds.play_ui_sound("chime", now=10.0, player=player))
        self.assertEqual(played, ["chime"])
        # Within cooldown -> suppressed
        self.assertIsNone(ui_sounds.play_ui_sound("notice", now=10.5, player=player))
        # Past cooldown -> plays
        self.assertIsNotNone(ui_sounds.play_ui_sound("sleep", now=12.0, player=player))
        self.assertEqual(played, ["chime", "sleep"])

        # Disabled via env
        os.environ["NOVA_UI_SOUNDS"] = "0"
        self.assertIsNone(ui_sounds.play_ui_sound("wake", now=20.0, player=player))
        os.environ.pop("NOVA_UI_SOUNDS", None)

        # Muted while on call
        from Tools.proactive_presence import proactive_presence

        prev = proactive_presence._on_call
        try:
            proactive_presence._on_call = True
            self.assertIsNone(ui_sounds.play_ui_sound("chime", now=30.0, player=player))
        finally:
            proactive_presence._on_call = prev


class TestOrbBodyLanguage(unittest.TestCase):
    def test_compute_orb_lean_and_night_mode_flag(self) -> None:
        # Cursor far away -> zero lean
        self.assertEqual(compute_orb_lean(500, 0, max_dist=240, max_shift=12), (0.0, 0.0, 0.0))
        # Cursor at exact center -> zero lean
        self.assertEqual(compute_orb_lean(0, 0, max_dist=240, max_shift=12), (0.0, 0.0, 0.0))
        # Cursor nearby right -> leans gently right
        lx, ly, prox = compute_orb_lean(120, 0, max_dist=240, max_shift=12)
        self.assertAlmostEqual(prox, 0.5, places=3)
        self.assertAlmostEqual(lx, 6.0, places=3)
        self.assertAlmostEqual(ly, 0.0, places=3)

        shell = NativeWin32Shell()
        self.assertFalse(shell.night_mode)
        shell.set_night_mode(True)
        self.assertTrue(shell.night_mode)
        shell.set_night_mode(False)
        self.assertFalse(shell.night_mode)

    def test_wiring_across_python_and_ui(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn('play_cue("night_settle"', agent_src)
        self.assertNotIn('play_ui_sound("sleep")', agent_src)
        self.assertIn('play_ui_sound("wake")', agent_src)
        self.assertIn('play_cue("proactive_tap"', agent_src)
        self.assertNotIn('play_ui_sound("chime")', agent_src)
        self.assertIn('play_ui_sound("notice")', agent_src)

        ts_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("win32.set_night_mode(", ts_src)
        self.assertIn('"type": "night_mode_state"', ts_src)

        hud_src = (ROOT / "nova_ui" / "src" / "components" / "voice" / "VoiceHud.tsx").read_text(
            encoding="utf-8"
        )
        self.assertIn("handleOrbPointerMove", hud_src)
        self.assertIn("data-night=", hud_src)

        css_src = (ROOT / "nova_ui" / "src" / "styles" / "voice-hud.css").read_text(
            encoding="utf-8"
        )
        self.assertIn("jvBreathe", css_src)
        self.assertIn("--orb-lean-x", css_src)
        self.assertIn("[data-night='true']", css_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
