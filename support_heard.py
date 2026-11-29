"""
support_heard.py: a new ticket is heard, within a minute, wherever it came from.

The gap (M-10 review, gap 3): a ticket is a row the browser inserts straight
into support_tickets (Help → Contact, the Help Center's Write to us, Chief's
"Write to us" / Contact support, which open that same form), or one a server
path writes (a Chief reply report, a build request, a church's move). No
server step ran on any of them: nobody was told, and the church heard
nothing back.

So one pass, every minute, over tickets that came in during the last few
hours and have not been heard yet. For each one, exactly once:

  1. THE CHURCH HEARS BACK. A fixed system sentence on their thread, and the
     same sentence by email: "We got this. You'll hear from us by <time>."
     Not AI-written. The time comes from support_promise (by plan level).
  2. THE TEAM HEARS. An email to every active support person (support_team;
     the operator's address when the team is empty), with the business
     name, its plan and church or practitioner, how urgent it looks, and the
     promised time.
  3. PHONES, for a blocker or high one, or a money or account topic: the
     owner alert (dev_alerts, source "support") and, for blocker or high,
     the support team's own phones. Only a blocker pages at night and on
     Sundays; the rest ring in normal hours only (_push_owner).

"Exactly once" is a claim: the triage row's acknowledged_at is set by a
PATCH that only matches while it is still null, so two replicas or two
overlapping passes can't both send. The promise is stored beside it
(promised_by), so the queue can show the clock the church was given.

Old tickets are never swept in: only tickets created in the last
LOOKBACK_HOURS, so turning this on doesn't greet months-old tickets.

Kill switch: SUPPORT_HEARD=off.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

import support_promise as sp
import support_queue as sq
import support_router as sr

logger = logging.getLogger("support_heard")

LOOKBACK_HOURS = 6
MAX_PER_TICK = 20
HTTP_TIMEOUT = httpx.Timeout(20.0)
MC_LINK = "https://system.mysolutionist.app/?view=platform-support"
# The first line of every team alert (M-11 re-check D5): an answer typed
# into the email would go from the person's own mailbox (Kevin's Gmail, his
# wife's address), which the church should never see.
REPLY_FROM_MC = "Reply from Mission Control so it comes from info@ and stays on the ticket"

# Phrases, on word boundaries (M-11 review): single words over-pushed in a
# church's own language. "card" is also a guest card, a connect card and the
# Sunday card on Home; "owner" is also a group owner; "cancel" is also
# "cancel the event"; "giving" is also "set up a giving page". So money
# means the church's own money moving or going wrong, and account means
# getting in, who owns it, or ending it.
_MONEY = tuple(re.compile(p) for p in (
    r"\bcharged?\b", r"\bcharges\b", r"\bdouble[- ]?charged\b", r"\brefunds?\b",
    r"\binvoices?\b", r"\bbilling\b", r"\bbilled\b", r"\bpayments?\b",
    r"\bpayouts?\b", r"\bpayroll\b", r"\bsubscriptions?\b", r"\b(?:my|our) plan\b",
    r"\bpric(?:e|es|ing)\b", r"\bfounding price\b", r"\bdeposits?\b", r"\bbank\b",
    r"\bstripe\b",
    r"\b(?:my|our|the) (?:credit |debit )?card (?:was |is |got |keeps )?(?:declined|charged|failed|expired|rejected)\b",
    r"\bcard (?:was |is |got )?declined\b", r"\b(?:credit|debit) card\b", r"\b(?:my|our) card\b",
    r"\bgiving (?:is |was )?(?:down|missing|wrong|broken|not working)\b",
    r"\bgiving (?:isn'?t|is not|won'?t|doesn'?t|didn'?t) (?:work|working|load|show|go through)\b",
    r"\b(?:gifts?|donations?|tithes?) (?:are |is |were |was )?(?:missing|wrong|not showing|gone)\b",
))
_ACCOUNT = tuple(re.compile(p) for p in (
    r"\b(?:can'?t|cannot|can not|unable to|won'?t let me) (?:sign|log) ?in\b",
    r"\b(?:sign|log)[- ]?in (?:problem|issue|error|isn'?t working|not working|fails?)\b",
    r"\bpassword\b", r"\blocked out\b", r"\bcan'?t get in\b",
    r"\b(?:delete|close|remove) (?:my|our) (?:account|church|business|data)\b",
    r"\bcancel (?:my|our|the) (?:plan|subscription|account|membership with you)\b",
    r"\bexport (?:my|our|all) (?:data|records|information)\b",
    r"\b(?:account|church|business) owner\b", r"\bchange (?:the )?owner\b",
    r"\btransfer (?:the )?(?:account|ownership)\b",
    r"\btwo[- ]factor\b", r"\b2fa\b", r"\bverification code\b",
    r"\bsees? too much\b", r"\bsees? everything\b",
))


def enabled() -> bool:
    return (os.environ.get("SUPPORT_HEARD") or "on").strip().lower() != "off"


def topic_of(ticket: Dict[str, Any]) -> Optional[str]:
    """'money', 'account', or None. Keyword-based, like the severity guess:
    it must cost nothing and give the same answer twice."""
    if (ticket.get("category") or "").lower() == "billing":
        return "money"
    text = f"{ticket.get('subject') or ''} {ticket.get('message') or ''}".lower()
    text = text.replace("’", "'")
    if any(p.search(text) for p in _ACCOUNT):
        return "account"
    if any(p.search(text) for p in _MONEY):
        return "money"
    return None


def wants_phone(severity: str, topic: Optional[str]) -> bool:
    return severity in ("blocker", "high") or topic in ("money", "account")


def urgent(severity: str) -> bool:
    """Pages at night and on Sundays, through Kevin's quiet hours, and
    reaches both phones. Kevin (2026-11-29): blocker only."""
    return severity == "blocker"


def pages_team(severity: str) -> bool:
    """Reaches the support team's phones as well as Kevin's: a blocker any
    time, a high one during normal hours (Kevin, 2026-11-28/29)."""
    return severity in ("blocker", "high")


async def _staff_user_ids(c: httpx.AsyncClient) -> List[str]:
    """The login ids of the active support team, the platform owner left
    out (he hears through dev_alerts). Matched by email against the auth
    users; a person who hasn't signed up yet simply has no phone to reach.
    Only a CONFIRMED address counts (M-11 re-check must-fix 1, the same
    rule as the staff door): an unconfirmed login that merely typed a team
    address never gets a ticket on its phone."""
    try:
        rows = await sr._sb_get(c, "support_team", {"active": "eq.true", "select": "email"})
    except Exception as e:
        logger.warning(f"support team read failed: {e}")
        return []
    from lead_admin import PLATFORM_OWNER_EMAIL
    want = {(r.get("email") or "").strip().lower() for r in rows} - {"", PLATFORM_OWNER_EMAIL}
    if not want:
        return []
    found: Dict[str, str] = {}
    base = sr.SUPABASE_URL.rstrip("/")
    for page in range(1, 11):
        try:
            r = await c.get(f"{base}/auth/v1/admin/users", headers=sr._service_headers(),
                            params={"page": str(page), "per_page": "1000"})
        except Exception as e:
            logger.warning(f"auth user read failed: {e}")
            break
        if r.status_code >= 400:
            break
        body = r.json()
        users = body.get("users", body) if isinstance(body, dict) else body
        for u in users or []:
            e = (u.get("email") or "").strip().lower()
            confirmed = u.get("email_confirmed_at") or u.get("confirmed_at")
            if e in want and u.get("id") and confirmed:
                found[e] = u["id"]
        if len(found) == len(want) or len(users or []) < 1000:
            break
    return list(found.values())


async def _push_staff(c: httpx.AsyncClient, title: str, body: str, tag: str) -> int:
    """Phone alert to every support person but the owner, any time."""
    import asyncio
    import push_notifications
    reached = 0
    for uid in await _staff_user_ids(c):
        try:
            reached += await asyncio.to_thread(
                push_notifications.send_to_user, uid, title=title[:90], body=body[:220],
                nav="studio:platform-support", tag=tag)
        except Exception as e:
            logger.warning(f"staff push failed: {e}")
    return reached


def _plain(text: str, limit: int) -> str:
    """Their words in a plain-text email. A '<p' in what they typed would
    make the sender treat the whole body as markup."""
    return (text or "").strip()[:limit].replace("<", "‹")


def team_email(ticket: Dict[str, Any], facts: Dict[str, Any], *, severity: str,
               topic: Optional[str], words: str) -> Dict[str, str]:
    """(subject, body) for the support team. Internal; never reaches the
    church."""
    name = ticket.get("business_name") or facts.get("name") or "A business"
    kind = facts.get("business_type") or ("Church" if facts.get("business_kind") == "church"
                                          else "Practitioner")
    plan = facts.get("plan_label") or "Unknown"
    flag = {"blocker": "BLOCKER: ", "high": "Urgent: "}.get(severity, "")
    subject = f"{flag}New ticket from {name} ({plan}): {(ticket.get('subject') or '')[:80]}"
    about = {"money": "Money", "account": "Their account"}.get(topic or "", "")
    lines = [
        f"{REPLY_FROM_MC}: {MC_LINK}",
        "",
        f"{name} wrote in.",
        "",
        f"Who: {name} · {kind} · {plan}",
        f"How urgent it looks: {severity}" + (f" · {about}" if about else ""),
        f"What it's about: {ticket.get('category') or 'general'}",
        f"We told them: you'll hear from us by {words}.",
        "",
        f"Subject: {_plain(ticket.get('subject') or '', 200)}",
        "",
        _plain(ticket.get("message") or "", 2000),
        "",
        f"{REPLY_FROM_MC}. Replying to this email goes to info@, not to them.",
    ]
    return {"subject": subject[:150], "body": "\n".join(lines)}


async def _team_emails(c: httpx.AsyncClient) -> List[str]:
    """Every active support person; the operator's address when the team
    is empty or can't be read (support_team not applied yet)."""
    emails: List[str] = []
    try:
        rows = await sr._sb_get(c, "support_team", {
            "active": "eq.true", "select": "email", "order": "created_at.asc"})
        emails = [r["email"].strip().lower() for r in rows if r.get("email")]
    except Exception as e:
        logger.warning(f"support team read failed: {e}")
    if not emails:
        from platform_addresses import operator_email
        emails = [operator_email()]
    return list(dict.fromkeys(emails))


