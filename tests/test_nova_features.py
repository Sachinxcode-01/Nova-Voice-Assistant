# ruff: noqa: E402 — sys.path must include repo root before importing Tools/instant_router
"""Unit tests for Nova's flat Tools/ modules, Hinglish instant router, and Leda voice lock."""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import instant_router
from Tools import (
    cloud_router,
    memory_bank,
    nova_store,
    pilot_runner,
    reminder,
    security_recon,
    send_email,
)


class TestStoreAndRedaction(unittest.TestCase):
    def test_redacts_secrets_and_preserves_safe_text(self) -> None:
        os.environ["NOVA_TEST_SECRET_KEY"] = "super-secret-token-value-999"
        try:
            self.assertNotIn("sk-or-", nova_store.redact("key sk-or-v1-abcdefghijklmnopqrstuvwx end"))
            self.assertNotIn("nvapi-", nova_store.redact("nvapi-AbCdEfGhIjKlMnOpQrStUvWx12"))
            self.assertNotIn("482913", nova_store.redact("Your OTP is 482913, valid 10 minutes"))
            self.assertNotIn("hunter2", nova_store.redact("my password: hunter2!"))
            self.assertNotIn("4111", nova_store.redact("card 4111 1111 1111 1111 exp"))
            self.assertNotIn("super-secret-token-value-999", nova_store.redact("leaked super-secret-token-value-999"))
            safe = "Meeting at 10:30 on 21 December 2026 in Pune"
            self.assertEqual(nova_store.redact(safe), safe)
        finally:
            os.environ.pop("NOVA_TEST_SECRET_KEY", None)

    def test_echo_filter(self) -> None:
        nova_store.remember_said("I have turned the volume down to forty percent for you right now")
        self.assertTrue(nova_store.is_own_echo("turned the volume down to forty percent"))
        self.assertFalse(nova_store.is_own_echo("open chrome and search weather in pune"))


class TestMemoryAndReminders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = os.path.join(self.tmp, "test_nova.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_memory_remember_recall_forget_and_secret_block(self) -> None:
        res_block = asyncio.run(memory_bank.remember_fact("my password: secret123"))
        self.assertIn("nahi karta", res_block)

        res_ok = asyncio.run(memory_bank.remember_fact("Mera office Pune mein hai"))
        self.assertIn("yaad rakh", res_ok)
        self.assertIn("Pune", asyncio.run(memory_bank.recall_facts()))

        res_del = asyncio.run(memory_bank.forget_fact("Pune"))
        self.assertIn("hata di", res_del)
        self.assertNotIn("Pune", asyncio.run(memory_bank.recall_facts()))

    def test_persistent_reminder_lifecycle(self) -> None:
        msg = asyncio.run(reminder.set_reminder("Call Mom", time_duration="10 minutes"))
        self.assertIn("Call Mom", msg)
        listed = asyncio.run(reminder.view_reminders())
        self.assertIn("Call Mom", listed)
        cancelled = asyncio.run(reminder.cancel_reminder("Mom"))
        self.assertIn("cancel", cancelled)

        with nova_store.connect() as con:
            con.execute(
                "INSERT INTO reminders (due, text, done, created_ts) VALUES (1.0, 'Past due', 0, 0.0)"
            )
        first = reminder.pop_due_reminders()
        second = reminder.pop_due_reminders()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0][1], "Past due")
        self.assertEqual(second, [])


class TestRouterPilotScopeAndNaming(unittest.TestCase):
    def test_provider_status_exposes_no_secrets_and_locks_leda(self) -> None:
        status = cloud_router.provider_status()
        self.assertEqual(status["voice_locked"], "Leda")
        for val in status["llm"].values():
            self.assertIsInstance(val, bool)

    def test_pilot_parser(self) -> None:
        self.assertEqual(pilot_runner._parse_pilot_line('open "Calculator"'), ("open", {"text": "Calculator"}))
        self.assertEqual(pilot_runner._parse_pilot_line('click "Equals"'), ("click", {"text": "Equals"}))
        self.assertEqual(pilot_runner._parse_pilot_line('type "12+30="'), ("type", {"text": "12+30="}))
        self.assertEqual(pilot_runner._parse_pilot_line("press ctrl+t"), ("press", {"keys": "ctrl+t"}))
        self.assertEqual(pilot_runner._parse_pilot_line("scroll up"), ("scroll", {"direction": "up"}))
        self.assertEqual(pilot_runner._parse_pilot_line("wait 9999"), ("wait", {"ms": 3000}))
        self.assertEqual(pilot_runner._parse_pilot_line('done "42"'), ("done", {"text": "42"}))
        self.assertIsNone(pilot_runner._parse_pilot_line("random chatter"))

    def test_security_recon_scope_leash(self) -> None:
        session = {
            "program": "demo",
            "in_scope": ["*.example.com", "api.demo.in"],
            "out_of_scope": ["admin.example.com"],
        }
        self.assertTrue(security_recon.is_in_scope("app.example.com", session))
        self.assertTrue(security_recon.is_in_scope("https://api.demo.in/v1", session))
        self.assertFalse(security_recon.is_in_scope("admin.example.com", session))
        self.assertFalse(security_recon.is_in_scope("evil.com", session))

    def test_draft_email_never_sends_without_confirm(self) -> None:
        msg = asyncio.run(send_email.draft_email("test@example.com", "Hi", "Hello"))
        self.assertIn("abhi send NAHI hua", msg)
        self.assertTrue(send_email.has_pending_draft())
        cancelled = send_email.confirm_pending_draft(False)
        self.assertIn("cancel", cancelled)
        self.assertFalse(send_email.has_pending_draft())

    def test_hinglish_instant_router(self) -> None:
        self.assertEqual(instant_router.match("time kya hai").kind, "say")
        self.assertEqual(instant_router.match("aaj kya tarikh hai").kind, "say")
        self.assertEqual(instant_router.match("pc lock karo").kind, "lock")
        self.assertEqual(instant_router.match("awaaz badhao").amount, 0xAF)
        self.assertEqual(instant_router.match("peeche jao").value, "alt+left")
        self.assertEqual(instant_router.match("agla gaana").amount, 0xB0)

    def test_no_openultron_folder_or_imports_in_tools(self) -> None:
        self.assertFalse((ROOT / "Tools" / "openultron").exists())
        for py in (ROOT / "Tools").glob("*.py"):
            txt = py.read_text(encoding="utf-8")
            self.assertNotIn("openultron", txt.lower(), f"Found openultron ref in {py.name}")

    def test_single_voice_lock_in_ui_files(self) -> None:
        banned = ("Charon", "Aoede", "Kore", "Puck", "Fenrir", "Zephyr", "Orus", "KOKORO_VOICES")
        for rel in (
            "nova_ui/src/components/voice/SettingsDrawer.tsx",
            "nova_ui/src/components/voice/UltronTour.tsx",
            "nova_ui/src/components/workspace/WorkspacePages.tsx",
            "nova_ui/src/types/ultron.ts",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            for name in banned:
                self.assertNotIn(name, text, f"Found removed voice '{name}' in {rel}")
        self.assertIn('_LOCKED_GEMINI_VOICE = "Leda"', (ROOT / "agent.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
