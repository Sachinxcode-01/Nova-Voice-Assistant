import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from livekit.agents import function_tool

# PyAutoGUI Configuration
import pyautogui

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.1

_CHROME_NAMES = {"chrome", "google chrome", "googlechrome", "chrome browser"}


def _norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def get_chrome_local_state_path() -> Path:
    local_app = os.environ.get("LOCALAPPDATA", "") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "Google" / "Chrome" / "User Data" / "Local State"


def list_chrome_profiles(local_state_path: Path | None = None) -> list[dict[str, str]]:
    """Read Chrome profiles from Local State JSON sorted to match Chrome's profile picker."""
    path = local_state_path or get_chrome_local_state_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    info_cache = (data.get("profile") or {}).get("info_cache") or {}
    if not isinstance(info_cache, dict):
        return []
    profiles: list[dict[str, str]] = []
    for folder, meta in info_cache.items():
        if not isinstance(meta, dict):
            continue
        name = str(meta.get("name") or folder).strip()
        gaia = str(meta.get("gaia_name") or "").strip()
        email = str(meta.get("user_name") or "").strip()
        profiles.append(
            {
                "dir": str(folder),
                "name": name,
                "gaia_name": gaia,
                "email": email,
            }
        )
    profiles.sort(key=lambda p: (p["name"].lower(), p["dir"].lower()))
    return profiles


def find_chrome_exe() -> str | None:
    which = shutil.which("chrome") or shutil.which("chrome.exe")
    if which:
        return which
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def match_chrome_profile(
    query: str, profiles: list[dict[str, str]]
) -> dict[str, str] | None:
    """Match a spoken profile name, number (1-based), folder, or email prefix."""
    raw = (query or "").strip()
    if not raw or not profiles:
        return None
    if raw.isdigit():
        idx = int(raw) - 1
        if 0 <= idx < len(profiles):
            return profiles[idx]
    q_low = raw.lower()
    q_norm = _norm_key(raw)
    # 1) Exact name, dir, email, or email local-part match
    for p in profiles:
        email_local = p["email"].split("@", 1)[0] if p["email"] else ""
        if q_low in (p["name"].lower(), p["dir"].lower(), p["email"].lower()):
            return p
        if q_norm and q_norm in (
            _norm_key(p["name"]),
            _norm_key(p["dir"]),
            _norm_key(email_local),
        ):
            return p
    # 2) Partial normalized match on profile name or gaia name
    if q_norm:
        for p in profiles:
            if q_norm in _norm_key(p["name"]) or q_norm in _norm_key(p["gaia_name"]):
                return p
    return None


def format_chrome_profile_prompt(profiles: list[dict[str, str]]) -> str:
    items = [f"{i}. {p['name']}" for i, p in enumerate(profiles, 1)]
    return (
        "Multiple Chrome profiles found: "
        + ", ".join(items)
        + ", or Guest mode. "
        "Ask the user which Chrome profile/account they want to open, then call open_app(app_name='chrome', profile='<chosen>')."
    )


def _parse_chrome_request(app_name: str, profile: str) -> tuple[bool, str]:
    clean = " ".join((app_name or "").split()).strip()
    low = clean.lower()
    explicit = (profile or "").strip()
    if low in _CHROME_NAMES:
        return True, explicit
    for prefix in ("google chrome ", "chrome "):
        if low.startswith(prefix):
            rest = clean[len(prefix) :].strip()
            rest = re.sub(r"^(?:with|profile|account|as|in)\s+", "", rest, flags=re.IGNORECASE).strip()
            return True, explicit or rest
    return False, explicit


def launch_chrome_profile(profile_dir: str = "", guest: bool = False) -> tuple[bool, str]:
    exe = find_chrome_exe()
    if not exe:
        return False, "Google Chrome executable not found."
    args = [exe]
    if guest:
        args.append("--guest")
    elif profile_dir:
        args.append(f"--profile-directory={profile_dir}")
    subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return True, "launched"


