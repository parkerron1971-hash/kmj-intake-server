"""
plan_cancel.py — leaving is asked why, offered a pause first, and never silent.

Cancelling was Stripe's portal only: no reason asked, nobody told, nothing
offered (M-10 customer journey, "money problems happen silently"). This is
the server half of a cancel flow on the Billing page, and the record and
alert behind every cancellation however it was made.

THE FLOW (the routes under /billing/cancel; the owner only, like the portal):

  GET  /options   what the cancel screen needs: the plan, the day it would
                  end, the reasons to offer, whether a pause is offered and
                  what each length would skip, and the next plan down.
  POST /          set the plan to end at the period end, with the reason
                  (a short list plus a note, both optional).
  POST /pause     pause payments for 1 to 3 months instead.
  POST /smaller   move to the next plan down instead (the same switch the
                  Billing page's plan cards make).
  POST /keep      take a cancel or a pause back.

A PAUSE (Kevin, 2026-11-30, "pause with limits") is two things at once:
  * Stripe's pause_collection with behavior "void": the bills that fall in
    the pause are voided and nothing is charged;
  * a row in plan_pauses (plan_pause.py) for the same months, and while it
    runs the church is READ-ONLY: it can look at everything, take gifts,
    keep its public site and export its data, and nothing else. plan_pause
    is the one check every stopped thing asks.
The pause starts the day the paid period ends, never before: a church that
pauses on the 1st and is paid to the 15th keeps everything until the 15th.
It ends by itself the day the next bill is due. "Resume now" (POST /keep)
inside the pause turns billing back on at once: the pause comes off, the
billing day moves to today and the card is charged for a new period, and
only if the card takes it does anything change.
It is offered only on a plan paid MONTHLY (on a yearly or three-monthly
plan one voided bill would be a whole year or quarter), only while the plan
is paid up, and once in twelve months. PLAN_PAUSE_MAX_MONTHS (default 3) is
the longest pause; 0 takes the offer away. Kevin can pause or resume a
church himself from Mission Control (POST /platform/billing/pause and
/resume): the same pause, without the once-a-year limit.

EVERY CANCEL IS RECORDED AND KEVIN IS TOLD, with the reason, whichever door
it came through:
  * here (the routes above), at once;
  * Stripe's billing portal, from the webhook (stripe_billing hands every
    subscription event to on_subscription_event). The portal asks the same
    reasons now (stripe_billing._portal_settings), and since it can send
    them a moment after the cancel, a reason that arrives later is a second
    short alert rather than a lost one.
  * a plan Stripe ended (the period ran out, or the card kept failing).
The record is plan_cancellations (supabase/APPLY-2026-11-30-plan-
cancellations.sql), read by Mission Control at /platform/billing/
cancellations. The reason is also written to Stripe's own
cancellation_details, which the win-back note (church_win_back.py) reads so
it doesn't ask again. The win-back note still goes 30 days after the plan
ends: a plan cancelled here ends as "cancellation_requested", the same as
one cancelled in the portal.

The owner gets one plain email saying what was set and how to take it back
(lifecycle_delivery, once per cancel or pause).

Switches:
  CANCEL_FLOW=off|owner|on   the routes (default owner: the platform
                             owner's own church, until the screen ships
                             and a Thursday flip). Off, they answer 409.
  PLAN_CANCEL_NOTICE=on|off  the record, Kevin's alert and the owner's
                             email for every door (default on).
"""

from __future__ import annotations

import asyncio
import logging
import os
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth_supabase import AuthedUser, require_user
from lead_admin import require_owner

logger = logging.getLogger("plan_cancel")

router = APIRouter(prefix="/billing/cancel", tags=["billing"])
platform_router = APIRouter(prefix="/platform/billing", tags=["platform-billing"],
                            dependencies=[Depends(require_owner)])

TZ = ZoneInfo("America/New_York")
TABLE = "/plan_cancellations"
MIGRATION = "supabase/APPLY-2026-11-30-plan-cancellations.sql"

# The reasons, in the order the screen offers them. The keys are Stripe's
# own cancellation feedback values, so one list serves the app, the portal
# and Stripe's cancellation_details.
REASONS = (
    ("too_expensive", "It costs more than we can do right now"),
    ("unused", "We didn't end up using it"),
    ("too_complex", "It was hard to learn or set up"),
    ("missing_features", "It's missing something we need"),
    ("switched_service", "We're going with something else"),
    ("low_quality", "Something didn't work the way it should"),
    ("customer_service", "We couldn't get the help we needed"),
    ("other", "Something else"),
)
REASON_LABEL = dict(REASONS)
NOTE_MAX = 1000
QUOTE_OPEN, QUOTE_CLOSE, ELLIPSIS = "“", "”", "…"

PAUSE_MAX_MONTHS = 3
PAUSE_EVERY_DAYS = 365
LADDERS = (("starter", "professional", "practice"),
           ("church_small", "church_growing", "church_established", "church_large"))
TERM_WORD = {("month", 1): "monthly", ("month", 3): "quarterly", ("year", 1): "yearly"}
TERM_SUFFIX = {"monthly": "", "quarterly": "_quarterly", "yearly": "_annual"}

_tasks: set = set()


# ─── Switches ────────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CANCEL_FLOW") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def open_for(business_id: Any) -> bool:
    """Off; the platform owner's own church; or everyone. A read that
    fails is a no."""
    m = mode()
    if m == "off" or not business_id:
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return bool(member_asks.platform_church(business_id))
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def notice_on() -> bool:
    return (os.environ.get("PLAN_CANCEL_NOTICE") or "on").strip().lower() != "off"


