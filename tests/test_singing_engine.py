# ruff: noqa: E402 — sys.path must include repo root before importing singing_engine
"""Unit tests for singing_engine.py (all heavy GPU/network calls mocked)."""

from __future__ import annotations

import asyncio
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import singing_engine as se


class TestSingingEngineHelpers(unittest.TestCase):
    def test_spotify_url_validation(self) -> None:
        self.assertTrue(se._is_spotify_url("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b"))
        self.assertTrue(se._is_spotify_url("https://open.spotify.com/intl-en/playlist/37i9dQZF1DX"))
        self.assertTrue(se._is_spotify_url("spotify:track:0VjIjW4GlUZAMYd2vXMi3b"))
        self.assertFalse(se._is_spotify_url("https://evil.example.com/track/abc"))
        self.assertFalse(se._is_spotify_url("Sing Kesariya"))

    def test_parse_lrc_multi_stamp_and_sort(self) -> None:
        raw = "[00:12.50][01:02.00] Chorus line\n[00:05.10] Opening line\n[ar:Test]\n"
        lines = se.parse_lrc(raw)
        self.assertEqual([ln.timestamp_s for ln in lines], [5.1, 12.5, 62.0])
        self.assertEqual(lines[0].text, "Opening line")
        self.assertEqual(lines[1].text, "Chorus line")

    def test_split_custom_lyrics_chunks_adds_music_tokens(self) -> None:
        chunks = se._split_custom_lyrics_chunks("Line one\nLine two\n" + "A" * 160, max_chars=80)
        self.assertGreaterEqual(len(chunks), 2)
        for chunk in chunks:
            self.assertTrue(chunk.startswith("♪ "))
            self.assertTrue(chunk.endswith(" ♪"))

    def test_find_cli_falls_back_to_venv_scripts_dir(self) -> None:
        with mock.patch("shutil.which", return_value=None):
            found = se._find_cli("spotdl")
        if (Path(sys.executable).resolve().parent / "spotdl.exe").is_file():
            self.assertIsNotNone(found)
            assert found is not None
            self.assertTrue(found.lower().endswith("spotdl.exe"))
        else:
            self.assertIsNone(found)


