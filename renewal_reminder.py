"""
renewal_reminder.py — a yearly or three-monthly plan never renews by surprise.

A church that pays once a year is charged a whole year in one go, and until
now the first it heard of it was the charge (M-10 customer journey, section
5: "a yearly church surprised by a $4,990 charge"). A plan paid monthly needs
no note: the same amount comes every month.

Before the renewal, the owner gets ONE email in plain words:

  * the day the plan renews and what the card will be charged,
  * what the church has used so far this month (Chief credits and texts,
    the same two counts its Billing page shows),
  * where to change the plan or cancel (the app's Billing page, whose
    Manage Subscription opens Stripe's secure billing portal; a portal link
    in an email would be a bearer link past the step-up, card_failed.py).

When: about 14 days ahead for a plan paid yearly, about 7 for one paid every
three months (RENEWAL_REMIND_YEARLY_DAYS / RENEWAL_REMIND_QUARTERLY_DAYS),
on the daily run. A run that was missed sends the next day, any day up to
the renewal itself.

Who: a plan Stripe holds as active that WILL renew. Not one already set to
end (cancel_at_period_end or cancel_at), not one whose payments are paused,
not a trial (its first charge has its own email), not one past due
(card_failed.py is writing to it) and never a sample church.

The amount is Stripe's own preview of the renewal invoice, so extra office
logins, extra storage, extra texts waiting for the next bill, a coupon and
any credit on the account are all in it. If the preview can't be read, the
plan's own prices are added up; if those can't be either, the email goes
without an amount rather than with a guess.

Idempotent per renewal: the durable delivery key
business/<id>/renewal/<the renewal's date> (lifecycle_delivery.send_once),
so a second run, a second replica or tomorrow's run sends nothing more, and
next year's renewal is a new key. Unsubscribes and bounces are honored by
send_via_resend's suppression gate.

Switch: RENEWAL_REMINDER=on|off (default on). LIFECYCLE_EMAILS=off also
stops it.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger("renewal_reminder")

TZ = ZoneInfo("America/New_York")
YEARLY_DAYS = 14
QUARTERLY_DAYS = 7
MOST_DAYS = 45              # the longest lead a dial may ask for

_SELECT = ("id,name,type,owner_id,is_sample,subscription_status,subscription_plan,"
           "stripe_subscription_id,current_period_end,cancel_at_period_end,comp_tier,"
           "trial_ends_at,settings")


def enabled() -> bool:
    return (os.environ.get("RENEWAL_REMINDER") or "on").strip().lower() != "off"


def _days(env: str, default: int) -> int:
    try:
        return min(MOST_DAYS, max(1, int(os.environ.get(env) or default)))
    except ValueError:
        return default


def lead_days(term: tuple) -> Optional[int]:
    """How many days ahead a plan billed on this term is reminded, or None
    for a term that gets no reminder (monthly). `term` is
    stripe_billing._term_of's (interval, count)."""
    interval, count = term
    if interval == "year":
        return _days("RENEWAL_REMIND_YEARLY_DAYS", YEARLY_DAYS)
    if interval == "month" and count == 3:
        return _days("RENEWAL_REMIND_QUARTERLY_DAYS", QUARTERLY_DAYS)
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%A, %B} {local.day}"


def _dollars(cents: Any) -> str:
    try:
        c = int(cents)
    except (TypeError, ValueError):
        return ""
    if c <= 0:
        return ""
    return f"${c // 100:,}" if c % 100 == 0 else f"${c / 100:,.2f}"


# ─── Which renewal ───────────────────────────────────────────────────

def renews_at(sub: Optional[Dict[str, Any]], now: datetime) -> Optional[Dict[str, Any]]:
    """{"at", "term", "plan"} when this subscription is one to write about
    today, else None. `sub` is the subscription as Stripe holds it now."""
    if not sub or sub.get("status") != "active":
        return None
    if sub.get("cancel_at_period_end") or sub.get("cancel_at") or sub.get("pause_collection"):
        return None
    import stripe_billing as sb
    plan, price = sb._plan_item(sub)
    term = sb._term_of(price)
    lead = lead_days(term)
    if lead is None:
        return None
    try:
        at = datetime.fromtimestamp(int(sb._period_end(sub)), timezone.utc)
    except (TypeError, ValueError):
        return None
    if not (at - timedelta(days=lead) <= now < at):
        return None
    return {"at": at, "term": term, "plan": plan}


