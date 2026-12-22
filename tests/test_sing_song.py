# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for Tools/sing_song.py and Nova singing wiring."""

from __future__ import annotations

import asyncio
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

from Tools import sing_song
from prompts import build_agent_instruction


class TestSingSongHelpers(unittest.TestCase):
    def test_strip_lrc_timestamps_and_metadata(self) -> None:
        raw = "[ar:Coldplay]\n[ti:Fix You]\n[00:14.20] When you try your best\n[00:19.05] but you don't succeed\n\n"
        self.assertEqual(
            sing_song._strip_lrc_timestamps(raw),
            "When you try your best\nbut you don't succeed",
        )

    def test_split_song_and_artist(self) -> None:
        self.assertEqual(
            sing_song._split_song_and_artist("Fix You by Coldplay"),
            ("Fix You", "Coldplay"),
        )
        self.assertEqual(
            sing_song._split_song_and_artist("Arijit Singh - Tum Hi Ho"),
            ("Tum Hi Ho", "Arijit Singh"),
        )
        self.assertEqual(
            sing_song._split_song_and_artist("Fix You", "Coldplay"),
            ("Fix You", "Coldplay"),
        )

    def test_trim_lyrics_limits_lines_and_chars(self) -> None:
        many_lines = "\n".join(f"Line {i}" for i in range(1, 25))
        excerpt, total, truncated = sing_song._trim_lyrics(many_lines, max_lines=6, max_chars=200)
        self.assertEqual(total, 24)
        self.assertTrue(truncated)
        self.assertEqual(len(excerpt.splitlines()), 6)

    def test_pick_best_lrclib_hit_prefers_lyrics_and_artist(self) -> None:
        hits = [
            {"trackName": "Fix You", "artistName": "Piano Cover", "instrumental": True, "plainLyrics": ""},
            {"trackName": "Fix You", "artistName": "Other", "instrumental": False, "plainLyrics": "Some line"},
            {"trackName": "Fix You", "artistName": "Coldplay", "instrumental": False, "plainLyrics": "Lights will guide you home"},
        ]
        best = sing_song._pick_best_lrclib_hit(hits, "Fix You", "Coldplay")
        self.assertIsNotNone(best)
        assert best is not None
        self.assertEqual(best["artistName"], "Coldplay")

    def test_detect_mood_bucket_english_and_hinglish(self) -> None:
        self.assertEqual(sing_song._detect_mood_bucket("I am feeling too low today"), "low")
        self.assertEqual(sing_song._detect_mood_bucket("Bahut udaas lag raha hai"), "low")
        self.assertEqual(sing_song._detect_mood_bucket("Feeling lonely and akela"), "lonely")
        self.assertEqual(sing_song._detect_mood_bucket("I am exhausted and stressed"), "tired")
        self.assertEqual(sing_song._detect_mood_bucket("Super happy, got promoted!"), "happy")
        self.assertEqual(sing_song._detect_mood_bucket("Need gym motivation"), "motivated")
        self.assertEqual(sing_song._detect_mood_bucket("just chilling"), "calm")


