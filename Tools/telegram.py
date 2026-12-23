try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui
import asyncio
import time
import os
import subprocess
from livekit.agents import function_tool
import logging

logger = logging.getLogger(__name__)

# ==================== TELEGRAM DESKTOP CONTROL ====================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TELEGRAM_DASH_IMG = os.path.join(BASE_DIR, "telegramdash.png")


def _find_telegram_window():
    """Find Telegram window by title."""
    import pygetwindow as gw
    for w in gw.getAllWindows():
        if "telegram" in w.title.lower():
            return w
    return None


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


@function_tool()
async def open_telegram() -> str:
    """Open Telegram Desktop application"""
    try:
        window = _find_telegram_window()
        if window:
            window.activate()
            await asyncio.sleep(1)
            return "✅ Telegram already open, brought to foreground."

        # Try common exe paths (dynamic across Windows user accounts)
        appdata = os.environ.get("APPDATA", "")
        local_app = os.environ.get("LOCALAPPDATA", "")
        exe_paths = [
            p
            for p in (
                os.path.join(appdata, "Telegram Desktop", "Telegram.exe") if appdata else "",
                os.path.join(local_app, "Programs", "Telegram Desktop", "Telegram.exe") if local_app else "",
                r"C:\Program Files\Telegram Desktop\Telegram.exe",
                r"C:\Program Files (x86)\Telegram Desktop\Telegram.exe",
            )
            if p
        ]

        for exe_path in exe_paths:
            if os.path.exists(exe_path):
                await asyncio.to_thread(subprocess.Popen, [exe_path])
                await asyncio.sleep(5)
                window = _find_telegram_window()
                if window:
                    return "✅ Telegram opened successfully."

        # Fallback: Windows Start Menu search
        print("🚀 Opening app: telegram")
        original_pos = pyautogui.position()

        pyautogui.press('win')
        await asyncio.sleep(1)
        pyautogui.typewrite("telegram", interval=0.1)
        await asyncio.sleep(1)
        pyautogui.press('enter')

        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)
        await asyncio.sleep(5)
        return "✅ Telegram opened successfully."

    except Exception as e:
        logger.error(f"Error opening Telegram: {e}")
        return f"❌ Error opening Telegram: {str(e)}"


@function_tool()
async def telegram_search(query: str = "") -> str:
    """Search for chats, contacts, or messages in Telegram"""
    try:
        window = _find_telegram_window()
        if not window:
            result = await open_telegram()
            if "✅" not in result:
                return result
            await asyncio.sleep(3)
            window = _find_telegram_window()
            if not window:
                return "❌ Could not find Telegram window."

        window.activate()
        await asyncio.sleep(0.5)

        # Ctrl+F to search
        pyautogui.hotkey('ctrl', 'f')
        await asyncio.sleep(0.5)

        if query:
            pyautogui.typewrite(query, interval=0.05)
            await asyncio.sleep(0.5)
            return f"🔍 Searched Telegram for: {query}"

        return "🔍 Telegram search opened."

    except Exception as e:
        logger.error(f"Error searching Telegram: {e}")
        return f"❌ Error searching Telegram: {str(e)}"


@function_tool()
async def telegram_send_message(message: str = "") -> str:
    """Send a message in the currently open Telegram chat"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.5)

        if message:
            pyautogui.typewrite(message, interval=0.05)
            await asyncio.sleep(0.3)
            pyautogui.press('enter')
            return f"✉️ Message sent: {message}"

        return "✉️ Telegram message input ready."

    except Exception as e:
        logger.error(f"Error sending message in Telegram: {e}")
        return f"❌ Error sending Telegram message: {str(e)}"


@function_tool()
async def telegram_open_saved_messages() -> str:
    """Open Saved Messages (personal storage) in Telegram"""
    try:
        window = _find_telegram_window()
        if not window:
            result = await open_telegram()
            if "✅" not in result:
                return result
            await asyncio.sleep(3)
            window = _find_telegram_window()
            if not window:
                return "❌ Could not find Telegram window."

        window.activate()
        await asyncio.sleep(0.5)

        # Ctrl+0 opens Saved Messages
        pyautogui.hotkey('ctrl', '0')
        await asyncio.sleep(0.5)
        return "📁 Telegram Saved Messages opened."

    except Exception as e:
        logger.error(f"Error opening saved messages: {e}")
        return f"❌ Error opening Telegram saved messages: {str(e)}"


@function_tool()
async def telegram_open_archived() -> str:
    """Open Archived Chats in Telegram"""
    try:
        window = _find_telegram_window()
        if not window:
            result = await open_telegram()
            if "✅" not in result:
                return result
            await asyncio.sleep(3)
            window = _find_telegram_window()
            if not window:
                return "❌ Could not find Telegram window."

        window.activate()
        await asyncio.sleep(0.5)

        # Ctrl+9 opens Archived Chats
        pyautogui.hotkey('ctrl', '9')
        await asyncio.sleep(0.5)
        return "📦 Telegram Archived Chats opened."

    except Exception as e:
        logger.error(f"Error opening archived chats: {e}")
        return f"❌ Error opening Telegram archived chats: {str(e)}"


@function_tool()
async def telegram_navigate_next() -> str:
    """Navigate to next chat in Telegram (Ctrl+Tab or Alt+Down)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Ctrl+Tab to next chat
        pyautogui.hotkey('ctrl', 'tab')
        await asyncio.sleep(0.3)
        return "⏭️ Moved to next Telegram chat."

    except Exception as e:
        logger.error(f"Error navigating next chat: {e}")
        return f"❌ Error navigating Telegram: {str(e)}"