# ─── What it will cost ───────────────────────────────────────────────

def _items_total(sub: Dict[str, Any]) -> Optional[int]:
    """The subscription's own prices added up: the fallback when Stripe's
    preview can't be read. None when any line has no fixed price."""
    total = 0
    for it in ((sub.get("items") or {}).get("data")) or []:
        unit = (it.get("price") or {}).get("unit_amount")
        if unit is None:
            return None
        try:
            total += int(unit) * int(it.get("quantity") or 1)
        except (TypeError, ValueError):
            return None
    return total or None


async def renewal_cents(sub: Dict[str, Any]) -> Optional[int]:
    """What the card will be charged at the renewal: Stripe's preview of the
    next invoice (a read: nothing is made), then the older upcoming-invoice
    read for an account pinned before Basil, then the plan's own prices."""
    import stripe_billing as sb
    sub_id = str(sub.get("id") or "")
    inv: Optional[Dict[str, Any]] = None
    try:
        inv = await sb._stripe_post("/invoices/create_preview", {"subscription": sub_id})
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[renewal] preview for {sub_id} unreadable: {type(e).__name__}")
        try:
            inv = await sb._stripe_get("/invoices/upcoming", [("subscription", sub_id)])
        except Exception:  # noqa: BLE001
            inv = None
    if isinstance(inv, dict) and inv.get("amount_due") is not None:
        try:
            return int(inv["amount_due"])
        except (TypeError, ValueError):
            pass
    return _items_total(sub)


# ─── What they've used ───────────────────────────────────────────────

def used_this_month(biz: Dict[str, Any], plan: Optional[str]) -> List[str]:
    """The two counts the Billing page shows, as phrases: "412 of its 3,000
    Chief credits", "1,180 of its 2,000 texts". A count that can't be read,
    or reads as nothing, is left out: a failed read is never told as zero.
    Blocking (run off the loop)."""
    out: List[str] = []
    business_id = str(biz.get("id") or "")
    try:
        import feature_gates
        import usage_metering
        used = int(usage_metering.weighted_usage_this_month(business_id) or 0)
        tank = feature_gates.monthly_credits(biz, plan) if plan else None
        if used > 0:
            out.append(f"{used:,} of its {int(tank):,} Chief credits" if tank
                       else f"{used:,} Chief credits")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[renewal] credits for {business_id[:8]} not read: {type(e).__name__}")
    try:
        import church_texts
        texts = church_texts.summary(business_id, plan)
        if texts and texts.get("used"):
            out.append(f"{int(texts['used']):,} of its {int(texts['included']):,} texts")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[renewal] texts for {business_id[:8]} not read: {type(e).__name__}")
    return out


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


def _term_phrases(term: tuple) -> tuple:
    """("paid yearly", "another year") for the plan line and the sentence."""
    if term[0] == "year":
        return "paid yearly", "another year"
    return "paid every 3 months", "another three months"


def words(*, name: str, church: bool, plan_label: str, term: tuple, day: str,
          amount: str, used: List[str], free: bool = False) -> tuple:
    """(subject, body). Plain text, like every billing email. `free`: the
    renewal comes to nothing (a full discount, or credit that covers it),
    and the email must never say the card is charged."""
    paid, another = _term_phrases(term)
    team = "your church team" if church else "your team"
    plan = f" ({plan_label}, {paid})" if plan_label else f" ({paid})"
    if free:
        charge = (f"Nothing will be charged that day: a discount or credit on your account covers "
                  f"it, and the plan runs for {another}.")
    elif amount:
        charge = f"The card on file will be charged {amount} that day, and the plan runs for {another}."
    else:
        charge = (f"The card on file is charged that day, and the plan runs for {another}. "
                  f"The amount is on your Billing page.")
    parts = [
        "Hi there,",
        f"{name}'s Solutionist plan{plan} renews on {day}. {charge}",
        "If you'd like to keep going, there's nothing to do: everything carries on as it is.",
    ]
    if used:
        parts.append(f"So far this month {name} has used {' and '.join(used)}.")
    parts.append(
        f"To change the plan, change how often you pay, or cancel, sign in and open Billing. "
        f"Manage Subscription opens Stripe's secure page:\n"
        f"   {_billing_link()}")
    parts.append(
        (f"If you cancel before {day}, the plan ends that day. " if free else
         f"If you cancel before {day}, the card isn't charged. ")
        + f"{team[0].upper() + team[1:]} keeps the plan until that day, and nothing is deleted.")
    parts.append("Questions? Reply to this email. A person reads it.")
    parts.append(f"The Solutionist System\n{_support()}")
    return f"{name}'s plan renews on {day}", "\n\n".join(parts)


