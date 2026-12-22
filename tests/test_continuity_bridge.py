# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for the local LAN Cross-Device Continuity Bridge."""

from __future__ import annotations

import asyncio
import base64
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import continuity_bridge as cb
from prompts import build_agent_instruction


class TestContinuityBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_env = {
            k: os.environ.get(k)
            for k in ("NOVA_DB_PATH", "NOVA_CONTINUITY_FILES_DIR", "NOVA_CONTINUITY_HOST")
        }
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        os.environ["NOVA_CONTINUITY_FILES_DIR"] = str(self.tmp / "files")
        os.environ["NOVA_CONTINUITY_HOST"] = "127.0.0.1"
        self.bridge = cb.ContinuityBridge()
        self.info = self.bridge.start(host="127.0.0.1", port=0)
        self.base = f"http://127.0.0.1:{self.info['port']}"
        self.client = httpx.Client(base_url=self.base, timeout=10.0)

    def tearDown(self) -> None:
        self.client.close()
        self.bridge.stop()
        for k, v in self.prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _pair(self, device_name: str = "TestPhone") -> str:
        pin = self.bridge.generate_pin()
        resp = self.client.post("/api/pair", json={"pin": pin, "device_name": device_name})
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("HttpOnly", resp.headers.get("set-cookie", ""))
        self.assertIn("SameSite=Strict", resp.headers.get("set-cookie", ""))
        return str(data["token"])

    def test_ui_health_auth_pin_lockout_and_csrf(self) -> None:
        root = self.client.get("/")
        self.assertEqual(root.status_code, 200)
        self.assertIn("Nova Continuity", root.text)
        self.assertNotIn(cb._get_or_create_token(), root.text)

        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/status").status_code, 401)

        # Bad Origin rejected for CSRF safety.
        csrf = self.client.post(
            "/api/pair",
            json={"pin": "000000"},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(csrf.status_code, 403)

        # PIN locks out after 5 wrong tries.
        pin = self.bridge.generate_pin()
        wrong = "000000" if pin != "000000" else "999999"
        for _ in range(5):
            r = self.client.post("/api/pair", json={"pin": wrong})
            self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.post("/api/pair", json={"pin": pin}).status_code, 403)

        # Valid pair works, consumes PIN, and token rotation revokes old token.
        fresh_pin = self.bridge.generate_pin()
        ok = self.client.post("/api/pair", json={"pin": fresh_pin, "device_name": "Pixel"})
        self.assertEqual(ok.status_code, 200)
        old_token = ok.json()["token"]
        self.assertEqual(self.client.post("/api/pair", json={"pin": fresh_pin}).status_code, 403)

        hdr = {"Authorization": f"Bearer {old_token}"}
        self.assertEqual(self.client.get("/api/status", headers=hdr).status_code, 200)
        self.assertEqual(len(self.client.get("/api/devices", headers=hdr).json()["devices"]), 1)

        self.client.cookies.clear()
        cb._get_or_create_token(rotate=True)
        self.assertEqual(self.client.get("/api/status", headers=hdr).status_code, 401)

    def test_clipboard_blocks_secrets_and_syncs_safe_text(self) -> None:
        token = self._pair()
        hdr = {"Authorization": f"Bearer {token}"}

        bad = self.client.post("/api/clipboard", headers=hdr, json={"text": "Your OTP is 492817"})
        self.assertEqual(bad.status_code, 400)

        with mock.patch("pyperclip.copy") as m_copy:
            good = self.client.post("/api/clipboard", headers=hdr, json={"text": "https://example.com/docs"})
        self.assertEqual(good.status_code, 200)
        self.assertTrue(good.json()["saved"])
        m_copy.assert_called_once_with("https://example.com/docs")

        items = self.client.get("/api/clipboard", headers=hdr).json()["items"]
        self.assertTrue(any("example.com/docs" in it["content"] for it in items))

    def test_handoff_url_note_and_file_transfer_roundtrip(self) -> None:
        token = self._pair()
        hdr = {"Authorization": f"Bearer {token}"}

        # Blocks unsafe URL scheme & secrets.
        bad_url = self.client.post("/api/handoff", headers=hdr, json={"kind": "url", "content": "javascript:alert(1)"})
        self.assertEqual(bad_url.status_code, 400)
        bad_sec = self.client.post("/api/handoff", headers=hdr, json={"kind": "text", "content": "password: MySecretPassword1!"})
        self.assertEqual(bad_sec.status_code, 400)

        with mock.patch("webbrowser.open_new_tab") as m_open:
            ok_url = self.client.post(
                "/api/handoff",
                headers=hdr,
                json={"kind": "url", "content": "https://github.com/example/repo", "open_now": True},
            )
        self.assertEqual(ok_url.status_code, 200)
        self.assertTrue(ok_url.json()["opened"])
        m_open.assert_called_once_with("https://github.com/example/repo")

        # File upload sanitizes path traversal and downloads cleanly by id only.
        raw_bytes = b"hello continuity file"
        up = self.client.post(
            "/api/handoff/file",
            headers=hdr,
            json={
                "filename": "../../evil/notes.txt",
                "mime": "text/plain",
                "data_b64": base64.b64encode(raw_bytes).decode("ascii"),
            },
        )
        self.assertEqual(up.status_code, 200, up.text)
        item = up.json()["item"]
        self.assertEqual(item["content"], "notes.txt")
        self.assertEqual(item["size"], len(raw_bytes))

        dl = self.client.get(item["download_url"], headers=hdr)
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.content, raw_bytes)
        self.assertEqual(dl.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(self.client.get("/api/handoff/file/999999", headers=hdr).status_code, 404)

        inbox = asyncio.run(cb.get_phone_inbox(5))
        self.assertIn("notes.txt", inbox)

    def test_screenshot_privacy_shield_blocks_sensitive_window(self) -> None:
        token = self._pair()
        hdr = {"Authorization": f"Bearer {token}"}
        with mock.patch.object(cb, "_get_active_window_title", return_value="1Password Vault - Chrome"):
            res = self.client.post("/api/screenshot", headers=hdr, json={})
        self.assertEqual(res.status_code, 403)
        self.assertTrue(res.json()["privacy_blocked"])

    def test_control_confirm_and_dry_run_safety(self) -> None:
        from safety_gate import get_mode, set_mode

        token = self._pair()
        hdr = {"Authorization": f"Bearer {token}"}

        prev = get_mode()
        try:
            set_mode("background")
            # Destructive power requires explicit confirmation.
            need_c = self.client.post("/api/control", headers=hdr, json={"action": "power", "value": "shutdown"})
            self.assertEqual(need_c.status_code, 409)
            self.assertTrue(need_c.json()["needs_confirm"])

            set_mode("dry-run")
            dr = self.client.post("/api/control", headers=hdr, json={"action": "volume", "value": 40})
            self.assertEqual(dr.status_code, 200)
            self.assertTrue(dr.json()["dry_run"])
        finally:
            set_mode(prev)

        with mock.patch("safety_gate.safety_gate.trigger_abort") as m_abort:
            ab = self.client.post("/api/control", headers=hdr, json={"action": "abort"})
        self.assertEqual(ab.status_code, 200)
        m_abort.assert_called_once()

    def test_voice_tools_and_wiring(self) -> None:
        sent_url = asyncio.run(cb.send_to_phone("url", "https://nova.local/docs"))
        self.assertIn("Sent URL", sent_url)
        self.assertIn("Blocked", asyncio.run(cb.send_to_phone("clipboard", "OTP is 123456")))

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        instr = build_agent_instruction("")
        for name in (
            "start_continuity_bridge",
            "stop_continuity_bridge",
            "continuity_bridge_status",
            "pair_continuity_device",
            "send_to_phone",
            "get_phone_inbox",
            "send_screenshot_to_phone",
        ):
            self.assertIn(name, agent_src, f"Missing {name} in agent.py")
            self.assertIn(name, instr, f"Missing {name} in prompts.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
