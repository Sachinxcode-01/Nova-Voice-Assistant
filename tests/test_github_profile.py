"""Unit tests for Tools.github_profile (all 5 GitHub features, fully offline)."""

from __future__ import annotations

import asyncio
from datetime import date

import httpx
import pytest

import tools as root_tools
from Tools import github_profile as gp
from Tools import tool_packs, widget_forge


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "nova_test.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db_file))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_USERNAME", raising=False)
    monkeypatch.delenv("NOVA_GITHUB_WATCH_ENABLED", raising=False)
    return db_file


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_clean_username_validation() -> None:
    assert gp._clean_username("@Sachinxcode-01") == "Sachinxcode-01"
    assert gp._clean_username("") == ""
    with pytest.raises(ValueError):
        gp._clean_username("../evil")
    with pytest.raises(ValueError):
        gp._clean_username("-badstart")


def test_compute_streak_and_patterns() -> None:
    days = [
        {"date": "2026-12-20", "count": 2},
        {"date": "2026-12-21", "count": 4},
        {"date": "2026-12-22", "count": 1},
        {"date": "2026-12-23", "count": 3},
        {"date": "2026-12-28", "count": 1},
        {"date": "2026-12-29", "count": 2},
        {"date": "2026-12-30", "count": 5},
    ]
    # Yesterday had activity (2026-12-30) -> current streak stays 3 even with 0 today.
    stats = gp._compute_streak(days, today=date(2026, 12, 31))
    assert stats["current_streak"] == 3
    assert stats["longest_streak"] == 4
    assert stats["committed_today"] is False
    assert stats["total_contributions"] == 18
    assert stats["active_days"] == 7
    assert stats["peak_month"] == "2026-12"
    assert stats["peak_day"] == {"date": "2026-12-30", "count": 5}

    # If today is 2027-01-02 (missed a full day), current streak resets to 0.
    broken = gp._compute_streak(days, today=date(2027, 1, 2))
    assert broken["current_streak"] == 0
    assert broken["longest_streak"] == 4


def test_events_to_counts_and_summary() -> None:
    events = [
        {
            "type": "PushEvent",
            "repo": {"name": "octocat/nova"},
            "created_at": "2026-12-30T10:00:00Z",
            "payload": {"ref": "refs/heads/main", "size": 3},
        },
        {
            "type": "PullRequestEvent",
            "repo": {"name": "octocat/nova"},
            "created_at": "2026-12-30T12:00:00Z",
            "payload": {"action": "opened", "pull_request": {"title": "Add GitHub tool"}},
        },
        {
            "type": "IssuesEvent",
            "repo": {"name": "octocat/nova"},
            "created_at": "2026-12-31T08:00:00Z",
            "payload": {"action": "closed", "issue": {"title": "Fix bug"}},
        },
    ]
    counts = gp._events_to_daily_counts(events)
    assert counts == [
        {"date": "2026-12-30", "count": 4},
        {"date": "2026-12-31", "count": 1},
    ]
    lines = gp._summarize_events(events, limit=5)
    assert "Pushed 3 commit(s) to octocat/nova (main)" in lines[0]
    assert "PR opened in octocat/nova: Add GitHub tool" in lines[1]
    assert "Issue closed in octocat/nova: Fix bug" in lines[2]


