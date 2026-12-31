"""Nova zero-LLM instant command router (~20 ms).

Matches a small grammar and calls the existing tools directly, without
waiting for the voice LLM:

    scroll down/up [N]        -> Tools.scroll_content.scroll_content()
    again / more              -> repeat the last scroll within 15 s
    a little more             -> half of the last scroll within 15 s
    next tab / previous tab   -> Tools.press_key.press_key()
    new tab / close tab
    zoom in / zoom out
    switch window
    open <app or domain>      -> Tools.open_app.open_app() / browser URL
    turn on developer mode    -> Tools.developer_mode.turn_on_developer_mode()
    start/stop continuity     -> Tools.continuity_bridge
    check phone inbox / send screenshot to phone / open phone link
    switch to dry-run/background/drive/guide mode -> safety_gate.set_mode()
"""

from __future__ import annotations

import re
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

REPEAT_WINDOW_S = 15.0
DEFAULT_SCROLL_AMOUNT = 3
MAX_SCROLL_AMOUNT = 30
MAX_OPEN_CHARS = 60
MAX_OPEN_WORDS = 4

_POLITE = re.compile(
    r"^(?:please\s+|hey\s+nova[,\s]+|nova[,\s]+|can\s+you\s+|could\s+you\s+)+", re.I
)
_SCROLL = re.compile(
    r"^scroll\s+(up|down|left|right)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|lines))?)?$",
    re.I,
)
_PAGE = re.compile(
    r"^(?:(?:scroll|go|move)\s+(up|down)\s+(?:a\s+|one\s+|1\s+)?(?:full\s+|whole\s+)?page|page\s+(up|down))$",
    re.I,
)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click$", re.I)
_REPEAT = re.compile(
    r"^(?:again|once\s+more|one\s+more\s+time|keep\s+scrolling|scroll\s+more|more|"
    r"repeat|(?:a\s+)?(?:little|tiny|bit)(?:\s+bit)?\s+more)$",
    re.I,
)
_TABS = {
    re.compile(r"^next\s+tab$", re.I): ("ctrl+tab", "Next tab"),
    re.compile(r"^(?:previous|prev)\s+tab$", re.I): ("ctrl+shift+tab", "Previous tab"),
    re.compile(r"^new\s+tab$", re.I): ("ctrl+t", "New tab"),
    re.compile(r"^close\s+tab$", re.I): ("ctrl+w", "Closed tab"),
    re.compile(r"^zoom\s+in$", re.I): ("ctrl+=", "Zoomed in"),
    re.compile(r"^zoom\s+out$", re.I): ("ctrl+-", "Zoomed out"),
    re.compile(r"^switch\s+window$", re.I): ("alt+tab", "Switched window"),
    re.compile(r"^(?:go\s+back|previous\s+page|peeche\s+jao)$", re.I): (
        "alt+left",
        "Went back",
    ),
    re.compile(r"^(?:go\s+forward|next\s+page|aage\s+jao)$", re.I): (
        "alt+right",
        "Went forward",
    ),
}
_TIME_RE = re.compile(
    r"^(?:what(?:'s|s|\s+is)?\s+(?:the\s+)?time(?:\s+now)?|current\s+time|"
    r"(?:the\s+)?time(?:\s+(?:please|plz|now|batao|bata|bolo))?|"
    r"time\s+kya\s+(?:hai|hua)|kitne\s+baje\s+hain?)[?.!]*$",
    re.I,
)
_DATE_RE = re.compile(
    r"^(?:what(?:'s|s|\s+is)?\s+(?:the\s+)?(?:date|day)(?:\s+today)?|current\s+date|"
    r"(?:the\s+)?date(?:\s+(?:please|plz|today|batao|bata|bolo))?|"
    r"aaj\s+(?:kya|ki)\s+(?:tarikh|tareekh|date)(?:\s+hai)?|today(?:'s)?\s+date)[?.!]*$",
    re.I,
)
_LOCK_RE = re.compile(
    r"^(?:lock\s+(?:my\s+|the\s+)?(?:pc|computer|laptop|screen|system)|pc\s+lock\s+karo)$",
    re.I,
)
_CONTINUITY_START_RE = re.compile(
    r"^(?:start|enable|turn\s+on)\s+(?:the\s+)?(?:continuity(?:\s+bridge)?|phone\s+bridge)$",
    re.I,
)
_CONTINUITY_STOP_RE = re.compile(
    r"^(?:stop|disable|turn\s+off)\s+(?:the\s+)?(?:continuity(?:\s+bridge)?|phone\s+bridge)$",
    re.I,
)
_CONTINUITY_INBOX_RE = re.compile(
    r"^(?:check|show|read|get)\s+(?:my\s+|the\s+)?phone\s+inbox$",
    re.I,
)
_CONTINUITY_SHOT_RE = re.compile(
    r"^(?:send|share|push)\s+(?:a\s+|my\s+|the\s+)?screenshot\s+to\s+(?:my\s+)?phone$",
    re.I,
)
_CONTINUITY_OPEN_URL_RE = re.compile(
    r"^open\s+(?:the\s+|my\s+)?(?:last\s+|latest\s+)?phone\s+(?:link|url)$",
    re.I,
)
_MEDIA_MAP = {
    re.compile(r"^(?:mute|unmute)(?:\s+(?:sound|audio|volume))?$", re.I): (
        0xAD,
        "Toggled mute.",
    ),
    re.compile(r"^(?:volume\s+up|awaaz\s+badhao)$", re.I): (0xAF, "Volume up."),
    re.compile(r"^(?:volume\s+down|awaaz\s+kam\s+karo)$", re.I): (0xAE, "Volume down."),
    re.compile(r"^(?:play|pause|resume|play\s+pause|gaana\s+roko)$", re.I): (
        0xB3,
        "Toggled playback.",
    ),
    re.compile(
        r"^(?:next\s+(?:song|track)|skip\s+(?:song|track)|agla\s+gaana)$", re.I
    ): (0xB0, "Next track."),
    re.compile(r"^(?:previous\s+(?:song|track)|pichla\s+gaana)$", re.I): (
        0xB1,
        "Previous track.",
    ),
}
_MODE = re.compile(
    r"^(?:(?:switch\s+to|change(?:\s+to)?|set(?:\s+mode\s+to)?|use|go\s+to|enter)\s+)?"
    r"(dry[\s-]?run|background|drive|guide)(?:\s+mode)?$",
    re.I,
)
_COMMON_TLDS = (
    r"com|org|net|edu|gov|io|co|in|ai|dev|app|me|info|biz|tv|xyz|gg|"
    r"us|uk|ca|au|de|fr|jp|ru|br|nl|se|ch|eu|online|site|store|tech|cloud|"
    r"live|news|blog|shop|pro|club|wiki|social|space|fun|top|page|link|fm|ly"
)
_DOMAIN = re.compile(
    rf"^(?:https?://)?(?:[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?\.)+(?:{_COMMON_TLDS})"
    r"(?::\d{1,5})?(?:/\S*)?$",
    re.I,
)
_URL = re.compile(r"^(?:https?://|mailto:)\S+$", re.I)
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|"
    r"until|so|that|which|if)\b|[,;:!?]",
    re.I,
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")

