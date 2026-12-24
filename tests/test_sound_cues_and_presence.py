# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for procedural sound cues, presence broadcast, and orb body language."""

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

from Tools import sound_cues
from nova_ui.win32_overlay import NativeWin32Shell, compute_orb_lean


class TestSoundCues(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_en = os.environ.get("NOVA_SOUND_CUES_ENABLED")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "cues.db")
        os.environ.pop("NOVA_SOUND_CUES_ENABLED", None)
        sound_cues._reset_state_for_tests()

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_en is None:
            os.environ.pop("NOVA_SOUND_CUES_ENABLED", None)
        else:
            os.environ["NOVA_SOUND_CUES_ENABLED"] = self.prev_en
        sound_cues._reset_state_for_tests()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_all_four_cues_with_exact_durations_and_low_amplitude(self) -> None:
        expected_ms = {
            "listen_start": 180,
            "ack_nod": 90,
            "proactive_tap": 140,
            "night_settle": 350,
        }
        paths = sound_cues.ensure_all_cues(target_dir=self.tmp / "cues")
        for name, exp_ms in expected_ms.items():
            p = paths[name]
            self.assertTrue(p.exists())
            with wave.open(str(p), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                dur_ms = (wf.getnframes() / wf.getframerate()) * 1000.0
                self.assertAlmostEqual(dur_ms, exp_ms, delta=5.0)
                raw = wf.readframes(wf.getnframes())
            samples = struct.unpack(f"<{len(raw) // 2}h", raw)
            peak = max(abs(s) for s in samples) / 32767.0
            self.assertGreater(peak, 0.05)
            self.assertLessEqual(peak, 0.22)
            # Zero-click boundary check: first and last samples near zero
            self.assertLess(abs(samples[0]) / 32767.0, 0.02)
            self.assertLess(abs(samples[-1]) / 32767.0, 0.02)

    def test_night_mode_attenuation_and_persisted_toggle(self) -> None:
        from Tools.night_mode import night_mode

        self.assertTrue(sound_cues.is_sound_cues_enabled())
        sound_cues.set_sound_cues_enabled(False)
        self.assertFalse(sound_cues.is_sound_cues_enabled())
        played: list[tuple[str, Path, bool]] = []
        self.assertIsNone(
            sound_cues.play_cue(
                "listen_start",
                target_dir=self.tmp / "cues",
                player=lambda n, p, q: played.append((n, p, q)),
            )
        )
        sound_cues.set_sound_cues_enabled(True)

        prev_active = night_mode._active
        try:
            night_mode._active = True
            # Non-essential cue muted during Night Mode
            self.assertIsNone(
                sound_cues.play_cue(
                    "ack_nod",
                    respect_night_mode=True,
                    target_dir=self.tmp / "cues",
                    player=lambda n, p, q: played.append((n, p, q)),
                )
            )
            # Essential cue plays at 50% attenuated Night Mode WAV
            p_night = sound_cues.play_cue(
                "proactive_tap",
                respect_night_mode=True,
                target_dir=self.tmp / "cues",
                player=lambda n, p, q: played.append((n, p, q)),
                min_interval_s=0.0,
            )
            self.assertIsNotNone(p_night)
            assert p_night is not None
            self.assertTrue(p_night.name.endswith("_night.wav"))

            # Compare normal vs night peak ratio (~0.5)
            p_norm = sound_cues.get_cue_wav("proactive_tap", quiet=False, target_dir=self.tmp / "cues")
            def _peak(path: Path) -> float:
                with wave.open(str(path), "rb") as wf:
                    raw = wf.readframes(wf.getnframes())
                s = struct.unpack(f"<{len(raw) // 2}h", raw)
                return max(abs(x) for x in s)
            self.assertAlmostEqual(_peak(p_night) / _peak(p_norm), 0.5, delta=0.05)
        finally:
            night_mode._active = prev_active


class TestPresenceBridgeAndOverlay(unittest.TestCase):
    def test_overlay_nudge_pulse_and_140px_lean(self) -> None:
        shell = NativeWin32Shell()
        shell.trigger_nudge_pulse(1.5)
        self.assertGreater(shell._nudge_pulse_end, shell._nudge_pulse_start)
        lx, ly, prox = compute_orb_lean(70, 0, max_dist=140, max_shift=6)
        self.assertAlmostEqual(prox, 0.5, places=3)
        self.assertAlmostEqual(lx, 3.0, places=3)
        self.assertAlmostEqual(ly, 0.0, places=3)
        self.assertEqual(compute_orb_lean(150, 0, max_dist=140, max_shift=6), (0.0, 0.0, 0.0))

    def test_wiring_across_backend_and_orb_frontend(self) -> None:
        ts_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn('"type": "nova_presence_state"', ts_src)
        self.assertIn("win32.trigger_nudge_pulse()", ts_src)

        obs_src = (ROOT / "Tools" / "proactive_observer.py").read_text(encoding="utf-8")
        self.assertIn('play_cue("proactive_tap"', obs_src)
        self.assertIn("0.3", obs_src)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("play_cue(", agent_src)
        self.assertIn('"listen_start"', agent_src)
        self.assertNotIn('play_cue("ack_nod"', agent_src)
        self.assertIn('play_cue("night_settle"', agent_src)

        body_src = (ROOT / "nova_ui" / "src" / "orb" / "presenceBody.ts").read_text(encoding="utf-8")
        self.assertIn("0.05", body_src)
        self.assertIn("0.65", body_src)
        self.assertIn("0.15", body_src)
        self.assertIn("250", body_src)

        spec_src = (ROOT / "nova_ui" / "nova.spec").read_text(encoding="utf-8")
        self.assertIn('data(os.path.join(ROOT,    "assets"), "assets")', spec_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
