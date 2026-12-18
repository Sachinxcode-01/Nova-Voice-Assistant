import pyautogui
import time
import os
import subprocess
from livekit.agents import function_tool
import logging
import sys

logger = logging.getLogger(__name__)

# Paths for image recognition (relative to this script)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
START_IMG = os.path.join(BASE_DIR, "loggy3Start.png")
STOP_IMG = os.path.join(BASE_DIR, "loggy3Stop.png")

# Keyboard shortcuts as alternatives (if configured in Loggy3)
KEY_START = "f8"  # Common recording start shortcut
KEY_STOP = "f9"   # Common recording stop shortcut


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


def _press_key_safe(key):
    """Press a key and return success."""
    try:
        pyautogui.press(key)
        return True
    except Exception:
        return False


def _find_window():
    """Find Loggy3 window by title."""
    import pygetwindow as gw
    for w in gw.getAllWindows():
        if "loggy" in w.title.lower() or "loggy3" in w.title.lower():
            return w
    return None


@function_tool()
async def open_loggy3() -> str:
    """Open Loggy3 application"""
    try:
        # Try to find existing window first
        window = _find_window()
        if window:
            window.activate()
            time.sleep(1)
            return "✅ Loggy3 already open, brought to foreground."

        # Try to launch from common locations
        exe_paths = [
            r"C:\Users\kalin\AppData\Local\Loggy3\Loggy3.exe",
            r"C:\Program Files\Loggy3\Loggy3.exe",
        ]

        for exe_path in exe_paths:
            if os.path.exists(exe_path):
                subprocess.Popen([exe_path])
                time.sleep(3)
                window = _find_window()
                if window:
                    return "✅ Loggy3 opened successfully."
                time.sleep(2)

        # Fallback: Windows Start Menu search
        print("🚀 Opening app: loggy3")
        original_pos = pyautogui.position()

        pyautogui.press('win')
        time.sleep(1)
        pyautogui.typewrite("loggy3", interval=0.1)
        time.sleep(1)
        pyautogui.press('enter')

        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)
        time.sleep(5)
        return "✅ Loggy3 opened successfully (Start Menu)."

    except Exception as e:
        logger.error(f"Error opening Loggy3: {e}")
        return f"❌ Error opening Loggy3: {str(e)}"


@function_tool()
async def loggy3_start() -> str:
    """Start recording in Loggy3 using image recognition first, then keyboard shortcut."""
    try:
        # Method 1: Image recognition using provided start image
        start_img = os.path.join(BASE_DIR, "loggy3Start.png")
        if os.path.exists(start_img):
            pos = _locate_on_screen(start_img, confidence=0.7, timeout=5)
            if pos:
                # Click the found button
                pyautogui.click(pos.x, pos.y)
                time.sleep(0.5)
                return "▶️ Loggy3 recording started (image recognition)."

        # Method 2: Keyboard shortcut fallback
        if _press_key_safe(KEY_START):
            time.sleep(1)
            return "▶️ Loggy3 recording started (keyboard shortcut)."

        # Method 3: Try to find window and click bottom-left area
        window = _find_window()
        if window:
            # Try clicking known relative position
            btn_x = window.left + 80
            btn_y = window.top + window.height - 30
            pyautogui.click(btn_x, btn_y)
            time.sleep(0.5)
            return "▶️ Loggy3 recording started (window position)."

        return "⚠️ Could not start Loggy3 recording - button not found. Try pressing F8 key manually."

    except Exception as e:
        logger.error(f"Error starting Loggy3: {e}")
        return f"❌ Error starting Loggy3: {str(e)}"


@function_tool()
async def loggy3_stop() -> str:
    """Stop recording in Loggy3 using image recognition first, then keyboard shortcut."""
    try:
        # Method 1: Image recognition using provided stop image
        stop_img = os.path.join(BASE_DIR, "loggy3Stop.png")
        if os.path.exists(stop_img):
            pos = _locate_on_screen(stop_img, confidence=0.7, timeout=5)
            if pos:
                pyautogui.click(pos.x, pos.y)
                time.sleep(0.5)
                return "⏹️ Loggy3 recording stopped (image recognition)."

        # Method 2: Keyboard shortcut fallback
        if _press_key_safe(KEY_STOP):
            time.sleep(1)
            return "⏹️ Loggy3 recording stopped (keyboard shortcut)."

        # Method 3: Try to find window and click bottom-left area
        window = _find_window()
        if window:
            btn_x = window.left + 80
            btn_y = window.top + window.height - 30
            pyautogui.click(btn_x, btn_y)
            time.sleep(0.5)
            return "⏹️ Loggy3 recording stopped (window position)."

        return "⚠️ Could not stop Loggy3 recording - button not found. Try pressing F9 key manually."

    except Exception as e:
        logger.error(f"Error stopping Loggy3: {e}")
        return f"❌ Error stopping Loggy3: {str(e)}"


@function_tool()
async def loggy3_open_sessions() -> str:
    """Open Sessions view in Loggy3."""
    try:
        # Try keyboard shortcut (S is common for sessions)
        pyautogui.press('s', interval=0.3)
        time.sleep(0.5)

        # Try to find Sessions button via image if available
        sessions_img = os.path.join(BASE_DIR, "sessions.png")
        if os.path.exists(sessions_img):
            pos = _locate_on_screen(sessions_img, confidence=0.6, timeout=3)
            if pos:
                pyautogui.click(pos.x, pos.y)
                time.sleep(0.5)
                return "📋 Loggy3 Sessions view opened."

        # Try to find window and click sidebar
        window = _find_window()
        if window:
            # Click near left sidebar Sessions area
            btn_x = window.left + 100
            btn_y = window.top + 150
            pyautogui.click(btn_x, btn_y)
            time.sleep(0.5)
            return "📋 Loggy3 Sessions view opened (window position)."

        # Final fallback: press escape then s again
        pyautogui.press('escape')
        time.sleep(0.3)
        return "📋 Loggy3 Sessions view attempted."

    except Exception as e:
        logger.error(f"Error opening sessions: {e}")
        return f"❌ Error opening Loggy3 sessions: {str(e)}"


@function_tool()
async def loggy3_open_account() -> str:
    """Open Account settings in Loggy3."""
    try:
        # Try clicking user profile via image if available
        account_img = os.path.join(BASE_DIR, "account.png")
        if os.path.exists(account_img):
            pos = _locate_on_screen(account_img, confidence=0.6, timeout=3)
            if pos:
                pyautogui.click(pos.x, pos.y)
                time.sleep(0.5)
                return "👤 Loggy3 Account opened (image recognition)."

        # Method 2: Tab navigation and enter
        pyautogui.press('tab', interval=0.2)
        time.sleep(0.3)
        pyautogui.press('enter', interval=0.3)
        time.sleep(1)
        return "👤 Loggy3 Account opened (keyboard navigation)."

        # Method 3: Find window and click profile
        window = _find_window()
        if window:
            # Click near user profile in left sidebar
            btn_x = window.left + 100
            btn_y = window.top + 80
            pyautogui.click(btn_x, btn_y)
            time.sleep(0.5)
            return "👤 Loggy3 Account opened (window position)."

        return "👤 Loggy3 Account attempted."

    except Exception as e:
        logger.error(f"Error opening account: {e}")
        return f"❌ Error opening Loggy3 account: {str(e)}"