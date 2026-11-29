"""
platform_inbox_forward.py — mail to info@ reaches a person (2026-11-28).

info@mysolutionist.app is the address every customer sees (platform_addresses
.public_contact_email: the site, the legal pages, SMS HELP, the reply-to on
the platform's emails). Mail to it was routed (SES inbound -> email_sender ->
platform_emails, Mission Control's inbox) but nobody was told: on
2026-11-28, 32 of its 47 messages were unread, and two new emails promise
"a person reads it". The M-11 review made that a must-fix.

So each message to a customer-facing platform address (FORWARD_LOCALS: info,
support, billing) that lands in the inbox is also emailed, once, to:
  · the owner's own mailbox: SUPPORT_FORWARD_TO when set (comma separated),
    else platform_addresses.FOUNDER_FALLBACK_EMAIL. Private: a customer
    never sees it, and it is a mailbox a person reads;
  · every active person on the support team (support_team, from the support
    desk's team list; read leniently, so before that table exists the owner
    alone hears).

The copy opens with "Reply from Mission Control so it comes from info@ and
stays on the ticket" and a link (M-11 re-check D5, the same line as the
support team's new-ticket alert in #2147). Its Reply-To is info@, so an
emailed reply never shows the replier's own mailbox (Kevin's Gmail), which
#2152 hides everywhere else; such a reply lands back in Mission Control's
inbox. The message stays in Mission Control's inbox as before.

Never a loop: no copy goes to a FORWARD_LOCALS address at the inbound domain;
nothing our own domain sent, a bounce or an auto-sender is copied; a subject
carrying a copy's tag ("Re: [info@] ...") is never copied again; and mail
from one of the people we copy (a reply that landed at info@) isn't either.
Exactly once per message: Resend's idempotency key is the message's id (or
the stored row's) plus the recipient, so a retried inbound webhook can't send
a second copy. Never in the way: it runs after the message is stored, in the
background, and any failure only logs.

PLATFORM_INBOX_FORWARD=off stops it with no deploy.
"""
from __future__ import annotations

import asyncio
import html as _html
import logging
import os
from typing import Any, Dict, List, Optional

import httpx

import platform_addresses

logger = logging.getLogger("platform_inbox_forward")

