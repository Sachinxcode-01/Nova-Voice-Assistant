"""Complete PDF Suite for Nova (all 31 iLovePDF-style document tools).

Every tool works headlessly when file paths are provided, and falls back to a
Tkinter file picker when a path is omitted. Blocking PDF work runs in worker
threads via ``asyncio.to_thread`` so real-time voice stays responsive.
"""

from __future__ import annotations

import asyncio
import difflib
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import pymupdf as fitz  # PyMuPDF
from livekit.agents import function_tool
from PIL import Image, ImageDraw

try:
    import tkinter as tk
    from tkinter import filedialog

    _TK_AVAILABLE = True
except Exception:
    _TK_AVAILABLE = False

# =============================================================================
# SHARED HELPERS
# =============================================================================

_PAGE_SIZES: Dict[str, Tuple[float, float]] = {
    "a4": (595.28, 841.89),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
    "a3": (841.89, 1190.55),
    "a5": (419.53, 595.28),
}

_REDACT_PRESETS: Dict[str, str] = {
    "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "phone": r"(?:\+?\d[\d\s\-()]{7,}\d)",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "card": r"\b(?:\d[ -]*?){13,19}\b",
}

_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
_OFFICE_EXTS = (
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
)


def _downloads_dir() -> Path:
    d = Path.home() / "Downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _unique_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    idx = 1
    while True:
        cand = path.parent / f"{stem}_{idx}{suffix}"
        if not cand.exists():
            return cand
        idx += 1


def _resolve_output_path(
    source_path: str | Path,
    output_path: str = "",
    tag: str = "output",
    ext: str = ".pdf",
) -> Path:
    if output_path and output_path.strip():
        out = Path(output_path.strip()).expanduser()
        if out.is_dir():
            base = Path(source_path).stem if source_path else "document"
            return _unique_path(out / f"{base}_{tag}{ext}")
        out.parent.mkdir(parents=True, exist_ok=True)
        return out
    base = Path(source_path).stem if source_path else "document"
    return _unique_path(_downloads_dir() / f"{base}_{tag}{ext}")


def _pick_file(title: str, filetypes: Sequence[Tuple[str, str]]) -> str:
    if not _TK_AVAILABLE:
        return ""
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        p = filedialog.askopenfilename(title=title, filetypes=list(filetypes))
        root.destroy()
        return p or ""
    except Exception:
        return ""


def _pick_files(title: str, filetypes: Sequence[Tuple[str, str]]) -> List[str]:
    if not _TK_AVAILABLE:
        return []
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        paths = filedialog.askopenfilenames(title=title, filetypes=list(filetypes))
        root.destroy()
        return list(paths) if paths else []
    except Exception:
        return []


def _split_paths(raw: str | Sequence[str]) -> List[str]:
    if isinstance(raw, (list, tuple)):
        return [str(p).strip().strip('"').strip("'") for p in raw if str(p).strip()]
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(p).strip() for p in parsed if str(p).strip()]
        except ValueError:
            pass
    sep = (
        ";"
        if ";" in text
        else ("," if "," in text and not Path(text).exists() else "\n")
    )
    return [p.strip().strip('"').strip("'") for p in text.split(sep) if p.strip()]


def _ensure_input(
    path: str, title: str = "Select PDF", exts: Sequence[str] = (".pdf",)
) -> Path:
    val = (path or "").strip().strip('"').strip("'")
    if not val:
        ft = [
            ("Supported files", " ".join(f"*{e}" for e in exts)),
            ("All files", "*.*"),
        ]
        val = _pick_file(title, ft)
    if not val:
        raise ValueError("No file selected.")
    p = Path(val).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {p}")
    return p


def _ensure_inputs(
    raw: str | Sequence[str],
    title: str = "Select files",
    exts: Sequence[str] = (".pdf",),
) -> List[Path]:
    items = _split_paths(raw)
    if not items:
        ft = [
            ("Supported files", " ".join(f"*{e}" for e in exts)),
            ("All files", "*.*"),
        ]
        items = _pick_files(title, ft)
    if not items:
        raise ValueError("No files selected.")
    paths: List[Path] = []
    for item in items:
        p = Path(item).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        paths.append(p)
    return paths


def _parse_page_ranges(spec: str, total_pages: int) -> List[int]:
    """Parse 1-based page spec like '1-3,5,7-' into deduplicated 0-based indices."""
    if total_pages <= 0:
        return []
    text = (spec or "").strip().lower()
    if not text or text in ("all", "*"):
        return list(range(total_pages))
    out: List[int] = []
    for part in text.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            a_s, b_s = tok.split("-", 1)
            start = int(a_s.strip()) if a_s.strip() else 1
            end = int(b_s.strip()) if b_s.strip() else total_pages
            if start <= end:
                rng = range(start, end + 1)
            else:
                rng = range(start, end - 1, -1)
            for p in rng:
                if 1 <= p <= total_pages:
                    out.append(p - 1)
        else:
            p = int(tok)
            if 1 <= p <= total_pages:
                out.append(p - 1)
    return out


def _parse_range_groups(spec: str, total_pages: int) -> List[List[int]]:
    """Parse '1-2,3-4,5' into separate groups of 0-based page indices."""
    if not (spec or "").strip():
        return [[i] for i in range(total_pages)]
    groups: List[List[int]] = []
    for chunk in spec.split(","):
        idx = _parse_page_ranges(chunk.strip(), total_pages)
        if idx:
            groups.append(idx)
    return groups


def _parse_hex_color(
    value: str | Sequence[float] | None, default: Tuple[float, float, float] = (0, 0, 0)
) -> Tuple[float, float, float]:
    if value is None or value == "":
        return default
    if isinstance(value, (list, tuple)) and len(value) == 3:
        vals = [float(x) for x in value]
        if max(vals) > 1.0:
            vals = [v / 255.0 for v in vals]
        return (
            max(0.0, min(1.0, vals[0])),
            max(0.0, min(1.0, vals[1])),
            max(0.0, min(1.0, vals[2])),
        )
    s = str(value).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            return (
                int(s[0:2], 16) / 255.0,
                int(s[2:4], 16) / 255.0,
                int(s[4:6], 16) / 255.0,
            )
        except ValueError:
            pass
    named = {
        "black": (0.0, 0.0, 0.0),
        "white": (1.0, 1.0, 1.0),
        "red": (0.85, 0.1, 0.1),
        "blue": (0.05, 0.25, 0.75),
        "green": (0.1, 0.55, 0.2),
        "gray": (0.5, 0.5, 0.5),
        "grey": (0.5, 0.5, 0.5),
        "yellow": (1.0, 0.9, 0.2),
        "navy": (0.04, 0.18, 0.48),
    }
    return named.get(str(value).strip().lower(), default)


def _fmt_size(num_bytes: int) -> str:
    n = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024.0 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} GB"


def _find_browser_exe() -> Optional[str]:
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


def _find_tesseract_exe() -> Optional[str]:
    candidates = [
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    return None


def _find_unicode_font_path() -> Optional[str]:
    candidates = [
        r"C:\Windows\Fonts\Nirmala.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    return None


def _call_ai_text(
    system_prompt: str,
    user_prompt: str,
    image_bytes: bytes | None = None,
    mime: str = "image/png",
) -> str:
    """Call Gemini (preferred) with Groq text fallback using repo env keys."""
    google_key = (
        os.getenv("GOOGLE_API_KEY", "").strip()
        or os.getenv("GEMINI_API_KEY", "").strip()
    )
    if google_key:
        try:
            from google import genai
            from google.genai import types as genai_types

            client = genai.Client(api_key=google_key)
            model = (
                os.getenv("NOVA_PDF_AI_MODEL", "gemini-2.5-flash").strip()
                or "gemini-2.5-flash"
            )
            contents: List[Any] = [user_prompt]
            if image_bytes is not None:
                contents.append(
                    genai_types.Part.from_bytes(data=image_bytes, mime_type=mime)
                )
            resp = client.models.generate_content(
                model=model,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                ),
            )
            text = (getattr(resp, "text", None) or "").strip()
            if text:
                return text
        except Exception:
            if image_bytes is not None:
                raise

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key and image_bytes is None:
        import requests

        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("NOVA_PDF_GROQ_MODEL", "qwen/qwen3.8-27b"),
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 4096,
            },
            timeout=90,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()

    raise RuntimeError(
        "No AI API key configured (set GOOGLE_API_KEY/GEMINI_API_KEY or GROQ_API_KEY)."
    )


def _anchor_point(
    rect: fitz.Rect,
    position: str,
    margin: float,
    box_w: float = 0.0,
    box_h: float = 0.0,
) -> Tuple[float, float]:
    pos = (position or "bottom-center").strip().lower()
    if pos == "center":
        return ((rect.width - box_w) / 2.0, (rect.height - box_h) / 2.0)
    if "left" in pos:
        x = margin
    elif "right" in pos:
        x = rect.width - margin - box_w
    else:
        x = (rect.width - box_w) / 2.0
    if "top" in pos:
        y = margin
    elif "bottom" in pos:
        y = rect.height - margin - box_h
    else:
        y = (rect.height - box_h) / 2.0
    return (x, y)


def _run_tool(fn: Callable[..., str], *args: Any, **kwargs: Any) -> str:
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return f"Error: {exc}"


# =============================================================================
# CORE IMPLEMENTATIONS (pure sync functions, easy to test directly)
# =============================================================================


def _merge_pdfs_sync(input_paths: str | Sequence[str], output_path: str = "") -> str:
    files = _ensure_inputs(input_paths, "Select PDFs to merge", (".pdf",))
    if len(files) < 2:
        raise ValueError("Please provide at least 2 PDF files to merge.")
    out = _resolve_output_path(files[0], output_path, "merged", ".pdf")
    merged = fitz.open()
    try:
        for f in files:
            with fitz.open(str(f)) as src:
                merged.insert_pdf(src)
        total = merged.page_count
        merged.save(str(out), garbage=3, deflate=True)
    finally:
        merged.close()
    return f"Merged {len(files)} PDFs ({total} pages) -> {out}"