def pause_max_months() -> int:
    try:
        return min(PAUSE_MAX_MONTHS, max(0, int(os.environ.get("PLAN_PAUSE_MAX_MONTHS")
                                                 or PAUSE_MAX_MONTHS)))
    except ValueError:
        return PAUSE_MAX_MONTHS


# ─── Small helpers ───────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _at(ts: Any) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc) if ts else None
    except (TypeError, ValueError):
        return None


def _day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%A, %B} {local.day}"


def _short_day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%b} {local.day}"


def add_months(d: datetime, months: int, day: Optional[int] = None) -> datetime:
    """`months` later, on `day` of that month (default: d's own day), held
    to the month's last day. `day` is the plan's billing day: a plan billed
    on the 31st renews Feb 28 and then Mar 31, not Mar 28, so counting from
    the period end alone would drift a short month behind Stripe."""
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(day or d.day, monthrange(y, m)[1]))


def billing_day(sub: Dict[str, Any]) -> Optional[int]:
    """The day of the month Stripe bills this plan on (its billing anchor)."""
    anchor = _at(sub.get("billing_cycle_anchor"))
    return anchor.day if anchor else None


def clean_reason(reason: Optional[str]) -> Optional[str]:
    r = (reason or "").strip().lower()
    return r if r in REASON_LABEL else None


def clean_note(note: Optional[str]) -> Optional[str]:
    n = " ".join((note or "").split())
    return n[:NOTE_MAX] or None


def why_words(reason: Optional[str], note: Optional[str], most: int = 110) -> str:
    """The reason and the note as one short phrase for an alert, or ""."""
    bits = []
    if reason and REASON_LABEL.get(reason):
        bits.append(REASON_LABEL[reason])
    if note:
        cut = note[:most].rstrip() + (ELLIPSIS if len(note) > most else "")
        bits.append(f"{QUOTE_OPEN}{cut}{QUOTE_CLOSE}")
    return ". ".join(bits)


def _plan_of(sub: Dict[str, Any]) -> tuple:
    """(plan key, term word) of a subscription."""
    import stripe_billing as sb
    plan, price = sb._plan_item(sub)
    return plan, TERM_WORD.get(sb._term_of(price))


def _plan_name(plan: Optional[str]) -> str:
    import billing_limits
    return billing_limits.PLAN_DISPLAY.get(plan or "", "")


def smaller_plan(plan: Optional[str]) -> Optional[str]:
    """The next plan down the same ladder, or None at the bottom (or for a
    plan on no ladder: a founder seat, ChurchSavvy on its own)."""
    for ladder in LADDERS:
        if plan in ladder:
            i = ladder.index(plan)
            return ladder[i - 1] if i > 0 else None
    return None


def _period_end(sub: Dict[str, Any]) -> Optional[datetime]:
    import stripe_billing as sb
    return _at(sb._period_end(sub))


def is_ending(sub: Dict[str, Any]) -> bool:
    return bool(sub.get("cancel_at_period_end") or sub.get("cancel_at"))


def ends_at(sub: Dict[str, Any]) -> Optional[datetime]:
    """The day a plan set to end will end."""
    return _at(sub.get("cancel_at")) or _period_end(sub)


def paused_until(sub: Dict[str, Any]) -> Optional[datetime]:
    return _at((sub.get("pause_collection") or {}).get("resumes_at"))


def state_of(sub: Dict[str, Any]) -> str:
    if sub.get("pause_collection"):
        return "paused"
    return "ending" if is_ending(sub) else "active"


# ─── The pause, worked out ───────────────────────────────────────────

def pause_offer(sub: Dict[str, Any], now: datetime, *, once_a_year: bool = True) -> Dict[str, Any]:
    """Whether a pause is offered on this subscription, and for each
    length what it skips: {"offered", "why_not", "starts_at", "months":
    [{"months", "skips": [iso], "next_bill": iso, "resumes_at": iso}]}.
    The read-only window is starts_at (the paid period's end) to that
    length's next_bill. `once_a_year` off is Kevin's own pause."""
    most = pause_max_months()
    plan, term = _plan_of(sub)
    end = _period_end(sub)
    why = None
    if most <= 0:
        why = "not_offered"
    elif sub.get("status") != "active" or not end:
        why = "not_paid_up"
    elif sub.get("pause_collection"):
        why = "already_paused"
    elif term != "monthly":
        why = "not_monthly"
    elif once_a_year:
        last = _at((sub.get("metadata") or {}).get("last_pause_at"))
        if last and now - last < timedelta(days=PAUSE_EVERY_DAYS):
            why = "paused_this_year"
    if why:
        return {"offered": False, "why_not": why, "starts_at": None, "months": []}
    options = []
    on = billing_day(sub)
    for n in range(1, most + 1):
        skips = [add_months(end, k, on) for k in range(n)]
        options.append({"months": n, "skips": [_iso(s) for s in skips],
                        "next_bill": _iso(add_months(end, n, on)),
                        # A day after the last skipped bill: that bill is
                        # voided, and the one after it is charged.
                        "resumes_at": _iso(skips[-1] + timedelta(days=1))})
    return {"offered": True, "why_not": None, "starts_at": _iso(end), "months": options}


# ─── Who may, and the subscription ───────────────────────────────────