class TestSingingEnginePipelines(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.music_dir = self.tmp / "music"
        self.music_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir = self.tmp / "cache"
        self.cfg = se.SingingConfig(
            cache_dir=self.cache_dir,
            local_music_dirs=(self.music_dir,),
            device="cpu",
        )
        self.engine = se.SingingEngine(self.cfg)

    def tearDown(self) -> None:
        self.engine.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_local_fuzzy_match_handles_regional_names(self) -> None:
        song = self.music_dir / "Sonu Nigam - Mungaru Male.mp3"
        song.write_bytes(b"fake-audio")
        match = self.engine._match_local_track_sync("mungaru male")
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match.path, song)
        self.assertEqual(match.artist, "Sonu Nigam")

    def test_sing_song_full_flow_and_cache_hit(self) -> None:
        statuses: list[str] = []
        raw_wav = self.tmp / "raw.wav"
        voc_wav = self.tmp / "voc.wav"
        inst_wav = self.tmp / "inst.wav"
        conv_wav = self.tmp / "conv.wav"
        for p in (raw_wav, voc_wav, inst_wav, conv_wav):
            p.write_bytes(b"RIFFdemo")

        fake_track = se.TrackMetadata("ytmusic", "Kesariya", "Arijit Singh", raw_wav, duration_s=268)
        fake_lrc = se.LyricsResult(
            title="Kesariya",
            artist="Arijit Singh",
            lrc_text="[00:10.00] Kesariya tera ishq hai piya",
            plain_text="Kesariya tera ishq hai piya",
            source="lrclib",
            lrc_path=self.cache_dir / "lyrics" / "kesariya.lrc",
            lines=[se.LyricLine(10.0, "Kesariya tera ishq hai piya")],
        )
        fake_lrc.lrc_path.write_text(fake_lrc.lrc_text, encoding="utf-8")  # type: ignore[union-attr]

        def _fake_mix(_v: Path, _i: Path, out: Path) -> Path:
            out.write_bytes(b"RIFFmixed")
            return out

        with mock.patch.object(
            self.engine, "_resolve_audio", new=mock.AsyncMock(return_value=fake_track)
        ), mock.patch.object(
            self.engine, "fetch_synced_lyrics", new=mock.AsyncMock(return_value=fake_lrc)
        ), mock.patch.object(
            self.engine, "_separate_stems_sync", return_value=(voc_wav, inst_wav)
        ), mock.patch.object(
            self.engine, "_convert_vocals_rvc_sync", return_value=(conv_wav, True, "")
        ), mock.patch.object(
            self.engine, "_mix_stems_sync", side_effect=_fake_mix
        ):
            first = asyncio.run(
                self.engine.sing_song("Sing Kesariya", on_status_update=statuses.append)
            )
            self.assertTrue(first.ok)
            self.assertEqual(first.pipeline, "cover")
            self.assertFalse(first.cached)
            self.assertIsNotNone(first.output_path)
            self.assertIn("Warming up my voice...", statuses)
            self.assertIn("Ready to sing!", statuses)

            # Second call hits local cache immediately without reprocessing.
            statuses.clear()
            second = asyncio.run(
                self.engine.sing_song("Sing Kesariya", on_status_update=statuses.append)
            )
            self.assertTrue(second.ok)
            self.assertTrue(second.cached)
            self.assertEqual(second.pipeline, "cache")
            self.assertIsNotNone(second.lyrics)
            self.assertEqual(second.output_path, first.output_path)

    def test_sing_song_original_vocal_fallback_when_no_rvc_model(self) -> None:
        raw_wav = self.tmp / "raw2.wav"
        voc_wav = self.tmp / "voc2.wav"
        inst_wav = self.tmp / "inst2.wav"
        for p in (raw_wav, voc_wav, inst_wav):
            p.write_bytes(b"RIFFdemo")
        fake_track = se.TrackMetadata("local", "Demo", "Artist", raw_wav)

        def _fake_mix(_v: Path, _i: Path, out: Path) -> Path:
            out.write_bytes(b"RIFFmixed")
            return out

        with mock.patch.object(
            self.engine, "_resolve_audio", new=mock.AsyncMock(return_value=fake_track)
        ), mock.patch.object(
            self.engine, "fetch_synced_lyrics", new=mock.AsyncMock(return_value=None)
        ), mock.patch.object(
            self.engine, "_separate_stems_sync", return_value=(voc_wav, inst_wav)
        ), mock.patch.object(
            self.engine, "_mix_stems_sync", side_effect=_fake_mix
        ):
            res = asyncio.run(self.engine.sing_song("Demo"))
        self.assertTrue(res.ok)
        self.assertTrue(res.used_fallback)
        self.assertEqual(res.pipeline, "cover_original_vocals")
        self.assertTrue(res.warnings)

    def test_custom_lyrics_falls_back_from_acestep_to_bark_and_caches(self) -> None:
        statuses: list[str] = []

        def _fake_bark(_l: str, _s: str, out: Path) -> Path:
            out.write_bytes(b"RIFFbark")
            return out

        with mock.patch.object(
            self.engine, "_generate_acestep_sync", side_effect=RuntimeError("offline")
        ), mock.patch.object(
            self.engine, "_generate_bark_sync", side_effect=_fake_bark
        ):
            res = asyncio.run(
                self.engine.sing_custom_lyrics(
                    "Stars shine bright tonight",
                    "warm acoustic pop",
                    on_status_update=statuses.append,
                )
            )
        self.assertTrue(res.ok)
        self.assertEqual(res.pipeline, "bark")
        self.assertTrue(res.used_fallback)
        self.assertIn("Ready to sing!", statuses)

        # Cached replay succeeds even with both generators broken.
        with mock.patch.object(
            self.engine, "_generate_acestep_sync", side_effect=RuntimeError("offline")
        ), mock.patch.object(
            self.engine, "_generate_bark_sync", side_effect=RuntimeError("offline")
        ):
            replay = asyncio.run(
                self.engine.sing_custom_lyrics("Stars shine bright tonight", "warm acoustic pop")
            )
        self.assertTrue(replay.ok)
        self.assertTrue(replay.cached)

    def test_cache_summary_reports_valid_entries(self) -> None:
        summary = self.engine.get_cache_summary()
        self.assertEqual(summary["cached_songs"], 0)
        self.assertEqual(summary["device"], "cpu")
        self.assertFalse(summary["rvc_model_configured"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
