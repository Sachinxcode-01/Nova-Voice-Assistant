import pyautogui
import time
import subprocess
import os
from livekit.agents import function_tool
import pygetwindow as gw

# ==================== BYTUNE CONTROL ====================

BYTUNE_SETUP_PATH = r"C:\Users\kalin\Downloads\ByTune-Setup.exe"


@function_tool()
async def open_bytune() -> str:
    """Open ByTune application"""
    try:
        # Method 1: Check if already running (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]
        if bytune_windows:
            bytune_windows[0].activate()
            time.sleep(1)
            return "✅ ByTune already open, brought to foreground."

        # Method 2: Try to launch the setup exe directly
        if os.path.exists(BYTUNE_SETUP_PATH):
            try:
                subprocess.Popen([BYTUNE_SETUP_PATH], shell=True)
                time.sleep(5)  # Wait for ByTune to install/open
                # Check if it opened
                bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]
                if bytune_windows:
                    return "✅ ByTune opened from setup file."
            except Exception:
                pass

        # Method 3: Use Windows Start Menu search
        print("🚀 Opening app: bytune")
        original_pos = pyautogui.position()

        # Step 1: Press Win key to open start menu
        pyautogui.press('win')
        time.sleep(1)

        # Step 2: Type app name
        pyautogui.typewrite("bytune", interval=0.1)
        time.sleep(1)

        # Step 3: Press Enter to open the app
        pyautogui.press('enter')

        # Return to original position
        pyautogui.moveTo(original_pos.x, original_pos.y, duration=0.1)

        time.sleep(3)  # Wait for ByTune to open
        return "✅ ByTune opened successfully."

    except Exception as e:
        return f"❌ Error opening ByTune: {str(e)}"


@function_tool()
async def bytune_play() -> str:
    """Play or resume ByTune music"""
    try:
        # Check if ByTune is open (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            # Open ByTune first
            result = await open_bytune()
            if "✅" not in result:
                return result
            time.sleep(3)
        else:
            # Activate ByTune window if found
            bytune_windows[0].activate()
            time.sleep(0.5)

        # Press space to play/pause
        pyautogui.press('space')
        return "▶️ Playing ByTune"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_pause() -> str:
    """Pause ByTune music"""
    try:
        # Activate and pause
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]
        if bytune_windows:
            bytune_windows[0].activate()
            time.sleep(0.5)

        time.sleep(0.5)
        pyautogui.press('space')
        return "⏸️ ByTune paused"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_next() -> str:
    """Next track in ByTune"""
    try:
        # Check if ByTune is open (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            # Don't open automatically for next/previous
            # Just try the keyboard shortcut (might work if ByTune is in background)
            pyautogui.hotkey('ctrl', 'right')
            return "⏭️ Next track (sent keyboard shortcut)"

        # Activate and send next command
        bytune_windows[0].activate()
        time.sleep(0.5)
        pyautogui.hotkey('ctrl', 'right')
        return "⏭️ Next track"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_previous() -> str:
    """Previous track in ByTune"""
    try:
        # Check if ByTune is open (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            # Don't open automatically for next/previous
            # Just try the keyboard shortcut
            pyautogui.hotkey('ctrl', 'left')
            return "⏮️ Previous track (sent keyboard shortcut)"

        # Activate and send previous command
        bytune_windows[0].activate()
        time.sleep(0.5)
        pyautogui.hotkey('ctrl', 'left')
        return "⏮️ Previous track"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_play_song(song_name: str) -> str:
    """Search and play a specific song on ByTune"""
    try:
        # Check if ByTune is open (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            # Open ByTune first
            result = await open_bytune()
            if "✅" not in result:
                return result
            time.sleep(3)

            # Get window again after opening
            bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if bytune_windows:
            bytune_windows[0].activate()
            time.sleep(1)

            # Search for song (Ctrl + L)
            pyautogui.hotkey('ctrl', 'l')
            time.sleep(0.5)

            # Clear and type song name
            pyautogui.hotkey('ctrl', 'a')
            pyautogui.press('delete')
            pyautogui.write(song_name, interval=0.05)
            time.sleep(1)

            # Select first result
            pyautogui.press('enter')
            time.sleep(2)

            # Play the song
            pyautogui.press('space')

            return f"🎵 Playing: {song_name}"

        return "❌ Could not open ByTune"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_play_liked() -> str:
    """Play Liked Songs playlist on ByTune"""
    try:
        # Check if ByTune is open (loose match)
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            # Open ByTune first
            result = await open_bytune()
            if "✅" not in result:
                return result
            time.sleep(3)

            # Get window again after opening
            bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if bytune_windows:
            bytune_windows[0].activate()
            time.sleep(1)

            # Search for Liked Songs
            pyautogui.hotkey('ctrl', 'l')
            time.sleep(0.5)
            pyautogui.write("Liked Songs")
            time.sleep(1)
            pyautogui.press('enter')
            time.sleep(2)
            pyautogui.press('space')

            return "❤️ Playing Liked Songs"

        return "❌ ByTune not open"

    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def bytune_search_play_quick(song_name: str) -> str:
    """Search song on ByTune using Ctrl+K and play first result"""
    try:
        # Check if ByTune is open
        bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if not bytune_windows:
            result = await open_bytune()
            if "✅" not in result:
                return result
            time.sleep(3)

            bytune_windows = [w for w in gw.getAllWindows() if 'bytune' in w.title.lower()]

        if bytune_windows:
            bytune_windows[0].activate()
            time.sleep(1)

            # Open search (Ctrl + K)
            pyautogui.hotkey('ctrl', 'k')
            time.sleep(0.5)

            # Type song name
            pyautogui.write(song_name, interval=0.05)
            time.sleep(1)

            # Play first result
            pyautogui.press('enter')

            return f"🔥 Playing (quick search): {song_name}"

        return "❌ ByTune window not found"

    except Exception as e:
        return f"❌ Error: {str(e)}"
