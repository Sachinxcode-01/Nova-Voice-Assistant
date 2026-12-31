"""Offline unit tests for habit tracker, snippet vault, bookmarks, journal & quick calc."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from unittest.mock import patch

import pytest

from Tools import (
    bookmark_vault,
    habit_streak,
    quick_calc,
    snippet_vault,
    tool_packs,
    voice_journal,
    widget_forge,
)


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "nova_life.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db_file))
    return db_file


def test_habit_streak_lifecycle_and_widget(isolated_db) -> None:
    today = date.today()
    cur_s, long_s, done_today = habit_streak._compute_habit_streaks(
        {today - timedelta(days=2), today - timedelta(days=1), today}, today=today
    )
    assert (cur_s, long_s, done_today) == (3, 3, True)

    assert "Checked off 'dsa'" in asyncio.run(habit_streak.track_habit("DSA"))
    st = asyncio.run(habit_streak.habit_status("dsa"))
    assert "1d streak" in st and "done today" in st
    w_out = asyncio.run(habit_streak.pin_habits_widget(open_widget=False))
    assert "Saved habit grid widget" in w_out
    assert widget_forge.get_widget("nova_habit_grid") is not None
    assert "Unchecked 'dsa'" in asyncio.run(habit_streak.track_habit("DSA", action="undo"))
    assert "Deleted habit 'dsa'" in asyncio.run(habit_streak.track_habit("DSA", action="delete"))


def test_snippet_vault_blocks_secrets(isolated_db) -> None:
    refused = asyncio.run(
        snippet_vault.save_snippet("bad", "TOKEN=ghp_" + "a" * 30)
    )
    assert "Refused" in refused

    ok = asyncio.run(
        snippet_vault.save_snippet(
            "Git Reset Hard", "git reset --hard HEAD~1", tags="git,undo", language="bash"
        )
    )
    assert "Saved snippet 'git-reset-hard'" in ok
    found = asyncio.run(snippet_vault.find_snippets("reset", tag="git"))
    assert "git-reset-hard" in found
    got = asyncio.run(snippet_vault.copy_snippet("git-reset-hard"))
    assert "git reset --hard HEAD~1" in got
    assert "Deleted snippet 'git-reset-hard'" in asyncio.run(
        snippet_vault.delete_snippet("git-reset-hard")
    )


def test_bookmark_vault_validation_and_crud(isolated_db) -> None:
    assert "Only valid http" in asyncio.run(bookmark_vault.save_bookmark("javascript:alert(1)"))
    saved = asyncio.run(
        bookmark_vault.save_bookmark("https://realpython.com", "Real Python", tags="python,learn")
    )
    assert "Saved bookmark #1: Real Python" in saved
    assert "unread" in asyncio.run(bookmark_vault.list_bookmarks(tag="python", unread_only=True))
    assert "marked as read" in asyncio.run(bookmark_vault.mark_bookmark_read(1, True))
    assert "No matching bookmarks" in asyncio.run(bookmark_vault.list_bookmarks(unread_only=True))
    assert "Deleted bookmark #1" in asyncio.run(bookmark_vault.delete_bookmark(1))


def test_voice_journal_and_markdown_export(isolated_db, tmp_path) -> None:
    assert "Saved journal entry #1" in asyncio.run(
        voice_journal.add_journal_entry("Shipped 5 features today!", mood="happy", tags="nova")
    )
    recap = asyncio.run(voice_journal.journal_recap(days=7))
    assert "happy (1)" in recap and "Shipped 5 features" in recap
    out_md = tmp_path / "journal.md"
    assert "Exported 1 journal entry" in asyncio.run(
        voice_journal.export_journal_markdown(str(out_md), days=7)
    )
    assert "Shipped 5 features today!" in out_md.read_text(encoding="utf-8")


def test_quick_calc_units_and_offline_fx(isolated_db) -> None:
    assert asyncio.run(quick_calc.calculate_expression("2^10 + sqrt(16)")) == "2^10 + sqrt(16) = 1028"
    assert "Could not calculate" in asyncio.run(quick_calc.calculate_expression("__import__('os').system('id')"))
    assert "Exponent too large" in asyncio.run(quick_calc.calculate_expression("9**99999"))
    assert "5 km = 3.10686 mi" in asyncio.run(quick_calc.convert_unit(5, "km", "mi"))
    assert "100 c = 212 f" in asyncio.run(quick_calc.convert_unit(100, "c", "f"))
    assert "2 gb = 2048 mb" in asyncio.run(quick_calc.convert_unit(2, "gb", "mb"))

    with patch("Tools.quick_calc.httpx.get", side_effect=RuntimeError("offline")):
        fx = asyncio.run(quick_calc.convert_currency(10, "USD", "INR"))
    assert "10.00 USD = 840.00 INR" in fx
    assert "offline approx" in fx


def test_lifestyle_tool_pack_classification() -> None:
    for name in (
        "track_habit",
        "save_snippet",
        "save_bookmark",
        "add_journal_entry",
        "calculate_expression",
        "convert_currency",
    ):
        assert tool_packs.classify_tool(name) == "productivity"
