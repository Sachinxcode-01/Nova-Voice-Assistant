"""Unit tests for Tools/human_presence.py (#1, #3, #4, #5, #6, #7)."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from Tools import reminder
from Tools.human_presence import (
    HumanPresence,
    detect_repair_needed,
    get_day_rhythm,
    is_day_recap_request,
    is_resume_command,
)
from prompts import build_agent_instruction, build_session_instruction

ROOT = Path(__file__).resolve().parent.parent


class TestHumanPresenceHelpers(unittest.TestCase):
    def test_day_rhythm_shifts_and_yields_at_night(self) -> None:
        self.assertEqual(get_day_rhythm(datetime(2026, 12, 23, 7, 30))[0], "morning")
        self.assertEqual(get_day_rhythm(datetime(2026, 12, 23, 14, 0))[0], "midday")
        self.assertEqual(get_day_rhythm(datetime(2026, 12, 23, 19, 45))[0], "evening")
        self.assertEqual(get_day_rhythm(datetime(2026, 12, 23, 22, 15))[0], "")
        self.assertEqual(get_day_rhythm(datetime(2026, 12, 23, 2, 0))[0], "")

    def test_resume_command_multilingual(self) -> None:
        self.assertTrue(is_resume_command("go on"))
        self.assertTrue(is_resume_command("Sorry, continue please"))
        self.assertTrue(is_resume_command("Where were we?"))
        self.assertTrue(is_resume_command("Aage bolo"))
        self.assertTrue(is_resume_command("आगे बोलो"))
        self.assertTrue(is_resume_command("ಮುಂದುವರಿಸಿ"))
        self.assertFalse(is_resume_command("Open Chrome"))

    def test_repair_detection_multilingual(self) -> None:
        self.assertTrue(detect_repair_needed("You're not listening to me"))
        self.assertTrue(detect_repair_needed("That's not what I asked"))
        self.assertTrue(detect_repair_needed("Tum sun nahi rahe ho"))
        self.assertTrue(detect_repair_needed("गलत समझे तुम"))
        self.assertTrue(detect_repair_needed("Sariyagi kelu"))
        self.assertTrue(detect_repair_needed("ನಾನು ಅದು ಹೇಳಿಲ್ಲ"))
        self.assertFalse(detect_repair_needed("Please search Python docs"))

    def test_day_recap_request_multilingual(self) -> None:
        self.assertTrue(is_day_recap_request("How was my day?"))
        self.assertTrue(is_day_recap_request("Aaj ka din kaisa raha"))
        self.assertTrue(is_day_recap_request("ಇವತ್ತಿನ ದಿನ ಹೇಗಿತ್ತು"))
        self.assertFalse(is_day_recap_request("What is the weather?"))


class TestHumanPresenceState(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_mem = os.environ.get("NOVA_MEMORY_PATH")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "presence.db")
        os.environ["NOVA_MEMORY_PATH"] = str(self.tmp / "memory.json")

    def tearDown(self) -> None:
        for k, v in (
            ("NOVA_DB_PATH", self.prev_db),
            ("NOVA_MEMORY_PATH", self.prev_mem),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_greetings_reconnect_morning_evening_and_away_long(self) -> None:
        hp = HumanPresence(persist=True)
        t_morning = datetime(2026, 12, 23, 8, 0)
        # First ever
        kind, _ = hp.build_greeting_context(t_morning)
        self.assertEqual(kind, "first_ever")

        # Reconnect (< 2 min)
        hp.record_seen(t_morning.timestamp(), force=True)
        kind, hint = hp.build_greeting_context(datetime(2026, 12, 23, 8, 1))
        self.assertEqual(kind, "reconnect")
        self.assertIn("reconnected", hint.lower())

        # First morning after yesterday
        hp.record_seen(datetime(2026, 12, 22, 21, 0).timestamp(), force=True)
        kind, _ = hp.build_greeting_context(datetime(2026, 12, 23, 7, 30))
        self.assertEqual(kind, "first_morning")

        # Evening after gap
        hp.mark_greeted(datetime(2026, 12, 23, 8, 0))
        hp.record_seen(datetime(2026, 12, 23, 15, 0).timestamp(), force=True)
        kind, _ = hp.build_greeting_context(datetime(2026, 12, 23, 19, 30))
        self.assertEqual(kind, "evening")

        # Away >= 24h
        hp.record_seen(datetime(2026, 12, 20, 12, 0).timestamp(), force=True)
        kind, hint = hp.build_greeting_context(datetime(2026, 12, 23, 12, 0))
        self.assertEqual(kind, "away_long")
        self.assertIn("day", hint.lower())

    def test_interrupted_reply_resume_and_expiry(self) -> None:
        hp = HumanPresence(persist=False)
        hp.record_interrupted_reply("So the main reason that bug happens is", now=1000.0)
        self.assertEqual(
            hp.consume_interrupted_reply(now=1030.0),
            "So the main reason that bug happens is",
        )
        # Consumed once
        self.assertIsNone(hp.consume_interrupted_reply(now=1035.0))
        # Expired after 5 min
        hp.record_interrupted_reply("Second interrupted thought here", now=2000.0)
        self.assertIsNone(hp.consume_interrupted_reply(now=2400.0))

    def test_daily_mood_and_end_of_day_recap_with_reminders(self) -> None:
        hp = HumanPresence(persist=True)
        dt_ev = datetime(2026, 12, 23, 21, 45)
        self.assertFalse(hp.should_offer_auto_recap(dt_ev))

        hp.record_daily_mood("stressed", dt=dt_ev)
        hp.record_daily_mood("stressed", dt=dt_ev)
        hp.record_daily_mood("happy", dt=dt_ev)
        self.assertTrue(hp.should_offer_auto_recap(dt_ev))
        self.assertFalse(hp.should_offer_auto_recap(datetime(2026, 12, 23, 14, 0)))

        reminder.record_reminder_history(
            "rem_1", "Stretch break", status="triggered", event_ts=dt_ev.timestamp()
        )
        ctx = hp.build_day_recap_context(dt_ev)
        self.assertIn("stressed (2x)", ctx)
        self.assertIn("completed/triggered = 1", ctx)

        hp.mark_recap_done(dt_ev)
        self.assertFalse(hp.should_offer_auto_recap(dt_ev))

    def test_vibe_notes_persist_redact_and_block(self) -> None:
        hp1 = HumanPresence(persist=True)
        self.assertIsNone(hp1.capture_vibe_note("Call me password: secretValue99"))
        saved = hp1.capture_vibe_note("Don't call me boss, keep it casual")
        self.assertIsNotNone(saved)
        hp1.capture_vibe_note("Remember this joke about the coffee mug")

        hp2 = HumanPresence(persist=True)
        block = hp2.format_presence_block(
            dt=datetime(2026, 12, 23, 19, 0), repair_needed=True
        )
        self.assertIn("REPAIR PRIORITY", block)
        self.assertIn("DAY RHYTHM (evening)", block)
        self.assertIn("coffee mug", block)
        self.assertIn("boss", block)

    def test_prompts_agent_and_token_server_wiring(self) -> None:
        instr = build_agent_instruction(
            "", presence_context="DAY RHYTHM (morning): test"
        )
        self.assertIn("DAY RHYTHM (morning): test", instr)
        session = build_session_instruction()
        self.assertIn("Greeting vibe:", session)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("from Tools.human_presence import", agent_src)
        self.assertIn("[RESUME]", agent_src)
        self.assertIn("[REPAIR]", agent_src)
        self.assertIn("[RECAP]", agent_src)
        self.assertIn("mark_greeted()", agent_src)

        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("presence_context=presence_context", token_src)
        self.assertIn("detect_repair_needed", token_src)
        self.assertIn('"liveCompanion":', token_src)

    def test_multi_day_mood_arc_and_milestones(self) -> None:
        hp = HumanPresence(persist=True)
        # 3 heavy days in a row -> gentle arc warning
        hp.record_daily_mood("stressed", dt=datetime(2026, 12, 20, 20, 0))
        hp.record_daily_mood("sad", dt=datetime(2026, 12, 21, 20, 0))
        hp.record_daily_mood("anxious", dt=datetime(2026, 12, 22, 20, 0))
        trend = hp.get_mood_trend()
        self.assertIsNotNone(trend)
        assert trend is not None
        self.assertIn("3 days in a row", trend)

        # Positive rebound day
        hp.record_daily_mood("happy", dt=datetime(2026, 12, 23, 10, 0))
        rebound = hp.get_mood_trend()
        self.assertIsNotNone(rebound)
        assert rebound is not None
        self.assertIn("bouncing back", rebound)

        # Milestone capture + next-day greeting follow-up + asked mark
        t0 = datetime(2026, 12, 22, 18, 0)
        hp.capture_milestone("I have a big job interview tomorrow", now=t0.timestamp())
        hp.record_seen(t0.timestamp(), force=True)
        self.assertIsNone(hp.get_due_milestone(now=t0.timestamp() + 3600))
        t_next = datetime(2026, 12, 23, 9, 0)
        _, hint = hp.build_greeting_context(t_next)
        self.assertIn("interview", hint.lower())
        hp.mark_greeted(t_next)
        self.assertIsNone(hp.get_due_milestone(now=t_next.timestamp() + 60))

    def test_backchannel_cues_multilingual_rotation_cooldown_and_skip(self) -> None:
        hp = HumanPresence(persist=False)
        # Utility commands never trigger backchannels
        self.assertIsNone(hp.build_backchannel_cue("open chrome", now=1000.0))
        self.assertIsNone(hp.build_backchannel_cue("what time is it", now=1001.0))
        # Short neutral line without long duration skips
        self.assertIsNone(hp.build_backchannel_cue("hey bro", now=1002.0))

        # Longer English story triggers soft backchannel
        c1 = hp.build_backchannel_cue("Today at college we worked on the robot until midnight", mood="neutral", language="en", now=1010.0)
        self.assertIsNotNone(c1)
        assert c1 is not None
        block = hp.format_backchannel_block(now=1012.0)
        self.assertIn("LISTENING CUE", block)
        self.assertIn(c1["phrase"], block)
        # Cooldown skips immediate next turn
        self.assertIsNone(hp.build_backchannel_cue("And then the sensor broke right before the demo", mood="neutral", language="en", now=1018.0))
        # Clear returns True once, then False
        self.assertTrue(hp.clear_backchannel())
        self.assertFalse(hp.clear_backchannel())
        self.assertEqual(hp.format_backchannel_block(now=1019.0), "")

        # After cooldown, rotates to a different phrase
        c2 = hp.build_backchannel_cue("And then the sensor broke right before the demo", mood="neutral", language="en", now=1040.0)
        self.assertIsNotNone(c2)
        assert c2 is not None
        self.assertNotEqual(c1["phrase"], c2["phrase"])

        # Heavy mood triggers even on shorter utterance in Hindi/Kannada scripts
        c_hi = hp.build_backchannel_cue("आज बहुत बुरा लग रहा है", mood="sad", language="hi", now=1100.0)
        self.assertIsNotNone(c_hi)
        assert c_hi is not None
        self.assertEqual(c_hi["lang"], "hi")
        self.assertIn("हम्म", c_hi["phrase"])

        # Neutral Hindi/English tool lookups & quick commands must NOT trigger 'hmm...'
        for cmd in (
            "रिमाइंडर क्या-क्या सेट किया था बता दो मुझको",
            "current score batao mujhko abhi ka",
            "5000 INR ka kitna hota hai dollar mein",
            "कहां मिलेगी मेरे को सिक्स डिजिट पिन",
        ):
            self.assertIsNone(hp.build_backchannel_cue(cmd, mood="neutral", now=1150.0), cmd)

        c_kn = hp.build_backchannel_cue("ಇವತ್ತು ತುಂಬಾ ಬೇಜಾರು ಆಗ್ತಿದೆ", mood="sad", language="kn", now=1200.0)
        self.assertIsNotNone(c_kn)
        assert c_kn is not None
        self.assertEqual(c_kn["lang"], "kn")
        self.assertIn("ಹ್ಮ್", c_kn["phrase"])

        # Env disable works cleanly
        prev = os.environ.get("NOVA_BACKCHANNEL")
        os.environ["NOVA_BACKCHANNEL"] = "0"
        try:
            self.assertIsNone(hp.build_backchannel_cue("Long story about my day today", mood="sad", now=1300.0))
        finally:
            if prev is None:
                os.environ.pop("NOVA_BACKCHANNEL", None)
            else:
                os.environ["NOVA_BACKCHANNEL"] = prev


if __name__ == "__main__":
    unittest.main(verbosity=2)
