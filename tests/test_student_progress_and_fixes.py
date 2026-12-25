"""Tests for student_progeess (incl. SM-2 flashcards), coach sync, schedule_task, user_choice, screen_short."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from livekit.agents.llm.tool_context import FunctionTool

from Tools import companion_tools, schedule_task, screen_short, student_progeess, user_choice


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "nova_test.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db))
    return db


def test_internal_helpers_not_function_tools() -> None:
    for helper in (
        student_progeess.load_all_progress,
        student_progeess.save_all_progress,
        student_progeess.get_student_progress,
        student_progeess._generate_single_student_report,
        student_progeess._generate_all_students_report,
        user_choice.load_user_preferences,
        user_choice.save_user_preferences,
        user_choice.load_user_instructions,
        user_choice.save_user_instructions,
    ):
        assert not isinstance(helper, FunctionTool), f"{helper} should not be a FunctionTool"


def test_track_resume_no_duplicates_and_capped_duration(isolated_db: Path) -> None:
    res1 = asyncio.run(student_progeess.track_topic("Asha", "Recursion", "DSA"))
    res2 = asyncio.run(student_progeess.track_topic("Asha", "recursion", "DSA"))
    assert "start" in res1.lower()
    assert "resume" in res2.lower()

    student, all_p = student_progeess.get_student_progress("Asha")
    assert len(student["topics"]) == 1
    assert len(student["topics"][0]["sessions"]) == 2

    # Simulate an abandoned topic started 72 hours ago -> capped at 4.0h
    old_iso = (datetime.now() - timedelta(hours=72)).isoformat()
    student["topics"][0]["start_time"] = old_iso
    student["topics"][0]["sessions"] = [{"started_at": old_iso}]
    student_progeess.update_student_progress("asha", student, all_p)

    done = asyncio.run(student_progeess.mark_topic_complete("Asha", "Recursion"))
    assert "4.0 hours" in done
    assert "capped" in done.lower()


def test_explicit_study_minutes(isolated_db: Path) -> None:
    asyncio.run(student_progeess.track_topic("Ravi", "SQL Joins", "DB"))
    done = asyncio.run(student_progeess.mark_topic_complete("Ravi", "SQL Joins", study_minutes=45))
    assert "0.8 hours" in done
    student, _ = student_progeess.get_student_progress("Ravi")
    assert abs(student["total_study_time"] - 0.75) < 1e-6


def test_coach_session_score_matches_prefixed_topic(isolated_db: Path) -> None:
    start_msg = asyncio.run(companion_tools.start_coach_session("interview", "Python", "Kiran"))
    assert "Started interview coaching session" in start_msg

    score_msg = asyncio.run(companion_tools.record_coach_score("Kiran", "Python", 8, "Clear explanation"))
    assert "Note add kar diya" in score_msg
    assert "nahi mila" not in score_msg

    student, _ = student_progeess.get_student_progress("Kiran")
    assert len(student["topics"][0]["notes"]) == 1
    assert "8/10" in student["topics"][0]["notes"][0]["note"]


def test_sm2_flashcards_lifecycle(isolated_db: Path) -> None:
    add_msg = asyncio.run(
        student_progeess.add_flashcard("Maya", "Python", "What is a GIL?", "Global Interpreter Lock")
    )
    assert "fc_" in add_msg

    due_msg = asyncio.run(student_progeess.get_due_flashcards("Maya"))
    assert "What is a GIL?" in due_msg

    student, _ = student_progeess.get_student_progress("Maya")
    card_id = student["flashcards"][0]["id"]

    # First good recall -> 1 day
    r1 = asyncio.run(student_progeess.review_flashcard("Maya", card_id, 4))
    assert "1 day" in r1
    # No longer due right now
    due_after = asyncio.run(student_progeess.get_due_flashcards("Maya"))
    assert "up to date" in due_after.lower()

    # Second good recall -> 6 days
    r2 = asyncio.run(student_progeess.review_flashcard("Maya", card_id, 5))
    assert "6 days" in r2

    # Forgot (quality 2) -> reset to 1 day
    r3 = asyncio.run(student_progeess.review_flashcard("Maya", card_id, 2))
    assert "1 day" in r3


def test_schedule_task_tomorrow_bug_fixed() -> None:
    now = datetime.now()
    dt_tomorrow = schedule_task.parse_schedule_time("tomorrow at 11:59 PM")
    assert dt_tomorrow is not None
    assert dt_tomorrow.date() == (now + timedelta(days=1)).date()
    assert dt_tomorrow.hour == 23 and dt_tomorrow.minute == 59

    dt_in = schedule_task.parse_schedule_time("in 15 minutes")
    assert dt_in is not None
    assert 14 <= (dt_in - now).total_seconds() / 60 <= 16

    assert schedule_task.parse_schedule_time("25:99 pm") is None


def test_user_choice_atomic_write_and_report_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(user_choice, "USER_PREFS_FILE", str(tmp_path / "prefs.json"))
    monkeypatch.setattr(user_choice, "USER_INSTRUCTIONS_FILE", str(tmp_path / "inst.json"))
    monkeypatch.setattr(user_choice, "_user_reports_folder", lambda: str(tmp_path / "reports"))
    Path(tmp_path / "reports").mkdir()

    msg = asyncio.run(user_choice.set_user_preference("language", "english"))
    assert "english" in msg.lower()
    assert user_choice.load_user_preferences()["language"] == "english"

    rep = asyncio.run(user_choice.generate_instructions_report())
    assert ".docx" in rep
    assert list((tmp_path / "reports").glob("*.docx"))


def test_screen_short_folder_fallback_without_onedrive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    folder = screen_short._screenshots_folder()
    assert folder == tmp_path / "Pictures" / "nova_screenshots"
    assert folder.is_dir()


def test_agent_tool_list_count_and_no_raw_helpers() -> None:
    import re

    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert len(items) == len(set(items)), "Duplicate tool in agent.py tool_list"
    for forbidden in (
        "load_user_preferences",
        "save_user_preferences",
        "load_user_instructions",
        "save_user_instructions",
    ):
        assert forbidden not in items
    for expected in ("add_flashcard", "get_due_flashcards", "review_flashcard"):
        assert expected in items
