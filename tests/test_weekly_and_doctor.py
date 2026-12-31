"""Offline tests for weekly_review, env_doctor, nova_store RLock & lock-safety audit."""

from __future__ import annotations

import ast
import asyncio
import pathlib
from unittest.mock import patch

import pytest

from Tools import env_doctor, expense_tracker, focus_timer, habit_streak, nova_store, tool_packs, voice_journal, weekly_review, widget_forge


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "nova_weekly.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db_file))
    monkeypatch.delenv("GITHUB_USERNAME", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    return db_file


def test_weekly_review_aggregates_all_tables_and_widget(isolated_db) -> None:
    with patch("Tools.focus_timer._play_cue_safe"):
        asyncio.run(focus_timer.start_focus_session(30, "Deep Work", open_widget=False))
        asyncio.run(focus_timer.finish_focus_session("done"))
    asyncio.run(habit_streak.track_habit("Reading"))
    asyncio.run(expense_tracker.log_expense(150, "Food", "Lunch", "INR"))
    asyncio.run(voice_journal.add_journal_entry("Good progress!", mood="focused"))

    with patch("Tools.widget_forge.reopen_widget_window", return_value={"launched": False}):
        out = asyncio.run(weekly_review.weekly_review(days=7, open_widget=True))
    assert "Focus: 1 session(s), 30 min" in out
    assert "Habits: 1 check-in(s)" in out
    assert "INR 150.00" in out
    assert "Journal: 1 entry(ies)" in out
    assert "focused (1)" in out
    assert widget_forge.get_widget("nova_weekly_review") is not None


def test_env_doctor_never_leaks_secret_values(isolated_db, monkeypatch) -> None:
    secret_val = "sk-SUPER_SECRET_VALUE_1234567890"
    monkeypatch.setenv("GOOGLE_API_KEY", secret_val)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    out = asyncio.run(env_doctor.run_env_doctor(check_network=False))
    assert "SQLite DB: OK" in out
    assert "GOOGLE_API_KEY" in out
    assert secret_val not in out


def test_nova_store_lock_is_reentrant_and_packs(isolated_db) -> None:
    with nova_store._LOCK:
        with nova_store._LOCK:
            nova_store.kv_set("rlock_probe", "ok")
            assert nova_store.kv_get("rlock_probe") == "ok"

    assert tool_packs.classify_tool("weekly_review") == "productivity"
    assert tool_packs.classify_tool("run_env_doctor") == "productivity"


def test_no_nova_store_lock_deadlock_patterns() -> None:
    """Guard against calling nova_store locked helpers while holding nova_store._LOCK."""
    flagged: list[str] = []
    for path in sorted(pathlib.Path("Tools").glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "from Tools.nova_store import" not in src or "_LOCK" not in src:
            continue
        tree = ast.parse(src)
        # Skip files that define their own module-local `_LOCK = threading.Lock()`.
        has_local_lock = any(
            isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "_LOCK" for t in n.targets)
            for n in tree.body
        )
        if has_local_lock or path.name == "nova_store.py":
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.With) and any("_LOCK" in ast.unparse(i) for i in node.items):
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and sub.func.id in ("log_action", "kv_get", "kv_set")
                    ):
                        flagged.append(f"{path}:{sub.lineno}->{sub.func.id}")
    assert not flagged, f"Nested nova_store._LOCK calls found: {flagged}"
