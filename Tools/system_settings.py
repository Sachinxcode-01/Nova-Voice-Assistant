"""Windows System Settings Controller for Nova.

Provides direct control over everyday Windows 10/11 system settings without
extra packages:
- Live wireless radios (Bluetooth, Wi-Fi): status / on / off / toggle via
  native Windows WinRT `Windows.Devices.Radios.Radio` (no admin required).
- Dark / Light mode (Apps + System theme via HKCU Personalize registry).
- Display screen timeout (`powercfg /change monitor-timeout-*`, 1–120 min).
- Safe allowlisted `ms-settings:<page>` launcher for 35+ Windows Settings pages.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
from typing import Dict, List, Tuple

from livekit.agents import function_tool

from Tools.nova_store import log_action
from safety_gate import safety_gate

logger = logging.getLogger("nova.system_settings")

# Strictly allowlisted ms-settings URIs (prevents arbitrary protocol injection).
SETTINGS_PAGES: Dict[str, str] = {
    "settings": "ms-settings:",
    "home": "ms-settings:",
    "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi",
    "wi-fi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "ethernet": "ms-settings:network-ethernet",
    "vpn": "ms-settings:network-vpn",
    "proxy": "ms-settings:network-proxy",
    "airplane_mode": "ms-settings:network-airplanemode",
    "airplane": "ms-settings:network-airplanemode",
    "hotspot": "ms-settings:network-mobilehotspot",
    "mobile_hotspot": "ms-settings:network-mobilehotspot",
    "display": "ms-settings:display",
    "night_light": "ms-settings:nightlight",
    "sound": "ms-settings:sound",
    "audio": "ms-settings:sound",
    "volume_mixer": "ms-settings:apps-volume",
    "notifications": "ms-settings:notifications",
    "focus": "ms-settings:quiethours",
    "focus_assist": "ms-settings:quiethours",
    "power": "ms-settings:powersleep",
    "sleep": "ms-settings:powersleep",
    "battery": "ms-settings:batterysaver",
    "battery_saver": "ms-settings:batterysaver",
    "energy_saver": "ms-settings:powersleep",
    "storage": "ms-settings:storagesense",
    "multitasking": "ms-settings:multitasking",
    "clipboard": "ms-settings:clipboard",
    "about": "ms-settings:about",
    "system": "ms-settings:about",
    "personalization": "ms-settings:personalization",
    "colors": "ms-settings:colors",
    "themes": "ms-settings:themes",
    "theme": "ms-settings:personalization",
    "dark_mode": "ms-settings:colors",
    "light_mode": "ms-settings:colors",
    "lockscreen": "ms-settings:lockscreen",
    "taskbar": "ms-settings:taskbar",
    "start": "ms-settings:personalization-start",
    "fonts": "ms-settings:fonts",
    "apps": "ms-settings:appsfeatures",
    "default_apps": "ms-settings:defaultapps",
    "startup_apps": "ms-settings:startupapps",
    "accounts": "ms-settings:yourinfo",
    "time": "ms-settings:dateandtime",
    "date": "ms-settings:dateandtime",
    "language": "ms-settings:regionlanguage",
    "gaming": "ms-settings:gaming-gamemode",
    "accessibility": "ms-settings:easeofaccess",
    "privacy": "ms-settings:privacy",
    "camera": "ms-settings:privacy-webcam",
    "microphone": "ms-settings:privacy-microphone",
    "location": "ms-settings:privacy-location",
    "security": "ms-settings:windowsdefender",
    "defender": "ms-settings:windowsdefender",
    "update": "ms-settings:windowsupdate",
    "windows_update": "ms-settings:windowsupdate",
    "troubleshoot": "ms-settings:troubleshoot",
    "devices": "ms-settings:connecteddevices",
    "printers": "ms-settings:printers",
    "mouse": "ms-settings:mousetouchpad",
    "touchpad": "ms-settings:devices-touchpad",
    "keyboard": "ms-settings:typing",
    "screen_timeout": "ms-settings:powersleep",
}

_RADIO_KINDS = {
    "bluetooth": "Bluetooth",
    "bt": "Bluetooth",
    "wifi": "WiFi",
    "wi-fi": "WiFi",
    "radios": "All",
}

_SETTING_ALIASES = {
    "bt": "bluetooth",
    "wi-fi": "wifi",
    "dark": "dark_mode",
    "darkmode": "dark_mode",
    "light": "light_mode",
    "lightmode": "light_mode",
    "nightlight": "night_light",
    "airplanemode": "airplane_mode",
    "batterysaver": "battery_saver",
    "screentimeout": "screen_timeout",
    "startup": "startup_apps",
    "defaultapps": "default_apps",
    "windowsupdate": "update",
}

_ACTION_ALIASES = {
    "enable": "on",
    "turn_on": "on",
    "start": "on",
    "true": "on",
    "disable": "off",
    "turn_off": "off",
    "stop": "off",
    "false": "off",
    "switch": "toggle",
    "check": "status",
    "state": "status",
    "get": "status",
    "show": "open",
    "launch": "open",
}


def _normalize_setting(raw: str) -> str:
    key = re.sub(r"[\s]+", "_", (raw or "").strip().lower()).strip("_")
    return _SETTING_ALIASES.get(key, key)


def _normalize_action(raw: str) -> str:
    key = re.sub(r"[\s-]+", "_", (raw or "status").strip().lower()).strip("_")
    return _ACTION_ALIASES.get(key, key or "status")


def _is_guest_blocked() -> Tuple[bool, str]:
    try:
        from Tools.voice_id import guest_guard_message, is_guest_blocked

        if is_guest_blocked():
            return True, guest_guard_message("system settings controls")
    except Exception:
        pass
    return False, ""


def _winrt_radio_script(kind: str, action: str) -> str:
    """Build a safe PowerShell WinRT script for fixed allowlisted tokens only."""
    if kind not in ("Bluetooth", "WiFi", "All"):
        raise ValueError(f"Unsupported radio kind: {kind}")
    if action not in ("On", "Off", "Toggle", "Status"):
        raise ValueError(f"Unsupported radio action: {action}")

    return (
        "$ErrorActionPreference = 'Stop'; "
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null; "
        "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
        "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' "
        "})[0]; "
        "function Await($op, $type) { "
        "$t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); "
        "$t.Wait(8000) | Out-Null; "
        "return $t.Result "
        "}; "
        "$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) "
        "([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]); "
        f"$wantKind = '{kind}'; $act = '{action}'; "
        "$matched = if ($wantKind -eq 'All') { $radios } else { @($radios | Where-Object { $_.Kind.ToString() -eq $wantKind }) }; "
        "if (-not $matched -or $matched.Count -eq 0) { Write-Output 'NOT_FOUND'; exit 0 }; "
        "if ($act -eq 'Status') { "
        "$matched | ForEach-Object { Write-Output ($_.Name + '|' + $_.Kind + '|' + $_.State) }; exit 0 "
        "}; "
        "Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null; "
        "foreach ($r in $matched) { "
        "$target = if ($act -eq 'Toggle') { "
        "if ($r.State -eq [Windows.Devices.Radios.RadioState]::On) { [Windows.Devices.Radios.RadioState]::Off } else { [Windows.Devices.Radios.RadioState]::On } "
        "} elseif ($act -eq 'On') { [Windows.Devices.Radios.RadioState]::On } else { [Windows.Devices.Radios.RadioState]::Off }; "
        "$res = Await ($r.SetStateAsync($target)) ([Windows.Devices.Radios.RadioAccessStatus]); "
        "Write-Output ($r.Name + '|' + $r.Kind + '|' + $target + '|' + $res) "
        "}"
    )


def _run_powershell_sync(script: str, timeout: float = 15.0) -> Tuple[int, str]:
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return int(proc.returncode), out if proc.returncode == 0 else (err or out)


def _control_radio_sync(kind: str, action: str) -> str:
    if os.name != "nt":
        return "❌ Direct radio control is supported on Windows 10/11."
    script = _winrt_radio_script(kind, action)
    rc, output = _run_powershell_sync(script)
    if rc != 0:
        return f"❌ Radio control failed: {output[:300]}"
    if not output or output == "NOT_FOUND":
        return f"⚠️ No {kind} radio found on this PC."

    lines: List[str] = []
    for row in output.splitlines():
        parts = [p.strip() for p in row.split("|")]
        if action == "Status" and len(parts) >= 3:
            lines.append(f"• {parts[0]} ({parts[1]}): **{parts[2]}**")
        elif len(parts) >= 4:
            status_word = "OK" if parts[3].lower() == "allowed" else parts[3]
            lines.append(f"• {parts[0]} → **{parts[2]}** ({status_word})")
    if not lines:
        return output
    if action == "Status":
        return "📡 **Wireless Radios:**\n" + "\n".join(lines)
    note = (
        "\n⚠️ Turning Wi-Fi off may disconnect Nova's cloud voice until reconnected."
        if kind == "WiFi" and action in ("Off", "Toggle")
        else ""
    )
    return "✅ Updated radio setting:\n" + "\n".join(lines) + note


def _control_dark_mode_sync(action: str) -> str:
    if os.name != "nt":
        return "❌ Dark/Light mode toggle is supported on Windows."
    import winreg

    reg_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    if action == "status":
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ
            ) as k:
                apps, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
                sys_t, _ = winreg.QueryValueEx(k, "SystemUsesLightTheme")
            mode = "Light" if apps else "Dark"
            sys_mode = "Light" if sys_t else "Dark"
            return f"🎨 Theme status: Apps = **{mode}**, System = **{sys_mode}**."
        except OSError as exc:
            return f"❌ Could not read Windows theme: {exc}"

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
    ) as k:
        try:
            cur_apps, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        except OSError:
            cur_apps = 1
        if action == "toggle":
            light_val = 0 if cur_apps else 1
        elif action == "on":
            light_val = 0  # dark mode ON -> light theme = 0
        else:
            light_val = 1  # dark mode OFF -> light theme = 1
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, light_val)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, light_val)
    label = "Dark" if light_val == 0 else "Light"
    return f"🎨 Windows theme switched to **{label} mode** (apps & taskbar)."


def _control_screen_timeout_sync(action: str, value: str) -> str:
    if os.name != "nt":
        return "❌ Screen timeout control is supported on Windows."
    if action == "status":
        rc, out = _run_powershell_sync("powercfg /q SCHEME_CURRENT SUB_VIDEO VIDEOIDLE")
        if rc != 0:
            return f"❌ Could not read screen timeout: {out[:200]}"
        ac_m = re.search(r"Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)", out)
        dc_m = re.search(r"Current DC Power Setting Index:\s*0x([0-9a-fA-F]+)", out)
        ac_min = int(ac_m.group(1), 16) // 60 if ac_m else None
        dc_min = int(dc_m.group(1), 16) // 60 if dc_m else None
        return f"🖥️ Screen timeout: Plugged in = **{ac_min} min**, Battery = **{dc_min} min**."

    digits = re.search(r"(\d+)", str(value or ""))
    if not digits:
        return "❌ Specify screen timeout minutes (1–120), e.g. value='10'."
    mins = max(1, min(int(digits.group(1)), 120))
    p1 = subprocess.run(
        ["powercfg", "/change", "monitor-timeout-ac", str(mins)],
        capture_output=True,
        text=True,
        check=False,
    )
    p2 = subprocess.run(
        ["powercfg", "/change", "monitor-timeout-dc", str(mins)],
        capture_output=True,
        text=True,
        check=False,
    )
    if p1.returncode != 0 or p2.returncode != 0:
        err = (
            p1.stderr or p2.stderr or p1.stdout or p2.stdout or "powercfg failed"
        ).strip()
        return f"❌ Could not update screen timeout: {err[:250]}"
    return f"✅ Screen timeout set to **{mins} minute(s)** (plugged in & battery)."


def _open_settings_page(setting: str) -> str:
    uri = SETTINGS_PAGES.get(setting)
    if not uri:
        sample = ", ".join(sorted(k for k in SETTINGS_PAGES if "_" not in k)[:18])
        return f"❌ Unknown Windows Settings page '{setting}'. Try: {sample}, etc."
    if os.name != "nt":
        return f"❌ Opening '{uri}' requires Windows."
    os.startfile(uri)  # type: ignore[attr-defined]
    return f"⚙️ Opened Windows Settings page: **{setting.replace('_', ' ').title()}** (`{uri}`)."


@function_tool()
async def control_system_setting(
    setting: str,
    action: str = "status",
    value: str = "",
) -> str:
    """
    Directly control Windows 10/11 system settings or open any Windows Settings page.

    Direct toggles supported (no admin needed):
    - 'bluetooth': action 'on', 'off', 'toggle', 'status', or 'open'
    - 'wifi': action 'on', 'off', 'toggle', 'status', or 'open'
    - 'radios': action 'status' (lists Bluetooth + Wi-Fi live states)
    - 'dark_mode' / 'light_mode' / 'theme': 'on', 'off', 'toggle', 'status', or 'open'
    - 'screen_timeout': 'status' or 'set' with value in minutes (1–120)

    Open any allowlisted Windows Settings page with action='open':
    display, night_light, sound, notifications, focus, power, battery,
    battery_saver, airplane_mode, hotspot, storage, clipboard, about, colors,
    themes, taskbar, apps, default_apps, startup_apps, accounts, time,
    language, gaming, accessibility, privacy, camera, microphone, location,
    security, defender, update, troubleshoot, devices, printers, mouse,
    touchpad, keyboard, settings.

    Args:
        setting: Setting name (e.g. 'bluetooth', 'wifi', 'dark_mode', 'screen_timeout', 'display')
        action: 'on', 'off', 'toggle', 'status', 'set', or 'open'
        value: Optional value (e.g. minutes '15' for 'screen_timeout')
    """
    s = _normalize_setting(setting)
    a = _normalize_action(action)

    # Convert light_mode convenience alias onto dark_mode
    if s == "light_mode" and a in ("on", "off", "toggle"):
        s = "dark_mode"
        if a == "on":
            a = "off"
        elif a == "off":
            a = "on"

    if not s:
        return "❌ Specify a setting (e.g. 'bluetooth', 'wifi', 'dark_mode', 'screen_timeout', or 'display')."

    is_read_only = a == "status"
    if not is_read_only:
        blocked, msg = _is_guest_blocked()
        if blocked:
            return msg
        if safety_gate.abort_event.is_set():
            return "⛔ Aborted by safety kill switch (Esc × 2)."
        mode = safety_gate.get_mode()
        if mode in ("dry-run", "guide"):
            return f"🧪 [{mode.upper()}] Would apply {a} to '{s}' (no change made)."

    try:
        if a == "open":
            res = await asyncio.to_thread(_open_settings_page, s)
        elif s in _RADIO_KINDS and a in ("on", "off", "toggle", "status"):
            kind = _RADIO_KINDS[s]
            if kind == "All" and a != "status":
                return "⚠️ Specify 'bluetooth' or 'wifi' to toggle a radio (or action='status' for 'radios')."
            res = await asyncio.to_thread(_control_radio_sync, kind, a.title())
        elif s in ("dark_mode", "theme") and a in ("on", "off", "toggle", "status"):
            res = await asyncio.to_thread(_control_dark_mode_sync, a)
        elif s == "screen_timeout" and a in ("status", "set", "on"):
            res = await asyncio.to_thread(
                _control_screen_timeout_sync,
                "status" if a == "status" else "set",
                value,
            )
        elif s in SETTINGS_PAGES:
            # Pages Windows doesn't expose for silent toggling (e.g. airplane_mode, night_light, hotspot)
            extra = (
                " (Windows requires toggling this inside the Settings page.)"
                if a in ("on", "off", "toggle")
                else ""
            )
            res = (await asyncio.to_thread(_open_settings_page, s)) + extra
        else:
            res = _open_settings_page(s)

        log_action(
            "voice",
            "control_system_setting",
            {"setting": s, "action": a, "value": value},
            res[:120],
        )
        return res
    except Exception as exc:
        return f"❌ System setting error ({s}/{a}): {exc}"
