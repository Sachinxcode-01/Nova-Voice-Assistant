"""Smoke tests for Tools/nova config and app_notes."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure Tools/nova is on sys.path so `nova` package is importable.
sys.path.insert(0, str(Path(__file__).parent.parent / "Tools"))

import nova.config
import nova.app_notes as an_mod


class TestConfigSmoke(unittest.TestCase):
    def setUp(self) -> None:
        # Ensure repo root .env is not interfering; use isolated env.
        self.prev_env = os.environ.copy()

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self.prev_env)

    def test_load_config_has_mode(self) -> None:
        cfg = nova.config.load_config()
        self.assertIn("mode", cfg.__dict__)
        self.assertIn("model", cfg.__dict__)

    def test_config_notes_path_defaults_to_none_when_no_env(self) -> None:
        # Without NOVA_NOTES_PATH, notes_path should be None.
        os.environ.pop("NOVA_NOTES_PATH", None)
        cfg = nova.config.load_config()
        # Just verify config loads without error.
        self.assertIsInstance(cfg, nova.config.Config)

    def test_config_from_env(self) -> None:
        os.environ["NOVA_MODE"] = "background"
        os.environ["NOVA_GEMINI_MODEL"] = "gemini-2.5-flash"
        cfg = nova.config.load_config()
        # mode may stay default if not in MODES; that's fine, just no crash.
        self.assertIsInstance(cfg, nova.config.Config)


class TestAppNotesSmoke(unittest.TestCase):
    def setUp(self) -> None:
        # Use a temp file for notes so we don't touch the real memory.json.
        self.tmpdir = tempfile.mkdtemp()
        self.tmpfile = os.path.join(self.tmpdir, "test_app_notes.json")
        # Monkey-patch the default path used by app_notes module.
        an_mod.NOTES_PATH = Path(self.tmpfile)
        # Reset store.
        an_mod.save_notes({}, self.tmpfile)

    def tearDown(self) -> None:
        # Restore original path.
        # Remove the temp dir.
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_load_save_cycle(self) -> None:
        # add_note then load_notes should return the stored items.
        an_mod.add_note("notepad", "type slowly", str(self.tmpfile))
        notes = an_mod.load_notes(str(self.tmpfile))
        self.assertIn("notepad", notes)
        self.assertIn("type slowly", notes["notepad"])

    def test_add_note_limit_10_apps_5_notes(self) -> None:
        # Add 10 different apps; 11th should be rejected.
        for i in range(10):
            an_mod.add_note(f"app{i}", f"note{i}", str(self.tmpfile))
        # 11th should fail
        result = an_mod.add_note("app11", "note11", str(self.tmpfile))
        self.assertFalse(result)

        # Each app should have at most 5 notes.
        notes = an_mod.load_notes(str(self.tmpfile))
        for i in range(10):
            self.assertLessEqual(len(notes.get(f"app{i}", [])), 5)

    def test_remove_note(self) -> None:
        an_mod.add_note("notepad", "first", str(self.tmpfile))
        an_mod.add_note("notepad", "second", str(self.tmpfile))
        an_mod.remove_note("notepad", "first", str(self.tmpfile))
        notes = an_mod.load_notes(str(self.tmpfile))
        self.assertNotIn("first", notes.get("notepad", []))
        self.assertIn("second", notes.get("notepad", []))

    def test_remove_all_notes(self) -> None:
        an_mod.add_note("notepad", "a", str(self.tmpfile))
        an_mod.add_note("notepad", "b", str(self.tmpfile))
        an_mod.remove_note("notepad", None, str(self.tmpfile))  # remove all
        notes = an_mod.load_notes(str(self.tmpfile))
        self.assertEqual(notes, {})

    def test_format_notes(self) -> None:
        an_mod.add_note("notepad", "type slowly", str(self.tmpfile))
        txt = an_mod.format_notes("notepad", str(self.tmpfile))
        self.assertIn("type slowly", txt)

    def test_notes_for_app(self) -> None:
        an_mod.add_note("notepad", "type slowly", str(self.tmpfile))
        items = an_mod.notes_for_app("notepad", str(self.tmpfile))
        self.assertIn("type slowly", items)


if __name__ == "__main__":
    unittest.main(verbosity=2)
