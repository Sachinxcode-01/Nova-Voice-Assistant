"""Hybrid long-term cognitive memory for Nova (`remember_fact`, `forget_fact`, `recall_facts`).

Enhances existing SQLite memory (`nova.db`) without duplicating systems:
- Semantic, preference, project, and contextual categories + confidence scores (`memory_meta`)
- Automatic near-duplicate deduplication & contradiction detection
- Personal knowledge graph edges (`memory_graph`: subject → relation → object)
- Temporary/incognito conversation mode & configurable retention cleanup
- Fernet-encrypted (PBKDF2-HMAC-SHA256) export/import bundles for Windows ↔ Android sync
- Guest-speaker privacy shield & secret blocking (passwords, OTPs, API keys never saved)
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, looks_secret, redact

_MAX_FACTS = 200
_VAGUE_FACT_WORDS = frozenset(
    {"it", "that", "this", "something", "stuff", "thing", "ye", "yeh", "wo", "woh", "idu", "adu"}
)
_STOPWORDS = frozenset(
    {"the", "a", "an", "is", "are", "was", "my", "mera", "meri", "mere", "in", "on", "at", "to", "for", "of", "i"}
)
_TEMPORARY_MODE = False

_SUBJECT_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*my\s+([a-z][a-z0-9 _-]{1,30}?)\s+is\s+(.+)$", re.IGNORECASE),
    re.compile(r"^\s*i\s+(live\s+in|work\s+at|prefer|use|like)\s+(.+)$", re.IGNORECASE),
    re.compile(r"^\s*project\s+([a-z0-9_-]{1,30})\s+(uses|is)\s+(.+)$", re.IGNORECASE),
    re.compile(r"^\s*mer[aei]\s+([a-z]{2,24})\s+(.+?)\s+hai$", re.IGNORECASE),
)


def _ensure_tables() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_meta (
                fact_id INTEGER PRIMARY KEY,
                category TEXT DEFAULT 'semantic',
                project TEXT DEFAULT '',
                confidence REAL DEFAULT 0.85,
                access_count INTEGER DEFAULT 0,
                expires_ts REAL DEFAULT 0.0
            );
            CREATE TABLE IF NOT EXISTS memory_graph (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                relation TEXT NOT NULL,
                object TEXT NOT NULL,
                project TEXT DEFAULT '',
                confidence REAL DEFAULT 0.85,
                updated_ts REAL NOT NULL,
                UNIQUE(subject, relation, object, project)
            );
            """
        )


def _tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9\u0900-\u097F\u0C80-\u0CFF]+", (text or "").lower())
        if len(t) >= 2 and t not in _STOPWORDS
    }


def _jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def _extract_subject_value(text: str) -> tuple[str, str] | None:
    for pat in _SUBJECT_VALUE_PATTERNS:
        m = pat.match((text or "").strip().rstrip(".!?"))
        if not m:
            continue
        if len(m.groups()) == 3:
            subj = f"project {m.group(1)} {m.group(2)}".lower().strip()
            val = m.group(3).lower().strip()
        else:
            subj = re.sub(r"\s+", " ", m.group(1).lower().strip())
            val = re.sub(r"\s+", " ", m.group(2).lower().strip())
        if subj and val:
            return subj, val
    return None


def _infer_category(text: str, project: str = "") -> str:
    low = (text or "").lower()
    if project.strip():
        return "project"
    if any(k in low for k in ("prefer", "favorite", "favourite", "like ", "dislike", "hate ", "pasand")):
        return "preference"
    if any(k in low for k in ("project ", "repo ", "deadline", "sprint", "branch")):
        return "project"
    return "semantic"


def _default_expires_ts() -> float:
    raw = os.getenv("NOVA_MEMORY_RETENTION_DAYS", "0").strip()
    try:
        days = float(raw)
    except ValueError:
        return 0.0
    return (time.time() + days * 86400.0) if days > 0 else 0.0


def is_temporary_memory_mode() -> bool:
    return _TEMPORARY_MODE


@function_tool()
async def set_temporary_memory_mode(enabled: bool = True) -> str:
    """Turn temporary/incognito conversation mode on or off (stops saving new persistent memories)."""
    global _TEMPORARY_MODE
    _TEMPORARY_MODE = bool(enabled)
    log_action("memory", "temporary_mode", {"enabled": _TEMPORARY_MODE}, "updated")
    if _TEMPORARY_MODE:
        return "Temporary conversation mode ON — I won't save new personal facts or graph edges until turned off."
    return "Temporary conversation mode OFF — normal memory saving is back on."


