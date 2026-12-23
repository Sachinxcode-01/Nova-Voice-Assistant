import asyncio
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from livekit.agents import function_tool

DEFAULT_NOTES_DIR = Path.home() / "Documents" / "Nova Notes"
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
)
_GREETING_RE = re.compile(
    r"^(dear|respected|hello|hi|to whom it may concern|to\b)\b", re.IGNORECASE
)
_CLOSING_RE = re.compile(
    r"^(yours\s+(sincerely|faithfully|truly|obediently)|"
    r"(best|warm|kind|with)\s+regards|"
    r"sincerely|regards|faithfully|respectfully|cordially)\b",
    re.IGNORECASE,
)
_THANKS_RE = re.compile(r"\bthank\s+you\b", re.IGNORECASE)


def _sanitize_filename_part(value: str, fallback: str = "document", max_len: int = 60) -> str:
    cleaned = _INVALID_FILENAME_CHARS.sub("_", (value or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_. ")
    if not cleaned:
        return fallback
    cleaned = cleaned[:max_len].strip("_. ") or fallback
    if cleaned.upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def _normalize_content(content: str) -> str:
    text = (content or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in text.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip("\n")


def _format_document(
    title: str,
    content: str,
    document_type: str = "letter",
    date_str: str | None = None,
) -> str:
    clean_title = re.sub(r"\s+", " ", (title or "").strip()) or "Untitled Document"
    doc_type = (document_type or "letter").strip().lower()
    current_date = date_str or datetime.now().strftime("%d/%m/%Y")
    body = _normalize_content(content)

    parts = [f"Date: {current_date}", f"Subject: {clean_title}"]

    if doc_type in ("letter", "application"):
        non_empty_lines = [line.strip() for line in body.splitlines() if line.strip()]
        has_greeting = bool(non_empty_lines and _GREETING_RE.match(non_empty_lines[0]))
        tail_lines = non_empty_lines[-6:]
        has_closing = any(_CLOSING_RE.match(line) for line in tail_lines)
        has_thanks = any(_THANKS_RE.search(line) for line in tail_lines)

        if not has_greeting:
            parts.append("Dear Sir/Madam,")
        if body:
            parts.append(body)
        if not has_closing:
            if not has_thanks:
                parts.append("Thank you for your time and consideration.")
            parts.append("Yours sincerely,\n\n[Your Name]")
    elif body:
        parts.append(body)

    return "\n\n".join(parts) + "\n"


def _resolve_output_path(output_dir: Path, document_type: str, title: str, date_str: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_type = _sanitize_filename_part(document_type, fallback="note", max_len=24).lower()
    safe_title = _sanitize_filename_part(title, fallback="document", max_len=60)
    safe_date = date_str.replace("/", "_")
    stem = f"{safe_type}_{safe_title}_{safe_date}"
    candidate = output_dir / f"{stem}.txt"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{stem}_{counter}.txt"
        counter += 1
    return candidate


def _write_and_open(
    title: str,
    content: str,
    document_type: str,
    output_dir: Path | None = None,
) -> tuple[Path, bool]:
    current_date = datetime.now().strftime("%d/%m/%Y")
    document_text = _format_document(title, content, document_type=document_type, date_str=current_date)
    file_path = _resolve_output_path(output_dir or DEFAULT_NOTES_DIR, document_type, title, current_date)
    # Write UTF-8 with CRLF directly to avoid keystroke-drop corruption in Windows 11 Notepad.
    file_path.write_text(document_text, encoding="utf-8", newline="\r\n")

    opened = False
    if sys.platform == "win32":
        try:
            subprocess.Popen(["notepad.exe", str(file_path)])
            opened = True
        except OSError:
            opened = False
    return file_path, opened


@function_tool()
async def write_in_notepad(title: str, content: str, document_type: str = "letter") -> str:
    """
    Creates cleanly formatted UTF-8 documents and opens them in Notepad without typing errors.

    Args:
        title: Document heading
        content: Main text (supports English and full Unicode)
        document_type: Format template:
            - "letter": Formal layout
            - "application": Structured
            - "note": Simple text

    Returns:
        str: Saved file path confirmation
    """
    if not (title or "").strip() and not (content or "").strip():
        return "❌ Cannot create an empty document: please provide a title or content."

    try:
        doc_type = (document_type or "letter").strip().lower()
        clean_title = re.sub(r"\s+", " ", (title or "").strip()) or "Untitled Document"
        print(f"📝 Creating Notepad document: {doc_type} - {clean_title}")

        file_path, opened = await asyncio.to_thread(_write_and_open, clean_title, content, doc_type)
        status = "Saved and opened in Notepad" if opened else "Saved to disk (Notepad could not be launched)"
        print(f"✅ Document created successfully: {file_path}")
        return (
            f"✅ '{clean_title}' {doc_type} created cleanly.\n"
            f"📄 File saved as: {file_path}\n"
            f"🎯 Document type: {doc_type.title()}\n"
            f"📌 Status: {status}"
        )
    except (OSError, UnicodeError, ValueError) as e:
        error_msg = f"❌ Error writing to Notepad: {e}"
        print(error_msg)
        return error_msg