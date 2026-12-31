# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Tools/emotion_engine.py and Nova emotional wiring."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prompts import build_agent_instruction, build_text_chat_instruction
from Tools import companion_tools
from Tools.emotion_engine import (
    AudioProsodyEstimator,
    EmotionEngine,
    detect_honesty_request,
    detect_text_emotion,
    detect_undertone,
)


class TestTextEmotionDetection(unittest.TestCase):
    def test_english_core_emotions(self) -> None:
        self.assertEqual(detect_text_emotion("I'm feeling so sad and depressed today")[0], "sad")
        self.assertEqual(detect_text_emotion("She broke up with me, total heartbreak")[0], "heartbreak")
        self.assertEqual(detect_text_emotion("I feel so lonely tonight, nobody understands")[0], "lonely")
        self.assertEqual(detect_text_emotion("I'm super anxious and panicking about tomorrow")[0], "anxious")
        self.assertEqual(detect_text_emotion("I am furious and fed up with this stupid bug!")[0], "angry")
        self.assertEqual(detect_text_emotion("I'm so exhausted and stressed with deadlines")[0], "stressed")
        self.assertEqual(detect_text_emotion("OMG I finally got the job!!")[0], "excited")
        self.assertEqual(detect_text_emotion("I passed my exam, I did it!")[0], "proud")
        self.assertEqual(detect_text_emotion("Haha that joke was hilarious")[0], "playful")
        self.assertEqual(detect_text_emotion("Thank you so much, you're the best friend")[0], "warm")
        self.assertEqual(detect_text_emotion("I'm really confused, I don't understand this")[0], "confused")

    def test_hindi_and_kannada_emotions(self) -> None:
        self.assertEqual(detect_text_emotion("आज बहुत उदास लग रहा है")[0], "sad")
        self.assertEqual(detect_text_emotion("Bahut thak gaya hoon yaar")[0], "stressed")
        self.assertEqual(detect_text_emotion("Dil toot gaya mera")[0], "heartbreak")
        self.assertEqual(detect_text_emotion("Gussa aa raha hai mujhe")[0], "angry")
        self.assertEqual(detect_text_emotion("ತುಂಬಾ ಬೇಜಾರು ಆಗ್ತಿದೆ")[0], "sad")
        self.assertEqual(detect_text_emotion("Sakkath khushi agide!")[0], "excited")
        self.assertEqual(detect_text_emotion("Artha agti illa idu")[0], "confused")

    def test_negation_and_false_positives(self) -> None:
        self.assertEqual(detect_text_emotion("I am not sad at all")[0], "neutral")
        self.assertEqual(detect_text_emotion("Main udaas nahi hoon")[0], "neutral")
        self.assertEqual(detect_text_emotion("Download this file from below")[0], "neutral")
        self.assertEqual(detect_text_emotion("Open the browser window please")[0], "neutral")

    def test_crisis_flag(self) -> None:
        mood, score, crisis = detect_text_emotion("I don't want to live anymore")
        self.assertTrue(crisis)
        self.assertEqual(mood, "sad")
        self.assertEqual(score, 1.0)

    def test_honesty_request_multilingual(self) -> None:
        self.assertTrue(detect_honesty_request("Be honest with me, was that bad?"))
        self.assertTrue(detect_honesty_request("Please don't sugarcoat it"))
        self.assertTrue(detect_honesty_request("Sach batao, galat hoon kya?"))
        self.assertTrue(detect_honesty_request("Nijavaagi heli idu sari idya?"))
        self.assertTrue(detect_honesty_request("ನಿಜ ಹೇಳಿ"))
        self.assertFalse(detect_honesty_request("Open notepad please"))


