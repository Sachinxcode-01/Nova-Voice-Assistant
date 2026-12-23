"""Playwright browser automation in Nova's own separate Edge profile.

Safety:
- Password/PIN/OTP/card fields mein kabhi type nahi karta.
- Buy/pay/send/delete/submit jaise risky clicks pe confirmation maangta hai.
"""

from __future__ import annotations

import queue
import re
import threading
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import get_data_dir, wrap_untrusted

_PROFILE_DIR = get_data_dir() / "nova-browser-profile"
_RISKY_CLICK_RE = re.compile(
    r"\b(buy|pay|purchase|order|checkout|book|donate|subscribe|send|post|publish|"
    r"submit|delete|remove|transfer|confirm|sign out|log ?out|withdraw|deposit)\b",
    re.I,
)


def _playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401

        return True
    except Exception:
        return False


class _BrowserWorker:
    """Owns sync Playwright on a single dedicated daemon thread."""

    def __init__(self) -> None:
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._pw: Any = None
        self._ctx: Any = None
        self._page: Any = None

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True, name="nova-browser")
            self._thread.start()

    def _ensure_page(self) -> Any:
        if self._page is None or self._page.is_closed():
            from playwright.sync_api import sync_playwright

            if self._pw is None:
                self._pw = sync_playwright().start()
            _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            self._ctx = self._pw.chromium.launch_persistent_context(
                str(_PROFILE_DIR),
                channel="msedge",
                headless=False,
            )
            self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        return self._page

    def _loop(self) -> None:
        while True:
            fn, done, box = self._jobs.get()
            try:
                box["value"] = fn(self._ensure_page())
            except Exception as exc:
                box["error"] = exc
            finally:
                done.set()

    def run(self, fn: Any, timeout: float = 30.0) -> Any:
        self._ensure_thread()
        done = threading.Event()
        box: dict[str, Any] = {}
        self._jobs.put((fn, done, box))
        if not done.wait(timeout):
            raise TimeoutError("Browser action timed out")
        if "error" in box:
            raise box["error"]
        return box.get("value")


_WORKER = _BrowserWorker()


def _missing_msg() -> str:
    return (
        "ℹ️ Browser automation ke liye Playwright install nahi hai "
        "(`pip install playwright`). Normal browsing ke liye `open_app` / `search_web` use karo."
    )


@function_tool()
async def nova_browser_open(url: str) -> str:
    """Open a URL in Nova's own separate Edge window."""
    if not _playwright_available():
        return _missing_msg()
    target = (url or "").strip()
    if not target:
        return "❌ URL khaali hai."
    if not target.startswith(("http://", "https://")):
        target = f"https://{target}"
    try:
        title = _WORKER.run(lambda page: (page.goto(target, timeout=20000), page.title())[1])
        return f"🌐 Opened {target} — {title}"
    except Exception as exc:
        return f"❌ Browser open fail hua: {exc}"


@function_tool()
async def nova_browser_read() -> str:
    """Read visible title, URL, and text summary from Nova's browser page."""
    if not _playwright_available():
        return _missing_msg()
    try:
        info = _WORKER.run(
            lambda page: {
                "title": page.title(),
                "url": page.url,
                "text": (page.inner_text("body") or "")[:2000],
            }
        )
        return wrap_untrusted("browser page", info)
    except Exception as exc:
        return f"❌ Page read nahi hua: {exc}"


@function_tool()
async def nova_browser_click(text: str) -> str:
    """Click a button or link by visible text (asks confirmation for risky clicks)."""
    if not _playwright_available():
        return _missing_msg()
    label = (text or "").strip()
    if not label:
        return "❌ Kis button/link pe click karna hai batao."
    from safety_gate import check_checkout_action

    checkout_block = check_checkout_action(label)
    if checkout_block:
        return f"🛑 {checkout_block}"
    if _RISKY_CLICK_RE.search(label):
        from safety_gate import guard_action

        blocked = await guard_action("nova_browser_click", f"Click risky control '{label}'?")
        if blocked:
            return blocked
    try:
        _WORKER.run(lambda page: page.get_by_text(label, exact=False).first.click(timeout=10000))
        return f"✅ '{label}' pe click kar diya."
    except Exception as exc:
        return f"❌ Click fail hua: {exc}"


@function_tool()
async def nova_browser_type(field: str, value: str, press_enter: bool = False) -> str:
    """Type into a browser field by placeholder/label (refuses password fields)."""
    if not _playwright_available():
        return _missing_msg()
    if re.search(r"password|passcode|pin|cvv|otp|card|upi|vpa|expir", field or "", re.I):
        return "🔒 Password/PIN/OTP/UPI/card field mein main kabhi type nahi karta."
    from safety_gate import check_checkout_action

    checkout_block = check_checkout_action(field, is_input=True)
    if checkout_block:
        return f"🛑 {checkout_block}"
    try:
        def _do(page: Any) -> None:
            loc = page.get_by_placeholder(field).or_(page.get_by_label(field)).first
            if (loc.get_attribute("type") or "").lower() == "password":
                raise RuntimeError("Refused: password input field")
            loc.fill(value, timeout=10000)
            if press_enter:
                loc.press("Enter")

        _WORKER.run(_do)
        return f"✅ '{field}' mein type kar diya."
    except Exception as exc:
        return f"❌ Type fail hua: {exc}"
