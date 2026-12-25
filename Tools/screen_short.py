import os
from datetime import datetime
from pathlib import Path
import pyautogui
from livekit.agents import function_tool


def _screenshots_folder() -> Path:
    """Resolve screenshots folder: OneDrive Pictures if present, else ~/Pictures."""
    home = Path.home()
    onedrive_pic = home / "OneDrive" / "Pictures"
    base = onedrive_pic if onedrive_pic.exists() else home / "Pictures"
    folder = base / "nova_screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@function_tool()
async def screen_short() -> str:
    """
    Takes a screenshot of the entire screen and saves it in the Pictures/nova_screenshots folder.

    Returns:
        str: Confirmation message with saved screenshot path.
    """
    try:
        pictures_folder = _screenshots_folder()
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filepath = pictures_folder / f"Screenshot_{timestamp}.png"

        screenshot = pyautogui.screenshot()
        screenshot.save(str(filepath))

        return f"📸 Screenshot le liya gaya hai! Save hua: {filepath}"

    except Exception as e:
        return f"❌ Screenshot lene mein error: {str(e)}"