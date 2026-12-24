"""Long-term personal fact memory (`remember_fact`, `forget_fact`, `recall_facts`).

Hinglish + English dono support karta hai — e.g. "yaad rakhna mera office Pune mein hai",
"bhool jao mera purana address". Passwords, OTPs, aur API keys kabhi save nahi karta.
"""

from __future__ import annotations

import re
import time

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, looks_secret

_MAX_FACTS = 200


@function_tool()
async def remember_fact(fact: str) -> str:
    """Save a personal fact or preference the user explicitly asked Nova to remember."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("saving personal memory")
    clean = re.sub(r"\s+", " ", (fact or "")).strip()[:300]
    if not clean:
        return "❌ Kya yaad rakhna hai, wo bata do."
    if looks_secret(clean):
        return "🔒 Password, OTP ya API key main save nahi karta. Unhe password manager mein rakho."

    with _LOCK, connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO memory (fact, ts) VALUES (?, ?)",
            (clean, time.time()),
        )
        con.execute(
            "DELETE FROM memory WHERE id <= (SELECT MAX(id) - ? FROM memory)",
            (_MAX_FACTS,),
        )
    log_action("voice", "remember_fact", {"fact": clean}, "saved")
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
    """List the facts Nova has saved in long-term memory."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("personal memory")
    capped = max(1, min(int(limit or 25), _MAX_FACTS))
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT fact FROM memory ORDER BY id DESC LIMIT ?", (capped,)
        ).fetchall()
    if not rows:
        return "📭 Abhi koi long-term memory saved nahi hai."
    lines = [f"{i}. {row[0]}" for i, row in enumerate(rows, 1)]
    return "🧠 Meri yaad mein ye baatein hain:\n" + "\n".join(lines)


def get_memory_facts(limit: int = 20) -> list[str]:
    """Internal helper for prompt injection / morning brief."""
    capped = max(1, min(int(limit or 20), _MAX_FACTS))
    with _LOCK, connect() as con:
        rows = con.execute(
            "SELECT fact FROM memory ORDER BY id DESC LIMIT ?", (capped,)
        ).fetchall()
    return [row[0] for row in rows]