def prune_expired_memories(retention_days: float = 0.0) -> int:
    """Remove expired memories based on per-fact expires_ts or explicit retention_days."""
    _ensure_tables()
    now = time.time()
    removed = 0
    with _LOCK, contextlib.closing(connect()) as con, con:
        rows = con.execute(
            "SELECT m.id, m.ts, COALESCE(mm.expires_ts, 0) "
            "FROM memory m LEFT JOIN memory_meta mm ON mm.fact_id = m.id"
        ).fetchall()
        cutoff = (now - retention_days * 86400.0) if retention_days > 0 else 0.0
        drop_ids = [
            int(mid)
            for mid, ts, exp in rows
            if (exp and 0 < float(exp) <= now) or (cutoff > 0 and float(ts or 0) < cutoff)
        ]
        if drop_ids:
            placeholders = ",".join("?" for _ in drop_ids)
            con.execute(f"DELETE FROM memory WHERE id IN ({placeholders})", drop_ids)
            con.execute(f"DELETE FROM memory_meta WHERE fact_id IN ({placeholders})", drop_ids)
            removed = len(drop_ids)
    return removed


@function_tool()
async def remember_fact(
    fact: str,
    replace_keyword: str = "",
    project: str = "",
    confidence: float = 0.85,
) -> str:
    """Save a personal fact or preference with deduplication, contradiction check, and confidence.

    When correcting a wrong/outdated memory (e.g. "no, remember that..."), pass
    `replace_keyword` so the old matching fact is replaced atomically.
    """
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("saving personal memory")
    if _TEMPORARY_MODE:
        return "Temporary conversation mode is ON — I didn't save that persistently."
    clean = re.sub(r"\s+", " ", (fact or "")).strip()[:300]
    if not clean or clean.lower().rstrip(".!?") in _VAGUE_FACT_WORDS or len(clean) < 4:
        return "❌ Kya specific baat yaad rakhni hai? Thoda context, naam ya date ke saath bata do."
    if looks_secret(clean):
        return "🔒 Password, OTP ya API key main save nahi karta. Unhe password manager mein rakho."

    _ensure_tables()
    old_kw = re.sub(r"\s+", " ", (replace_keyword or "")).strip()
    proj = re.sub(r"\s+", " ", (project or "")).strip()[:60]
    conf = max(0.1, min(1.0, float(confidence or 0.85)))
    category = _infer_category(clean, proj)
    expires_ts = _default_expires_ts()
    new_sv = _extract_subject_value(clean)
    replaced = 0
    deduped = False
    contradiction = ""
    now = time.time()

    with _LOCK, contextlib.closing(connect()) as con, con:
        if old_kw:
            ids = [
                r[0]
                for r in con.execute(
                    "SELECT id FROM memory WHERE fact LIKE ?", (f"%{old_kw}%",)
                ).fetchall()
            ]
            if ids:
                ph = ",".join("?" for _ in ids)
                replaced = con.execute(f"DELETE FROM memory WHERE id IN ({ph})", ids).rowcount or 0
                con.execute(f"DELETE FROM memory_meta WHERE fact_id IN ({ph})", ids)

        existing_rows = con.execute("SELECT id, fact FROM memory ORDER BY id DESC").fetchall()
        for eid, efact in existing_rows:
            efact_s = str(efact or "")
            if _jaccard(clean, efact_s) >= 0.8:
                deduped = True
                con.execute("UPDATE memory SET ts = ? WHERE id = ?", (now, int(eid)))
                con.execute(
                    "INSERT INTO memory_meta (fact_id, category, project, confidence, access_count, expires_ts) "
                    "VALUES (?, ?, ?, ?, 1, ?) "
                    "ON CONFLICT(fact_id) DO UPDATE SET "
                    "confidence = MIN(1.0, MAX(confidence, excluded.confidence) + 0.05), "
                    "project = CASE WHEN excluded.project != '' THEN excluded.project ELSE project END, "
                    "expires_ts = excluded.expires_ts",
                    (int(eid), category, proj, conf, expires_ts),
                )
                break
            if new_sv is not None:
                old_sv = _extract_subject_value(efact_s)
                if old_sv is not None and old_sv[0] == new_sv[0] and old_sv[1] != new_sv[1]:
                    contradiction = efact_s

        if not deduped:
            cur = con.execute(
                "INSERT OR IGNORE INTO memory (fact, ts) VALUES (?, ?)",
                (clean, now),
            )
            if cur.lastrowid:
                con.execute(
                    "INSERT OR REPLACE INTO memory_meta (fact_id, category, project, confidence, access_count, expires_ts) "
                    "VALUES (?, ?, ?, ?, 0, ?)",
                    (int(cur.lastrowid), category, proj, conf, expires_ts),
                )
            con.execute(
                "DELETE FROM memory WHERE id <= (SELECT MAX(id) - ? FROM memory)",
                (_MAX_FACTS,),
            )
            con.execute(
                "DELETE FROM memory_meta WHERE fact_id NOT IN (SELECT id FROM memory)"
            )

    log_action(
        "voice",
        "remember_fact",
        {"fact": clean, "replace_keyword": old_kw, "project": proj, "category": category},
        f"saved (replaced={replaced}, deduped={deduped}, conflict={bool(contradiction)})",
    )
    if replaced:
        return f"✅ Theek hai, purani '{old_kw}' memory update karke yaad rakh liya: {clean}"
    if deduped:
        return f"✅ Already remembered (confidence boosted): {clean}"
    if contradiction:
        return (
            f"✅ Saved: {clean}\n"
            f"⚠️ Heads up — this may conflict with an earlier memory: '{contradiction}'. "
            "Pass replace_keyword or say 'forget that ...' if the old one is outdated."
        )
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
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con, con:
        ids = [
            r[0]
            for r in con.execute(
                "SELECT id FROM memory WHERE fact LIKE ?", (f"%{clean}%",)
            ).fetchall()
        ]
        deleted = 0
        if ids:
            ph = ",".join("?" for _ in ids)
            deleted = con.execute(f"DELETE FROM memory WHERE id IN ({ph})", ids).rowcount or 0
            con.execute(f"DELETE FROM memory_meta WHERE fact_id IN ({ph})", ids)
    log_action("voice", "forget_fact", {"keyword": clean}, f"deleted={deleted}")
    if deleted:
        return f"✅ Done — '{clean}' se judi {deleted} memory hata di."
    return f"ℹ️ '{clean}' se judi koi memory nahi mili."