async def _owned(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    """The business, for its owner only (the same door as /billing/portal)."""
    import stripe_billing as sb
    biz = await sb._load_business(business_id)
    # stripe_billing._require_owner_of's rule, refused here in this
    # function's own body: the access sweep (ownership_sweep.py) doesn't
    # follow a gate reached through an import alias.
    if biz.get("owner_id") != user.id:
        raise HTTPException(403, "You don't own this business.")
    return biz


async def _held(biz: Dict[str, Any]) -> Dict[str, Any]:
    """The business's subscription as Stripe holds it now."""
    import stripe_billing as sb
    sub_id = sb._held_subscription(biz)
    if not sub_id:
        raise HTTPException(409, "There's no plan running here to cancel.")
    try:
        sub = await sb._stripe_get(f"/subscriptions/{quote(sub_id, safe='')}", [])
    except HTTPException:
        raise HTTPException(502, "We couldn't reach the billing service just now, so nothing "
                                 "has changed. Try again in a minute.")
    if sub.get("status") in ("canceled", "incomplete_expired"):
        raise HTTPException(409, "This plan has already ended.")
    return sub


def _require_open(business_id: str) -> None:
    if not open_for(business_id):
        raise HTTPException(409, "Cancelling from here isn't open yet. Use Manage Subscription "
                                 "on the Billing page.")


CARD_REFUSED = ("Your card didn't take the charge, so the plan is still paused and nothing has "
                "changed. Update your card under Manage Subscription and try again, or write to us.")


async def _change(sub_id: str, form: Dict[str, Any]) -> Dict[str, Any]:
    import stripe_billing as sb
    try:
        return await sb._stripe_post(f"/subscriptions/{quote(sub_id, safe='')}", form)
    except HTTPException as e:
        logger.warning(f"[cancel] stripe refused a change to {sub_id}: {e.status_code}")
        if e.status_code == 402:
            raise HTTPException(402, CARD_REFUSED)
        raise HTTPException(502, "The billing service didn't take that, so nothing has "
                                 "changed. Try again in a minute, or write to us.")


async def _write_reason(sub_id: str, reason: Optional[str], note: Optional[str]) -> None:
    """The reason onto Stripe's own cancellation_details (the win-back note
    reads it). Best effort: our own record already holds it."""
    if not (reason or note):
        return
    import stripe_billing as sb
    try:
        await sb._stripe_post(f"/subscriptions/{quote(sub_id, safe='')}", {
            "cancellation_details": {"feedback": reason, "comment": (note or "")[:500] or None}})
    except Exception as e:  # noqa: BLE001
        print(f"[cancel] reason not written to stripe for {sub_id}: {type(e).__name__}", flush=True)


async def _reread(sub_id: str) -> Optional[Dict[str, Any]]:
    """The subscription as Stripe holds it now, or None when it can't be read."""
    import stripe_billing as sb
    try:
        return await sb._stripe_get(f"/subscriptions/{quote(sub_id, safe='')}", [])
    except Exception:  # noqa: BLE001
        return None


def _anchored_now(sub: Dict[str, Any]) -> bool:
    """Whether the plan's billing day was just moved to now (Resume now's
    charge went through)."""
    anchor = _at(sub.get("billing_cycle_anchor"))
    return bool(anchor and abs((_now() - anchor).total_seconds()) < 900)


async def _unconfirmed(what: str, biz: Dict[str, Any], sub_id: str) -> None:
    """Stripe answered neither the change nor the re-read: Kevin looks."""
    try:
        import dev_alerts
        name = str(biz.get("name") or "A church")[:48]
        async with httpx.AsyncClient(timeout=15.0) as c:
            await dev_alerts.raise_alert(
                c, source="customers", kind=f"plan_{what}_unconfirmed",
                key=f"plan_{what}_unconfirmed:{sub_id}:{_now().date().isoformat()}", level="warn",
                title=f"Check Stripe: {name}'s {what} wasn't confirmed"[:90],
                body=(f"Stripe timed out on the {what} and on the re-read. The church was left "
                      f"{'unlocked' if what == 'pause' else 'as it was'}. Look at its subscription "
                      f"in Stripe and {what} it from Mission Control if needed.")[:220],
                nav="studio:platform-subscriptions")
    except Exception as e:  # noqa: BLE001
        print(f"[cancel] unconfirmed-{what} alert failed: {type(e).__name__}", flush=True)


async def _applied(biz: Dict[str, Any], sub: Dict[str, Any]) -> None:
    """The row follows at once, not when the webhook lands."""
    import stripe_billing as sb
    try:
        await sb._apply_subscription_state("customer.subscription.updated", sub, biz["id"])
    except Exception as e:  # noqa: BLE001 — the webhook writes it too
        logger.warning(f"[cancel] row not updated for {str(biz.get('id'))[:8]}: {e}")


# ─── The record ──────────────────────────────────────────────────────

def record(outcome: str, *, business_id: str, business_name: Optional[str], sub: Dict[str, Any],
           effective: Optional[datetime], reason: Optional[str] = None, note: Optional[str] = None,
           source: str = "app", months: Optional[int] = None, by_user: Optional[str] = None) -> bool:
    """One row in plan_cancellations. The app's write lands on top of a
    webhook's for the same cancel (merge); a webhook's never replaces the
    app's (ignore). False when it couldn't be written (the table isn't
    there yet, or the write failed): said in the log, never raised.
    Blocking."""
    if not (business_id and sub.get("id") and effective):
        return False
    plan, term = _plan_of(sub)
    row = {"business_id": business_id, "business_name": (business_name or None),
           "subscription_id": str(sub["id"]), "outcome": outcome, "ends_at": _iso(effective),
           "plan": plan, "term": term, "reason": clean_reason(reason), "note": clean_note(note),
           "source": source, "months": months, "by_user": by_user, "undone_at": None}
    how = "merge-duplicates" if source in ("app", "platform") else "ignore-duplicates"
    # return=representation on purpose: the helper answers None for an empty
    # body, and None is how it says the write failed. A webhook's write that
    # lands on an existing row answers [] (ignored), which is still a yes.
    try:
        import sb_clients
        got = sb_clients.sb_post_as_service(
            f"{TABLE}?on_conflict=subscription_id,outcome,ends_at", row,
            prefer=f"resolution={how},return=representation", redact=True)
    except Exception as e:  # noqa: BLE001
        got = None
        logger.warning(f"[cancel] record failed: {type(e).__name__}")
    if got is None:
        print(f"[cancel] {outcome} for {business_id[:8]} not recorded (is {MIGRATION} applied?)",
              flush=True)
        return False
    return True


def set_reason(sub_id: str, effective: Optional[datetime], reason: Optional[str],
               note: Optional[str]) -> None:
    """A reason that arrived after the cancel (the portal asks it second).
    Only fills a row that has none: what the church said in the app is
    never written over. Blocking, best effort."""
    if not (sub_id and effective and (reason or note)):
        return
    try:
        import sb_clients
        sb_clients.sb_patch_as_service(
            f"{TABLE}?subscription_id=eq.{quote(sub_id, safe='')}&outcome=eq.cancel"
            f"&ends_at=eq.{quote(_iso(effective), safe='')}&reason=is.null&note=is.null",
            {"reason": clean_reason(reason), "note": clean_note(note)}, redact=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[cancel] reason not recorded: {type(e).__name__}")


def mark_undone(sub_id: str, outcomes: str = "cancel,pause") -> None:
    """The church took its cancel or pause back. Blocking, best effort."""
    try:
        import sb_clients
        sb_clients.sb_patch_as_service(
            f"{TABLE}?subscription_id=eq.{quote(sub_id, safe='')}&outcome=in.({outcomes})"
            f"&undone_at=is.null&ends_at=gte.{quote(_iso(_now()), safe='')}",
            {"undone_at": _iso(_now())}, redact=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[cancel] undo not recorded: {type(e).__name__}")


# ─── Telling Kevin ───────────────────────────────────────────────────

def alert_words(kind: str, *, name: str, church: bool, plan: str, term: Optional[str],
                when: Optional[datetime], why: str = "", months: Optional[int] = None,
                ended_why: Optional[str] = None) -> tuple:
    """(title, body, level) of Kevin's alert. kind: cancel | reason | pause
    | smaller | keep | ended."""
    who = "church" if church else "customer"
    name = (name or f"A {who}")[:48]
    plan_line = ", ".join(x for x in (f"{plan} plan" if plan else "", term or "") if x)
    lead = f"{plan_line}. " if plan_line else ""
    day = _short_day(when) if when else ""
    reason = f" Why: {why}." if why else " No reason given."
    if kind == "cancel":
        return (f"{name} is cancelling",
                f"{lead}The plan ends {day}; they keep it until then.{reason}", "warn")
    if kind == "reason":
        return (f"Why {name} is cancelling", f"{why}.", "info")
    if kind == "pause":
        n = months or 1
        return (f"{name} paused for {n} month{'' if n == 1 else 's'}",
                f"{lead}Read-only until billing starts again {day}; giving stays on.{reason}", "info")
    if kind == "smaller":
        return (f"{name} moved to a smaller plan",
                f"Now on the {plan} plan, taken instead of cancelling.{reason}", "info")
    if kind == "keep":
        return (f"{name} is staying", f"{lead}They took their cancel or pause back.", "info")
    ended = {"cancellation_requested": "They cancelled.",
             "payment_failed": "The card kept failing and Stripe ended it.",
             "payment_disputed": "A payment was disputed."}.get(ended_why or "", "")
    return (f"{name}'s plan ended",
            f"{lead}{ended}{(' Why: ' + why + '.') if why else ''}".strip(), "warn")


async def tell_kevin(kind: str, key: str, **words: Any) -> Optional[str]:
    """One alert on the owner channel (source "customers": a push that
    opens Subscriptions). Never raises."""
    if not notice_on():
        return "off"
    try:
        import dev_alerts
        title, body, level = alert_words(kind, **words)
        async with httpx.AsyncClient(timeout=15.0) as c:
            return await dev_alerts.raise_alert(
                c, source="customers", kind=f"plan_{kind}", key=key, level=level,
                title=title[:90], body=body[:220], nav="studio:platform-subscriptions")
    except Exception as e:  # noqa: BLE001
        print(f"[cancel] owner alert ({kind}) failed: {type(e).__name__}", flush=True)
        return None


# ─── Telling the owner ───────────────────────────────────────────────

def _billing_link() -> str:
    from app_base import app_base_url
    return f"{app_base_url()}/?settings=billing"


def _support() -> str:
    try:
        import platform_addresses
        return platform_addresses.public_contact_email()
    except Exception:
        return "info@mysolutionist.app"


def owner_words(kind: str, *, name: str, church: bool, when: datetime,
                months: Optional[int] = None, starts: Optional[datetime] = None) -> tuple:
    """(subject, body) of the owner's one email. Plain text."""
    team = "your church team" if church else "your team"
    day = _day(when)
    if kind == "pause":
        n = months or 1
        span = "one month" if n == 1 else f"{n} months"
        begins = f" from {_day(starts)}" if starts else ""
        subject = f"{name}'s plan is paused until {day}"
        body = (f"Hi there,\n\n"
                f"{name}'s Solutionist plan is paused for {span}{begins}. Nothing is charged "
                f"during the pause, and it starts again by itself on {day}.\n\n"
                f"While it is paused, {team} can still look at everything and download it, giving "
                f"keeps working (your give page, gifts and statements), and your website stays "
                f"up. Everything else waits: Chief, texts and emails, adding or changing "
                f"anything, kids check-in, clips and live streaming.\n\n"
                f"Resume any time and it all comes back at once. Sign in and open Billing:\n"
                f"   {_billing_link()}\n\n"
                f"If this wasn't you, reply to this email and we'll sort it out. A person reads it.\n\n"
                f"The Solutionist System\n{_support()}")
        return subject, body
    subject = f"{name}'s plan is set to end on {day}"
    body = (f"Hi there,\n\n"
            f"{name}'s Solutionist plan is set to end on {day}. You won't be charged again.\n\n"
            f"Until that day everything works as it does now for {team}. After it, nothing is "
            f"deleted: everything {name} kept here stays, and you can download all of it any time "
            f"from Settings, then Your Data.\n\n"
            f"Changed your mind? Sign in and open Billing to keep the plan:\n"
            f"   {_billing_link()}\n\n"
            f"If this wasn't you, reply to this email and we'll sort it out. A person reads it.\n\n"
            f"Thank you for the time you've spent with us.\n\n"
            f"The Solutionist System\n{_support()}")
    return subject, body


async def tell_owner(kind: str, biz: Dict[str, Any], when: Optional[datetime],
                     months: Optional[int] = None, starts: Optional[datetime] = None) -> str:
    """The owner's email, once per cancel or pause. Never raises."""
    import lifecycle_emails
    if not (notice_on() and lifecycle_emails.enabled()) or not when:
        return "off"
    if biz.get("is_sample") is True:
        return "sample"
    try:
        to = await lifecycle_emails._owner_email(str(biz.get("owner_id") or ""))
        if not to:
            return "no_email"
        church = lifecycle_emails._is_church(biz)
        name = (biz.get("name") or ("Your church" if church else "Your business")).strip()
        subject, body = owner_words(kind, name=name, church=church, when=when, months=months,
                                    starts=starts)
        from lifecycle_delivery import send_once
        sent = await send_once(f"business/{biz['id']}/plan_{kind}/{when.date().isoformat()}", dict(
            to_email=to, to_name=None,
            from_email=lifecycle_emails._from_email(), from_name=lifecycle_emails.FROM_NAME,
            subject=subject, body=body, reply_to=_support()))
        return "already_sent" if sent.get("already_sent") else "sent"
    except Exception as e:  # noqa: BLE001 — a suppressed address raises here too
        logger.warning(f"[cancel] owner email ({kind}) not sent: {type(e).__name__}")
        return "not_sent"


async def _safely(coro) -> None:
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        print(f"[cancel] notice failed: {type(e).__name__}: {e}", flush=True)


def _later(coro) -> None:
    """In the background: neither the church's click nor Stripe's webhook
    answer waits on a push or an email."""
    task = asyncio.create_task(_safely(coro))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _noted(kind: str, biz: Dict[str, Any], sub: Dict[str, Any], *, when: Optional[datetime],
                 reason: Optional[str], note: Optional[str], source: str,
                 months: Optional[int] = None, by_user: Optional[str] = None,
                 email: bool = True, starts: Optional[datetime] = None) -> None:
    """Record it, tell Kevin, tell the owner. Each step on its own: a
    failed record never costs Kevin the alert."""
    import lifecycle_emails
    business_id = str(biz.get("id") or "")
    church = lifecycle_emails._is_church(biz)
    plan, term = _plan_of(sub)
    if notice_on() and kind != "keep":
        await asyncio.to_thread(
            record, kind, business_id=business_id, business_name=biz.get("name"), sub=sub,
            effective=when, reason=reason, note=note, source=source, months=months, by_user=by_user)
    stamp = when.date().isoformat() if when else "now"
    await tell_kevin(kind, f"plan_{kind}:{sub.get('id')}:{stamp}",
                     name=str(biz.get("name") or ""), church=church, plan=_plan_name(plan),
                     term=term, when=when, why=why_words(clean_reason(reason), clean_note(note)),
                     months=months)
    if email and kind in ("cancel", "pause"):
        await tell_owner(kind, biz, when, months, starts)


# ─── The routes ──────────────────────────────────────────────────────

class CancelBody(BaseModel):
    business_id: str
    reason: Optional[str] = Field(default=None, max_length=40)
    note: Optional[str] = Field(default=None, max_length=NOTE_MAX)


class PauseBody(CancelBody):
    months: int = Field(default=1, ge=1, le=PAUSE_MAX_MONTHS)


class KeepBody(BaseModel):
    business_id: str


@router.get("/options")
async def cancel_options(business_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """What the cancel screen shows. Reads only."""
    biz = await _owned(business_id, user)
    if not open_for(business_id):
        return {"ok": True, "open": False}
    sub = await _held(biz)
    plan, term = _plan_of(sub)
    down = smaller_plan(plan)
    import plan_pause
    return {
        "ok": True, "open": True,
        "state": state_of(sub),
        "plan": {"key": plan, "name": _plan_name(plan), "term": term},
        "ends_on": _iso(ends_at(sub)),
        "paused_until": _iso(paused_until(sub)),
        # The read-only window, as the banner says it (plan_pause.describe).
        "pause_now": await asyncio.to_thread(plan_pause.describe, business_id),
        "reasons": [{"key": k, "label": label} for k, label in REASONS],
        "pause": pause_offer(sub, _now()),
        "smaller": {"plan": down, "name": _plan_name(down)} if down else None,
    }


@router.post("")
async def cancel_plan(body: CancelBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Set the plan to end at the period end, with the reason."""
    biz = await _owned(body.business_id, user)
    _require_open(body.business_id)
    import sample_church
    await sample_church.refuse_async(biz, "cancel")
    sub = await _held(biz)
    reason, note = clean_reason(body.reason), clean_note(body.note)
    when = ends_at(sub)
    if not is_ending(sub):
        # cancel_via marks this cancel as made here, for this period, so the
        # webhook that follows doesn't tell Kevin a second time.
        sub = await _change(str(sub["id"]), {
            "cancel_at_period_end": True,
            "metadata": {"cancel_via": f"app:{int(when.timestamp()) if when else 0}",
                         "cancel_reason": reason or ""}})
        when = ends_at(sub) or when
        await _applied(biz, sub)
    await _write_reason(str(sub["id"]), reason, note)
    _later(_noted("cancel", biz, sub, when=when, reason=reason, note=note, source="app",
                  by_user=str(user.id)))
    return {"ok": True, "state": "ending", "ends_on": _iso(when)}


NOT_OFFERED = {
    "not_monthly": "A pause is for plans paid monthly. Write to us and we'll work "
                   "something out for yours.",
    "paused_this_year": "This plan was already paused in the last twelve months.",
    "already_paused": "This plan is already paused.",
    "not_paid_up": "A pause needs the last bill paid first. Fix the card under "
                   "Manage Subscription, then try again.",
}


async def start_pause(biz: Dict[str, Any], sub: Dict[str, Any], months: int, *, by: str,
                      by_user: Optional[str], reason: Optional[str] = None,
                      note: Optional[str] = None, once_a_year: bool = True) -> Dict[str, Any]:
    """Pause this subscription for `months`: the read-only window is
    recorded FIRST (a pause nobody recorded would be free months), then
    Stripe stops the bills. If Stripe refuses, the record is taken back."""
    import plan_pause
    now = _now()
    offer = pause_offer(sub, now, once_a_year=once_a_year)
    choice = next((m for m in offer["months"] if m["months"] == months), None)
    if not choice:
        raise HTTPException(409, NOT_OFFERED.get(offer["why_not"] or "",
                                                 "A pause that long isn't offered."))
    starts = datetime.fromisoformat(offer["starts_at"].replace("Z", "+00:00"))
    resumes = datetime.fromisoformat(choice["resumes_at"].replace("Z", "+00:00"))
    next_bill = datetime.fromisoformat(choice["next_bill"].replace("Z", "+00:00"))
    business_id = str(biz["id"])
    recorded = await asyncio.to_thread(
        plan_pause.start, business_id, subscription_id=str(sub["id"]), starts_at=starts,
        until=next_bill, months=months, by=by, by_user=by_user)
    if not recorded:
        raise HTTPException(503, "Pausing is being switched on. Try again shortly.")
    sub_id = str(sub["id"])
    try:
        sub = await _change(sub_id, {
            "pause_collection": {"behavior": "void", "resumes_at": int(resumes.timestamp())},
            "cancel_at_period_end": False,
            "metadata": {"last_pause_at": str(int(now.timestamp())), "pause_months": str(months),
                         "cancel_via": "", "cancel_reason": reason or ""}})
    except Exception as e:  # noqa: BLE001 — a refusal, or a timeout that tells us nothing
        # What did Stripe do? A timeout can mean "paused" as easily as "not
        # paused", and the row has to match the bills: a row with no pause
        # behind it is a church billed AND locked (M-12 review, must-fix 2).
        really = await _reread(sub_id)
        if really is not None and really.get("pause_collection"):
            sub = really                              # it did pause: carry on
        else:
            await asyncio.to_thread(plan_pause.end, business_id, "not_started")
            if really is None:
                # Neither answer could be read. The church is left unlocked
                # (never billed and locked); Kevin checks Stripe.
                _later(_unconfirmed("pause", biz, sub_id))
            if isinstance(e, HTTPException):
                raise
            raise HTTPException(502, "We couldn't reach the billing service just now, so nothing "
                                     "has changed. Try again in a minute.")
    await _applied(biz, sub)
    _later(_noted("pause", biz, sub, when=next_bill, reason=reason, note=note,
                  source="app" if by == "owner" else "platform", months=months, by_user=by_user,
                  starts=starts))
    return {"ok": True, "state": "scheduled" if now < starts else "paused",
            "starts_at": _iso(starts), "paused_until": _iso(next_bill),
            "next_bill": _iso(next_bill), "skips": choice["skips"]}


async def resume(biz: Dict[str, Any], sub: Dict[str, Any], *, by_user: Optional[str],
                 source: str = "app") -> Dict[str, Any]:
    """Take a cancel or a pause back. Inside the read-only window this is
    "Resume now": the pause comes off, the billing day moves to today and
    the card is charged for a new period, and nothing changes unless the
    card takes it. Before the window opens (or for a cancel) nothing is
    charged: the plan simply carries on."""
    import plan_pause
    business_id = str(biz["id"])
    row = await asyncio.to_thread(plan_pause.window, business_id)
    pause_state = plan_pause.state_of(row)
    if state_of(sub) == "active" and not pause_state:
        return {"ok": True, "state": "active", "changed": False}
    form: Dict[str, Any] = {"metadata": {"cancel_via": "", "cancel_reason": ""}}
    if sub.get("cancel_at_period_end"):
        form["cancel_at_period_end"] = False
    elif sub.get("cancel_at"):
        form["cancel_at"] = ""
    if sub.get("pause_collection"):
        form["pause_collection"] = ""
    charged = pause_state == "paused"
    if charged:
        form.update({"pause_collection": "", "billing_cycle_anchor": "now",
                     "proration_behavior": "none", "payment_behavior": "error_if_incomplete"})
    sub_id = str(sub["id"])
    try:
        updated = await _change(sub_id, form)
    except Exception as e:  # noqa: BLE001
        if isinstance(e, HTTPException) and e.status_code == 402:
            raise                                     # the card refused: nothing changed, said plainly
        # A timeout after Stripe charged would leave a church that has paid
        # still locked (M-12 review, must-fix 2). Ask Stripe what is true.
        really = await _reread(sub_id)
        resumed = (really is not None and not really.get("pause_collection") and not is_ending(really)
                   and (not charged or _anchored_now(really)))
        if not resumed:
            if really is None and charged:
                _later(_unconfirmed("resume", biz, sub_id))
            if isinstance(e, HTTPException):
                raise
            raise HTTPException(502, "We couldn't reach the billing service just now. Check "
                                     "Billing in a minute: if the plan is on, there's nothing more to do.")
        updated = really
    if pause_state:
        await asyncio.to_thread(plan_pause.end, business_id, "resumed" if charged else "taken_back")
    await _applied(biz, updated)
    await asyncio.to_thread(mark_undone, str(sub["id"]))
    _later(_noted("keep", biz, updated, when=_period_end(updated), reason=None, note=None,
                  source=source, by_user=by_user, email=False))
    return {"ok": True, "state": "active", "changed": True, "charged_today": charged}


@router.post("/pause")
async def pause_plan(body: PauseBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Pause for 1 to 3 months instead of cancelling."""
    biz = await _owned(body.business_id, user)
    _require_open(body.business_id)
    import sample_church
    await sample_church.refuse_async(biz, "pause")
    sub = await _held(biz)
    return await start_pause(biz, sub, body.months, by="owner", by_user=str(user.id),
                             reason=clean_reason(body.reason), note=clean_note(body.note))


@router.post("/smaller")
async def smaller_instead(body: CancelBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Move to the next plan down instead of cancelling: the same switch
    the Billing page's plan cards make (stripe_billing.create_checkout),
    with the reason kept."""
    biz = await _owned(body.business_id, user)
    _require_open(body.business_id)
    sub = await _held(biz)
    plan, term = _plan_of(sub)
    down = smaller_plan(plan)
    if not down or term not in TERM_SUFFIX:
        raise HTTPException(409, "There's no smaller plan than the one you're on.")
    asked = down + TERM_SUFFIX[term]
    if not (os.environ.get(f"STRIPE_PRICE_ID_{asked.upper()}") or "").strip():
        # create_checkout falls back to the default price for a plan with
        # none set, and that could be a bigger plan.
        raise HTTPException(409, "The smaller plan isn't open on your billing term. Write to "
                                 "us and we'll move you.")
    import stripe_billing as sb
    out = await sb.create_checkout(sb.CheckoutBody(business_id=body.business_id, plan=asked), user)
    if not (isinstance(out, dict) and out.get("switched")):
        raise HTTPException(409, "We couldn't move this plan from here. Write to us and "
                                 "we'll do it for you.")
    reason, note = clean_reason(body.reason), clean_note(body.note)
    # The switched subscription, read again: its plan item is the new plan.
    fresh = await sb._current_subscription(str(sub["id"])) or sub
    _later(_noted("smaller", biz, fresh, when=_period_end(fresh) or _period_end(sub),
                  reason=reason, note=note, source="app", by_user=str(user.id), email=False))
    return {"ok": True, "state": "active", "plan": down, "plan_name": _plan_name(down)}


@router.post("/keep")
async def keep_plan(body: KeepBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Take a cancel or a pause back ("Resume now" on the banner). Open
    whenever there is one to take back, whatever the switch says: staying
    is never refused."""
    biz = await _owned(body.business_id, user)
    sub = await _held(biz)
    return await resume(biz, sub, by_user=str(user.id))


# ─── Every other door: the webhook ───────────────────────────────────

def _made_here(sub: Dict[str, Any]) -> bool:
    """Whether this pending cancel was made by the routes above (which
    already recorded it and told Kevin)."""
    mark = str((sub.get("metadata") or {}).get("cancel_via") or "")
    when = ends_at(sub)
    return bool(when) and mark == f"app:{int(when.timestamp())}"


async def _business_for(business_id: Optional[str], sub: Dict[str, Any]) -> Dict[str, Any]:
    import stripe_billing as sb
    if business_id:
        try:
            return await sb._load_business(business_id)
        except Exception:  # noqa: BLE001 — a deleted business still gets its alert
            pass
    meta = sub.get("metadata") or {}
    return {"id": business_id or "", "name": meta.get("business_name") or "", "type": ""}


async def on_subscription_event(event: Dict[str, Any], sub: Dict[str, Any],
                                business_id: Optional[str]) -> str:
    """A subscription event from Stripe: a cancel made in the billing
    portal, its reason arriving a moment later, or the plan ending. `sub`
    is the subscription as Stripe holds it now. Returns what was done.
    Never raises."""
    if not notice_on():
        return "off"
    try:
        etype = event.get("type") or ""
        obj = (event.get("data") or {}).get("object") or {}
        prev = (event.get("data") or {}).get("previous_attributes") or {}
        details = sub.get("cancellation_details") or {}
        reason, note = clean_reason(details.get("feedback")), clean_note(details.get("comment"))
        biz = await _business_for(business_id, sub)
        if biz.get("is_sample") is True:
            return "sample"
        if etype == "customer.subscription.deleted":
            if biz.get("id"):
                import plan_pause
                await asyncio.to_thread(plan_pause.end, str(biz["id"]), "plan_ended")
            when = _at(sub.get("ended_at") or sub.get("canceled_at")) or _now()
            await asyncio.to_thread(
                record, "ended", business_id=str(biz.get("id") or ""), business_name=biz.get("name"),
                sub=sub, effective=when, reason=reason, note=note, source="stripe")
            import lifecycle_emails
            plan, term = _plan_of(sub)
            await tell_kevin("ended", f"plan_ended:{sub.get('id')}", name=str(biz.get("name") or ""),
                             church=lifecycle_emails._is_church(biz), plan=_plan_name(plan), term=term,
                             when=when, why=why_words(reason, note), ended_why=details.get("reason"))
            return "ended"
        if etype != "customer.subscription.updated":
            return "nothing"
        if prev.get("pause_collection") and not sub.get("pause_collection") and biz.get("id"):
            # Stripe's pause came off. By itself, a day after the last
            # skipped bill, is the plan: the church stays read-only until
            # its next bill is due. EARLIER than that, someone lifted it in
            # the Stripe dashboard, and the church must not stay locked
            # behind a pause that no longer exists.
            import plan_pause
            row = await asyncio.to_thread(plan_pause.window, biz["id"])
            if plan_pause.state_of(row):
                starts = plan_pause._parse(row.get("starts_at"))
                due = (add_months(starts, int(row.get("months") or 1) - 1, billing_day(sub))
                       if starts else None)
                if due and _now() < due:
                    await asyncio.to_thread(plan_pause.end, str(biz["id"]), "lifted_in_stripe")
                    await _noted("keep", biz, sub, when=_period_end(sub), reason=None, note=None,
                                 source="portal", email=False)
                    return "pause_lifted"
        if not is_ending(sub):
            was_ending = prev.get("cancel_at_period_end") is True or bool(prev.get("cancel_at"))
            if not was_ending:
                return "nothing"
            # Taken back (the portal's "Don't cancel", or /keep above:
            # the same alert key, so Kevin hears once).
            if sub.get("pause_collection"):
                # The cancel was taken back BY pausing: the cancel row is
                # undone, the new pause row is not, and it isn't "staying".
                await asyncio.to_thread(mark_undone, str(sub.get("id") or ""), "cancel")
                return "paused_instead"
            await asyncio.to_thread(mark_undone, str(sub.get("id") or ""))
            await _noted("keep", biz, sub, when=_period_end(sub), reason=None, note=None,
                         source="portal", email=False)
            return "keep"
        turned_on = ((prev.get("cancel_at_period_end") is False and obj.get("cancel_at_period_end"))
                     or ("cancel_at" in prev and prev["cancel_at"] is None and obj.get("cancel_at")))
        if turned_on:
            if _made_here(sub):
                return "made_here"
            await _noted("cancel", biz, sub, when=ends_at(sub), reason=reason, note=note,
                         source="portal")
            return "cancel"
        if "cancellation_details" in prev and (reason or note) and not _made_here(sub):
            # The portal sent the reason after the cancel.
            when = ends_at(sub)
            await asyncio.to_thread(set_reason, str(sub.get("id") or ""), when, reason, note)
            import lifecycle_emails
            await tell_kevin("reason", f"plan_reason:{sub.get('id')}:{when.date() if when else ''}",
                             name=str(biz.get("name") or ""), church=lifecycle_emails._is_church(biz),
                             plan="", term=None, when=when, why=why_words(reason, note, most=160))
            return "reason"
        return "nothing"
    except Exception as e:  # noqa: BLE001
        print(f"[cancel] webhook notice failed: {type(e).__name__}: {e}", flush=True)
        return "failed"


def schedule(event: Dict[str, Any], sub: Dict[str, Any], business_id: Optional[str]) -> None:
    """From the webhook, in the background."""
    _later(on_subscription_event(event, sub, business_id))


# ─── Mission Control ─────────────────────────────────────────────────

class PlatformPauseBody(BaseModel):
    business_id: str
    months: int = Field(default=1, ge=1, le=PAUSE_MAX_MONTHS)
    note: Optional[str] = Field(default=None, max_length=NOTE_MAX)


@platform_router.post("/pause")
async def platform_pause(body: PlatformPauseBody, owner=Depends(require_owner)) -> Dict[str, Any]:
    """Kevin pauses a church from Mission Control: the same pause, without
    the cancel-flow switch or the once-a-year limit. Owner only."""
    import stripe_billing as sb
    biz = await sb._load_business(body.business_id)
    sub = await _held(biz)
    return await start_pause(biz, sub, body.months, by="platform",
                             by_user=str(getattr(owner, "id", "") or "") or None,
                             note=clean_note(body.note), once_a_year=False)


@platform_router.post("/resume")
async def platform_resume(body: KeepBody, owner=Depends(require_owner)) -> Dict[str, Any]:
    """Kevin resumes a church from Mission Control. Inside the pause this
    charges the church's card for a new period, like its own Resume now."""
    import stripe_billing as sb
    biz = await sb._load_business(body.business_id)
    sub = await _held(biz)
    return await resume(biz, sub, by_user=str(getattr(owner, "id", "") or "") or None,
                        source="platform")


@platform_router.get("/cancellations")
async def cancellations(limit: int = 100) -> Dict[str, Any]:
    """The latest cancels, pauses and smaller plans with their reasons,
    and a count by reason. Owner only."""
    limit = max(1, min(int(limit), 500))
    try:
        import sb_clients
        rows = await asyncio.to_thread(
            sb_clients.sb_get_as_service,
            f"{TABLE}?select=id,created_at,business_id,business_name,outcome,ends_at,plan,term,"
            f"reason,note,source,months,undone_at&order=created_at.desc&limit={limit}")
    except Exception:  # noqa: BLE001
        rows = None
    if rows is None:
        return {"ok": True, "applied": False, "migration": MIGRATION, "rows": [], "reasons": []}
    counts: Dict[str, int] = {}
    for r in rows:
        r["plan_name"] = _plan_name(r.get("plan"))
        r["reason_label"] = REASON_LABEL.get(r.get("reason") or "")
        if r.get("outcome") in ("cancel", "pause", "smaller") and not r.get("undone_at"):
            key = r.get("reason") or "none"
            counts[key] = counts.get(key, 0) + 1
    reasons: List[Dict[str, Any]] = sorted(
        ({"key": k, "label": REASON_LABEL.get(k, "No reason given"), "count": n}
         for k, n in counts.items()), key=lambda x: -x["count"])
    return {"ok": True, "applied": True, "rows": rows, "reasons": reasons}