_AG_NAME = r"anti[\s-]?gravity(?:\s+(?:ide|app))?"
_AG_OPEN_RE = re.compile(rf"^(?:open|launch|start)\s+(?:the\s+|my\s+)?{_AG_NAME}$", re.I)
_AG_WINDOW_RE = re.compile(
    rf"^(focus|switch\s+to|bring\s+up|minimize|maximize|restore|fullscreen|close)\s+(?:the\s+|my\s+)?{_AG_NAME}(?:\s+window)?$",
    re.I,
)
_AG_STATUS_RE = re.compile(rf"^{_AG_NAME}\s+status$", re.I)
_AG_PROMPT_RE = re.compile(
    rf"^(?:{_AG_NAME}\s+(ask|chat|new\s+chat|inline(?:\s+edit|\s+command)?)|ask\s+{_AG_NAME})\s+(.+)$",
    re.I,
)
_AG_CMD_PALETTE_RE = re.compile(
    rf"^{_AG_NAME}\s+(?:command|run\s+command)\s+(.+)$", re.I
)
_AG_IDE_SHORTCUTS = {
    "command palette": "command_palette",
    "new chat": "new_chat",
    "new conversation": "new_chat",
    "chat": "agent_chat",
    "open chat": "agent_chat",
    "sidebar chat": "agent_chat",
    "agent chat": "agent_chat",
    "inline command": "inline_command",
    "inline edit": "inline_command",
    "inline": "inline_command",
    "accept": "accept_tab",
    "accept suggestion": "accept_tab",
    "cancel": "cancel_ai",
    "quick open": "quick_open",
    "new file": "new_file",
    "save": "save",
    "save file": "save",
    "save all": "save_all",
    "close tab": "close_tab",
    "reopen tab": "reopen_tab",
    "next tab": "next_tab",
    "previous tab": "prev_tab",
    "prev tab": "prev_tab",
    "toggle sidebar": "toggle_sidebar",
    "sidebar": "toggle_sidebar",
    "toggle terminal": "toggle_terminal",
    "open terminal": "toggle_terminal",
    "terminal": "toggle_terminal",
    "new terminal": "new_terminal",
    "explorer": "explorer",
    "source control": "source_control",
    "git": "source_control",
    "debug": "debug_panel",
    "debug panel": "debug_panel",
    "extensions": "extensions",
    "problems": "problems",
    "output": "output_panel",
    "search": "search_project",
    "split editor": "split_editor",
    "zen mode": "zen_mode",
    "settings": "settings",
    "keybindings": "keybindings",
    "format": "format_document",
    "format code": "format_document",
    "format document": "format_document",
    "run": "run_no_debug",
    "run file": "run_no_debug",
    "start debug": "start_debug",
    "stop debug": "stop_debug",
    "zoom in": "zoom_in",
    "zoom out": "zoom_out",
    "word wrap": "word_wrap",
}
_AG_PREFIX_RE = re.compile(rf"^{_AG_NAME}\s+(.+)$", re.I)