@function_tool()
async def recall_facts(limit: int = 25, project: str = "", query: str = "") -> str:
    """List saved long-term facts prioritized by relevance, project, confidence, and recency."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("personal memory")
    prune_expired_memories()
    _ensure_tables()
    capped = max(1, min(int(limit or 25), _MAX_FACTS))
    proj = (project or "").strip().lower()
    needle = (query or "").strip().lower()

    with _LOCK, contextlib.closing(connect()) as con, con:
        rows = con.execute(
            "SELECT m.id, m.fact, m.ts, COALESCE(mm.category, 'semantic'), "
            "COALESCE(mm.project, ''), COALESCE(mm.confidence, 0.85), COALESCE(mm.access_count, 0) "
            "FROM memory m LEFT JOIN memory_meta mm ON mm.fact_id = m.id "
            "ORDER BY m.id DESC LIMIT ?",
            (_MAX_FACTS,),
        ).fetchall()

        scored: list[tuple[float, tuple[Any, ...]]] = []
        q_tokens = _tokens(needle)
        for row in rows:
            fact_txt = str(row[1] or "")
            row_proj = str(row[4] or "").lower()
            conf = float(row[5] or 0.85)
            score = conf
            if proj and row_proj == proj:
                score += 2.0
            elif proj and proj in fact_txt.lower():
                score += 0.8
            if q_tokens:
                overlap = len(q_tokens & _tokens(fact_txt))
                if overlap == 0 and needle not in fact_txt.lower():
                    continue
                score += overlap * 1.2
            scored.append((score, row))

        scored.sort(key=lambda item: (item[0], float(item[1][2] or 0.0)), reverse=True)
        picked = [item[1] for item in scored[:capped]]
        if picked:
            ids = [int(r[0]) for r in picked]
            ph = ",".join("?" for _ in ids)
            con.execute(
                f"UPDATE memory_meta SET access_count = access_count + 1 WHERE fact_id IN ({ph})",
                ids,
            )

    if not picked:
        return "📭 Abhi koi long-term memory saved nahi hai."
    lines: list[str] = []
    for i, (_mid, fact, ts, cat, row_proj, conf, _acc) in enumerate(picked, 1):
        date_tag = ""
        if ts:
            try:
                date_tag = f" ({datetime.fromtimestamp(float(ts)).strftime('%Y-%m-%d')})"
            except (OSError, OverflowError, ValueError, TypeError):
                date_tag = ""
        meta_bits = [cat]
        if row_proj:
            meta_bits.append(f"project:{row_proj}")
        lines.append(f"{i}. {fact}{date_tag} [{', '.join(meta_bits)}, conf={conf:.2f}]")
    return (
        "🧠 Meri yaad mein ye baatein hain:\n"
        + "\n".join(lines)
        + "\n(Kuch purana ya galat lage to 'forget that <keyword>' ya 'no, remember that...' bol dena.)"
    )


def get_memory_facts(limit: int = 20) -> list[str]:
    """Internal helper for prompt injection / morning brief."""
    prune_expired_memories()
    capped = max(1, min(int(limit or 20), _MAX_FACTS))
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT fact FROM memory ORDER BY id DESC LIMIT ?", (capped,)
        ).fetchall()
    return [row[0] for row in rows]


@function_tool()
async def save_knowledge_relation(
    subject: str,
    relation: str,
    obj: str,
    project: str = "",
) -> str:
    """Save a personal knowledge graph edge: subject -> relation -> object."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("saving knowledge graph memory")
    if _TEMPORARY_MODE:
        return "Temporary conversation mode is ON — knowledge graph edge not saved."
    s = re.sub(r"\s+", " ", (subject or "")).strip()[:80]
    r = re.sub(r"\s+", " ", (relation or "")).strip().lower()[:60]
    o = re.sub(r"\s+", " ", (obj or "")).strip()[:120]
    p = re.sub(r"\s+", " ", (project or "")).strip()[:60]
    if not (s and r and o):
        return "Provide subject, relation, and object to save a knowledge graph link."
    if looks_secret(s) or looks_secret(r) or looks_secret(o):
        return "🔒 Secrets, passwords, and OTPs cannot be stored in the knowledge graph."
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT INTO memory_graph (subject, relation, object, project, confidence, updated_ts) "
            "VALUES (?, ?, ?, ?, 0.9, ?) "
            "ON CONFLICT(subject, relation, object, project) DO UPDATE SET "
            "confidence = MIN(1.0, confidence + 0.05), updated_ts = excluded.updated_ts",
            (s, r, o, p, time.time()),
        )
    proj_note = f" [project:{p}]" if p else ""
    return f"✅ Linked: {s} —({r})→ {o}{proj_note}"


