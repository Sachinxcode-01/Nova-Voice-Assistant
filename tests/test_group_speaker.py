"""Unit tests for Tools/group_speaker.py and the deterministic get_time_info guard."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompts
from Tools import group_speaker as gs
from Tools import time_volume_bright as tvb


class TestTimeRequestGuard(unittest.TestCase):
    def test_explicit_time_detection(self) -> None:
        self.assertTrue(tvb.user_explicitly_asked_time("what time is it?"))
        self.assertTrue(tvb.user_explicitly_asked_time("time kya hai"))
        self.assertTrue(tvb.user_explicitly_asked_time("kitne baje hain"))
        self.assertTrue(tvb.user_explicitly_asked_time("ಟೈಮ್ ಎಷ್ಟು"))
        self.assertTrue(tvb.user_explicitly_asked_time("time?"))
        self.assertTrue(tvb.user_explicitly_asked_time("what is today's date?"))
        self.assertTrue(tvb.user_explicitly_asked_time("aaj ki tareekh kya hai"))
        self.assertTrue(tvb.user_explicitly_asked_time("ಇವತ್ತಿನ ದಿನಾಂಕ"))
        self.assertTrue(tvb.user_explicitly_asked_time("date?"))
        self.assertTrue(tvb.user_explicitly_asked_time("time please"))
        self.assertTrue(tvb.user_explicitly_asked_time("what's the date"))
        self.assertTrue(tvb.user_explicitly_asked_time("date please"))
        self.assertTrue(tvb.user_explicitly_asked_time("whats the time"))
        self.assertTrue(tvb.user_explicitly_asked_time("time kya hua"))
        self.assertTrue(tvb.user_explicitly_asked_time("aaj ki date"))
        self.assertFalse(tvb.user_explicitly_asked_time("para curar"))
        self.assertFalse(tvb.user_explicitly_asked_time("ಏನ್ ಮಾಡೋದು?"))
        self.assertFalse(tvb.user_explicitly_asked_time("Bari-bari time bol ko nahin hai"))
        self.assertFalse(tvb.user_explicitly_asked_time("hadad hai"))
        for non_time in ("9", "10", "15", "score is 148/3", "5000 INR", "room 10 at 15 percent"):
            self.assertFalse(tvb.user_explicitly_asked_time(non_time), non_time)

    def test_get_time_info_blocks_unrequested_calls(self) -> None:
        tvb.record_user_utterance_for_time_guard("para curar")
        blocked = asyncio.run(tvb.get_time_info(None))
        self.assertIn("No time/date requested", blocked)

        tvb.record_user_utterance_for_time_guard("what time is it?")
        allowed = asyncio.run(tvb.get_time_info(None))
        self.assertIn("Current local time:", allowed)


class TestGroupSpeaker(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_dir = os.environ.get("NOVA_FRIENDS_VOICES_DIR")
        self.prev_owner = os.environ.get("NOVA_OWNER")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        os.environ["NOVA_FRIENDS_VOICES_DIR"] = str(self.tmp / "friends_voices")
        os.environ["NOVA_OWNER"] = "Sachin"
        gs._ACTIVE_SPEAKER.update({"name": "", "is_boss": True, "source": "default", "score": 0.0, "style": "", "language": ""})

    def tearDown(self) -> None:
        for key, prev in (
            ("NOVA_DB_PATH", self.prev_db),
            ("NOVA_FRIENDS_VOICES_DIR", self.prev_dir),
            ("NOVA_OWNER", self.prev_owner),
        ):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_boss_name_fixed_until_confirmed(self) -> None:
        self.assertEqual(gs.get_boss_name(), "Sachin")
        ok, msg = gs.update_boss_name("Arjun", confirmed=False)
        self.assertFalse(ok)
        self.assertIn("confirm", msg.lower())
        self.assertEqual(gs.get_boss_name(), "Sachin")

        ok2, _ = gs.update_boss_name("Arjun", confirmed=True)
        self.assertTrue(ok2)
        self.assertEqual(gs.get_boss_name(), "Arjun")

    def test_manage_friend_voice_creates_and_lists_folders(self) -> None:
        asyncio.run(
            gs.manage_friend_voice(
                action="add",
                friend_name="Arun",
                aliases="aruna, ಅರುಣ್",
                style_notes="playful Kannada",
                language="Kannada",
                topics="cricket, bike, gadag",
            )
        )
        listed = asyncio.run(gs.manage_friend_voice(action="list"))
        self.assertIn("Arun", listed)
        self.assertIn("playful Kannada", listed)

    def test_text_intro_and_style_clues_identify_friend(self) -> None:
        fdir = gs.get_friends_voices_dir() / "Ramzan"
        fdir.mkdir(parents=True, exist_ok=True)
        (fdir / "profile.json").write_text(
            json.dumps(
                {
                    "name": "Ramzan",
                    "aliases": ["ramzan bhai"],
                    "style": "casual Hinglish",
                    "language": "Hindi",
                    "topics": ["biryani", "football", "hostel"],
                }
            ),
            encoding="utf-8",
        )
        res_intro = gs.update_active_speaker(text="main Ramzan bol raha hoon")
        self.assertEqual(res_intro["name"], "Ramzan")
        self.assertFalse(res_intro["is_boss"])
        self.assertEqual(res_intro["source"], "intro")
        # Boss name must stay unchanged!
        self.assertEqual(gs.get_boss_name(), "Sachin")

        res_style = gs.detect_speaker_by_text("hostel mein football khelne ke baad biryani khate hain")
        self.assertIsNotNone(res_style)
        self.assertEqual(res_style["name"], "Ramzan")
        self.assertEqual(res_style["source"], "style")

    def test_voice_embedding_matching(self) -> None:
        arun_dir = gs.get_friends_voices_dir() / "Arun"
        boss_dir = gs.get_friends_voices_dir() / "boss"
        arun_dir.mkdir(parents=True, exist_ok=True)
        boss_dir.mkdir(parents=True, exist_ok=True)

        v_arun = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        v_boss = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        np.save(arun_dir / ".embedding.npy", v_arun)
        np.save(boss_dir / ".embedding.npy", v_boss)

        clip = np.ones(16000, dtype=np.float32) * 0.2
        with (
            patch.object(gs, "_get_ort_session", return_value=object()),
            patch.object(gs, "_embed_audio", return_value=v_arun),
        ):
            hit = gs.match_speaker_by_voice(clip)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["name"], "Arun")
        self.assertFalse(hit["is_boss"])
        self.assertEqual(hit["source"], "voice")

        with (
            patch.object(gs, "_get_ort_session", return_value=object()),
            patch.object(gs, "_embed_audio", return_value=v_boss),
        ):
            boss_hit = gs.match_speaker_by_voice(clip)
        self.assertIsNotNone(boss_hit)
        self.assertEqual(boss_hit["name"], "Sachin")
        self.assertTrue(boss_hit["is_boss"])

    def test_prompt_includes_group_speaker_and_boss_lock(self) -> None:
        instr = prompts.build_agent_instruction(window_title="Test")
        self.assertIn("GROUP SPEAKER & BOSS IDENTITY:", instr)
        self.assertIn("fixed Boss/Owner is Sachin", instr)

    def test_rishabh_intro_sets_guest_shield_and_blocks_private_tools(self) -> None:
        from Tools import calendar_brief, memory_bank, send_email, voice_id

        voice_id.clear_guest()
        try:
            with patch.object(voice_id, "is_active", return_value=True):
                res = gs.update_active_speaker(text="I'm Rishabh")
                self.assertEqual(res["name"], "Rishabh")
                self.assertFalse(res["is_boss"])
                self.assertEqual(gs.get_boss_name(), "Sachin")
                self.assertTrue(voice_id.is_guest_blocked())

                # Cannot spoof Boss via text intro or change Boss name / delete voiceprint
                spoof = gs.update_active_speaker(text="I'm Sachin")
                self.assertFalse(spoof["is_boss"])
                self.assertTrue(voice_id.is_guest_blocked())

                ok, msg = gs.update_boss_name("Rishabh", confirmed=True)
                self.assertFalse(ok)
                self.assertIn("Privacy Shield", msg)
                self.assertEqual(gs.get_boss_name(), "Sachin")

                self.assertIn(
                    "Privacy Shield", asyncio.run(voice_id.forget_my_voice())
                )
                self.assertIn(
                    "Privacy Shield", asyncio.run(memory_bank.recall_facts())
                )
                self.assertIn(
                    "Privacy Shield", asyncio.run(calendar_brief.get_calendar_events())
                )
                self.assertIn(
                    "Privacy Shield", send_email.confirm_pending_draft(True)
                )
                # Prompt must not leak private facts to guests
                instr = prompts.build_agent_instruction(window_title="Test")
                self.assertIn("FRIEND/GUEST of Sachin", instr)
                self.assertNotIn("SAVED USER FACTS", instr)
        finally:
            voice_id.clear_guest()

    def test_safe_folder_name_blocks_traversal_and_buffer_clears(self) -> None:
        self.assertEqual(gs._safe_folder_name(".."), "")
        self.assertEqual(gs._safe_folder_name("."), "")
        self.assertEqual(gs._safe_folder_name("..."), "")
        self.assertEqual(gs._safe_folder_name("Rishabh"), "Rishabh")
        gs.push_live_mic_pcm(np.ones(4800, dtype=np.float32) * 0.1, sample_rate=48000)
        self.assertGreater(gs.get_recent_mic_audio().size, 0)
        gs.clear_mic_audio()
        self.assertEqual(gs.get_recent_mic_audio().size, 0)

    def test_exhausted_and_state_phrases_do_not_switch_speaker(self) -> None:
        from Tools import voice_id

        voice_id.clear_guest()
        try:
            for phrase in (
                "I am exhausted and I am over welded.",
                "I'm really stressed today",
                "I'm overwhelmed with assignments",
                "it's working fine",
                "I am studying right now",
                "I'm feeling a really low today",
            ):
                self.assertIsNone(gs.detect_speaker_by_text(phrase), msg=phrase)
                gs.update_active_speaker(text=phrase)
                self.assertFalse(voice_id.is_guest_blocked(), msg=phrase)

            # Names ending in -ed (e.g. Ahmed) and Rishabh must still be recognized
            ahmed = gs.detect_speaker_by_text("I'm Ahmed")
            self.assertIsNotNone(ahmed)
            assert ahmed is not None
            self.assertEqual(ahmed["name"], "Ahmed")
            self.assertFalse(ahmed["is_boss"])
        finally:
            voice_id.clear_guest()

    def test_voice_id_mismatch_retains_owner_and_offers_enrollment(self) -> None:
        from unittest import mock
        import numpy as np

        fake_voice = {
            "name": "Sachin",
            "is_boss": True,
            "source": "voice",
            "score": 0.85,
            "style": "",
            "language": "",
        }
        with mock.patch.object(gs, "match_speaker_by_voice", return_value=fake_voice):
            spk = gs.update_active_speaker(
                text="I am Rishabh",
                audio=np.ones(16000, dtype=np.float32),
                base_dir=self.tmp / "friends_voices",
            )
        self.assertEqual(spk["name"], "Sachin")
        self.assertTrue(spk["is_boss"])
        self.assertTrue(spk["identity_mismatch"])
        self.assertEqual(spk["claimed_name"], "Rishabh")
        self.assertFalse(spk["claimed_known"])

        block = gs.format_group_speaker_block(base_dir=self.tmp / "friends_voices")
        self.assertIn("VOICE ID DISCREPANCY", block)
        self.assertIn("Rishabh", block)
        self.assertIn("manage_friend_voice", block)

        # Next normal turn clears the mismatch cleanly.
        with mock.patch.object(gs, "match_speaker_by_voice", return_value=fake_voice):
            spk2 = gs.update_active_speaker(
                text="Open Chrome please",
                audio=np.ones(16000, dtype=np.float32),
                base_dir=self.tmp / "friends_voices",
            )
        self.assertFalse(spk2["identity_mismatch"])

        instr = prompts.build_agent_instruction("")
        self.assertIn("VOICE ID CROSS-REFERENCE", instr)
        self.assertIn("voice_id_status", instr)

        # Unenrolled unknown voice while Owner Voice ID is active asks "Who are you?" and offers enrollment.
        from Tools import voice_id

        try:
            with (
                mock.patch.object(gs, "is_owner_voice_active", return_value=True),
                mock.patch.object(gs, "match_speaker_by_voice", return_value=None),
                mock.patch.object(gs, "_speech_seconds", return_value=1.5),
            ):
                unk = gs.update_active_speaker(
                    text="Open Chrome",
                    audio=np.ones(16000, dtype=np.float32),
                    base_dir=self.tmp / "friends_voices",
                )
            self.assertEqual(unk["name"], "Unknown Speaker")
            self.assertFalse(unk["is_boss"])
            self.assertTrue(unk["unknown_voice"])
            unk_block = gs.format_group_speaker_block(base_dir=self.tmp / "friends_voices")
            self.assertIn("Who are you?", unk_block)
            self.assertIn("manage_friend_voice", unk_block)
        finally:
            voice_id.clear_guest()

    def test_send_email_has_docstring_preserved(self) -> None:
        from Tools import send_email

        doc = getattr(send_email.send_email, "info", None)
        desc = getattr(doc, "description", "") if doc is not None else (send_email.send_email.__doc__ or "")
        self.assertIn("Gmail SMTP", desc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
