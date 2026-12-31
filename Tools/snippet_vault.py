"""Code Snippet & Prompt Vault stored in nova.db (blocks secrets via looks_secret)."""

from __future__ import annotations

import contextlib
import re
import time

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, looks_secret, redact

_SNIPPET_SCHEMA = """
CREATE TABLE IF NOT EXISTS code_snippets (
    name TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
"""


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_SNIPPET_SCHEMA)


def _norm_key(raw: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", (raw or "").strip().lower()).strip("-")[:60]


@function_tool()
async def save_snippet(
    name: str, content: str, tags: str = "", language: str = ""
) -> str:
    """Save a reusable code snippet, command, or prompt in nova.db (rejects secrets)."""
    key = _norm_key(name)
    if not key:
        return "Snippet name cannot be empty."
    body = (content or "").strip()
    if not body:
        return "Snippet content cannot be empty."
    if looks_secret(body):
        return "Refused to save snippet: looks like it contains a secret, API key, or token."
    clean_tags = ", ".join(t.strip().lower() for t in (tags or "").split(",") if t.strip())[:120]
    clean_lang = (language or "").strip().lower()[:30]
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT OR REPLACE INTO code_snippets (name, content, tags, language, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (key, body[:8000], clean_tags, clean_lang, time.time()),
        )
    log_action("voice", "save_snippet", {"name": key, "lang": clean_lang}, "ok")
    return f"Saved snippet '{key}' ({len(body)} chars{', tags: ' + clean_tags if clean_tags else ''})."


@function_tool()
async def find_snippets(query: str = "", tag: str = "") -> str:
    """Search saved snippets by keyword or tag."""
    _ensure_table()
    q = (query or "").strip().lower()
    t = (tag or "").strip().lower()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT name, language, tags, content FROM code_snippets ORDER BY updated_at DESC"
        ).fetchall()
    matches = []
    for name, lang, tags_s, content in rows:
        hay = f"{name} {lang} {tags_s} {content}".lower()
        if q and q not in hay:
            continue
        if t and t not in str(tags_s).lower():
            continue
        matches.append((str(name), str(lang), str(tags_s), redact(str(content))))
    if not matches:
        return "No matching snippets found."
    lines = [f"Snippets ({len(matches)}):"]
    for name, lang, tags_s, content in matches[:10]:
        preview = content.replace("\n", " ")[:90]
        meta = " | ".join(p for p in (lang, tags_s) if p)
        lines.append(f"- {name}{' [' + meta + ']' if meta else ''}: {preview}")
    return "\n".join(lines)


@function_tool()
async def copy_snippet(name: str) -> str:
    """Retrieve a saved snippet by name and copy it to the clipboard when available."""
    key = _norm_key(name)
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute(
            "SELECT content FROM code_snippets WHERE name = ?", (key,)
        ).fetchone()
    if not row:
        return f"Snippet '{key}' not found."
    content = str(row[0])
    copied = False
    try:
        import pyperclip

        pyperclip.copy(content)
        copied = True
    except Exception:
        copied = False
    status = "Copied snippet to clipboard:" if copied else "Snippet content (clipboard unavailable):"
    return f"{status}\n{content}"


@function_tool()
async def delete_snippet(name: str) -> str:
    """Delete a saved snippet by name."""
    key = _norm_key(name)
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute("DELETE FROM code_snippets WHERE name = ?", (key,))
        deleted = cur.rowcount
    if not deleted:
        return f"Snippet '{key}' not found."
    log_action("voice", "delete_snippet", {"name": key}, "deleted")
    return f"Deleted snippet '{key}'."
