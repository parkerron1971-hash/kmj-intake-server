"""
care_month.py — a month on us, for a church in a hard season.

Kevin, 2026-11-30 (via KAI). When a church says money is tight in the cancel
or pause flow, the answer depends on how long it has paid:

  12 or more paid months   AUTOMATIC. It reads "You've been with us since
                           <month year>. Your next month is on us, with
                           everything working. No forms, no catch." One tap
                           puts a one-time 100%-off coupon on its next bill.
                           Full access: this is not the paused limits.
  6 to 11 paid months      A PERSON DECIDES. The church is asked to "Tell us
                           what's happening"; its note becomes a ticket to
                           the support team, and Kevin or staff can grant the
                           same care month from Mission Control, with a note.
  under 6                  "Tell us what's happening" goes to the team as a
                           ticket. No grant: they can still offer a pause.

Never more than one care month in twelve months, only for a plan in good
standing (active, paid up, not paused), and only on a plan paid MONTHLY: on
a yearly or three-monthly plan "100% off the next bill" would be a whole
year or quarter, so those churches write to the team instead.

After the care month the plan carries on at its own price: the coupon is
Stripe's duration "once", so it comes off by itself, and a founding church
is still on its founding price (the price is untouched; only that one bill
is discounted). Any discount the plan already had is kept beside it.

EVERY CARE MONTH IS LOGGED in care_months (supabase/APPLY-2026-11-30-care-
months.sql): who, when, what it cost us (the bill it waived), whether it
was automatic or a person's decision, and by whom. Whether the church
stayed is read live from its plan, never stored. summary() is the count
the owner scoreboard reads.

Idempotent: the log row is CLAIMED first, one per church per bill
(business_id, bill_date). A second tap, a retry or a second replica finds
the claim and changes nothing. If Stripe then refuses, the claim is taken
back so the church can try again. Kevin gets one alert per care month, and
the owner one plain email.

Routes: /billing/care/* for the church's owner (options, accept, tell);
/platform/billing/care* for Kevin and the support team (the log, grant).

Switch: CARE_MONTH=off|owner|on (default owner: the platform owner's own
church, until the screen ships and a Thursday flip). Off, the church's
routes answer open: false / 409; the team's grant still works.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth_supabase import AuthedUser, require_user
from support_staff import SupportUser, require_support

logger = logging.getLogger("care_month")

router = APIRouter(prefix="/billing/care", tags=["billing"])
platform_router = APIRouter(prefix="/platform/billing", tags=["platform-billing"])

TZ = ZoneInfo("America/New_York")
TABLE = "/care_months"
MIGRATION = "supabase/APPLY-2026-11-30-care-months.sql"
COUPON_ID = "care-month"
AUTO_MONTHS = 12
ASK_MONTHS = 6
EVERY_DAYS = 365
NOTE_MAX = 2000
STAYED_AFTER_DAYS = 45       # before this, "did they stay" is too early to say

_tasks: set = set()


# ─── Switch and small helpers ────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CARE_MONTH") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def open_for(business_id: Any) -> bool:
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


def coupon_id() -> str:
    return (os.environ.get("CARE_MONTH_COUPON_ID") or COUPON_ID).strip() or COUPON_ID


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _at(ts: Any) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc) if ts else None
    except (TypeError, ValueError):
        return None


def _parse(value: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _month_year(d: datetime) -> str:
    return f"{d.astimezone(TZ):%B %Y}"


def _day(d: datetime) -> str:
    local = d.astimezone(TZ)
    return f"{local:%A, %B} {local.day}"


def _dollars(cents: Any) -> str:
    try:
        c = int(cents or 0)
    except (TypeError, ValueError):
        return ""
    if c <= 0:
        return ""
    return f"${c // 100:,}" if c % 100 == 0 else f"${c / 100:,.2f}"


def clean_note(note: Optional[str]) -> Optional[str]:
    n = " ".join((note or "").split())
    return n[:NOTE_MAX] or None


# ─── Who is offered what ─────────────────────────────────────────────

def paid_months(invoices: List[Dict[str, Any]]) -> Dict[str, Any]:
    """From a customer's paid invoices: how many plan bills it has paid
    (a bill with money on it that started or renewed the plan), and the
    first one's day. Upgrades, credit packs and $0 bills don't count."""
    paid = [i for i in invoices or []
            if int(i.get("amount_paid") or 0) > 0
            and (i.get("billing_reason") in ("subscription_create", "subscription_cycle"))]
    first = min((int(i.get("created") or 0) for i in paid), default=0)
    return {"months": len(paid), "since": _at(first)}


def tier_for(*, months: int, monthly: bool, good_standing: bool, used_recently: bool) -> str:
    """auto | ask | tell | used. Pure: the whole rule in one place."""
    if used_recently:
        return "used"
    if not (monthly and good_standing):
        return "tell"
    if months >= AUTO_MONTHS:
        return "auto"
    return "ask" if months >= ASK_MONTHS else "tell"


def words_for(tier: str, since: Optional[datetime], last: Optional[datetime] = None) -> str:
    if tier == "auto" and since:
        return (f"You've been with us since {_month_year(since)}. Your next month is on us, with "
                f"everything working. No forms, no catch.")
    if tier == "used" and last:
        return (f"Your care month was {_month_year(last)}, and there's one in any twelve months. "
                f"A pause may help now, or tell us what's happening.")
    return "Tell us what's happening, and a person on our team will write back."


async def _owned(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    """The business, for its owner only (the same door as /billing/portal)."""
    import stripe_billing as sb
    biz = await sb._load_business(business_id)
    if biz.get("owner_id") != user.id:
        raise HTTPException(403, "You don't own this business.")
    return biz


async def _subscription(biz: Dict[str, Any]) -> Dict[str, Any]:
    import stripe_billing as sb
    sub_id = sb._held_subscription(biz)
    if not sub_id:
        raise HTTPException(409, "There's no plan running here.")
    try:
        return await sb._stripe_get(f"/subscriptions/{quote(sub_id, safe='')}", [])
    except HTTPException:
        raise HTTPException(502, "We couldn't reach the billing service just now, so nothing "
                                 "has changed. Try again in a minute.")


def last_care(business_id: str) -> Optional[Dict[str, Any]]:
    """The church's most recent care month, or None. Raises on a failed
    read: eligibility never guesses that there was none. Blocking."""
    import sb_clients
    rows = sb_clients.sb_get_as_service(
        f"{TABLE}?business_id=eq.{quote(str(business_id), safe='')}"
        f"&select=id,granted_at,bill_date,granted_by&order=granted_at.desc&limit=1")
    if rows is None:
        raise RuntimeError("care_months unreadable")
    return rows[0] if rows else None


async def standing(biz: Dict[str, Any], sub: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    """Everything eligibility turns on, read from Stripe and our own log:
    {tier, months, since, monthly, good_standing, last, bill_at}."""
    import stripe_billing as sb
    _plan, price = sb._plan_item(sub)
    monthly = sb._term_of(price) == ("month", 1)
    good = (sub.get("status") == "active" and not sub.get("pause_collection"))
    try:
        import plan_pause                       # a paused church is not in good standing
        good = good and not await asyncio.to_thread(plan_pause.window, biz.get("id"))
    except ImportError:
        pass
    customer = str(sub.get("customer") or biz.get("stripe_customer_id") or "")
    got = await sb._stripe_get("/invoices", [("customer", customer), ("status", "paid"),
                                             ("limit", "100")])
    paid = paid_months(got.get("data") or [])
    last = await asyncio.to_thread(last_care, str(biz["id"]))
    last_at = _parse((last or {}).get("granted_at"))
    used = bool(last_at and now - last_at < timedelta(days=EVERY_DAYS))
    return {"tier": tier_for(months=paid["months"], monthly=monthly, good_standing=good,
                             used_recently=used),
            "months": paid["months"], "since": paid["since"], "monthly": monthly,
            "good_standing": good, "last": last_at, "bill_at": _at(sb._period_end(sub))}


# ─── Granting ────────────────────────────────────────────────────────

def _items_total(sub: Dict[str, Any]) -> int:
    total = 0
    for it in ((sub.get("items") or {}).get("data")) or []:
        try:
            total += int((it.get("price") or {}).get("unit_amount") or 0) * int(it.get("quantity") or 1)
        except (TypeError, ValueError):
            pass
    return total


async def next_bill_cents(sub: Dict[str, Any]) -> int:
    """What the next bill would have been: Stripe's preview (a read), else
    the plan's own prices added up. This is what the care month costs us."""
    import stripe_billing as sb
    try:
        inv = await sb._stripe_post("/invoices/create_preview", {"subscription": str(sub.get("id") or "")})
        if inv.get("amount_due") is not None:
            return max(0, int(inv["amount_due"]))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[care] preview unreadable: {type(e).__name__}")
    return _items_total(sub)


