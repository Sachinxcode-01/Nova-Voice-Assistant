"""Voice Expense & Receipt Logger stored locally in nova.db with safe CSV export."""

from __future__ import annotations

import contextlib
import csv
import math
import time
from datetime import datetime
from pathlib import Path

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action

_EXPENSE_SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'INR',
    category TEXT NOT NULL DEFAULT 'general',
    description TEXT NOT NULL DEFAULT '',
    ts REAL NOT NULL
);
"""


def _ensure_table() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(_EXPENSE_SCHEMA)


def _safe_csv_cell(val: object) -> str:
    text = str(val if val is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@function_tool()
async def log_expense(
    amount: float,
    category: str = "general",
    description: str = "",
    currency: str = "INR",
) -> str:
    """Log an expense entry locally in nova.db (supports voice notes or receipt values)."""
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return "Amount must be a valid positive number."
    if not math.isfinite(amt) or amt <= 0:
        return "Amount must be a finite positive number."
    clean_cat = (category or "general").strip().lower()[:40] or "general"
    clean_desc = (description or "").strip()[:160]
    clean_cur = (currency or "INR").strip().upper()[:8] or "INR"
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute(
            "INSERT INTO expenses (amount, currency, category, description, ts) VALUES (?, ?, ?, ?, ?)",
            (round(amt, 2), clean_cur, clean_cat, clean_desc, time.time()),
        )
        eid = int(cur.lastrowid)
    log_action("voice", "log_expense", {"id": eid, "amount": round(amt, 2), "cat": clean_cat}, "ok")
    desc_part = f" — {clean_desc}" if clean_desc else ""
    return f"Logged expense #{eid}: {clean_cur} {amt:.2f} [{clean_cat}]{desc_part}"


@function_tool()
async def expense_summary(period: str = "monthly") -> str:
    """Summarize logged expenses by category for daily, weekly, or monthly windows."""
    key = (period or "monthly").strip().lower()
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(key, 30)
    label = key if key in ("daily", "weekly", "monthly") else "monthly"
    cutoff = time.time() - days * 86400.0
    _ensure_table()
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT currency, category, SUM(amount), COUNT(*) FROM expenses "
            "WHERE ts >= ? GROUP BY currency, category ORDER BY SUM(amount) DESC",
            (cutoff,),
        ).fetchall()
        recent = con.execute(
            "SELECT id, currency, amount, category, description, ts FROM expenses "
            "WHERE ts >= ? ORDER BY ts DESC LIMIT 5",
            (cutoff,),
        ).fetchall()
    if not rows:
        return f"No expenses recorded in the last {days} day(s)."
    lines = [f"Expense Summary ({label}, last {days} day(s)):"]
    totals_by_cur: dict[str, float] = {}
    for cur, cat, total, cnt in rows:
        totals_by_cur[str(cur)] = totals_by_cur.get(str(cur), 0.0) + float(total)
        lines.append(f"- {cur} {float(total):.2f} — {cat} ({int(cnt)} item(s))")
    tot_str = ", ".join(f"{cur} {val:.2f}" for cur, val in totals_by_cur.items())
    lines.insert(1, f"Total: {tot_str}")
    if recent:
        lines.append("Recent:")
        for eid, cur, amt, cat, desc, ts in recent:
            d = datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d")
            dtxt = f" ({desc})" if desc else ""
            lines.append(f"  #{eid} [{d}] {cur} {float(amt):.2f} {cat}{dtxt}")
    return "\n".join(lines)


@function_tool()
async def export_expenses_csv(output_path: str = "") -> str:
    """Export logged expenses to a CSV file (formula-injection safe)."""
    _ensure_table()
    target = (
        Path(output_path).expanduser().resolve()
        if (output_path or "").strip()
        else (Path.cwd() / "output" / "expenses_export.csv").resolve()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, contextlib.closing(connect()) as con:
        rows = con.execute(
            "SELECT id, ts, currency, amount, category, description FROM expenses ORDER BY ts ASC"
        ).fetchall()
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "date", "currency", "amount", "category", "description"])
        for eid, ts, cur, amt, cat, desc in rows:
            date_s = datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
            writer.writerow(
                [
                    eid,
                    _safe_csv_cell(date_s),
                    _safe_csv_cell(cur),
                    f"{float(amt):.2f}",
                    _safe_csv_cell(cat),
                    _safe_csv_cell(desc),
                ]
            )
    log_action("voice", "export_expenses_csv", {"rows": len(rows)}, "ok")
    return f"Exported {len(rows)} expense(s) to {target}"


@function_tool()
async def delete_expense(expense_id: int) -> str:
    """Delete a logged expense by its numeric ID."""
    _ensure_table()
    eid = int(expense_id)
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur = con.execute("DELETE FROM expenses WHERE id = ?", (eid,))
        deleted = cur.rowcount
    if not deleted:
        return f"Expense #{eid} not found."
    log_action("voice", "delete_expense", {"id": eid}, "deleted")
    return f"Deleted expense #{eid}."