def test_graphql_contributions_and_cache(isolated_db, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_" + "a" * 30)
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert req.url.path == "/graphql"
        assert req.headers["authorization"].startswith("Bearer ghp_")
        return httpx.Response(
            200,
            json={
                "data": {
                    "user": {
                        "contributionsCollection": {
                            "contributionCalendar": {
                                "weeks": [
                                    {
                                        "contributionDays": [
                                            {"date": "2026-12-30", "contributionCount": 2},
                                            {"date": "2026-12-31", "contributionCount": 4},
                                        ]
                                    }
                                ]
                            }
                        }
                    }
                }
            },
        )

    async def _run():
        async with _mock_client(handler) as cli:
            d1, note1 = await gp._fetch_contributions("octocat", client=cli)
            d2, _ = await gp._fetch_contributions("octocat", client=cli)
        assert d1 == d2
        assert len(d1) == 2
        assert "GraphQL" in note1
        assert calls["n"] == 1  # served from SQLite TTL cache

    asyncio.run(_run())


def test_language_aggregation_skips_forks(isolated_db) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/users/octocat/repos":
            return httpx.Response(
                200,
                json=[
                    {"full_name": "octocat/app", "fork": False, "language": "Python"},
                    {"full_name": "octocat/forked", "fork": True, "language": "Rust"},
                ],
            )
        if req.url.path == "/repos/octocat/app/languages":
            return httpx.Response(200, json={"Python": 7500, "TypeScript": 2500})
        return httpx.Response(404)

    async def _run():
        async with _mock_client(handler) as cli:
            items, count = await gp._fetch_language_totals("octocat", client=cli, use_cache=False)
        assert count == 1
        assert items == [("Python", 7500, 75.0), ("TypeScript", 2500, 25.0)]
        assert gp._suggest_resources("Python")
        assert gp._suggest_resources("Zig")  # unknown fallback

    asyncio.run(_run())


def test_watcher_seeds_then_alerts_and_dedupes_streak(isolated_db, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_USERNAME", "octocat")
    monkeypatch.setenv("NOVA_GITHUB_STREAK_REMINDER_HOUR", "18")

    state = {
        "items": [
            {
                "html_url": "https://github.com/octocat/nova/pull/1",
                "repository_url": "https://api.github.com/repos/octocat/nova",
                "number": 1,
                "title": "Existing PR",
                "updated_at": "2026-12-30T10:00:00Z",
            }
        ]
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/search/issues":
            q = req.url.params.get("q", "")
            if "is:pr" in q:
                return httpx.Response(200, json={"items": state["items"]})
            return httpx.Response(200, json={"items": []})
        if req.url.path == "/users/octocat/events/public":
            return httpx.Response(
                200,
                json=[
                    {
                        "type": "PushEvent",
                        "repo": {"name": "octocat/nova"},
                        "created_at": "2026-12-30T10:00:00Z",
                        "payload": {"ref": "refs/heads/main", "size": 2},
                    }
                ],
            )
        return httpx.Response(404)

    async def _run():
        async with _mock_client(handler) as cli:
            # First run seeds existing PR (no PR spam), emits one streak nudge after 18:00.
            a1 = await gp.check_github_updates_once(
                client=cli, today=date(2026, 12, 31), now_hour=20
            )
            assert [a["type"] for a in a1] == ["streak"]

            # Second run with a new PR alerts once for the PR, does NOT repeat streak nudge.
            state["items"].append(
                {
                    "html_url": "https://github.com/octocat/nova/pull/2",
                    "repository_url": "https://api.github.com/repos/octocat/nova",
                    "number": 2,
                    "title": "Brand new PR",
                    "updated_at": "2026-12-31T14:00:00Z",
                }
            )
            a2 = await gp.check_github_updates_once(
                client=cli, today=date(2026, 12, 31), now_hour=21
            )
            assert [a["type"] for a in a2] == ["pending"]
            assert "Brand new PR" in a2[0]["message"]

            # Third run is silent.
            a3 = await gp.check_github_updates_once(
                client=cli, today=date(2026, 12, 31), now_hour=22
            )
            assert a3 == []

    asyncio.run(_run())


def test_heatmap_html_offline_escaped_and_savable(isolated_db) -> None:
    days = [
        {"date": "2026-12-29", "count": 2},
        {"date": "2026-12-30", "count": 5},
    ]
    stats = gp._compute_streak(days, today=date(2026, 12, 31))
    raw_html = gp._build_heatmap_html(
        "octo<script>", days, stats, "test note", today=date(2026, 12, 31)
    )
    assert "<script>" not in raw_html
    assert "octo&lt;script&gt;" in raw_html
    assert "https://" not in raw_html
    assert "<svg" in raw_html

    rec = widget_forge.save_widget(
        title="GitHub Test",
        widget_type="custom",
        html_content=raw_html,
        width=860,
        height=380,
        is_pinned=0,
        widget_id="gh_octo_test",
    )
    assert rec["widget_id"] == "gh_octo_test"
    saved = widget_forge.get_widget("gh_octo_test")
    assert saved is not None and "<svg" in saved["html_content"]


def test_voice_tools_and_reminder_integration(isolated_db, monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_USERNAME", "octocat")
    reminded: list[tuple[str, str]] = []

    async def fake_set_reminder(text, time_duration="10 minutes", reminder_type="message"):
        reminded.append((text, time_duration))
        return f"OK:{time_duration}"

    async def fake_fetch_contrib(username, **_kw):
        return ([{"date": date.today().isoformat(), "count": 1}], "mock source")

    async def fake_fetch_langs(username, **_kw):
        return ([("Python", 900, 90.0), ("Shell", 100, 10.0)], 2)

    async def fake_fetch_events(username, **_kw):
        return [
            {
                "type": "PushEvent",
                "repo": {"name": "octocat/nova"},
                "created_at": "2026-12-31T10:00:00Z",
                "payload": {"ref": "refs/heads/main", "size": 2},
            }
        ]

    async def fake_fetch_pending(username, **_kw):
        return [
            {
                "key": "review:https://github.com/octocat/nova/pull/7",
                "kind": "review",
                "number": "7",
                "repo": "octocat/nova",
                "title": "Review me",
                "url": "https://github.com/octocat/nova/pull/7",
                "updated_at": "2026-12-31",
            }
        ]

    monkeypatch.setattr("Tools.reminder.set_reminder", fake_set_reminder)
    monkeypatch.setattr(gp, "_fetch_contributions", fake_fetch_contrib)
    monkeypatch.setattr(gp, "_fetch_language_totals", fake_fetch_langs)
    monkeypatch.setattr(gp, "_fetch_public_events", fake_fetch_events)
    monkeypatch.setattr(gp, "_fetch_pending_items", fake_fetch_pending)

    streak_out = asyncio.run(gp.github_commit_streak(set_daily_reminder_time="20:00"))
    assert "Current streak: 1 day(s)" in streak_out
    assert reminded and reminded[0][1] == "20:00"

    lang_out = asyncio.run(gp.github_language_insights())
    assert "Python (90.0%)" in lang_out and "Real Python" in lang_out

    act_out = asyncio.run(gp.github_recent_activity())
    assert "Pushed 2 commit(s) to octocat/nova" in act_out

    pend_out = asyncio.run(gp.github_pending_items())
    assert "Review requested PR" in pend_out and "Review me" in pend_out

    vis_out = asyncio.run(gp.github_visualize_contributions(open_widget=False))
    assert "Saved heatmap widget (gh_octocat)" in vis_out


def test_tool_pack_and_scheduler_disabled_without_config(isolated_db) -> None:
    assert tool_packs.classify_tool("github_commit_streak") == "github"
    assert tool_packs.classify_tool("github_visualize_contributions") == "github"
    assert root_tools.start_github_watch_scheduler() is None


def test_morning_brief_includes_github_summary(isolated_db, monkeypatch) -> None:
    from Tools import calendar_brief

    monkeypatch.setenv("GITHUB_USERNAME", "octocat")

    async def fake_contrib(user, **_kw):
        return ([{"date": date.today().isoformat(), "count": 2}], "mock")

    async def fake_pending(user, **_kw):
        return [{"key": "k1", "kind": "review", "number": "1", "repo": "o/r", "title": "t", "url": "u", "updated_at": "d"}]

    monkeypatch.setattr(gp, "_fetch_contributions", fake_contrib)
    monkeypatch.setattr(gp, "_fetch_pending_items", fake_pending)
    monkeypatch.setattr(calendar_brief, "read_calendar_range", lambda *_a, **_kw: [])
    monkeypatch.setattr("Tools.send_email.fetch_unread_gmail", lambda **_kw: {"messages": [], "unread_total": 0})
    monkeypatch.setitem(
        __import__("sys").modules,
        "feedparser",
        type("FP", (), {"parse": staticmethod(lambda _url: type("F", (), {"entries": []})())}),
    )

    out = asyncio.run(calendar_brief.get_morning_brief())
    assert "🐙 GitHub (@octocat): 1d streak (done today) | 1 open PR/issue(s)" in out
