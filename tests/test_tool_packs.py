"""Unit tests for Tools.tool_packs (compact tool selection & zero-reconnect dispatch)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re

from livekit.agents import function_tool

from Tools import tool_packs


@function_tool()
async def _sample_core_tool(x: str = "ok") -> str:
    return f"core:{x}"


@function_tool()
async def vscode_fake_open(path: str) -> str:
    return f"opened:{path}"


@function_tool()
async def merge_pdfs(files: str) -> str:
    return f"merged:{files}"


def test_classify_tool_packs() -> None:
    assert tool_packs.classify_tool("vscode_open_file_by_path") == "vscode"
    assert tool_packs.classify_tool("antigravity_ai_prompt") == "antigravity"
    assert tool_packs.classify_tool("create_excel_file") == "excel"
    assert tool_packs.classify_tool("merge_pdfs") == "pdf"
    assert tool_packs.classify_tool("telegram_send_message") == "messaging"
    assert tool_packs.classify_tool("search_products") == "shopping_maps"
    assert tool_packs.classify_tool("add_flashcard") == "study"
    assert tool_packs.classify_tool("recon_scan") == "security"
    assert tool_packs.classify_tool("send_to_phone") == "continuity"
    assert tool_packs.classify_tool("get_time_info") == "core"
    assert tool_packs.classify_tool("control_system_setting") == "core"


def test_compact_mode_reduces_live_tools_and_dispatches_deferred() -> None:
    all_tools = [_sample_core_tool, vscode_fake_open, merge_pdfs]
    active, stats = tool_packs.select_active_tools(all_tools, raw_packs="core")
    assert stats["compact"] is True
    assert stats["deferred"] == 2
    assert stats["active"] == 3  # 1 core + list_packed_tools + run_packed_tool

    names = [tool_packs.tool_name_of(t) for t in active]
    assert "list_packed_tools" in names
    assert "run_packed_tool" in names
    assert "vscode_fake_open" not in names

    # Zero-reconnect dispatch works for deferred specialist tools
    listing = asyncio.run(tool_packs.list_packed_tools("vscode"))
    assert "vscode_fake_open" in listing

    out = asyncio.run(tool_packs.run_packed_tool("vscode_fake_open", '{"path": "main.py"}'))
    assert out == "opened:main.py"

    # Guardrails
    bad_json = asyncio.run(tool_packs.run_packed_tool("vscode_fake_open", "{bad"))
    assert "Invalid args_json" in bad_json
    non_obj = asyncio.run(tool_packs.run_packed_tool("vscode_fake_open", "[1, 2]"))
    assert "JSON object" in non_obj
    missing = asyncio.run(tool_packs.run_packed_tool("no_such_tool"))
    assert "not found" in missing
    recurse = asyncio.run(tool_packs.run_packed_tool("run_packed_tool"))
    assert "recursively" in recurse


def test_default_mode_keeps_all_tools_unchanged(monkeypatch) -> None:
    monkeypatch.delenv("NOVA_COMPACT_TOOLS", raising=False)
    monkeypatch.delenv("NOVA_TOOL_PACKS", raising=False)
    all_tools = [_sample_core_tool, vscode_fake_open, merge_pdfs]
    active, stats = tool_packs.select_active_tools(all_tools)
    assert stats["compact"] is False
    assert len(active) == 3


def test_measure_real_agent_tool_reduction() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    core_count = sum(1 for n in items if tool_packs.classify_tool(n) == "core")
    assert core_count < len(items) // 2, f"Expected >50% reduction, got {core_count}/{len(items)}"
