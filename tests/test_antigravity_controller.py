# ruff: noqa: E402 — sys.path must include repo root before importing Tools
"""Unit tests for the end-to-end Antigravity IDE / App / CLI voice controller."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import instant_router
from Tools import antigravity_controller as ag
from prompts import build_agent_instruction


class _FakeWindow:
    def __init__(self, title: str, hwnd: int, minimized: bool = False) -> None:
        self.title = title
        self._hWnd = hwnd
        self.isMinimized = minimized
        self.actions: list[str] = []

    def activate(self) -> None:
        self.actions.append("activate")

    def restore(self) -> None:
        self.actions.append("restore")
        self.isMinimized = False

    def minimize(self) -> None:
        self.actions.append("minimize")

    def maximize(self) -> None:
        self.actions.append("maximize")

    def close(self) -> None:
        self.actions.append("close")


class TestAntigravityController(unittest.TestCase):
    def test_ide_action_aliases_and_unknown(self) -> None:
        self.assertEqual(ag._resolve_ide_action("open chat")[0], "agent_chat")
        self.assertEqual(ag._resolve_ide_action("Inline Edit")[0], "inline_command")
        self.assertEqual(ag._resolve_ide_action("save-all")[0], "save_all")
        self.assertEqual(ag._resolve_ide_action("git")[0], "source_control")
        self.assertIsNone(ag._resolve_ide_action("nonexistent_ide_action"))

    def test_find_paths_and_process_verification(self) -> None:
        paths = ag.find_antigravity_paths()
        self.assertEqual(set(paths.keys()), {"ide_exe", "ide_cli", "app_exe", "agy_cli"})
        fake_wins = [
            _FakeWindow("Antigravity Docs - Google Chrome", 101),
            _FakeWindow("MyApp - Antigravity IDE", 202),
            _FakeWindow("Antigravity App", 303),
        ]
        proc_map = {
            101: "chrome.exe",
            202: "antigravity ide.exe",
            303: "antigravity.exe",
        }
        with mock.patch.object(ag.gw, "getAllWindows", return_value=fake_wins), mock.patch.object(
            ag, "_window_process_name", side_effect=lambda hwnd: proc_map.get(hwnd, "")
        ):
            found = ag._find_antigravity_windows()
        self.assertEqual([w._hWnd for w in found], [202, 303])

    def test_safety_modes_and_abort(self) -> None:
        with mock.patch.object(ag, "is_aborted", return_value=True):
            self.assertIn("Stopped", asyncio.run(ag.antigravity_ide_action("save")))
            self.assertIn("Stopped", asyncio.run(ag.antigravity_ai_prompt("hi")))
            self.assertIn("Stopped", asyncio.run(ag.antigravity_cli_run("hi")))

        with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
            ag, "get_mode", return_value="dry-run"
        ):
            self.assertIn("Dry-run", asyncio.run(ag.antigravity_ide_action("save_all")))
            self.assertIn("Dry-run", asyncio.run(ag.antigravity_open()))
            self.assertIn("Dry-run", asyncio.run(ag.antigravity_run_terminal_command("pytest")))

        with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
            ag, "get_mode", return_value="guide"
        ):
            out = asyncio.run(ag.antigravity_ide_action("command_palette"))
            self.assertIn("Guide mode", out)
            self.assertIn("CTRL+SHIFT+P", out)

    def test_open_file_goto_and_diff_and_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fa = Path(tmp) / "a.py"
            fb = Path(tmp) / "b.py"
            fbase = Path(tmp) / "base.py"
            fres = Path(tmp) / "res.py"
            for p in (fa, fb, fbase):
                p.write_text("x = 1\n", encoding="utf-8")

            fake_paths = {"ide_exe": "ide.exe", "ide_cli": "ide.cmd", "app_exe": None, "agy_cli": "agy.exe"}
            with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
                ag, "get_mode", return_value="background"
            ), mock.patch.object(
                ag, "find_antigravity_paths", return_value=fake_paths
            ), mock.patch.object(ag, "_spawn_detached") as m_spawn:
                msg = asyncio.run(ag.antigravity_open_file(str(fa), line=42, column=7, reuse_window=True))
                self.assertIn("line 42", msg)
                m_spawn.assert_called_with(["ide.cmd", "-r", "-g", f"{fa}:42:7"], False)

                asyncio.run(ag.antigravity_diff_or_merge(str(fa), str(fb)))
                m_spawn.assert_called_with(["ide.cmd", "-d", str(fa), str(fb)], False)

                asyncio.run(ag.antigravity_diff_or_merge(str(fa), str(fb), str(fbase), str(fres)))
                m_spawn.assert_called_with(["ide.cmd", "-m", str(fa), str(fb), str(fbase), str(fres)], False)

    def test_close_window_and_terminal_and_uninstall_require_confirmation(self) -> None:
        win = _FakeWindow("Proj - Antigravity IDE", 202)
        with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
            ag, "get_mode", return_value="background"
        ), mock.patch.object(
            ag, "_find_antigravity_windows", return_value=[win]
        ), mock.patch.object(
            ag, "require_confirmation", new=mock.AsyncMock(return_value=False)
        ) as m_confirm:
            out = asyncio.run(ag.antigravity_focus_or_window("close_window"))
            self.assertIn("Cancelled", out)
            self.assertEqual(win.actions, [])
            m_confirm.assert_awaited_once()

            out_term = asyncio.run(ag.antigravity_run_terminal_command("rm -rf /tmp/x"))
            self.assertIn("Cancelled", out_term)

        fake_paths = {"ide_exe": None, "ide_cli": "ide.cmd", "app_exe": None, "agy_cli": "agy.exe"}
        with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
            ag, "get_mode", return_value="background"
        ), mock.patch.object(
            ag, "find_antigravity_paths", return_value=fake_paths
        ), mock.patch.object(
            ag, "require_confirmation", new=mock.AsyncMock(return_value=False)
        ), mock.patch.object(ag, "_run_subprocess_sync") as m_run:
            out_ext = asyncio.run(ag.antigravity_extensions("uninstall", "ms-python.python"))
            self.assertIn("Cancelled", out_ext)
            m_run.assert_not_called()

    def test_extension_flag_injection_blocked(self) -> None:
        fake_paths = {"ide_exe": None, "ide_cli": "ide.cmd", "app_exe": None, "agy_cli": "agy.exe"}
        with mock.patch.object(ag, "is_aborted", return_value=False), mock.patch.object(
            ag, "find_antigravity_paths", return_value=fake_paths
        ):
            out = asyncio.run(ag.antigravity_extensions("install", "--malicious"))
        self.assertIn("valid extension ID", out)

    def test_cli_args_and_manage_guardrails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmd, err = ag._build_agy_run_args(
                agy_cli="agy.exe",
                prompt="Explain app",
                workspace_dir=tmp,
                model="flash",
                effort="medium",
                mode="plan",
                continue_last=True,
                sandbox=True,
            )
        self.assertIsNone(err)
        self.assertEqual(
            cmd,
            [
                "agy.exe",
                "--add-dir",
                tmp,
                "--model",
                "flash",
                "--effort",
                "medium",
                "--mode",
                "plan",
                "--continue",
                "--sandbox",
                "--print",
                "Explain app",
                "--output-format",
                "text",
            ],
        )
        self.assertNotIn("--dangerously-skip-permissions", cmd or [])

        # Block --dangerously-skip-permissions inside cli_manage
        out = asyncio.run(ag.antigravity_cli_manage("models", "--dangerously-skip-permissions"))
        self.assertIn("Blocked", out)

        # Missing target rejected
        out_missing = asyncio.run(ag.antigravity_cli_manage("plugin_install", ""))
        self.assertIn("requires a target", out_missing)

    def test_conversations_env_guard_and_http_payload(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            out = asyncio.run(ag.antigravity_conversations("list"))
        self.assertIn("ANTIGRAVITY_LS_ADDRESS", out)

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return json.dumps({"conversations": [{"id": "c1"}]}).encode("utf-8")

        env = {
            "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:12345",
            "ANTIGRAVITY_CSRF_TOKEN": "tok",
        }
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            ag.urllib.request, "urlopen", return_value=_FakeResp()
        ) as m_open:
            out_list = asyncio.run(ag.antigravity_conversations("list", page_size=5))
        self.assertIn("c1", out_list)
        req = m_open.call_args.args[0]
        self.assertEqual(req.full_url, "http://127.0.0.1:12345/product.v1.ConversationService/ListConversations")
        self.assertEqual(req.get_header("X-antigravity-csrf-token"), "tok")

        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            ag, "require_confirmation", new=mock.AsyncMock(return_value=False)
        ):
            out_del = asyncio.run(ag.antigravity_conversations("delete", conversation_id="c1"))
        self.assertIn("Cancelled", out_del)

    def test_instant_router_antigravity_phrases(self) -> None:
        cases = {
            "open antigravity": ("antigravity_open", ""),
            "open anti-gravity ide": ("antigravity_open", ""),
            "focus anti gravity": ("antigravity_window", "focus"),
            "minimize antigravity": ("antigravity_window", "minimize"),
            "close antigravity window": ("antigravity_window", "close_window"),
            "antigravity status": ("antigravity_status", ""),
            "antigravity new chat": ("antigravity_action", "new_chat"),
            "antigravity save all": ("antigravity_action", "save_all"),
            "antigravity toggle terminal": ("antigravity_action", "toggle_terminal"),
            "antigravity command Git: Pull": ("antigravity_palette", "Git: Pull"),
            "antigravity inline add docstring": ("antigravity_prompt", "inline\nadd docstring"),
            "ask antigravity explain agent.py": ("antigravity_prompt", "chat\nexplain agent.py"),
        }
        for phrase, (kind, value) in cases.items():
            act = instant_router.match(phrase, now=100.0)
            self.assertIsNotNone(act, f"No match for: {phrase}")
            assert act is not None
            self.assertEqual(act.kind, kind, f"Wrong kind for {phrase}: {act}")
            self.assertEqual(act.value, value, f"Wrong value for {phrase}: {act}")

        # Must not steal general questions
        self.assertIsNone(instant_router.match("what is antigravity", now=100.0))

    def test_agent_and_prompt_wire_all_tools(self) -> None:
        agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
        instr = build_agent_instruction("")
        for name in ag.__all__:
            if name.startswith("antigravity_"):
                self.assertIn(name, agent_src, f"{name} missing from agent.py")
                self.assertIn(name, instr, f"{name} missing from prompts.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