def _split_pdf_sync(
    input_path: str,
    pages: str = "",
    mode: str = "ranges",
    every_n: int = 1,
    output_dir: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to split", (".pdf",))
    out_dir = (
        Path(output_dir).expanduser()
        if output_dir.strip()
        else _downloads_dir() / f"{src_path.stem}_split"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []
    with fitz.open(str(src_path)) as doc:
        total = doc.page_count
        m = (mode or "ranges").strip().lower()
        if m == "every_page":
            groups = [[i] for i in range(total)]
        elif m == "every_n":
            step = max(1, int(every_n))
            groups = [
                list(range(i, min(i + step, total))) for i in range(0, total, step)
            ]
        else:
            groups = _parse_range_groups(pages, total)
        if not groups:
            raise ValueError("No valid pages matched the split specification.")
        for idx, grp in enumerate(groups, 1):
            sub = fitz.open()
            try:
                for pno in grp:
                    sub.insert_pdf(doc, from_page=pno, to_page=pno)
                dest = _unique_path(out_dir / f"{src_path.stem}_part{idx}.pdf")
                sub.save(str(dest), garbage=3, deflate=True)
                saved.append(dest)
            finally:
                sub.close()
    return f"Split {src_path.name} into {len(saved)} file(s) in {out_dir}"


def _compress_pdf_sync(
    input_path: str, level: str = "medium", output_path: str = ""
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to compress", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "compressed", ".pdf")
    lvl = (level or "medium").strip().lower()
    presets = {
        "low": (200, 150, 85),
        "medium": (150, 120, 65),
        "high": (100, 85, 45),
        "extreme": (72, 60, 30),
    }
    dpi_thresh, dpi_target, quality = presets.get(lvl, presets["medium"])
    before = src_path.stat().st_size
    with fitz.open(str(src_path)) as doc:
        try:
            doc.rewrite_images(
                dpi_threshold=dpi_thresh,
                dpi_target=dpi_target,
                quality=quality,
                lossy=True,
                lossless=True,
                set_to_gray=False,
            )
        except Exception:
            pass
        doc.save(
            str(out),
            garbage=4,
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            clean=True,
        )
    after = out.stat().st_size
    pct = ((before - after) / before * 100.0) if before > 0 else 0.0
    return f"Compressed ({lvl}): {_fmt_size(before)} -> {_fmt_size(after)} ({pct:.1f}% saved) -> {out}"


def _pdf_to_word_sync(input_path: str, output_path: str = "", pages: str = "") -> str:
    src_path = _ensure_input(input_path, "Select PDF to convert to Word", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "word", ".docx")
    try:
        from pdf2docx import Converter

        cv = Converter(str(src_path))
        try:
            if pages.strip():
                with fitz.open(str(src_path)) as d:
                    pidx = _parse_page_ranges(pages, d.page_count)
                cv.convert(str(out), pages=pidx)
            else:
                cv.convert(str(out))
        finally:
            cv.close()
        return f"Converted PDF to Word -> {out}"
    except Exception:
        # Structured fallback via python-docx + pdfplumber/PyMuPDF
        from docx import Document
        import pdfplumber

        docx = Document()
        with fitz.open(str(src_path)) as doc, pdfplumber.open(str(src_path)) as pp:
            indices = _parse_page_ranges(pages, doc.page_count)
            for pos, pno in enumerate(indices):
                if pos > 0:
                    docx.add_page_break()
                txt = doc[pno].get_text("text").strip()
                if txt:
                    for para in re.split(r"\n{2,}", txt):
                        docx.add_paragraph(para.replace("\n", " ").strip())
                for tbl in pp.pages[pno].extract_tables() or []:
                    if not tbl or not tbl[0]:
                        continue
                    t = docx.add_table(rows=len(tbl), cols=max(len(r) for r in tbl))
                    for ri, row in enumerate(tbl):
                        for ci, cell in enumerate(row):
                            t.cell(ri, ci).text = str(cell or "")
        docx.save(str(out))
        return f"Converted PDF to Word (structured fallback) -> {out}"


def _pdf_to_powerpoint_sync(
    input_path: str, output_path: str = "", as_images: bool = False, pages: str = ""
) -> str:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    src_path = _ensure_input(
        input_path, "Select PDF to convert to PowerPoint", (".pdf",)
    )
    out = _resolve_output_path(src_path, output_path, "slides", ".pptx")
    prs = Presentation()
    blank = prs.slide_layouts[6]

    with fitz.open(str(src_path)) as doc:
        indices = _parse_page_ranges(pages, doc.page_count)
        if not indices:
            raise ValueError("No valid pages to convert.")
        first_rect = doc[indices[0]].rect
        slide_w_in = 10.0
        slide_h_in = max(
            4.0,
            min(14.0, slide_w_in * (first_rect.height / max(1.0, first_rect.width))),
        )
        prs.slide_width = Inches(slide_w_in)
        prs.slide_height = Inches(slide_h_in)

        with tempfile.TemporaryDirectory() as td:
            for i, pno in enumerate(indices):
                page = doc[pno]
                slide = prs.slides.add_slide(blank)
                if as_images:
                    pix = page.get_pixmap(dpi=150, alpha=False)
                    img_p = Path(td) / f"s_{i}.jpg"
                    pix.save(str(img_p))
                    slide.shapes.add_picture(
                        str(img_p),
                        Inches(0),
                        Inches(0),
                        prs.slide_width,
                        prs.slide_height,
                    )
                    continue

                sx = slide_w_in / max(1.0, page.rect.width)
                sy = slide_h_in / max(1.0, page.rect.height)
                # Embed images first so text stays above them
                for img_i, img_info in enumerate(page.get_images(full=True)):
                    xref = img_info[0]
                    try:
                        rects = page.get_image_rects(xref)
                        if not rects:
                            continue
                        extracted = doc.extract_image(xref)
                        ext = extracted.get("ext", "png")
                        ip = Path(td) / f"p{i}_img{img_i}.{ext}"
                        ip.write_bytes(extracted["image"])
                        r = rects[0]
                        slide.shapes.add_picture(
                            str(ip),
                            Inches(max(0.0, r.x0 * sx)),
                            Inches(max(0.0, r.y0 * sy)),
                            Inches(max(0.1, r.width * sx)),
                            Inches(max(0.1, r.height * sy)),
                        )
                    except Exception:
                        continue

                data = page.get_text("dict")
                for blk in data.get("blocks", []):
                    if blk.get("type") != 0:
                        continue
                    lines = blk.get("lines", [])
                    if not lines:
                        continue
                    bbox = blk["bbox"]
                    left = max(0.0, bbox[0] * sx)
                    top = max(0.0, bbox[1] * sy)
                    w = max(0.5, (bbox[2] - bbox[0]) * sx + 0.15)
                    h = max(0.25, (bbox[3] - bbox[1]) * sy + 0.08)
                    tb = slide.shapes.add_textbox(
                        Inches(left), Inches(top), Inches(w), Inches(h)
                    )
                    tf = tb.text_frame
                    tf.word_wrap = True
                    for li, line in enumerate(lines):
                        p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
                        for sp in line.get("spans", []):
                            txt = sp.get("text", "")
                            if not txt:
                                continue
                            run = p.add_run()
                            run.text = txt
                            run.font.size = Pt(
                                max(
                                    7.0,
                                    min(
                                        60.0,
                                        float(sp.get("size", 11.0))
                                        * (
                                            slide_w_in
                                            * 72.0
                                            / max(1.0, page.rect.width)
                                        ),
                                    ),
                                )
                            )
                            run.font.bold = bool(int(sp.get("flags", 0)) & 16)
                            run.font.italic = bool(int(sp.get("flags", 0)) & 2)
                            rgb = int(sp.get("color", 0))
                            run.font.color.rgb = RGBColor(
                                (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
                            )
    prs.save(str(out))
    return f"Converted PDF to PowerPoint ({len(indices)} slide(s)) -> {out}"


def _pdf_to_excel_sync(input_path: str, output_path: str = "", pages: str = "") -> str:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    import pdfplumber

    src_path = _ensure_input(input_path, "Select PDF to convert to Excel", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "excel", ".xlsx")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF")
    sheets = 0

    with pdfplumber.open(str(src_path)) as pp:
        indices = _parse_page_ranges(pages, len(pp.pages))
        for pno in indices:
            page = pp.pages[pno]
            tables = page.extract_tables() or []
            if tables:
                for ti, tbl in enumerate(tables, 1):
                    ws = wb.create_sheet(title=f"P{pno + 1}_T{ti}"[:31])
                    for ri, row in enumerate(tbl, 1):
                        cleaned = ["" if c is None else str(c).strip() for c in row]
                        ws.append(cleaned)
                        if ri == 1:
                            for cell in ws[1]:
                                cell.fill = hdr_fill
                                cell.font = hdr_font
                    ws.freeze_panes = "A2"
                    for col in ws.columns:
                        width = max(len(str(c.value or "")) for c in col) + 3
                        ws.column_dimensions[col[0].column_letter].width = min(
                            60, max(10, width)
                        )
                    sheets += 1
            else:
                text = page.extract_text(layout=True) or ""
                rows = [
                    re.split(r"\s{2,}", ln.strip())
                    for ln in text.splitlines()
                    if ln.strip()
                ]
                if rows:
                    ws = wb.create_sheet(title=f"Page_{pno + 1}"[:31])
                    for r in rows:
                        ws.append(r)
                    for col in ws.columns:
                        width = max(len(str(c.value or "")) for c in col) + 3
                        ws.column_dimensions[col[0].column_letter].width = min(
                            60, max(10, width)
                        )
                    sheets += 1
    if sheets == 0:
        ws = wb.create_sheet(title="Sheet1")
        ws.append(["No extractable text or tables found."])
    wb.save(str(out))
    return f"Converted PDF to Excel ({sheets} sheet(s)) -> {out}"


def _office_to_pdf_sync(input_path: str, output_path: str = "") -> str:
    src_path = _ensure_input(
        input_path, "Select Word/Excel/PowerPoint file", _OFFICE_EXTS
    )
    ext = src_path.suffix.lower()
    out = _resolve_output_path(src_path, output_path, "converted", ".pdf")

    # 1. Try Microsoft Office COM on Windows
    if os.name == "nt" and ext in (".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"):
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            app = None
            doc_obj = None
            try:
                if ext in (".doc", ".docx"):
                    app = win32com.client.DispatchEx("Word.Application")
                    app.Visible = False
                    doc_obj = app.Documents.Open(str(src_path), ReadOnly=True)
                    doc_obj.SaveAs(str(out), FileFormat=17)
                elif ext in (".xls", ".xlsx"):
                    app = win32com.client.DispatchEx("Excel.Application")
                    app.Visible = False
                    doc_obj = app.Workbooks.Open(str(src_path), ReadOnly=True)
                    doc_obj.ExportAsFixedFormat(0, str(out))
                else:
                    app = win32com.client.DispatchEx("PowerPoint.Application")
                    doc_obj = app.Presentations.Open(str(src_path), WithWindow=False)
                    doc_obj.SaveAs(str(out), 32)
                return f"Converted {src_path.name} to PDF -> {out}"
            finally:
                try:
                    if doc_obj is not None:
                        doc_obj.Close(False)
                except Exception:
                    pass
                try:
                    if app is not None:
                        app.Quit()
                except Exception:
                    pass
                pythoncom.CoUninitialize()
        except Exception as com_err:
            last_err = str(com_err)
    else:
        last_err = "MS Office COM unavailable"

    # 2. Fallback: LibreOffice headless
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if (
        not soffice
        and Path(r"C:\Program Files\LibreOffice\program\soffice.exe").is_file()
    ):
        soffice = r"C:\Program Files\LibreOffice\program\soffice.exe"
    if soffice:
        with tempfile.TemporaryDirectory() as td:
            res = subprocess.run(
                [
                    soffice,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    td,
                    str(src_path),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            generated = Path(td) / f"{src_path.stem}.pdf"
            if res.returncode == 0 and generated.is_file():
                shutil.move(str(generated), str(out))
                return f"Converted {src_path.name} to PDF (LibreOffice) -> {out}"
            last_err = res.stderr.strip() or res.stdout.strip() or last_err

    raise RuntimeError(
        f"Could not convert {src_path.name} to PDF (install MS Office or LibreOffice). Detail: {last_err}"
    )


def _edit_pdf_sync(input_path: str, operations_json: str, output_path: str = "") -> str:
    src_path = _ensure_input(input_path, "Select PDF to edit", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "edited", ".pdf")
    ops = (
        json.loads(operations_json)
        if isinstance(operations_json, str)
        else operations_json
    )
    if not isinstance(ops, list) or not ops:
        raise ValueError(
            "operations_json must be a non-empty JSON list of edit operations."
        )

    applied = 0
    with fitz.open(str(src_path)) as doc:
        for op in ops:
            if not isinstance(op, dict):
                continue
            pno = max(0, min(doc.page_count - 1, int(op.get("page", 1)) - 1))
            page = doc[pno]
            kind = str(op.get("type", "")).strip().lower()
            color = _parse_hex_color(op.get("color", "#000000"))
            fill = _parse_hex_color(op["fill"]) if op.get("fill") else None
            stroke_w = float(op.get("width", 1.5))

            if kind == "text":
                pt = fitz.Point(float(op.get("x", 50)), float(op.get("y", 50)))
                page.insert_text(
                    pt,
                    str(op.get("text", "")),
                    fontsize=float(op.get("font_size", 12)),
                    fontname=str(op.get("font", "helv")),
                    color=color,
                    rotate=int(op.get("rotate", 0)),
                )
                applied += 1
            elif kind == "image":
                img_p = Path(str(op["path"])).expanduser().resolve()
                if not img_p.is_file():
                    raise FileNotFoundError(f"Image not found: {img_p}")
                x = float(op.get("x", 50))
                y = float(op.get("y", 50))
                w = float(op.get("width", 150))
                h = float(op.get("height", 100))
                page.insert_image(
                    fitz.Rect(x, y, x + w, y + h),
                    filename=str(img_p),
                    keep_proportion=True,
                )
                applied += 1
            elif kind == "rect":
                r = fitz.Rect(*[float(v) for v in op["rect"]])
                page.draw_rect(r, color=color, fill=fill, width=stroke_w)
                applied += 1
            elif kind == "circle":
                r = fitz.Rect(*[float(v) for v in op["rect"]])
                page.draw_oval(r, color=color, fill=fill, width=stroke_w)
                applied += 1
            elif kind == "line":
                p1 = fitz.Point(*[float(v) for v in op["p1"]])
                p2 = fitz.Point(*[float(v) for v in op["p2"]])
                page.draw_line(p1, p2, color=color, width=stroke_w)
                applied += 1
            elif kind in ("freehand", "ink"):
                pts = [[(float(x), float(y)) for x, y in op["points"]]]
                annot = page.add_ink_annot(pts)
                annot.set_colors(stroke=color)
                annot.set_border(width=stroke_w)
                annot.update()
                applied += 1
            elif kind == "highlight":
                if op.get("rect"):
                    rects = [fitz.Rect(*[float(v) for v in op["rect"]])]
                else:
                    rects = page.search_for(str(op.get("text", "")))
                for r in rects:
                    annot = page.add_highlight_annot(r)
                    annot.set_colors(
                        stroke=_parse_hex_color(op.get("color", "#FFE066"))
                    )
                    annot.update()
                    applied += 1
        doc.save(str(out), garbage=3, deflate=True)
    return f"Applied {applied} edit(s) -> {out}"


def _pdf_to_jpg_sync(
    input_path: str, mode: str = "pages", dpi: int = 150, output_dir: str = ""
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to export as JPG", (".pdf",))
    out_dir = (
        Path(output_dir).expanduser()
        if output_dir.strip()
        else _downloads_dir() / f"{src_path.stem}_jpg"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    m = (mode or "pages").strip().lower()
    with fitz.open(str(src_path)) as doc:
        if m == "images":
            seen = set()
            for pno in range(doc.page_count):
                for info in doc[pno].get_images(full=True):
                    xref = info[0]
                    if xref in seen:
                        continue
                    seen.add(xref)
                    data = doc.extract_image(xref)
                    from io import BytesIO

                    img = Image.open(BytesIO(data["image"]))
                    if img.mode in ("RGBA", "LA", "P"):
                        bg = Image.new("RGB", img.size, (255, 255, 255))
                        rgba = img.convert("RGBA")
                        bg.paste(rgba, mask=rgba.split()[-1])
                        img = bg
                    else:
                        img = img.convert("RGB")
                    dest = _unique_path(out_dir / f"{src_path.stem}_img{saved + 1}.jpg")
                    img.save(str(dest), "JPEG", quality=92)
                    saved += 1
        else:
            for pno in range(doc.page_count):
                pix = doc[pno].get_pixmap(dpi=max(72, min(400, int(dpi))), alpha=False)
                dest = _unique_path(out_dir / f"{src_path.stem}_page{pno + 1}.jpg")
                pix.save(str(dest), jpg_quality=92)
                saved += 1
    return f"Exported {saved} JPG file(s) ({m}) to {out_dir}"


def _images_to_pdf_sync(
    image_paths: str | Sequence[str],
    output_path: str = "",
    orientation: str = "portrait",
    page_size: str = "A4",
    margin: float = 18.0,
) -> str:
    files = _ensure_inputs(image_paths, "Select images to convert to PDF", _IMAGE_EXTS)
    out = _resolve_output_path(files[0], output_path, "images", ".pdf")
    ps_key = (page_size or "A4").strip().lower()
    orient = (orientation or "portrait").strip().lower()
    mg = max(0.0, float(margin))

    pdf = fitz.open()
    try:
        for img_p in files:
            with Image.open(str(img_p)) as im:
                if im.mode in ("RGBA", "LA", "P"):
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    rgba = im.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    im_rgb = bg
                else:
                    im_rgb = im.convert("RGB")
                iw, ih = im_rgb.size
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tmp_jpg = Path(tf.name)
                try:
                    im_rgb.save(str(tmp_jpg), "JPEG", quality=92)
                    if ps_key == "fit":
                        pw, ph = float(iw) + 2 * mg, float(ih) + 2 * mg
                    else:
                        bw, bh = _PAGE_SIZES.get(ps_key, _PAGE_SIZES["a4"])
                        if orient == "landscape" or (orient == "auto" and iw > ih):
                            pw, ph = max(bw, bh), min(bw, bh)
                        else:
                            pw, ph = min(bw, bh), max(bw, bh)
                    page = pdf.new_page(width=pw, height=ph)
                    target = fitz.Rect(
                        mg, mg, max(mg + 1, pw - mg), max(mg + 1, ph - mg)
                    )
                    page.insert_image(
                        target, filename=str(tmp_jpg), keep_proportion=True
                    )
                finally:
                    tmp_jpg.unlink(missing_ok=True)
        pdf.save(str(out), garbage=3, deflate=True)
    finally:
        pdf.close()
    return f"Created PDF from {len(files)} image(s) -> {out}"


def _sign_pdf_sync(
    input_path: str,
    page: int = 1,
    signature_text: str = "",
    signature_image: str = "",
    x: float = 50.0,
    y: float = 700.0,
    width: float = 180.0,
    height: float = 55.0,
    color: str = "#0B2D7A",
    include_date: bool = True,
    output_path: str = "",
) -> str:
    if not signature_text.strip() and not signature_image.strip():
        raise ValueError("Provide either signature_text or signature_image.")
    src_path = _ensure_input(input_path, "Select PDF to sign", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "signed", ".pdf")
    rgb = _parse_hex_color(color, (0.04, 0.18, 0.48))

    with fitz.open(str(src_path)) as doc:
        pno = max(0, min(doc.page_count - 1, int(page) - 1))
        pg = doc[pno]
        rect = fitz.Rect(x, y, x + width, y + height)
        if signature_image.strip():
            sig_p = Path(signature_image.strip()).expanduser().resolve()
            if not sig_p.is_file():
                raise FileNotFoundError(f"Signature image not found: {sig_p}")
            pg.insert_image(rect, filename=str(sig_p), keep_proportion=True)
        else:
            pg.insert_text(
                fitz.Point(x + 4, y + height * 0.62),
                signature_text.strip(),
                fontsize=min(32.0, max(14.0, height * 0.5)),
                fontname="tiit",  # Times-Italic for handwritten feel
                color=rgb,
            )
            pg.draw_line(
                fitz.Point(x, y + height * 0.78),
                fitz.Point(x + width, y + height * 0.78),
                color=rgb,
                width=0.8,
            )
        if include_date:
            pg.insert_text(
                fitz.Point(x + 4, y + height + 10),
                f"Signed: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                fontsize=7.5,
                fontname="helv",
                color=(0.35, 0.35, 0.35),
            )
        doc.save(str(out), garbage=3, deflate=True)
    return f"Signed page {pno + 1} -> {out}"


def _watermark_pdf_sync(
    input_path: str,
    text: str = "",
    image_path: str = "",
    opacity: float = 0.25,
    rotation: float = 45.0,
    font_size: float = 48.0,
    color: str = "#808080",
    position: str = "center",
    pages: str = "",
    output_path: str = "",
) -> str:
    if not text.strip() and not image_path.strip():
        raise ValueError("Provide watermark text or image_path.")
    src_path = _ensure_input(input_path, "Select PDF to watermark", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "watermarked", ".pdf")
    op = max(0.05, min(1.0, float(opacity)))
    rgb = _parse_hex_color(color, (0.5, 0.5, 0.5))
    pos = (position or "center").strip().lower()

    wm_tmp: Optional[Path] = None
    try:
        if image_path.strip():
            ip = Path(image_path.strip()).expanduser().resolve()
            if not ip.is_file():
                raise FileNotFoundError(f"Watermark image not found: {ip}")
            with Image.open(str(ip)) as im:
                rgba = im.convert("RGBA")
                alpha = rgba.split()[-1].point(lambda a: int(a * op))
                rgba.putalpha(alpha)
                if rotation % 360 != 0:
                    rgba = rgba.rotate(rotation, expand=True, resample=Image.BICUBIC)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    wm_tmp = Path(tf.name)
                rgba.save(str(wm_tmp), "PNG")

        with fitz.open(str(src_path)) as doc:
            indices = _parse_page_ranges(pages, doc.page_count)
            for pno in indices:
                pg = doc[pno]
                rect = pg.rect
                if wm_tmp is not None:
                    w = min(rect.width * 0.5, 280.0)
                    h = min(rect.height * 0.5, 280.0)
                    if pos == "tile":
                        for ty in range(40, int(rect.height), 220):
                            for tx in range(40, int(rect.width), 240):
                                pg.insert_image(
                                    fitz.Rect(tx, ty, tx + 140, ty + 140),
                                    filename=str(wm_tmp),
                                    keep_proportion=True,
                                    overlay=True,
                                )
                    else:
                        ax, ay = _anchor_point(rect, pos, 36.0, w, h)
                        pg.insert_image(
                            fitz.Rect(ax, ay, ax + w, ay + h),
                            filename=str(wm_tmp),
                            keep_proportion=True,
                            overlay=True,
                        )
                else:
                    label = text.strip()
                    tw = fitz.get_text_length(
                        label, fontname="helv", fontsize=font_size
                    )
                    # Render rotated text watermark onto transparent PNG so arbitrary angles work cleanly
                    rot_png = _render_text_watermark_png(
                        label, font_size, rgb, op, rotation
                    )
                    try:
                        with Image.open(str(rot_png)) as im:
                            iw, ih = im.size
                        if pos == "tile":
                            step_x = max(180, int(iw * 1.15))
                            step_y = max(140, int(ih * 1.25))
                            for ty in range(0, int(rect.height), step_y):
                                for tx in range(0, int(rect.width), step_x):
                                    pg.insert_image(
                                        fitz.Rect(tx, ty, tx + iw * 0.5, ty + ih * 0.5),
                                        filename=str(rot_png),
                                        keep_proportion=True,
                                        overlay=True,
                                    )
                        else:
                            dw = min(rect.width * 0.85, iw * 0.6 if iw > 0 else tw)
                            dh = dw * (ih / max(1, iw))
                            ax, ay = _anchor_point(rect, pos, 32.0, dw, dh)
                            pg.insert_image(
                                fitz.Rect(ax, ay, ax + dw, ay + dh),
                                filename=str(rot_png),
                                keep_proportion=True,
                                overlay=True,
                            )
                    finally:
                        rot_png.unlink(missing_ok=True)
            doc.save(str(out), garbage=3, deflate=True)
    finally:
        if wm_tmp is not None:
            wm_tmp.unlink(missing_ok=True)
    return f"Watermarked {len(indices)} page(s) -> {out}"


def _render_text_watermark_png(
    text: str,
    font_size: float,
    rgb: Tuple[float, float, float],
    opacity: float,
    rotation: float,
) -> Path:
    from PIL import ImageFont

    px_size = max(18, int(font_size * 2))
    font_path = _find_unicode_font_path()
    try:
        font = (
            ImageFont.truetype(font_path, px_size)
            if font_path
            else ImageFont.load_default()
        )
    except Exception:
        font = ImageFont.load_default()
    probe = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(probe)
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = max(10, bbox[2] - bbox[0] + 40), max(10, bbox[3] - bbox[1] + 40)
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    rgba = (int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255), int(opacity * 255))
    draw.text((20 - bbox[0], 20 - bbox[1]), text, font=font, fill=rgba)
    if rotation % 360 != 0:
        canvas = canvas.rotate(rotation, expand=True, resample=Image.BICUBIC)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        p = Path(tf.name)
    canvas.save(str(p), "PNG")
    return p


def _rotate_pdf_sync(
    input_paths: str | Sequence[str],
    angle: int = 90,
    pages: str = "",
    output_path: str = "",
) -> str:
    rot = int(angle) % 360
    if rot not in (0, 90, 180, 270):
        raise ValueError("Angle must be a multiple of 90 (90, 180, 270).")
    files = _ensure_inputs(input_paths, "Select PDF(s) to rotate", (".pdf",))
    saved: List[Path] = []
    for f in files:
        out = _resolve_output_path(
            f, output_path if len(files) == 1 else "", f"rot{rot}", ".pdf"
        )
        with fitz.open(str(f)) as doc:
            indices = _parse_page_ranges(pages, doc.page_count)
            for pno in indices:
                pg = doc[pno]
                pg.set_rotation((pg.rotation + rot) % 360)
            doc.save(str(out), garbage=3, deflate=True)
        saved.append(out)
    if len(saved) == 1:
        return f"Rotated {files[0].name} by {rot}° -> {saved[0]}"
    return f"Rotated {len(saved)} PDFs by {rot}°: " + ", ".join(str(p) for p in saved)


def _html_to_pdf_sync(
    source: str, output_path: str = "", page_size: str = "A4", landscape: bool = False
) -> str:
    src = (source or "").strip()
    if not src:
        raise ValueError("Provide a URL, local HTML file path, or HTML string.")

    tmp_html: Optional[Path] = None
    target_url = ""
    base_name = "webpage"

    if src.lower().startswith(("http://", "https://")):
        parsed = urlparse(src)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Invalid URL.")
        target_url = src
        base_name = (
            re.sub(r"[^A-Za-z0-9_-]+", "_", parsed.netloc).strip("_") or "webpage"
        )
    elif Path(src).expanduser().is_file() and Path(src).suffix.lower() in (
        ".html",
        ".htm",
    ):
        hp = Path(src).expanduser().resolve()
        target_url = hp.as_uri()
        base_name = hp.stem
    elif (
        "<html" in src.lower()
        or "<body" in src.lower()
        or "<p" in src.lower()
        or "<h1" in src.lower()
        or "<div" in src.lower()
    ):
        with tempfile.NamedTemporaryFile(
            suffix=".html", mode="w", encoding="utf-8", delete=False
        ) as tf:
            tf.write(src)
            tmp_html = Path(tf.name)
        target_url = tmp_html.as_uri()
        base_name = "html_document"
    else:
        raise ValueError(
            "Source must be an http(s) URL, an existing .html file, or HTML markup."
        )

    out = _resolve_output_path(base_name, output_path, "html", ".pdf")
    err = ""
    try:
        browser = _find_browser_exe()
        if browser:
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out}",
                target_url,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            if out.is_file() and out.stat().st_size > 0:
                return f"Converted HTML to PDF -> {out}"
            err = res.stderr.strip() or res.stdout.strip()
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if out.is_file() and out.stat().st_size > 0:
                    return f"Converted HTML to PDF -> {out}"
                err = res.stderr.strip() or res.stdout.strip()
            except subprocess.TimeoutExpired:
                err = "Browser headless print timed out"
        else:
            err = "No Chrome/Edge browser found"

        # Playwright fallback
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            pg.goto(target_url, wait_until="networkidle", timeout=45000)
            pg.pdf(
                path=str(out),
                format=page_size.upper() if page_size.lower() in _PAGE_SIZES else "A4",
                landscape=landscape,
                print_background=True,
            )
            b.close()
        return f"Converted HTML to PDF (Playwright) -> {out}"
    except Exception as exc:
        raise RuntimeError(f"HTML to PDF failed: {exc} ({err})")
    finally:
        if tmp_html is not None:
            tmp_html.unlink(missing_ok=True)


def _unlock_pdf_sync(input_path: str, password: str, output_path: str = "") -> str:
    src_path = _ensure_input(input_path, "Select encrypted PDF to unlock", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "unlocked", ".pdf")
    with fitz.open(str(src_path)) as doc:
        if doc.needs_pass:
            ok = doc.authenticate(password or "")
            if not ok:
                raise PermissionError("Incorrect password for this PDF.")
        doc.save(str(out), encryption=fitz.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    return f"Unlocked PDF -> {out}"


def _protect_pdf_sync(
    input_path: str,
    user_password: str,
    owner_password: str = "",
    permissions: str = "print",
    output_path: str = "",
) -> str:
    if not user_password:
        raise ValueError("A password is required to protect the PDF.")
    src_path = _ensure_input(input_path, "Select PDF to protect", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "protected", ".pdf")
    perm_map = {
        "print": fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ,
        "copy": fitz.PDF_PERM_COPY,
        "modify": fitz.PDF_PERM_MODIFY,
        "annotate": fitz.PDF_PERM_ANNOTATE,
        "form": fitz.PDF_PERM_FORM,
        "accessibility": fitz.PDF_PERM_ACCESSIBILITY,
    }
    perm_flags = 0
    raw = (permissions or "").strip().lower()
    if raw == "all":
        for v in perm_map.values():
            perm_flags |= v
    elif raw and raw != "none":
        for tok in raw.split(","):
            perm_flags |= perm_map.get(tok.strip(), 0)
    with fitz.open(str(src_path)) as doc:
        doc.save(
            str(out),
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=owner_password or user_password,
            permissions=perm_flags,
            garbage=3,
            deflate=True,
        )
    return f"Protected PDF with AES-256 encryption -> {out}"


def _organize_pdf_sync(
    input_path: str,
    order: str = "",
    delete_pages: str = "",
    insert_pdf: str = "",
    insert_at: int = 0,
    output_path: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to organize", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "organized", ".pdf")
    with fitz.open(str(src_path)) as doc:
        if order.strip():
            seq = _parse_page_ranges(order, doc.page_count)
        else:
            seq = list(range(doc.page_count))
        if delete_pages.strip():
            rm = set(_parse_page_ranges(delete_pages, doc.page_count))
            seq = [i for i in seq if i not in rm]
        if not seq:
            raise ValueError("Resulting PDF would have 0 pages.")
        new_doc = fitz.open()
        try:
            for pno in seq:
                new_doc.insert_pdf(doc, from_page=pno, to_page=pno)
            if insert_pdf.strip():
                ins_p = Path(insert_pdf.strip()).expanduser().resolve()
                if not ins_p.is_file():
                    raise FileNotFoundError(f"Insert PDF not found: {ins_p}")
                pos = (
                    -1
                    if int(insert_at) <= 0
                    else min(new_doc.page_count, int(insert_at) - 1)
                )
                with fitz.open(str(ins_p)) as extra:
                    new_doc.insert_pdf(extra, start_at=pos)
            total = new_doc.page_count
            new_doc.save(str(out), garbage=3, deflate=True)
        finally:
            new_doc.close()
    return f"Organized PDF ({total} pages) -> {out}"


def _pdf_to_pdfa_sync(input_path: str, level: str = "2b", output_path: str = "") -> str:
    src_path = _ensure_input(input_path, "Select PDF to convert to PDF/A", (".pdf",))
    out = _resolve_output_path(src_path, output_path, f"pdfa_{level.lower()}", ".pdf")
    lvl = (level or "2b").strip().upper()
    m = re.match(r"([123])([ABU])", lvl)
    part, conf = (m.group(1), m.group(2)) if m else ("2", "B")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    xmp = f"""<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
   <pdfaid:part>{part}</pdfaid:part>
   <pdfaid:conformance>{conf}</pdfaid:conformance>
   <xmp:CreateDate>{now_iso}</xmp:CreateDate>
   <xmp:ModifyDate>{now_iso}</xmp:ModifyDate>
   <pdf:Producer>Nova PDF Suite</pdf:Producer>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""

    with fitz.open(str(src_path)) as doc:
        try:
            doc.bake(annots=True, widgets=True)
        except Exception:
            pass
        doc.set_xml_metadata(xmp)
        # Attach sRGB OutputIntent if system ICC profile is available
        icc_note = ""
        icc_candidates = [
            Path(
                r"C:\Windows\System32\spool\drivers\color\sRGB Color Space Profile.icm"
            ),
            Path("/usr/share/color/icc/colord/sRGB.icc"),
        ]
        for icc_p in icc_candidates:
            if icc_p.is_file():
                try:
                    icc_bytes = icc_p.read_bytes()
                    icc_xref = doc.get_new_xref()
                    doc.update_object(icc_xref, f"<< /N 3 /Length {len(icc_bytes)} >>")
                    doc.update_stream(icc_xref, icc_bytes)
                    oi_xref = doc.get_new_xref()
                    doc.update_object(
                        oi_xref,
                        f"<< /Type /OutputIntent /S /GTS_PDFA1 /OutputConditionIdentifier (sRGB IEC61966-2.1) "
                        f"/RegistryName (http://www.color.org) /Info (sRGB) /DestOutputProfile {icc_xref} 0 R >>",
                    )
                    cat = doc.pdf_catalog()
                    doc.xref_set_key(cat, "OutputIntents", f"[{oi_xref} 0 R]")
                    icc_note = " with sRGB OutputIntent"
                    break
                except Exception:
                    pass
        doc.save(str(out), garbage=4, deflate=True, clean=True)
    return f"Converted to PDF/A-{part}{conf}{icc_note} -> {out}"


def _repair_pdf_sync(input_path: str, output_path: str = "") -> str:
    src_path = _ensure_input(input_path, "Select damaged PDF to repair", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "repaired", ".pdf")
    try:
        with fitz.open(str(src_path)) as doc:
            pages = doc.page_count
            doc.save(str(out), garbage=4, deflate=True, clean=True)
        return f"Repaired PDF ({pages} pages rebuilt) -> {out}"
    except Exception:
        # Fallback: page-by-page raster recovery via pypdfium2
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(src_path))
        rebuilt = fitz.open()
        try:
            for i in range(len(pdf)):
                bm = pdf[i].render(scale=2.0).to_pil().convert("RGB")
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tmp = Path(tf.name)
                try:
                    bm.save(str(tmp), "JPEG", quality=90)
                    pg = rebuilt.new_page(width=bm.width * 0.5, height=bm.height * 0.5)
                    pg.insert_image(pg.rect, filename=str(tmp))
                finally:
                    tmp.unlink(missing_ok=True)
            rebuilt.save(str(out), garbage=4, deflate=True)
            pages = rebuilt.page_count
        finally:
            rebuilt.close()
        return f"Recovered {pages} pages via raster repair -> {out}"


def _add_page_numbers_sync(
    input_path: str,
    position: str = "bottom-center",
    format_str: str = "{n}",
    start_number: int = 1,
    font_size: float = 10.0,
    color: str = "#333333",
    margin: float = 24.0,
    skip_first: bool = False,
    output_path: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to number", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "numbered", ".pdf")
    rgb = _parse_hex_color(color, (0.2, 0.2, 0.2))
    with fitz.open(str(src_path)) as doc:
        total = doc.page_count
        for pno in range(total):
            if skip_first and pno == 0:
                continue
            num = start_number + (pno - 1 if skip_first else pno)
            label = format_str.format(
                n=num, total=total + start_number - 1 - (1 if skip_first else 0)
            )
            pg = doc[pno]
            tw = fitz.get_text_length(label, fontname="helv", fontsize=font_size)
            ax, ay = _anchor_point(pg.rect, position, margin, tw, font_size)
            pg.insert_text(
                fitz.Point(ax, ay + font_size * 0.8),
                label,
                fontsize=font_size,
                fontname="helv",
                color=rgb,
            )
        doc.save(str(out), garbage=3, deflate=True)
    return f"Added page numbers to {total} page(s) -> {out}"


def _enhance_scan_image(img_bgr: Any) -> Any:
    import cv2
    import numpy as np

    h, w = img_bgr.shape[:2]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 60, 180)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    warped = img_bgr
    for c in contours:
        if cv2.contourArea(c) < 0.2 * h * w:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4:
            pts = approx.reshape(4, 2).astype("float32")
            s = pts.sum(axis=1)
            diff = np.diff(pts, axis=1)
            rect = np.array(
                [
                    pts[s.argmin()],
                    pts[diff.argmin()],
                    pts[s.argmax()],
                    pts[diff.argmax()],
                ],
                dtype="float32",
            )
            max_w = int(
                max(
                    np.linalg.norm(rect[1] - rect[0]), np.linalg.norm(rect[2] - rect[3])
                )
            )
            max_h = int(
                max(
                    np.linalg.norm(rect[3] - rect[0]), np.linalg.norm(rect[2] - rect[1])
                )
            )
            if max_w > 100 and max_h > 100:
                dst = np.array(
                    [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                    dtype="float32",
                )
                mat = cv2.getPerspectiveTransform(rect, dst)
                warped = cv2.warpPerspective(img_bgr, mat, (max_w, max_h))
            break

    # Gentle scanner contrast enhancement (keeps color photos legible)
    lab = cv2.cvtColor(warped, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_ch = clahe.apply(l_ch)
    return cv2.cvtColor(cv2.merge((l_ch, a_ch, b_ch)), cv2.COLOR_LAB2BGR)


def _scan_to_pdf_sync(
    output_path: str = "",
    source: str = "camera",
    image_paths: str | Sequence[str] = "",
    pages: int = 1,
    enhance: bool = True,
) -> str:
    import cv2

    src_mode = (source or "camera").strip().lower()
    raw_images: List[Path] = []
    temp_files: List[Path] = []

    try:
        if src_mode == "phone":
            from Tools.continuity_bridge import (
                _get_handoff_file_row,
                _list_handoff_items,
            )

            items = _list_handoff_items(
                direction="phone_to_pc", limit=max(1, int(pages) * 3)
            )
            for it in items:
                if it.get("kind") != "file":
                    continue
                mime = str(it.get("mime") or "")
                name = str(it.get("content") or "")
                if (
                    mime.startswith("image/")
                    or Path(name).suffix.lower() in _IMAGE_EXTS
                ):
                    row = _get_handoff_file_row(int(it["id"]))
                    if row:
                        raw_images.append(Path(row[1]))
                        if len(raw_images) >= max(1, int(pages)):
                            break
            if not raw_images:
                raise RuntimeError(
                    "No scanned images found in Continuity Bridge phone inbox."
                )
        elif image_paths and _split_paths(image_paths):
            raw_images = _ensure_inputs(
                image_paths, "Select scanned images", _IMAGE_EXTS
            )
        else:
            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                raise RuntimeError(
                    "Camera unavailable. Pass image_paths or use source='phone'."
                )
            try:
                for i in range(max(1, int(pages))):
                    ok, frame = cap.read()
                    if not ok:
                        raise RuntimeError(
                            f"Failed to capture frame {i + 1} from camera."
                        )
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                        tp = Path(tf.name)
                    cv2.imwrite(str(tp), frame)
                    raw_images.append(tp)
                    temp_files.append(tp)
            finally:
                cap.release()

        processed: List[str] = []
        for rp in raw_images:
            if enhance:
                img = cv2.imread(str(rp))
                if img is not None:
                    enh = _enhance_scan_image(img)
                    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                        tp = Path(tf.name)
                    cv2.imwrite(str(tp), enh, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
                    processed.append(str(tp))
                    temp_files.append(tp)
                    continue
            processed.append(str(rp))

        out = _resolve_output_path(
            "scan", output_path, datetime.now().strftime("%Y%m%d_%H%M%S"), ".pdf"
        )
        _images_to_pdf_sync(
            processed, str(out), orientation="auto", page_size="A4", margin=12.0
        )
        return f"Scanned {len(processed)} page(s) to PDF -> {out}"
    finally:
        for tp in temp_files:
            tp.unlink(missing_ok=True)


def _ocr_pdf_sync(
    input_path: str, language: str = "eng", mode: str = "auto", output_path: str = ""
) -> str:
    src_path = _ensure_input(input_path, "Select scanned PDF for OCR", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "ocr", ".pdf")
    tess = _find_tesseract_exe()
    use_mode = (mode or "auto").strip().lower()

    if use_mode in ("auto", "tesseract") and tess:
        import pytesseract
        from io import BytesIO

        pytesseract.pytesseract.tesseract_cmd = tess
        merged = fitz.open()
        try:
            with fitz.open(str(src_path)) as doc:
                for pno in range(doc.page_count):
                    pix = doc[pno].get_pixmap(dpi=200, alpha=False)
                    im = Image.open(BytesIO(pix.tobytes("png")))
                    pdf_bytes = pytesseract.image_to_pdf_or_hocr(
                        im, lang=language or "eng", extension="pdf"
                    )
                    with fitz.open(stream=pdf_bytes, filetype="pdf") as ocr_pg:
                        merged.insert_pdf(ocr_pg)
            merged.save(str(out), garbage=3, deflate=True)
            total = merged.page_count
        finally:
            merged.close()
        return f"OCR complete (Tesseract, {total} pages) -> {out}"

    if use_mode == "tesseract" and not tess:
        raise RuntimeError(
            "Tesseract OCR is not installed. Install Tesseract-OCR or use mode='ai'."
        )

    # AI Vision fallback: embeds invisible searchable text layer over each page image
    with fitz.open(str(src_path)) as src:
        out_doc = fitz.open()
        try:
            font_path = _find_unicode_font_path()
            for pno in range(src.page_count):
                spg = src[pno]
                pix = spg.get_pixmap(dpi=150, alpha=False)
                img_bytes = pix.tobytes("png")
                text = _call_ai_text(
                    "Transcribe ALL visible text from this scanned page accurately, preserving line breaks. Return only the transcribed text.",
                    f"Language hint: {language}",
                    image_bytes=img_bytes,
                    mime="image/png",
                )
                npg = out_doc.new_page(width=spg.rect.width, height=spg.rect.height)
                npg.insert_image(npg.rect, stream=pix.tobytes("jpeg"))
                if text.strip():
                    # Invisible selectable text layer (render_mode=3); use base helv for ASCII so spaces stay standard
                    use_unicode_font = font_path is not None and not text.isascii()
                    npg.insert_textbox(
                        npg.rect,
                        text,
                        fontsize=10,
                        fontname="F0" if use_unicode_font else "helv",
                        fontfile=font_path if use_unicode_font else None,
                        render_mode=3,
                    )
            out_doc.save(str(out), garbage=3, deflate=True)
            total = out_doc.page_count
        finally:
            out_doc.close()
    return f"OCR complete (AI Vision fallback, {total} pages) -> {out}"


def _compare_pdf_sync(pdf_a: str, pdf_b: str, output_path: str = "") -> str:
    import numpy as np

    pa = _ensure_input(pdf_a, "Select first PDF (original)", (".pdf",))
    pb = _ensure_input(pdf_b, "Select second PDF (revised)", (".pdf",))
    out = _resolve_output_path(pa, output_path, f"vs_{pb.stem}", ".pdf")
    diff_pages = 0
    added_lines = 0
    removed_lines = 0

    with fitz.open(str(pa)) as da, fitz.open(str(pb)) as db:
        max_pages = max(da.page_count, db.page_count)
        report = fitz.open()
        try:
            for i in range(max_pages):
                ra = (
                    da[i].get_pixmap(dpi=100, alpha=False)
                    if i < da.page_count
                    else None
                )
                rb = (
                    db[i].get_pixmap(dpi=100, alpha=False)
                    if i < db.page_count
                    else None
                )
                ta = da[i].get_text("text").splitlines() if i < da.page_count else []
                tb = db[i].get_text("text").splitlines() if i < db.page_count else []
                for ln in difflib.unified_diff(ta, tb, lineterm=""):
                    if ln.startswith("+") and not ln.startswith("+++"):
                        added_lines += 1
                    elif ln.startswith("-") and not ln.startswith("---"):
                        removed_lines += 1

                w = max((ra.width if ra else 0), (rb.width if rb else 0), 400)
                h = max((ra.height if ra else 0), (rb.height if rb else 0), 500)
                im_a = (
                    Image.frombytes("RGB", [ra.width, ra.height], ra.samples).resize(
                        (w, h)
                    )
                    if ra
                    else Image.new("RGB", (w, h), (240, 240, 240))
                )
                im_b = (
                    Image.frombytes("RGB", [rb.width, rb.height], rb.samples).resize(
                        (w, h)
                    )
                    if rb
                    else Image.new("RGB", (w, h), (240, 240, 240))
                )

                arr_a = np.asarray(im_a, dtype=np.int16)
                arr_b = np.asarray(im_b, dtype=np.int16)
                mask = np.abs(arr_a - arr_b).max(axis=2) > 25
                if mask.any():
                    diff_pages += 1
                    hi = arr_b.copy()
                    hi[mask] = (
                        hi[mask] * 0.45 + np.array([255, 60, 60]) * 0.55
                    ).astype(np.int16)
                    im_b = Image.fromarray(hi.clip(0, 255).astype(np.uint8))

                side = Image.new("RGB", (w * 2 + 20, h + 30), (255, 255, 255))
                side.paste(im_a, (0, 30))
                side.paste(im_b, (w + 20, 30))
                dr = ImageDraw.Draw(side)
                dr.text((8, 8), f"Original: {pa.name} (p{i + 1})", fill=(20, 20, 20))
                dr.text(
                    (w + 28, 8),
                    f"Revised: {pb.name} (p{i + 1}) {'[CHANGED]' if mask.any() else '[SAME]'}",
                    fill=(180, 20, 20) if mask.any() else (20, 120, 20),
                )

                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                    tmp = Path(tf.name)
                try:
                    side.save(str(tmp), "JPEG", quality=85)
                    pg = report.new_page(
                        width=side.width * 0.75, height=side.height * 0.75
                    )
                    pg.insert_image(pg.rect, filename=str(tmp))
                finally:
                    tmp.unlink(missing_ok=True)
            report.save(str(out), garbage=3, deflate=True)
        finally:
            report.close()

    return (
        f"Compared {max_pages} page(s): {diff_pages} changed, "
        f"+{added_lines}/-{removed_lines} text lines -> {out}"
    )


def _redact_pdf_sync(
    input_path: str,
    terms: str = "",
    patterns: str = "",
    rects_json: str = "",
    fill_color: str = "#000000",
    output_path: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to redact", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "redacted", ".pdf")
    rgb = _parse_hex_color(fill_color, (0.0, 0.0, 0.0))
    term_list = [t.strip() for t in terms.split(",") if t.strip()] if terms else []
    pat_list: List[re.Pattern[str]] = []
    if patterns:
        for p in patterns.split(","):
            tok = p.strip()
            if not tok:
                continue
            regex_str = _REDACT_PRESETS.get(tok.lower(), tok)
            pat_list.append(re.compile(regex_str))
    rects_spec = json.loads(rects_json) if rects_json and rects_json.strip() else []
    if not term_list and not pat_list and not rects_spec:
        raise ValueError(
            "Provide terms, patterns (e.g. 'email,phone,ssn,card'), or rects_json."
        )

    hits = 0
    with fitz.open(str(src_path)) as doc:
        for pno in range(doc.page_count):
            pg = doc[pno]
            page_hits = 0
            for t in term_list:
                for r in pg.search_for(t):
                    pg.add_redact_annot(r, fill=rgb)
                    page_hits += 1
            if pat_list:
                full_text = pg.get_text("text")
                matched_strings = set()
                for rx in pat_list:
                    for m in rx.finditer(full_text):
                        if m.group(0).strip():
                            matched_strings.add(m.group(0).strip())
                for ms in matched_strings:
                    for r in pg.search_for(ms):
                        pg.add_redact_annot(r, fill=rgb)
                        page_hits += 1
            for item in rects_spec:
                if int(item.get("page", 1)) - 1 == pno and item.get("rect"):
                    r = fitz.Rect(*[float(v) for v in item["rect"]])
                    pg.add_redact_annot(r, fill=rgb)
                    page_hits += 1
            if page_hits > 0:
                pg.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE)
                hits += page_hits
        doc.save(str(out), garbage=4, deflate=True, clean=True)
    return f"Permanently redacted {hits} region(s) -> {out}"


def _crop_pdf_sync(
    input_path: str,
    margins: str = "",
    box: str = "",
    pages: str = "",
    output_path: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to crop", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "cropped", ".pdf")
    if not margins.strip() and not box.strip():
        raise ValueError(
            "Provide margins (e.g. '36' or '20,30,20,30' or '10%') or box ('x0,y0,x1,y1')."
        )

    with fitz.open(str(src_path)) as doc:
        indices = _parse_page_ranges(pages, doc.page_count)
        for pno in indices:
            pg = doc[pno]
            r = pg.rect
            if box.strip():
                vals = [float(v.strip()) for v in box.split(",")]
                if len(vals) != 4:
                    raise ValueError("box must be 'x0,y0,x1,y1'.")
                crop = fitz.Rect(vals[0], vals[1], vals[2], vals[3]) & r
            else:
                parts = [v.strip() for v in margins.split(",") if v.strip()]
                if len(parts) == 1:
                    parts = parts * 4
                elif len(parts) == 2:
                    parts = [parts[0], parts[1], parts[0], parts[1]]
                if len(parts) != 4:
                    raise ValueError(
                        "margins must have 1, 2, or 4 values (top,right,bottom,left)."
                    )

                def _m(tok: str, span: float) -> float:
                    return (
                        span * (float(tok[:-1]) / 100.0)
                        if tok.endswith("%")
                        else float(tok)
                    )

                top = _m(parts[0], r.height)
                right = _m(parts[1], r.width)
                bottom = _m(parts[2], r.height)
                left = _m(parts[3], r.width)
                crop = fitz.Rect(r.x0 + left, r.y0 + top, r.x1 - right, r.y1 - bottom)
            if crop.is_empty or crop.width < 10 or crop.height < 10:
                raise ValueError(f"Crop area too small on page {pno + 1}.")
            pg.set_cropbox(crop)
            pg.set_mediabox(crop)
        doc.save(str(out), garbage=3, deflate=True)
    return f"Cropped {len(indices)} page(s) -> {out}"


def _pdf_forms_sync(
    action: str,
    input_path: str,
    fields_json: str = "",
    flatten: bool = False,
    output_path: str = "",
) -> str:
    act = (action or "detect").strip().lower()
    src_path = _ensure_input(input_path, "Select PDF form", (".pdf",))

    if act == "detect":
        found: List[Dict[str, Any]] = []
        with fitz.open(str(src_path)) as doc:
            for pno in range(doc.page_count):
                for w in doc[pno].widgets() or []:
                    found.append(
                        {
                            "page": pno + 1,
                            "name": w.field_name,
                            "type": w.field_type_string,
                            "value": w.field_value,
                            "rect": [round(v, 1) for v in w.rect],
                            "choices": list(w.choice_values)
                            if w.choice_values
                            else None,
                        }
                    )
        return json.dumps({"count": len(found), "fields": found}, indent=2)

    out = _resolve_output_path(src_path, output_path, f"form_{act}", ".pdf")
    payload = (
        json.loads(fields_json)
        if fields_json.strip()
        else ({} if act == "fill" else [])
    )

    if act == "fill":
        if not isinstance(payload, dict) or not payload:
            raise ValueError(
                "For action='fill', fields_json must be a JSON object mapping field_name -> value."
            )
        updated = 0
        with fitz.open(str(src_path)) as doc:
            for pno in range(doc.page_count):
                for w in doc[pno].widgets() or []:
                    if w.field_name in payload:
                        val = payload[w.field_name]
                        if w.field_type in (
                            fitz.PDF_WIDGET_TYPE_CHECKBOX,
                            fitz.PDF_WIDGET_TYPE_RADIOBUTTON,
                        ):
                            w.field_value = bool(val)
                        else:
                            w.field_value = str(val)
                        w.update()
                        updated += 1
            if flatten:
                doc.bake(annots=True, widgets=True)
            doc.save(str(out), garbage=3, deflate=True)
        return f"Filled {updated} form field(s) -> {out}"

    if act == "create":
        if not isinstance(payload, list) or not payload:
            raise ValueError(
                "For action='create', fields_json must be a JSON list of field definitions."
            )
        type_map = {
            "text": fitz.PDF_WIDGET_TYPE_TEXT,
            "checkbox": fitz.PDF_WIDGET_TYPE_CHECKBOX,
            "radio": fitz.PDF_WIDGET_TYPE_RADIOBUTTON,
            "dropdown": fitz.PDF_WIDGET_TYPE_COMBOBOX,
            "combo": fitz.PDF_WIDGET_TYPE_COMBOBOX,
            "list": fitz.PDF_WIDGET_TYPE_LISTBOX,
            "listbox": fitz.PDF_WIDGET_TYPE_LISTBOX,
        }
        created = 0
        with fitz.open(str(src_path)) as doc:
            for spec in payload:
                pno = max(0, min(doc.page_count - 1, int(spec.get("page", 1)) - 1))
                pg = doc[pno]
                ftype = str(spec.get("type", "text")).strip().lower()
                w = fitz.Widget()
                w.field_type = type_map.get(ftype, fitz.PDF_WIDGET_TYPE_TEXT)
                w.field_name = str(spec["name"])
                w.rect = fitz.Rect(*[float(v) for v in spec["rect"]])
                if spec.get("options"):
                    w.choice_values = [str(o) for o in spec["options"]]
                if spec.get("value") is not None:
                    w.field_value = (
                        bool(spec["value"])
                        if ftype in ("checkbox", "radio")
                        else str(spec["value"])
                    )
                w.border_color = (0.2, 0.35, 0.65)
                w.fill_color = (0.97, 0.98, 1.0)
                pg.add_widget(w)
                created += 1
            doc.save(str(out), garbage=3, deflate=True)
        return f"Created {created} interactive form field(s) -> {out}"

    raise ValueError("action must be 'detect', 'fill', or 'create'.")


def _summarize_pdf_sync(
    input_path: str, style: str = "concise", output_path: str = ""
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to summarize", (".pdf",))
    with fitz.open(str(src_path)) as doc:
        pages = doc.page_count
        chunks = [doc[i].get_text("text").strip() for i in range(pages)]
    full = "\n\n".join(c for c in chunks if c)
    if not full.strip():
        raise ValueError(
            "PDF contains no extractable text (run ocr_pdf first for scanned documents)."
        )

    st = (style or "concise").strip().lower()
    style_instructions = {
        "concise": "Write a crisp executive summary (1 short paragraph) followed by 5-7 key bullet points.",
        "detailed": "Write a structured detailed summary with section headings, key findings, numbers, and takeaways.",
        "bullets": "Return 8-12 concise, high-signal bullet points covering all key facts.",
        "executive": "Write an executive brief covering Purpose, Key Points, Metrics/Dates, Risks, and Recommended Actions.",
    }.get(st, "Write a clear summary with key points.")
    summary = _call_ai_text(
        f"You are an expert document summarizer. {style_instructions}",
        f"Document: {src_path.name} ({pages} pages)\n\n{full[:30000]}",
    )
    if output_path and output_path.strip():
        out = _resolve_output_path(src_path, output_path, "summary", ".md")
        out.write_text(f"# Summary: {src_path.name}\n\n{summary}\n", encoding="utf-8")
        return f"Summary saved -> {out}\n\n{summary}"
    return summary


def _translate_pdf_sync(
    input_path: str,
    target_language: str = "Hindi",
    pages: str = "",
    output_path: str = "",
) -> str:
    src_path = _ensure_input(input_path, "Select PDF to translate", (".pdf",))
    lang_slug = (
        re.sub(r"[^A-Za-z0-9]+", "_", target_language.strip()).lower() or "translated"
    )
    out = _resolve_output_path(src_path, output_path, lang_slug, ".pdf")
    font_path = _find_unicode_font_path()

    with fitz.open(str(src_path)) as doc:
        indices = _parse_page_ranges(pages, doc.page_count)
        translated_blocks = 0
        for pno in indices:
            pg = doc[pno]
            data = pg.get_text("dict")
            items: List[Tuple[fitz.Rect, float, Tuple[float, float, float], str]] = []
            for blk in data.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                lines = blk.get("lines", [])
                text = " ".join(
                    "".join(sp.get("text", "") for sp in ln.get("spans", []))
                    for ln in lines
                ).strip()
                if not text:
                    continue
                first_span = (
                    lines[0]["spans"][0] if lines and lines[0].get("spans") else {}
                )
                fsize = max(6.0, float(first_span.get("size", 10.5)))
                rgb_i = int(first_span.get("color", 0))
                rgb = (
                    ((rgb_i >> 16) & 0xFF) / 255.0,
                    ((rgb_i >> 8) & 0xFF) / 255.0,
                    (rgb_i & 0xFF) / 255.0,
                )
                items.append((fitz.Rect(blk["bbox"]), fsize, rgb, text))
            if not items:
                continue

            payload = [it[3] for it in items]
            raw = _call_ai_text(
                f"Translate every string in the JSON array accurately into {target_language}. "
                "Keep numbers, names, and URLs intact. Return ONLY a valid JSON array of translated strings with the exact same length.",
                json.dumps(payload, ensure_ascii=False),
            )
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
            translated = json.loads(cleaned)
            if not isinstance(translated, list) or len(translated) != len(items):
                raise ValueError(f"Translation output mismatch on page {pno + 1}.")

            for rect, _, _, _ in items:
                pg.add_redact_annot(rect, fill=None)
            pg.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
            )
            for (rect, fsize, rgb, _), tr_text in zip(items, translated):
                # Shrink slightly if translated text is longer so layout stays intact
                tr_str = str(tr_text)
                use_unicode = font_path is not None and not tr_str.isascii()
                cur_size = fsize
                while cur_size >= 5.5:
                    rc = pg.insert_textbox(
                        rect,
                        tr_str,
                        fontsize=cur_size,
                        fontname="F0" if use_unicode else "helv",
                        fontfile=font_path if use_unicode else None,
                        color=rgb,
                    )
                    if rc >= 0:
                        break
                    cur_size -= 1.0
                translated_blocks += 1
        doc.save(str(out), garbage=3, deflate=True)
    return f"Translated {len(indices)} page(s) ({translated_blocks} text block(s)) to {target_language} -> {out}"


def _pdf_to_markdown_sync(
    input_path: str, output_path: str = "", pages: str = ""
) -> str:
    import pdfplumber

    src_path = _ensure_input(input_path, "Select PDF to convert to Markdown", (".pdf",))
    out = _resolve_output_path(src_path, output_path, "markdown", ".md")
    md_parts: List[str] = []

    with fitz.open(str(src_path)) as doc, pdfplumber.open(str(src_path)) as pp:
        indices = _parse_page_ranges(pages, doc.page_count)
        # Estimate body font size across selected pages for accurate heading levels
        sizes: List[float] = []
        for pno in indices:
            for blk in doc[pno].get_text("dict").get("blocks", []):
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        if sp.get("text", "").strip():
                            sizes.append(round(float(sp.get("size", 10.0)), 1))
        body_size = (
            Counter(sizes).most_common(1)[0][0]
            if sizes
            else (statistics.median(sizes) if sizes else 10.0)
        )

        for pos, pno in enumerate(indices):
            if pos > 0:
                md_parts.append("\n---\n")
            pg = doc[pno]
            # Collect hyperlinks on this page
            links = [
                (fitz.Rect(lk["from"]), lk["uri"])
                for lk in pg.get_links()
                if lk.get("uri") and lk.get("from")
            ]

            for blk in pg.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                brect = fitz.Rect(blk["bbox"])
                line_strs: List[str] = []
                max_sz = 0.0
                for ln in blk.get("lines", []):
                    span_parts: List[str] = []
                    for sp in ln.get("spans", []):
                        t = sp.get("text", "")
                        if not t:
                            continue
                        sz = float(sp.get("size", body_size))
                        if t.strip():
                            max_sz = max(max_sz, sz)
                        flags = int(sp.get("flags", 0))
                        st = t.strip()
                        lead = t[: len(t) - len(t.lstrip())]
                        trail = t[len(t.rstrip()) :]
                        if st:
                            if (flags & 16) and (flags & 2):
                                st = f"***{st}***"
                            elif flags & 16:
                                st = f"**{st}**"
                            elif flags & 2:
                                st = f"*{st}*"
                        span_parts.append(f"{lead}{st}{trail}")
                    joined = "".join(span_parts).strip()
                    if joined:
                        line_strs.append(joined)
                if not line_strs:
                    continue

                block_txt = " ".join(line_strs)
                # Preserve matching links if the block overlaps a hyperlink box
                for lrect, uri in links:
                    if brect.intersects(lrect) and uri not in block_txt:
                        linked = pg.get_textbox(lrect).strip()
                        if linked and linked in block_txt:
                            block_txt = block_txt.replace(
                                linked, f"[{linked}]({uri})", 1
                            )
                        else:
                            block_txt = f"{block_txt} ([link]({uri}))"

                if max_sz >= body_size * 1.6:
                    plain = block_txt.replace("**", "").replace("*", "")
                    md_parts.append(f"# {plain}")
                elif max_sz >= body_size * 1.3:
                    plain = block_txt.replace("**", "").replace("*", "")
                    md_parts.append(f"## {plain}")
                elif max_sz >= body_size * 1.15:
                    plain = block_txt.replace("**", "").replace("*", "")
                    md_parts.append(f"### {plain}")
                elif re.match(r"^[•●◦▪·\-*]\s+", line_strs[0]):
                    for ln in line_strs:
                        md_parts.append("- " + re.sub(r"^[•●◦▪·\-*]\s+", "", ln))
                elif re.match(r"^\d+[.)]\s+", line_strs[0]):
                    md_parts.extend(line_strs)
                else:
                    md_parts.append(block_txt)

            # Append extracted tables in GFM Markdown format
            for tbl in pp.pages[pno].extract_tables() or []:
                clean_rows = [
                    [
                        str(c or "").replace("\n", " ").replace("|", "\\|").strip()
                        for c in r
                    ]
                    for r in tbl
                    if r
                ]
                if len(clean_rows) >= 1 and len(clean_rows[0]) >= 2:
                    header = "| " + " | ".join(clean_rows[0]) + " |"
                    sep = "| " + " | ".join("---" for _ in clean_rows[0]) + " |"
                    body = ["| " + " | ".join(r) + " |" for r in clean_rows[1:]]
                    md_parts.append("\n".join([header, sep] + body))

    out.write_text("\n\n".join(md_parts).strip() + "\n", encoding="utf-8")
    return f"Converted PDF to Markdown -> {out}"


# =============================================================================
# LIVEKIT @function_tool() WRAPPERS
# =============================================================================


@function_tool()
async def merge_pdfs(input_paths: str = "", output_path: str = "") -> str:
    """Merge multiple PDF files in the exact order given into one PDF."""
    return await asyncio.to_thread(
        _run_tool, _merge_pdfs_sync, input_paths, output_path
    )


@function_tool()
async def split_pdf(
    input_path: str = "",
    pages: str = "",
    mode: str = "ranges",
    every_n: int = 1,
    output_dir: str = "",
) -> str:
    """Split a PDF by page ranges ('1-3,5'), 'every_page', or 'every_n' pages."""
    return await asyncio.to_thread(
        _run_tool, _split_pdf_sync, input_path, pages, mode, every_n, output_dir
    )


@function_tool()
async def compress_pdf(
    input_path: str = "", level: str = "medium", output_path: str = ""
) -> str:
    """Compress a PDF file size (level: 'low', 'medium', 'high', or 'extreme')."""
    return await asyncio.to_thread(
        _run_tool, _compress_pdf_sync, input_path, level, output_path
    )


@function_tool()
async def pdf_to_word(
    input_path: str = "", output_path: str = "", pages: str = ""
) -> str:
    """Convert a PDF file into an editable Word (.docx) document."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_word_sync, input_path, output_path, pages
    )


@function_tool()
async def pdf_to_powerpoint(
    input_path: str = "",
    output_path: str = "",
    as_images: bool = False,
    pages: str = "",
) -> str:
    """Convert a PDF into an editable PowerPoint (.pptx) slideshow."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_powerpoint_sync, input_path, output_path, as_images, pages
    )


@function_tool()
async def pdf_to_excel(
    input_path: str = "", output_path: str = "", pages: str = ""
) -> str:
    """Extract tables and data from a PDF into an Excel (.xlsx) spreadsheet."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_excel_sync, input_path, output_path, pages
    )


@function_tool()
async def office_to_pdf(input_path: str = "", output_path: str = "") -> str:
    """Convert Word (.doc/.docx), Excel (.xls/.xlsx), or PowerPoint (.ppt/.pptx) file directly to PDF."""
    return await asyncio.to_thread(
        _run_tool, _office_to_pdf_sync, input_path, output_path
    )


@function_tool()
async def edit_pdf(
    input_path: str = "", operations_json: str = "[]", output_path: str = ""
) -> str:
    """Edit a PDF: add text, images, rectangles, circles, lines, highlights, or freehand ink strokes."""
    return await asyncio.to_thread(
        _run_tool, _edit_pdf_sync, input_path, operations_json, output_path
    )


@function_tool()
async def pdf_to_jpg(
    input_path: str = "", mode: str = "pages", dpi: int = 150, output_dir: str = ""
) -> str:
    """Convert PDF pages to JPG images (mode='pages') or extract all embedded images (mode='images')."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_jpg_sync, input_path, mode, dpi, output_dir
    )


@function_tool()
async def images_to_pdf(
    image_paths: str = "",
    output_path: str = "",
    orientation: str = "portrait",
    page_size: str = "A4",
    margin: float = 18.0,
) -> str:
    """Convert one or multiple JPG/PNG/WebP images to PDF with orientation, page size, and margin options."""
    return await asyncio.to_thread(
        _run_tool,
        _images_to_pdf_sync,
        image_paths,
        output_path,
        orientation,
        page_size,
        margin,
    )


@function_tool()
async def sign_pdf(
    input_path: str = "",
    page: int = 1,
    signature_text: str = "",
    signature_image: str = "",
    x: float = 50.0,
    y: float = 700.0,
    width: float = 180.0,
    height: float = 55.0,
    color: str = "#0B2D7A",
    include_date: bool = True,
    output_path: str = "",
) -> str:
    """Add a typed or image electronic signature onto a PDF page."""
    return await asyncio.to_thread(
        _run_tool,
        _sign_pdf_sync,
        input_path,
        page,
        signature_text,
        signature_image,
        x,
        y,
        width,
        height,
        color,
        include_date,
        output_path,
    )


@function_tool()
async def watermark_pdf(
    input_path: str = "",
    text: str = "",
    image_path: str = "",
    opacity: float = 0.25,
    rotation: float = 45.0,
    font_size: float = 48.0,
    color: str = "#808080",
    position: str = "center",
    pages: str = "",
    output_path: str = "",
) -> str:
    """Stamp a text or image watermark onto a PDF with custom opacity, rotation, position, and typography."""
    return await asyncio.to_thread(
        _run_tool,
        _watermark_pdf_sync,
        input_path,
        text,
        image_path,
        opacity,
        rotation,
        font_size,
        color,
        position,
        pages,
        output_path,
    )


@function_tool()
async def rotate_pdf(
    input_paths: str = "", angle: int = 90, pages: str = "", output_path: str = ""
) -> str:
    """Rotate one or multiple PDF files (all pages or specific ranges) by 90, 180, or 270 degrees."""
    return await asyncio.to_thread(
        _run_tool, _rotate_pdf_sync, input_paths, angle, pages, output_path
    )


@function_tool()
async def html_to_pdf(
    source: str = "",
    output_path: str = "",
    page_size: str = "A4",
    landscape: bool = False,
) -> str:
    """Convert a webpage URL (http/https), local HTML file, or raw HTML markup to PDF."""
    return await asyncio.to_thread(
        _run_tool, _html_to_pdf_sync, source, output_path, page_size, landscape
    )


@function_tool()
async def unlock_pdf(
    input_path: str = "", password: str = "", output_path: str = ""
) -> str:
    """Remove password protection from an encrypted PDF (requires the valid password)."""
    return await asyncio.to_thread(
        _run_tool, _unlock_pdf_sync, input_path, password, output_path
    )


@function_tool()
async def protect_pdf(
    input_path: str = "",
    user_password: str = "",
    owner_password: str = "",
    permissions: str = "print",
    output_path: str = "",
) -> str:
    """Encrypt and password-protect a PDF using AES-256."""
    return await asyncio.to_thread(
        _run_tool,
        _protect_pdf_sync,
        input_path,
        user_password,
        owner_password,
        permissions,
        output_path,
    )


@function_tool()
async def organize_pdf(
    input_path: str = "",
    order: str = "",
    delete_pages: str = "",
    insert_pdf: str = "",
    insert_at: int = 0,
    output_path: str = "",
) -> str:
    """Reorder, delete, or insert pages in a PDF document."""
    return await asyncio.to_thread(
        _run_tool,
        _organize_pdf_sync,
        input_path,
        order,
        delete_pages,
        insert_pdf,
        insert_at,
        output_path,
    )


@function_tool()
async def pdf_to_pdfa(
    input_path: str = "", level: str = "2b", output_path: str = ""
) -> str:
    """Convert a PDF to archival PDF/A format (1b, 2b, or 3b) with XMP metadata and OutputIntent."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_pdfa_sync, input_path, level, output_path
    )


@function_tool()
async def repair_pdf(input_path: str = "", output_path: str = "") -> str:
    """Repair a damaged or corrupt PDF and recover its pages."""
    return await asyncio.to_thread(_run_tool, _repair_pdf_sync, input_path, output_path)


@function_tool()
async def add_page_numbers(
    input_path: str = "",
    position: str = "bottom-center",
    format_str: str = "{n}",
    start_number: int = 1,
    font_size: float = 10.0,
    color: str = "#333333",
    margin: float = 24.0,
    skip_first: bool = False,
    output_path: str = "",
) -> str:
    """Add formatted page numbers (e.g. '{n}' or 'Page {n} of {total}') to a PDF."""
    return await asyncio.to_thread(
        _run_tool,
        _add_page_numbers_sync,
        input_path,
        position,
        format_str,
        start_number,
        font_size,
        color,
        margin,
        skip_first,
        output_path,
    )


@function_tool()
async def scan_to_pdf(
    output_path: str = "",
    source: str = "camera",
    image_paths: str = "",
    pages: int = 1,
    enhance: bool = True,
) -> str:
    """Scan documents from webcam, phone inbox (Continuity Bridge), or image files into a deskewed PDF."""
    return await asyncio.to_thread(
        _run_tool, _scan_to_pdf_sync, output_path, source, image_paths, pages, enhance
    )


@function_tool()
async def ocr_pdf(
    input_path: str = "",
    language: str = "eng",
    mode: str = "auto",
    output_path: str = "",
) -> str:
    """Convert a scanned PDF into a searchable, selectable PDF (Tesseract or AI Vision OCR)."""
    return await asyncio.to_thread(
        _run_tool, _ocr_pdf_sync, input_path, language, mode, output_path
    )


@function_tool()
async def compare_pdf(pdf_a: str = "", pdf_b: str = "", output_path: str = "") -> str:
    """Compare two PDF versions side-by-side with highlighted visual differences and text diff summary."""
    return await asyncio.to_thread(
        _run_tool, _compare_pdf_sync, pdf_a, pdf_b, output_path
    )


@function_tool()
async def redact_pdf(
    input_path: str = "",
    terms: str = "",
    patterns: str = "",
    rects_json: str = "",
    fill_color: str = "#000000",
    output_path: str = "",
) -> str:
    """Permanently redact sensitive text, patterns ('email,phone,ssn,card'), or regions from a PDF."""
    return await asyncio.to_thread(
        _run_tool,
        _redact_pdf_sync,
        input_path,
        terms,
        patterns,
        rects_json,
        fill_color,
        output_path,
    )


@function_tool()
async def crop_pdf(
    input_path: str = "",
    margins: str = "",
    box: str = "",
    pages: str = "",
    output_path: str = "",
) -> str:
    """Crop margins or select a specific box area on one page, ranges, or the entire PDF."""
    return await asyncio.to_thread(
        _run_tool, _crop_pdf_sync, input_path, margins, box, pages, output_path
    )


@function_tool()
async def pdf_forms(
    action: str = "detect",
    input_path: str = "",
    fields_json: str = "",
    flatten: bool = False,
    output_path: str = "",
) -> str:
    """Detect, fill, or create interactive fillable PDF form fields (text, checkbox, radio, dropdown, list)."""
    return await asyncio.to_thread(
        _run_tool,
        _pdf_forms_sync,
        action,
        input_path,
        fields_json,
        flatten,
        output_path,
    )


@function_tool()
async def summarize_pdf(
    input_path: str = "", style: str = "concise", output_path: str = ""
) -> str:
    """Summarize a PDF using AI (style: 'concise', 'detailed', 'bullets', or 'executive')."""
    return await asyncio.to_thread(
        _run_tool, _summarize_pdf_sync, input_path, style, output_path
    )


@function_tool()
async def translate_pdf(
    input_path: str = "",
    target_language: str = "Hindi",
    pages: str = "",
    output_path: str = "",
) -> str:
    """Translate a PDF into another language using AI while preserving positions, font sizes, and layout."""
    return await asyncio.to_thread(
        _run_tool, _translate_pdf_sync, input_path, target_language, pages, output_path
    )


@function_tool()
async def pdf_to_markdown(
    input_path: str = "", output_path: str = "", pages: str = ""
) -> str:
    """Convert a PDF into clean Markdown preserving headings, bold/italic, lists, tables, and hyperlinks."""
    return await asyncio.to_thread(
        _run_tool, _pdf_to_markdown_sync, input_path, output_path, pages
    )
