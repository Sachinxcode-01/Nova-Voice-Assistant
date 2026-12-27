"""
notification_monitor.py
========================
Sirf Windows notifications detect karta hai.
Session aur triggering main_mj.py mein hogi — reminder ki tarah.
"""

import logging
import os
import sqlite3
import xml.etree.ElementTree as ET
from datetime import datetime

logger = logging.getLogger(__name__)


def _read_wpndatabase() -> list:
    """Fast, lock-free read-only query against Windows Action Center wpndatabase.db."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return []
    db_path = os.path.join(local_app, "Microsoft", "Windows", "Notifications", "wpndatabase.db")
    if not os.path.isfile(db_path):
        return []

    notifications = []
    con = None
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.4)
        rows = con.execute(
            """
            SELECT n.Id, n.Payload, h.PrimaryId
            FROM Notification n
            LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId
            WHERE n.Type = 'toast'
            ORDER BY n.ArrivalTime DESC
            LIMIT 25
            """
        ).fetchall()
        for nid, payload, primary_id in rows:
            raw = payload.decode("utf-8", errors="ignore") if isinstance(payload, (bytes, bytearray)) else str(payload or "")
            if not raw:
                continue
            texts = []
            try:
                root = ET.fromstring(raw)
                texts = [el.text.strip() for el in root.iter("text") if el.text and el.text.strip()]
            except Exception:
                continue
            if not texts:
                continue
            app_name = str(primary_id or "System").split("!")[-1].split(".")[-1] or "System"
            notifications.append({
                "app": app_name,
                "title": texts[0],
                "body": " — ".join(texts[1:]) if len(texts) > 1 else "",
                "time": datetime.now().strftime("%I:%M %p"),
                "id": str(nid),
            })
    except Exception as e:
        logger.debug(f"wpndatabase read skipped: {e}")
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    return notifications


def get_active_notifications() -> list:
    """
    Windows Action Center se active toast notifications read karta hai.
    Returns: list of dicts — {app, title, body, time, id}
    Yeh blocking function hai — asyncio.to_thread() se call karo.
    """
    # Method 1: Fast Windows Notification SQLite store (~20ms, zero event loops).
    # Avoids winrt + asyncio.run() in worker threads, which stalled ~24s per poll
    # and spammed IOCP proactor creation logs during live voice sessions.
    notifications = _read_wpndatabase()
    if notifications or os.getenv("NOVA_USE_WINRT_NOTIFICATIONS", "0").strip().lower() not in (
        "1",
        "true",
        "yes",
    ):
        return notifications

    # Method 2: Optional winrt fallback when explicitly enabled.
    try:
        import asyncio

        from winrt.windows.ui.notifications import (
            KnownNotificationBindings,
            NotificationKinds,
        )
        from winrt.windows.ui.notifications.management import UserNotificationListener

        async def _fetch_winrt() -> list:
            listener = UserNotificationListener.current
            notifs = await listener.get_notifications_async(NotificationKinds.TOAST)
            out = []
            for n in notifs:
                try:
                    binding = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                    if binding:
                        elements = binding.get_text_elements()
                        texts = [str(e.text) for e in elements if e.text]
                        app_info = n.app_info
                        app_name = app_info.display_info.display_name if app_info else "Unknown"
                        out.append({
                            "app": app_name,
                            "title": texts[0] if texts else "",
                            "body": texts[1] if len(texts) > 1 else "",
                            "time": datetime.now().strftime("%I:%M %p"),
                            "id": str(n.id),
                        })
                except Exception:
                    continue
            return out

        return asyncio.run(_fetch_winrt())
    except ImportError:
        pass
    except Exception as e:
        logger.debug(f"winrt failed: {e}")

    return notifications


def _classify_notification_priority(app: str, title: str, body: str) -> str:
    text = f"{app} {title} {body}".lower()
    if any(
        k in text
        for k in ("call", "missed", "urgent", "emergency", "error", "failed", "crash", "deadline", "security", "alert", "exam")
    ):
        return "high"
    if any(
        k in text
        for k in ("promo", "offer", "discount", "sale", "deal", "newsletter", "subscribe", "tip:", "survey")
    ):
        return "low"
    return "medium"


def get_prioritized_notifications(limit: int = 10, *, include_low: bool = False) -> list:
    """Return deduplicated, priority-sorted, secret-redacted active Windows notifications."""
    from Tools.nova_store import redact

    raw = get_active_notifications()
    buckets: dict[tuple[str, str, str], dict] = {}
    for item in raw:
        app = str(item.get("app") or "System").strip()
        title = redact(str(item.get("title") or "").strip())
        body = redact(str(item.get("body") or "").strip())
        key = (app.lower(), title.lower(), body.lower())
        if key in buckets:
            buckets[key]["count"] += 1
            continue
        priority = _classify_notification_priority(app, title, body)
        buckets[key] = {
            **item,
            "app": app,
            "title": title,
            "body": body,
            "priority": priority,
            "count": 1,
        }

    items = list(buckets.values())
    if not include_low:
        items = [it for it in items if it["priority"] != "low"]
    rank = {"high": 0, "medium": 1, "low": 2}
    items.sort(key=lambda it: (rank.get(it["priority"], 1), -int(it["count"])))
    return items[: max(1, min(int(limit or 10), 50))]
