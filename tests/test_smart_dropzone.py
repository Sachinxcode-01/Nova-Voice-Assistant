"""Unit tests for Tools.smart_dropzone (two-step preview/confirm flow + undo)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from Tools import smart_dropzone
from safety_gate import safety_gate


@pytest.fixture(autouse=True)
def _reset_safety_gate() -> None:
    prev_mode = safety_gate.mode
    safety_gate.mode = "background"
    safety_gate.abort_event.clear()
    yield
    safety_gate.mode = prev_mode
    safety_gate.abort_event.clear()


def _seed_folder(root: Path) -> None:
    (root / "report.pdf").write_bytes(b"pdf1")
    (root / "photo.png").write_bytes(b"img")
    (root / "setup.ps1").write_text("echo hi", encoding="utf-8")
    (root / "notes.txt").write_text("hello", encoding="utf-8")
    # Skipped items
    (root / "desktop.ini").write_text("sys", encoding="utf-8")
    (root / "app.lnk").write_bytes(b"lnk")
    (root / "movie.crdownload").write_bytes(b"partial")
    (root / ".hidden").write_text("h", encoding="utf-8")
    (root / "my_project").mkdir()
    (root / "my_project" / "main.py").write_text("pass", encoding="utf-8")


def test_preview_returns_immediately_without_moving(tmp_path: Path) -> None:
    _seed_folder(tmp_path)
    out = asyncio.run(smart_dropzone.organize_folder(str(tmp_path)))
    assert "4 file(s)" in out
    assert "confirmed=True" in out
    assert "Skipping 4" in out
    # Nothing moved during preview
    assert (tmp_path / "report.pdf").is_file()
    assert not (tmp_path / "Documents_PDF").exists()
    assert not (tmp_path / smart_dropzone.MANIFEST_NAME).exists()


def test_confirmed_moves_respects_categories_collisions_and_undo(tmp_path: Path) -> None:
    _seed_folder(tmp_path)
    # Pre-existing collision target must NOT be overwritten
    (tmp_path / "Documents_PDF").mkdir()
    (tmp_path / "Documents_PDF" / "report.pdf").write_bytes(b"existing")

    out = asyncio.run(smart_dropzone.organize_folder(str(tmp_path), confirmed=True))
    assert "Organized 4 file(s)" in out
    assert (tmp_path / "Documents_PDF" / "report.pdf").read_bytes() == b"existing"
    assert (tmp_path / "Documents_PDF" / "report_1.pdf").read_bytes() == b"pdf1"
    assert (tmp_path / "Images_Media" / "photo.png").is_file()
    # .ps1 lands in Installers_Executables, not Code_Scripts
    assert (tmp_path / "Installers_Executables" / "setup.ps1").is_file()
    assert (tmp_path / "Others" / "notes.txt").is_file()
    # Skipped items and folders untouched
    assert (tmp_path / "desktop.ini").is_file()
    assert (tmp_path / "app.lnk").is_file()
    assert (tmp_path / "movie.crdownload").is_file()
    assert (tmp_path / ".hidden").is_file()
    assert (tmp_path / "my_project" / "main.py").is_file()

    undo_out = asyncio.run(smart_dropzone.undo_last_folder_sort(str(tmp_path)))
    assert "Restored 4 file(s)" in undo_out
    assert (tmp_path / "report.pdf").read_bytes() == b"pdf1"
    assert (tmp_path / "photo.png").is_file()
    assert (tmp_path / "setup.ps1").is_file()
    assert (tmp_path / "notes.txt").is_file()
    assert not (tmp_path / smart_dropzone.MANIFEST_NAME).exists()


def test_dry_run_guide_and_abort_block_with_clear_reason(tmp_path: Path) -> None:
    _seed_folder(tmp_path)

    safety_gate.mode = "dry-run"
    msg = asyncio.run(smart_dropzone.organize_folder(str(tmp_path), confirmed=True))
    assert "dry-run" in msg.lower()
    assert (tmp_path / "report.pdf").is_file()

    safety_gate.mode = "guide"
    msg = asyncio.run(smart_dropzone.organize_folder(str(tmp_path), confirmed=True))
    assert "guide" in msg.lower()
    assert (tmp_path / "report.pdf").is_file()

    safety_gate.mode = "background"
    safety_gate.abort_event.set()
    msg = asyncio.run(smart_dropzone.organize_folder(str(tmp_path), confirmed=True))
    assert "abort" in msg.lower()
    assert (tmp_path / "report.pdf").is_file()