def _match_antigravity(text: str) -> Optional[InstantAction]:
    if _AG_OPEN_RE.match(text):
        return InstantAction("antigravity_open", reply="Opening Antigravity.")
    m = _AG_WINDOW_RE.match(text)
    if m:
        verb = m.group(1).lower()
        act = "focus" if verb in ("focus", "switch to", "bring up") else (
            "close_window" if verb == "close" else verb
        )
        return InstantAction("antigravity_window", value=act, reply=f"Antigravity: {act}.")
    if _AG_STATUS_RE.match(text):
        return InstantAction("antigravity_status", reply="Checking Antigravity status.")
    m = _AG_CMD_PALETTE_RE.match(text)
    if m:
        cmd = m.group(1).strip()
        if cmd:
            return InstantAction("antigravity_palette", value=cmd, reply=f"Running {cmd} in Antigravity.")
    m = _AG_PREFIX_RE.match(text)
    if m:
        rest = " ".join(m.group(1).lower().split())
        if rest in _AG_IDE_SHORTCUTS:
            action = _AG_IDE_SHORTCUTS[rest]
            return InstantAction("antigravity_action", value=action, reply=f"Antigravity: {action}.")
    m = _AG_PROMPT_RE.match(text)
    if m:
        raw_mode = (m.group(1) or "chat").lower()
        prompt_text = (m.group(2) or "").strip()
        if prompt_text:
            mode = (
                "inline"
                if "inline" in raw_mode
                else ("new_chat" if "new" in raw_mode else "chat")
            )
            return InstantAction("antigravity_prompt", value=f"{mode}\n{prompt_text}", reply="Sending prompt to Antigravity.")
    return None


@dataclass
class InstantAction:
    kind: str  # scroll | press | open_app | open_url | mode
    value: str = ""
    amount: int = 0
    reply: str = ""


_scroll_memory: dict[str, Any] = {"at": 0.0, "direction": "", "amount": 0}


