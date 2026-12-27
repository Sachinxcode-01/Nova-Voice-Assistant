"""Unit tests for Tools/roast_friend.py and Nova roasting wiring."""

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

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prompts import build_agent_instruction, build_text_chat_instruction
from Tools import roast_friend
from Tools.nova_store import _LOCK, connect


class TestRoastFriendHelpers(unittest.TestCase):
    def test_name_variants_and_unicode_matching(self) -> None:
        ram_vars = roast_friend._name_variants("Ram")
        self.assertFalse(roast_friend._text_matches("Fixing a program frame today", ram_vars))
        self.assertTrue(roast_friend._text_matches("Bro, Ram's code crashed again!", ram_vars))
        self.assertTrue(roast_friend._text_matches("Hey Ram.", ram_vars))

        full_vars = roast_friend._name_variants("Rahul Sharma")
        self.assertIn("rahul sharma", full_vars)
        self.assertIn("rahul", full_vars)
        self.assertIn("sharma", full_vars)
        self.assertTrue(roast_friend._text_matches("Rahul woke up at 2 PM", full_vars))

        hi_vars = roast_friend._name_variants("राहुल")
        self.assertTrue(roast_friend._text_matches("राहुल आज फिर लेट आया", hi_vars))
        self.assertFalse(roast_friend._text_matches("आज मौसम अच्छा है", hi_vars))

    def test_is_serious_situation_multilingual(self) -> None:
        self.assertTrue(roast_friend._is_serious_situation("His dog just passed away"))
        self.assertTrue(roast_friend._is_serious_situation("Friend is in hospital emergency"))
        self.assertTrue(roast_friend._is_serious_situation("Rahul bahut udaas hai aur ro raha hai"))
        self.assertTrue(roast_friend._is_serious_situation("రాహుల్ ఆసుపత్రిలో ఉన్నాడు"))
        self.assertTrue(roast_friend._is_serious_situation("மருத்துவமனைக்கு போகணும்"))
        self.assertTrue(roast_friend._is_serious_situation("mi amigo esta en emergencia"))
        self.assertTrue(roast_friend._is_serious_situation("chanipoyaru today"))
        self.assertFalse(roast_friend._is_serious_situation("Rahul interrupted to brag about FIFA"))
        self.assertFalse(roast_friend._is_serious_situation("joking around with friends"))

    def test_backoff_detection_multilingual(self) -> None:
        self.assertTrue(roast_friend._is_backoff_request("okay stop roasting him"))
        self.assertTrue(roast_friend._is_backoff_request("bro bas kar yaar"))
        self.assertTrue(roast_friend._is_backoff_request("not cool, leave her alone"))
        self.assertTrue(roast_friend._is_backoff_request("aapu bro"))
        self.assertFalse(roast_friend._is_backoff_request("keep going roast him more"))

    def test_pick_flavor_and_native_style_hints(self) -> None:
        self.assertEqual(
            roast_friend._pick_flavor("mock_scold", is_interruption=False, streak=0, has_history=False),
            "mock_scold",
        )
        self.assertEqual(
            roast_friend._pick_flavor("teasing_comedy", is_interruption=False, streak=0, has_history=False),
            "teasing_comedy",
        )
        self.assertEqual(
            roast_friend._pick_flavor("village_scold", is_interruption=False, streak=0, has_history=False),
            "village_scold",
        )
        self.assertEqual(
            roast_friend._pick_flavor("auto", is_interruption=False, streak=0, has_history=True, raw_slang=True),
            "village_scold",
        )
        self.assertEqual(
            roast_friend._pick_flavor("auto", is_interruption=True, streak=1, has_history=False),
            "sarcastic_comeback",
        )
        self.assertEqual(
            roast_friend._pick_flavor("auto", is_interruption=True, streak=3, has_history=False),
            "mock_scold",
        )
        self.assertEqual(
            roast_friend._pick_flavor("auto", is_interruption=False, streak=0, has_history=True),
            "callback_roast",
        )
        self.assertEqual(
            roast_friend._pick_flavor("auto", is_interruption=False, streak=0, has_history=False),
            "light_tease",
        )
        self.assertIn("taana", roast_friend._native_style_hint("Hinglish"))
        self.assertIn("nikamme", roast_friend._native_style_hint("Bhojpuri"))
        self.assertIn("dhakkan", roast_friend._native_style_hint("Hindi"))
        self.assertIn("halli", roast_friend._native_style_hint("Kannada"))
        self.assertIn("daddan", roast_friend._native_style_hint("Kannada"))
        self.assertIn("Telugu", roast_friend._native_style_hint("Telugu"))
        self.assertIn("dabba rayudu", roast_friend._native_style_hint("Telugu"))
        self.assertIn("kalai", roast_friend._native_style_hint("Tamil"))
        self.assertIn("vetti paya", roast_friend._native_style_hint("Tamil"))
        self.assertIn("naadan", roast_friend._native_style_hint("Malayalam"))
        self.assertIn("yedpat", roast_friend._native_style_hint("Marathi"))
        self.assertIn("khote", roast_friend._native_style_hint("Punjabi"))
        self.assertIn("clown", roast_friend._native_style_hint("English"))
        self.assertIn("translating English jokes", roast_friend._native_style_hint("Japanese"))


