"""Mission Control → Money → The split: five accounts, what to move to each
on the 10th and the 25th, and how far Kevin's pay is from his goal.

Kevin, 2026-11-28 (money-4): Solutionist is a single-member LLC and Stripe
pays into a business account; to quit his job he needs about $6,000 a
month for himself, after taxes, the reserve and the bills. The plan is
M-10's (docs: the M-10 money review, section 3):

  1. Every Stripe payout lands in INCOME. Nothing is paid out of INCOME.
  2. On the 10th and the 25th, what landed since the last move is shared
     out to BILLS, TAX, PAY, RESERVE and GROWTH.
  3. The shares change with the number of paying churches (STAGES).

What landed is read from Stripe itself (platform_stripe_landed): the
payouts that reached the bank in the window, already net of the card fee
and Stripe Billing's 0.7%. The month's view and the pay goal are worked
out from the subscriptions and Money's own bills (platform_money).

BILLS is never left short: when a stage's BILLS share of what lands
won't cover the month's bills, BILLS takes what it needs (to the next
5%) and the other four share the rest in the stage's proportions. That
is M-10's rule ("set a little above what's needed at every stage, so a
heavy month doesn't come out of PAY"), held by arithmetic instead of
hope.

Owner only (require_owner). Totals only: no business, customer or payout
id leaves this module. GETs only on Stripe. Nothing here moves money:
the checklist says what Kevin moves at his bank.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query

import platform_money as pm
import platform_stripe_landed as landed_reader
from lead_admin import require_owner

logger = logging.getLogger("platform_money_accounts")
router = APIRouter(prefix="/platform/money", tags=["platform-money"],
                   dependencies=[Depends(require_owner)])

ACCOUNT_KEYS = ("bills", "tax", "pay", "reserve", "growth")

# The accounts, in M-10's words, with the paying-church count at which
# M-10 says to open each (INCOME and BILLS now).
ACCOUNTS: List[Dict[str, Any]] = [
    {"key": "bills", "name": "BILLS", "kind": "Checking, with a debit card", "open_at": 0,
     "what": "Every system cost: AI, servers, texts, tools. Every vendor card and auto-recharge points here."},
    {"key": "tax", "name": "TAX", "kind": "Savings", "open_at": 3,
     "what": "Quarterly estimated taxes. Never touched otherwise."},
    {"key": "pay", "name": "PAY", "kind": "Checking", "open_at": 5,
     "what": "Your pay. Move it on to your personal account the same day."},
    {"key": "reserve", "name": "RESERVE", "kind": "Savings", "open_at": 8,
     "what": "Three months of bills. Once it's full, its share goes to PAY or GROWTH."},
    {"key": "growth", "name": "GROWTH", "kind": "Checking", "open_at": 8,
     "what": "Marketing, travel to churches, design, referral credits."},
]

# M-10's table, by paying churches. A stage holds from its `from` count up
# to the next stage's. Before the third paying church nothing is split:
# every dollar goes to BILLS and what Kevin adds is written down as money
# he put in.
STAGES: List[Dict[str, Any]] = [
    {"from": 0, "name": "Before the plan starts",
     "pct": {"bills": 100, "tax": 0, "pay": 0, "reserve": 0, "growth": 0}},
    {"from": 3, "name": "The 10-church plan",
     "pct": {"bills": 35, "tax": 20, "pay": 30, "reserve": 10, "growth": 5}},
    {"from": 18, "name": "The 25-church plan",
     "pct": {"bills": 20, "tax": 20, "pay": 40, "reserve": 10, "growth": 10}},
    {"from": 38, "name": "The 50-church plan",
     "pct": {"bills": 15, "tax": 20, "pay": 40, "reserve": 10, "growth": 15}},
]

MOVE_DAYS = (10, 25)
PAY_GOAL_CENTS = 600_000            # Kevin, 2026-11-28: about $6k a month, after taxes, reserve, bills
PER_CHURCH_TYPICAL_CENTS = 1850     # M-10: a church at typical use (AI, texts, storage, its number)
# M-10: the servers and tools step up as churches join (a bigger database,
# more servers, the next email and live-class plans), over today's bills.
COST_STEPS = ((10, 15_000), (25, 30_000), (50, 50_000))
# M-10's mix of new churches by size, in percent.
NEW_CHURCH_MIX = {"church_small": 40, "church_growing": 35, "church_established": 20, "church_large": 5}
GOAL_SEARCH_MAX = 400
PATH_POINTS = (10, 25, 50)

CACHE_SECONDS = 600.0
FAIL_CACHE_SECONDS = 60.0
READ_TIMEOUT = 25.0


# ─── Stages and shares (pure) ───────────────────────────────────────────

def stage_index(churches: int) -> int:
    i = 0
    for n, stage in enumerate(STAGES):
        if churches >= stage["from"]:
            i = n
    return i


def stages_out() -> List[Dict[str, Any]]:
    out = []
    for i, s in enumerate(STAGES):
        to = STAGES[i + 1]["from"] - 1 if i + 1 < len(STAGES) else None
        out.append({"index": i, "name": s["name"], "from": s["from"], "to": to, "pct": dict(s["pct"])})
    return out


def shares(stage_pct: Dict[str, int], landed_month: int, bills_month: int) -> Tuple[Dict[str, int], bool]:
    """(each account's whole-number percent, whether BILLS had to take more
    than the stage gives it). Always adds up to 100."""
    if landed_month <= 0:
        return {k: (100 if k == "bills" else 0) for k in ACCOUNT_KEYS}, stage_pct["bills"] < 100
    bills = int(stage_pct["bills"])
    need = int(math.ceil(max(0, bills_month) * 100 / landed_month / 5.0) * 5)
    if need <= bills:
        return {k: int(stage_pct[k]) for k in ACCOUNT_KEYS}, False
    bills = min(100, need)
    rest = 100 - bills
    others = [k for k in ACCOUNT_KEYS if k != "bills"]
    weight = sum(int(stage_pct[k]) for k in others)
    out = {"bills": bills}
    for k in others:
        out[k] = int(math.floor(rest * int(stage_pct[k]) / weight)) if weight else 0
    # Whole percents: what rounding drops goes to PAY, so the five make 100.
    out["pay"] += 100 - sum(out.values())
    return out, True


def split_cents(amount: int, pct: Dict[str, int]) -> Dict[str, int]:
    """Cents to each account; what rounding drops goes to BILLS, so the
    moves add up to what landed, to the cent."""
    amount = max(0, int(amount))
    out = {k: int(math.floor(amount * pct[k] / 100)) for k in ACCOUNT_KEYS}
    out["bills"] += amount - sum(out.values())
    return out


# ─── Move days (pure) ───────────────────────────────────────────────────

def _move_date(y: int, m: int, day: int) -> date:
    return date(y, m, day)


def next_move(today: date) -> date:
    for day in MOVE_DAYS:
        if today.day <= day:
            return _move_date(today.year, today.month, day)
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return _move_date(y, m, MOVE_DAYS[0])


def previous_move(move: date) -> date:
    i = MOVE_DAYS.index(move.day)
    if i > 0:
        return _move_date(move.year, move.month, MOVE_DAYS[i - 1])
    y, m = (move.year - 1, 12) if move.month == 1 else (move.year, move.month - 1)
    return _move_date(y, m, MOVE_DAYS[-1])


def _eastern_midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=pm._EASTERN)


# ─── The projection behind the pay goal (pure) ──────────────────────────

def mix_price(prices: Dict[str, int]) -> int:
    return int(round(sum(int(prices.get(k, 0)) * w for k, w in NEW_CHURCH_MIX.items()) / 100))


def landed_of(revenue_cents: int, churches: int) -> int:
    """What reaches the bank of a month's plan money: the card fee and
    Billing's 0.7% (CARD_FEE_PCT) plus 30¢ a charge, one charge a church."""
    fee = int(round(revenue_cents * pm.CARD_FEE_PCT / 100)) + churches * pm.CARD_FEE_FIXED_CENTS
    return max(0, revenue_cents - fee)


