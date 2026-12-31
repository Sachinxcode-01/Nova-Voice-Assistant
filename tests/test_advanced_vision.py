"""Unit tests for Advanced Vision tools (deep object, code assistant, screen context)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from Tools import camera_analysis, screen_analyzer, tool_packs


def test_deep_object_prompt_and_tool() -> None:
    base = camera_analysis._build_deep_object_prompt()
    assert "Care & Maintenance" in base
    assert "Usage Tips" in base
    assert "User focus:" not in base

    focused = camera_analysis._build_deep_object_prompt("x" * 300)
    assert "User focus: " + ("x" * 240) in focused

    mock_run = AsyncMock(return_value="mock object report")
    with (
        patch.object(camera_analysis._analyzer, "run_with_ui", mock_run),
        patch("Tools.human_core.human_core.on_tool_start") as mock_hook,
    ):
        out = asyncio.run(camera_analysis.deep_object_analysis("how to clean"))
    assert out == "mock object report"
    mock_hook.assert_called_once_with("deep_object_analysis", {"focus": "how to clean"})
    assert "how to clean" in mock_run.await_args.args[0]


def test_code_assistant_prompt_modes_and_tool() -> None:
    opt = screen_analyzer._build_code_assistant_prompt("optimize")
    assert "Mode: optimize." in opt
    assert "complexity" in opt

    custom = screen_analyzer._build_code_assistant_prompt("check SQL injection")
    assert "Mode: review." in custom
    assert "Additional user goal: check SQL injection" in custom

    mock_run = AsyncMock(return_value="mock code review")
    with (
        patch.object(screen_analyzer._analyzer, "run", mock_run),
        patch("Tools.human_core.human_core.on_tool_start") as mock_hook,
    ):
        out = asyncio.run(screen_analyzer.analyze_screen_code("bugs"))
    assert out == "mock code review"
    mock_hook.assert_called_once_with("analyze_screen_code", {"goal": "bugs"})
    assert "Mode: bugs." in mock_run.await_args.args[0]


def test_screen_context_prompt_and_tool() -> None:
    base = screen_analyzer._build_screen_context_prompt()
    assert "Element Relationships" in base
    assert "read-only" in base
    assert "User goal:" not in base

    mock_run = AsyncMock(return_value="mock context plan")
    with (
        patch.object(screen_analyzer._analyzer, "run", mock_run),
        patch("Tools.human_core.human_core.on_tool_start") as mock_hook,
    ):
        out = asyncio.run(screen_analyzer.understand_screen_context("fix failing test"))
    assert out == "mock context plan"
    mock_hook.assert_called_once_with(
        "understand_screen_context", {"task": "fix failing test"}
    )
    assert "User goal: fix failing test" in mock_run.await_args.args[0]


def test_vision_tool_pack_classification() -> None:
    assert tool_packs.classify_tool("deep_object_analysis") == "vision"
    assert tool_packs.classify_tool("analyze_screen_code") == "vision"
    assert tool_packs.classify_tool("understand_screen_context") == "vision"
    assert tool_packs.classify_tool("analyze_screen") == "core"
    assert tool_packs.classify_tool("camera_analysis") == "core"
