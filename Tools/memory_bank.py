"""Long-term personal fact memory (`remember_fact`, `forget_fact`, `recall_facts`).

Hinglish + English dono support karta hai — e.g. "yaad rakhna mera office Pune mein hai",
"bhool jao mera purana address". Passwords, OTPs, aur API keys kabhi save nahi karta.
"""

from __future__ import annotations

from datetime import datetime
import re
import time

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, looks_secret

_MAX_FACTS = 200
_VAGUE_FACT_WORDS = frozenset({"it", "that", "this", "something", "stuff", "thing", "ye", "yeh", "wo", "woh", "idu", "adu"})


@function_tool()
async def remember_fact(fact: str, replace_keyword: str = "") -> str:
    """Save a personal fact or preference the user explicitly asked Nova to remember.

    Include clear context, specific names, and concrete dates when available.
    When correcting a wrong/outdated memory (e.g. "no, remember that..."), pass
    `replace_keyword` so the old matching fact is replaced atomically.
    """
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("saving personal memory")
    clean = re.sub(r"\s+", " ", (fact or "")).strip()[:300]
    if not clean or clean.lower().rstrip(".!?") in _VAGUE_FACT_WORDS or len(clean) < 4:
        return "❌ Kya specific baat yaad rakhni hai? Thoda context, naam ya date ke saath bata do."
    if looks_secret(clean):
        return "🔒 Password, OTP ya API key main save nahi karta. Unhe password manager mein rakho."

    old_kw = re.sub(r"\s+", " ", (replace_keyword or "")).strip()
    replaced = 0
    with _LOCK, connect() as con:
        if old_kw:
            replaced = con.execute(
                "DELETE FROM memory WHERE fact LIKE ?", (f"%{old_kw}%",)
            ).rowcount or 0
        con.execute(
            "INSERT OR IGNORE INTO memory (fact, ts) VALUES (?, ?)",
            (clean, time.time()),
        )
        con.execute(
            "DELETE FROM memory WHERE id <= (SELECT MAX(id) - ? FROM memory)",
            (_MAX_FACTS,),
        )
    log_action(
        "voice",
        "remember_fact",
        {"fact": clean, "replace_keyword": old_kw},
        f"saved (replaced={replaced})",
    )
    if replaced:
        return f"✅ Theek hai, purani '{old_kw}' memory update karke yaad rakh liya: {clean}"
    return f"✅ Theek hai, yaad rakh liya: {clean}"


@function_tool()
async def forget_fact(keyword: str) -> str:
    """Delete remembered facts matching the given keyword or phrase."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("deleting personal memory")
    clean = (keyword or "").strip()
    if not clean:
        return "❌ Kya bhoolna hai, uska word ya phrase batao."
    with _LOCK, connect() as con:
        deleted = con.execute(
            "DELETE FROM memory WHERE fact LIKE ?", (f"%{clean}%",)
        ).rowcount
    log_action("voice", "forget_fact", {"keyword": clean}, f"deleted={deleted}")
    if deleted:
        return f"✅ Done — '{clean}' se judi {deleted} memory hata di."
    return f"ℹ️ '{clean}' se judi koi memory nahi mili."


@function_tool()
async def recall_facts(limit: int = 25) -> str:
    """List the facts Nova has saved in long-term memory with saved dates for review."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("personal memory")
    capped = max(1, min(int(limit or 25), _MAX_FACTS))
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT fact, ts FROM memory ORDER BY id DESC LIMIT ?", (capped,)
        ).fetchall()
    if not rows:
        return "📭 Abhi koi long-term memory saved nahi hai."
    lines: list[str] = []
    for i, (fact, ts) in enumerate(rows, 1):
        date_tag = ""
        if ts:
            try:
                date_tag = f" ({datetime.fromtimestamp(float(ts)).strftime('%Y-%m-%d')})"
            except (OSError, OverflowError, ValueError, TypeError):
                date_tag = ""
        lines.append(f"{i}. {fact}{date_tag}")
    return (
        "🧠 Meri yaad mein ye baatein hain:\n"
        + "\n".join(lines)
        + "\n(Kuch purana ya galat lage to 'forget that <keyword>' ya 'no, remember that...' bol dena.)"
    )


def get_memory_facts(limit: int = 20) -> list[str]:
    """Internal helper for prompt injection / morning brief."""
    capped = max(1, min(int(limit or 20), _MAX_FACTS))
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT fact FROM memory ORDER BY id DESC LIMIT ?", (capped,)
        ).fetchall()
    return [row[0] for row in rows]


@function_tool()
async def recall_past_conversation(query: str, limit: int = 8) -> str:
    """Search archived older conversations and episodic story threads by keyword."""
    from Tools.episodic_memory import episodic_memory
    from Tools.nova_store import search_memory_archive
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("past conversation memory")
    needle = re.sub(r"\s+", " ", (query or "")).strip()
    if not needle:
        return "Tell me a keyword or topic to look up from our past chats."

    capped = max(1, min(int(limit or 8), 20))
    episodes = episodic_memory.search_episodes(needle, limit=min(5, capped))
    archived = search_memory_archive(needle, limit=capped)
    if not episodes and not archived:
        return f"I didn't find anything about '{needle}' in our older chats or story threads."

    lines: list[str] = []
    if episodes:
        lines.append("Past story threads:")
        for ep in episodes:
            lines.append(
                f"- ({ep['date_str']}, {ep['status']}) {ep['topic']}: {ep['summary']}"
            )
    if archived:
        lines.append("Older chat mentions:")
        for hit in archived:
            who = "You" if hit["role"] == "user" else "Nova"
            when = hit["timestamp"][:10] if hit.get("timestamp") else "earlier"
            lines.append(f"- ({when}) {who}: {hit['content'][:180]}")
    return "\n".join(lines)
