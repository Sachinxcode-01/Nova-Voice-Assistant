# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for YouTube downloader helpers and tools in Tools/youtube_videos.py."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import youtube_videos as yv
from prompts import build_agent_instruction


class _FakeYDL:
    def __init__(self, opts: dict, info: dict) -> None:
        self.opts = opts
        self._info = info
        self.last_target: str | None = None
        self.last_download: bool | None = None

    def __enter__(self) -> "_FakeYDL":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def extract_info(self, target: str, download: bool = False) -> dict:
        self.last_target = target
        self.last_download = download
        return self._info

    def prepare_filename(self, entry: dict) -> str:
        return str(Path(self.opts["outtmpl"].split("%(")[0]) / f"{entry['title']} [{entry['id']}].webm")


class TestYouTubeDownloader(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_yt_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_normalize_target(self) -> None:
        self.assertEqual(
            yv._normalize_target("https://www.youtube.com/watch?v=abc"),
            "https://www.youtube.com/watch?v=abc",
        )
        self.assertEqual(yv._normalize_target("lofi hip hop"), "ytsearch1:lofi hip hop")
        with self.assertRaises(ValueError):
            yv._normalize_target("   ")
        with self.assertRaises(ValueError):
            yv._normalize_target("file:///etc/passwd")

    def test_build_ydl_opts_video_audio_and_subtitles(self) -> None:
        vopts = yv._build_ydl_opts(self.tmp, quality="1080p", output_format="mp4", subtitles=True)
        self.assertIn("height<=1080", vopts["format"])
        self.assertEqual(vopts["merge_output_format"], "mp4")
        self.assertTrue(vopts["noplaylist"])
        self.assertTrue(vopts["writesubtitles"])

        aopts = yv._build_ydl_opts(self.tmp, quality="audio", output_format="mp3", bitrate="320k")
        self.assertEqual(aopts["format"], "bestaudio/best")
        self.assertEqual(aopts["postprocessors"][0]["preferredcodec"], "mp3")
        self.assertEqual(aopts["postprocessors"][0]["preferredquality"], "320")

        popts = yv._build_ydl_opts(self.tmp, quality="720p", output_format="mkv", playlist=True)
        self.assertFalse(popts["noplaylist"])
        self.assertEqual(popts["merge_output_format"], "mkv")

        with self.assertRaises(ValueError):
            yv._build_ydl_opts(self.tmp, output_format="exe")

    def test_download_and_info_with_mocked_yt_dlp(self) -> None:
        target_mp3 = self.tmp / "Demo [xyz123].mp3"
        target_mp3.write_bytes(b"ID3" + b"\x00" * 1024)
        fake_info = {
            "id": "xyz123",
            "title": "Demo",
            "channel": "Nova Channel",
            "duration": 185,
            "view_count": 4200,
            "upload_date": "20261201",
            "webpage_url": "https://www.youtube.com/watch?v=xyz123",
            "formats": [
                {"height": 1080, "vcodec": "avc1"},
                {"height": 720, "vcodec": "avc1"},
                {"height": None, "vcodec": "none"},
            ],
            "requested_downloads": [{"filepath": str(target_mp3)}],
        }
        created: list[_FakeYDL] = []

        def _factory(opts: dict) -> _FakeYDL:
            inst = _FakeYDL(opts, fake_info)
            created.append(inst)
            return inst

        with mock.patch("yt_dlp.YoutubeDL", side_effect=_factory):
            res = yv._download_youtube_sync(
                "https://www.youtube.com/watch?v=xyz123",
                quality="audio",
                output_format="mp3",
                output_dir=str(self.tmp),
            )
            self.assertIn("Downloaded: Demo [xyz123].mp3", res)
            self.assertTrue(created[0].last_download)

            info_json = yv._get_youtube_info_sync("Demo query")
            parsed = json.loads(info_json)
            self.assertEqual(parsed["title"], "Demo")
            self.assertEqual(parsed["duration"], "03:05")
            self.assertEqual(parsed["available_resolutions"], ["1080p", "720p"])
            self.assertEqual(created[1].last_target, "ytsearch1:Demo query")
            self.assertFalse(created[1].last_download)

        instr = build_agent_instruction()
        self.assertIn("download_youtube", instr)
        self.assertIn("get_youtube_info", instr)
        self.assertTrue(hasattr(yv.download_youtube, "__livekit_tool_info"))
        self.assertTrue(hasattr(yv.get_youtube_info, "__livekit_tool_info"))

    def test_empty_query_returns_friendly_prompt(self) -> None:
        import asyncio

        res = asyncio.run(yv.download_youtube("   "))
        self.assertNotIn("Error", res)
        self.assertIn("YouTube link", res)
        info_res = asyncio.run(yv.get_youtube_info(""))
        self.assertNotIn("Error", info_res)
        self.assertIn("YouTube link", info_res)


if __name__ == "__main__":
    unittest.main()