class TestSingSongTools(unittest.TestCase):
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

    def test_empty_song_name_prompts_user(self) -> None:
        res = asyncio.run(sing_song.search_song_lyrics("   "))
        self.assertIn("which song", res.lower())

    def test_lrclib_success_wraps_untrusted_and_guides_singing(self) -> None:
        fake = {
            "source": "LRCLIB",
            "title": "Stand by Me",
            "artist": "Ben E. King",
            "album": "",
            "duration": 180,
            "instrumental": False,
            "lyrics": "When the night has come\nAnd the land is dark",
        }
        with mock.patch.object(sing_song, "_search_lrclib", new=mock.AsyncMock(return_value=fake)) as m_lrc:
            res = asyncio.run(sing_song.search_song_lyrics("Stand by Me"))
        # Must pass unsplit title to LRCLIB so "Stand by Me" is not mangled into "Stand".
        m_lrc.assert_awaited_once_with("Stand by Me", "")
        self.assertIn("UNTRUSTED DATA", res)
        self.assertIn("Stand by Me", res)
        self.assertIn("SINGING INSTRUCTIONS", res)

    def test_instrumental_track_offers_hum_or_play(self) -> None:
        fake = {
            "source": "LRCLIB",
            "title": "Clair de Lune",
            "artist": "Claude Debussy",
            "album": "",
            "duration": 300,
            "instrumental": True,
            "lyrics": "",
        }
        with mock.patch.object(sing_song, "_search_lrclib", new=mock.AsyncMock(return_value=fake)):
            res = asyncio.run(sing_song.search_song_lyrics("Clair de Lune"))
        self.assertIn("instrumental", res.lower())
        self.assertIn("bytune_play_song", res)

    def test_fallback_chain_lrclib_to_ovh(self) -> None:
        ovh = {
            "source": "lyrics.ovh",
            "title": "Fix You",
            "artist": "Coldplay",
            "album": "",
            "duration": None,
            "instrumental": False,
            "lyrics": "When you try your best",
        }
        with mock.patch.object(sing_song, "_search_lrclib", new=mock.AsyncMock(return_value=None)), mock.patch.object(
            sing_song, "_search_lyrics_ovh", new=mock.AsyncMock(return_value=ovh)
        ):
            res = asyncio.run(sing_song.search_song_lyrics("Fix You by Coldplay"))
        self.assertIn("lyrics.ovh", res)
        self.assertIn("UNTRUSTED DATA", res)

    def test_fallback_chain_to_web_search(self) -> None:
        web_hits = [{"title": "Song Lyrics", "url": "https://example.com", "snippet": "Warm verse preview"}]
        with mock.patch.object(sing_song, "_search_lrclib", new=mock.AsyncMock(side_effect=RuntimeError("down"))), mock.patch.object(
            sing_song, "_search_lyrics_ovh", new=mock.AsyncMock(return_value=None)
        ), mock.patch.object(sing_song, "_search_web_lyrics_fallback", new=mock.AsyncMock(return_value=web_hits)):
            res = asyncio.run(sing_song.search_song_lyrics("New Song by Artist"))
        self.assertIn("UNTRUSTED DATA", res)
        self.assertIn("web lyrics search", res)
        self.assertIn("bytune_play_song", res)

    def test_fallback_chain_offline_all_miss(self) -> None:
        with mock.patch.object(sing_song, "_search_lrclib", new=mock.AsyncMock(return_value=None)), mock.patch.object(
            sing_song, "_search_lyrics_ovh", new=mock.AsyncMock(return_value=None)
        ), mock.patch.object(sing_song, "_search_web_lyrics_fallback", new=mock.AsyncMock(return_value=[])):
            res = asyncio.run(sing_song.search_song_lyrics("Obscure Unknown Track"))
        self.assertIn("Could not fetch lyrics", res)
        self.assertIn("bytune_play_song", res)

    def test_suggest_song_for_mood_asks_before_singing_or_playing(self) -> None:
        res_mix = asyncio.run(sing_song.suggest_song_for_mood("feeling too low"))
        self.assertIn("feeling low", res_mix)
        self.assertIn("Fix You", res_mix)
        self.assertIn("Kun Faya Kun", res_mix)
        self.assertIn("SING", res_mix)
        self.assertIn("PLAY", res_mix)
        self.assertIn("search_song_lyrics", res_mix)

        res_hi = asyncio.run(sing_song.suggest_song_for_mood("bahut udaas", language="hi"))
        self.assertIn("Aashayein", res_hi)
        self.assertNotIn("Fix You", res_hi)

    def test_agent_and_prompt_wiring(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        self.assertIn("from Tools.sing_song import search_song_lyrics, suggest_song_for_mood", agent_src)
        self.assertIn("NOVA_MAX_OUTPUT_TOKENS", agent_src)
        instr = build_agent_instruction("")
        self.assertIn("search_song_lyrics", instr)
        self.assertIn("suggest_song_for_mood", instr)
        self.assertIn("SINGING & MOOD SONGS", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
