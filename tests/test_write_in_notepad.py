"""Unit tests for Tools.write_in_notepad formatting, path safety, and file output."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from Tools import write_in_notepad as wn


class TestWriteInNotepad(unittest.TestCase):
    def test_note_preserves_every_character_and_section_newline(self) -> None:
        content = (
            "Here are commands to test my features:\n\n"
            "[Screen & Vision]\n"
            '- "Analyze my screen and tell me what\'s open."\n'
            '- "Read the text from the screen."\n\n'
            "[Apps & Windows]\n"
            '- "Open Chrome." (or any app)\n'
            '- "Minimize this window."\n\n'
            "[Media & Singing]\n"
            '- "Play some lofi music on ByTune."\n'
            "- \"Sing 'Chura Ke Dil Mera' for me.\"\n\n"
            "[Information & Search]\n"
            '- "What\'s the weather in Mumbai?"\n'
            '- "Search online for the latest technology news."\n\n'
            "[Files & Folders]\n"
            '- "Open my Documents folder."\n'
            "- \"Create a new text file named 'test'.\"\n\n"
            "Feel free to try these or ask for anything else!"
        )
        doc = wn._format_document(
            "Test Commands for Nova",
            content,
            document_type="note",
            date_str="23/12/2026",
        )
        self.assertEqual(doc, f"Date: 23/12/2026\n\nSubject: Test Commands for Nova\n\n{content}\n")
        self.assertNotIn("Dear Sir/Madam,", doc)
        self.assertNotIn("Yours sincerely,", doc)

    def test_normalizes_line_endings_trailing_spaces_and_extra_blanks(self) -> None:
        raw = "\r\nLine 1   \r\n\r\n\r\n\r\nLine 2\t\rLine 3  \n\n"
        self.assertEqual(wn._normalize_content(raw), "Line 1\n\nLine 2\nLine 3")

    def test_letter_adds_greeting_and_closing_only_when_missing(self) -> None:
        plain = wn._format_document(
            "Leave Request",
            "I would like to request leave tomorrow.",
            document_type="letter",
            date_str="23/12/2026",
        )
        self.assertIn("Dear Sir/Madam,\n\nI would like to request leave tomorrow.", plain)
        self.assertIn("Thank you for your time and consideration.", plain)
        self.assertIn("Yours sincerely,\n\n[Your Name]", plain)

        complete = wn._format_document(
            "Leave Request",
            "Dear Manager,\n\nPlease grant leave.\n\nThank you.\n\nBest regards,\nAlex",
            document_type="application",
            date_str="23/12/2026",
        )
        self.assertEqual(complete.count("Dear "), 1)
        self.assertNotIn("Dear Sir/Madam,", complete)
        self.assertNotIn("Yours sincerely,", complete)
        self.assertNotIn("Thank you for your time and consideration.", complete)

    def test_letter_keeps_existing_thanks_without_duplicate(self) -> None:
        doc = wn._format_document(
            "Follow Up",
            "Thank you for meeting with me today.",
            document_type="letter",
            date_str="23/12/2026",
        )
        self.assertEqual(doc.lower().count("thank you"), 1)
        self.assertIn("Yours sincerely,\n\n[Your Name]", doc)

    def test_filename_sanitization_and_collision_avoidance(self) -> None:
        self.assertEqual(wn._sanitize_filename_part('Report: Q4/2026? *Final*'), "Report_Q4_2026_Final")
        self.assertEqual(wn._sanitize_filename_part("CON"), "_CON")
        self.assertEqual(wn._sanitize_filename_part("   "), "document")

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            p1 = wn._resolve_output_path(out, "note", "My Note", "23/12/2026")
            p1.write_text("first", encoding="utf-8")
            p2 = wn._resolve_output_path(out, "note", "My Note", "23/12/2026")
            self.assertEqual(p1.name, "note_My_Note_23_12_2026.txt")
            self.assertEqual(p2.name, "note_My_Note_23_12_2026_2.txt")

    def test_write_in_notepad_writes_utf8_crlf_and_opens_notepad(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            sample = "नमस्ते Nova — status: ready ✅\n[Items]\n- One\n- Two"
            with (
                patch.object(wn, "DEFAULT_NOTES_DIR", out),
                patch.object(wn.sys, "platform", "win32"),
                patch.object(wn.subprocess, "Popen") as popen_mock,
            ):
                result = asyncio.run(wn.write_in_notepad("Unicode Check", sample, "note"))

            self.assertIn("created cleanly", result)
            files = list(out.glob("*.txt"))
            self.assertEqual(len(files), 1)
            raw_bytes = files[0].read_bytes()
            self.assertIn(b"\r\n", raw_bytes)
            self.assertNotIn(b"\r\r\n", raw_bytes)
            text = raw_bytes.decode("utf-8").replace("\r\n", "\n")
            self.assertIn(sample, text)
            popen_mock.assert_called_once_with(["notepad.exe", str(files[0])])

    def test_empty_inputs_return_error(self) -> None:
        result = asyncio.run(wn.write_in_notepad("   ", "\n\t ", "note"))
        self.assertIn("Cannot create an empty document", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
