import pyautogui
import time
import subprocess
import os
from livekit.agents import function_tool
import pygetwindow as gw

# ==================== DISCORD CONTROL ====================

@function_tool()
async def open_discord() -> str:
    """Open Discord application"""
    try:
        # Check if already running (loose match)
        discord_windows = [w for w in gw.getAllWindows() if 'discord' in w.title.lower()]
        if discord_windows:
            discord_windows[0].activate()
            time.sleep(1)
            return "✅ Discord already open, brought to foreground."

        # Try Windows Start Menu search
        print("🚀 Opening app: discord")
        original_pos = pyautogui.position()

        pyautogui.press('win')
        time.sleep(1)
        pyautogui.typewrite("discord", interval=0.1)
        time.sleep(1)
        pyautogui.press('enter')

        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)
        time.sleep(3)
        return "✅ Discord opened successfully."

    except Exception as e:
        return f"❌ Error opening Discord: {str(e)}"


@function_tool()
async def discord_mute() -> str:
    """Toggle mute in Discord (Ctrl+Shift+M)"""
    try:
        discord_windows = [w for w in gw.getAllWindows() if 'discord' in w.title.lower()]
        if discord_windows:
            discord_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'shift', 'm')
        return "🔇 Mute toggled"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_deafen() -> str:
    """Toggle deafen in Discord (Ctrl+Shift+D)"""
    try:
        discord_windows = [w for w in gw.getAllWindows() if 'discord' in w.title.lower()]
        if discord_windows:
            discord_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'shift', 'd')
        return "🔇 Deafen toggled"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_push_to_talk() -> str:
    """Toggle push-to-talk in Discord"""
    try:
        discord_windows = [w for w in gw.getAllWindows() if 'discord' in w.title.lower()]
        if discord_windows:
            discord_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'shift', 'p')
        return "🎤 Push-to-talk toggled"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_toggle_screen_share() -> str:
    """Toggle screen share in Discord"""
    try:
        discord_windows = [w for w in gw.getAllWindows() if 'discord' in w.title.lower()]
        if discord_windows:
            discord_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'shift', 's')
        return "📺 Screen share toggled"

    except Exception as e:
        return f"❌ Error: {str(e)}"