def reset_memory() -> None:
    _scroll_memory.update({"at": 0.0, "direction": "", "amount": 0})


def _clean_text(text: str) -> str:
    raw = " ".join((text or "").split())
    raw = _POLITE.sub("", raw)
    raw = re.sub(r"\splease[.!]*$", "", raw, flags=re.I)
    return raw.strip().rstrip(" .!").strip()


def match(text: str, now: Optional[float] = None) -> Optional[InstantAction]:
    """Return an InstantAction for a simple command, else None."""
    if not isinstance(text, str):
        return None
    s = _clean_text(text)
    if not s or len(s) > 300:
        return None
    low = s.lower()
    now = time.monotonic() if now is None else now

    m = _MODE.match(low)
    if m:
        mode = re.sub(r"[\s-]+", "-", m.group(1).lower())
        if mode in ("dry-run", "background", "drive", "guide"):
            return InstantAction("mode", value=mode, reply=f"Switched to {mode} mode.")

    from Tools.developer_mode import is_developer_mode_command

    if is_developer_mode_command(s):
        return InstantAction("developer_mode", reply="Turning on developer mode.")

    ag_action = _match_antigravity(s)
    if ag_action is not None:
        return ag_action

    if _CONTINUITY_START_RE.match(low):
        return InstantAction("continuity_start", reply="Starting continuity bridge.")
    if _CONTINUITY_STOP_RE.match(low):
        return InstantAction("continuity_stop", reply="Stopping continuity bridge.")
    if _CONTINUITY_INBOX_RE.match(low):
        return InstantAction("continuity_inbox", reply="Checking phone inbox.")
    if _CONTINUITY_SHOT_RE.match(low):
        return InstantAction(
            "continuity_screenshot", reply="Sending screenshot to phone."
        )
    if _CONTINUITY_OPEN_URL_RE.match(low):
        return InstantAction("continuity_open_url", reply="Opening latest phone link.")

    m = _SCROLL.match(low)
    if m:
        direction = m.group(1)
        amount = int(m.group(2)) if m.group(2) else DEFAULT_SCROLL_AMOUNT
        amount = max(1, min(MAX_SCROLL_AMOUNT, amount))
        return InstantAction(
            "scroll",
            value=direction,
            amount=amount,
            reply=f"Scrolled {direction}.",
        )

    m = _PAGE.match(low)
    if m:
        direction = (m.group(1) or m.group(2) or "down").lower()
        return InstantAction(
            "press",
            value="pagedown" if direction == "down" else "pageup",
            reply=f"Page {direction}.",
        )

    m = _CLICK.match(low)
    if m:
        mod = (m.group(1) or "left").lower()
        return InstantAction(
            "click",
            value=mod,
            amount=2 if mod == "double" else 1,
            reply=f"{mod.title()} clicked.",
        )

    if low.startswith(("open ", "launch ", "start ")):
        return _match_open(s)

    for pattern, (chord, reply) in _TABS.items():
        if pattern.match(low):
            return InstantAction("press", value=chord, reply=reply)

    if _TIME_RE.match(low):
        return InstantAction(
            "say",
            reply=f"Abhi {datetime.now().strftime('%I:%M %p').lstrip('0')} baj rahe hain.",
        )

    if _DATE_RE.match(low):
        return InstantAction(
            "say",
            reply=f"Aaj {datetime.now().strftime('%A, %d %B %Y')} hai.",
        )

    if _LOCK_RE.match(low):
        return InstantAction("lock", reply="PC lock kar diya.")

    for pattern, (vk, reply) in _MEDIA_MAP.items():
        if pattern.match(low):
            return InstantAction("media_vk", amount=vk, reply=reply)

    if _REPEAT.match(low):
        if not _scroll_memory["direction"]:
            return None
        if now - float(_scroll_memory["at"]) > REPEAT_WINDOW_S:
            return None
        factor = 0.5 if ("little" in low or "bit" in low) else 1.0
        amount = max(1, int(round(float(_scroll_memory["amount"]) * factor)))
        return InstantAction(
            "scroll",
            value=_scroll_memory["direction"],
            amount=amount,
            reply=f"Scrolled {_scroll_memory['direction']}.",
        )
    return None