def _step(n: int) -> int:
    add = 0
    for at, cents in COST_STEPS:
        if n >= at:
            add = cents
    return add


def project(n: int, base: Dict[str, int]) -> Dict[str, int]:
    """A month at n paying churches, from where things stand today. `base`:
    churches, mrr_cents, costs_cents, founding_open, founding_avg, regular_avg."""
    now_n = base["churches"]
    added = max(0, n - now_n)
    founding = min(added, max(0, base["founding_open"]))
    revenue = base["mrr_cents"] + founding * base["founding_avg"] + (added - founding) * base["regular_avg"]
    landed = landed_of(revenue, max(n, now_n))
    costs = base["costs_cents"] + added * PER_CHURCH_TYPICAL_CENTS + max(0, _step(n) - _step(now_n))
    pct, _ = shares(STAGES[stage_index(n)]["pct"], landed, costs)
    pay = int(math.floor(landed * pct["pay"] / 100))
    return {"churches": n, "revenue_cents": revenue, "landed_cents": landed, "costs_cents": costs,
            "pay_pct": pct["pay"], "pay_cents": pay}


def goal_for(base: Dict[str, int], goal_cents: int = PAY_GOAL_CENTS) -> Dict[str, Any]:
    now = project(base["churches"], base)
    needed: Optional[int] = None
    for n in range(base["churches"], GOAL_SEARCH_MAX + 1):
        if project(n, base)["pay_cents"] >= goal_cents:
            needed = n
            break
    points = sorted({p for p in PATH_POINTS if p > base["churches"]} | ({needed} if needed else set()))
    return {"pay_goal_cents": goal_cents, "pay_now_cents": now["pay_cents"], "churches_now": base["churches"],
            "churches_needed": needed, "more": (needed - base["churches"]) if needed is not None else None,
            "reached": needed is not None and needed <= base["churches"],
            "path": [project(p, base) for p in points]}