class TestEmotionEngineState(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = os.path.join(self.tmp, "test_emotion.db")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_trajectory_and_dedupe(self) -> None:
        eng = EmotionEngine(persist=False)
        t0 = 1000.0
        snap1, changed1 = eng.observe_text("I'm feeling so sad and broken", now=t0, hour=14)
        self.assertTrue(changed1)
        self.assertEqual(snap1.mood, "sad")

        # Duplicate transcript within 3s must not overwrite trajectory or trigger redundant update.
        snap_dup, changed_dup = eng.observe_text("I'm feeling so sad and broken", now=t0 + 0.5, hour=14)
        self.assertFalse(changed_dup)
        self.assertEqual(snap_dup.mood, "sad")

        # Shifting to happy marks trajectory improving.
        snap2, changed2 = eng.observe_text("Haha actually that cheered me up, I'm happy now!", now=t0 + 10.0, hour=14)
        self.assertTrue(changed2)
        self.assertEqual(snap2.mood, "happy")
        self.assertEqual(snap2.trajectory, "improving")

    def test_emotional_continuity_on_short_reply(self) -> None:
        eng = EmotionEngine(persist=False)
        t0 = 2000.0
        eng.observe_text("She left me, total heartbreak", now=t0, hour=22)
        snap, _ = eng.observe_text("hmm okay", now=t0 + 15.0, hour=22)
        self.assertEqual(snap.mood, "heartbreak")

    def test_feeling_really_low_and_angry_decays_naturally(self) -> None:
        self.assertEqual(detect_text_emotion("Feeling a really low today.")[0], "sad")
        eng = EmotionEngine(persist=False)
        t0 = 5000.0
        snap, _ = eng.observe_text("This is so frustrating", now=t0, hour=13)
        self.assertEqual(snap.mood, "angry")
        # Repeated neutral turns must NOT reset updated_at forever; mood decays back to neutral.
        t = t0
        for _ in range(5):
            t += 20.0
            snap, _ = eng.observe_text("Checking your screen now.", now=t, hour=13)
        self.assertEqual(snap.mood, "neutral")

    def test_voice_tone_fusion_and_acoustic_hint(self) -> None:
        eng = EmotionEngine(persist=False)
        t0 = 3000.0
        eng.observe_voice_tone(mood="sad", confidence=82, energy=18, now=t0)
        snap, _ = eng.observe_text("I'm feeling really sad today", now=t0 + 2.0, hour=15)
        self.assertEqual(snap.mood, "sad")
        self.assertEqual(snap.source, "fused")
        self.assertIn("quiet/soft", snap.acoustic_hint)

        # Low-confidence voice tone must not override recent high-priority verbal mood.
        eng.observe_voice_tone(mood="excited", confidence=30, energy=85, now=t0 + 5.0)
        self.assertEqual(eng.snapshot().mood, "sad")

        eng.observe_acoustic(rms=0.025, duration_s=8.5, now=t0 + 6.0)
        self.assertIn("softly", eng.snapshot().acoustic_hint)

    def test_persistence_across_restart_and_compact_prompt_block(self) -> None:
        eng1 = EmotionEngine(persist=True)
        eng1.observe_text("I feel so lonely and missing everyone", now=time.time(), hour=1)
        block = eng1.format_prompt_block()
        self.assertIn("LIVE EMOTIONAL CONTEXT", block)
        self.assertIn("lonely", block)
        self.assertIn("late at night", block)
        self.assertLess(len(block), 850)

        eng2 = EmotionEngine(persist=True)
        self.assertEqual(eng2.snapshot().mood, "lonely")
        self.assertEqual(eng2.snapshot().source, "persisted")

    def test_prompts_and_wiring(self) -> None:
        eng = EmotionEngine(persist=False)
        eng.observe_text("I'm so anxious and scared about my interview", hour=10)
        block = eng.format_prompt_block()
        instr = build_agent_instruction("", emotion_context=block)
        self.assertIn("LIVE EMOTIONAL CONTEXT", instr)
        self.assertIn("anxious", instr)
        self.assertIn("Validate before solving", instr)
        self.assertIn("No fake empathy", instr)

        txt_instr = build_text_chat_instruction(
            "Nova", "Sachin", "Sachin", "Short.", "", "", emotion_context=block
        )
        self.assertIn("LIVE EMOTIONAL CONTEXT", txt_instr)
        self.assertIn("Validate feelings genuinely", txt_instr)

        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("from Tools.emotion_engine import AudioProsodyEstimator, EmotionEngine", agent_src)
        self.assertIn('ptype == "voice_tone"', agent_src)
        self.assertIn('NOVA_AFFECTIVE_DIALOG", "0"', agent_src)

        store_src = (ROOT / "nova_ui" / "src" / "state" / "ultronStore.ts").read_text(encoding="utf-8")
        self.assertIn("type: 'voice_tone'", store_src)

        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn("EmotionEngine", token_src)
        self.assertIn("emotion_context=emotion_context", token_src)

    def test_five_human_voice_pillars(self) -> None:
        eng = EmotionEngine(persist=False)
        eng.observe_text("She broke up with me, total heartbreak", now=4000, hour=15)
        self.assertEqual(eng.snapshot().pillar(), "comforting")
        self.assertIn("Comforting", eng.format_prompt_block())

        eng.observe_text("OMG I got promoted!!", now=4010, hour=15)
        self.assertEqual(eng.snapshot().pillar(), "celebration")
        self.assertIn("Celebration", eng.format_prompt_block())

        eng.observe_text("I'm anxious about the exam", now=4020, hour=15)
        self.assertEqual(eng.snapshot().pillar(), "concern")
        self.assertIn("Concern", eng.format_prompt_block())

        eng.observe_text("I'm confused about this step", now=4030, hour=15)
        self.assertEqual(eng.snapshot().pillar(), "empathy")
        self.assertIn("Empathy", eng.format_prompt_block())

        eng.observe_text("Be honest with me, is my plan weak?", now=4040, hour=15)
        self.assertEqual(eng.snapshot().pillar(), "honesty")
        self.assertIn("Honesty", eng.format_prompt_block())

        instr = build_agent_instruction("")
        for word in ("Empathy:", "Comforting:", "Celebration:", "Concern:", "Honesty:"):
            self.assertIn(word, instr)

    def test_undertones_suppressed_hesitation_sarcasm(self) -> None:
        self.assertIn(
            "suppressed",
            detect_undertone("I'm fine", voice_mood="sad", voice_conf=0.72),
        )
        self.assertIn("suppressed", detect_undertone("It's fine...", voice_mood="neutral"))
        self.assertIn("suppressed", detect_undertone("Sab theek hai", prev_mood="sad"))
        self.assertNotIn("suppressed", detect_undertone("I'm fine, thanks!", voice_mood="happy", voice_conf=0.7))

        self.assertIn("hesitation", detect_undertone("Um... I guess maybe later"))
        self.assertIn("sarcasm", detect_undertone("Great, just great, another error!"))
        self.assertIn(
            "sarcasm",
            detect_undertone("Oh wonderful", voice_mood="frustrated", voice_conf=0.65),
        )
        self.assertNotIn("sarcasm", detect_undertone("Oh wonderful, glad to hear!"))

    def test_audio_tired_frustrated_and_inflection(self) -> None:
        eng = EmotionEngine(persist=False)
        snap, changed = eng.observe_voice_tone(
            mood="tired", confidence=78, energy=16, pitch_hz=110, speech_rate=1.8, pitch_var=0.7, now=6000.0
        )
        self.assertTrue(changed)
        self.assertEqual(snap.mood, "tired")
        self.assertIn("flat/low inflection", snap.acoustic_hint)
        self.assertEqual(eng.snapshot().undertones, ())

        # Masking text ("I'm fine") while voice sounds tired keeps fused tired mood.
        fused, _ = eng.observe_text("I'm fine", now=6003.0, hour=23)
        self.assertEqual(fused.mood, "tired")
        self.assertEqual(fused.source, "fused")
        self.assertIn("suppressed", fused.undertones)

        frust, _ = eng.observe_voice_tone(
            mood="frustrated", confidence=80, energy=50, pitch_hz=165, speech_rate=4.8, pitch_var=3.1, now=6040.0
        )
        self.assertEqual(frust.mood, "frustrated")
        self.assertIn("wide vocal inflection", frust.acoustic_hint)

    def test_prolonged_negative_care_offer_and_smooth_transition(self) -> None:
        eng = EmotionEngine(persist=False)
        t0 = 7000.0
        s1, _ = eng.observe_text("I feel so sad today", now=t0, hour=16)
        s2, _ = eng.observe_text("Still feeling stressed with everything", now=t0 + 20, hour=16)
        self.assertFalse(s1.care_offer_due)
        self.assertFalse(s2.care_offer_due)
        s3, _ = eng.observe_text("I'm exhausted and overwhelmed", now=t0 + 40, hour=16)
        self.assertTrue(s3.care_offer_due)
        block = eng.format_prompt_block()
        self.assertIn("Care cue:", block)
        self.assertIn("calming music", block)

        # Cooldown prevents nagging on the very next negative turn.
        s4, _ = eng.observe_text("This day is awful and depressing", now=t0 + 60, hour=16)
        self.assertFalse(s4.care_offer_due)

        # Sharp jump to excitement triggers smooth transition note.
        s5, _ = eng.observe_text("OMG I actually got the job!!", now=t0 + 80, hour=16)
        self.assertEqual(s5.mood, "excited")
        self.assertIn("ease smoothly", s5.transition_note)
        self.assertIn("Transition:", eng.format_prompt_block())

        # Proactive idle care covers tired & frustrated with break/music comfort.
        companion_tools._STREAK_STATE["last_checkin_at"] = 0.0
        care = companion_tools.get_proactive_care_prompt(session_minutes=10, mood="tired", hour=15)
        self.assertIsNotNone(care)
        assert care is not None
        self.assertEqual(care["kind"], "emotional_care:tired")
        self.assertIn("calming music", care["prompt"])

    def test_backend_audio_prosody_estimator(self) -> None:
        import numpy as np

        sr = 16000
        t = np.arange(1600, dtype=np.float32) / sr
        tone_200 = (0.06 * np.sin(2.0 * np.pi * 200.0 * t)).astype(np.float32)
        pitch_hz, clarity = AudioProsodyEstimator.estimate_pitch(tone_200, sr)
        self.assertGreater(pitch_hz, 185.0)
        self.assertLess(pitch_hz, 215.0)
        self.assertGreater(clarity, 0.8)

        est = AudioProsodyEstimator()
        res = None
        for i in range(5):
            res = est.push(tone_200 * 0.35, sr, now=100.0 + i * 0.35)
        self.assertIsNotNone(res)
        assert res is not None
        self.assertIn(res["mood"], ("tired", "sad", "calm"))
        self.assertGreater(res["pitch_hz"], 185.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
