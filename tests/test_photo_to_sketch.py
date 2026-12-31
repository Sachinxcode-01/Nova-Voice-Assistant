"""Unit tests for Tools/photo_to_sketch.py and automatic upload sketch conversion."""

from __future__ import annotations

import asyncio
import io
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from Tools import continuity_bridge as cb
from Tools import photo_to_sketch as pts
from Tools.photo_to_sketch import convert_photo_to_sketch, photo_to_sketch


def _make_sample_photo(path: Path, mode: str = "RGB") -> None:
    img = Image.new(mode, (320, 240), (235, 228, 215, 255) if mode == "RGBA" else (235, 228, 215))
    draw = ImageDraw.Draw(img)
    draw.ellipse((60, 40, 180, 160), fill=(90, 120, 170), outline=(25, 25, 25), width=4)
    draw.rectangle((170, 90, 285, 205), fill=(195, 110, 85), outline=(20, 20, 20), width=3)
    draw.line((15, 210, 305, 30), fill=(40, 40, 40), width=3)
    if mode == "RGBA":
        draw.rectangle((0, 0, 50, 50), fill=(0, 0, 0, 0))
    img.save(path)


class TestPhotoToSketch(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_styles_produce_valid_sketch_pngs(self) -> None:
        src = self.tmp / "portrait.jpg"
        _make_sample_photo(src)
        for style in ("pencil", "charcoal", "ink"):
            out = self.tmp / f"out_{style}.png"
            result = convert_photo_to_sketch(src, output_path=out, style=style)
            self.assertEqual(result, out.resolve())
            self.assertTrue(result.is_file())
            with Image.open(result) as sk:
                self.assertEqual(sk.mode, "L")
                self.assertEqual(sk.size, (320, 240))
                arr = np.asarray(sk)
                # Sketch must contain both paper highlights and drawn dark strokes.
                self.assertGreater(int(arr.max()), 220)
                self.assertLess(int(arr.min()), 120)

    def test_rgba_transparency_and_error_handling(self) -> None:
        src = self.tmp / "cutout.png"
        _make_sample_photo(src, mode="RGBA")
        out = convert_photo_to_sketch(src, output_path=self.tmp / "cutout_sketch.png")
        with Image.open(out) as sk:
            arr = np.asarray(sk)
            # Transparent top-left corner should flatten to bright white paper.
            self.assertGreater(float(arr[:20, :20].mean()), 230.0)

        with self.assertRaises(FileNotFoundError):
            convert_photo_to_sketch(self.tmp / "missing.png")

        bad = self.tmp / "note.txt"
        bad.write_text("not an image", encoding="utf-8")
        with self.assertRaises(ValueError):
            convert_photo_to_sketch(bad)

    def test_tool_wrapper_and_agent_registration(self) -> None:
        src = self.tmp / "scene.png"
        _make_sample_photo(src)
        with mock.patch.object(pts, "_DEFAULT_OUTPUT_DIR", self.tmp / "sketches"):
            res = asyncio.run(photo_to_sketch(str(src), style="pencil", open_result=False))
        self.assertIn("pencil sketch", res)
        self.assertIn(".png", res)
        self.assertEqual(len(list((self.tmp / "sketches").glob("*.png"))), 1)

        agent_src = Path("agent.py").read_text(encoding="utf-8")
        m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", agent_src, re.S)
        self.assertIsNotNone(m)
        items = [
            line.strip().rstrip(",")
            for line in m.group(1).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("photo_to_sketch", items)
        self.assertEqual(len(items), len(set(items)))
        self.assertEqual(len(items), len(set(items)))


class TestContinuityAutoSketch(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.prev_db = os.environ.get("NOVA_DB_PATH")
        self.prev_files = os.environ.get("NOVA_CONTINUITY_DIR")
        os.environ["NOVA_DB_PATH"] = str(self.tmp / "nova.db")
        os.environ["NOVA_CONTINUITY_DIR"] = str(self.tmp / "handoff")

    def tearDown(self) -> None:
        if self.prev_db is None:
            os.environ.pop("NOVA_DB_PATH", None)
        else:
            os.environ["NOVA_DB_PATH"] = self.prev_db
        if self.prev_files is None:
            os.environ.pop("NOVA_CONTINUITY_DIR", None)
        else:
            os.environ["NOVA_CONTINUITY_DIR"] = self.prev_files
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_upload_auto_converts_image_and_respects_opt_out(self) -> None:
        sample_buf = io.BytesIO()
        img = Image.new("RGB", (200, 150), (240, 240, 240))
        ImageDraw.Draw(img).rectangle((40, 30, 160, 120), fill=(80, 90, 150), outline=(10, 10, 10), width=4)
        img.save(sample_buf, format="PNG")
        img_bytes = sample_buf.getvalue()

        with mock.patch.object(cb, "_files_dir", return_value=self.tmp / "files"):
            (self.tmp / "files").mkdir(parents=True, exist_ok=True)
            _, dest, mime, _ = cb._store_file_bytes("photo.png", img_bytes, "image/png")
            sketch_item = cb._maybe_auto_sketch_upload("photo.png", dest, mime, "phone", style="charcoal")
            self.assertIsNotNone(sketch_item)
            assert sketch_item is not None
            self.assertEqual(sketch_item["mime"], "image/png")
            self.assertIn("charcoal_sketch.png", sketch_item["content"])
            self.assertTrue(sketch_item["download_url"].startswith("/api/handoff/file/"))

            # Non-image upload is skipped cleanly.
            _, txt_dest, txt_mime, _ = cb._store_file_bytes("notes.txt", b"hello", "text/plain")
            self.assertIsNone(cb._maybe_auto_sketch_upload("notes.txt", txt_dest, txt_mime, "phone"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
