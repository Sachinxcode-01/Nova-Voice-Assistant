import pyautogui
import time
import subprocess
import os
from livekit.agents import function_tool
import pygetwindow as gw

# ==================== LOGGY3 CONTROL ====================

LOGGY3_EXE_PATH = r"C:\Users\kalin\AppData\Local\Loggy3\Loggy3.exe"


def _find_loggy3_window():
    """Find the Loggy3 window by title."""
    for w in gw.getAllWindows():
        if 'loggy' in w.title.lower() or 'loggy3' in w.title.lower():
            return w
    return None


@function_tool()
async def open_loggy3() -> str:
    """Open Loggy3 application"""
    try:
        window = _find_loggy3_window()
        if window:
            window.activate()
            time.sleep(1)
            return "✅ Loggy3 already open, brought to foreground."

        # Try to launch from known path
        if os.path.exists(LOGGY3_EXE_PATH):
            subprocess.Popen([LOGGY3_EXE_PATH])
            time.sleep(5)
            return "✅ Loggy3 opened successfully."

        # Try Windows Start Menu search
        print("🚀 Opening app: loggy3")
        original_pos = pyautogui.position()

        pyautogui.press('win')
        time.sleep(1)
        pyautogui.typewrite("loggy3", interval=0.1)
        time.sleep(1)
        pyautogui.press('enter')

        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)
        time.sleep(5)
        return "✅ Loggy3 opened successfully."

    except Exception as e:
        return f"❌ Error opening Loggy3: {str(e)}"


@function_tool()
async def loggy3_start() -> str:
    """Start recording in Loggy3"""
    try:
        window = _find_loggy3_window()
        if not window:
            result = await open_loggy3()
            if "✅" not in result:
                return result
            time.sleep(3)
            window = _find_loggy3_window()
            if not window:
                return "❌ Could not find Loggy3 window."

        window.activate()
        time.sleep(1)

        # The Start button is in the bottom-left footer bar
        # Calculate position: left edge + ~60px, bottom - ~35px
        btn_x = window.left + 60
        btn_y = window.top + window.height - 35

        pyautogui.click(btn_x, btn_y)
        time.sleep(0.5)
        return "▶️ Loggy3 recording started."

    except Exception as e:
        return f"❌ Error starting Loggy3: {str(e)}"


@function_tool()
async def loggy3_stop() -> str:
    """Stop recording in Loggy3"""
    try:
        window = _find_loggy3_window()
        if not window:
            return "❌ Loggy3 is not open."

        window.activate()
        time.sleep(1)

        # The Stop button is in the same position as Start (bottom-left footer)
        btn_x = window.left + 60
        btn_y = window.top + window.height - 35

        pyautogui.click(btn_x, btn_y)
        time.sleep(0.5)
        return "⏹️ Loggy3 recording stopped."

    except Exception as e:
        return f"❌ Error stopping Loggy3: {str(e)}"


@function_tool()
async def loggy3_open_sessions() -> str:
    """Open the Sessions view in Loggy3"""
    try:
        window = _find_loggy3_window()
        if not window:
            result = await open_loggy3()
            if "✅" not in result:
                return result
            time.sleep(3)
            window = _find_loggy3_window()
            if not window:
                return "❌ Could not find Loggy3 window."

        window.activate()
        time.sleep(0.5)

        # Click on "Sessions" in the left sidebar (second section)
        # Sessions button is roughly at left + 100px, top + 150px
        btn_x = window.left + 100
        btn_y = window.top + 150

        pyautogui.click(btn_x, btn_y)
        time.sleep(0.5)
        return "📋 Loggy3 Sessions view opened."

    except Exception as e:
        return f"❌ Error opening Sessions: {str(e)}"


@function_tool()
async def loggy3_open_account() -> str:
    """Open Account settings in Loggy3"""
    try:
        window = _find_loggy3_window()
        if not window:
            result = await open_loggy3()
            if "✅" not in result:
                return result
            time.sleep(3)
            window = _find_loggy3_window()
            if not window:
                return "❌ Could not find Loggy3 window."

        window.activate()
        time.sleep(0.5)

        # Click on user profile button in left sidebar
        btn_x = window.left + 100
        btn_y = window.top + 80

        pyautogui.click(btn_x, btn_y)
        time.sleep(0.5)
        return "👤 Loggy3 Account opened."

    except Exception as e:
        return f"❌ Error opening Account: {str(e)}"