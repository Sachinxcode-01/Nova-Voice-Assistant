"""Unit tests for Nova's Hindi-default + explicit-switch Kannada/multilingual policy."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import prompts  # noqa: E402


class TestLanguagePolicy(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_lan = os.environ.get("LAN")

    def tearDown(self) -> None:
        if self._prev_lan is None:
            os.environ.pop("LAN", None)
        else:
            os.environ["LAN"] = self._prev_lan

    def test_default_is_hindi_and_explicit_switch_only(self) -> None:
        os.environ.pop("LAN", None)
        instr = prompts.build_agent_instruction("")
        self.assertIn("Your default language is Hindi.", instr)
        self.assertNotIn("Automatically match the language the user just spoke", instr)
        self.assertIn("Explicit switch only", instr)
        self.assertIn("ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ", instr)
        self.assertIn("Hindi in Hindi, English in English, Kannada in Kannada", instr)
        self.assertIn("ಆಡುಮಾತು", instr)
        self.assertIn("ಗ್ರಾಂಥಿಕ", instr)
        self.assertIn("Hindi pronunciation & natural flow", instr)
        self.assertIn("ज़्यादा", instr)
        self.assertIn("बढ़िया", instr)
        self.assertIn("schwa-drop", instr)
        self.assertIn("गिटहब", instr)
        self.assertIn("set_user_preference", instr)

    def test_compact_mode_gates_specialist_prompt_blocks(self) -> None:
        prev_compact = os.environ.get("NOVA_COMPACT_TOOLS")
        prev_packs = os.environ.get("NOVA_TOOL_PACKS")
        os.environ["NOVA_COMPACT_TOOLS"] = "1"
        os.environ.pop("NOVA_TOOL_PACKS", None)
        try:
            compact_instr = prompts.build_agent_instruction("")
            self.assertNotIn("E-Commerce & Shopping Co-Pilot", compact_instr)
            self.assertNotIn("Local RAG Document & Codebase Search", compact_instr)
            self.assertNotIn("MAPS, ROUTES & NAVIGATION:", compact_instr)
            self.assertNotIn("SINGING & MOOD SONGS:", compact_instr)
            self.assertIn("run_packed_tool", compact_instr)
        finally:
            if prev_compact is None:
                os.environ.pop("NOVA_COMPACT_TOOLS", None)
            else:
                os.environ["NOVA_COMPACT_TOOLS"] = prev_compact
            if prev_packs is None:
                os.environ.pop("NOVA_TOOL_PACKS", None)
            else:
                os.environ["NOVA_TOOL_PACKS"] = prev_packs

    def test_kannada_configured_default(self) -> None:
        os.environ["LAN"] = "Kannada"
        rules = prompts.build_language_rules("Kannada")
        self.assertIn("configured default language right now is Kannada", rules)
        session = prompts.build_session_instruction()
        self.assertIn("Greet in Kannada by default", session)
        self.assertIn("ಹೌದು", session)

    def test_session_instruction_greets_in_hindi_by_default(self) -> None:
        os.environ.pop("LAN", None)
        session = prompts.build_session_instruction()
        self.assertIn("Greet in Hindi by default", session)
        self.assertIn("मैं हूँ", session)

    def test_text_chat_instruction_includes_language_rules_when_empty(self) -> None:
        os.environ.pop("LAN", None)
        txt = prompts.build_text_chat_instruction(
            "Nova", "Sachin", "Sachin", "Short.", "", ""
        )
        self.assertIn("Your default language is Hindi.", txt)
        self.assertIn("ಆಡುಮಾತು", txt)

    def test_ui_and_token_server_wire_kannada_and_hindi_default(self) -> None:
        token_src = (ROOT / "nova_ui" / "token_server.py").read_text(encoding="utf-8")
        self.assertIn('"kn-IN": "Kannada"', token_src)
        self.assertIn("build_language_rules", token_src)
        self.assertIn('os.environ.get("LAN", "Hindi")', token_src)

        types_src = (ROOT / "nova_ui" / "src" / "types" / "ultron.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("'kn-IN'", types_src)
        self.assertIn("lang: 'hi-IN',", types_src)

        store_src = (ROOT / "nova_ui" / "src" / "state" / "ultronStore.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("v.lang.startsWith('kn')", store_src)
        self.assertIn("settings().lang || 'hi-IN'", store_src)

        for rel in (
            "nova_ui/src/components/voice/SettingsDrawer.tsx",
            "nova_ui/src/components/voice/UltronTour.tsx",
            "nova_ui/src/components/workspace/WorkspacePages.tsx",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("'kn-IN': 'Kannada'", src, rel)
            self.assertIn('value="kn-IN"', src, rel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