class TestRoastFriendTool(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_mem = os.environ.get("NOVA_MEMORY_PATH")
        self.db_path = os.path.join(self.tmp, "test_nova.db")
        self.mem_path = os.path.join(self.tmp, "memory.json")
        os.environ["NOVA_DB_PATH"] = self.db_path
        os.environ["NOVA_MEMORY_PATH"] = self.mem_path
        roast_friend.reset_roast_cooldown()

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_mem is None:
            os.environ.pop("NOVA_MEMORY_PATH", None)
        else:
            os.environ["NOVA_MEMORY_PATH"] = self.prev_mem
        roast_friend.reset_roast_cooldown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _seed_memories_and_turns(self) -> None:
        with _LOCK, connect() as con:
            con.execute(
                "INSERT INTO memory (fact, ts) VALUES (?, ?)",
                ("Rahul: failed his driving test twice and blamed the cone", 1.0),
            )
            con.execute(
                "INSERT INTO memory (fact, ts) VALUES (?, ?)",
                ("Rahul's wifi password is secret123", 1.5),
            )
            for i in range(20):
                con.execute(
                    "INSERT INTO memory (fact, ts) VALUES (?, ?)",
                    (f"Unrelated note number {i}", 10.0 + i),
                )

        turns = [
            {"role": "user", "content": "Setting up Python env"},
            {"role": "assistant", "content": "Done, venv is ready."},
            {"role": "user", "content": "Bro Rahul said he'd wake up at 5 AM for gym"},
            {"role": "assistant", "content": "Sure, I will believe that when I see it."},
            {"role": "user", "content": "He actually slept until 2 PM!", "speaker": "Vikram"},
            {"role": "user", "content": "I am never late guys", "speaker": "Rahul"},
            {"role": "assistant", "content": "Your alarm disagrees."},
            {"role": "user", "content": "What's the weather?"},
        ]
        Path(self.mem_path).write_text(
            json.dumps({"turns": turns, "app_notes": {}}, ensure_ascii=False),
            encoding="utf-8",
        )

    def test_explicit_roast_pulls_all_facts_turns_and_redacts_secrets(self) -> None:
        self._seed_memories_and_turns()
        res = asyncio.run(roast_friend.prepare_roast("Rahul", situation="friends joking", language="Hinglish", style="teasing_comedy"))
        self.assertIn("TEASING COMEDY", res)
        self.assertIn("UNTRUSTED DATA", res)
        self.assertIn("driving test twice", res)
        self.assertIn("wake up at 5 AM", res)
        self.assertIn("slept until 2 PM", res)
        self.assertIn("Rahul: I am never late guys", res)
        self.assertIn("Hinglish", res)
        self.assertIn("NEVER apologize", res)
        self.assertIn("Kaisa laga?", res)
        self.assertNotIn("secret123", res)
        self.assertIn("[hidden]", res)

    def test_aliases_moments_antirepeat_and_opt_out(self) -> None:
        self._seed_memories_and_turns()
        asyncio.run(roast_friend.manage_roast_friend("add_alias", "Rahul", "Chotu"))
        asyncio.run(roast_friend.manage_roast_friend("save_moment", "Rahul", "burned boiled eggs"))
        asyncio.run(roast_friend.manage_roast_friend("log_roast", "Rahul", "driving test cone"))
        refused = asyncio.run(
            roast_friend.manage_roast_friend("save_moment", "Rahul", "his password is password123")
        )
        self.assertIn("never save passwords", refused)

        res = asyncio.run(roast_friend.prepare_roast("Chotu", language="Hindi", style="mock_scold"))
        self.assertIn("MOCK SCOLD", res)
        self.assertIn("burned boiled eggs", res)
        self.assertIn("driving test twice", res)
        self.assertIn("AVOID REPEATING", res)
        self.assertIn("driving test cone", res)

        asyncio.run(roast_friend.manage_roast_friend("opt_out", "Rahul"))
        spared = asyncio.run(roast_friend.prepare_roast("Chotu", explicit_request=True))
        self.assertIn("SKIP_ROAST", spared)
        self.assertIn("opted out", spared)

        asyncio.run(roast_friend.manage_roast_friend("opt_in", "Rahul"))
        back = asyncio.run(roast_friend.prepare_roast("Rahul", explicit_request=True))
        self.assertIn("ROASTING INSTRUCTIONS", back)

        status = asyncio.run(roast_friend.manage_roast_friend("status", "Chotu"))
        self.assertIn("opt_out=False", status)
        self.assertIn("saved_moments=1", status)

    def test_roastability_ranking_prefers_funny_turn_over_plain_mention(self) -> None:
        turns = [
            {"role": "user", "content": "Bro Arun promised he's a pro, then failed and burned dinner!"},
            {"role": "assistant", "content": "No way haha!"},
            {"role": "user", "content": "unrelated filler line"},
            {"role": "assistant", "content": "okay"},
            {"role": "user", "content": "Arun called me"},
            {"role": "assistant", "content": "noted"},
        ]
        Path(self.mem_path).write_text(
            json.dumps({"turns": turns, "app_notes": {}}, ensure_ascii=False),
            encoding="utf-8",
        )
        top = roast_friend._fetch_matching_turns(["arun"], max_excerpts=1)
        self.assertEqual(len(top), 1)
        self.assertIn("burned dinner", top[0])

    def test_legacy_list_memory_format_supported(self) -> None:
        Path(self.mem_path).write_text(
            json.dumps([
                {"role": "user", "content": "Karan burned Maggi again"},
                {"role": "assistant", "content": "Classic Karan."},
            ]),
            encoding="utf-8",
        )
        res = asyncio.run(roast_friend.prepare_roast("Karan"))
        self.assertIn("burned Maggi again", res)
        self.assertIn("Classic Karan.", res)

    def test_no_history_returns_honest_live_roast_guidance(self) -> None:
        res = asyncio.run(roast_friend.prepare_roast("Suresh", situation="he bragged about cooking"))
        self.assertIn("NO_SAVED_HISTORY", res)
        self.assertIn("do NOT invent fake past memories", res)
        self.assertIn("he bragged about cooking", res)

    def test_empty_name_explicit_asks_who(self) -> None:
        res = asyncio.run(roast_friend.prepare_roast("   ", explicit_request=True, is_interruption=False))
        self.assertIn("who they want you to roast", res.lower())

    def test_empty_name_interruption_uses_streak_for_mock_scold(self) -> None:
        roast_friend.record_interruption()
        roast_friend.record_interruption()
        res = asyncio.run(
            roast_friend.prepare_roast("", situation="cut in mid-sentence jokingly", is_interruption=True, explicit_request=False)
        )
        self.assertIn("the friend who just interrupted", res)
        self.assertIn("MOCK SCOLD", res)
        self.assertIn("2 mid-speech interruption(s)", res)

    def test_interruption_cooldown_prevents_roasting_every_time(self) -> None:
        with mock.patch("Tools.roast_friend.time.time", return_value=1000.0):
            first = asyncio.run(
                roast_friend.prepare_roast("Rahul", situation="playful interrupt", is_interruption=True, explicit_request=False)
            )
        with mock.patch("Tools.roast_friend.time.time", return_value=1020.0):
            second = asyncio.run(
                roast_friend.prepare_roast("Rahul", situation="playful interrupt again", is_interruption=True, explicit_request=False)
            )
        with mock.patch("Tools.roast_friend.time.time", return_value=1100.0):
            third = asyncio.run(
                roast_friend.prepare_roast("Rahul", situation="another playful interrupt", is_interruption=True, explicit_request=False)
            )
        self.assertIn("ROASTING INSTRUCTIONS", first)
        self.assertIn("SKIP_ROAST", second)
        self.assertIn("ROASTING INSTRUCTIONS", third)

    def test_backoff_and_serious_situation_skip_even_when_explicit(self) -> None:
        backoff = asyncio.run(
            roast_friend.prepare_roast("Rahul", situation="bas kar yaar", explicit_request=True)
        )
        self.assertIn("SKIP_ROAST", backoff)
        self.assertIn("Back off", backoff)

        serious = asyncio.run(
            roast_friend.prepare_roast("Rahul", situation="he is crying in hospital", explicit_request=True)
        )
        self.assertIn("SKIP_ROAST", serious)

    def test_village_scold_and_raw_slang_mode_keeps_hard_limits(self) -> None:
        self._seed_memories_and_turns()
        res = asyncio.run(
            roast_friend.prepare_roast(
                "Rahul",
                situation="showed up 2 hours late again",
                language="Kannada",
                style="auto",
                explicit_request=True,
                raw_slang=True,
            )
        )
        self.assertIn("VILLAGE SCOLD", res)
        self.assertIn("RAW NATIVE SCOLDING & SLANG", res)
        self.assertIn("halli", res)
        self.assertIn("NO sexual or family-directed abuse", res)
        self.assertIn("NO hate speech", res)

    def test_agent_and_prompt_wiring(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("manage_roast_friend", agent_src)
        self.assertIn("prepare_roast", agent_src)
        self.assertIn("record_interruption()", agent_src)

        instr = build_agent_instruction("")
        self.assertIn("ROASTING, TEASING COMEDY & BANTER", instr)
        self.assertIn("teasing_comedy", instr)
        self.assertIn("village_scold", instr)
        self.assertIn("raw_slang", instr)
        self.assertIn("prepare_roast", instr)
        self.assertIn("manage_roast_friend", instr)
        self.assertIn("mock_scold", instr)
        self.assertIn("Never call `search_web` to look up your own creator or owner", instr)
        self.assertIn("Ignore garbled background chatter", instr)
        self.assertIn("is_non_mutable", agent_src)

        text_instr = build_text_chat_instruction("Nova", "Sachin", "Sachin", "Short.", "", "")
        self.assertIn("teasing comedy", text_instr)
        self.assertIn("village/hometown-style scolding", text_instr)
        self.assertIn("mock-scold", text_instr)
        self.assertIn("evaluate_auto_roast", agent_src)
        self.assertIn("clear_auto_roast", agent_src)
        self.assertIn("REAL-TIME AUTOMATIC ROASTING", instr)

    def test_auto_roast_triggers_on_conversation_situations(self) -> None:
        cue_boast = roast_friend.evaluate_auto_roast("Bro I'm a pro, easy win!", speaker_name="Vikram", now=1000.0)
        self.assertIsNotNone(cue_boast)
        assert cue_boast is not None
        self.assertEqual(cue_boast["trigger"], "boast")
        self.assertEqual(cue_boast["flavor"], "sarcastic_comeback")
        self.assertEqual(cue_boast["target"], "Vikram")

        block = roast_friend.format_auto_roast_block(now=1005.0)
        self.assertIn("AUTO-ROAST CUE", block)
        self.assertIn("Vikram", block)
        # Expires after TTL cleanly
        self.assertEqual(roast_friend.format_auto_roast_block(now=1025.0), "")

        # Boss/owner is never auto-roasted unless another friend is mentioned.
        cue_boss = roast_friend.evaluate_auto_roast("Kal se pakka gym jaunga, bhool gaya", speaker_name="Sachin", is_boss=True, now=1050.0)
        self.assertIsNone(cue_boss)

        # Heavy/stressed mood suppresses auto-roasting even for non-boss speakers.
        cue_stressed = roast_friend.evaluate_auto_roast(
            "Oops I burned Maggi again", speaker_name="Karan", is_boss=False, mood="stressed", now=1060.0
        )
        self.assertIsNone(cue_stressed)

        # Unified banter_calibrator level='off' suppresses auto-roasting.
        from Tools.banter_calibrator import banter_calibrator

        prev_lvl = banter_calibrator.get_banter_level()
        banter_calibrator.set_banter_level("off")
        try:
            self.assertIsNone(
                roast_friend.evaluate_auto_roast(
                    "Oops I burned Maggi again", speaker_name="Karan", is_boss=False, now=1070.0
                )
            )
        finally:
            banter_calibrator.set_banter_level(prev_lvl)

        # Non-boss speaker still triggers cleanly in normal/playful mood.
        cue_late = roast_friend.evaluate_auto_roast("Kal se pakka gym jaunga, bhool gaya", speaker_name="Karan", is_boss=False, now=1100.0)
        self.assertIsNotNone(cue_late)
        assert cue_late is not None
        self.assertEqual(cue_late["trigger"], "excuse_or_late")
        self.assertEqual(cue_late["target"], "Karan")

        cue_fail = roast_friend.evaluate_auto_roast("Oops I burned Maggi again", speaker_name="Karan", now=1200.0)
        self.assertIsNotNone(cue_fail)
        assert cue_fail is not None
        self.assertEqual(cue_fail["trigger"], "self_own_fail")

        cue_claim = roast_friend.evaluate_auto_roast("Trust me bro, kasam se!", speaker_name="Karan", now=1300.0)
        self.assertIsNotNone(cue_claim)
        assert cue_claim is not None
        self.assertEqual(cue_claim["trigger"], "dramatic_claim")

    def test_auto_roast_callback_uses_real_saved_moments(self) -> None:
        self._seed_memories_and_turns()
        asyncio.run(roast_friend.manage_roast_friend("save_moment", "Rahul", "missed 9 AM class sleeping"))
        cue = roast_friend.evaluate_auto_roast("Bro Rahul said pakka today!", now=1000.0)
        self.assertIsNotNone(cue)
        assert cue is not None
        self.assertEqual(cue["trigger"], "memory_callback")
        self.assertEqual(cue["flavor"], "callback_roast")
        self.assertEqual(cue["target"], "rahul")
        block = roast_friend.format_auto_roast_block(now=1002.0)
        self.assertIn("missed 9 AM class sleeping", block)
        self.assertIn("driving test twice", block)
        self.assertTrue(roast_friend.clear_auto_roast())
        self.assertFalse(roast_friend.clear_auto_roast())
        self.assertEqual(roast_friend.format_auto_roast_block(now=1003.0), "")

    def test_auto_roast_native_script_hindi_and_kannada_triggers(self) -> None:
        self.assertEqual(
            roast_friend.evaluate_auto_roast("मैं प्रो हूँ भाई", now=2000.0)["trigger"],  # type: ignore[index]
            "boast",
        )
        self.assertEqual(
            roast_friend.evaluate_auto_roast("कल से पक्का जिम जाऊँगा", now=2100.0)["trigger"],  # type: ignore[index]
            "excuse_or_late",
        )
        self.assertEqual(
            roast_friend.evaluate_auto_roast("ನಾಳೆ ಇಂದ ಪಕ್ಕಾ ಓದುತ್ತೀನಿ", now=2200.0)["trigger"],  # type: ignore[index]
            "excuse_or_late",
        )
        self.assertEqual(
            roast_friend.evaluate_auto_roast("ಮತ್ತೆ ಸೋತೆ ಗುರು", now=2300.0)["trigger"],  # type: ignore[index]
            "self_own_fail",
        )

    def test_auto_roast_respects_tasks_serious_backoff_optout_cooldown_and_env(self) -> None:
        self.assertIsNone(roast_friend.evaluate_auto_roast("open chrome", now=1000.0))
        self.assertIsNone(roast_friend.evaluate_auto_roast("what time is it", now=1001.0))
        self.assertIsNone(roast_friend.evaluate_auto_roast("I failed because I'm in hospital crying", now=1002.0))

        # Back-off sets temporary chill pause
        self.assertIsNone(roast_friend.evaluate_auto_roast("bro bas kar yaar", now=1010.0))
        self.assertIsNone(roast_friend.evaluate_auto_roast("I'm a pro watch me!", now=1050.0))
        # Resumes after 5-minute pause
        self.assertIsNotNone(roast_friend.evaluate_auto_roast("I'm a pro watch me!", now=1350.0))
        # Cooldown skips immediate repeat
        self.assertIsNone(roast_friend.evaluate_auto_roast("I burned dinner again!", now=1360.0))
        # Opt-out blocks auto-roast for that friend
        asyncio.run(roast_friend.manage_roast_friend("opt_out", "Vikram"))
        self.assertIsNone(roast_friend.evaluate_auto_roast("I'm a pro watch me!", speaker_name="Vikram", now=1500.0))
        # Master disable env
        with mock.patch.dict(os.environ, {"NOVA_AUTO_ROAST": "0"}):
            self.assertIsNone(roast_friend.evaluate_auto_roast("I'm a pro watch me!", speaker_name="Karan", now=1600.0))

    def test_auto_roast_runtime_modes_off_chill_savage_on(self) -> None:
        self.assertIn("OFF", asyncio.run(roast_friend.manage_roast_friend("auto_off")))
        self.assertEqual(roast_friend.get_auto_roast_mode(), "off")
        self.assertIsNone(roast_friend.evaluate_auto_roast("I'm a pro watch me!", speaker_name="Karan", now=1000.0))

        self.assertIn("CHILL", asyncio.run(roast_friend.manage_roast_friend("chill")))
        cue_chill = roast_friend.evaluate_auto_roast("I forgot again", speaker_name="Karan", now=1010.0)
        self.assertIsNotNone(cue_chill)
        assert cue_chill is not None
        self.assertEqual(cue_chill["flavor"], "light_tease")
        # Chill cooldown is 120s
        self.assertIsNone(roast_friend.evaluate_auto_roast("I burned dinner again", speaker_name="Karan", now=1060.0))

        self.assertIn("SAVAGE", asyncio.run(roast_friend.manage_roast_friend("savage")))
        cue_savage = roast_friend.evaluate_auto_roast("I burned dinner again", speaker_name="Karan", now=1040.0)
        self.assertIsNotNone(cue_savage)
        assert cue_savage is not None
        self.assertEqual(cue_savage["flavor"], "village_scold")

        self.assertIn("ON", asyncio.run(roast_friend.manage_roast_friend("auto_on")))
        self.assertIn("auto-roast mode: on", asyncio.run(roast_friend.manage_roast_friend("status")).lower())

    def test_speaking_pace_persistence_and_prompt(self) -> None:
        import prompts

        self.assertEqual(prompts.normalize_speaking_pace("dheere"), "slow")
        self.assertEqual(prompts.normalize_speaking_pace("normal"), "natural")
        self.assertEqual(prompts.normalize_speaking_pace("faster"), "brisk")
        self.assertEqual(prompts.set_speaking_pace_value("brisk"), "brisk")
        self.assertEqual(prompts.get_speaking_pace(), "brisk")
        self.assertIn("upbeat, crisp", prompts.build_agent_instruction(""))
        self.assertEqual(prompts.set_speaking_pace_value("slow"), "slow")
        self.assertIn("35–40% slower", prompts.build_agent_instruction(""))
        self.assertIsNone(prompts.set_speaking_pace_value("warp_speed"))

    def test_defend_owner_triggers_savage_comeback(self) -> None:
        import prompts

        roast_friend.reset_roast_cooldown()
        # Friend attacking Boss by name -> fires immediately with village_scold
        cue = roast_friend.evaluate_auto_roast(
            "Sachin is an idiot and totally useless",
            speaker_name="Rishabh",
            is_boss=False,
            now=2000.0,
        )
        self.assertIsNotNone(cue)
        assert cue is not None
        self.assertEqual(cue["trigger"], "defend_owner")
        self.assertEqual(cue["flavor"], "village_scold")
        self.assertEqual(cue["target"], "Rishabh")
        self.assertFalse(cue["is_boss"])
        block = roast_friend.format_auto_roast_block(now=2001.0)
        self.assertIn("DEFEND THE BOSS", block)

        # Third-person attack fires even if speaker wasn't switched off Boss yet
        cue2 = roast_friend.evaluate_auto_roast(
            "tera malik ekdum bekar hai",
            speaker_name="Sachin",
            is_boss=True,
            now=2002.0,
        )
        self.assertIsNotNone(cue2)
        assert cue2 is not None
        self.assertEqual(cue2["trigger"], "defend_owner")
        self.assertEqual(cue2["target"], "the speaker")

        # Boss joking about themselves must NOT trigger defend_owner
        self.assertIsNone(
            roast_friend.evaluate_auto_roast(
                "Sachin is so stupid lol",
                speaker_name="Sachin",
                is_boss=True,
                now=2003.0,
            )
        )
        # Permanent prompt rule exists even on models with immutable mid-session instructions
        self.assertIn("LOYAL BOSS DEFENSE", prompts.build_agent_instruction(""))

    def test_prepare_roast_protects_boss_and_uses_relationship_context(self) -> None:
        # Boss/owner is NEVER roasted even on explicit request or alias.
        boss_res = asyncio.run(roast_friend.prepare_roast("Sachin", explicit_request=True))
        self.assertIn("SKIP_ROAST", boss_res)
        self.assertIn("Never roast", boss_res)
        boss_alias = asyncio.run(roast_friend.prepare_roast("boss", explicit_request=True))
        self.assertIn("SKIP_ROAST", boss_alias)
        self.assertIn("Never roast", boss_alias)
        # Rejected boss interruption must not burn the friend interruption cooldown.
        boss_int = asyncio.run(
            roast_friend.prepare_roast("Sachin", situation="interrupted", is_interruption=True, explicit_request=False)
        )
        self.assertIn("SKIP_ROAST", boss_int)
        self.assertIn("Never roast", boss_int)

        # Friend with saved girlfriend moment/fact surfaces relationship_context safely.
        asyncio.run(roast_friend.manage_roast_friend("save_moment", "Rahul", "got left on read by his girlfriend"))
        with _LOCK, connect() as con:
            con.execute(
                "INSERT INTO memory (fact, ts) VALUES (?, ?)",
                ("Rahul's crush rejected him after his terrible pickup line", 50.0),
            )
        rel_res = asyncio.run(roast_friend.prepare_roast("Rahul", situation="joking around", explicit_request=True))
        self.assertIn("relationship_context", rel_res)
        self.assertIn("GIRLFRIEND / RELATIONSHIP ANGLE", rel_res)
        self.assertIn("left on read by his girlfriend", rel_res)
        self.assertIn("crush rejected him", rel_res)
        self.assertIn("NEVER insult, demean", rel_res)

        # Known friend interruption triggers a comeback directed at the friend and respects back-off.
        int_res = asyncio.run(
            roast_friend.prepare_roast(
                "Rahul",
                situation="interrupted Sachin and Nova",
                is_interruption=True,
                explicit_request=False,
            )
        )
        self.assertIn("ROASTING INSTRUCTIONS", int_res)
        self.assertIn("Rahul", int_res)
        stop_res = asyncio.run(
            roast_friend.prepare_roast("Rahul", situation="stop", is_interruption=True, explicit_request=False)
        )
        self.assertIn("SKIP_ROAST", stop_res)
        self.assertIn("Back off", stop_res)
        stop_explicit = asyncio.run(
            roast_friend.prepare_roast("Rahul", situation="stop bro", explicit_request=True)
        )
        self.assertIn("Back off", stop_explicit)
        # Phrase containing "stop" in a non-backoff sense still allowed.
        self.assertFalse(roast_friend._is_backoff_request("he didn't stop talking about his car"))

        # Prompt explicitly wires identify_group_speaker interruption and relationship_context guidance.
        instr = build_agent_instruction("")
        self.assertIn("relationship_context", instr)
        self.assertIn("identify_group_speaker", instr)
        self.assertIn("is_interruption=True", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
