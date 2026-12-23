# ruff: noqa: E402
"""Unit tests for Tools/remote_bridge.py and safety_gate remote approval flows."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import safety_gate as sg
from Tools import remote_bridge as rb


class TestRemoteBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_remote_test_"))
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "NOVA_DB_PATH": str(self.tmp / "nova.db"),
                "TELEGRAM_BOT_TOKEN": "123456:TESTTOKEN_SECRET_VALUE",
                "TELEGRAM_OWNER_ID": "99887766",
                "WHATSAPP_OWNER_NUMBER": "+91 98765-43210",
                "WHATSAPP_APP_SECRET": "wa_hmac_secret_123",
            },
            clear=False,
        )
        self.env_patch.start()
        self.bridge = rb.RemoteBridge()

    def tearDown(self) -> None:
        self.env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_risk_classification(self) -> None:
        for high_risk in ("shutdown", "restart", "lock_pc", "delete_file", "run_terminal", "send_file"):
            self.assertEqual(sg.classify_remote_risk(high_risk), "APPROVAL_REQUIRED")
        for allowed in ("screenshot", "webcam", "status", "open_app"):
            self.assertEqual(sg.classify_remote_risk(allowed), "ALLOWED")

    def test_owner_whitelist(self) -> None:
        self.assertTrue(self.bridge._is_tg_owner("99887766"))
        self.assertFalse(self.bridge._is_tg_owner("11112222"))
        self.assertTrue(self.bridge._is_wa_owner("+919876543210"))
        self.assertTrue(self.bridge._is_wa_owner("91 98765 43210"))
        self.assertFalse(self.bridge._is_wa_owner("919999999999"))

    def test_find_user_file_size_and_traversal_guards(self) -> None:
        docs = self.tmp / "Documents"
        docs.mkdir()
        small = docs / "report.pdf"
        small.write_bytes(b"hello pdf")
        big = docs / "huge.bin"
        with big.open("wb") as fh:
            fh.seek(rb.MAX_FILE_BYTES + 1024)
            fh.write(b"x")

        found, err = rb.find_user_file("report.pdf", roots=[docs])
        self.assertEqual(found, small.resolve())
        self.assertEqual(err, "")

        # Traversal blocked
        bad, err_bad = rb.find_user_file("../secret.txt", roots=[docs])
        self.assertIsNone(bad)
        self.assertIn("Blocked", err_bad)

        # Oversize blocked
        too_big, err_big = rb.find_user_file("huge.bin", roots=[docs])
        self.assertIsNone(too_big)
        self.assertIn("45 MB", err_big)

    def test_whatsapp_hmac_signature(self) -> None:
        body = b'{"entry":[]}'
        sig = "sha256=" + hmac.new(b"wa_hmac_secret_123", body, hashlib.sha256).hexdigest()
        self.assertTrue(rb.verify_whatsapp_signature(body, sig))
        self.assertFalse(rb.verify_whatsapp_signature(body, "sha256=deadbeef"))

    def test_audit_redacts_secrets_and_masks_sender(self) -> None:
        entry = rb.record_audit("telegram", "99887766", "cmd", "ok", "token=123456:TESTTOKEN_SECRET_VALUE")
        self.assertNotIn("TESTTOKEN_SECRET_VALUE", entry["detail"])
        self.assertNotEqual(entry["sender"], "99887766")
        logs = rb.get_audit_logs(5)
        self.assertEqual(len(logs), 1)

    def test_whatsapp_4digit_otp_and_telegram_button_approval(self) -> None:
        gate = sg.SafetyGate()

        # WhatsApp OTP approve
        req_wa = gate.create_remote_approval("lock_pc", "Lock PC", channel="whatsapp", owner_key="919876543210")
        self.assertEqual(len(req_wa["otp"]), 4)
        self.assertTrue(req_wa["otp"].isdigit())
        self.assertIsNone(gate.resolve_remote_approval(code="0000" if req_wa["otp"] != "0000" else "9999", channel="whatsapp", owner_key="919876543210"))
        resolved_wa = gate.resolve_remote_approval(code=req_wa["otp"], channel="whatsapp", owner_key="919876543210")
        self.assertIsNotNone(resolved_wa)
        self.assertTrue(resolved_wa["approved"])

        # Telegram inline Deny button
        req_tg = gate.create_remote_approval("shutdown", "Shutdown PC", channel="telegram", owner_key="99887766")
        resolved_tg = gate.resolve_remote_approval(req_tg["id"], approved=False, channel="telegram", owner_key="99887766")
        self.assertIsNotNone(resolved_tg)
        self.assertFalse(resolved_tg["approved"])

    def test_unauthorized_whatsapp_webhook_silently_ignored(self) -> None:
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {"from": "910000000000", "type": "text", "text": {"body": "shutdown"}}
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        res = asyncio.run(self.bridge.handle_whatsapp_webhook(payload))
        self.assertEqual(res["processed"], 0)
        logs = rb.get_audit_logs(5)
        self.assertEqual(logs[0]["status"], "ignored")


if __name__ == "__main__":
    unittest.main()

