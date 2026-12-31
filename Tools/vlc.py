import asyncio

try:
    from win32_input import safe_pyautogui as pyautogui
except Exception:
    import pyautogui

import pygetwindow as gw
from livekit.agents import function_tool

from Tools.bytune import _activate_window_sync

# ==================== VLC MEDIA PLAYER CONTROL ====================


async def _find_vlc_window():
    def _scan():
        return [w for w in gw.getAllWindows() if "vlc" in (w.title or "").lower()]

    wins = await asyncio.to_thread(_scan)
    return wins[0] if wins else None


async def _focus_vlc():
    win = await _find_vlc_window()
    if win is not None:
        await asyncio.to_thread(_activate_window_sync, win)
        await asyncio.sleep(0.25)
    return win


@function_tool()
async def open_vlc() -> str:
    """Open VLC media player"""
    try:
        win = await _focus_vlc()
        if win is not None:
            return "✅ VLC already open, brought to foreground."

        print("🚀 Opening app: vlc")
        original_pos = await asyncio.to_thread(pyautogui.position)
        await asyncio.to_thread(pyautogui.press, "win")
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.typewrite, "vlc", interval=0.06)
        await asyncio.sleep(0.8)
        await asyncio.to_thread(pyautogui.press, "enter")
        await asyncio.to_thread(pyautogui.moveTo, original_pos.x, original_pos.y, duration=0.1)

        for _ in range(10):
            await asyncio.sleep(0.5)
            if await _find_vlc_window() is not None:
                return "✅ VLC opened successfully."
        return "⚠️ Launch triggered for VLC, but its window did not appear yet."
    except Exception as e:
        return f"❌ Error opening VLC: {e!s}"


@function_tool()
async def vlc_play(query: str = "") -> str:
    """Play/resume VLC, or search Downloads by keyword (preferring media) and open the best match."""
    try:
        needle = (query or "").strip()
        if needle:
            from Tools.file_searching import _open_path, _search_downloads_fallback

            hits = await asyncio.to_thread(
                _search_downloads_fallback, needle, "file", "any", 3
            )
            if not hits:
                return f"❌ No matching file found in Downloads for '{needle}'."
            score, best_path = hits[0]
            await asyncio.to_thread(_open_path, best_path)
            return f"▶️ Playing best Downloads match: {best_path.name} ({round(score * 100)}%)"

        win = await _focus_vlc()
        if win is None:
            result = await open_vlc()
            if "✅" not in result:
                return result
            await asyncio.sleep(1.0)
            await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "space")
        return "▶️ Playing VLC"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_pause() -> str:
    """Pause VLC video/audio"""
    try:
        await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "space")
        return "⏸️ VLC paused"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_next() -> str:
    """Next track in VLC"""
    try:
        win = await _focus_vlc()
        if win is None:
            await asyncio.to_thread(pyautogui.press, "nexttrack")
            return "⏭️ Next track (sent media key)"
        await asyncio.to_thread(pyautogui.press, "n")
        return "⏭️ Next track"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_previous() -> str:
    """Previous track in VLC"""
    try:
        win = await _focus_vlc()
        if win is None:
            await asyncio.to_thread(pyautogui.press, "prevtrack")
            return "⏮️ Previous track (sent media key)"
        await asyncio.to_thread(pyautogui.press, "p")
        return "⏮️ Previous track"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_volume_up() -> str:
    """Increase VLC volume"""
    try:
        await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "+")
        return "🔊 Volume up"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_volume_down() -> str:
    """Decrease VLC volume"""
    try:
        await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "-")
        return "🔉 Volume down"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_fullscreen() -> str:
    """Toggle VLC fullscreen"""
    try:
        await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "f")
        return "📺 Fullscreen toggled"
    except Exception as e:
        return f"❌ Error: {e!s}"


@function_tool()
async def vlc_stop() -> str:
    """Stop VLC playback"""
    try:
        await _focus_vlc()
        await asyncio.to_thread(pyautogui.press, "s")
        return "⏹️ VLC stopped"
    except Exception as e:
        return f"❌ Error: {e!s}"
