"""
card_failed.py — a failed card is never silent again.

When the card on a church's (or a business's) Solutionist plan is declined,
nobody heard: no email to the church, no alert to Kevin, and the plan just
ended when Stripe's retries ran out (M-10 customer journey, "money
problems happen silently").

Now, for each failed invoice of a plan that is past due:

  1. The owner gets ONE email in plain words: what happened, the link to
     update the card (the app's Billing page, whose "Fix payment" opens
     Stripe's secure billing portal), and the day the plan pauses if
     nothing changes.
  2. Kevin gets one alert on the owner alert channel (dev_alerts, source
     "customers": a push that opens Subscriptions, his quiet hours).
  3. ONE reminder email goes out REMIND_DAYS before that day, if the
     invoice is still unpaid and the plan still past due (reminder_tick,
     hourly).

Idempotent per invoice: each email has its own durable delivery key
(lifecycle_delivery.send_once, keyed business/<id>/card_failed/<invoice>),
and the alert its own dedupe key, so Stripe redelivering an event, the
event arriving twice (invoice.payment_failed and the subscription turning
past_due) or the hourly tick never sends a second copy. Unsubscribes and
bounces are honored by send_via_resend's suppression gate.

The day the plan pauses: the invoice's first failure plus CARD_RETRY_DAYS
(default 14, Stripe's default Smart Retries window, "8 tries within 2
weeks"). It has to match Stripe Dashboard → Billing → Revenue recovery →
Retries. What happens after the last retry ("cancel the subscription") is
a Dashboard setting too; feature_gates locks a cancelled plan.

Switch: CARD_FAILED_NOTICE=on|off (default on). LIFECYCLE_EMAILS=off also
quiets the emails (not Kevin's alert).
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx

logger = logging.getLogger("card_failed")

TZ = ZoneInfo("America/New_York")
PAST_DUE = ("past_due", "unpaid")
CARD_RETRY_DAYS = 14
REMIND_DAYS = 3

_tasks: set = set()


def enabled() -> bool:
    return (os.environ.get("CARD_FAILED_NOTICE") or "on").strip().lower() != "off"


def retry_days() -> int:
    try:
        return max(1, int(os.environ.get("CARD_RETRY_DAYS") or CARD_RETRY_DAYS))
    except ValueError:
        return CARD_RETRY_DAYS


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ─── When the plan pauses ────────────────────────────────────────────

def first_failed_at(inv: Dict[str, Any]) -> Optional[datetime]:
    """When this invoice was first tried: finalized (a renewal is charged
    about an hour after it is made), else made."""
    ts = ((inv.get("status_transitions") or {}).get("finalized_at")) or inv.get("created")
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc) if ts else None
    except (TypeError, ValueError):
        return None


def pause_at(inv: Dict[str, Any]) -> Optional[datetime]:
    start = first_failed_at(inv)
    return start + timedelta(days=retry_days()) if start else None


def _day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%A, %B} {local.day}"


def _dollars(cents: Any) -> str:
    try:
        c = int(cents or 0)
    except (TypeError, ValueError):
        return ""
    return f"${c // 100:,}" if c % 100 == 0 else f"${c / 100:,.2f}"


# ─── The words ───────────────────────────────────────────────────────

def _billing_link() -> str:
    from app_base import app_base_url
    return f"{app_base_url()}/?settings=billing"


def _support() -> str:
    try:
        import platform_addresses
        return platform_addresses.public_contact_email()
    except Exception:
        return "info@mysolutionist.app"


def notice_words(*, name: str, church: bool, amount: str,
                 pause_day: Optional[str], reminder: bool = False) -> tuple:
    """(subject, body) of the first email or the reminder. Plain text,
    like every billing email: it lands in every client and its link stays
    clickable."""
    team = "your church team" if church else "your team"
    paid = f" ({amount})" if amount else ""
    pause = (f"If the card isn't updated by {pause_day}, {name}'s plan pauses: {team} won't be "
             f"able to use it until the plan is paid again. Nothing is deleted."
             if pause_day else
             f"If the card isn't updated, {name}'s plan pauses once the last retry fails. "
             f"Nothing is deleted.")
    fix = (f"To update the card, sign in and press Fix payment. It opens Stripe's secure "
           f"page, and the bill is paid as soon as the new card is saved:\n"
           f"   {_billing_link()}")
    if reminder:
        subject = (f"Reminder: {name}'s plan pauses on {pause_day}" if pause_day
                   else f"Reminder: the card for {name}'s plan still needs updating")
        body = (f"Hi there,\n\n"
                f"The card for {name}'s Solutionist plan still hasn't gone through{paid}, "
                f"and this is the last reminder before the plan pauses.\n\n"
                f"{fix}\n\n"
                f"{pause}\n\n"
                f"If something else is going on, reply to this email and we'll work it out "
                f"with you. A person reads it.\n\n"
                f"The Solutionist System\n{_support()}")
        return subject, body
    subject = f"The card for {name}'s plan didn't go through"
    body = (f"Hi there,\n\n"
            f"We tried to charge the card on file for {name}'s Solutionist plan{paid}, and "
            f"the bank declined it. That usually means the card expired, its number changed, "
            f"or the bank held a charge it didn't recognize.\n\n"
            f"Nothing has changed yet. Stripe will try the card again over the next few days.\n\n"
            f"{fix}\n\n"
            f"{pause}\n\n"
            f"Questions? Reply to this email. A person reads it.\n\n"
            f"The Solutionist System\n{_support()}")
    return subject, body


def alert_words(*, name: str, church: bool, amount: str, pause_day: Optional[str]) -> tuple:
    who = "church" if church else "customer"
    title = f"Card declined: {name}"[:90]
    body = (f"A {who}'s plan payment{(' of ' + amount) if amount else ''} failed. "
            f"They've been emailed a link to update the card."
            + (f" The plan pauses {pause_day} if it isn't fixed." if pause_day else ""))
    return title, body


# ─── Reads ───────────────────────────────────────────────────────────

async def _business(business_id: str) -> Dict[str, Any]:
    import asyncio
    import sb_clients
    rows = await asyncio.to_thread(
        sb_clients.sb_get_as_service,
        f"/businesses?id=eq.{business_id}&select=id,name,type,owner_id,is_sample,"
        "subscription_status,stripe_subscription_id&limit=1")
    return (rows or [{}])[0]


async def _invoice(invoice_id: str) -> Optional[Dict[str, Any]]:
    import stripe_billing as sb
    try:
        return await sb._stripe_get(f"/invoices/{invoice_id}", [])
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[card] invoice {invoice_id} unreadable: {e}")
        return None


# ─── Sending ─────────────────────────────────────────────────────────

def _attempt(inv: Dict[str, Any]) -> int:
    """Which try this is (Stripe's attempt_count: 1 = the first charge)."""
    try:
        return int(inv.get("attempt_count") or 1)
    except (TypeError, ValueError):
        return 1


async def _send(kind: str, inv: Dict[str, Any], biz: Dict[str, Any], *,
                alert: bool = False) -> str:
    """Send one of the two emails for this invoice (kind "card_failed" or
    "card_reminder"). Returns what happened. Never raises.

    Kevin is alerted ONCE per invoice (M-11 review): when this call is the
    one that sent the first email, or, when no email could go (no address,
    suppressed, emails off), from the webhook for the invoice's FIRST
    failed attempt only. Stripe sends a new invoice.payment_failed, with a
    new event id, for every retry (up to 8 in 2 weeks), and the alert's own
    dedupe lasts 30 minutes, so neither a retry, a subscription event
    while past due, nor the hourly tick alerts him again."""
    import lifecycle_emails
    business_id = str(biz.get("id") or "")
    inv_id = str(inv.get("id") or "")
    if not (business_id and inv_id):
        return "no_ids"
    church = lifecycle_emails._is_church(biz)
    name = (biz.get("name") or ("Your church" if church else "Your business")).strip()
    amount = _dollars(inv.get("amount_due"))
    when = pause_at(inv)
    pause_day = _day(when) if when else None
    outcome = "skipped"
    if lifecycle_emails.enabled():
        to = await lifecycle_emails._owner_email(str(biz.get("owner_id") or ""))
        if to:
            subject, body = notice_words(name=name, church=church, amount=amount,
                                         pause_day=pause_day, reminder=(kind == "card_reminder"))
            try:
                from lifecycle_delivery import send_once
                sent = await send_once(f"business/{business_id}/{kind}/{inv_id}", dict(
                    to_email=to, to_name=None,
                    from_email=lifecycle_emails._from_email(), from_name=lifecycle_emails.FROM_NAME,
                    subject=subject, body=body, reply_to=_support()))
                outcome = "already_sent" if sent.get("already_sent") else "sent"
            except Exception as e:  # noqa: BLE001 — a suppressed address raises here too
                logger.warning(f"[card] {kind} email for {business_id} not sent: {type(e).__name__}")
                outcome = "not_sent"
        else:
            outcome = "no_email"
    first_attempt = _attempt(inv) <= 1
    if kind == "card_failed" and (outcome == "sent"
                                  or (alert and first_attempt and outcome != "already_sent")):
        try:
            import dev_alerts
            title, body = alert_words(name=name, church=church, amount=amount, pause_day=pause_day)
            async with httpx.AsyncClient(timeout=15.0) as c:
                await dev_alerts.raise_alert(
                    c, source="customers", kind="card_failed", key=f"card_failed:{inv_id}",
                    level="warn", title=title, body=body, nav="studio:platform-subscriptions")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[card] owner alert for {inv_id} failed: {e}")
    print(f"[card] {kind} {business_id[:8]} invoice {inv_id}: {outcome}", flush=True)
    return outcome


async def on_failed_invoice(inv: Dict[str, Any], business_id: Optional[str]) -> str:
    """invoice.payment_failed, or a subscription that turned past due.
    Only a plan that is past due NOW (as Stripe holds it) is told: a first
    checkout that failed is still on the checkout page, and a plan Stripe
    already ended needs no "update your card"."""
    if not enabled() or not business_id:
        return "off" if not enabled() else "no_business"
    import stripe_billing as sb
    sub_id = sb._invoice_subscription_id(inv)
    if not sub_id or int(inv.get("amount_due") or 0) <= 0:
        return "not_a_plan_bill"
    sub = await sb._current_subscription(sub_id)
    if not sub or sub.get("status") not in PAST_DUE:
        return "not_past_due"
    biz = await _business(business_id)
    if not biz or biz.get("is_sample") is True:
        return "no_business"
    return await _send("card_failed", inv, biz, alert=True)


async def on_past_due_subscription(sub: Dict[str, Any], business_id: Optional[str]) -> str:
    """customer.subscription.updated with status past_due: its latest
    invoice is the one that failed. The same key as invoice.payment_failed,
    so whichever arrives second sends nothing."""
    if sub.get("status") not in PAST_DUE:
        return "not_past_due"
    latest = sub.get("latest_invoice")
    inv = latest if isinstance(latest, dict) else (await _invoice(latest) if latest else None)
    if not inv or inv.get("status") != "open":
        return "no_open_invoice"
    return await on_failed_invoice(inv, business_id)


async def _safely(coro_fn, *args) -> None:
    try:
        await coro_fn(*args)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[card] notice failed: {type(e).__name__}: {e}")
        print(f"[card] notice failed: {type(e).__name__}: {e}", flush=True)


def schedule(coro_fn, *args) -> None:
    """In the background: Stripe's webhook answer never waits on an email."""
    import asyncio
    task = asyncio.create_task(_safely(coro_fn, *args))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


# ─── The one reminder (hourly) ───────────────────────────────────────

def reminder_due(inv: Dict[str, Any], now: datetime) -> bool:
    when = pause_at(inv)
    return bool(when and inv.get("status") == "open"
                and when - timedelta(days=REMIND_DAYS) <= now < when)


async def reminder_tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Every past-due plan: make sure its first email went (a missed
    webhook can't keep a church in the dark), and send the one reminder
    when its pause day is REMIND_DAYS away. Never raises."""
    out: Dict[str, Any] = {"ok": True, "scanned": 0, "first": 0, "reminded": 0}
    if not enabled():
        return {**out, "ok": False, "reason": "off"}
    now = now or _now()
    try:
        import sb_clients
        rows: List[Dict[str, Any]] = sb_clients.sb_get_as_service(
            "/businesses?subscription_status=in.(past_due,unpaid)"
            "&stripe_subscription_id=not.is.null"
            "&select=id,name,type,owner_id,is_sample,subscription_status,stripe_subscription_id"
            "&limit=500") or []
    except Exception as e:  # noqa: BLE001
        return {**out, "ok": False, "reason": f"read_failed: {str(e)[:120]}"}
    import stripe_billing as sb
    for biz in rows:
        out["scanned"] += 1
        try:
            if biz.get("is_sample") is True:
                continue
            sub = await sb._current_subscription(biz["stripe_subscription_id"])
            if not sub or sub.get("status") not in PAST_DUE:
                continue
            latest = sub.get("latest_invoice")
            inv = latest if isinstance(latest, dict) else (await _invoice(latest) if latest else None)
            if not inv or inv.get("status") != "open" or int(inv.get("amount_due") or 0) <= 0:
                continue
            first = await _send("card_failed", inv, biz)
            if first == "sent":
                out["first"] += 1
            # The reminder only after the first email is out, never the
            # same hour as it.
            if (first == "already_sent" and reminder_due(inv, now)
                    and await _send("card_reminder", inv, biz) == "sent"):
                out["reminded"] += 1
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[card] reminder tick for {str(biz.get('id'))[:8]}: {e}")
    return out
