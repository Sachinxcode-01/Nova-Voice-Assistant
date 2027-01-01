"""Gmail tool for Nova: read unread inbox (IMAP), draft-then-confirm, and send (SMTP).

Supports either `GMAIL_ADDRESS` / `GMAIL_APP_PASSWORD` or `GMAIL_ID` / `APP_PASS`.
`draft_email` kabhi apne aap send nahi karta — user ke 'yes' / 'haan bhej do' bolne
ke baad hi `confirm_pending_draft(True)` se mail jaata hai.
"""

from __future__ import annotations

import asyncio
import email
import imaplib
import logging
import os
import re
import smtplib
import time
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import parseaddr
from typing import Any, Optional

from livekit.agents import function_tool

from Tools.nova_store import log_action, wrap_untrusted

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\Z")
_DRAFT_TTL_S = 180.0
_PENDING_DRAFT: dict[str, Any] = {}


def validate_email(addr: str) -> bool:
    """Validate basic email address format."""
    return _EMAIL_RE.fullmatch((addr or "").strip()) is not None


def has_gmail_creds() -> bool:
    """True when Gmail IMAP/SMTP credentials are configured in the environment."""
    addr = (os.getenv("GMAIL_ADDRESS") or os.getenv("GMAIL_ID") or "").strip()
    pw = (os.getenv("GMAIL_APP_PASSWORD") or os.getenv("APP_PASS") or "").replace(" ", "").strip()
    return bool(addr and pw)


def _gmail_creds() -> tuple[str, str]:
    addr = (os.getenv("GMAIL_ADDRESS") or os.getenv("GMAIL_ID") or "").strip()
    pw = (os.getenv("GMAIL_APP_PASSWORD") or os.getenv("APP_PASS") or "").replace(" ", "").strip()
    if not addr or not pw:
        raise RuntimeError(
            "Gmail credentials missing — .env mein GMAIL_ADDRESS/GMAIL_APP_PASSWORD (ya GMAIL_ID/APP_PASS) set karo."
        )
    return addr, pw


def _decode_header_text(raw: str | None) -> str:
    return str(make_header(decode_header(raw or ""))).strip()


def _extract_preview(msg: email.message.Message, limit: int = 280) -> str:
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            raw = part.get_payload(decode=True) or b""
            body = raw.decode(part.get_content_charset() or "utf-8", "replace")
            return re.sub(r"\s+", " ", body).strip()[:limit]
    return ""


def fetch_unread_gmail(limit: int = 5) -> dict[str, Any]:
    """Read-only fetch of unread Gmail messages (nothing marked as read)."""
    addr, pw = _gmail_creds()
    capped = max(1, min(int(limit or 5), 10))
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=20) as imap:
        imap.login(addr, pw)
        imap.select("INBOX", readonly=True)
        _, data = imap.search(None, "UNSEEN")
        ids = data[0].split() if data and data[0] else []
        messages = []
        for mid in reversed(ids[-capped:]):
            _, fetched = imap.fetch(mid, "(BODY.PEEK[])")
            raw_bytes = fetched[0][1] if fetched and isinstance(fetched[0], tuple) else b""
            if not raw_bytes:
                continue
            msg = email.message_from_bytes(raw_bytes)
            messages.append(
                {
                    "id": mid.decode("ascii", "ignore") if isinstance(mid, bytes) else str(mid),
                    "from": _decode_header_text(msg.get("From")),
                    "subject": _decode_header_text(msg.get("Subject")) or "(no subject)",
                    "date": str(msg.get("Date", "")),
                    "preview": _extract_preview(msg),
                }
            )
    return {"unread_total": len(ids), "messages": messages}


