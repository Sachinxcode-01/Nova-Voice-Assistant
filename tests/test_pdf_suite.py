# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Comprehensive unit tests for Tools/pdf_suite.py (all 31 iLovePDF-style features)."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf as fitz
import openpyxl
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools import pdf_suite as ps
from prompts import build_agent_instruction


def _make_sample_pdf(
    path: Path, pages: int = 3, with_table: bool = False, with_image: bool = False
) -> Path:
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text(
            (72, 72), f"Document Heading {i + 1}", fontsize=22, fontname="helv"
        )
        pg.insert_text(
            (72, 115),
            f"This is body text on page {i + 1}. Email: secret{i + 1}@example.com",
            fontsize=11,
            fontname="helv",
        )
        pg.insert_text(
            (72, 140), f"Phone: +1-555-010-200{i}", fontsize=11, fontname="helv"
        )
        pg.insert_text((72, 165), "• First bullet item", fontsize=11, fontname="helv")
        pg.insert_text(
            (72, 185),
            "Visit Nova Docs",
            fontsize=11,
            fontname="helv",
            color=(0, 0, 0.8),
        )
        pg.insert_link(
            {
                "kind": fitz.LINK_URI,
                "from": fitz.Rect(70, 173, 180, 192),
                "uri": "https://example.com/docs",
            }
        )

        if with_table and i == 0:
            # Draw bordered 2x2 table so pdfplumber extracts it cleanly
            x0, y0, cw, rh = 72, 230, 140, 28
            for r in range(3):
                pg.draw_line((x0, y0 + r * rh), (x0 + 2 * cw, y0 + r * rh))
            for c in range(3):
                pg.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 2 * rh))
            pg.insert_text((x0 + 8, y0 + 18), "Name", fontsize=11)
            pg.insert_text((x0 + cw + 8, y0 + 18), "Score", fontsize=11)
            pg.insert_text((x0 + 8, y0 + rh + 18), "Alice", fontsize=11)
            pg.insert_text((x0 + cw + 8, y0 + rh + 18), "98", fontsize=11)

        if with_image and i == 0:
            img = Image.new("RGB", (320, 200), (40, 120, 200))
            d = ImageDraw.Draw(img)
            d.rectangle([20, 20, 300, 180], fill=(240, 180, 40))
            tmp_img = path.parent / f"_emb_{i}.png"
            img.save(str(tmp_img), "PNG")
            pg.insert_image(fitz.Rect(72, 340, 320, 495), filename=str(tmp_img))
            tmp_img.unlink(missing_ok=True)
    doc.save(str(path))
    doc.close()
    return path


def _make_sample_image(
    path: Path,
    size: tuple[int, int] = (400, 300),
    color: tuple[int, int, int] = (20, 100, 180),
) -> Path:
    img = Image.new("RGB", size, color)
    d = ImageDraw.Draw(img)
    d.rectangle(
        [40, 40, size[0] - 40, size[1] - 40],
        fill=(250, 250, 250),
        outline=(10, 10, 10),
        width=4,
    )
    d.text((70, 70), "SCANNED DOC", fill=(0, 0, 0))
    img.save(str(path))
    return path


class TestPdfSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_pdf_test_"))
        self.pdf_a = _make_sample_pdf(
            self.tmp / "doc_a.pdf", pages=3, with_table=True, with_image=True
        )
        self.pdf_b = _make_sample_pdf(self.tmp / "doc_b.pdf", pages=2)
        self.img1 = _make_sample_image(self.tmp / "page1.jpg", (500, 350))
        self.img2 = _make_sample_image(
            self.tmp / "page2.png", (350, 500), (180, 80, 40)
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_merge_split_rotate_organize_crop(self) -> None:
        merged = self.tmp / "merged.pdf"
        res = ps._merge_pdfs_sync([str(self.pdf_a), str(self.pdf_b)], str(merged))
        self.assertIn("5 pages", res)
        with fitz.open(str(merged)) as d:
            self.assertEqual(d.page_count, 5)

        split_dir = self.tmp / "split_out"
        res_s = ps._split_pdf_sync(
            str(merged), pages="1-2,3-5", mode="ranges", output_dir=str(split_dir)
        )
        self.assertIn("2 file(s)", res_s)
        parts = sorted(split_dir.glob("*.pdf"))
        self.assertEqual(len(parts), 2)
        with fitz.open(str(parts[0])) as d:
            self.assertEqual(d.page_count, 2)

        split_dir2 = self.tmp / "split_every"
        ps._split_pdf_sync(
            str(self.pdf_b), mode="every_page", output_dir=str(split_dir2)
        )
        self.assertEqual(len(list(split_dir2.glob("*.pdf"))), 2)

        rot_out = self.tmp / "rot.pdf"
        ps._rotate_pdf_sync(
            str(self.pdf_a), angle=90, pages="1,3", output_path=str(rot_out)
        )
        with fitz.open(str(rot_out)) as d:
            self.assertEqual(d[0].rotation, 90)
            self.assertEqual(d[1].rotation, 0)
            self.assertEqual(d[2].rotation, 90)

        org_out = self.tmp / "org.pdf"
        ps._organize_pdf_sync(
            str(self.pdf_a),
            order="3,1,2",
            delete_pages="2",
            insert_pdf=str(self.pdf_b),
            insert_at=0,
            output_path=str(org_out),
        )
        with fitz.open(str(org_out)) as d:
            self.assertEqual(d.page_count, 4)

        crop_out = self.tmp / "crop.pdf"
        ps._crop_pdf_sync(
            str(self.pdf_a), margins="10%", pages="1", output_path=str(crop_out)
        )
        with fitz.open(str(crop_out)) as d:
            self.assertLess(d[0].rect.width, 595)
            self.assertAlmostEqual(d[1].rect.width, 595, delta=1)

    def test_compress_repair_pdfa_page_numbers(self) -> None:
        comp = self.tmp / "comp.pdf"
        res = ps._compress_pdf_sync(
            str(self.pdf_a), level="high", output_path=str(comp)
        )
        self.assertIn("Compressed", res)
        self.assertTrue(comp.is_file())

        rep = self.tmp / "rep.pdf"
        res_r = ps._repair_pdf_sync(str(self.pdf_a), output_path=str(rep))
        self.assertIn("3 pages", res_r)

        pdfa = self.tmp / "archival.pdf"
        res_a = ps._pdf_to_pdfa_sync(str(self.pdf_a), level="2b", output_path=str(pdfa))
        self.assertIn("PDF/A-2B", res_a)
        with fitz.open(str(pdfa)) as d:
            xml = d.get_xml_metadata()
            self.assertIn("pdfaid:part", xml)
            self.assertIn(">2<", xml)

        num = self.tmp / "num.pdf"
        ps._add_page_numbers_sync(
            str(self.pdf_a),
            format_str="Page {n} of {total}",
            skip_first=True,
            output_path=str(num),
        )
        with fitz.open(str(num)) as d:
            self.assertNotIn("Page 1 of", d[0].get_text("text"))
            self.assertIn("Page 1 of 2", d[1].get_text("text"))

    def test_conversions_word_ppt_excel_markdown_jpg_images(self) -> None:
        docx_out = self.tmp / "out.docx"
        ps._pdf_to_word_sync(str(self.pdf_a), output_path=str(docx_out))
        self.assertTrue(docx_out.is_file())
        loaded_doc = Document(str(docx_out))
        full_docx = "\n".join(p.text for p in loaded_doc.paragraphs)
        self.assertIn("Document Heading 1", full_docx)

        pptx_out = self.tmp / "out.pptx"
        ps._pdf_to_powerpoint_sync(str(self.pdf_a), output_path=str(pptx_out))
        prs = Presentation(str(pptx_out))
        self.assertEqual(len(prs.slides), 3)

        xlsx_out = self.tmp / "out.xlsx"
        ps._pdf_to_excel_sync(str(self.pdf_a), output_path=str(xlsx_out))
        wb = openpyxl.load_workbook(str(xlsx_out))
        self.assertGreaterEqual(len(wb.sheetnames), 1)
        joined = " ".join(
            str(c.value or "") for row in wb.active.iter_rows() for c in row
        )
        self.assertIn("Alice", joined)

        md_out = self.tmp / "out.md"
        ps._pdf_to_markdown_sync(str(self.pdf_a), output_path=str(md_out))
        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("# Document Heading 1", md_text)
        self.assertIn("https://example.com/docs", md_text)
        self.assertIn("[Visit Nova Docs](https://example.com/docs)", md_text)
        self.assertIn("- First bullet item", md_text)
        self.assertIn("| Name | Score |", md_text)

        jpg_dir = self.tmp / "jpg_pages"
        ps._pdf_to_jpg_sync(
            str(self.pdf_a), mode="pages", dpi=100, output_dir=str(jpg_dir)
        )
        self.assertEqual(len(list(jpg_dir.glob("*.jpg"))), 3)

        ext_dir = self.tmp / "jpg_ext"
        ps._pdf_to_jpg_sync(str(self.pdf_a), mode="images", output_dir=str(ext_dir))
        self.assertGreaterEqual(len(list(ext_dir.glob("*.jpg"))), 1)

        img_pdf = self.tmp / "imgs.pdf"
        ps._images_to_pdf_sync(
            [str(self.img1), str(self.img2)],
            output_path=str(img_pdf),
            orientation="auto",
            page_size="A4",
            margin=20,
        )
        with fitz.open(str(img_pdf)) as d:
            self.assertEqual(d.page_count, 2)
            self.assertGreater(d[0].rect.width, d[0].rect.height)  # landscape auto
            self.assertGreater(d[1].rect.height, d[1].rect.width)  # portrait auto

    def test_edit_sign_watermark_redact_lock_unlock(self) -> None:
        edited = self.tmp / "edited.pdf"
        ops = [
            {
                "type": "text",
                "page": 1,
                "x": 72,
                "y": 550,
                "text": "Nova Edit Note",
                "font_size": 14,
                "color": "#ff0000",
            },
            {
                "type": "rect",
                "page": 1,
                "rect": [60, 520, 260, 570],
                "color": "#0000ff",
                "width": 2,
            },
            {
                "type": "circle",
                "page": 1,
                "rect": [300, 520, 360, 580],
                "color": "#00aa00",
            },
            {
                "type": "line",
                "page": 1,
                "p1": [72, 600],
                "p2": [400, 600],
                "color": "#000000",
            },
            {
                "type": "freehand",
                "page": 1,
                "points": [[72, 620], [100, 640], [140, 625]],
            },
            {"type": "highlight", "page": 1, "text": "body text"},
            {
                "type": "image",
                "page": 2,
                "x": 72,
                "y": 250,
                "width": 160,
                "height": 100,
                "path": str(self.img1),
            },
        ]
        ps._edit_pdf_sync(str(self.pdf_a), json.dumps(ops), str(edited))
        with fitz.open(str(edited)) as d:
            self.assertIn("Nova Edit Note", d[0].get_text("text"))

        signed = self.tmp / "signed.pdf"
        ps._sign_pdf_sync(
            str(self.pdf_a), page=1, signature_text="Sachin K.", output_path=str(signed)
        )
        with fitz.open(str(signed)) as d:
            self.assertIn("Sachin K.", d[0].get_text("text"))

        wm = self.tmp / "wm.pdf"
        res_wm = ps._watermark_pdf_sync(
            str(self.pdf_a),
            text="CONFIDENTIAL",
            opacity=0.2,
            rotation=30,
            output_path=str(wm),
        )
        self.assertIn("Watermarked 3 page(s)", res_wm)

        red = self.tmp / "redacted.pdf"
        ps._redact_pdf_sync(
            str(self.pdf_a),
            terms="body text",
            patterns="email,phone",
            output_path=str(red),
        )
        with fitz.open(str(red)) as d:
            txt = d[0].get_text("text")
            self.assertNotIn("secret1@example.com", txt)
            self.assertNotIn("+1-555-010-2000", txt)
            self.assertNotIn("body text", txt)

        locked = self.tmp / "locked.pdf"
        ps._protect_pdf_sync(
            str(self.pdf_a),
            user_password="s3cr3t!",
            permissions="print",
            output_path=str(locked),
        )
        with fitz.open(str(locked)) as d:
            self.assertTrue(d.needs_pass)
            self.assertFalse(d.authenticate("wrong"))
            self.assertTrue(d.authenticate("s3cr3t!"))

        unlocked = self.tmp / "unlocked.pdf"
        ps._unlock_pdf_sync(str(locked), password="s3cr3t!", output_path=str(unlocked))
        with fitz.open(str(unlocked)) as d:
            self.assertFalse(d.needs_pass)

    def test_forms_compare_scan_html_ai_tools(self) -> None:
        form_pdf = self.tmp / "form.pdf"
        specs = [
            {
                "page": 1,
                "name": "FullName",
                "type": "text",
                "rect": [72, 600, 300, 624],
            },
            {
                "page": 1,
                "name": "Agree",
                "type": "checkbox",
                "rect": [72, 640, 92, 660],
            },
            {
                "page": 1,
                "name": "Plan",
                "type": "dropdown",
                "rect": [72, 680, 220, 704],
                "options": ["Free", "Pro"],
            },
        ]
        ps._pdf_forms_sync(
            "create",
            str(self.pdf_b),
            fields_json=json.dumps(specs),
            output_path=str(form_pdf),
        )
        detected = json.loads(ps._pdf_forms_sync("detect", str(form_pdf)))
        self.assertEqual(detected["count"], 3)

        filled = self.tmp / "filled.pdf"
        ps._pdf_forms_sync(
            "fill",
            str(form_pdf),
            fields_json=json.dumps(
                {"FullName": "Nova User", "Agree": True, "Plan": "Pro"}
            ),
            output_path=str(filled),
        )
        det2 = {
            f["name"]: f["value"]
            for f in json.loads(ps._pdf_forms_sync("detect", str(filled)))["fields"]
        }
        self.assertEqual(det2["FullName"], "Nova User")
        self.assertEqual(det2["Plan"], "Pro")

        # Compare PDF
        cmp_out = self.tmp / "cmp.pdf"
        res_cmp = ps._compare_pdf_sync(
            str(self.pdf_a), str(self.pdf_b), output_path=str(cmp_out)
        )
        self.assertIn("Compared 3 page(s)", res_cmp)
        self.assertTrue(cmp_out.is_file())

        # Scan to PDF from image paths
        scan_out = self.tmp / "scan.pdf"
        res_sc = ps._scan_to_pdf_sync(
            output_path=str(scan_out),
            source="images",
            image_paths=f"{self.img1};{self.img2}",
            enhance=True,
        )
        self.assertIn("Scanned 2 page(s)", res_sc)

        # HTML to PDF (local file via headless Edge/Chrome)
        html_out = self.tmp / "html.pdf"
        res_h = ps._html_to_pdf_sync(
            "<html><body><h1>Hello PDF</h1><p>Test</p></body></html>",
            output_path=str(html_out),
        )
        self.assertIn("Converted HTML to PDF", res_h)
        self.assertTrue(html_out.is_file())
        with fitz.open(str(html_out)) as d:
            self.assertIn("Hello PDF", d[0].get_text("text"))

        # AI Summarize (mocked network)
        with mock.patch.object(
            ps, "_call_ai_text", return_value="- Key point 1\n- Key point 2"
        ):
            sum_out = self.tmp / "summary.md"
            res_sum = ps._summarize_pdf_sync(
                str(self.pdf_b), style="bullets", output_path=str(sum_out)
            )
            self.assertIn("Key point 1", res_sum)
            self.assertTrue(sum_out.is_file())

        # AI Translate (mocked network)
        def _fake_translate(_sys: str, payload: str, **_kw: object) -> str:
            arr = json.loads(payload)
            return json.dumps([f"TR:{s}" for s in arr])

        with mock.patch.object(ps, "_call_ai_text", side_effect=_fake_translate):
            tr_out = self.tmp / "tr.pdf"
            res_tr = ps._translate_pdf_sync(
                str(self.pdf_b),
                target_language="Spanish",
                pages="1",
                output_path=str(tr_out),
            )
            self.assertIn("Translated 1 page(s)", res_tr)
            with fitz.open(str(tr_out)) as d:
                self.assertIn("TR:", d[0].get_text("text"))

        # AI OCR fallback (mocked vision)
        with (
            mock.patch.object(ps, "_find_tesseract_exe", return_value=None),
            mock.patch.object(
                ps, "_call_ai_text", return_value="Recognized Invoice Total 420"
            ),
        ):
            ocr_out = self.tmp / "ocr.pdf"
            res_ocr = ps._ocr_pdf_sync(
                str(self.pdf_b), mode="auto", output_path=str(ocr_out)
            )
            self.assertIn("AI Vision fallback", res_ocr)
            with fitz.open(str(ocr_out)) as d:
                self.assertIn("Recognized Invoice Total 420", d[0].get_text("text"))

    def test_prompts_advertise_pdf_suite(self) -> None:
        instr = build_agent_instruction()
        self.assertIn("merge_pdfs", instr)
        self.assertIn("pdf_to_markdown", instr)
        self.assertIn("redact_pdf", instr)
        self.assertIn("translate_pdf", instr)


if __name__ == "__main__":
    unittest.main()