# ─── What landed (Stripe, cached) ───────────────────────────────────────

_cache: Dict[str, Tuple[float, str, Optional[Dict[str, Any]]]] = {}


def forget() -> None:
    _cache.clear()


def _read_window(start: datetime, end: datetime) -> Optional[Dict[str, Any]]:
    paid = landed_reader.payouts_between(start, end)
    if paid is None:
        return None
    kept = landed_reader.kept_between(start, end) or {}
    return {**paid, **kept}


async def window_values(start: datetime, end: datetime, refresh: bool) -> Tuple[str, Optional[Dict[str, Any]]]:
    """('ok' | 'unset' | 'failed', totals). A failed read is said so; it
    never reads as $0 landed."""
    key = f"{start.isoformat()}|{end.isoformat()}"
    hit = _cache.get(key)
    if hit and not refresh:
        at, state, values = hit
        if time.monotonic() - at < (FAIL_CACHE_SECONDS if state == "failed" else CACHE_SECONDS):
            return state, values
    try:
        values = await asyncio.wait_for(asyncio.to_thread(_read_window, start, end), READ_TIMEOUT)
        state = "unset" if values is None else "ok"
    except Exception as e:  # noqa: BLE001 — Stripe unread is said, never a 500
        logger.warning("money accounts: Stripe unread: %s",
                       str(e) if isinstance(e, landed_reader.ReadFailed) else type(e).__name__)
        state, values = "failed", None
    _cache[key] = (time.monotonic(), state, values)
    return state, values


def move_out(move: date, today: date, state: str, values: Optional[Dict[str, Any]],
             pct: Optional[Dict[str, int]]) -> Dict[str, Any]:
    start = previous_move(move)
    v = values or {}
    landed = int(v.get("landed_cents") or 0)
    return {"date": move.isoformat(), "from": start.isoformat(), "closed": move <= today,
            "today": move == today, "read": state,
            "landed_cents": landed if state == "ok" else None,
            "on_the_way_cents": int(v.get("on_the_way_cents") or 0) if state == "ok" else None,
            "payouts": int(v.get("payouts") or 0) if state == "ok" else None,
            "billed_cents": v.get("billed_cents") if state == "ok" else None,
            "refunded_cents": v.get("refunded_cents") if state == "ok" else None,
            "card_fee_cents": v.get("card_fee_cents") if state == "ok" else None,
            "billing_fee_cents": v.get("billing_fee_cents") if state == "ok" else None,
            # No shares without the church count (subscriptions unread): what
            # landed is still said, the split of it isn't guessed.
            "moves": ([{"key": k, "cents": c} for k, c in split_cents(landed, pct).items()]
                      if state == "ok" and pct is not None else [])}


