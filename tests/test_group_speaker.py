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
        self.assertFalse(tvb.user_explicitly_asked_time("para curar"))
        self.assertFalse(tvb.user_explicitly_asked_time("ಏನ್ ಮಾಡೋದು?"))
        self.assertFalse(tvb.user_explicitly_asked_time("Bari-bari time bol ko nahin hai"))
        self.assertFalse(tvb.user_explicitly_asked_time("hadad hai"))

    def test_get_time_info_blocks_unrequested_calls(self) -> None:
        tvb.record_user_utterance_for_time_guard("para curar")
        blocked = asyncio.run(tvb.get_time_info(None))
        self.assertIn("NOT requested", blocked)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