def _match_open(text: str) -> Optional[InstantAction]:
    rest = re.sub(r"^(open|launch|start)\s+", "", text, flags=re.I).strip()
    rest = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
    quoted = None
    if len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in "\"'":
        quoted = rest[1:-1].strip()
        rest = quoted
    if not rest:
        return None
    if _URL.match(rest):
        return InstantAction("open_url", value=rest, reply="Opening link.")
    if _DOMAIN.match(rest):
        url = rest if rest.lower().startswith("http") else "https://" + rest
        return InstantAction("open_url", value=url, reply=f"Opening {rest}.")
    name = re.sub(r"\s(app|application|folder)$", "", rest, flags=re.I).strip()
    if (
        not name
        or len(name) > MAX_OPEN_CHARS
        or len(name.split()) > MAX_OPEN_WORDS
        or not _OPEN_NAME.match(name)
        or _ARTICLE.match(name)
        or _TASKY.search(name)
        or name.lower() in {"tab", "window", "it", "this", "that", "up", "new tab"}
    ):
        return None
    return InstantAction("open_app", value=name, reply=f"Opening {name}.")


def looks_instant(text: str) -> bool:
    return match(text) is not None


def remember_scroll(direction: str, amount: int, now: Optional[float] = None) -> None:
    _scroll_memory.update(
        {
            "at": time.monotonic() if now is None else now,
            "direction": direction,
            "amount": int(amount),
        }
    )


