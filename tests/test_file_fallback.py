"""Unit tests for fallback Downloads keyword search and media ranking in Tools/file_searching.py."""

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

from Tools import file_searching  # noqa: E402


class TestFileSearchFallback(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.dl = self.tmp / "Downloads"
        self.docs = self.tmp / "Documents"
        self.dl.mkdir()
        self.docs.mkdir()
        # Create realistic files including typo ('Wraped') and noise/non-media matches.
        (self.dl / "Github-Wraped-2026.mp4").write_bytes(b"mp4")
        (self.dl / "Github-API-KEY.txt").write_text("dummy", encoding="utf-8")
        (self.dl / "id_github.txt").write_text("dummy", encoding="utf-8")
        (self.dl / "freebuff-wrapped-2026-type.png").write_bytes(b"png")
        (self.dl / "random_notes.txt").write_text("notes", encoding="utf-8")
        self.orig_qf = dict(file_searching.QUICK_FOLDERS)
        file_searching.QUICK_FOLDERS["downloads"] = self.dl
        file_searching.QUICK_FOLDERS["documents"] = self.docs

    def tearDown(self) -> None:
        file_searching.QUICK_FOLDERS.clear()
        file_searching.QUICK_FOLDERS.update(self.orig_qf)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_typo_and_extra_word_match_best_media(self) -> None:
        out = asyncio.run(
            file_searching.find_and_open(
                "github wrapped video",
                search_in="downloads",
                open_result=False,
            )
        )
        self.assertIn("Github-Wraped-2026.mp4", out.splitlines()[2])

    def test_partial_keyword_prefers_playable_media(self) -> None:
        out = asyncio.run(
            file_searching.find_and_open(
                "github",
                search_in="downloads",
                find_type="file",
                open_result=False,
            )
        )
        self.assertIn("Github-Wraped-2026.mp4", out.splitlines()[2])

    def test_fallback_to_downloads_when_other_folder_misses(self) -> None:
        out = asyncio.run(
            file_searching.find_and_open(
                "wrapped",
                search_in="documents",
                find_type="file",
                open_result=False,
            )
        )
        self.assertIn("Downloads fallback", out)
        self.assertIn("Github-Wraped-2026.mp4", out)

    def test_truly_missing_returns_no_match(self) -> None:
        with mock.patch.object(file_searching, "_get_search_drives", return_value=[self.docs]):
            out = asyncio.run(
                file_searching.find_and_open(
                    "zzzz_no_such_file_999",
                    find_type="file",
                    open_result=False,
                )
            )
        self.assertIn("nahi mili", out)

    def test_vlc_play_query_uses_downloads_fallback(self) -> None:
        from Tools import vlc

        opened: list[Path] = []
        with mock.patch.object(file_searching, "_open_path", side_effect=opened.append):
            out = asyncio.run(vlc.vlc_play("github wrapped"))
        self.assertIn("Github-Wraped-2026.mp4", out)
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0].name, "Github-Wraped-2026.mp4")


if __name__ == "__main__":
    unittest.main(verbosity=2)