# ─── The whole read (pure, given what was read) ─────────────────────────

def assemble(summary: Dict[str, Any], income_full: Optional[Dict[str, Any]],
             nxt: Tuple[str, Optional[Dict[str, Any]]], last: Tuple[str, Optional[Dict[str, Any]]],
             now: datetime) -> Dict[str, Any]:
    import church_founding
    import feature_gates
    import pricing_config
    today = pm._today(now)
    move = next_move(today)
    out_base = {"ok": True, "as_of": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "stages": stages_out(), "per_church_cents": PER_CHURCH_TYPICAL_CENTS,
                "card_fee_pct": pm.CARD_FEE_PCT, "card_fee_fixed_cents": pm.CARD_FEE_FIXED_CENTS}
    if summary["income"].get("live_error"):
        # Subscriptions unread: the count is unknown, so no stage, no month,
        # no goal and no shares; never "before the plan, $0 to move"
        # (M-12 review). What landed is read from Stripe on its own.
        return {**out_base, "income_read": False, "churches": None, "own_paying": None,
                "accounts": [{**a, "pct": None, "stage_pct": None} for a in ACCOUNTS],
                "stage": None, "month": None, "goal": None,
                "next_move": move_out(move, today, nxt[0], nxt[1], None),
                "last_move": move_out(previous_move(move), today, last[0], last[1], None)}
    inc = income_full or {}
    own_paying = int(inc.get("own_paying") or 0)
    own_cents = int(inc.get("own_cents") or 0)
    # The stages count paying CHURCHES (M-10's table is by church); every
    # paying customer's money still lands, and each is a charge for the fee.
    churches = own_paying + sum(int(p.get("count") or 0) for p in summary["income"].get("by_plan") or []
                                if p.get("plan") in feature_gates.CHURCH_PLANS)
    charges = int(summary["income"]["paying"]) + own_paying
    mrr = int(summary["income"]["mrr_cents"]) + own_cents
    bills = int(summary["totals"]["on_pace_cents"])
    stage_i = stage_index(churches)
    stage = STAGES[stage_i]
    landed_month = landed_of(mrr, charges)
    pct, raised = shares(stage["pct"], landed_month, bills)
    short = max(0, bills - int(math.floor(landed_month * pct["bills"] / 100)))
    base = {"churches": churches, "mrr_cents": mrr, "costs_cents": bills,
            "founding_open": max(0, church_founding.spots() - int(summary["income"]["founding"])),
            "founding_avg": mix_price(pricing_config.church_founding_price_cents()),
            "regular_avg": mix_price(pricing_config.church_price_cents())}
    return {
        **out_base,
        "churches": churches, "customers": charges, "own_paying": own_paying,
        "income_read": True,
        "accounts": [{**a, "pct": pct[a["key"]], "stage_pct": stage["pct"][a["key"]]} for a in ACCOUNTS],
        "stage": {**stages_out()[stage_i], "bills_raised": raised},
        "month": {"mrr_cents": mrr, "landed_cents": landed_month, "bills_cents": bills,
                  "bills_short_cents": short,
                  "moves": [{"key": k, "cents": c} for k, c in split_cents(landed_month, pct).items()]},
        "next_move": move_out(move, today, nxt[0], nxt[1], pct),
        "last_move": move_out(previous_move(move), today, last[0], last[1], pct),
        "goal": goal_for(base),
    }


@router.get("/accounts")
async def accounts(refresh: bool = Query(False)):
    """The five accounts, the next and last move, and the pay goal."""
    now = pm._now()
    today = pm._today(now)
    move = next_move(today)
    prev = previous_move(move)
    summary = await pm.summary(refresh=refresh)
    income_full = await pm.income()      # the copy the summary just read
    nxt, last = await asyncio.gather(
        window_values(_eastern_midnight(prev), _eastern_midnight(move), refresh),
        window_values(_eastern_midnight(previous_move(prev)), _eastern_midnight(prev), refresh))
    return assemble(summary, income_full, nxt, last, now)