@function_tool()
async def check_email(limit: int = 5) -> str:
    """Read latest unread Gmail messages (read-only, nothing marked as read)."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("Gmail inbox")
    try:
        data = await asyncio.to_thread(fetch_unread_gmail, limit)
        if not data["messages"]:
            return "📭 Koi unread email nahi hai — inbox clean hai!"
        return wrap_untrusted("Gmail inbox", data)
    except Exception as exc:
        return f"❌ Gmail check nahi ho paya: {exc}"


@function_tool()
async def draft_email(to_email: str, subject: str, message: str) -> str:
    """Prepare an email draft without sending it. User must say yes/confirm first."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("email drafts")
    raw_to = (to_email or "").strip()
    if raw_to.lower() in ("me", "myself", "self", "khud", "mujhe"):
        try:
            raw_to = _gmail_creds()[0]
        except Exception as exc:
            return f"❌ {exc}"
    addr = parseaddr(raw_to)[1]
    if not validate_email(addr):
        return f"❌ Valid email address nahi mila: '{to_email}'."
    subj = (subject or "").strip() or "(no subject)"
    body = (message or "").strip()
    if not body:
        return "❌ Email body khaali hai."

    _PENDING_DRAFT.clear()
    _PENDING_DRAFT.update({"ts": time.time(), "to": addr, "subject": subj, "body": body})
    log_action("voice", "draft_email", {"to": addr, "subject": subj}, "drafted")
    return (
        f"📝 Draft ready hai (abhi send NAHI hua):\n"
        f"To: {addr}\nSubject: {subj}\nMessage: {body}\n"
        f"Bhejne ke liye 'yes' ya 'haan bhej do' bolo, cancel karne ke liye 'no'."
    )


def has_pending_draft() -> bool:
    if not _PENDING_DRAFT:
        return False
    if time.time() - float(_PENDING_DRAFT.get("ts", 0.0)) > _DRAFT_TTL_S:
        _PENDING_DRAFT.clear()
        return False
    return True


def confirm_pending_draft(approved: bool) -> str:
    """Send or discard the currently drafted email."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("confirming or sending email drafts")
    if not has_pending_draft():
        return "ℹ️ Koi pending email draft nahi hai."
    draft = dict(_PENDING_DRAFT)
    _PENDING_DRAFT.clear()
    if not approved:
        return "🗑️ Email draft cancel kar diya."
    try:
        sender, pw = _gmail_creds()
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = draft["to"]
        msg["Subject"] = draft["subject"]
        msg.set_content(draft["body"])
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=25) as smtp:
            smtp.login(sender, pw)
            smtp.send_message(msg)
        log_action("voice", "send_draft_email", {"to": draft["to"], "subject": draft["subject"]}, "sent")
        return f"✅ Email send ho gaya: {draft['to']}"
    except Exception as exc:
        return f"❌ Email send nahi hua: {exc}"


@function_tool()
async def send_email(
    to_email: str,
    subject: str,
    message: str,
    cc_email: Optional[str] = None,
) -> str:
    """Send an email via Gmail SMTP after safety confirmation."""
    from Tools.voice_id import guest_guard_message, is_guest_blocked

    if is_guest_blocked():
        return guest_guard_message("sending email")
    try:
        from safety_gate import guard_action

        blocked = await guard_action("send_email", f"Send email to {to_email}: {subject}")
        if blocked:
            return blocked

        if not validate_email(to_email):
            return f"❌ Invalid recipient email: {to_email}"
        if cc_email and not validate_email(cc_email):
            return f"❌ Invalid CC email: {cc_email}"

        gmail_id, app_pass = _gmail_creds()

        def _send_sync() -> list[str]:
            msg = MIMEMultipart()
            msg["From"] = gmail_id
            msg["To"] = to_email
            msg["Subject"] = subject
            if cc_email:
                msg["Cc"] = cc_email
            msg.attach(MIMEText(message, "plain"))
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=25) as server:
                server.starttls()
                server.login(gmail_id, app_pass)
                recipients = [to_email] + ([cc_email] if cc_email else [])
                server.sendmail(gmail_id, recipients, msg.as_string())
                return recipients

        recipients = await asyncio.to_thread(_send_sync)
        log_action("voice", "send_email", {"to": to_email, "subject": subject}, "sent")
        return f"✅ Email send ho gaya: {', '.join(recipients)}"
    except Exception as exc:
        logger.error("Email send failed: %s", exc)
        return f"❌ Email bhejne mein error: {exc}"
