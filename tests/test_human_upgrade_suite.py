"""Unit tests for the human-like upgrade suite (isolated temp SQLite DB)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from Tools import (
    cloud_router,
    context_aware,
    emotion_engine,
    nova_store,
    proactive_presence,
    user_choice,
)


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "nova_test.db"
    monkeypatch.setenv("NOVA_DB_PATH", str(db))
    monkeypatch.delenv("NOVA_VISION_EMOTION_OPT_IN", raising=False)
    nova_store._INITIALIZED_DBS.clear()
    with emotion_engine._VISION_LOCK:
        emotion_engine._LAST_VISION_CUE.clear()
    return db


def test_context_aware_migrates_legacy_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    legacy_dir = tmp_path / "NovaContext"
    legacy_dir.mkdir()
    legacy_file = legacy_dir / "context_patterns.json"
    legacy_file.write_text(
        json.dumps({"patterns": [["open chrome", "search"]], "app_context": {"Chrome": {}}, "time_context": {}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(context_aware, "_CONTEXT_DIR", legacy_dir)
    monkeypatch.setattr(context_aware, "_CONTEXT_FILE", legacy_file)

    loaded = context_aware._load_patterns()
    assert loaded["patterns"] == [["open chrome", "search"]]
    stored = json.loads(nova_store.kv_get(context_aware._CONTEXT_KV_KEY) or "{}")
    assert stored["app_context"] == {"Chrome": {}}


def test_user_choice_migrates_and_mirrors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prefs_file = tmp_path / "user_preferences.json"
    prefs_file.write_text(json.dumps({"address_term": "boss", "language": "english"}), encoding="utf-8")
    monkeypatch.setattr(user_choice, "USER_PREFS_FILE", str(prefs_file))

    prefs = user_choice.load_user_preferences()
    assert prefs["address_term"] == "boss"
    prefs["response_style"] = "concise"
    user_choice.save_user_preferences(prefs)

    stored = json.loads(nova_store.kv_get(user_choice._PREFS_KV_KEY) or "{}")
    assert stored["response_style"] == "concise"
    assert json.loads(prefs_file.read_text(encoding="utf-8"))["response_style"] == "concise"


def test_acoustic_baseline_calibration_and_normalization() -> None:
    b1 = emotion_engine.update_acoustic_baseline(pitch_hz=180.0, energy=0.30, speech_rate=3.0)
    assert b1.samples == 1
    assert b1.median_pitch_hz == pytest.approx(180.0)
    b2 = emotion_engine.update_acoustic_baseline(pitch_hz=200.0, energy=0.50, speech_rate=4.0)
    assert b2.samples == 2
    assert 180.0 < b2.median_pitch_hz < 200.0

    delta = emotion_engine.normalize_against_baseline(pitch_hz=220.0, energy=0.60, speech_rate=4.8, baseline=b2)
    assert delta["pitch_ratio"] > 1.0
    assert delta["energy_delta"] > 0.0
    assert delta["rate_delta"] > 0.0


def test_vision_opt_in_privacy_gate_and_fusion() -> None:
    assert emotion_engine.is_vision_emotion_enabled() is False
    assert emotion_engine.ingest_vision_cue("tired", fatigue_score=0.9, confidence=0.9, now=100.0) is False

    emotion_engine.set_vision_emotion_enabled(True)
    assert emotion_engine.is_vision_emotion_enabled() is True
    assert emotion_engine.ingest_vision_cue("neutral", fatigue_score=0.85, confidence=0.9, now=100.0) is True

    state = emotion_engine.build_fused_emotion_state(
        verbal_mood="neutral",
        verbal_conf=0.3,
        acoustic={"mood": "tired", "confidence": 0.7, "energy": 0.2, "speech_rate": 2.1},
        now=105.0,
    )
    assert state["mood"] == "tired"
    assert state["energy"] == "low"
    assert state["pacing"] == "slow"
    assert set(state["sources"]) == {"verbal", "acoustic", "vision"}
    assert "mood=tired" in emotion_engine.format_fused_state_hint(state)

    emotion_engine.set_vision_emotion_enabled(False)
    assert emotion_engine.is_vision_emotion_enabled() is False


def test_proactive_context_snapshot_and_feedback_gate() -> None:
    call_snap = proactive_presence.build_context_snapshot("Google Meet - Team", now=1000.0)
    assert call_snap["on_call"] is True
    assert proactive_presence.nudge_should_fire("break", call_snap, now=1000.0) is False

    fs_snap = proactive_presence.build_context_snapshot("Game", is_fullscreen=True, now=1000.0)
    assert proactive_presence.nudge_should_fire("break", fs_snap, now=1000.0) is False

    typing_snap = proactive_presence.build_context_snapshot("VS Code", typing_active=True, now=1000.0)
    assert proactive_presence.nudge_should_fire("break", typing_snap, now=1000.0) is False

    ide_snap = proactive_presence.build_context_snapshot("VS Code", upcoming_reminders=["Standup"], now=1000.0)
    assert ide_snap["window_category"] == "ide"
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=1000.0) is True

    proactive_presence.mark_nudge_fired("break", now=1000.0)
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=1100.0) is False

    proactive_presence.record_nudge_feedback("break", "snooze", now=1000.0)
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=2000.0) is False
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=3000.0) is True

    proactive_presence.record_nudge_feedback("break", "dismiss", now=3000.0)
    proactive_presence.record_nudge_feedback("break", "dismiss", now=3001.0)
    # Effective cooldown expanded by 1 + 2*0.75 = 2.5x -> 750s after last_fired (1000 -> 1750, but test newer fire).
    proactive_presence.mark_nudge_fired("break", now=4000.0)
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=4600.0) is False
    assert proactive_presence.nudge_should_fire("break", ide_snap, base_cooldown_s=300.0, now=4800.0) is True


def test_route_hybrid_instant_offline_and_failover(monkeypatch: pytest.MonkeyPatch) -> None:
    text, src = cloud_router.route_hybrid(
        "what time is it",
        instant_fn=lambda _: "It is 8:30 AM",
        ollama_fn=lambda _: "ollama reply",
    )
    assert (text, src) == ("It is 8:30 AM", "instant_router")

    text, src = cloud_router.route_hybrid(
        "summarize notes",
        offline=True,
        ollama_fn=lambda p: f"local:{p}",
    )
    assert (text, src) == ("local:summarize notes", "ollama")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(cloud_router, "chat_with_failover", _boom)
    text, src = cloud_router.route_hybrid(
        "hello",
        ollama_fn=lambda _: "fallback reply",
    )
    assert (text, src) == ("fallback reply", "ollama")
