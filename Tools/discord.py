import asyncio

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

import pygetwindow as gw
from livekit.agents import function_tool

from Tools.bytune import _activate_window_sync

# ==================== DISCORD CONTROL ====================


async def _focus_discord():
    def _scan():
        return [w for w in gw.getAllWindows() if "discord" in (w.title or "").lower()]

    wins = await asyncio.to_thread(_scan)
    if wins:
        await asyncio.to_thread(_activate_window_sync, wins[0])
        await asyncio.sleep(0.25)
        return wins[0]
    return None


@function_tool()
async def open_discord() -> str:
    """Open Discord application"""
    try:
        win = await _focus_discord()
        if win is not None:
            return "✅ Discord already open, brought to foreground."

        print("🚀 Opening app: discord")
        original_pos = await asyncio.to_thread(pyautogui.position)
        await asyncio.to_thread(pyautogui.press, "win")
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.typewrite, "discord", interval=0.06)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.to_thread(pyautogui.moveTo, original_pos.x, original_pos.y, duration=0.1)

        for _ in range(10):
            await asyncio.sleep(0.5)
            if await _focus_discord() is not None:
                return "✅ Discord opened successfully."
        return "⚠️ Launch triggered for Discord, but its window did not appear yet."
    except Exception as e:
        return f"❌ Error opening Discord: {str(e)}"


@function_tool()
async def discord_mute() -> str:
    """Toggle mute in Discord (Ctrl+Shift+M)"""
    try:
        await _focus_discord()
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "shift", "m")
        return "🔇 Mute toggled"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_deafen() -> str:
    """Toggle deafen in Discord (Ctrl+Shift+D)"""
    try:
        await _focus_discord()
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "shift", "d")
        return "🔇 Deafen toggled"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_push_to_talk() -> str:
    """Toggle push-to-talk in Discord"""
    try:
        await _focus_discord()
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "shift", "p")
        return "🎤 Push-to-talk toggled"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def discord_toggle_screen_share() -> str:
    """Toggle screen share in Discord"""
    try:
        await _focus_discord()
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "shift", "s")
        return "📺 Screen share toggled"
    except Exception as e:
        return f"❌ Error: {str(e)}"
