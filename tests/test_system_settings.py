"""Unit tests for Tools.system_settings (radios, theme, timeout, allowlisted Settings pages)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from Tools import system_settings
from safety_gate import safety_gate


@pytest.fixture(autouse=True)
def _reset_gate() -> None:
    prev = safety_gate.mode
    safety_gate.mode = "background"
    safety_gate.abort_event.clear()
    yield
    safety_gate.mode = prev
    safety_gate.abort_event.clear()


def test_winrt_radio_script_validates_tokens() -> None:
    script = system_settings._winrt_radio_script("Bluetooth", "On")
    assert "$wantKind = 'Bluetooth'" in script
    assert "$act = 'On'" in script
    with pytest.raises(ValueError):
        system_settings._winrt_radio_script("Injected'; rm -rf /", "On")
    with pytest.raises(ValueError):
        system_settings._winrt_radio_script("Bluetooth", "Reboot")


def test_settings_pages_all_ms_settings_uris() -> None:
    for key, uri in system_settings.SETTINGS_PAGES.items():
        assert uri.startswith("ms-settings:"), f"{key} has invalid URI {uri}"


def test_control_bluetooth_mocked_and_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_settings, "_is_guest_blocked", lambda: (False, ""))
    monkeypatch.setattr(
        system_settings,
        "_run_powershell_sync",
        lambda script: (0, "Bluetooth|Bluetooth|On|Allowed"),
    )
    res = asyncio.run(system_settings.control_system_setting("bt", "enable"))
    assert "Bluetooth" in res
    assert "On" in res

    safety_gate.mode = "dry-run"
    dry = asyncio.run(system_settings.control_system_setting("bluetooth", "off"))
    assert "dry-run" in dry.lower()


def test_open_unknown_page_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_settings, "_is_guest_blocked", lambda: (False, ""))
    bad = asyncio.run(system_settings.control_system_setting("calc.exe", "open"))
    assert "unknown" in bad.lower()


def test_guest_blocked_on_mutation_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system_settings, "_is_guest_blocked", lambda: (True, "Blocked for guest."))
    mut = asyncio.run(system_settings.control_system_setting("bluetooth", "off"))
    assert "Blocked for guest." == mut

    monkeypatch.setattr(
        system_settings,
        "_run_powershell_sync",
        lambda script: (0, "Bluetooth|Bluetooth|On\nWi-Fi|WiFi|On"),
    )
    ro = asyncio.run(system_settings.control_system_setting("radios", "status"))
    assert "Bluetooth" in ro and "Wi-Fi" in ro


def test_light_mode_alias_maps_to_dark_mode_off(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(system_settings, "_is_guest_blocked", lambda: (False, ""))
    monkeypatch.setattr(
        system_settings,
        "_control_dark_mode_sync",
        lambda act: (seen.append(act) or f"OK:{act}"),
    )
    res = asyncio.run(system_settings.control_system_setting("light_mode", "on"))
    assert res == "OK:off"
    assert seen == ["off"]


def test_system_settings_registered_in_agent() -> None:
    src = Path("agent.py").read_text(encoding="utf-8")
    m = re.search(r"tool_list\s*=\s*\[(.*?)\n\s*\]", src, re.S)
    assert m is not None
    items = [
        line.strip().rstrip(",")
        for line in m.group(1).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert "control_system_setting" in items
    assert len(items) == len(set(items))
    assert len(items) == len(set(items))
