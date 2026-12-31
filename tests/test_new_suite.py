"""Offline unit tests for PR summary, issue draft, standup, focus timer, expenses & vision widgets."""

from __future__ import annotations

import asyncio
import csv
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from Tools import (
    expense_tracker,
    focus_timer,
    github_profile as gp,
    screen_analyzer,
    standup,
    tool_packs,
    widget_forge,
)


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "nova_suite.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db_file))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_USERNAME", raising=False)
    return db_file


def test_github_pr_summary_and_draft_issue(isolated_db, monkeypatch) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/repos/octocat/nova/pulls/6":
            return httpx.Response(
                200,
                json={
                    "title": "Fix CI check",
                    "state": "open",
                    "merged": False,
                    "draft": False,
                    "user": {"login": "octocat"},
                    "head": {"ref": "fix-ci", "sha": "abc123"},
                    "base": {"ref": "main"},
                    "additions": 12,
                    "deletions": 4,
                    "changed_files": 2,
                    "html_url": "https://github.com/octocat/nova/pull/6",
                },
            )
        if req.url.path == "/repos/octocat/nova/commits/abc123/check-runs":
            return httpx.Response(
                200,
                json={
                    "check_runs": [
                        {"name": "lint", "status": "completed", "conclusion": "success"},
                        {"name": "build", "status": "completed", "conclusion": "failure"},
                    ]
                },
            )
        return httpx.Response(404)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as cli:
            info = await gp._fetch_pr_summary("octocat/nova", 6, client=cli)
        assert info["additions"] == 12
        assert len(info["checks"]) == 2
        with patch.object(gp, "_fetch_pr_summary", AsyncMock(return_value=info)):
            out = await gp.github_pr_summary("octocat/nova", 6)
        assert "1 passed, 1 failed" in out
        assert "failing: build" in out

        preview = await gp.github_draft_issue("octocat/nova", "Bug report", "Steps: 1")
        assert "NOT created yet" in preview
        assert "octocat/nova" in preview

        # Without token, confirmed=True refuses safely.
        no_tok = await gp.github_draft_issue(
            "octocat/nova", "Bug report", "Steps: 1", confirmed=True
        )
        assert "requires GITHUB_TOKEN" in no_tok

        # With token, safety_gate blocks unapproved execution.
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_" + "z" * 30)
        with patch("safety_gate.guard_action", AsyncMock(return_value="BLOCKED")):
            blocked = await gp.github_draft_issue(
                "octocat/nova", "Bug report", "Steps: 1", confirmed=True
            )
        assert blocked == "BLOCKED"

    asyncio.run(_run())


def test_generate_daily_standup(isolated_db, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_USERNAME", "octocat")
    monkeypatch.setattr(standup, "_recent_local_commits", lambda *_a, **_kw: ["abc123 feat: test"])
    monkeypatch.setattr(standup, "_open_reminders", lambda **_kw: ["Ship release"])
    monkeypatch.setattr(
        gp,
        "_fetch_public_events",
        AsyncMock(
            return_value=[
                {
                    "type": "PushEvent",
                    "repo": {"name": "octocat/nova"},
                    "created_at": "2026-12-31T09:00:00Z",
                    "payload": {"ref": "refs/heads/main", "size": 2},
                }
            ]
        ),
    )
    monkeypatch.setattr(
        gp,
        "_fetch_pending_items",
        AsyncMock(
            return_value=[
                {
                    "key": "r:1",
                    "kind": "review",
                    "number": "6",
                    "repo": "octocat/nova",
                    "title": "Review CI fix",
                    "url": "https://github.com/octocat/nova/pull/6",
                    "updated_at": "2026-12-31",
                }
            ]
        ),
    )
    monkeypatch.setattr("Tools.calendar_brief.read_calendar_range", lambda *_a, **_kw: [])

    out = asyncio.run(standup.generate_daily_standup())
    assert "Yesterday:" in out and "abc123 feat: test" in out
    assert "Today:" in out and "Ship release" in out
    assert "Blockers:" in out and "Review CI fix" in out


def test_focus_session_lifecycle(isolated_db) -> None:
    with patch("Tools.focus_timer._play_cue_safe"):
        s_out = asyncio.run(focus_timer.start_focus_session(25, "Coding", open_widget=False))
        assert "started: 'Coding' for 25 minute(s)" in s_out

        st_out = asyncio.run(focus_timer.focus_session_status())
        assert "Active focus #1: 'Coding'" in st_out

        fin_out = asyncio.run(focus_timer.finish_focus_session("Wrapped PR"))
        assert "Completed focus session #1" in fin_out
        assert "Wrapped PR" in fin_out

        after = asyncio.run(focus_timer.focus_session_status())
        assert "No active focus session. Today completed: 1 session(s) (25 min)." in after


def test_expense_tracker_and_safe_csv(isolated_db, tmp_path) -> None:
    bad = asyncio.run(expense_tracker.log_expense(-10))
    assert "finite positive" in bad

    r1 = asyncio.run(expense_tracker.log_expense(240, "Food", "=SUM(A1)", "INR"))
    assert "Logged expense #1: INR 240.00 [food]" in r1

    summ = asyncio.run(expense_tracker.expense_summary("monthly"))
    assert "Total: INR 240.00" in summ

    csv_path = tmp_path / "exp.csv"
    exp_out = asyncio.run(expense_tracker.export_expenses_csv(str(csv_path)))
    assert "Exported 1 expense(s)" in exp_out
    with csv_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[1][5] == "'=SUM(A1)"  # formula injection neutralized

    del_out = asyncio.run(expense_tracker.delete_expense(1))
    assert "Deleted expense #1." in del_out
    assert "not found" in asyncio.run(expense_tracker.delete_expense(1))


def test_vision_widget_and_execute_screen_step(isolated_db) -> None:
    out = asyncio.run(
        screen_analyzer.pin_analysis_as_widget(
            "Plant Care", "- Water twice a week\n- Bright indirect light", open_widget=False
        )
    )
    assert "Saved checklist widget 'Plant Care'" in out
    assert widget_forge.get_widget("vis_plant_care") is not None

    with patch.object(screen_analyzer._analyzer, "run", AsyncMock(return_value="Step plan")):
        prev = asyncio.run(screen_analyzer.execute_screen_step("click Run"))
    assert "NOT executed yet" in prev

    with patch("safety_gate.guard_action", AsyncMock(return_value=None)):
        ok = asyncio.run(screen_analyzer.execute_screen_step("click Run", confirmed=True))
    assert "Approved via safety_gate" in ok


def test_new_tool_packs() -> None:
    assert tool_packs.classify_tool("github_pr_summary") == "github"
    assert tool_packs.classify_tool("generate_daily_standup") == "github"
    assert tool_packs.classify_tool("pin_analysis_as_widget") == "vision"
    assert tool_packs.classify_tool("execute_screen_step") == "vision"
    assert tool_packs.classify_tool("start_focus_session") == "productivity"
    assert tool_packs.classify_tool("log_expense") == "productivity"