# ─── Sending ─────────────────────────────────────────────────────────

async def _send_one(biz: Dict[str, Any], sub: Dict[str, Any], due: Dict[str, Any]) -> str:
    import billing_limits
    import lifecycle_emails
    to = await lifecycle_emails._owner_email(str(biz.get("owner_id") or ""))
    if not to:
        return "no_email"
    church = lifecycle_emails._is_church(biz)
    name = (biz.get("name") or ("Your church" if church else "Your business")).strip()
    plan = due.get("plan")
    cents = await renewal_cents(sub)
    amount = _dollars(cents)
    used = await asyncio.to_thread(used_this_month, biz, plan)
    subject, body = words(name=name, church=church,
                          plan_label=billing_limits.PLAN_DISPLAY.get(plan or "", ""),
                          term=due["term"], day=_day(due["at"]), amount=amount, used=used,
                          free=(cents is not None and cents <= 0))
    key = f"business/{biz['id']}/renewal/{due['at'].date().isoformat()}"
    try:
        from lifecycle_delivery import send_once
        sent = await send_once(key, dict(
            to_email=to, to_name=None,
            from_email=lifecycle_emails._from_email(), from_name=lifecycle_emails.FROM_NAME,
            subject=subject, body=body, reply_to=_support()))
    except Exception as e:  # noqa: BLE001 — a suppressed address raises here too
        logger.warning(f"[renewal] {str(biz['id'])[:8]} not sent: {type(e).__name__}")
        return "not_sent"
    return "already_sent" if sent.get("already_sent") else "sent"


async def tick(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Daily. Never raises."""
    out: Dict[str, Any] = {"ok": True, "scanned": 0, "due": 0, "sent": 0}
    import lifecycle_emails
    if not enabled() or not lifecycle_emails.enabled():
        return {**out, "ok": False, "reason": "off"}
    now = now or _now()
    # Narrowed in the database by the period end the webhook stored, then
    # read exactly from Stripe. A row with no period end is read too: the
    # column was written empty for months (the Basil shape, stripe_billing.
    # _period_end), and a yearly church must not be missed for that.
    most = max(_days("RENEWAL_REMIND_YEARLY_DAYS", YEARLY_DAYS),
               _days("RENEWAL_REMIND_QUARTERLY_DAYS", QUARTERLY_DAYS))
    try:
        import sb_clients
        # Every page (PostgREST stops a read at 1,000 rows, and a short read
        # must never be read as "nobody renews"): strict, so a failed page
        # fails the run instead of skipping churches.
        rows = sb_clients.sb_get_all_as_service(
            "/businesses?subscription_status=eq.active&stripe_subscription_id=not.is.null"
            "&is_sample=not.is.true&cancel_at_period_end=not.is.true"
            f"&or=(current_period_end.is.null,and(current_period_end.gte.{_iso(now)},"
            f"current_period_end.lte.{_iso(now + timedelta(days=most + 1))}))"
            f"&select={_SELECT}", key="id", strict=True)
    except Exception as e:  # noqa: BLE001
        return {**out, "ok": False, "reason": f"read_failed: {type(e).__name__}"}
    if rows is None:
        return {**out, "ok": False, "reason": "read_failed"}
    import stripe_billing as sb
    for biz in rows:
        out["scanned"] += 1
        try:
            if biz.get("is_sample") is True:
                continue
            sub = await sb._current_subscription(biz["stripe_subscription_id"])
            due = renews_at(sub, now)
            if not due:
                continue
            out["due"] += 1
            outcome = await _send_one(biz, sub, due)
            if outcome == "sent":
                out["sent"] += 1
            print(f"[renewal] {str(biz['id'])[:8]} renews {due['at'].date()}: {outcome}", flush=True)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[renewal] {str(biz.get('id'))[:8]}: {type(e).__name__}: {e}")
    return out
