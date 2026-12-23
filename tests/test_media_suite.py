# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""End-to-end unit tests for Tools/media_suite.py using real FFmpeg."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import media_suite as ms
from prompts import build_agent_instruction


class TestMediaSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="nova_media_test_"))
        cls.vid_a = cls.tmp / "clip_a.mp4"
        cls.vid_b = cls.tmp / "clip_b.mp4"
        cls.aud_a = cls.tmp / "tone.wav"
        cls.img1 = cls.tmp / "s1.png"
        cls.img2 = cls.tmp / "s2.png"
        cls.srt = cls.tmp / "subs.srt"

        # Generate tiny 2-second 320x240 test videos with sine audio via lavfi.
        ms._run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=15",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", str(cls.vid_a),
            ]
        )
        ms._run_ffmpeg(
            [
                "-f", "lavfi", "-i", "color=c=blue:duration=1.5:size=320x240:rate=15",
                "-f", "lavfi", "-i", "sine=frequency=660:duration=1.5",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest", str(cls.vid_b),
            ]
        )
        ms._run_ffmpeg(
            ["-f", "lavfi", "-i", "sine=frequency=523:duration=1.5", str(cls.aud_a)]
        )
        Image.new("RGB", (320, 240), (220, 60, 60)).save(str(cls.img1))
        Image.new("RGB", (320, 240), (40, 180, 90)).save(str(cls.img2))
        cls.srt.write_text(
            "1\n00:00:00,000 --> 00:00:01,500\nHello Nova Subtitles\n",
            encoding="utf-8",
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_video_and_audio_format_conversions(self) -> None:
        for fmt in ("mp3", "m4a", "wav", "flac", "ogg", "opus"):
            out = self.tmp / f"extracted.{fmt}"
            res = ms._video_to_audio_sync(str(self.vid_a), output_format=fmt, output_path=str(out))
            self.assertIn(fmt.upper(), res)
            self.assertTrue(out.is_file() and out.stat().st_size > 100)

        # Normalize & trim video-to-mp3
        mp3_trim = self.tmp / "trim_norm.mp3"
        ms._video_to_audio_sync(
            str(self.vid_a),
            output_format="mp3",
            bitrate="128k",
            start="0.2",
            end="1.2",
            normalize=True,
            output_path=str(mp3_trim),
        )
        self.assertTrue(mp3_trim.is_file())

        # Audio-to-audio conversion
        flac_out = self.tmp / "conv.flac"
        res_a = ms._convert_audio_sync(str(self.aud_a), output_format="flac", volume=0.8, output_path=str(flac_out))
        self.assertIn("FLAC", res_a)
        self.assertTrue(flac_out.is_file())

        # Video container conversions (including mp4, mkv, avi, mov, webm)
        for vfmt in ("mkv", "avi", "mov", "webm"):
            vout = self.tmp / f"conv.{vfmt}"
            res_v = ms._convert_video_sync(str(self.vid_a), output_format=vfmt, quality="fast", output_path=str(vout))
            self.assertIn(vfmt.upper(), res_v)
            self.assertTrue(vout.is_file() and vout.stat().st_size > 500)

        # convert_video redirecting to audio
        mp3_redir = self.tmp / "redir.mp3"
        ms._convert_video_sync(str(self.vid_a), output_format="mp3", output_path=str(mp3_redir))
        self.assertTrue(mp3_redir.is_file())

    def test_gif_compress_trim_merge_audio_track(self) -> None:
        gif_out = self.tmp / "anim.gif"
        ms._video_to_gif_sync(str(self.vid_a), output_format="gif", duration=1.0, fps=8, width=200, output_path=str(gif_out))
        self.assertTrue(gif_out.is_file() and gif_out.stat().st_size > 100)

        webp_out = self.tmp / "anim.webp"
        ms._video_to_gif_sync(str(self.vid_a), output_format="webp", duration=1.0, fps=8, width=200, output_path=str(webp_out))
        self.assertTrue(webp_out.is_file() and webp_out.stat().st_size > 100)

        comp = self.tmp / "comp.mp4"
        res_c = ms._compress_video_sync(str(self.vid_a), level="high", output_path=str(comp))
        self.assertIn("Compressed", res_c)
        self.assertTrue(comp.is_file())

        trimmed = self.tmp / "trimmed.mp4"
        ms._trim_media_sync(str(self.vid_a), start="0.2", duration=1.0, accurate=True, output_path=str(trimmed))
        info = json.loads(ms._get_media_info_sync(str(trimmed)))
        self.assertAlmostEqual(info["duration_sec"], 1.0, delta=0.35)

        merged = self.tmp / "merged.mp4"
        ms._merge_media_sync([str(self.vid_a), str(self.vid_b)], output_path=str(merged))
        m_info = json.loads(ms._get_media_info_sync(str(merged)))
        self.assertGreater(m_info["duration_sec"], 2.8)

        muted = self.tmp / "muted.mp4"
        ms._audio_track_action_sync(str(self.vid_a), action="mute", output_path=str(muted))
        self.assertIsNone(json.loads(ms._get_media_info_sync(str(muted)))["audio"])

        replaced = self.tmp / "replaced.mp4"
        ms._audio_track_action_sync(str(self.vid_a), action="replace", audio_path=str(self.aud_a), output_path=str(replaced))
        self.assertIsNotNone(json.loads(ms._get_media_info_sync(str(replaced)))["audio"])

        mixed = self.tmp / "mixed.mp4"
        ms._audio_track_action_sync(str(self.vid_a), action="mix", audio_path=str(self.aud_a), audio_volume=0.5, output_path=str(mixed))
        self.assertIsNotNone(json.loads(ms._get_media_info_sync(str(mixed)))["audio"])

    def test_frames_slideshow_transform_subtitles_batch_prompts(self) -> None:
        frames_dir = self.tmp / "frames"
        ms._extract_frames_sync(str(self.vid_a), mode="count", count=3, image_format="jpg", output_dir=str(frames_dir))
        self.assertEqual(len(list(frames_dir.glob("*.jpg"))), 3)

        one_frame = self.tmp / "snap"
        ms._extract_frames_sync(str(self.vid_a), mode="at_time", at_time="0.5", image_format="png", output_dir=str(one_frame))
        self.assertEqual(len(list(one_frame.glob("*.png"))), 1)

        slide = self.tmp / "slide.mp4"
        ms._images_to_video_sync(
            [str(self.img1), str(self.img2)],
            audio_path=str(self.aud_a),
            seconds_per_image=0.8,
            resolution="320x240",
            fps=15,
            output_path=str(slide),
        )
        self.assertTrue(slide.is_file() and slide.stat().st_size > 500)

        xf = self.tmp / "xf.mp4"
        ms._transform_video_sync(str(self.vid_a), resolution="240x320", rotate=90, flip="h", speed=1.5, output_path=str(xf))
        xf_info = json.loads(ms._get_media_info_sync(str(xf)))
        self.assertEqual(xf_info["video"]["width"], 240)
        self.assertEqual(xf_info["video"]["height"], 320)

        sub_soft = self.tmp / "sub_soft.mkv"
        ms._add_subtitles_sync(str(self.vid_a), str(self.srt), mode="soft", output_path=str(sub_soft))
        self.assertTrue(sub_soft.is_file())

        sub_burn = self.tmp / "sub_burn.mp4"
        ms._add_subtitles_sync(str(self.vid_a), str(self.srt), mode="burn", output_path=str(sub_burn))
        self.assertTrue(sub_burn.is_file())

        batch_dir = self.tmp / "batch_out"
        res_b = ms._batch_convert_media_sync(
            f"{self.vid_a};{self.vid_b}", output_format="mp3", bitrate="128k", output_dir=str(batch_dir)
        )
        self.assertIn("2/2", res_b)
        self.assertEqual(len(list(batch_dir.glob("*.mp3"))), 2)

        instr = build_agent_instruction()
        self.assertIn("video_to_audio", instr)
        self.assertIn("convert_video", instr)
        self.assertIn("batch_convert_media", instr)

        # Ensure all 14 LiveKit function tools are decorated.
        tools = [k for k, v in vars(ms).items() if hasattr(v, "__livekit_tool_info")]
        self.assertEqual(len(tools), 14)


if __name__ == "__main__":
    unittest.main()
