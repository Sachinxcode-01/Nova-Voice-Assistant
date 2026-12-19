"""Focused dry-run tests for the safety gate and instant router.

Run with: python tests/test_dry_run.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import instant_router
import safety_gate


class TestSafetyDryRun(unittest.TestCase):
    def setUp(self) -> None:
        safety_gate.safety_gate.mode = "background"
        safety_gate.safety_gate.arm_task()

    def test_guard_blocks_in_dry_run(self) -> None:
        safety_gate.safety_gate.mode = "dry-run"

        async def main() -> None:
            msg = await safety_gate.guard_action("send_email", "Send email to a@b.com: hi")
            self.assertIsNotNone(msg)
            assert msg is not None
            self.assertIn("blocked", msg.lower())
            self.assertIn("dry-run", msg.lower())

        asyncio.run(main())

    def test_require_confirmation_false_in_dry_run(self) -> None:
        safety_gate.safety_gate.mode = "dry-run"

        async def main() -> None:
            ok = await safety_gate.require_confirmation("send_email", "test")
            self.assertFalse(ok)

        asyncio.run(main())

    def test_guard_blocks_in_guide_mode(self) -> None:
        safety_gate.safety_gate.mode = "guide"

        async def main() -> None:
            msg = await safety_gate.guard_action("delete_item", "Delete foo")
            self.assertIsNotNone(msg)
            assert msg is not None
            self.assertIn("guide", msg.lower())

        asyncio.run(main())

    def test_guard_auto_approves_when_env_set(self) -> None:
        safety_gate.safety_gate.mode = "background"
        os.environ["NOVA_SAFETY_AUTO_APPROVE"] = "1"
        try:

            async def main() -> None:
                msg = await safety_gate.guard_action("send_email", "Send email to a@b.com: hi")
                self.assertIsNone(msg)

            asyncio.run(main())
        finally:
            os.environ.pop("NOVA_SAFETY_AUTO_APPROVE", None)

    def test_state_dict_has_mode(self) -> None:
        self.assertIn("mode", safety_gate.safety_gate.state_dict())


class TestInstantRouter(unittest.TestCase):
    def setUp(self) -> None:
        instant_router.reset_memory()

    def test_match_scroll(self) -> None:
        action = instant_router.match("scroll down")
        self.assertIsNotNone(action)
        assert action is not None
        self.assertEqual(action.kind, "scroll")
        self.assertEqual(action.value, "down")
        self.assertEqual(action.amount, 3)

    def test_match_scroll_amount(self) -> None:
        action = instant_router.match("scroll up 2")
        self.assertIsNotNone(action)
        assert action is not None
        self.assertEqual(action.kind, "scroll")
        self.assertEqual(action.value, "up")
        self.assertEqual(action.amount, 2)

    def test_looks_instant_true(self) -> None:
        self.assertTrue(instant_router.looks_instant("open chrome"))

    def test_looks_instant_false(self) -> None:
        self.assertFalse(instant_router.looks_instant("what is the weather"))

    def test_repeat_within_window(self) -> None:
        action = instant_router.match("scroll down")
        assert action is not None
        instant_router.remember_scroll(action.value, action.amount, now=100.0)
        again = instant_router.match("again", now=105.0)
        self.assertIsNotNone(again)
        assert again is not None
        self.assertEqual(again.kind, "scroll")
        self.assertEqual(again.amount, 3)

    def test_repeat_expired(self) -> None:
        action = instant_router.match("scroll down")
        assert action is not None
        instant_router.remember_scroll(action.value, action.amount, now=100.0)
        expired = instant_router.match("again", now=100.0 + 30)
        self.assertIsNone(expired)

    def test_little_more_half(self) -> None:
        action = instant_router.match("scroll down")
        assert action is not None
        instant_router.remember_scroll(action.value, action.amount, now=100.0)
        more = instant_router.match("a little more", now=101.0)
        self.assertIsNotNone(more)
        assert more is not None
        self.assertEqual(more.amount, 2)

    def test_mode_switch_match(self) -> None:
        action = instant_router.match("switch to drive mode")
        self.assertIsNotNone(action)
        assert action is not None
        self.assertEqual(action.kind, "mode")
        self.assertEqual(action.value, "drive")

    def test_execute_mode_switch(self) -> None:
        async def main() -> None:
            handled, reply = await instant_router.execute_instant("switch to background mode")
            self.assertTrue(handled)
            self.assertIn("background", reply)
            self.assertEqual(safety_gate.get_mode(), "background")

        asyncio.run(main())

    def test_execute_non_instant(self) -> None:
        async def main() -> None:
            handled, reply = await instant_router.execute_instant("what is the weather")
            self.assertFalse(handled)
            self.assertEqual(reply, "")

        asyncio.run(main())

    def test_reset_memory(self) -> None:
        action = instant_router.match("scroll down")
        assert action is not None
        instant_router.remember_scroll(action.value, action.amount, now=100.0)
        instant_router.reset_memory()
        self.assertIsNone(instant_router.match("again", now=101.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
