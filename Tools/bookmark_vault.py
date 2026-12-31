"""Smart Bookmark & Read-Later Vault stored locally in nova.db."""

from __future__ import annotations

import contextlib
import time
from urllib.parse import urlparse

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action

_BOOKMARK_SCHEMA = """
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0,
    saved_at REAL NOT NULL
);
"""


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_BOOKMARK_SCHEMA)


def _validate_url(raw: str) -> str:
    url = (raw or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only valid http:// or https:// URLs can be bookmarked.")
    return url[:1000]


@function_tool()
async def save_bookmark(
    url: str, title: str = "", tags: str = "", notes: str = ""
) -> str:
    """Save a URL with optional title, tags, and notes to your read-later vault."""
    try:
        clean_url = _validate_url(url)
    except ValueError as exc:
        return str(exc)
    clean_title = (title or "").strip()[:160] or urlparse(clean_url).netloc
    clean_tags = ", ".join(t.strip().lower() for t in (tags or "").split(",") if t.strip())[:120]
    clean_notes = (notes or "").strip()[:400]
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT INTO bookmarks (url, title, tags, notes, is_read, saved_at) "
            "VALUES (?, ?, ?, ?, 0, ?) "
            "ON CONFLICT(url) DO UPDATE SET title=excluded.title, tags=excluded.tags, "
            "notes=excluded.notes, saved_at=excluded.saved_at",
            (clean_url, clean_title, clean_tags, clean_notes, time.time()),
        )
        bid = int(
            con.execute("SELECT id FROM bookmarks WHERE url = ?", (clean_url,)).fetchone()[0]
        )
    log_action("voice", "save_bookmark", {"id": bid, "tags": clean_tags}, "ok")
    return f"Saved bookmark #{bid}: {clean_title} ({clean_url})"


@function_tool()
async def list_bookmarks(
    query: str = "", tag: str = "", unread_only: bool = False
) -> str:
    """Search or list saved bookmarks filtered by keyword, tag, or read status."""
    _ensure_table()
    q = (query or "").strip().lower()
    t = (tag or "").strip().lower()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT id, url, title, tags, notes, is_read FROM bookmarks ORDER BY saved_at DESC"
        ).fetchall()
    out = []
    for bid, url, title, tags_s, notes, is_read in rows:
        if unread_only and int(is_read):
            continue
        hay = f"{url} {title} {tags_s} {notes}".lower()
        if q and q not in hay:
            continue
        if t and t not in str(tags_s).lower():
            continue
        status = "read" if int(is_read) else "unread"
        tag_part = f" [{tags_s}]" if tags_s else ""
        out.append(f"- #{bid} ({status}){tag_part} {title} — {url}")
    if not out:
        return "No matching bookmarks found."
    return f"Bookmarks ({len(out)}):\n" + "\n".join(out[:15])


@function_tool()
async def mark_bookmark_read(bookmark_id: int, is_read: bool = True) -> str:
    """Mark a bookmark as read (or unread when is_read=False)."""
    _ensure_table()
    bid = int(bookmark_id)
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute(
            "UPDATE bookmarks SET is_read = ? WHERE id = ?",
            (1 if is_read else 0, bid),
        )
        updated = cur.rowcount
    if not updated:
        return f"Bookmark #{bid} not found."
    return f"Bookmark #{bid} marked as {'read' if is_read else 'unread'}."


@function_tool()
async def delete_bookmark(bookmark_id: int) -> str:
    """Delete a saved bookmark by ID."""
    _ensure_table()
    bid = int(bookmark_id)
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute("DELETE FROM bookmarks WHERE id = ?", (bid,))
        deleted = cur.rowcount
    if not deleted:
        return f"Bookmark #{bid} not found."
    log_action("voice", "delete_bookmark", {"id": bid}, "deleted")
    return f"Deleted bookmark #{bid}."
