import asyncio
import logging
import os
import subprocess
import time

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

import pygetwindow as gw
from livekit.agents import function_tool

from Tools.bytune import _activate_window_sync

logger = logging.getLogger(__name__)

# Paths for image recognition (relative to this script)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
START_IMG = os.path.join(BASE_DIR, "loggy3Start.png")
STOP_IMG = os.path.join(BASE_DIR, "loggy3Stop.png")

KEY_START = "f8"
KEY_STOP = "f9"


def _locate_on_screen(image_path, confidence=0.8, timeout=5):
    """Find image on screen with timeout, returns center coordinates or None."""
    start = time.time()
    while time.time() - start < timeout:
        try:
            location = pyautogui.locateOnScreen(image_path, confidence=confidence)
            if location:
                return pyautogui.center(location)
        except Exception:
            pass
        time.sleep(0.3)
    return None


def _press_key_safe(key) -> bool:
    try:
        pyautogui.press(key)
        return True
    except Exception:
        return False


def _find_window_sync():
    for w in gw.getAllWindows():
        title = (w.title or "").lower()
        if "loggy" in title or "loggy3" in title:
            return w
    return None


def _candidate_exe_paths():
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    return [
        p
        for p in (
            os.path.join(local_app, "Loggy3", "Loggy3.exe") if local_app else "",
            os.path.join(local_app, "Programs", "Loggy3", "Loggy3.exe") if local_app else "",
            os.path.join(prog_files, "Loggy3", "Loggy3.exe"),
        )
        if p
    ]


@function_tool()
async def open_loggy3() -> str:
    """Open Loggy3 application"""
    try:
        window = await asyncio.to_thread(_find_window_sync)
        if window:
            await asyncio.to_thread(_activate_window_sync, window)
            await asyncio.sleep(0.3)
            return "✅ Loggy3 already open, brought to foreground."

        for exe_path in _candidate_exe_paths():
            if os.path.exists(exe_path):
                await asyncio.to_thread(subprocess.Popen, [exe_path])
                for _ in range(10):
                    await asyncio.sleep(0.5)
                    if await asyncio.to_thread(_find_window_sync):
                        return "✅ Loggy3 opened successfully."

        print("🚀 Opening app: loggy3")
        original_pos = await asyncio.to_thread(pyautogui.position)
        await asyncio.to_thread(pyautogui.press, "win")
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.typewrite, "loggy3", interval=0.06)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.to_thread(pyautogui.moveTo, original_pos.x, original_pos.y, duration=0.1)

        for _ in range(10):
            await asyncio.sleep(0.5)
            if await asyncio.to_thread(_find_window_sync):
                return "✅ Loggy3 opened successfully (Start Menu)."
        return "⚠️ Launch triggered for Loggy3, but its window did not appear yet."
    except Exception as e:
        logger.error(f"Error opening Loggy3: {e}")
        return f"❌ Error opening Loggy3: {str(e)}"


@function_tool()
async def loggy3_start() -> str:
    """Start recording in Loggy3 using image recognition first, then keyboard shortcut."""
    try:
        if os.path.exists(START_IMG):
            pos = await asyncio.to_thread(_locate_on_screen, START_IMG, 0.7, 4)
            if pos:
                await asyncio.to_thread(pyautogui.click, pos.x, pos.y)
                await asyncio.sleep(0.3)
                return "▶️ Loggy3 recording started (image recognition)."

        if await asyncio.to_thread(_press_key_safe, KEY_START):
            await asyncio.sleep(0.4)
            return "▶️ Loggy3 recording started (keyboard shortcut)."

        window = await asyncio.to_thread(_find_window_sync)
        if window:
            btn_x = window.left + 80
            btn_y = window.top + window.height - 30
            await asyncio.to_thread(pyautogui.click, btn_x, btn_y)
            await asyncio.sleep(0.3)
            return "▶️ Loggy3 recording started (window position)."

        return "⚠️ Could not start Loggy3 recording - button not found. Try pressing F8 key manually."
    except Exception as e:
        logger.error(f"Error starting Loggy3: {e}")
        return f"❌ Error starting Loggy3: {str(e)}"


@function_tool()
async def loggy3_stop() -> str:
    """Stop recording in Loggy3 using image recognition first, then keyboard shortcut."""
    try:
        if os.path.exists(STOP_IMG):
            pos = await asyncio.to_thread(_locate_on_screen, STOP_IMG, 0.7, 4)
            if pos:
                await asyncio.to_thread(pyautogui.click, pos.x, pos.y)
                await asyncio.sleep(0.3)
                return "⏹️ Loggy3 recording stopped (image recognition)."

        if await asyncio.to_thread(_press_key_safe, KEY_STOP):
            await asyncio.sleep(0.4)
            return "⏹️ Loggy3 recording stopped (keyboard shortcut)."

        window = await asyncio.to_thread(_find_window_sync)
        if window:
            btn_x = window.left + 80
            btn_y = window.top + window.height - 30
            await asyncio.to_thread(pyautogui.click, btn_x, btn_y)
            await asyncio.sleep(0.3)
            return "⏹️ Loggy3 recording stopped (window position)."

        return "⚠️ Could not stop Loggy3 recording - button not found. Try pressing F9 key manually."
    except Exception as e:
        logger.error(f"Error stopping Loggy3: {e}")
        return f"❌ Error stopping Loggy3: {str(e)}"


@function_tool()
async def loggy3_open_sessions() -> str:
    """Open Sessions view in Loggy3."""
    try:
        sessions_img = os.path.join(BASE_DIR, "sessions.png")
        if os.path.exists(sessions_img):
            pos = await asyncio.to_thread(_locate_on_screen, sessions_img, 0.6, 3)
            if pos:
                await asyncio.to_thread(pyautogui.click, pos.x, pos.y)
                await asyncio.sleep(0.3)
                return "📋 Loggy3 Sessions view opened."

        await asyncio.to_thread(pyautogui.press, "s")
        await asyncio.sleep(0.3)
        window = await asyncio.to_thread(_find_window_sync)
        if window:
            btn_x = window.left + 100
            btn_y = window.top + 150
            await asyncio.to_thread(pyautogui.click, btn_x, btn_y)
            await asyncio.sleep(0.3)
            return "📋 Loggy3 Sessions view opened (window position)."

        return "📋 Loggy3 Sessions view attempted."
    except Exception as e:
        logger.error(f"Error opening sessions: {e}")
        return f"❌ Error opening Loggy3 sessions: {str(e)}"


@function_tool()
async def loggy3_open_account() -> str:
    """Open Account settings in Loggy3."""
    try:
        account_img = os.path.join(BASE_DIR, "account.png")
        if os.path.exists(account_img):
            pos = await asyncio.to_thread(_locate_on_screen, account_img, 0.6, 3)
            if pos:
                await asyncio.to_thread(pyautogui.click, pos.x, pos.y)
                await asyncio.sleep(0.3)
                return "👤 Loggy3 Account opened (image recognition)."

        window = await asyncio.to_thread(_find_window_sync)
        if window:
            btn_x = window.left + 100
            btn_y = window.top + 80
            await asyncio.to_thread(pyautogui.click, btn_x, btn_y)
            await asyncio.sleep(0.3)
            return "👤 Loggy3 Account opened (window position)."

        await asyncio.to_thread(pyautogui.press, "tab")
        await asyncio.sleep(0.2)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.sleep(0.4)
        return "👤 Loggy3 Account opened (keyboard navigation)."
    except Exception as e:
        logger.error(f"Error opening account: {e}")
        return f"❌ Error opening Loggy3 account: {str(e)}"