def claim(row: Dict[str, Any]) -> Optional[bool]:
    """Write the log row, one per church per bill. True: this call owns the
    care month. False: it was already claimed (a second tap, a retry). None:
    the write failed (the table isn't there yet). Blocking."""
    try:
        import sb_clients
        got = sb_clients.sb_post_as_service(
            f"{TABLE}?on_conflict=business_id,bill_date", row,
            prefer="resolution=ignore-duplicates,return=representation", redact=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[care] claim failed: {type(e).__name__}")
        return None
    if got is None:
        return None
    return bool(got)


def unclaim(business_id: str, bill_date: str) -> None:
    """Stripe refused: take the claim back so the church can try again."""
    try:
        import sb_clients
        sb_clients.sb_delete_as_service(
            f"{TABLE}?business_id=eq.{quote(business_id, safe='')}&bill_date=eq.{bill_date}")
    except Exception as e:  # noqa: BLE001
        print(f"[care] claim for {business_id[:8]} not taken back: {type(e).__name__}", flush=True)


async def _ensure_coupon() -> str:
    """Our one care coupon: 100% off, once. Made the first time it's needed."""
    import stripe_billing as sb
    cid = coupon_id()
    try:
        await sb._stripe_get(f"/coupons/{quote(cid, safe='')}", [])
    except HTTPException:
        await sb._stripe_post("/coupons", {"id": cid, "percent_off": 100, "duration": "once",
                                           "name": "Care month"})
    return cid


def _kept_discounts(sub: Dict[str, Any]) -> List[Dict[str, str]]:
    """The discounts the plan already has, so the care coupon joins them
    instead of replacing them."""
    out = []
    for d in sub.get("discounts") or []:
        did = d if isinstance(d, str) else (d or {}).get("id")
        if did:
            out.append({"discount": str(did)})
    return out


async def grant(biz: Dict[str, Any], sub: Dict[str, Any], st: Dict[str, Any], *, by: str,
                by_user: Optional[str], note: Optional[str] = None) -> Dict[str, Any]:
    """Put the care month on the next bill. Claims the log row first;
    answers already=True when it was claimed before."""
    import stripe_billing as sb
    bill_at = st.get("bill_at")
    if not bill_at:
        raise HTTPException(409, "This plan has no next bill to cover. Write to us and we'll help.")
    business_id, bill_date = str(biz["id"]), bill_at.date().isoformat()
    plan, _price = sb._plan_item(sub)
    cost = await next_bill_cents(sub)
    owned = await asyncio.to_thread(claim, {
        "business_id": business_id, "business_name": biz.get("name") or None,
        "subscription_id": str(sub["id"]), "bill_date": bill_date, "granted_at": _iso(_now()),
        "granted_by": by, "granted_by_user": by_user, "note": clean_note(note),
        "cost_cents": cost, "plan": plan, "paid_months": int(st.get("months") or 0)})
    if owned is None:
        raise HTTPException(503, "Care months are being switched on. Try again shortly.")
    out = {"ok": True, "applied": True, "already": not owned, "bill_date": _iso(bill_at),
           "message": (f"Your next month is on us. Nothing is charged on {_day(bill_at)}, and "
                       f"everything keeps working.")}
    if not owned:
        return out
    try:
        cid = await _ensure_coupon()
        await sb._stripe_post(f"/subscriptions/{quote(str(sub['id']), safe='')}", {
            "discounts": _kept_discounts(sub) + [{"coupon": cid}],
            "cancel_at_period_end": False, "proration_behavior": "none",
            "metadata": {"care_month": bill_date}})
    except Exception as e:  # noqa: BLE001
        await asyncio.to_thread(unclaim, business_id, bill_date)
        logger.warning(f"[care] stripe refused the coupon for {business_id[:8]}: {type(e).__name__}")
        raise HTTPException(502, "The billing service didn't take that, so nothing has changed. "
                                 "Try again in a minute, or write to us.")
    _later(_told(biz, bill_at, cost=cost, by=by, months=int(st.get("months") or 0), note=note))
    print(f"[care] {business_id[:8]} care month on the {bill_date} bill ({by})", flush=True)
    return out


# ─── Telling Kevin and the owner ─────────────────────────────────────

def owner_words(*, name: str, church: bool, bill_at: datetime) -> tuple:
    team = "your church team" if church else "your team"
    body = (f"Hi there,\n\n"
            f"{name}'s next month with Solutionist is on us. Nothing is charged on "
            f"{_day(bill_at)}, and everything keeps working for {team}: nothing is paused "
            f"and nothing is switched off.\n\n"
            f"There's nothing to do. The month after, your plan carries on at its usual price.\n\n"
            f"If things are still tight then, tell us. A pause is there too, under Billing.\n\n"
            f"We're glad you're here.\n\n"
            f"The Solutionist System\n{_support()}")
    return f"{name}'s next month is on us", body


def _support() -> str:
    try:
        import platform_addresses
        return platform_addresses.public_contact_email()
    except Exception:
        return "info@mysolutionist.app"


async def _told(biz: Dict[str, Any], bill_at: datetime, *, cost: int, by: str, months: int,
                note: Optional[str]) -> None:
    import lifecycle_emails
    church = lifecycle_emails._is_church(biz)
    name = (biz.get("name") or ("A church" if church else "A customer")).strip()
    try:
        import dev_alerts
        how = "automatic" if by == "auto" else "granted by a person"
        amount = _dollars(cost)
        body = (f"{months} paid months. Their {bill_at.astimezone(TZ):%b} {bill_at.astimezone(TZ).day} "
                f"bill{(' of ' + amount) if amount else ''} is on us ({how}); everything keeps working."
                + (f" Note: {note[:90]}" if note else ""))
        async with httpx.AsyncClient(timeout=15.0) as c:
            await dev_alerts.raise_alert(
                c, source="customers", kind="care_month",
                key=f"care_month:{biz['id']}:{bill_at.date().isoformat()}", level="info",
                title=f"Care month: {name}"[:90], body=body[:220], nav="studio:platform-subscriptions")
    except Exception as e:  # noqa: BLE001
        print(f"[care] owner alert failed: {type(e).__name__}", flush=True)
    try:
        if not lifecycle_emails.enabled() or biz.get("is_sample") is True:
            return
        to = await lifecycle_emails._owner_email(str(biz.get("owner_id") or ""))
        if not to:
            return
        subject, body = owner_words(name=name, church=church, bill_at=bill_at)
        from lifecycle_delivery import send_once
        await send_once(f"business/{biz['id']}/care_month/{bill_at.date().isoformat()}", dict(
            to_email=to, to_name=None, from_email=lifecycle_emails._from_email(),
            from_name=lifecycle_emails.FROM_NAME, subject=subject, body=body, reply_to=_support()))
    except Exception as e:  # noqa: BLE001 — a suppressed address raises here too
        logger.warning(f"[care] owner email not sent: {type(e).__name__}")


async def _safely(coro) -> None:
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        print(f"[care] notice failed: {type(e).__name__}: {e}", flush=True)


def _later(coro) -> None:
    task = asyncio.create_task(_safely(coro))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


# ─── The church's routes ─────────────────────────────────────────────

class CareBody(BaseModel):
    business_id: str


class TellBody(BaseModel):
    business_id: str
    note: str = Field(..., min_length=1, max_length=NOTE_MAX)


def _answer(st: Dict[str, Any]) -> Dict[str, Any]:
    return {"ok": True, "open": True, "tier": st["tier"],
            "since": _iso(st["since"]), "paid_months": st["months"],
            "bill_date": _iso(st["bill_at"]) if st["tier"] == "auto" else None,
            "last_care_month": _iso(st["last"]),
            "message": words_for(st["tier"], st["since"], st["last"])}


@router.get("/options")
async def care_options(business_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """What the cancel or pause screen shows when the church says money is
    tight. Reads only."""
    biz = await _owned(business_id, user)
    if not open_for(business_id) or biz.get("is_sample") is True:
        return {"ok": True, "open": False}
    sub = await _subscription(biz)
    try:
        st = await standing(biz, sub, _now())
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 — can't tell: the church writes to us instead
        logger.warning(f"[care] standing unreadable: {type(e).__name__}")
        return {"ok": True, "open": True, "tier": "tell", "since": None, "paid_months": None,
                "bill_date": None, "last_care_month": None, "message": words_for("tell", None)}
    return _answer(st)


@router.post("/accept")
async def care_accept(body: CareBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """One tap: the next bill is on us. Only where it is automatic (12 or
    more paid months, good standing, none in twelve months); checked again
    here, never trusted from the screen."""
    biz = await _owned(body.business_id, user)
    if not open_for(body.business_id):
        raise HTTPException(409, "A care month isn't open here yet. Write to us and we'll help.")
    import sample_church
    await sample_church.refuse_async(biz, "care_month")
    sub = await _subscription(biz)
    try:
        st = await standing(biz, sub, _now())
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 — eligibility never guesses
        raise HTTPException(503, "We couldn't check that just now, so nothing has changed. "
                                 "Try again in a minute.")
    if st["tier"] == "used" and st["last"] and st["bill_at"]:
        # A second tap on the same care month: say yes again, change nothing.
        last = await asyncio.to_thread(last_care, str(biz["id"]))
        if (last or {}).get("bill_date") == st["bill_at"].date().isoformat():
            return {"ok": True, "applied": True, "already": True, "bill_date": _iso(st["bill_at"]),
                    "message": (f"Your next month is on us. Nothing is charged on "
                                f"{_day(st['bill_at'])}, and everything keeps working.")}
    if st["tier"] != "auto":
        raise HTTPException(409, {"error": "care_month_not_automatic", "tier": st["tier"],
                                  "message": words_for(st["tier"], st["since"], st["last"])})
    return await grant(biz, sub, st, by="auto", by_user=str(user.id))


@router.post("/tell")
async def care_tell(body: TellBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """"Tell us what's happening": the note becomes a ticket to the support
    team, who can grant a care month (6 or more paid months) or offer a
    pause."""
    biz = await _owned(body.business_id, user)
    import sample_church
    await sample_church.refuse_async(biz, "care_month")
    note = clean_note(body.note)
    if not note:
        raise HTTPException(422, "Tell us a little about what's happening.")
    months, tier = None, "tell"
    try:
        st = await standing(biz, await _subscription(biz), _now())
        months, tier = st["months"], st["tier"]
    except Exception as e:  # noqa: BLE001 — the note still reaches a person
        logger.warning(f"[care] standing unreadable for a note: {type(e).__name__}")
    name = biz.get("name") or "A church"
    can_grant = tier in ("auto", "ask")
    import sb_clients
    made = await asyncio.to_thread(sb_clients.sb_post_as_service, "/support_tickets", {
        "business_id": biz["id"], "category": "billing",
        "subject": f"CARE: {name} says money is tight"[:200],
        "message": (f"{name} wrote from the cancel or pause screen:\n\n{note}\n\n"
                    + (f"Paid months: {months}. " if months is not None else "")
                    + ("A care month can be granted from Mission Control, Subscriptions."
                       if can_grant else
                       "Not yet at 6 paid months (or not on a monthly plan in good standing), so "
                       "no care month; a pause can still be offered."))[:5000],
        "context": {"kind": "care_month", "tier": tier, "paid_months": months,
                    "can_grant": can_grant, "by_user": str(user.id)}})
    if made is None:
        raise HTTPException(502, "That didn't reach us. Try again in a minute, or email "
                                 f"{_support()}.")
    return {"ok": True, "sent": True,
            "message": "We got it. A person on our team will write back."}


# ─── Kevin and the support team ──────────────────────────────────────

class GrantBody(BaseModel):
    business_id: str
    note: Optional[str] = Field(default=None, max_length=NOTE_MAX)


def _team_only(who: SupportUser) -> None:
    """Solutionist's own people only: the platform owner or a confirmed
    support person. Depends(require_support) has already refused anyone
    else; this asks support_staff again in the handler's own body, where the
    access sweep (ownership_sweep.py) reads, since this route names any
    church's business_id."""
    import support_staff
    if support_staff.role_of(who) not in ("owner", "staff"):
        raise HTTPException(403, "Solutionist's own team only.")


@platform_router.post("/care/grant")
async def care_grant(body: GrantBody, who: SupportUser = Depends(require_support)) -> Dict[str, Any]:
    """Kevin or a support person grants the care month: one click and a
    note. The same rules, less the wait for 12 months: 6 or more paid
    months, a monthly plan in good standing, none in the last twelve."""
    # Called directly, never through to_thread: the access sweep only sees a
    # gate the handler calls itself. One short read for a staff login.
    _team_only(who)
    import stripe_billing as sb
    biz = await sb._load_business(body.business_id)
    sub = await _subscription(biz)
    st = await standing(biz, sub, _now())
    if st["tier"] not in ("auto", "ask"):
        why = {"used": "This church had a care month in the last twelve months.",
               "tell": ("A care month is for a monthly plan in good standing with 6 or more paid "
                        f"months. This one has {st['months']}"
                        + ("" if st["monthly"] else ", and isn't paid monthly")
                        + ("" if st["good_standing"] else ", and isn't in good standing")
                        + ". A pause can still be offered.")}[st["tier"]]
        raise HTTPException(409, why)
    return await grant(biz, sub, st, by="person", by_user=str(who.id), note=body.note)


def stayed(row: Dict[str, Any], biz: Optional[Dict[str, Any]], now: datetime) -> Optional[bool]:
    """Whether the church is still with us after its care month. None while
    it is too early to say."""
    granted = _parse(row.get("granted_at"))
    if not granted or now - granted < timedelta(days=STAYED_AFTER_DAYS):
        return None
    if not biz:
        return False                                   # the business is gone
    return (biz.get("subscription_status") in ("active", "trialing", "past_due")
            and not biz.get("cancel_at_period_end"))


def _rows(since: Optional[datetime] = None, limit: int = 200) -> Optional[List[Dict[str, Any]]]:
    import sb_clients
    path = (f"{TABLE}?select=id,business_id,business_name,bill_date,granted_at,granted_by,"
            f"granted_by_user,note,cost_cents,plan,paid_months&order=granted_at.desc&limit={limit}")
    if since:
        path += f"&granted_at=gte.{quote(_iso(since), safe='')}"
    rows = sb_clients.sb_get_as_service(path)
    if rows is None:
        return None
    ids = sorted({str(r.get("business_id")) for r in rows if r.get("business_id")})
    live: Dict[str, Dict[str, Any]] = {}
    if ids:
        got = sb_clients.sb_get_as_service(
            f"/businesses?id=in.({','.join(ids)})&select=id,subscription_status,cancel_at_period_end")
        if got is None:
            return None
        live = {str(b["id"]): b for b in got}
    now = _now()
    for r in rows:
        r["stayed"] = stayed(r, live.get(str(r.get("business_id"))), now)
    return rows


def summary(now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """The last twelve months of care months, counted: for the owner
    scoreboard and Mission Control. None when the log can't be read (never
    a zero for a failed read). Blocking."""
    now = now or _now()
    rows = _rows(since=now - timedelta(days=EVERY_DAYS), limit=1000)
    if rows is None:
        return None
    return {"count": len(rows),
            "automatic": sum(1 for r in rows if r.get("granted_by") == "auto"),
            "by_a_person": sum(1 for r in rows if r.get("granted_by") == "person"),
            "cost_cents": sum(int(r.get("cost_cents") or 0) for r in rows),
            "stayed": sum(1 for r in rows if r.get("stayed") is True),
            "left": sum(1 for r in rows if r.get("stayed") is False),
            "too_early": sum(1 for r in rows if r.get("stayed") is None)}


@platform_router.get("/care")
async def care_log(limit: int = 100, _who: SupportUser = Depends(require_support)) -> Dict[str, Any]:
    """Every care month: who, when, what it cost, automatic or a person's
    decision, and whether they stayed. Kevin and the support team."""
    limit = max(1, min(int(limit), 200))
    try:
        rows = await asyncio.to_thread(_rows, None, limit)
        counts = await asyncio.to_thread(summary)
    except Exception:  # noqa: BLE001
        rows, counts = None, None
    if rows is None:
        return {"ok": True, "applied": False, "migration": MIGRATION, "rows": [], "summary": None}
    return {"ok": True, "applied": True, "rows": rows, "summary": counts}
