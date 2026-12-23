# ruff: noqa: E402
"""Unit tests for Tools/local_rag_tool.py (offline-safe, mocked DB/embedder)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf as fitz
from docx import Document

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import local_rag_tool as rag


class _FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def vector(self, _v):
        return self

    def text(self, _t):
        return self

    def where(self, _expr):
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def to_list(self):
        return self._rows


class _FakeTable:
    def __init__(self, rows):
        self.rows = list(rows)
        self.fts_built = False

    def add(self, new_rows):
        self.rows.extend(new_rows)

    def delete(self, expr):
        if "file_path = '" in expr:
            fp = expr.split("file_path = '", 1)[1].rstrip("'")
            self.rows = [r for r in self.rows if r["file_path"] != fp]

    def create_fts_index(self, _col, replace=True):
        self.fts_built = True

    def search(self, *_args, **_kwargs):
        return _FakeQuery(self.rows)


class _FakeDB:
    def __init__(self):
        self.table = None

    def table_names(self):
        return [rag.TABLE_NAME] if self.table is not None else []

    def open_table(self, _name):
        return self.table

    def create_table(self, _name, data):
        self.table = _FakeTable(data)
        return self.table


class TestLocalRagTool(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_rag_test_"))
        self.docs = self.tmp / "docs"
        self.docs.mkdir()
        self.rag_dir = self.tmp / "rag_db"
        self.env_patch = mock.patch.dict(os.environ, {"NOVA_RAG_DB_DIR": str(self.rag_dir)}, clear=False)
        self.env_patch.start()

        # Sample PDF
        self.pdf_path = self.docs / "os_manual.pdf"
        pdf = fitz.open()
        pg = pdf.new_page()
        pg.insert_text((72, 72), "Deadlock occurs when processes wait forever for resources.")
        pdf.save(str(self.pdf_path))
        pdf.close()

        # Sample DOCX
        self.docx_path = self.docs / "notes.docx"
        d = Document()
        d.add_paragraph("Virtual memory uses paging and TLB caching for fast translation.")
        d.save(str(self.docx_path))

        # Sample Python file
        self.py_path = self.docs / "helper.py"
        self.py_path.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_chunk_text_512_with_64_overlap(self) -> None:
        words = [f"w{i}" for i in range(1100)]
        chunks = rag.chunk_text(" ".join(words), chunk_tokens=512, overlap_tokens=64)
        self.assertGreaterEqual(len(chunks), 3)
        first = chunks[0].split()
        second = chunks[1].split()
        self.assertEqual(len(first), 512)
        self.assertEqual(first[-64:], second[:64])

    def test_extract_pdf_docx_and_code(self) -> None:
        pdf_pages = rag.extract_file_pages(self.pdf_path)
        self.assertEqual(pdf_pages[0][0], 1)
        self.assertIn("Deadlock", pdf_pages[0][1])

        docx_pages = rag.extract_file_pages(self.docx_path)
        self.assertIn("Virtual memory", docx_pages[0][1])

        py_pages = rag.extract_file_pages(self.py_path)
        self.assertIn("def add", py_pages[0][1])

    def test_incremental_index_skips_unchanged_and_validates_open_path(self) -> None:
        fake_db = _FakeDB()
        with (
            mock.patch.object(rag, "_open_db", return_value=fake_db),
            mock.patch.object(rag, "_embed_texts", side_effect=lambda ts: [[0.1, 0.2, 0.3] for _ in ts]),
            mock.patch.object(rag, "_emit_rag_event"),
        ):
            r1 = rag.index_folder_sync(str(self.docs))
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["indexed"], 3)
            self.assertEqual(r1["skipped"], 0)
            self.assertTrue(fake_db.table.fts_built)

            # Second run skips all 3 unchanged files
            r2 = rag.index_folder_sync(str(self.docs))
            self.assertEqual(r2["indexed"], 0)
            self.assertEqual(r2["skipped"], 3)

            # Hybrid search emits citations
            cits = rag.search_my_files_sync("deadlock", top_k=2)
            self.assertEqual(len(cits), 2)
            self.assertIn("fileName", cits[0])
            self.assertIn("pageNumber", cits[0])

            # Offline extractive summary fallback
            with mock.patch.dict(os.environ, {"NOVA_RAG_OFFLINE": "1", "GOOGLE_API_KEY": ""}, clear=False):
                summary = rag.summarize_local_document_sync("os_manual.pdf")
                self.assertIn("os_manual.pdf", summary)

        # Open path guardrail
        self.assertEqual(rag.validate_open_path(str(self.pdf_path)), self.pdf_path.resolve())
        outside = self.tmp / "secret.txt"
        outside.write_text("nope", encoding="utf-8")
        self.assertIsNone(rag.validate_open_path(str(outside)))


if __name__ == "__main__":
    unittest.main()

