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

from Tools import audio_studio, sing_song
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

    def test_infer_vocal_profile_matches_song_style(self) -> None:
        self.assertEqual(sing_song._infer_vocal_profile("Channa Mereya", "Arijit Singh")["bgm_mood"], "heartbreak_ballad")
        self.assertEqual(sing_song._infer_vocal_profile("Kesariya", "Arijit Singh")["bgm_mood"], "romantic_soft")
        self.assertEqual(sing_song._infer_vocal_profile("Kun Faya Kun", "A.R. Rahman")["bgm_mood"], "sufi_soulful")
        self.assertEqual(sing_song._infer_vocal_profile("Badtameez Dil", "Benny Dayal")["bgm_mood"], "upbeat_party")
        self.assertEqual(sing_song._infer_vocal_profile("Believer", "Imagine Dragons")["bgm_mood"], "anthem_energetic")
        self.assertEqual(sing_song._infer_vocal_profile("Chanda Mama", "")["bgm_mood"], "lullaby_dreamy")
        self.assertEqual(sing_song._infer_vocal_profile("Fix You", "Coldplay")["bgm_mood"], "sad_comfort")
        self.assertEqual(sing_song._infer_vocal_profile("Random Chill Tune", "")["bgm_mood"], "groovy_acoustic")

    def test_score_karaoke_entry_prefers_instrumental_over_full_vocal(self) -> None:
        full_video = {
            "title": "Kesariya Official Music Video Full Song | Arijit Singh",
            "uploader": "Sony Music",
            "duration": 268,
        }
        karaoke = {
            "title": "Kesariya Karaoke Instrumental Without Vocals | Arijit Singh",
            "uploader": "Karaoke Studio",
            "duration": 260,
        }
        self.assertGreater(
            audio_studio._score_karaoke_entry(karaoke, "Kesariya", "Arijit Singh"),
            audio_studio._score_karaoke_entry(full_video, "Kesariya", "Arijit Singh"),
        )


class TestSongBgmEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_bgm = audio_studio._BGM_DIR
        self.prev_cache = audio_studio._SONG_CACHE_DIR
        audio_studio._SONG_CACHE_DIR = self.tmp
        audio_studio._BGM_DIR = self.tmp / "bgm"

    def tearDown(self) -> None:
        audio_studio._player.stop_bgm()
        audio_studio._BGM_DIR = self.prev_bgm
        audio_studio._SONG_CACHE_DIR = self.prev_cache
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_mood_bgm_wav_creates_valid_musical_loops(self) -> None:
        import wave

        for mood in ("heartbreak_ballad", "upbeat_party", "sufi_soulful", "lullaby_dreamy"):
            wav_path = audio_studio._generate_mood_bgm_wav(mood, sample_rate=8000)
            self.assertTrue(wav_path.is_file(), f"Missing WAV for {mood}")
            with wave.open(str(wav_path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getframerate(), 8000)
                self.assertGreater(wf.getnframes(), 8000 * 5)

    def test_resolve_bgm_priority_cache_then_karaoke_then_mood(self) -> None:
        fake_dl = self.tmp / "bgm" / "kesariya_dl.wav"
        fake_dl.parent.mkdir(parents=True, exist_ok=True)
        fake_dl.write_bytes(b"RIFF" + b"\x00" * 3000)

        with mock.patch.object(audio_studio, "_find_cached_bgm_sync", return_value=None), mock.patch.object(
            audio_studio, "_download_karaoke_bgm_sync", return_value=fake_dl
        ):
            r_karaoke = audio_studio.resolve_song_bgm_sync("Kesariya", "Arijit Singh", "romantic_soft")
        self.assertEqual(r_karaoke["source"], "karaoke")
        self.assertEqual(r_karaoke["path"], fake_dl)

        with mock.patch.object(audio_studio, "_find_cached_bgm_sync", return_value=None), mock.patch.object(
            audio_studio, "_download_karaoke_bgm_sync", return_value=None
        ):
            r_mood = audio_studio.resolve_song_bgm_sync("Unknown Song", "", "heartbreak_ballad")
        self.assertEqual(r_mood["source"], "mood_bgm")
        self.assertTrue(r_mood["path"].is_file())

        with mock.patch.object(audio_studio, "_find_cached_bgm_sync", return_value=fake_dl), mock.patch.object(
            audio_studio, "_download_karaoke_bgm_sync"
        ) as m_dl:
            r_cache = audio_studio.resolve_song_bgm_sync("Kesariya", "Arijit Singh", "romantic_soft")
        self.assertEqual(r_cache["source"], "cache")
        m_dl.assert_not_called()

    def test_bgm_volume_and_control_actions(self) -> None:
        with mock.patch.object(audio_studio, "_mci_send"):
            audio_studio._player._bgm_current = {"path": "x.wav", "title": "x", "source": "mood_bgm"}
            up = asyncio.run(audio_studio.control_song_playback("louder"))
            self.assertIn("42%", up)
            down = asyncio.run(audio_studio.control_song_playback("softer"))
            self.assertIn("30%", down)
            stopped = asyncio.run(audio_studio.control_song_playback("bgm_stop"))
            self.assertIn("Stopped", stopped)
            self.assertFalse(audio_studio._player.is_bgm_playing())

    def test_bgm_cache_lru_prune_status_and_clear(self) -> None:
        import os

        audio_studio._BGM_DIR.mkdir(parents=True, exist_ok=True)
        mood = audio_studio._BGM_DIR / "mood_romantic_soft.wav"
        mood.write_bytes(b"\x00" * 50_000)
        old_f = audio_studio._BGM_DIR / "old_aaa.wav"
        new_f = audio_studio._BGM_DIR / "new_bbb.wav"
        old_f.write_bytes(b"\x00" * 700_000)
        new_f.write_bytes(b"\x00" * 700_000)
        os.utime(old_f, (1000, 1000))
        os.utime(new_f, (2000, 2000))

        removed = audio_studio._prune_bgm_cache_sync(max_mb=1.0)
        self.assertEqual(removed, 1)
        self.assertFalse(old_f.exists())
        self.assertTrue(new_f.exists())
        self.assertTrue(mood.exists())

        status = asyncio.run(audio_studio.control_song_playback("cache_status"))
        self.assertIn("1 track(s)", status)
        with mock.patch.object(audio_studio, "_mci_send"):
            cleared = asyncio.run(audio_studio.control_song_playback("clear_cache"))
        self.assertIn("Cleared 1", cleared)
        self.assertTrue(mood.exists())


class TestSingSongTools(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        os.environ["NOVA_DB_PATH"] = os.path.join(self.tmp, "test_nova.db")
        self._bgm_patcher = mock.patch.object(
            sing_song,
            "_maybe_start_song_bgm",
            return_value="BGM NOW PLAYING: Real karaoke/instrumental track softly at 30% volume.",
        )
        self.m_bgm = self._bgm_patcher.start()

    def tearDown(self) -> None:
        self._bgm_patcher.stop()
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
        self.assertIn("VOCAL DELIVERY PROFILE", res)
        self.assertIn("BGM NOW PLAYING", res)
        self.assertIn("SINGING INSTRUCTIONS", res)
        self.m_bgm.assert_called_once()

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
        self.assertIn("play_song_bgm", agent_src)
        self.assertIn("stop_song_bgm", agent_src)
        self.assertIn("stop_all_audio", agent_src)
        self.assertIn("NOVA_MAX_OUTPUT_TOKENS", agent_src)
        instr = build_agent_instruction("")
        self.assertIn("search_song_lyrics", instr)
        self.assertIn("suggest_song_for_mood", instr)
        self.assertIn("play_song_bgm", instr)
        self.assertIn("VOCAL DELIVERY PROFILE", instr)
        self.assertIn("SINGING & MOOD SONGS", instr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