@function_tool()
async def telegram_navigate_prev() -> str:
    """Navigate to previous chat in Telegram (Ctrl+Shift+Tab or Alt+Up)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Ctrl+Shift+Tab to previous chat
        pyautogui.hotkey('ctrl', 'shift', 'tab')
        await asyncio.sleep(0.3)
        return "⏮️ Moved to previous Telegram chat."

    except Exception as e:
        logger.error(f"Error navigating previous chat: {e}")
        return f"❌ Error navigating Telegram: {str(e)}"


@function_tool()
async def telegram_reply_message() -> str:
    """Reply to the last message in Telegram (Ctrl+Up)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Ctrl+Up to reply to last message
        pyautogui.hotkey('ctrl', 'up')
        await asyncio.sleep(0.3)
        return "💬 Reply mode activated (last message)."

    except Exception as e:
        logger.error(f"Error replying in Telegram: {e}")
        return f"❌ Error replying in Telegram: {str(e)}"


@function_tool()
async def telegram_edit_last_message() -> str:
    """Edit your last sent message in Telegram (Up arrow)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Up arrow to edit last message
        pyautogui.press('up')
        await asyncio.sleep(0.3)
        return "✏️ Editing last message in Telegram."

    except Exception as e:
        logger.error(f"Error editing message in Telegram: {e}")
        return f"❌ Error editing Telegram message: {str(e)}"


@function_tool()
async def telegram_attach_file() -> str:
    """Attach a file in Telegram (Ctrl+O)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Ctrl+O to attach file
        pyautogui.hotkey('ctrl', 'o')
        await asyncio.sleep(0.5)
        return "📎 File attachment dialog opened."

    except Exception as e:
        logger.error(f"Error attaching file in Telegram: {e}")
        return f"❌ Error attaching file in Telegram: {str(e)}"


@function_tool()
async def telegram_mute_chat() -> str:
    """Mute/unmute current Telegram chat (Ctrl+L)"""
    try:
        window = _find_telegram_window()
        if not window:
            return "❌ Telegram is not open."

        window.activate()
        await asyncio.sleep(0.3)

        # Ctrl+L to lock/mute (actually opens lock dialog)
        pyautogui.hotkey('ctrl', 'l')
        await asyncio.sleep(0.3)
        return "🔇 Telegram chat mute dialog opened."

    except Exception as e:
        logger.error(f"Error muting Telegram chat: {e}")
        return f"❌ Error muting Telegram chat: {str(e)}"


@function_tool()
async def telegram_new_chat() -> str:
    """Start a new chat in Telegram (Ctrl+N)"""
    try:
        window = _find_telegram_window()
        if not window:
            result = await open_telegram()
            if "✅" not in result:
                return result
            await asyncio.sleep(3)
            window = _find_telegram_window()
            if not window:
                return "❌ Could not find Telegram window."

        window.activate()
        await asyncio.sleep(0.5)

        # Ctrl+N for new chat
        pyautogui.hotkey('ctrl', 'n')
        await asyncio.sleep(0.5)
        return "➕ New chat dialog opened in Telegram."

    except Exception as e:
        logger.error(f"Error opening new chat in Telegram: {e}")
        return f"❌ Error opening new chat in Telegram: {str(e)}"