async def _email_team(c: httpx.AsyncClient, ticket_id: str,
                      mail: Dict[str, str]) -> int:
    """Reply-To is info@, never the church (M-11 re-check D5): a reply typed
    into this email would leave from the person's own mailbox. The answer
    that reaches the church goes from Mission Control, as info@, on the
    ticket. No inbound address writes an emailed reply onto a ticket yet."""
    from email_sender import send_via_resend
    from platform_addresses import public_contact_email
    sent = 0
    for to in await _team_emails(c):
        try:
            await send_via_resend(
                to_email=to, to_name=None,
                from_email=os.environ.get("RESEND_FROM_EMAIL") or "noreply@mysolutionist.app",
                from_name="Solutionist Support", subject=mail["subject"],
                body=mail["body"], reply_to=public_contact_email(),
                idempotency_key=f"support-heard-{ticket_id}-{to}")
            sent += 1
        except Exception as e:
            logger.warning(f"team alert to one person failed for {ticket_id}: {e}")
    return sent


async def _push_owner(c: httpx.AsyncClient, ticket: Dict[str, Any],
                      facts: Dict[str, Any], severity: str,
                      topic: Optional[str], *,
                      now: Optional[datetime] = None) -> str:
    """Kevin (2026-11-29): only a blocker pages at night and on Sundays,
    both phones, through quiet hours. A high one (billing included) pages
    both phones during normal hours only, and Kevin's quiet hours stand.
    A money or account question that isn't high reaches Kevin only, also
    during normal hours. Outside them the alert waits in Kevin's alert
    inbox; the team email has already gone either way."""
    now = now or datetime.now(timezone.utc)
    try:
        import dev_alerts
        name = ticket.get("business_name") or "A business"
        about = {"money": "money", "account": "their account"}.get(topic or "")
        title = f"Ticket: {name} ({facts.get('plan_label') or 'no plan'})"
        body = (f"{severity.title()}" + (f", about {about}" if about else "") +
                f": {(ticket.get('subject') or '')[:150]}")
        ring = urgent(severity) or sp.pages_now(now)
        outcome = await dev_alerts.raise_alert(
            c, source="support", kind=severity, key=f"ticket:{ticket['id']}",
            level="urgent" if urgent(severity) else "warn",
            title=title, body=body, nav="studio:platform-support",
            away=ring)   # away=False files it in the inbox without a push
        if not ring:
            return f"{outcome}; waits for normal hours"
        if pages_team(severity):
            reached = await _push_staff(c, title, body, tag=f"support-ticket-{ticket['id']}")
            outcome = f"{outcome}; staff phones: {reached}"
        return outcome
    except Exception as e:
        logger.warning(f"owner push failed for {ticket.get('id')}: {e}")
        return "failed"


