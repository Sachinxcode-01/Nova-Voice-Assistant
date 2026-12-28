"""Automated verification tests for Phase 17 (Desktop Runtime & Diagnostics) and Phase 18 (Offline Wake & Clap)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
NOVA_UI = ROOT / "nova_ui"
for p in (str(ROOT), str(NOVA_UI)):
    if p not in sys.path:
        sys.path.insert(0, p)

import diagnostics_log  # noqa: E402
import token_server  # noqa: E402
import wake_engine  # noqa: E402


def _make_clap_burst(rng: np.random.Generator, amp: float = 0.72, decay_ms: float = 16.0) -> np.ndarray:
    """Synthesize a realistic broadband hand-clap impulse at 16 kHz."""
    sr = wake_engine.SAMPLE_RATE
    n = wake_engine.FRAME_SAMPLES
    t = np.arange(n, dtype=np.float32) / sr
    # Band-limited noise burst (sharp onset, exponential decay, rich 1.2k-6.5k energy)
    noise = rng.normal(0.0, 1.0, size=n).astype(np.float32)
    # Emphasize broadband crisp clap spectrum using simple first-difference high-pass
    hp = np.diff(noise, prepend=0.0)
    env = np.exp(-t / (decay_ms / 1000.0)).astype(np.float32)
    sig = hp * env
    peak = float(np.max(np.abs(sig))) + 1e-8
    return (sig / peak) * amp


def _feed_waveform(
    det: wake_engine.AcousticClapDetector,
    samples: np.ndarray,
    start_t: float = 1.0,
    assistant_speaking: bool = False,
) -> list[dict]:
    events: list[dict] = []
    step = wake_engine.FRAME_SAMPLES
    for idx in range(0, len(samples), step):
        frame = samples[idx : idx + step]
        if frame.size < step:
            frame = np.pad(frame, (0, step - frame.size))
        ts = start_t + (idx / wake_engine.SAMPLE_RATE)
        ev = det.process_frame(frame, timestamp=ts, assistant_speaking=assistant_speaking)
        if ev is not None:
            events.append(ev)
    return events


class TestPhase17DesktopAndDiagnostics(unittest.TestCase):
    def test_no_browser_launch_in_launcher_or_token_server(self) -> None:
        import ast

        for path in (NOVA_UI / "nova_launcher.py", NOVA_UI / "token_server.py"):
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotEqual(alias.name, "webbrowser", f"webbrowser imported in {path}")
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotEqual(node.module, "webbrowser", f"webbrowser imported in {path}")
                elif isinstance(node, ast.FunctionDef):
                    self.assertNotEqual(node.name, "find_app_browser", f"find_app_browser still in {path}")
            self.assertNotIn("webbrowser.open", src)
            self.assertNotIn("chrome.exe", src.lower())
            self.assertNotIn("msedge.exe", src.lower())

    def test_tauri_config_and_rust_hardening(self) -> None:
        conf = json.loads((NOVA_UI / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
        self.assertEqual(conf["productName"], "NovaVoiceAssistant")
        self.assertEqual(len(conf["app"]["windows"]), 1)
        csp = conf["app"]["security"]["csp"]
        self.assertIsInstance(csp, str)
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("object-src 'none'", csp)

        backend_rs = (NOVA_UI / "src-tauri" / "src" / "backend.rs").read_text(encoding="utf-8")
        self.assertIn("CREATE_NO_WINDOW", backend_rs)
        self.assertIn("NOVA_IPC_TOKEN", backend_rs)
        self.assertIn("BCryptGenRandom", backend_rs)

        single_rs = (NOVA_UI / "src-tauri" / "src" / "single_instance.rs").read_text(encoding="utf-8")
        self.assertIn("NovaVoiceAssistantAppMutex", single_rs)

        lib_rs = (NOVA_UI / "src-tauri" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("CloseRequested", lib_rs)
        self.assertIn("prevent_close", lib_rs)

        audio_rs = (NOVA_UI / "src-tauri" / "src" / "audio_devices.rs").read_text(encoding="utf-8")
        self.assertIn("serde::Serialize", audio_rs)

    def test_diagnostics_log_redacts_rotates_and_searches(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        hub = diagnostics_log.DiagnosticsLogHub(log_dir=tmp, max_bytes=350, backup_count=3, ring_capacity=100)
        try:
            hub.record("INFO", "BACKEND", "Startup ok with key sk-test-secret-1234567890abcdef")
            hub.record("WARNING", "WAKE", "Microphone fallback password=SuperSecretPassword")
            for i in range(15):
                hub.record("ERROR", "AGENT", f"Transient retry #{i} token=AIzaSyDummySecretValue0123456789")

            # Redaction verified in ring buffer
            errs = hub.query(level="ERROR", q="Transient")
            self.assertGreater(len(errs), 0)
            for row in errs:
                self.assertNotIn("AIzaSyDummySecretValue", row["message"])
                self.assertIn("[hidden]", row["message"])

            warns = hub.query(level="WARNING")
            self.assertEqual(len(warns), 1)
            self.assertNotIn("SuperSecretPassword", warns[0]["message"])

            # Rotation created backup files
            files = hub.list_files()
            self.assertGreaterEqual(len(files), 2)
            # Redaction verified on disk
            for f in tmp.glob("*.log*"):
                txt = f.read_text(encoding="utf-8")
                self.assertNotIn("sk-test-secret", txt)
                self.assertNotIn("SuperSecretPassword", txt)
                self.assertNotIn("AIzaSyDummySecretValue", txt)
        finally:
            hub.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_stats_includes_real_network_ai_mic_and_tasks(self) -> None:
        stats = token_server.read_stats()
        self.assertIn("network", stats)
        self.assertIn("ai", stats)
        self.assertIn("microphone", stats)
        self.assertIn("active_tasks", stats)
        self.assertIn("online", stats["network"])
        self.assertIn("agentStatus", stats["ai"])

    def test_diagnostics_and_wake_http_routes(self) -> None:
        from aiohttp.test_utils import TestClient, TestServer

        tmp = Path(tempfile.mkdtemp())
        prev_disable = os.environ.get("NOVA_DISABLE_WAKE_HW")
        prev_dev = os.environ.get("NOVA_ALLOW_DEV_NO_AUTH")
        os.environ["NOVA_DISABLE_WAKE_HW"] = "1"
        os.environ["NOVA_ALLOW_DEV_NO_AUTH"] = "1"

        async def _run():
            engine = wake_engine.WakeActivationEngine(data_dir=tmp)
            app = token_server.build_app()
            with mock.patch.object(token_server, "WAKE_ENGINE", engine):
                async with TestClient(TestServer(app)) as client:
                    # Wake state defaults to double-clap offline
                    r = await client.get("/wake/state")
                    self.assertEqual(r.status, 200)
                    data = await r.json()
                    self.assertTrue(data["ok"])
                    self.assertTrue(data["offlineOnly"])
                    self.assertEqual(data["config"]["clap_mode"], "double")

                    # Update config + handoff + test trigger
                    r2 = await client.post("/wake/config", json={"clap_mode": "single", "activation_sound": False})
                    self.assertEqual(r2.status, 200)
                    self.assertEqual((await r2.json())["config"]["clap_mode"], "single")

                    r3 = await client.post("/wake/test", json={"trigger": "single_clap", "command": "open VS Code"})
                    self.assertEqual(r3.status, 200)
                    self.assertEqual((await r3.json())["event"]["command"], "open VS Code")

                    r4 = await client.get("/wake/history")
                    self.assertEqual(r4.status, 200)
                    self.assertGreaterEqual(len((await r4.json())["history"]), 1)

                    r5 = await client.get("/diagnostics/logs?limit=20")
                    self.assertEqual(r5.status, 200)
                    self.assertTrue((await r5.json())["ok"])

                    r6 = await client.get("/diagnostics/files")
                    self.assertEqual(r6.status, 200)
                    self.assertTrue((await r6.json())["ok"])

        try:
            asyncio.run(_run())
        finally:
            if prev_disable is None:
                os.environ.pop("NOVA_DISABLE_WAKE_HW", None)
            else:
                os.environ["NOVA_DISABLE_WAKE_HW"] = prev_disable
            if prev_dev is None:
                os.environ.pop("NOVA_ALLOW_DEV_NO_AUTH", None)
            else:
                os.environ["NOVA_ALLOW_DEV_NO_AUTH"] = prev_dev
            shutil.rmtree(tmp, ignore_errors=True)


class TestPhase18OfflineWakeAndClap(unittest.TestCase):
    def test_uninterrupted_wake_command_extraction(self) -> None:
        self.assertEqual(wake_engine.extract_wake_command("Hey Nova, open VS Code"), (True, "open VS Code"))
        self.assertEqual(wake_engine.extract_wake_command("Nova: set a timer for 5 minutes"), (True, "set a timer for 5 minutes"))
        self.assertEqual(wake_engine.extract_wake_command("Hey Nova"), (True, ""))
        self.assertEqual(wake_engine.extract_wake_command("What is the weather?"), (False, ""))

    def test_double_clap_triggers_by_default_and_single_clap_does_not(self) -> None:
        rng = np.random.default_rng(42)
        sr = wake_engine.SAMPLE_RATE
        quiet = lambda s: np.zeros(int(sr * s), dtype=np.float32)

        det = wake_engine.AcousticClapDetector(mode="double", sensitivity=0.6, cooldown_s=2.0)
        # Single clap alone must NOT fire in double-clap default mode
        single_wave = np.concatenate([quiet(0.15), _make_clap_burst(rng, 0.8), quiet(0.45)])
        self.assertEqual(_feed_waveform(det, single_wave), [])

        # Double clap ~280ms apart MUST fire exactly once
        det.reset()
        double_wave = np.concatenate([
            quiet(0.15),
            _make_clap_burst(rng, 0.82),
            quiet(0.25),
            _make_clap_burst(rng, 0.80),
            quiet(0.25),
        ])
        events = _feed_waveform(det, double_wave)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["trigger"], "double_clap")

    def test_single_clap_mode_and_cooldown(self) -> None:
        rng = np.random.default_rng(7)
        sr = wake_engine.SAMPLE_RATE
        quiet = lambda s: np.zeros(int(sr * s), dtype=np.float32)

        det = wake_engine.AcousticClapDetector(mode="single", sensitivity=0.6, cooldown_s=2.0)
        two_claps_close = np.concatenate([
            quiet(0.15),
            _make_clap_burst(rng, 0.8),
            quiet(0.4),
            _make_clap_burst(rng, 0.8),
            quiet(0.25),
        ])
        events = _feed_waveform(det, two_claps_close)
        # Second clap inside 2.0s cooldown must be suppressed
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["trigger"], "single_clap")

    def test_rejects_music_background_noise_typing_and_speaker_echo(self) -> None:
        rng = np.random.default_rng(123)
        sr = wake_engine.SAMPLE_RATE
        quiet = lambda s: np.zeros(int(sr * s), dtype=np.float32)
        det = wake_engine.AcousticClapDetector(mode="single", sensitivity=0.6, cooldown_s=1.0)

        # 1. Steady music / tonal sine wave
        t = np.arange(sr * 1, dtype=np.float32) / sr
        music = 0.45 * np.sin(2 * np.pi * 440.0 * t) + 0.35 * np.sin(2 * np.pi * 220.0 * t)
        self.assertEqual(_feed_waveform(det, music), [])

        # 2. Continuous background noise
        det.reset()
        noise = rng.normal(0.0, 0.08, size=sr).astype(np.float32)
        self.assertEqual(_feed_waveform(det, noise), [])

        # 3. Low-energy rapid typing clicks
        det.reset()
        chunks = [quiet(0.1)]
        for _ in range(6):
            chunks.append(_make_clap_burst(rng, amp=0.14, decay_ms=6.0))
            chunks.append(quiet(0.08))
        self.assertEqual(_feed_waveform(det, np.concatenate(chunks)), [])

        # 4. Speaker-playback ducking suppresses moderate clap while Nova is speaking
        det.reset()
        moderate = np.concatenate([quiet(0.15), _make_clap_burst(rng, amp=0.30), quiet(0.25)])
        self.assertEqual(_feed_waveform(det, moderate, assistant_speaking=True), [])

    def test_privacy_pause_and_handoff_stop_capture(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            seen: list[dict] = []
            engine = wake_engine.WakeActivationEngine(on_wake=seen.append, data_dir=tmp)
            with mock.patch.object(engine, "_open_stream_locked") as open_mock, mock.patch.object(
                engine, "_close_stream_locked"
            ) as close_mock:
                # Simulate stream open on start
                def _fake_open():
                    engine._capturing = True

                def _fake_close():
                    engine._capturing = False

                open_mock.side_effect = _fake_open
                close_mock.side_effect = _fake_close

                engine.start()
                self.assertTrue(engine.state()["capturing"])

                # Handoff to active command listening must stop standby wake capture
                engine.set_handoff("active")
                self.assertFalse(engine.state()["capturing"])

                # Returning to standby resumes capture
                engine.set_handoff("standby")
                self.assertTrue(engine.state()["capturing"])

                # Privacy pause must stop capture immediately
                engine.update_config({"privacy_paused": True})
                self.assertFalse(engine.state()["capturing"])
                self.assertIsNone(engine.process_local_transcript("Hey Nova, open VS Code"))

                # Resume, verify local transcript uninterrupted command fires
                engine.update_config({"privacy_paused": False, "activation_sound": False})
                ev = engine.process_local_transcript("Hey Nova, open VS Code")
                self.assertIsNotNone(ev)
                self.assertEqual(ev["command"], "open VS Code")
                import time as _t

                for _ in range(50):
                    if seen:
                        break
                    _t.sleep(0.01)
                self.assertEqual(len(seen), 1)

                # Explicit stop closes capture permanently
                engine.stop()
                self.assertFalse(engine.state()["capturing"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
