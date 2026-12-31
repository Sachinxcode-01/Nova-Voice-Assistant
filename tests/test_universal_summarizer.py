"""Unit tests for Tools.universal_summarizer (fully offline — mocked Gemini/network)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from docx import Document
from pptx import Presentation

from Tools import student_progeess, universal_summarizer


def test_extract_docx_with_table(tmp_path: Path) -> None:
    p = tmp_path / "notes.docx"
    doc = Document()
    doc.add_paragraph("Project kickoff agenda covers milestones and risks.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Owner"
    table.cell(0, 1).text = "Task"
    table.cell(1, 0).text = "Asha"
    table.cell(1, 1).text = "Design API"
    doc.save(str(p))

    out = universal_summarizer._extract_docx(p)
    assert "Project kickoff agenda" in out
    assert "Asha | Design API" in out


def test_extract_excel_and_csv_stats(tmp_path: Path) -> None:
    xp = tmp_path / "sales.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Q1"
    ws.append(["Region", "Revenue"])
    ws.append(["North", 100])
    ws.append(["South", 200])
    wb.save(str(xp))

    x_out = universal_summarizer._extract_excel(xp)
    assert "[Sheet: Q1]" in x_out
    assert "Revenue" in x_out
    assert "sum=300.00" in x_out

    cp = tmp_path / "data.csv"
    cp.write_text("Item,Price\nPen,10\nBook,90\n", encoding="utf-8")
    c_out = universal_summarizer._extract_csv(cp)
    assert "Price" in c_out
    assert "sum=100.00" in c_out


def test_extract_pptx_with_notes(tmp_path: Path) -> None:
    p = tmp_path / "deck.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "AI Architecture"
    slide.placeholders[1].text = "Hybrid RAG and voice streaming"
    slide.notes_slide.notes_text_frame.text = "Mention latency numbers"
    prs.save(str(p))

    out = universal_summarizer._extract_pptx(p)
    assert "[Slide 1]" in out
    assert "AI Architecture" in out
    assert "Mention latency numbers" in out


def test_extract_pdf_text(tmp_path: Path) -> None:
    import fitz

    p = tmp_path / "sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Operating systems manage CPU scheduling, memory, and I/O devices efficiently.")
    doc.save(str(p))
    doc.close()

    txt, imgs = universal_summarizer._extract_pdf(p)
    assert "[Page 1]" in txt
    assert "CPU scheduling" in txt
    assert imgs == []


def test_summarize_image_offline_ocr_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    img = tmp_path / "board.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    monkeypatch.setattr(
        universal_summarizer,
        "_ocr_image_fallback",
        lambda path: "Meeting notes: Ship release candidate before Friday evening deadline.",
    )
    res = asyncio.run(universal_summarizer.summarize_file(str(img), detail="brief"))
    assert "UNTRUSTED DATA from file summary" in res
    assert "offline" in res.lower()
    assert "release candidate" in res.lower()


def test_summarize_docx_with_flashcards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVA_DB_PATH", str(tmp_path / "nova_u.db"))
    p = tmp_path / "chapter.docx"
    doc = Document()
    doc.add_paragraph("TCP uses a three-way handshake: SYN, SYN-ACK, ACK.")
    doc.save(str(p))

    monkeypatch.setattr(
        universal_summarizer,
        "_summarize_with_gemini_sync",
        lambda **kwargs: (
            "TL;DR: TCP establishes connections with a 3-way handshake.\n"
            '```json\n[{"question": "What are the TCP handshake flags?", "answer": "SYN, SYN-ACK, ACK"}]\n```'
        ),
    )
    res = asyncio.run(
        universal_summarizer.summarize_file(str(p), save_flashcards=True, student_name="Ravi")
    )
    assert "3-way handshake" in res
    assert "Saved 1 active-recall flashcard" in res
    student, _ = student_progeess.get_student_progress("Ravi")
    assert student["flashcards"][0]["answer"] == "SYN, SYN-ACK, ACK"


def test_audio_upload_cleaned_up_on_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "call.mp3"
    audio.write_bytes(b"mp3data")
    deleted: list[str] = []

    class _FakeFiles:
        def upload(self, file):
            return SimpleNamespace(name="files/aud99")

        def delete(self, name):
            deleted.append(name)

    class _FakeModels:
        def generate_content(self, model, contents):
            raise RuntimeError("api down")

    class _FakeClient:
        def __init__(self, api_key):
            self.files = _FakeFiles()
            self.models = _FakeModels()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    import google

    fake_types = SimpleNamespace()
    fake_genai = SimpleNamespace(Client=_FakeClient, types=fake_types)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setitem(__import__("sys").modules, "google.genai", fake_genai)
    monkeypatch.setitem(__import__("sys").modules, "google.genai.types", fake_types)
    monkeypatch.setattr(google, "genai", fake_genai, raising=False)

    with pytest.raises(RuntimeError, match="api down"):
        universal_summarizer._summarize_with_gemini_sync(
            kind="audio recording", title="call.mp3", audio_path=audio
        )
    assert deleted == ["files/aud99"]


def test_url_ssrf_blocked_and_youtube_delegated(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = asyncio.run(universal_summarizer.summarize_file("http://127.0.0.1:9000/secret"))
    assert "not allowed" in bad.lower()

    called: list[str] = []

    async def _fake_vid(**kwargs):
        called.append(kwargs["source"])
        return "VID_OK"

    monkeypatch.setattr(universal_summarizer, "summarize_video", _fake_vid)
    res = asyncio.run(universal_summarizer.summarize_file("https://youtu.be/abc123"))
    assert res == "VID_OK"
    assert called == ["https://youtu.be/abc123"]


def test_summarize_file_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "summarize_file" in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))
