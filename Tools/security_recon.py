"""Authorized security recon helper for Nova (strict scope leash).

Sirf wahi host check karta hai jo active program ke `in_scope` list mein ho
aur `out_of_scope` mein na ho. Deep active scan hamesha confirmation maangta hai.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import re
import socket
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from livekit.agents import function_tool

from Tools.nova_store import get_data_dir, log_action, wrap_untrusted

_DIR = get_data_dir() / "recon"
_STATE_FILE = _DIR / "_state.json"

_SEC_HEADERS = (
    "content-security-policy",
    "strict-transport-security",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
)

_SENSITIVE_PATHS = (
    "/.git/config",
    "/.env",
    "/server-status",
    "/.well-known/security.txt",
)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", (name or "").lower()).strip("-")[:60] or "program"


def _program_path(program: str) -> Path:
    _DIR.mkdir(parents=True, exist_ok=True)
    return _DIR / f"{_slug(program)}.json"


def _active_program() -> str | None:
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8")).get("active")
    except (OSError, ValueError):
        return None


def _load_session(program: str | None = None) -> dict[str, Any] | None:
    name = program or _active_program()
    if not name:
        return None
    path = _program_path(name)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save_session(session: dict[str, Any]) -> None:
    _DIR.mkdir(parents=True, exist_ok=True)
    _program_path(session["program"]).write_text(json.dumps(session, indent=2), encoding="utf-8")
    _STATE_FILE.write_text(json.dumps({"active": session["program"]}), encoding="utf-8")


def _extract_host(target: str) -> str:
    raw = (target or "").strip().lower()
    if "://" not in raw:
        raw = f"https://{raw}"
    return (urlsplit(raw).hostname or "").strip(".")


def is_in_scope(host: str, session: dict[str, Any]) -> bool:
    """True only if host matches in_scope and does NOT match out_of_scope."""
    clean = _extract_host(host)
    if not clean:
        return False
    out_scope = [s.lower().strip() for s in session.get("out_of_scope", []) if s.strip()]
    for pattern in out_scope:
        if fnmatch.fnmatch(clean, pattern) or clean == pattern.lstrip("*."):
            return False
    in_scope = [s.lower().strip() for s in session.get("in_scope", []) if s.strip()]
    return any(
        fnmatch.fnmatch(clean, pattern) or clean == pattern.lstrip("*.")
        for pattern in in_scope
    )


@function_tool()
async def recon_scope(
    action: str = "show",
    program: str = "",
    in_scope: str = "",
    out_of_scope: str = "",
) -> str:
    """Manage authorized recon scope (action: 'set', 'show', 'list')."""
    act = (action or "show").strip().lower()
    if act == "list":
        _DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(p.stem for p in _DIR.glob("*.json") if p.name != "_state.json")
        return "🎯 Saved programs: " + (", ".join(files) if files else "(none)")

    if act == "set":
        prog = (program or "").strip()
        inc = [x.strip() for x in (in_scope or "").split(",") if x.strip()]
        exc = [x.strip() for x in (out_of_scope or "").split(",") if x.strip()]
        if not prog or not inc:
            return "❌ Program name aur kam se kam ek in_scope domain do."
        session = _load_session(prog) or {"program": prog, "findings": []}
        session.update(
            {
                "program": prog,
                "in_scope": inc,
                "out_of_scope": exc,
                "updated_at": datetime.now().isoformat(),
            }
        )
        _save_session(session)
        return f"✅ Scope set for '{prog}' | in: {', '.join(inc)}" + (
            f" | out: {', '.join(exc)}" if exc else ""
        )

    session = _load_session(program or None)
    if not session:
        return "ℹ️ Koi active scope set nahi hai. Pehle recon_scope(action='set', ...) call karo."
    return json.dumps(
        {
            "program": session["program"],
            "in_scope": session.get("in_scope", []),
            "out_of_scope": session.get("out_of_scope", []),
            "findings_count": len(session.get("findings", [])),
        },
        indent=2,
    )


@function_tool()
async def recon_scan(target: str, deep: bool = False) -> str:
    """Run light authorized recon (DNS + security headers) on ONE in-scope host."""
    session = _load_session()
    if not session:
        return "🛑 Koi active authorized scope nahi hai. Pehle recon_scope se scope set karo."
    host = _extract_host(target)
    if not is_in_scope(host, session):
        return f"🛑 BLOCKED: '{host}' active program '{session['program']}' ke in-scope list mein nahi hai."

    if deep:
        from safety_gate import guard_action

        blocked = await guard_action(
            "recon_scan", f"Run active sensitive-path probes on authorized host {host}?"
        )
        if blocked:
            return blocked

    result: dict[str, Any] = {"host": host, "dns_ip": None, "missing_headers": [], "probes": []}
    try:
        result["dns_ip"] = socket.gethostbyname(host)
    except OSError as exc:
        result["dns_error"] = str(exc)

    try:
        resp = await asyncio.to_thread(httpx.get, f"https://{host}", timeout=10, follow_redirects=True)
        result["status"] = resp.status_code
        lower_headers = {k.lower(): v for k, v in resp.headers.items()}
        missing = [h for h in _SEC_HEADERS if h not in lower_headers]
        result["missing_headers"] = missing
        if missing:
            session.setdefault("findings", []).append(
                {
                    "ts": datetime.now().isoformat(),
                    "host": host,
                    "title": f"Missing security headers ({', '.join(missing)})",
                    "severity": "low",
                }
            )
    except Exception as exc:
        result["http_error"] = type(exc).__name__

    if deep:
        for path in _SENSITIVE_PATHS:
            try:
                probe = await asyncio.to_thread(httpx.get, f"https://{host}{path}", timeout=8, follow_redirects=False)
                if probe.status_code == 200:
                    result["probes"].append({"path": path, "status": probe.status_code})
                    session.setdefault("findings", []).append(
                        {
                            "ts": datetime.now().isoformat(),
                            "host": host,
                            "title": f"Exposed path {path} (HTTP 200)",
                            "severity": "medium",
                        }
                    )
            except Exception:
                continue

    _save_session(session)
    log_action("voice", "recon_scan", {"host": host, "deep": deep}, f"status={result.get('status')}")
    return wrap_untrusted("security recon", result)


@function_tool()
async def recon_report() -> str:
    """Write a local Markdown report for the active recon session (not submitted)."""
    session = _load_session()
    if not session:
        return "ℹ️ Koi active recon session nahi hai."
    report_path = _DIR / f"{_slug(session['program'])}-report.md"
    findings = session.get("findings", [])
    lines = [
        f"# Security Recon Report — {session['program']}",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"In scope: {', '.join(session.get('in_scope', []))}",
        "",
        "## Findings",
    ]
    if not findings:
        lines.append("- No findings recorded yet.")
    else:
        for f in findings:
            lines.append(f"- **[{f.get('severity', 'info').upper()}]** `{f.get('host')}` — {f.get('title')}")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"📄 Report save ho gaya: {report_path}"
