import asyncio
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Literal, Optional

import pyautogui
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
    from win32_input import win32_input
except Exception:
    win32_input = None


class ScrollDirection(Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


@dataclass
class ScreenDimensions:
    width: int
    height: int


class ScrollControllerError(Exception):
    """Custom exception for scroll operations"""
    pass


class ScrollController:
    """Advanced Scroll Controller using tagged Win32 wheel events."""

    def __init__(self):
        self.logger = self._setup_logger()
        self.animation_duration = 0.08

    def _setup_logger(self) -> logging.Logger:
        logger = logging.getLogger("ScrollController")
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        return logger

    async def _calculate_scroll_delta(
        self,
        direction: Literal["up", "down", "left", "right"],
        amount: int,
    ) -> tuple[int, int]:
        """Return (dx, dy) wheel notches without silently truncating small amounts to 0."""
        notches = max(1, min(50, int(amount)))
        if direction == ScrollDirection.UP.value:
            return 0, notches
        if direction == ScrollDirection.DOWN.value:
            return 0, -notches
        if direction == ScrollDirection.RIGHT.value:
            return notches, 0
        if direction == ScrollDirection.LEFT.value:
            return -notches, 0
        raise ScrollControllerError(f"Invalid scroll direction: {direction}")

    async def scroll_content(
        self,
        direction: Optional[Literal["up", "down", "left", "right"]] = None,
        amount: Optional[int] = 3,
        x: Optional[int] = None,
        y: Optional[int] = None,
    ) -> str:
        """
        Scroll vertically or horizontally at the current cursor (or given x, y).

        Args:
            direction: "up", "down", "left", or "right" (default: "down")
            amount: Number of wheel notches (1-50, default: 3)
            x: Optional screen X coordinate to scroll over
            y: Optional screen Y coordinate to scroll over
        """
        direction = (direction or ScrollDirection.UP.value).strip().lower()
        amount = 3 if amount is None else int(amount)

        self.logger.info("Scroll requested: direction=%s, amount=%s", direction, amount)

        if direction not in {d.value for d in ScrollDirection}:
            return f"Invalid scroll direction: {direction}"
        if amount <= 0:
            return "Scroll amount must be positive"

        mode = get_mode()
        if mode == "dry-run":
            return f"Dry-run: would scroll {direction} by {amount}."
        if mode == "guide":
            return f"Guide mode: would scroll {direction} by {amount}, never acts."
        if is_aborted():
            return "Stopped (abort active)."

        try:
            dx, dy = await self._calculate_scroll_delta(direction, amount)
            with safety_gate.internal_action():
                if win32_input is not None:
                    try:
                        await asyncio.to_thread(win32_input.scroll, dx=dx, dy=dy, x=x, y=y)
                        return f"Scrolled {direction} by {amount} notches."
                    except RuntimeError:
                        pass
                if x is not None and y is not None:
                    await asyncio.to_thread(pyautogui.moveTo, x, y, duration=self.animation_duration)
                if dy:
                    await asyncio.to_thread(pyautogui.scroll, dy * 120)
                if dx:
                    await asyncio.to_thread(pyautogui.hscroll, dx * 120)
            return f"Scrolled {direction} by {amount} notches."
        except Exception as e:
            self.logger.error("Scroll operation failed: %s", e)
            return f"Scroll failed: {str(e)}"

    async def scroll_up(self, amount: int = 3) -> str:
        return await self.scroll_content("up", amount)

    async def scroll_down(self, amount: int = 3) -> str:
        return await self.scroll_content("down", amount)


scroll_controller = ScrollController()


@function_tool()
async def scroll_content(
    direction: Optional[Literal["up", "down", "left", "right"]] = None,
    amount: Optional[int] = 3,
    x: Optional[int] = None,
    y: Optional[int] = None,
) -> str:
    """Scroll up, down, left, or right at the current cursor or given (x, y) coordinates."""
    return await scroll_controller.scroll_content(direction, amount, x=x, y=y)