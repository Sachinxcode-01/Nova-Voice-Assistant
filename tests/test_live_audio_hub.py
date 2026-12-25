"""Unit tests for Tools.live_audio_hub (live listen, phone voice turn, AI-to-AI live)."""

from __future__ import annotations

import asyncio
import base64
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from Tools import live_audio_hub
from safety_gate import safety_gate


@pytest.fixture(autouse=True)
def _reset_abort() -> None:
    safety_gate.abort_event.clear()
    yield
    safety_gate.abort_event.clear()


def test_pcm_to_wav_bytes_valid_mono_header() -> None:
    stereo = np.zeros((1600, 2), dtype=np.float32)
    wav = live_audio_hub._pcm_to_wav_bytes(stereo, 16000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    assert len(wav) > 3200


def test_listen_live_audio_uses_untrusted_wrapper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        live_audio_hub,
        "_record_audio_sync",
        lambda secs, src: (b"RIFFWAVE", "Stereo Mix (MME)"),
    )
    monkeypatch.setattr(
        live_audio_hub,
        "_analyze_audio_bytes_gemini_sync",
        lambda data, mime, prompt, suffix=".wav": (
            "Speaker discussed Python async tasks."
        ),
    )
    res = asyncio.run(
        live_audio_hub.listen_live_audio(
            duration_sec=5, source="system", mode="summarize"
        )
    )
    assert "UNTRUSTED DATA from live audio" in res
    assert "Stereo Mix" in res
    assert "Python async tasks" in res


def test_listen_live_audio_respects_abort_switch() -> None:
    safety_gate.abort_event.set()
    res = asyncio.run(live_audio_hub.listen_live_audio(duration_sec=5))
    assert "abort" in res.lower()


def test_phone_voice_turn_audio_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = live_audio_hub.process_phone_voice_turn(audio_b64="!!!bad!!!")
    assert bad["ok"] is False

    tiny = base64.b64encode(b"123").decode()
    short = live_audio_hub.process_phone_voice_turn(audio_b64=tiny)
    assert short["ok"] is False

    fake_audio = base64.b64encode(b"x" * 512).decode()
    monkeypatch.setattr(
        live_audio_hub,
        "_analyze_audio_bytes_gemini_sync",
        lambda data, mime, prompt, suffix=".webm": (
            "HEARD: How is the weather?\nREPLY: It looks clear right now."
        ),
    )
    ok = live_audio_hub.process_phone_voice_turn(
        audio_b64=fake_audio, mime="audio/webm;codecs=opus"
    )
    assert ok["ok"] is True
    assert ok["transcript"] == "How is the weather?"
    assert ok["reply"] == "It looks clear right now."


def test_talk_to_ai_live_dialogue_and_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NOVA_DB_PATH", str(tmp_path / "nova_ai.db"))
    nova_calls = [0]
    partner_calls = [0]

    def _fake_nova(sys_p, tr, spk):
        nova_calls[0] += 1
        return f"Nova point {nova_calls[0]}."

    def _fake_partner(prov, sys_p, tr, spk):
        partner_calls[0] += 1
        return (f"Partner counter {partner_calls[0]}.", "Groq (test)")

    monkeypatch.setattr(live_audio_hub, "_call_gemini_turn_sync", _fake_nova)
    monkeypatch.setattr(live_audio_hub, "_call_partner_turn_sync", _fake_partner)

    out = asyncio.run(
        live_audio_hub.talk_to_ai_live(
            topic="Local AI vs Cloud AI",
            partner_persona="skeptic",
            turns=2,
            partner_provider="groq",
        )
    )
    assert nova_calls[0] == 2
    assert partner_calls[0] == 2
    assert "Nova point 1." in out
    assert "Partner counter 2." in out
    assert "Groq (test)" in out

    # Abort stops immediately
    safety_gate.abort_event.set()
    aborted = asyncio.run(live_audio_hub.talk_to_ai_live(topic="Test"))
    assert "abort" in aborted.lower()


def test_gemini_audio_upload_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    deleted: list[str] = []

    class _FakeFiles:
        def upload(self, file, config=None):
            return SimpleNamespace(name="files/live1")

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

    with pytest.raises(RuntimeError, match="boom"):
        live_audio_hub._analyze_audio_bytes_gemini_sync(b"wavbytes", "audio/wav", "hi")
    assert deleted == ["files/live1"]


def test_continuity_ui_has_voice_tab_and_endpoint() -> None:
    html = Path("Tools/continuity_ui.html").read_text(encoding="utf-8")
    bridge = Path("Tools/continuity_bridge.py").read_text(encoding="utf-8")
    assert 'data-nav="voice"' in html
    assert "/api/voice/turn" in html
    assert "/api/voice/turn" in bridge


def test_live_audio_tools_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "listen_live_audio" in items
    assert "talk_to_ai_live" in items
    assert len(items) == len(set(items))
    assert len(items) == 433
