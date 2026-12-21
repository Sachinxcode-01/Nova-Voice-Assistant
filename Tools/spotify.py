import asyncio

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

import pygetwindow as gw
from livekit.agents import function_tool

from Tools.bytune import _activate_window_sync

# ==================== SPOTIFY CONTROL ====================


async def _find_spotify_window():
    def _scan():
        return [w for w in gw.getAllWindows() if "spotify" in (w.title or "").lower()]

    wins = await asyncio.to_thread(_scan)
    return wins[0] if wins else None


async def _focus_spotify():
    win = await _find_spotify_window()
    if win is not None:
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.25)
    return win


async def _paste_query(text: str) -> None:
    if text.isascii():
        await asyncio.to_thread(pyautogui.write, text, interval=0.04)
        return
    try:
        import pyperclip

        await asyncio.to_thread(pyperclip.copy, text)
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "v")
    except Exception:
        await asyncio.to_thread(pyautogui.write, text, interval=0.04)


@function_tool()
async def open_spotify() -> str:
    """Open Spotify application"""
    try:
        win = await _focus_spotify()
        if win is not None:
            return "✅ Spotify already open, brought to foreground."

        print("🚀 Opening app: spotify")
        original_pos = await asyncio.to_thread(pyautogui.position)
        await asyncio.to_thread(pyautogui.press, "win")
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.typewrite, "spotify", interval=0.06)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.to_thread(pyautogui.moveTo, original_pos.x, original_pos.y, duration=0.1)

        for _ in range(10):
            await asyncio.sleep(0.5)
            if await _find_spotify_window() is not None:
                return "✅ Spotify opened successfully."
        return "⚠️ Launch triggered for Spotify, but its window did not appear yet."
    except Exception as e:
        return f"❌ Error opening Spotify: {str(e)}"


@function_tool()
async def spotify_play() -> str:
    """Play or resume Spotify music"""
    try:
        win = await _focus_spotify()
        if win is None:
            result = await open_spotify()
            if "✅" not in result:
                return result
            await asyncio.sleep(1.5)
            await _focus_spotify()
        await asyncio.to_thread(pyautogui.press, "space")
        return "▶️ Playing Spotify"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_pause() -> str:
    """Pause Spotify music"""
    try:
        win = await _focus_spotify()
        if win is None:
            await asyncio.to_thread(pyautogui.press, "playpause")
            return "⏸️ Sent media pause key (Spotify window not found)"
        await asyncio.to_thread(pyautogui.press, "space")
        return "⏸️ Spotify paused"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_next() -> str:
    """Next track in Spotify"""
    try:
        win = await _focus_spotify()
        if win is None:
            await asyncio.to_thread(pyautogui.press, "nexttrack")
            return "⏭️ Next track (sent media key)"
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "right")
        return "⏭️ Next track"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_previous() -> str:
    """Previous track in Spotify"""
    try:
        win = await _focus_spotify()
        if win is None:
            await asyncio.to_thread(pyautogui.press, "prevtrack")
            return "⏮️ Previous track (sent media key)"
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "left")
        return "⏮️ Previous track"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_play_song(song_name: str) -> str:
    """Search and play a specific song on Spotify"""
    try:
        win = await _focus_spotify()
        if win is None:
            result = await open_spotify()
            if "✅" not in result:
                return result
            await asyncio.sleep(1.5)
            win = await _focus_spotify()
        if win is None:
            return "❌ Could not open Spotify"

        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "l")
        await asyncio.sleep(0.4)
        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "a")
        await asyncio.to_thread(pyautogui.press, "backspace")
        await _paste_query(song_name)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.sleep(1.2)
        await asyncio.to_thread(pyautogui.press, "space")
        return f"🎵 Playing on Spotify: {song_name}"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_play_liked() -> str:
    """Play Liked Songs playlist on Spotify"""
    try:
        win = await _focus_spotify()
        if win is None:
            result = await open_spotify()
            if "✅" not in result:
                return result
            await asyncio.sleep(1.5)
            win = await _focus_spotify()
        if win is None:
            return "❌ Spotify not open"

        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "l")
        await asyncio.sleep(0.4)
        await asyncio.to_thread(pyautogui.write, "Liked Songs")
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.sleep(1.2)
        await asyncio.to_thread(pyautogui.press, "space")
        return "❤️ Playing Liked Songs on Spotify"
    except Exception as e:
        return f"❌ Error: {str(e)}"


@function_tool()
async def spotify_search_play_quick(song_name: str) -> str:
    """Search song on Spotify using Ctrl+K and play first result"""
    try:
        win = await _focus_spotify()
        if win is None:
            result = await open_spotify()
            if "✅" not in result:
                return result
            await asyncio.sleep(1.5)
            win = await _focus_spotify()
        if win is None:
            return "❌ Spotify window not found"

        await asyncio.to_thread(pyautogui.hotkey, "ctrl", "k")
        await asyncio.sleep(0.4)
        await _paste_query(song_name)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        return f"🔥 Playing (quick search) on Spotify: {song_name}"
    except Exception as e:
        return f"❌ Error: {str(e)}"
