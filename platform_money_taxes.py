"""Mission Control → Money → Taxes: the sales-tax check and the quarterly
estimated-tax reminders, for a single-member LLC.

Money desk step 3. Kevin, 2026-11-28 (money-4): Solutionist is a
single-member LLC and Stripe pays into a business account. Two questions:

  1. SALES TAX. Is Stripe Tax on, and which states would tax a software
     subscription sold to a church? Read live from the platform's Stripe
     account (GETs only: tax settings, registrations, how many plan
     subscriptions collect tax), plus a short, plain answer in the code
     (SALES_TAX + sales_tax_answer, whose first line comes from this read)
     that docs/SALES_TAX_CHECK.md says at length. Nothing is
     switched on here: registering in a state and turning on automatic tax
     are Kevin's calls, with his accountant.

  2. ESTIMATED TAXES. A single-member LLC's profit is the owner's income,
     so federal and state estimated taxes are due four times a year (Apr 15,
     Jun 15, Sep 15, Jan 15; platform_money.TAX_DATES). Each reminder covers
     its months and suggests an amount: the TAX share (platform_money's
     split, `tax_pct`, 30% unless Kevin changed it) of the profit those
     months — what Stripe paid into the bank (platform_stripe_landed, its
     fees already taken) less the month's bills (Money's own bills, on
     pace). A month not over yet is projected from today's plans. A
     suggestion, said so: the accountant sets the real amount.

Owner only. Totals only: no ids leave. A Stripe read that fails says so,
never reads as $0.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from calendar import monthrange
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, Query

import platform_money as pm
import platform_stripe_landed as landed_reader
from lead_admin import require_owner

logger = logging.getLogger("platform_money_taxes")
router = APIRouter(prefix="/platform/money", tags=["platform-money"],
                   dependencies=[Depends(require_owner)])

STRIPE_API = "https://api.stripe.com/v1"
HTTP_TIMEOUT = 10.0
READ_TIMEOUT = 25.0
CACHE_SECONDS = 600.0
FAIL_CACHE_SECONDS = 60.0

# (due month, due day, first month covered, last month covered, year offset
# of the covered months relative to the due date's year)
QUARTERS = ((4, 15, 1, 3, 0), (6, 15, 4, 5, 0), (9, 15, 6, 8, 0), (1, 15, 9, 12, -1))
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")

# The short answer for Kevin (2026-11-30). docs/SALES_TAX_CHECK.md has the
# long one and the sources. Kept as words, not rules: nothing here charges
# tax, and which states tax what changes every year. The answer's first
# line is built from what Stripe said on THIS read (sales_tax_answer): it is
# never a fixed all-clear (M-12 review, must-fix 2).
SALES_TAX: Dict[str, Any] = {
    "law": [
        "Michigan, where the business is, doesn't tax software sold as a subscription, and today's sales "
        "are far below every other state's line for having to register (most states: $100,000 of sales "
        "into that state in a year).",
        "When it matters: about 24 states and DC tax software subscriptions in some way (Texas, New York, "
        "Pennsylvania, Ohio, Washington, Tennessee and others). California and Colorado start on "
        "January 1, 2027. A church buying for itself is often exempt in those states, but only with the "
        "state's exemption certificate on file, and some states (Washington, Hawaii, New Mexico, Arizona) "
        "give churches no general exemption.",
        "Ask your accountant two things: whether the LLC should collect a church's exemption certificate "
        "at signup, and which state to watch first.",
    ],
    "watch_states": ["TX", "NY", "PA", "OH", "WA", "TN", "CA", "CO"],
    "threshold_cents": 10_000_000,
    "as_of": "2026-11-30",
}


def _states(regs: List[Dict[str, Any]]) -> str:
    names = [str(r.get("state") or r.get("country") or "?") for r in regs]
    return ", ".join(names[:-1]) + f" and {names[-1]}" if len(names) > 1 else (names[0] if names else "")


def sales_tax_answer(read: str, value: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """{verdict, answer}: what this read of Stripe says, then the law.

    verdict  clear       read, no registration, no plan collects tax
             registered  read, at least one state registration
             collecting  read, no registration, yet a plan has automatic tax on
             unknown     Stripe couldn't be read (failed) or isn't connected (unset)
    """
    v = value or {}
    regs = [r for r in (v.get("registrations") or []) if str(r.get("status") or "active") != "expired"]
    auto, total = int(v.get("subs_auto_tax") or 0), v.get("subs_total")
    of = f"{auto} of {total}" if total is not None else str(auto)
    if read == "unset":
        verdict, first = "unknown", ("Couldn't check Stripe: this server has no Stripe key, so whether any state "
                                     "is registered or any plan collects tax isn't known.")
    elif read != "ok":
        verdict, first = "unknown", ("Couldn't check Stripe just now (it didn't answer), so whether any state is "
                                     "registered or any plan collects tax isn't known. Refresh in a minute.")
    elif regs:
        verdict = "registered"
        first = (f"Stripe Tax is registered in {_states(regs)}, so tax is worked out for customers there; "
                 f"{of} plan subscriptions have automatic tax on. That state's returns are due on its own "
                 "schedule: check them with your accountant.")
    elif auto:
        verdict = "collecting"
        first = (f"No state registrations, yet {of} plan subscriptions have automatic tax on. Without a "
                 "registration Stripe charges no tax, so nothing is collected; turn it off or register on purpose.")
    else:
        verdict = "clear"
        first = ("Stripe Tax " + ("is set up on the account but " if v.get("status") == "active" else "")
                 + "has no state registrations, and no plan subscription collects tax: no sales tax is charged. "
                 "Nothing to switch on until a state's line is in sight.")
    return {"verdict": verdict, "answer": [first, *SALES_TAX["law"]]}


# ─── Stripe Tax (GETs only) ─────────────────────────────────────────────

def _key() -> Optional[str]:
    return (os.environ.get("STRIPE_SECRET_KEY") or "").strip() or None


def _get(client: httpx.Client, path: str, key: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    resp = client.get(f"{STRIPE_API}{path}", params=params or {}, auth=(key, ""))
    if resp.status_code >= 400:
        raise landed_reader.ReadFailed(f"status {resp.status_code}")
    body = resp.json()
    if not isinstance(body, dict):
        raise landed_reader.ReadFailed("unexpected shape")
    return body


def read_stripe_tax() -> Optional[Dict[str, Any]]:
    """{status, head_office_state, registrations: [{state, status}],
    subs_total, subs_auto_tax}; None with no key."""
    key = _key()
    if not key:
        return None
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        settings = _get(client, "/tax/settings", key)
        regs = _get(client, "/tax/registrations", key, {"limit": "100"}).get("data") or []
    subs = landed_reader._list("/subscriptions", {"status": "active"}, key)
    head = ((settings.get("head_office") or {}).get("address") or {})
    out_regs = []
    for r in regs:
        if not isinstance(r, dict):
            continue
        us = ((r.get("country_options") or {}).get("us") or {})
        out_regs.append({"country": r.get("country"), "state": us.get("state"), "status": r.get("status")})
    return {"status": settings.get("status"), "head_office_state": head.get("state"),
            "registrations": out_regs, "subs_total": len(subs),
            "subs_auto_tax": sum(1 for s in subs if (s.get("automatic_tax") or {}).get("enabled"))}


# ─── Quarters (pure) ────────────────────────────────────────────────────

def quarter_for(due: date) -> Tuple[date, date]:
    """[first day covered, the day after the last) for an estimated-tax date."""
    for m, d, first, last, offset in QUARTERS:
        if (due.month, due.day) == (m, d):
            y = due.year + offset
            end = date(y + 1, 1, 1) if last == 12 else date(y, last + 1, 1)
            return date(y, first, 1), end
    raise ValueError("not an estimated-tax date")


def upcoming_dates(today: date, n: int = 4) -> List[date]:
    out: List[date] = []
    for y in (today.year, today.year + 1, today.year + 2):
        for m, d, *_ in sorted(QUARTERS):
            due = date(y, m, d)
            if due >= today:
                out.append(due)
    return sorted(out)[:n]


def last_date(today: date) -> date:
    past = [date(y, m, d) for y in (today.year - 1, today.year) for m, d, *_ in QUARTERS if date(y, m, d) < today]
    return max(past)


def covers_words(start: date, end: date) -> str:
    last = end.month - 1 or 12
    if start.month == last:
        return MONTH_NAMES[start.month - 1]
    return f"{MONTH_NAMES[start.month - 1]} to {MONTH_NAMES[last - 1]}"


def months_between(start: date, end: date) -> float:
    """Whole and part months in [start, end)."""
    total = 0.0
    d = start
    while d < end:
        nxt = date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)
        stop = min(nxt, end)
        total += (stop - d).days / monthrange(d.year, d.month)[1]
        d = stop
    return total


def suggest(landed_cents: int, bills_cents: int, tax_pct: float) -> Tuple[int, int]:
    """(profit, suggested): the TAX share of what's left after the bills,
    rounded up to the dollar; nothing on a loss."""
    profit = landed_cents - bills_cents
    if profit <= 0:
        return profit, 0
    return profit, int(math.ceil(profit * tax_pct / 100 / 100.0) * 100)


def quarter_out(due: date, today: date, read: str, landed_so_far: Optional[int],
                landed_month: int, bills_month: int, tax_pct: float,
                income_read: bool = True) -> Dict[str, Any]:
    start, end = quarter_for(due)
    elapsed = months_between(start, min(max(today, start), end))
    ahead = months_between(max(today, start), end) if today < end else 0.0
    projected = ahead > 0
    landed: Optional[int]
    if projected and not income_read:
        landed = None                                       # the rest can't be projected: never "$0"
    elif start >= today:
        landed = int(round(landed_month * ahead))           # not begun: all projected
    elif read == "ok" and landed_so_far is not None:
        landed = landed_so_far + int(round(landed_month * ahead))
    else:
        landed = None                                       # can't say: never a made-up 0
    bills = int(round(bills_month * (elapsed + ahead)))
    out = {"due": due.isoformat(), "from": start.isoformat(), "to": end.isoformat(),
           "covers": covers_words(start, end), "closed": today >= end, "projected": projected,
           "read": read if start < today else "projected", "landed_so_far_cents": landed_so_far if start < today else None,
           "landed_cents": landed, "bills_cents": bills, "tax_pct": tax_pct,
           "profit_cents": None, "suggested_cents": None}
    if landed is not None:
        out["profit_cents"], out["suggested_cents"] = suggest(landed, bills, tax_pct)
    return out


# ─── Reads (cached) ─────────────────────────────────────────────────────

_cache: Dict[str, Tuple[float, str, Any]] = {}


def forget() -> None:
    _cache.clear()


async def _cached(key: str, fn, refresh: bool) -> Tuple[str, Any]:
    hit = _cache.get(key)
    if hit and not refresh:
        at, state, value = hit
        if time.monotonic() - at < (FAIL_CACHE_SECONDS if state == "failed" else CACHE_SECONDS):
            return state, value
    try:
        value = await asyncio.wait_for(asyncio.to_thread(fn), READ_TIMEOUT)
        state = "unset" if value is None else "ok"
    except Exception as e:  # noqa: BLE001 — unread is said so, never a 500
        logger.warning("money taxes: %s unread: %s", key.split("|")[0],
                       str(e) if isinstance(e, landed_reader.ReadFailed) else type(e).__name__)
        state, value = "failed", None
    _cache[key] = (time.monotonic(), state, value)
    return state, value


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=pm._EASTERN)


@router.get("/taxes")
async def taxes(refresh: bool = Query(False)):
    """The sales-tax check and the next four estimated-tax dates (plus the
    last one), each with a suggested amount."""
    now = pm._now()
    today = pm._today(now)
    summary = await pm.summary(refresh=refresh)
    income_full = await pm.income() or {}
    income_read = not summary["income"].get("live_error")
    mrr = int(summary["income"]["mrr_cents"]) + int(income_full.get("own_cents") or 0)
    churches = int(summary["income"]["paying"]) + int(income_full.get("own_paying") or 0)
    landed_month = max(0, mrr - int(round(mrr * pm.CARD_FEE_PCT / 100)) - churches * pm.CARD_FEE_FIXED_CENTS)
    bills_month = int(summary["totals"]["on_pace_cents"])
    tax_pct = float(summary["split"]["tax_pct"])

    dues = [last_date(today)] + upcoming_dates(today)
    started = [d for d in dues if quarter_for(d)[0] < today]

    async def landed(d: date) -> Tuple[str, Optional[int]]:
        start, end = quarter_for(d)
        stop = min(end, today)
        state, value = await _cached(f"landed|{start}|{stop}",
                                     lambda: landed_reader.payouts_between(_midnight(start), _midnight(stop)), refresh)
        return state, (int(value["landed_cents"]) if state == "ok" and value else None)

    reads = dict(zip(started, await asyncio.gather(*(landed(d) for d in started))))
    tax_state, tax_value = await _cached("stripe_tax", read_stripe_tax, refresh)
    quarters = []
    for d in dues:
        state, so_far = reads.get(d, ("projected", None))
        quarters.append(quarter_out(d, today, state, so_far, landed_month, bills_month, tax_pct, income_read))
    return {"ok": True, "as_of": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "stripe_tax": {"read": tax_state, **(tax_value or {})},
            "sales_tax": {**{k: SALES_TAX[k] for k in ("watch_states", "threshold_cents", "as_of")},
                          **sales_tax_answer(tax_state, tax_value)},
            "income_read": income_read,
            "last": quarters[0], "upcoming": quarters[1:],
            "month": {"landed_cents": landed_month, "bills_cents": bills_month, "tax_pct": tax_pct}}
