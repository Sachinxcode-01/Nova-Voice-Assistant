"""Focused tests for P2 production polish: updater, redacted diagnostics, signing hooks, privacy, key cleanup."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
NOVA_UI = ROOT / "nova_ui"
for p in (str(ROOT), str(NOVA_UI)):
    if p not in sys.path:
        sys.path.insert(0, p)

import token_server  # noqa: E402


class TestProductionPolish(unittest.TestCase):
    def test_version_tuple_comparison(self) -> None:
        self.assertGreater(
            token_server._parse_version_tuple("v2.2.0"),
            token_server._parse_version_tuple("2.1"),
        )
        self.assertGreater(
            token_server._parse_version_tuple("v2.10"),
            token_server._parse_version_tuple("v2.9.9"),
        )
        self.assertEqual(
            token_server._parse_version_tuple("v2.1"),
            token_server._parse_version_tuple("2.1.0"),
        )

    def test_update_check_picks_exe_asset_and_respects_force(self) -> None:
        fake_resp = mock.MagicMock()
        fake_resp.raise_for_status.return_value = None
        fake_resp.json.return_value = {
            "tag_name": "v9.9.0",
            "name": "Nova 9.9",
            "html_url": "https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/tag/v9.9.0",
            "assets": [
                {"name": "checksums.txt", "browser_download_url": "https://example.com/checksums.txt"},
                {"name": "NovaVoiceAssistant-Setup.exe", "browser_download_url": "https://example.com/Nova-9.9.exe"},
            ],
        }
        prev_cache = dict(token_server._UPDATE_CACHE)
        try:
            token_server._UPDATE_CACHE["at"] = 0.0
            token_server._UPDATE_CACHE["data"] = None
            with mock.patch("httpx.get", return_value=fake_resp) as mocked_get:
                res = token_server._check_latest_release(force=True)
                self.assertTrue(res["ok"])
                self.assertTrue(res["updateAvailable"])
                self.assertEqual(res["latestVersion"], "9.9.0")
                self.assertEqual(res["downloadUrl"], "https://example.com/Nova-9.9.exe")
                self.assertEqual(mocked_get.call_count, 1)

                # Cached call does not hit network again
                token_server._check_latest_release(force=False)
                self.assertEqual(mocked_get.call_count, 1)

                # Forced call bypasses cache
                token_server._check_latest_release(force=True)
                self.assertEqual(mocked_get.call_count, 2)
        finally:
            token_server._UPDATE_CACHE.clear()
            token_server._UPDATE_CACHE.update(prev_cache)

    def test_diagnostics_zip_redacts_secrets(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        prev_data = os.environ.get("NOVA_DATA_DIR")
        prev_db = os.environ.get("NOVA_DB_PATH")
        prev_secret = os.environ.get("NOVA_DIAG_TEST_API_KEY")
        try:
            os.environ["NOVA_DATA_DIR"] = str(tmp)
            os.environ["NOVA_DB_PATH"] = str(tmp / "nova.db")
            os.environ["NOVA_DIAG_TEST_API_KEY"] = "super-secret-diag-key-12345"
            log_dir = tmp / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "agent.log").write_text(
                "Error calling API key sk-or-v1-abcdefghijklmnopqrstuvwxyz\n"
                "User password: MyPassword99\n"
                "Env leak: super-secret-diag-key-12345\n"
                "Your OTP is 739104\n",
                encoding="utf-8",
            )
            payload = token_server._build_diagnostics_zip()
            with zipfile.ZipFile(io.BytesIO(payload), "r") as zf:
                names = set(zf.namelist())
                self.assertIn("summary.json", names)
                self.assertIn("actions_recent.json", names)
                self.assertIn("logs/agent.log", names)

                summary = json.loads(zf.read("summary.json").decode("utf-8"))
                self.assertEqual(summary["appVersion"], token_server.APP_VERSION)
                self.assertNotIn("super-secret-diag-key-12345", json.dumps(summary))

                log_text = zf.read("logs/agent.log").decode("utf-8")
                self.assertNotIn("sk-or-v1-", log_text)
                self.assertNotIn("MyPassword99", log_text)
                self.assertNotIn("super-secret-diag-key-12345", log_text)
                self.assertNotIn("739104", log_text)
                self.assertIn("[hidden]", log_text)
        finally:
            for k, v in (
                ("NOVA_DATA_DIR", prev_data),
                ("NOVA_DB_PATH", prev_db),
                ("NOVA_DIAG_TEST_API_KEY", prev_secret),
            ):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            shutil.rmtree(tmp, ignore_errors=True)

    def test_unused_voice_avatar_keys_cleaned_from_docs_examples_and_vault(self) -> None:
        banned = (
            "SARVAM_API_KEY",
            "DEEPGRAM_API_KEY",
            "CARTESIA_API_KEY",
            "ULTRAVOX_API_KEY",
            "AVATARIO_API_KEY",
            "BEY_API_KEY",
        )
        targets = [
            ROOT / "README.md",
            ROOT / ".env.example",
            ROOT / "SECURITY.md",
            ROOT / "Tools" / "nova" / ".env.example",
            NOVA_UI / "README.md",
            NOVA_UI / "livekit.env.example",
            NOVA_UI / "SECURITY_NOTICE.txt",
            NOVA_UI / "security_vault.py",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for key in banned:
                self.assertNotIn(key, text, f"Found unused key {key} in {path}")

    def test_signing_hooks_and_privacy_route_wired(self) -> None:
        spec_txt = (NOVA_UI / "nova.spec").read_text(encoding="utf-8")
        self.assertIn("NOVA_SIGN_PFX", spec_txt)
        self.assertIn("NOVA_SIGN_THUMBPRINT", spec_txt)
        self.assertIn("_sign_windows_exe", spec_txt)

        iss_txt = (NOVA_UI / "installer.iss").read_text(encoding="utf-8")
        self.assertIn("SignTool=novasign", iss_txt)
        self.assertIn("SignedUninstaller=yes", iss_txt)

        ws_txt = (NOVA_UI / "src" / "components" / "workspace" / "WorkspacePages.tsx").read_text(encoding="utf-8")
        self.assertIn("r() === '/privacy'", ws_txt)
        self.assertIn("Tavily", ws_txt)
        self.assertIn("DuckDuckGo", ws_txt)
        self.assertIn("DPAPI", ws_txt)
        self.assertIn("nova.db", ws_txt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
