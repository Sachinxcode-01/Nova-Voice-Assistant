# tools.py
# Place this file in the ROOT folder (same level as main.py)
# This is the shared registry that reminder.py and background schedulers use to find the agent.

from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

assistant_instance = None
_price_watch_task: Optional[asyncio.Task] = None
_github_watch_task: Optional[asyncio.Task] = None


async def _announce_price_alerts(alerts: list[dict]) -> None:
    """Deliver price-drop / back-in-stock alerts via voice when Nova is active."""
    agent = assistant_instance
    if not agent or not alerts:
        return
    session = getattr(agent, "_current_session", None)
    if session is None:
        return
    top = alerts[0]
    msg = (
        f"Shopping price alert: {top.get('title', 'A watched product')} on "
        f"{top.get('storeLabel', top.get('store', 'store'))} — {top.get('reason', 'price dropped')}."
    )
    try:
        speak_fn = getattr(agent, "_speak_proactive", None)
        if callable(speak_fn):
            await speak_fn(msg)
        else:
            from agent import _speak_instruction

            await _speak_instruction(session, f"{msg} Tell the user naturally in one brief sentence.")
    except Exception as exc:
        logger.debug("Price alert voice announce skipped: %s", exc)


async def run_price_watch_cycle() -> list[dict]:
    """Run one non-blocking price-watch scan and notify voice + HUD on hits."""
    from Tools.ecommerce_tool import check_price_watches_once

    alerts = await check_price_watches_once()
    if alerts:
        await _announce_price_alerts(alerts)
    return alerts


async def _price_watch_loop(interval_s: float) -> None:
    while True:
        try:
            await asyncio.sleep(interval_s)
            await run_price_watch_cycle()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug("Price-watch scheduler paused: %s", exc)
            await asyncio.sleep(min(interval_s, 300.0))


def start_price_watch_scheduler(interval_s: Optional[float] = None) -> Optional[asyncio.Task]:
    """Start the periodic price-watch loop once on the active asyncio loop."""
    global _price_watch_task
    if os.getenv("NOVA_PRICE_WATCH_ENABLED", "1").strip().lower() in ("0", "false", "no"):
        return None
    if _price_watch_task is not None and not _price_watch_task.done():
        return _price_watch_task
    if interval_s is None:
        try:
            interval_s = max(60.0, float(os.getenv("NOVA_PRICE_WATCH_INTERVAL_SEC", "1800") or "1800"))
        except ValueError:
            interval_s = 1800.0
    _price_watch_task = asyncio.create_task(_price_watch_loop(interval_s), name="nova-price-watch")
    return _price_watch_task


def stop_price_watch_scheduler() -> None:
    global _price_watch_task
    if _price_watch_task is not None and not _price_watch_task.done():
        _price_watch_task.cancel()
    _price_watch_task = None


async def _announce_github_alerts(alerts: list[dict]) -> None:
    """Deliver GitHub PR/issue/streak alerts via voice when Nova is active."""
    agent = assistant_instance
    if not agent or not alerts:
        return
    session = getattr(agent, "_current_session", None)
    if session is None:
        return
    msg = str(alerts[0].get("message") or "").strip()
    if not msg:
        return
    try:
        speak_fn = getattr(agent, "_speak_proactive", None)
        if callable(speak_fn):
            await speak_fn(msg)
        else:
            from agent import _speak_instruction

            await _speak_instruction(session, f"{msg} Tell the user naturally in one brief sentence.")
    except Exception as exc:
        logger.debug("GitHub alert voice announce skipped: %s", exc)


async def run_github_watch_cycle() -> list[dict]:
    """Run one non-blocking GitHub PR/issue/streak check and announce new hits."""
    from Tools.github_profile import check_github_updates_once

    alerts = await check_github_updates_once()
    if alerts:
        await _announce_github_alerts(alerts)
    return alerts


async def _github_watch_loop(interval_s: float) -> None:
    while True:
        try:
            await asyncio.sleep(interval_s)
            await run_github_watch_cycle()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.debug("GitHub watch scheduler paused: %s", exc)
            await asyncio.sleep(min(interval_s, 300.0))


def start_github_watch_scheduler(interval_s: Optional[float] = None) -> Optional[asyncio.Task]:
    """Start the periodic GitHub watch loop once when GitHub env vars are configured."""
    global _github_watch_task
    if os.getenv("NOVA_GITHUB_WATCH_ENABLED", "1").strip().lower() in ("0", "false", "no"):
        return None
    if not (os.getenv("GITHUB_USERNAME", "").strip() or os.getenv("GITHUB_TOKEN", "").strip()):
        return None
    if _github_watch_task is not None and not _github_watch_task.done():
        return _github_watch_task
    if interval_s is None:
        try:
            interval_s = max(300.0, float(os.getenv("NOVA_GITHUB_WATCH_INTERVAL_SEC", "1800") or "1800"))
        except ValueError:
            interval_s = 1800.0
    _github_watch_task = asyncio.create_task(_github_watch_loop(interval_s), name="nova-github-watch")
    return _github_watch_task


def stop_github_watch_scheduler() -> None:
    global _github_watch_task
    if _github_watch_task is not None and not _github_watch_task.done():
        _github_watch_task.cancel()
    _github_watch_task = None