def _handle_chrome_open(requested_profile: str) -> str | None:
    """Handle Chrome launches with multi-profile awareness. Returns None to fall back to Start Menu."""
    profiles = list_chrome_profiles()
    prof = (requested_profile or "").strip()

    if prof and prof.lower() in ("guest", "guest mode"):
        ok, err = launch_chrome_profile(guest=True)
        return "Opened Google Chrome in Guest mode." if ok else err

    if prof:
        matched = match_chrome_profile(prof, profiles)
        if matched is None:
            if profiles:
                return (
                    f"Chrome profile '{prof}' not found. "
                    + format_chrome_profile_prompt(profiles)
                )
            return None
        ok, err = launch_chrome_profile(profile_dir=matched["dir"])
        return (
            f"Opened Google Chrome with profile '{matched['name']}'."
            if ok
            else err
        )

    if len(profiles) > 1:
        default_prof = os.getenv("NOVA_CHROME_DEFAULT_PROFILE", "").strip()
        if default_prof:
            if default_prof.lower() in ("guest", "guest mode"):
                ok, err = launch_chrome_profile(guest=True)
                return "Opened Google Chrome in Guest mode." if ok else err
            matched = match_chrome_profile(default_prof, profiles)
            if matched is not None:
                ok, err = launch_chrome_profile(profile_dir=matched["dir"])
                return (
                    f"Opened Google Chrome with default profile '{matched['name']}'."
                    if ok
                    else err
                )
        return format_chrome_profile_prompt(profiles)

    if len(profiles) == 1:
        ok, _ = launch_chrome_profile(profile_dir=profiles[0]["dir"])
        if ok:
            return f"Opened Google Chrome with profile '{profiles[0]['name']}'."
    return None


@function_tool()
async def open_app(app_name: str, profile: str = "") -> str:
    """
    Launches applications via Start Menu search, or Google Chrome directly into a chosen profile.

    Args:
        app_name: Application name (e.g., "chrome", "notepad")
        profile: Optional Chrome profile name, number, email prefix, or "guest"
    """
    try:
        from safety_gate import safety_gate, is_aborted
    except Exception:
        import contextlib

        class _NullSafety:
            def internal_action(self):
                return contextlib.nullcontext()

        safety_gate = _NullSafety()

        def is_aborted():
            return False

    original_pos = None
    try:
        if is_aborted():
            return "⛔ Stopped (abort active)."

        app_key = _norm_key(app_name)
        if app_key in ("youtubedownloader", "ytdownloader", "youtubedownloadtool"):
            return (
                "ℹ️ YouTube Downloader is built directly into Nova — no separate app needed. "
                "Just give me the YouTube URL or song/video name and I'll run download_youtube."
            )

        is_chrome, req_profile = _parse_chrome_request(app_name, profile)
        if is_chrome:
            chrome_reply = await asyncio.to_thread(_handle_chrome_open, req_profile)
            if chrome_reply is not None:
                return chrome_reply

        print(f"🚀 ऐप खोलने का प्रयास: {app_name}")
        original_pos = await asyncio.to_thread(pyautogui.position)

        with safety_gate.internal_action():
            # Step 1: Press Win key to open start menu
            await asyncio.to_thread(pyautogui.press, 'win')
            await asyncio.sleep(1)

            # Step 2: Type app name
            await asyncio.to_thread(pyautogui.typewrite, app_name, interval=0.1)
            await asyncio.sleep(1)

            # Step 3: Press Enter to open the app
            await asyncio.to_thread(pyautogui.press, 'enter')

        return f"✅ '{app_name}' खोल दिया गया है।"

    except Exception as e:
        return f"❌ ऐप खोलने में त्रुटि: {str(e)}"

    finally:
        if original_pos is not None:
            try:
                await asyncio.to_thread(pyautogui.moveTo, original_pos.x, original_pos.y, duration=0.1)
            except Exception:
                pass