@function_tool()
async def query_knowledge_graph(entity: str, project: str = "") -> str:
    """Look up knowledge graph relationships and matching facts for an entity or project."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("reading knowledge graph memory")
    needle = (entity or "").strip().lower()
    proj = (project or "").strip().lower()
    if not needle and not proj:
        return "Provide an entity name or project to search."
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con:
        if needle and proj:
            edges = con.execute(
                "SELECT subject, relation, object, project, confidence FROM memory_graph "
                "WHERE LOWER(project) = ? AND (LOWER(subject) LIKE ? OR LOWER(object) LIKE ? OR LOWER(relation) LIKE ?) "
                "ORDER BY updated_ts DESC LIMIT 20",
                (proj, f"%{needle}%", f"%{needle}%", f"%{needle}%"),
            ).fetchall()
        elif proj:
            edges = con.execute(
                "SELECT subject, relation, object, project, confidence FROM memory_graph "
                "WHERE LOWER(project) = ? ORDER BY updated_ts DESC LIMIT 20",
                (proj,),
            ).fetchall()
        else:
            edges = con.execute(
                "SELECT subject, relation, object, project, confidence FROM memory_graph "
                "WHERE LOWER(subject) LIKE ? OR LOWER(object) LIKE ? OR LOWER(relation) LIKE ? "
                "ORDER BY updated_ts DESC LIMIT 20",
                (f"%{needle}%", f"%{needle}%", f"%{needle}%"),
            ).fetchall()
    if not edges:
        return f"No knowledge graph links found for '{entity or project}'."
    lines = [
        f"- {s} —({r})→ {o}" + (f" [project:{p}]" if p else "") + f" (conf={float(c):.2f})"
        for s, r, o, p, c in edges
    ]
    return "Knowledge graph links:\n" + "\n".join(lines)


def _derive_fernet_key(passphrase: str, salt: bytes) -> bytes:
    dk = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 200_000, dklen=32)
    return base64.urlsafe_b64encode(dk)


def export_memory_bundle(passphrase: str) -> str:
    """Export redacted memory + knowledge graph as a Fernet-encrypted Base64 string for sync."""
    from cryptography.fernet import Fernet

    secret = (passphrase or "").strip()
    if len(secret) < 8:
        raise ValueError("Passphrase must be at least 8 characters.")
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con:
        facts = [
            {
                "fact": redact(str(r[0])),
                "ts": float(r[1] or 0.0),
                "category": str(r[2] or "semantic"),
                "project": str(r[3] or ""),
                "confidence": float(r[4] or 0.85),
            }
            for r in con.execute(
                "SELECT m.fact, m.ts, COALESCE(mm.category,'semantic'), COALESCE(mm.project,''), "
                "COALESCE(mm.confidence,0.85) FROM memory m LEFT JOIN memory_meta mm ON mm.fact_id = m.id"
            ).fetchall()
        ]
        edges = [
            {
                "subject": redact(str(r[0])),
                "relation": redact(str(r[1])),
                "object": redact(str(r[2])),
                "project": str(r[3] or ""),
                "confidence": float(r[4] or 0.85),
            }
            for r in con.execute(
                "SELECT subject, relation, object, project, confidence FROM memory_graph"
            ).fetchall()
        ]
    salt = secrets.token_bytes(16)
    token = Fernet(_derive_fernet_key(secret, salt)).encrypt(
        json.dumps({"v": 1, "facts": facts, "edges": edges}, ensure_ascii=False).encode("utf-8")
    )
    return base64.urlsafe_b64encode(salt + token).decode("ascii")


def import_memory_bundle(bundle_b64: str, passphrase: str) -> dict[str, int]:
    """Decrypt and merge a Fernet-encrypted memory sync bundle into nova.db."""
    from cryptography.fernet import Fernet, InvalidToken

    secret = (passphrase or "").strip()
    if len(secret) < 8:
        raise ValueError("Passphrase must be at least 8 characters.")
    raw = base64.urlsafe_b64decode(bundle_b64.encode("ascii"))
    if len(raw) <= 16:
        raise ValueError("Invalid encrypted memory bundle.")
    salt, token = raw[:16], raw[16:]
    try:
        plaintext = Fernet(_derive_fernet_key(secret, salt)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Wrong passphrase or corrupted memory bundle.") from exc
    data = json.loads(plaintext.decode("utf-8"))
    facts = data.get("facts") or []
    edges = data.get("edges") or []
    imported_facts = 0
    imported_edges = 0
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con, con:
        for item in facts:
            txt = str(item.get("fact") or "").strip()[:300]
            if not txt or looks_secret(txt):
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO memory (fact, ts) VALUES (?, ?)",
                (txt, float(item.get("ts") or time.time())),
            )
            if cur.lastrowid and cur.rowcount:
                imported_facts += 1
                con.execute(
                    "INSERT OR REPLACE INTO memory_meta (fact_id, category, project, confidence, access_count, expires_ts) "
                    "VALUES (?, ?, ?, ?, 0, 0.0)",
                    (
                        int(cur.lastrowid),
                        str(item.get("category") or "semantic"),
                        str(item.get("project") or ""),
                        float(item.get("confidence") or 0.85),
                    ),
                )
        for edge in edges:
            s = str(edge.get("subject") or "").strip()[:80]
            r = str(edge.get("relation") or "").strip().lower()[:60]
            o = str(edge.get("object") or "").strip()[:120]
            if not (s and r and o) or looks_secret(s) or looks_secret(o):
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO memory_graph (subject, relation, object, project, confidence, updated_ts) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    s,
                    r,
                    o,
                    str(edge.get("project") or ""),
                    float(edge.get("confidence") or 0.85),
                    time.time(),
                ),
            )
            if cur.rowcount:
                imported_edges += 1
    return {"facts": imported_facts, "edges": imported_edges}


_WORD_NUMS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
}


def _resolve_date_prefix(raw_date: str, today: datetime | None = None) -> str:
    """Normalize a date string ('YYYY-MM-DD', 'yesterday', 'two days ago', etc.) to YYYY-MM-DD."""
    s = re.sub(r"\s+", " ", (raw_date or "").strip().lower())
    if not s:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    m_dmy = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m_dmy:
        d, mo, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    base = today or datetime.now()
    if s == "today":
        return base.strftime("%Y-%m-%d")
    if s == "yesterday":
        return (base - timedelta(days=1)).strftime("%Y-%m-%d")
    m_ago = re.fullmatch(r"(\d+|one|two|three|four|five|six|seven)\s+days?\s+ago", s)
    if m_ago:
        tok = m_ago.group(1)
        days = int(tok) if tok.isdigit() else _WORD_NUMS[tok]
        return (base - timedelta(days=days)).strftime("%Y-%m-%d")
    return ""


def _search_active_memory_turns(
    query: str = "",
    date_prefix: str = "",
    limit: int = 8,
    memory_path: str | None = None,
) -> list[dict[str, str]]:
    """Search active turns in memory.json (newest first), which memory_archive does not hold yet."""
    try:
        from prompts import _read_store

        turns = _read_store(memory_path).get("turns", [])
    except Exception:
        return []
    if not isinstance(turns, list):
        return []
    q_low = (query or "").strip().lower()
    dp = (date_prefix or "").strip()
    hits: list[dict[str, str]] = []
    for t in reversed(turns):
        if not isinstance(t, dict):
            continue
        role = str(t.get("role") or "")
        if role not in ("user", "assistant"):
            continue
        content = str(t.get("content") or "").strip()
        ts = str(t.get("timestamp") or "")
        if not content:
            continue
        if q_low and q_low not in content.lower():
            continue
        if dp and not ts.startswith(dp):
            continue
        hits.append({"role": role, "content": content, "timestamp": ts})
        if len(hits) >= limit:
            break
    return hits


@function_tool()
async def recall_past_conversation(query: str = "", limit: int = 8, date: str = "") -> str:
    """Search recent active memory.json turns, archived older chats, and episodic stories by keyword and/or date.

    `date` accepts YYYY-MM-DD, DD/MM/YYYY, 'today', 'yesterday', or 'two days ago'.
    """
    from Tools.episodic_memory import episodic_memory
    from Tools.nova_store import search_memory_archive
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("past conversation memory")
    needle = re.sub(r"\s+", " ", (query or "")).strip()
    date_prefix = _resolve_date_prefix(date)
    if date.strip() and not date_prefix:
        return f"I couldn't understand the date '{date.strip()}'. Use YYYY-MM-DD, 'yesterday', or '2 days ago'."
    if not needle and not date_prefix:
        return "Tell me a keyword, topic, or date (e.g. 'yesterday', '2 days ago', or '2026-12-29') to look up."

    capped = max(1, min(int(limit or 8), 20))
    episodes = episodic_memory.search_episodes(needle, limit=min(5, capped), date_prefix=date_prefix)
    active = _search_active_memory_turns(needle, date_prefix=date_prefix, limit=capped)
    archived = search_memory_archive(needle, limit=capped, date_prefix=date_prefix)

    # Deduplicate overlapping active/archive turns while preserving newest-first order.
    seen: set[tuple[str, str, str]] = set()
    turns: list[dict[str, str]] = []
    for hit in active + archived:
        key = (hit["role"], hit.get("timestamp", "")[:19], hit["content"][:120])
        if key in seen:
            continue
        seen.add(key)
        turns.append(hit)
        if len(turns) >= capped:
            break

    if not episodes and not turns:
        if date_prefix and needle:
            return f"No saved conversation records found for '{needle}' on {date_prefix}."
        if date_prefix:
            return f"No saved conversation records found for {date_prefix}."
        return f"No saved conversation records found for '{needle}'."

    lines: list[str] = []
    if episodes:
        lines.append("Past story threads:")
        for ep in episodes:
            lines.append(
                f"- ({ep['date_str']}, {ep['status']}) {ep['topic']}: {ep['summary']}"
            )
    if turns:
        lines.append("Saved chat turns:")
        for hit in turns:
            who = "You" if hit["role"] == "user" else "Nova"
            when = hit["timestamp"][:10] if hit.get("timestamp") else "earlier"
            lines.append(f"- ({when}) {who}: {hit['content'][:180]}")
    return "\n".join(lines)
