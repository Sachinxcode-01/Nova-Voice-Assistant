import pyautogui
import time
import subprocess
import os
from livekit.agents import function_tool
import pygetwindow as gw

# ==================== VLC MEDIA PLAYER CONTROL ====================

@function_tool()
async def open_vlc() -> str:
    """Open VLC media player"""
    try:
        # Check if already running (loose match)
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(1)
            return "✅ VLC already open, brought to foreground."

        # Try Windows Start Menu search
        print("🚀 Opening app: vlc")
        original_pos = pyautogui.position()

        pyautogui.press('win')
        time.sleep(1)
        pyautogui.typewrite("vlc", interval=0.1)
        time.sleep(1)
        pyautogui.press('enter')

        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)
        time.sleep(3)
        return "✅ VLC opened successfully."

    except Exception as e:
        return f"❌ Error opening VLC: {str(e)}"


@function_tool()
async def vlc_play() -> str:
    """Play or resume VLC video/audio"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if not vlc_windows:
            result = await open_vlc()
            if "✅" not in result:
                return result
            time.sleep(3)
        else:
            vlc_windows[0].activate()
            time.sleep(0.5)

        pyautogui.press('space')
        return "▶️ Playing VLC"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_pause() -> str:
    """Pause VLC video/audio"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(0.5)

        time.sleep(0.5)
        pyautogui.press('space')
        return "⏸️ VLC paused"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_next() -> str:
    """Next track in VLC"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if not vlc_windows:
            pyautogui.hotkey('n')
            return "⏭️ Next track (sent keyboard shortcut)"

        vlc_windows[0].activate()
        time.sleep(0.5)
        pyautogui.hotkey('n')
        return "⏭️ Next track"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_previous() -> str:
    """Previous track in VLC"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if not vlc_windows:
            pyautogui.hotkey('p')
            return "⏮️ Previous track (sent keyboard shortcut)"

        vlc_windows[0].activate()
        time.sleep(0.5)
        pyautogui.hotkey('p')
        return "⏮️ Previous track"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_volume_up() -> str:
    """Increase VLC volume"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'up')
        return "🔊 Volume up"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_volume_down() -> str:
    """Decrease VLC volume"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(0.5)

        pyautogui.hotkey('ctrl', 'down')
        return "🔉 Volume down"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_fullscreen() -> str:
    """Toggle VLC fullscreen"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(0.5)

        pyautogui.press('f')
        return "📺 Fullscreen toggled"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def vlc_stop() -> str:
    """Stop VLC playback"""
    try:
        vlc_windows = [w for w in gw.getAllWindows() if 'vlc' in w.title.lower()]
        if vlc_windows:
            vlc_windows[0].activate()
            time.sleep(0.5)

        pyautogui.press('s')
        return "⏹️ VLC stopped"

    except Exception as e:
        return f"❌ Error: {str(e)}"
