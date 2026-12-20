
import asyncio
import re
from livekit.agents import function_tool

try:
    from safety_gate import get_mode, is_aborted, safety_gate
except Exception:
    import contextlib

    class _NullSafety:
        def internal_action(self):
            return contextlib.nullcontext()

    safety_gate = _NullSafety()

    def get_mode():
        return "background"

    def is_aborted():
        return False

try:
    from win32_input import parse_combo, win32_input
except Exception:
    parse_combo = None
    win32_input = None


def parse_press_command(command: str) -> tuple[list[str], int]:
    """Parse key command & repeat count without eating digits inside F5/ctrl+1."""
    text = (command or "").strip().lower()
    text = re.sub(r"^press\s+", "", text).strip()
    repeat = 1
    m = re.search(r"(?:\s+x(\d{1,3})|\s+(\d{1,3})\s+times?)$", text)
    if m:
        repeat = max(1, min(50, int(m.group(1) or m.group(2))))
        text = text[: m.start()].strip()
    if parse_combo is not None:
        parsed = parse_combo(text)
        if parsed:
            return parsed, repeat
    key_map = {
        "control": "ctrl",
        "ctl": "ctrl",
        "escape": "esc",
        "return": "enter",
        "windows": "win",
        "command": "win",
        "option": "alt",
        "spacebar": "space",
        "bksp": "backspace",
        "del": "delete",
    }
    raw_keys = text.split("+") if "+" in text else text.split()
    keys = [key_map.get(k.strip(), k.strip()) for k in raw_keys if k.strip()]
    return keys, repeat


@function_tool()
async def press_key(command: str) -> str:
    """
    Advanced keyboard controller (tagged Win32 SendInput with fallback).

    Examples:
    - press ctrl+a
    - press control alt delete
    - press enter 5 times
    - press f5
    - press shift tab
    """
    try:
        mode = get_mode()
        keys, repeat = parse_press_command(command)
        if not keys:
            return "Error: no valid key specified."
        if mode == "dry-run":
            return f"Dry-run: would press {' + '.join(keys)} x{repeat}."
        if mode == "guide":
            return f"Guide mode: would press {' + '.join(keys)} x{repeat}, never acts."
        if is_aborted():
            return "Stopped (abort active)."

        with safety_gate.internal_action():
            if win32_input is not None:
                try:
                    await asyncio.to_thread(
                        win32_input.press_combo,
                        keys,
                        repeat=repeat,
                        abort_check=is_aborted,
                    )
                    return f"Executed key command: {' + '.join(keys)} x{repeat}"
                except RuntimeError:
                    pass
            import pyautogui

            if len(keys) > 1:
                for _ in range(repeat):
                    if is_aborted():
                        return "Stopped (abort active)."
                    await asyncio.to_thread(pyautogui.hotkey, *keys)
            else:
                for _ in range(repeat):
                    if is_aborted():
                        return "Stopped (abort active)."
                    await asyncio.to_thread(pyautogui.press, keys[0])

        return f"Executed key command: {' + '.join(keys)} x{repeat}"

    except Exception as e:
        return f"Key press failed: {str(e)}"


@function_tool()
async def use_smart_clipboard(prompt: str, action: str, item_index: int = None) -> str:
    """
    Manages the Windows clipboard history.

    Args:
        prompt: The user's request, e.g., "open smart clipboard" or "paste the 4th item".
        action: The specific command, like "open_history" or "paste_item".
        item_index: The position of the clipboard item to paste (starting from 1).
                    This is optional and used only with "paste_item" action.

    Returns:
        A message confirming the action.
    """
    try:
        mode = get_mode()
        if mode == "dry-run":
            return f"Dry-run: would run smart clipboard action={action}."
        if mode == "guide":
            return f"Guide mode: would run smart clipboard action={action}, never acts."
        if is_aborted():
            return "Stopped (abort active)."

        if action == "open_history":
            with safety_gate.internal_action():
                if win32_input is not None:
                    await asyncio.to_thread(win32_input.press_combo, ["win", "v"])
                else:
                    import pyautogui

                    await asyncio.to_thread(pyautogui.hotkey, "win", "v")
            return "Clipboard history opened."

        elif action == "paste_item" and item_index is not None:
            if item_index < 1:
                return "Error: Item index must be 1 or greater."

            with safety_gate.internal_action():
                if win32_input is not None:
                    await asyncio.to_thread(win32_input.press_combo, ["win", "v"])
                    await asyncio.sleep(0.45)
                    for _ in range(item_index - 1):
                        if is_aborted():
                            return "Stopped (abort active)."
                        await asyncio.to_thread(win32_input.press_combo, ["down"])
                    await asyncio.to_thread(win32_input.press_combo, ["enter"])
                else:
                    import pyautogui

                    await asyncio.to_thread(pyautogui.hotkey, "win", "v")
                    await asyncio.sleep(0.45)
                    for _ in range(item_index - 1):
                        await asyncio.to_thread(pyautogui.press, "down")
                    await asyncio.to_thread(pyautogui.press, "enter")

            return f"Pasted item at index {item_index} from clipboard history."

        else:
            return "Invalid action or missing/invalid item index."
    except Exception as e:
        return f"Smart clipboard operation failed: {str(e)}"