async def _claim(c: httpx.AsyncClient, ticket: Dict[str, Any],
                 patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Seed the triage row if it has none, then take the ticket: a PATCH
    that only matches while acknowledged_at is still null. Returns the row
    when this pass won it, None when another did."""
    headers = dict(sr._service_headers())
    headers["Prefer"] = "return=representation,resolution=ignore-duplicates"
    r = await c.post(f"{sr.SUPABASE_URL}/rest/v1/support_triage", headers=headers,
                     json=sr._seed_triage(ticket))
    if r.status_code >= 400 and r.status_code != 409:
        raise RuntimeError(f"triage seed failed {r.status_code}: {r.text[:200]}")
    headers = dict(sr._service_headers())
    headers["Prefer"] = "return=representation"
    r = await c.patch(f"{sr.SUPABASE_URL}/rest/v1/support_triage", headers=headers,
                      params={"ticket_id": f"eq.{ticket['id']}",
                              "acknowledged_at": "is.null"},
                      json=patch)
    if r.status_code >= 400:
        raise RuntimeError(f"claim failed {r.status_code}: {r.text[:200]}")
    rows = r.json() if r.text else []
    return rows[0] if rows else None


async def hear(c: httpx.AsyncClient, ticket: Dict[str, Any],
               biz: Optional[Dict[str, Any]], *,
               now: Optional[datetime] = None) -> Dict[str, Any]:
    """Everything one new ticket gets. Each step fails soft after the claim:
    a team email that bounced must not stop the church hearing back."""
    now = now or datetime.now(timezone.utc)
    # support_router.business_facts arrives with the support-team change
    # (its own PR); until both are in, this file's smaller reading stands in.
    facts = sr.business_facts(biz) if hasattr(sr, "business_facts") else _facts(biz)
    if biz and biz.get("name"):
        facts["name"] = biz["name"]
    severity, _why = sq.guess_severity(ticket.get("category") or "",
                                       ticket.get("subject") or "",
                                       ticket.get("message") or "")
    topic = topic_of(ticket)
    created = sq.parse_ts(ticket.get("created_at")) or now
    # An urgent one reaches a person any day (Kevin, 2026-11-28), so a
    # blocker keeps its own clock on a Sunday morning too.
    due, words = sp.promise_for(facts.get("plan"),
                                church=facts.get("business_kind") == "church",
                                blocker=severity == "blocker", at=created)
    won = await _claim(c, ticket, {"acknowledged_at": now.isoformat(),
                                   "promised_by": due.isoformat()})
    if not won:
        return {"ticket_id": ticket["id"], "skipped": "already heard"}

    out: Dict[str, Any] = {"ticket_id": ticket["id"], "promised_by": due.isoformat(),
                           "words": words, "severity": severity, "topic": topic}
    try:
        await sr._append_message(c, ticket, "system", sp.sentence(words),
                                 kind="received", email=True)
        out["told_them"] = True
    except Exception as e:
        logger.warning(f"we-got-it failed for {ticket['id']}: {e}")
        out["told_them"] = False
    try:
        out["team_emails"] = await _email_team(
            c, ticket["id"], team_email(ticket, facts, severity=severity,
                                        topic=topic, words=words))
    except Exception as e:
        logger.warning(f"team alert failed for {ticket['id']}: {e}")
        out["team_emails"] = 0
    if wants_phone(severity, topic):
        out["phone"] = await _push_owner(c, ticket, facts, severity, topic, now=now)
    return out


def _facts(biz: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The business's plan and kind, for a server without
    support_router.business_facts (the support-team change adds it)."""
    import feature_gates
    from billing_limits import PLAN_DISPLAY
    if not biz:
        return {"business_kind": None, "business_type": None, "plan": None,
                "plan_label": "Unknown"}
    import church_billing
    church = church_billing.is_church(biz)
    plan = feature_gates.plan_of(biz)
    return {"business_kind": "church" if church else "practitioner",
            "business_type": "Church" if church else None, "plan": plan,
            "plan_label": PLAN_DISPLAY.get(plan or "", plan or "No plan yet")}


async def heard_tick() -> Dict[str, Any]:
    """One pass. Never raises (scheduler-safe)."""
    if not enabled():
        return {"skipped": True}
    done: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            # 'Z', never '+00:00': a '+' in a query string reads as a space.
            since = (datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
                     ).strftime("%Y-%m-%dT%H:%M:%SZ")
            tickets = await sr._sb_get(c, "support_tickets", {
                "created_at": f"gt.{since}",
                "select": "id,business_id,business_name,user_id,category,subject,message,"
                          "context,status,replied_at,created_at,stage,last_message_author",
                "order": "created_at.asc", "limit": "100"})
            if not tickets:
                return {"heard": []}
            triage = await sr._triage_for(c, [t["id"] for t in tickets])
            todo = [t for t in tickets
                    if not (triage.get(t["id"]) or {}).get("acknowledged_at")
                    and not t.get("replied_at")
                    and sq.lane_of((triage.get(t["id"]) or {}).get("fix_state")) != "closed"
                    ][:MAX_PER_TICK]
            if not todo:
                return {"heard": []}
            ids = sorted({t["business_id"] for t in todo if t.get("business_id")})
            businesses: Dict[str, Dict[str, Any]] = {}
            if ids:
                try:
                    rows = await sr._sb_get(c, "businesses", {
                        "id": f"in.({','.join(ids)})",
                        "select": "id,name,type,comp_tier,subscription_status,subscription_plan"})
                    businesses = {r["id"]: r for r in rows}
                except Exception as e:
                    logger.warning(f"heard: business read failed: {e}")
            import sample_church
            for t in todo:
                # A sample church is a showroom: nothing in it mails anyone.
                if await sample_church.is_sample_async(t.get("business_id")):
                    continue
                try:
                    done.append(await hear(c, t, businesses.get(t.get("business_id") or "")))
                except Exception as e:
                    logger.warning(f"heard: ticket {t.get('id')} failed: {e}")
                    print(f"[support_heard] ticket {t.get('id')} failed: {e}", flush=True)
    except Exception as e:
        logger.warning(f"heard tick failed: {e}")
        print(f"[support_heard] tick failed: {e}", flush=True)
    return {"heard": done}
