"""Unit tests for Tools.video_summarizer (fully offline — mocked yt-dlp/Gemini)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from Tools import student_progeess, video_summarizer


def test_parse_vtt_dedupes_rolling_captions_and_keeps_timestamps() -> None:
    raw = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:04.000
Hello everyone welcome back

00:00:04.000 --> 00:00:07.000
<c>Hello everyone welcome back</c>

00:00:25.000 --> 00:00:28.000
Today we learn Python decorators.
"""
    parsed = video_summarizer._parse_subtitle_text(raw)
    assert parsed.count("Hello everyone welcome back") == 1
    assert "[00:01]" in parsed
    assert "[00:25]" in parsed
    assert "Python decorators" in parsed


def test_validate_remote_url_blocks_bad_schemes_and_loopback() -> None:
    assert video_summarizer._validate_remote_url("https://youtu.be/abc123") == "https://youtu.be/abc123"
    with pytest.raises(ValueError):
        video_summarizer._validate_remote_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        video_summarizer._validate_remote_url("http://127.0.0.1:8080/video.mp4")
    with pytest.raises(ValueError):
        video_summarizer._validate_remote_url("http://localhost/video.mp4")


def test_extractive_fallback_returns_ranked_points_and_chapters() -> None:
    text = (
        "Python decorators wrap functions cleanly without modifying source code. "
        "Decorators are widely used for logging, authentication, and caching. "
        "Hello folks how are you doing today. "
        "Caching with decorators speeds up repeated database queries significantly."
    )
    out = video_summarizer._extractive_fallback(
        "Decorator Guide",
        text,
        detail="brief",
        chapters=["00:00 — Intro", "02:10 — Caching"],
        duration="05:00",
    )
    assert "Decorator Guide" in out
    assert "05:00" in out
    assert "decorators" in out.lower()
    assert "02:10 — Caching" in out


def test_summarize_local_video_with_sibling_srt_and_flashcards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "nova_vid.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db))

    video = tmp_path / "lecture.mp4"
    video.write_bytes(b"fake")
    srt = tmp_path / "lecture.srt"
    srt.write_text(
        "1\n00:00:01,000 --> 00:00:05,000\nBig O notation measures algorithm time complexity.\n",
        encoding="utf-8",
    )

    def _fake_gemini(meta, **kwargs):
        assert "Big O notation" in meta["transcript"]
        return (
            "TL;DR: Big O notation tracks how runtime scales with input size.\n"
            '```json\n[{"question": "What does Big O measure?", "answer": "Algorithm time/space complexity."}]\n```'
        )

    monkeypatch.setattr(video_summarizer, "_summarize_with_gemini_sync", _fake_gemini)

    res = asyncio.run(
        video_summarizer.summarize_video(
            str(video),
            detail="concise",
            save_flashcards=True,
            student_name="Asha",
        )
    )
    assert "UNTRUSTED DATA from video summary" in res
    assert "Big O notation tracks" in res
    assert "```json" not in res
    assert "Saved 1 active-recall flashcard" in res

    student, _ = student_progeess.get_student_progress("Asha")
    assert len(student["flashcards"]) == 1
    assert student["flashcards"][0]["question"] == "What does Big O measure?"


def test_summarize_youtube_offline_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def _fake_fetch(url, tmp_dir, preferred_lang="auto"):
        return {
            "title": "Asyncio Crash Course",
            "channel": "DevChannel",
            "duration": "12:00",
            "description": "",
            "chapters": ["00:00 — Event Loop"],
            "transcript": "[00:01] Asyncio uses an event loop to run coroutines concurrently.",
            "audio_path": None,
        }

    monkeypatch.setattr(video_summarizer, "_fetch_youtube_data_sync", _fake_fetch)

    res = asyncio.run(video_summarizer.summarize_video("https://www.youtube.com/watch?v=xyz", detail="concise"))
    assert "offline" in res.lower()
    assert "Asyncio Crash Course" in res
    assert "event loop" in res.lower()


def test_summarize_video_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "summarize_video" in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))


def test_gemini_audio_upload_always_cleaned_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "sample.mp3"
    audio.write_bytes(b"mp3data")
    deleted: list[str] = []

    class _FakeFiles:
        def upload(self, file):
            return SimpleNamespace(name="files/temp123")

        def delete(self, name):
            deleted.append(name)

    class _FakeModels:
        def generate_content(self, model, contents):
            raise RuntimeError("boom")

    class _FakeClient:
        def __init__(self, api_key):
            self.files = _FakeFiles()
            self.models = _FakeModels()

    import google

    fake_genai = SimpleNamespace(Client=_FakeClient)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setitem(__import__("sys").modules, "google.genai", fake_genai)
    monkeypatch.setattr(google, "genai", fake_genai, raising=False)

    meta = {"title": "Clip", "channel": "", "duration": "01:00", "transcript": "", "audio_path": audio}
    with pytest.raises(RuntimeError, match="boom"):
        video_summarizer._summarize_with_gemini_sync(
            meta, detail="brief", language="en", question="", save_flashcards=False
        )
    assert deleted == ["files/temp123"]
