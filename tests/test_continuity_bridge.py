# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for the local LAN Cross-Device Continuity Bridge."""

from __future__ import annotations

import asyncio
import base64
import json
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
            "revoke_continuity_device",
            "send_to_phone",
            "get_phone_inbox",
            "send_screenshot_to_phone",
        ):
            self.assertIn(name, agent_src, f"Missing {name} in agent.py")
            self.assertIn(name, instr, f"Missing {name} in prompts.py")

    def test_per_device_token_revocation_leaves_other_device_valid(self) -> None:
        tok_a = self._pair("PhoneA")
        tok_b = self._pair("PhoneB")
        self.assertNotEqual(tok_a, tok_b)

        devs = self.client.get("/api/devices", headers={"Authorization": f"Bearer {tok_a}"}).json()["devices"]
        self.assertEqual(len(devs), 2)
        for d in devs:
            self.assertNotIn("token_hash", d)
        id_a = next(d["id"] for d in devs if d["name"] == "PhoneA")

        self.client.cookies.clear()
        rev = self.client.post(
            "/api/devices/revoke",
            headers={"Authorization": f"Bearer {tok_b}"},
            json={"id": id_a},
        )
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(self.client.get("/api/status", headers={"Authorization": f"Bearer {tok_a}"}).status_code, 401)
        self.assertEqual(self.client.get("/api/status", headers={"Authorization": f"Bearer {tok_b}"}).status_code, 200)

    def test_tls_qr_pwa_and_sse_push(self) -> None:
        # PWA manifest & icon
        man = self.client.get("/manifest.webmanifest")
        self.assertEqual(man.status_code, 200)
        self.assertEqual(man.json()["display"], "standalone")
        self.assertEqual(self.client.get("/icon.svg").status_code, 200)

        # QR pairing info decodes identically with OpenCV
        import cv2
        import numpy as np
        from Tools.qr_svg import qr_matrix

        info = self.bridge.pairing_info(ensure_pin=True)
        self.assertIn("<svg", info["qr_svg"])
        mat = qr_matrix(info["pair_url"])
        img = np.pad(np.array([[0 if x else 255 for x in r] for r in mat], dtype=np.uint8), 4, constant_values=255)
        img = img.repeat(6, axis=0).repeat(6, axis=1)
        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        self.assertEqual(decoded, info["pair_url"])

        # SSE push delivers update event immediately on handoff write
        tok = self._pair("SSEPhone")
        seen: list[str] = []

        def _trigger() -> None:
            import time

            time.sleep(0.15)
            cb.save_handoff_item("pc_to_phone", "text", "ping-sse", source_device="pc")

        import threading

        t = threading.Thread(target=_trigger, daemon=True)
        t.start()
        with self.client.stream("GET", "/api/events", headers={"Authorization": f"Bearer {tok}"}) as resp:
            self.assertEqual(resp.status_code, 200)
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    seen.append(line)
                    if '"handoff"' in line:
                        break
        t.join(timeout=2.0)
        self.assertTrue(any('"handoff"' in s for s in seen))

        # Optional self-signed LAN HTTPS
        tls_dir = self.tmp / "tls"
        with mock.patch.dict(os.environ, {"NOVA_CONTINUITY_TLS_DIR": str(tls_dir)}):
            tls_bridge = cb.ContinuityBridge()
            tls_info = tls_bridge.start(host="127.0.0.1", port=0, use_tls=True)
            try:
                self.assertTrue(tls_info["tls"])
                self.assertTrue(tls_info["url"].startswith("https://"))
                with httpx.Client(base_url=tls_info["url"], verify=False, timeout=5.0) as sc:
                    h = sc.get("/api/health")
                    self.assertEqual(h.status_code, 200)
                    self.assertTrue(h.json()["tls"])
                    pr = sc.post("/api/pair", json={"pin": tls_info["pin"], "device_name": "TLSPhone"})
                    self.assertEqual(pr.status_code, 200)
                    self.assertIn("Secure", pr.headers.get("set-cookie", ""))
            finally:
                tls_bridge.stop()

    def test_telegram_shared_commands_and_routine_volume_kwarg(self) -> None:
        from Tools import companion_tools, power_tools

        tg = power_tools.TelegramPhoneBridge()
        self.assertIn("Blocked", tg._handle_command("/clip OTP is 987654"))
        self.assertIn("Queued URL", tg._handle_command("/url https://example.com/tg"))
        self.assertIn("example.com/tg", tg._handle_command("/inbox"))
        with mock.patch("Tools.time_volume_bright.control_system_volume", new=mock.AsyncMock(return_value="ok")) as m_vol:
            tg._handle_command("/vol 35")
            m_vol.assert_awaited_once_with(volume_level=35)

        # Verify routine volume step fix (#1)
        import json

        asyncio.run(companion_tools.save_routine("quiet", json.dumps([{"action": "volume", "value": "25"}])))
        from safety_gate import get_mode, set_mode

        prev = get_mode()
        try:
            set_mode("background")
            with mock.patch("Tools.time_volume_bright.control_system_volume", new=mock.AsyncMock(return_value="vol 25")) as m_rvol:
                out = asyncio.run(companion_tools.run_routine("quiet"))
                self.assertIn("vol 25", out)
                m_rvol.assert_awaited_once_with(volume_level=25)
        finally:
            set_mode(prev)

    def test_cross_process_runtime_sync_and_instant_router_shortcuts(self) -> None:
        import instant_router
        import time

        # Simulate another live process owning the continuity bridge via nova.db.
        other_pid = os.getpid() + 100_000
        with mock.patch("Tools.continuity_bridge.psutil.pid_exists", return_value=True):
            cb._write_runtime_state(
                url="http://192.168.1.99:8790",
                port=8790,
                use_tls=False,
                pin="654321",
                pin_expires=time.time() + 120.0,
            )
            # Patch stored pid to simulate a distinct running process.
            raw = json.loads(cb.kv_get(cb._RUNTIME_KV_KEY, "{}") or "{}")
            raw["pid"] = other_pid
            cb.kv_set(cb._RUNTIME_KV_KEY, json.dumps(raw))

            fresh = cb.ContinuityBridge()
            info = fresh.pairing_info(ensure_pin=False)
            self.assertTrue(info["running"])
            self.assertTrue(info["external"])
            self.assertEqual(info["owner_pid"], other_pid)
            self.assertEqual(info["pin"], "654321")
            self.assertIn("<svg", info["qr_svg"])

            start_info = fresh.start(host="127.0.0.1", port=0)
            self.assertTrue(start_info["already_running"])
            self.assertTrue(start_info["external"])
            self.assertIn(str(other_pid), fresh.stop())

        # Dead PID is cleared automatically.
        with mock.patch("Tools.continuity_bridge.psutil.pid_exists", return_value=False):
            self.assertIsNone(cb._load_remote_runtime())
            self.assertEqual(cb.kv_get(cb._RUNTIME_KV_KEY, ""), "")

        # Instant router shortcuts execute zero-LLM continuity actions.
        self.assertEqual(instant_router.match("start continuity").kind, "continuity_start")
        self.assertEqual(instant_router.match("stop continuity bridge").kind, "continuity_stop")
        self.assertEqual(instant_router.match("check phone inbox").kind, "continuity_inbox")
        self.assertEqual(instant_router.match("send screenshot to phone").kind, "continuity_screenshot")
        self.assertEqual(instant_router.match("open phone link").kind, "continuity_open_url")

        cb.save_handoff_item("phone_to_pc", "url", "https://example.org/handoff", source_device="phone")
        with mock.patch("webbrowser.open_new_tab") as m_open:
            handled, reply = asyncio.run(instant_router.execute_instant("open phone link"))
        self.assertTrue(handled)
        self.assertIn("https://example.org/handoff", reply)
        m_open.assert_called_once_with("https://example.org/handoff")


if __name__ == "__main__":
    unittest.main(verbosity=2)
