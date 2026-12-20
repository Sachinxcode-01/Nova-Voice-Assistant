"""Instant command router: zero-LLM regex parser for common commands.

Matches a small English grammar and returns atomic command lines for
``windows_ui.py``, or ``None`` when the request should go to the planner.

    scroll up|down [N]         -> scroll X Y 0 DY
    page up|down               -> scroll X Y 0 DY
    again | a little more      -> repeat the last scroll within 15 s
    next tab | previous tab    -> press ctrl+tab | ctrl+shift+tab
    new tab | close tab        -> press ctrl+t | ctrl+w
    zoom in | zoom out         -> press ctrl+= | ctrl+-
    switch window              -> press alt+tab
    click | double click | right click -> click at the pointer
    type <text>                -> type "<text>"
    open <app or domain>       -> open "<name>" or open "https://domain"
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Optional

NOTCH_PX = 120
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
PAGE_FRACTION = 0.85
MAX_TEXT_CHARS = 2000
MAX_OPEN_CHARS = 60
MAX_OPEN_WORDS = 4

_POLITE = re.compile(
    r"^(?:please\s+|hey\s+nova[,\s]+|nova[,\s]+|can you\s+|could you\s+)+", re.I
)
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.I)
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|"
    r"until|so|that|which|if)\b|[,;:!?]",
    re.I,
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)

_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?"
    r"|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    re.I,
)
_PAGE = re.compile(
    r"^(?:(scroll|go|move)\s+(up|down)\s+(?:a\s+|one\s+|1\s+)?(?:full\s+|whole\s+)?page"
    r"|page\s+(up|down))$",
    re.I,
)
_REPEAT = re.compile(
    r"^(?:again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|"
    r"scroll\s+more|more|(?:a\s+)?(?:little|tiny|bit)(?:\s+bit)?\s+more)$",
    re.I,
)
_SHORTCUTS = (
    (re.compile(r"^next\s+tab$", re.I), "press ctrl+tab"),
    (re.compile(r"^(?:previous|prev)\s+tab$", re.I), "press ctrl+shift+tab"),
    (re.compile(r"^new\s+tab$", re.I), "press ctrl+t"),
    (re.compile(r"^close\s+tab$", re.I), "press ctrl+w"),
    (re.compile(r"^zoom\s+in$", re.I), "press ctrl+="),
    (re.compile(r"^zoom\s+out$", re.I), "press ctrl+-"),
    (re.compile(r"^switch\s+window$", re.I), "press alt+tab"),
)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click$", re.I)
_DOMAIN = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?::\d{1,5})?"
    r"(?:/\S*)?$",
    re.I,
)
_URL = re.compile(r"^(https?://|mailto:)\S+$", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")


@dataclass(frozen=True)
class Intent:
    kind: str  # scroll | press | click | type | open | repeat
    text: str = ""
    keys: tuple[str, ...] = ()
    button: str = "left"
    count: int = 1
    dy: int = 0
    scale: float = 1.0


def _quoted(text: str) -> Optional[str]:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    if len(s) >= 2 and s[0] == "\u201c" and s[-1] == "\u201d":
        return s[1:-1]
    return None


def _default_pointer() -> tuple[int, int]:
    try:
        import pyautogui

        x, y = pyautogui.position()
        return int(x), int(y)
    except Exception:
        return 0, 0


def _default_screen_size() -> tuple[int, int]:
    try:
        import pyautogui

        w, h = pyautogui.size()
        return int(w), int(h)
    except Exception:
        return 1920, 1080


class InstantRouter:
    """Parse a spoken or typed request into instant atomic commands."""

    def __init__(
        self,
        *,
        screen_width: int = 1280,
        screen_size_provider: Callable[[], tuple[int, int]] = _default_screen_size,
        pointer_provider: Callable[[], tuple[int, int]] = _default_pointer,
        clock: Callable[[], float] = time.monotonic,
        repeat_window_s: float = 15.0,
    ):
        self.screen_width = screen_width
        self._screen_size_provider = screen_size_provider
        self._pointer_provider = pointer_provider
        self._clock = clock
        self.repeat_window_s = repeat_window_s
        self._last_scroll: Optional[tuple[float, int, int]] = None

    # ------------------------------------------------------------------
    def _grid(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """Return ((grid_w, grid_h), (screen_w, screen_h))."""
        try:
            sw, sh = self._screen_size_provider()
        except Exception:
            sw, sh = 1920, 1080
        if sw <= 0 or sh <= 0:
            sw, sh = 1920, 1080
        gw = self.screen_width
        gh = max(1, int(round(sh * gw / sw)))
        return (gw, gh), (sw, sh)

    def _pointer_in_grid(self) -> tuple[int, int]:
        (gw, gh), (sw, sh) = self._grid()
        try:
            px, py = self._pointer_provider()
        except Exception:
            px, py = sw // 2, sh // 2
        gx = max(0, min(gw - 1, int(round(px * gw / sw))))
        gy = max(0, min(gh - 1, int(round(py * gh / sh))))
        return gx, gy

    # ------------------------------------------------------------------
    def match(self, text: str) -> Optional[Intent]:
        if not isinstance(text, str):
            return None
        raw = text.strip()
        if not raw or "\n" in raw or len(raw) > MAX_TEXT_CHARS + 32:
            return None
        request = _POLITE.sub("", raw)
        request = _PLEASE_SUFFIX.sub("", request).rstrip().removesuffix(",")
        s = request.replace("\u2019", "'").rstrip(" .!").strip()
        if not s:
            return None
        low = s.lower()

        # "open ..." is checked before stripping punctuation from a domain.
        if low.startswith("open "):
            return self._match_open(request)

        if low.startswith("type "):
            return self._match_type(s)

        m = _SCROLL.match(low)
        if m:
            # Windows wheel sign convention: negative = down, positive = up.
            sign = -1 if m.group(1) == "down" else 1
            notches = DEFAULT_NOTCHES
            if m.group(2):
                notches = int(m.group(2))
                if not 1 <= notches <= MAX_NOTCHES:
                    return None
            elif m.group(3):
                word = m.group(3)
                notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
            return Intent("scroll", dy=sign * notches * NOTCH_PX)

        m = _PAGE.match(low)
        if m:
            direction = (m.group(2) or m.group(3) or "").lower()
            sign = -1 if direction == "down" else 1
            (_, gh), _ = self._grid()
            return Intent("scroll", dy=sign * int(gh * PAGE_FRACTION))

        for pattern, line in _SHORTCUTS:
            if pattern.match(low):
                chord = line[len("press ") :]
                return Intent("press", keys=tuple(chord.split("+")))

        m = _CLICK.match(low)
        if m:
            modifier = m.group(1)
            if modifier == "double":
                return Intent("click", count=2)
            if modifier == "right":
                return Intent("click", button="right")
            return Intent("click")

        if _REPEAT.match(low):
            if self._last_scroll is None:
                return Intent("repeat", scale=0.5 if "little" in low or "bit" in low else 1.0)
            last_at, dx, dy = self._last_scroll
            if 0 <= self._clock() - last_at <= self.repeat_window_s and (dx or dy):
                scale = 0.5 if ("little" in low or "bit" in low) else 1.0
                return Intent("repeat", dy=dy, scale=scale)
            return None
        return None

    def _match_type(self, s: str) -> Optional[Intent]:
        rest = s[5:].strip()
        if not rest:
            return None
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body):
                return None
        if not body or len(body) > MAX_TEXT_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    def _match_open(self, request: str) -> Optional[Intent]:
        rest = request[5:].strip()
        if not rest:
            return None
        quoted = _quoted(rest)
        candidate = quoted if quoted is not None else rest
        if quoted is not None or not any(c.isspace() for c in candidate):
            if _URL.match(candidate):
                return Intent("open", text=candidate)
            if _DOMAIN.match(candidate):
                return Intent("open", text="https://" + candidate)
            # A dictated sentence may end in a full stop: "open github.com."
            if candidate.endswith(".") and _DOMAIN.match(candidate[:-1]):
                return Intent("open", text="https://" + candidate[:-1])
        if quoted is not None:
            name = candidate.strip()
        else:
            name = re.sub(r"^(the|my)\s+", "", candidate, flags=re.I).strip()
            name = re.sub(r"\s(app|application|folder)$", "", name, flags=re.I).strip()
        if (
            not name
            or len(name) > MAX_OPEN_CHARS
            or len(name.split()) > MAX_OPEN_WORDS
            or not _OPEN_NAME.match(name)
            or _ARTICLE.match(name)
            or _TASKY.search(name)
            or name.lower() in {"tab", "window", "it", "this", "that", "up", "new tab", "a new tab"}
        ):
            return None
        return Intent("open", text=name)

    # ------------------------------------------------------------------
    def plan(self, intent: Intent) -> list[str]:
        (gw, gh), _ = self._grid()
        gx, gy = self._pointer_in_grid()
        if intent.kind == "press":
            return ["press " + "+".join(intent.keys)]
        if intent.kind == "type":
            return ['type "' + intent.text.replace('"', '\\"') + '"']
        if intent.kind == "open":
            text = intent.text
            if _URL.match(text):
                return ['open "' + text.replace('"', '\\"') + '"']
            if text.startswith("https://"):
                return ['open "' + text + '"']
            return ['open "' + text.replace('"', '\\"') + '"']
        if intent.kind == "click":
            if intent.count == 2:
                return [f"double {gx} {gy}"]
            return [f"click {gx} {gy}" + (" right" if intent.button == "right" else "")]
        if intent.kind == "scroll":
            dy = intent.dy
            line = f"scroll {gx} {gy} 0 {dy}"
            return [line]
        if intent.kind == "repeat":
            dy = int(round(intent.dy * intent.scale)) if intent.dy else 0
            if dy:
                min_step = 40 if dy > 0 else -40
                if abs(dy) < abs(min_step):
                    dy = min_step
            return [f"scroll {gx} {gy} 0 {dy}"]
        return []

    def parse(self, text: str) -> Optional[list[str]]:
        """Return atomic command lines, or None when the planner should handle it."""
        intent = self.match(text)
        if intent is None:
            return None
        lines = self.plan(intent)
        if not lines:
            return None
        if intent.kind == "scroll":
            self._last_scroll = (self._clock(), 0, intent.dy)
        elif intent.kind == "repeat" and self._last_scroll is not None:
            _, dx, dy = self._last_scroll
            scaled = int(round(dy * intent.scale))
            self._last_scroll = (self._clock(), dx, scaled)
        return lines