async def execute_instant(text: str) -> tuple[bool, str]:
    """Run an instant command now. Returns (handled, short reply)."""
    action = match(text)
    if action is None:
        return False, ""
    try:
        if action.kind == "say":
            return True, action.reply
        if action.kind == "lock":
            from Tools.pc_maintenance import lock_pc

            result = await lock_pc()
            return True, str(result)
        if action.kind == "media_vk":
            import ctypes
            import os

            from safety_gate import safety_gate

            if (
                safety_gate.get_mode() in ("dry-run", "guide")
                or safety_gate.is_aborted()
            ):
                return True, f"Media key blocked ({safety_gate.get_mode()} mode)."
            if os.name == "nt":
                with safety_gate.internal_action():
                    ctypes.windll.user32.keybd_event(action.amount, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(action.amount, 0, 2, 0)
            return True, action.reply
        if action.kind == "developer_mode":
            from Tools.developer_mode import turn_on_developer_mode

            result = await turn_on_developer_mode()
            return True, str(result)
        if action.kind == "antigravity_open":
            from Tools.antigravity_controller import antigravity_open

            return True, str(await antigravity_open())
        if action.kind == "antigravity_window":
            from Tools.antigravity_controller import antigravity_focus_or_window

            return True, str(await antigravity_focus_or_window(action=action.value))
        if action.kind == "antigravity_status":
            from Tools.antigravity_controller import antigravity_status

            return True, str(await antigravity_status())
        if action.kind == "antigravity_action":
            from Tools.antigravity_controller import antigravity_ide_action

            return True, str(await antigravity_ide_action(action=action.value))
        if action.kind == "antigravity_palette":
            from Tools.antigravity_controller import antigravity_command_palette

            return True, str(await antigravity_command_palette(command_text=action.value))
        if action.kind == "antigravity_prompt":
            from Tools.antigravity_controller import antigravity_ai_prompt

            mode, _, prompt_text = action.value.partition("\n")
            return True, str(await antigravity_ai_prompt(prompt=prompt_text, mode=mode))
        if action.kind == "continuity_start":
            from Tools.continuity_bridge import start_continuity_bridge

            result = await start_continuity_bridge()
            return True, str(result)
        if action.kind == "continuity_stop":
            from Tools.continuity_bridge import stop_continuity_bridge

            result = await stop_continuity_bridge()
            return True, str(result)
        if action.kind == "continuity_inbox":
            from Tools.continuity_bridge import get_phone_inbox

            result = await get_phone_inbox(limit=5)
            return True, str(result)
        if action.kind == "continuity_screenshot":
            from Tools.continuity_bridge import send_screenshot_to_phone

            result = await send_screenshot_to_phone()
            return True, str(result)
        if action.kind == "continuity_open_url":
            from Tools.continuity_bridge import _is_safe_http_url, _list_handoff_items

            items = _list_handoff_items(direction="phone_to_pc", limit=20)
            url_item = next(
                (
                    it
                    for it in items
                    if it.get("kind") == "url"
                    and _is_safe_http_url(str(it.get("content") or ""))
                ),
                None,
            )
            if not url_item:
                return True, "No link found in your phone inbox."
            url = str(url_item["content"])
            webbrowser.open_new_tab(url)
            return True, f"Opened phone link: {url}"
        if action.kind == "mode":
            from safety_gate import set_mode

            mode = set_mode(action.value)
            return True, f"Switched to {mode} mode."
        if action.kind == "scroll":
            from Tools.scroll_content import scroll_content

            result = await scroll_content(direction=action.value, amount=action.amount)
            remember_scroll(action.value, action.amount)
            return True, str(result)
        if action.kind == "click":
            from safety_gate import get_mode, is_aborted, safety_gate
            from win32_input import win32_input

            mode = get_mode()
            if mode == "dry-run":
                return True, f"Dry-run: would {action.value}-click at cursor."
            if mode == "guide":
                return True, "Guide mode: never clicks."
            if is_aborted():
                return True, "Stopped (abort active)."
            btn = "right" if action.value == "right" else "left"
            count = 2 if action.value == "double" else 1
            with safety_gate.internal_action():
                win32_input.click(button=btn, count=count)
            return True, action.reply
        if action.kind == "press":
            from Tools.press_key import press_key

            result = await press_key(action.value)
            return True, str(result)
        if action.kind == "open_app":
            from Tools.open_app import open_app

            result = await open_app(action.value)
            return True, str(result)
        if action.kind == "open_url":
            webbrowser.open(action.value)
            return True, f"Opened {action.value}"
    except Exception as exc:
        return True, f"Instant command failed: {exc}"
    return False, ""


if __name__ == "__main__":
    now = 100.0
    checks = {
        "scroll down": ("scroll", "down", 3),
        "scroll up 2": ("scroll", "up", 2),
        "next tab": ("press", "ctrl+tab", 0),
        "previous tab": ("press", "ctrl+shift+tab", 0),
        "new tab": ("press", "ctrl+t", 0),
        "close tab": ("press", "ctrl+w", 0),
        "zoom in": ("press", "ctrl+=", 0),
        "zoom out": ("press", "ctrl+-", 0),
        "switch window": ("press", "alt+tab", 0),
        "open chrome": ("open_app", "chrome", 0),
        "open github.com": ("open_url", "https://github.com", 0),
        "switch to background mode": ("mode", "background", 0),
        "switch to drive mode": ("mode", "drive", 0),
        "dry run mode": ("mode", "dry-run", 0),
        "turn on developer mode": ("developer_mode", "", 0),
        "start continuity": ("continuity_start", "", 0),
        "stop continuity bridge": ("continuity_stop", "", 0),
        "check phone inbox": ("continuity_inbox", "", 0),
        "send screenshot to phone": ("continuity_screenshot", "", 0),
        "open phone link": ("continuity_open_url", "", 0),
    }
    for phrase, (kind, value, amount) in checks.items():
        act = match(phrase, now=now)
        assert act is not None and act.kind == kind, (phrase, act)
        assert act.value == value, (phrase, act.value, value)
        if amount:
            assert act.amount == amount, (phrase, act.amount)
    assert match("type a reply to Anna", now=now) is None
    assert match("what is the weather", now=now) is None
    reset_memory()
    act = match("scroll down", now=now)
    remember_scroll(act.value, act.amount, now=now)
    again = match("again", now=now + 5)
    assert again and again.kind == "scroll" and again.amount == 3
    more = match("a little more", now=now + 6)
    assert more and more.kind == "scroll" and more.amount == 2
    assert match("again", now=now + 30) is None
    reset_memory()
    print("instant_router self-test OK")