FORWARD_LOCALS = ("info", "support", "billing")
_AUTO_SENDERS = ("noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "bounce", "bounces")
_PLATFORM_DOMAIN = "mysolutionist.app"
# The first line of every copy (M-11 re-check D5): the same sentence and link
# as the support team's new-ticket alert (support_heard, #2147).
REPLY_LINE = "Reply from Mission Control so it comes from info@ and stays on the ticket"
MISSION_CONTROL_URL = "https://system.mysolutionist.app/?view=platform-support"
_TASKS: set = set()
_BODY_CAP = 20_000


def enabled() -> bool:
    return (os.environ.get("PLATFORM_INBOX_FORWARD") or "on").strip().lower() not in ("off", "0", "false", "no")


def _inbound_domain() -> str:
    return (os.environ.get("INBOUND_EMAIL_DOMAIN") or "").strip().lower()


def _local_of(addr: str) -> str:
    return (addr or "").strip().lower().partition("@")[0]


def _domain_of(addr: str) -> str:
    return (addr or "").strip().lower().partition("@")[2]


def _ours(addr: str) -> bool:
    """An address at our own domains (the inbound domain, mysolutionist.app)."""
    dom = _domain_of(addr)
    return bool(dom) and dom in {d for d in (_inbound_domain(), _PLATFORM_DOMAIN) if d}


def should_forward(to_address: str, from_email: str, subject: str = "") -> bool:
    """A message to info@/support@/billing@ from a person outside our domain."""
    if not enabled():
        return False
    if _local_of(to_address) not in FORWARD_LOCALS:
        return False
    sender = (from_email or "").strip().lower()
    if "@" not in sender or _ours(sender):
        return False
    if _local_of(sender) in _AUTO_SENDERS:
        return False
    # a copy coming back ("Re: [info@] ...", "Fwd: [support@] ..."): never again
    if any(f"[{local}@]" in (subject or "").lower() for local in FORWARD_LOCALS):
        return False
    return True


def owner_mailboxes() -> List[str]:
    import platform_addresses
    raw = (os.environ.get("SUPPORT_FORWARD_TO") or "").strip()
    found = [e.strip().lower() for e in raw.split(",") if "@" in e] if raw else []
    return found or [platform_addresses.FOUNDER_FALLBACK_EMAIL.lower()]


async def _team(client: httpx.AsyncClient) -> List[str]:
    """Active support people, leniently: [] while support_team isn't there."""
    import email_sender
    try:
        rows = await email_sender._sb_get(client, "/support_team?active=eq.true&select=email&order=created_at.asc")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[inbox-forward] team read failed: {type(e).__name__}")
        return []
    if not isinstance(rows, list):
        return []
    return [str(r.get("email") or "").strip().lower() for r in rows if "@" in str(r.get("email") or "")]


async def recipients(client: httpx.AsyncClient) -> List[str]:
    out: List[str] = []
    for addr in owner_mailboxes() + await _team(client):
        # never back into a forwarded address: that would loop
        if _ours(addr) and _local_of(addr) in FORWARD_LOCALS:
            continue
        if addr not in out:
            out.append(addr)
    return out


def _copy(parsed: Dict[str, Any], to_address: str) -> Dict[str, str]:
    local = _local_of(to_address)
    who = (parsed.get("from_name") or "").strip()
    sender = (parsed.get("from_email") or "").strip()
    subject = (parsed.get("subject") or "").strip() or "(no subject)"
    text = (parsed.get("raw_text") or parsed.get("body") or "").strip()[:_BODY_CAP]
    # Everything the writer controls is escaped: a display name like
    # '<a href="https://evil">Kevin</a>' must not become a link in mail
    # that comes from our own domain.
    by = f"{_html.escape(who)} &lt;{_html.escape(sender)}&gt;" if who else _html.escape(sender)
    body = (
        '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;color:#222;padding:20px;'
        'max-width:640px;margin:0 auto;background:#fff;line-height:1.6;">'
        f'<p style="font-size:14px;font-weight:600;margin:0 0 4px;">{REPLY_LINE}</p>'
        f'<p style="margin:0 0 18px;"><a href="{MISSION_CONTROL_URL}" style="color:#1D63E6;font-weight:600;">'
        'Open Mission Control</a></p>'
        f'<p style="font-size:13px;color:#666;margin:0 0 4px;">New mail to {local}@ from</p>'
        f'<p style="font-size:16px;font-weight:600;margin:0 0 14px;">{_html.escape(who) + " · " if who else ""}'
        f'<a href="mailto:{_html.escape(sender)}">{_html.escape(sender)}</a></p>'
        f'<p style="font-size:15px;font-weight:600;margin:0 0 8px;">{_html.escape(subject)}</p>'
        '<div style="white-space:pre-wrap;font-size:14px;padding:14px;background:#f5f5f7;border-radius:8px;">'
        f'{_html.escape(text) or "(no text)"}</div>'
        f'<p style="font-size:13px;color:#666;margin-top:16px;">From {by}. Replying to this email goes to info@, '
        'not to them: answer in Mission Control.</p>'
        '</body></html>')
    return {"subject": f"[{local}@] {subject}"[:240], "body": body}


async def forward(parsed: Dict[str, Any], to_address: str, row_id: Optional[str]) -> int:
    """Send the copies; returns how many went. Never raises."""
    try:
        from email_sender import send_via_resend
        mail = _copy(parsed, to_address)
        key_base = (parsed.get("message_id") or row_id or "").strip()
        sent = 0
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            people = await recipients(client)
        if (parsed.get("from_email") or "").strip().lower() in people:
            # one of the people we copy wrote it (a reply that landed at
            # info@): it is in the inbox; copying it back would loop
            logger.info(f"[inbox-forward] row={row_id} from a recipient, not copied")
            return 0
        for to in people:
            try:
                await send_via_resend(
                    to_email=to, to_name=None,
                    from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
                    from_name="Solutionist inbox",
                    subject=mail["subject"], body=mail["body"],
                    # info@, never the writer: an emailed reply from a copy would
                    # show the replier's own mailbox (Kevin's Gmail), which #2152
                    # hides everywhere else (M-11 re-check D5). It lands back in
                    # Mission Control's inbox, and the guard above never copies it.
                    reply_to=platform_addresses.public_contact_email(),
                    idempotency_key=(f"inbox-forward/{key_base}/{to}"[:250] if key_base else None),
                )
                sent += 1
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[inbox-forward] send failed: {type(e).__name__}: {str(e)[:120]}")
        logger.info(f"[inbox-forward] {to_address.partition('@')[0]}@ row={row_id} copies={sent}/{len(people)}")
        return sent
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[inbox-forward] failed: {type(e).__name__}: {str(e)[:120]}")
        return 0


def schedule(parsed: Dict[str, Any], to_address: str, row_id: Optional[str]) -> bool:
    """After a message is stored: forward it in the background when it should
    be. Returns whether a forward was started."""
    if not row_id or not should_forward(to_address, parsed.get("from_email") or "", parsed.get("subject") or ""):
        return False
    try:
        task = asyncio.get_running_loop().create_task(forward(parsed, to_address, row_id))
    except RuntimeError:
        return False
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return True
