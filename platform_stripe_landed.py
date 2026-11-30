"""What Stripe paid into the bank, and what it kept, between two moments.

Mission Control → Money (owner only). The platform's own Stripe account
holds only Solutionist's plan payments: a church's gifts and a business's
sales are direct charges on its own connected account and never pass
through here (docs/desks/money.md). So a payout from this account is
plan money reaching Kevin's business bank (the INCOME account), already
net of every fee Stripe keeps: the card fee (2.9% + 30¢) on each charge
and Stripe Billing's 0.7%, which Stripe takes as its own `stripe_fee`
balance rows.

GETs only, with the secret key: nothing here creates, pays or changes
anything in Stripe. Totals only: no customer, charge or payout id leaves
this module, and nothing here logs a URL, a key or a body.

  payouts_between(start, end)  payouts arriving in [start, end): paid ones
                               have landed, pending / in-transit ones are
                               on the way; failed and canceled ones never
                               reached the bank and aren't counted
  kept_between(start, end)     the balance rows created in [start, end):
                               what was billed, refunded, and what Stripe
                               kept (card fees, Billing's fee)

Each returns None when no Stripe key is set (nothing to read) and raises
ReadFailed when Stripe can't be read, so the caller says so instead of
showing a zero that isn't one.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

STRIPE_API = "https://api.stripe.com/v1"
HTTP_TIMEOUT = 10.0
PAGE = 100
MAX_PAGES = 30          # 3,000 rows in one window: far past a half-month of plans

CHARGE_TYPES = ("charge", "payment")
REFUND_TYPES = ("refund", "payment_refund", "payment_failure_refund")


class ReadFailed(RuntimeError):
    """Stripe answered with an error status, or with a shape we don't know."""


def _key() -> Optional[str]:
    return (os.environ.get("STRIPE_SECRET_KEY") or "").strip() or None


def _ts(dt: datetime) -> str:
    return str(int(dt.timestamp()))


def _list(path: str, params: Dict[str, str], key: str) -> List[Dict[str, Any]]:
    """Every row of one Stripe list, a page at a time. Raises ReadFailed on
    an error status, a strange shape, or more pages than a window can hold
    (a short read must never pass for the whole)."""
    rows: List[Dict[str, Any]] = []
    after: Optional[str] = None
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        for _ in range(MAX_PAGES):
            page = dict(params, limit=str(PAGE))
            if after:
                page["starting_after"] = after
            resp = client.get(f"{STRIPE_API}{path}", params=page, auth=(key, ""))
            if resp.status_code >= 400:
                raise ReadFailed(f"status {resp.status_code}")
            body = resp.json()
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list):
                raise ReadFailed("unexpected shape")
            rows.extend(r for r in data if isinstance(r, dict))
            if not body.get("has_more") or not data:
                return rows
            after = str(data[-1].get("id") or "")
            if not after:
                raise ReadFailed("unexpected shape")
    raise ReadFailed("too many pages")


def _amount(row: Dict[str, Any], field: str = "amount") -> int:
    try:
        return int(row.get(field) or 0)
    except (TypeError, ValueError):
        return 0


def _usd(row: Dict[str, Any]) -> bool:
    return str(row.get("currency") or "usd").lower() == "usd"


def payouts_between(start: datetime, end: datetime) -> Optional[Dict[str, int]]:
    """{landed_cents, on_the_way_cents, payouts} for payouts arriving in
    [start, end); None with no key set."""
    key = _key()
    if not key:
        return None
    rows = _list("/payouts", {"arrival_date[gte]": _ts(start), "arrival_date[lt]": _ts(end)}, key)
    landed = on_the_way = count = 0
    for r in rows:
        if not _usd(r):
            continue
        status = str(r.get("status") or "")
        if status == "paid":
            landed += _amount(r)
            count += 1
        elif status in ("pending", "in_transit"):
            on_the_way += _amount(r)
    return {"landed_cents": landed, "on_the_way_cents": on_the_way, "payouts": count}


def kept_between(start: datetime, end: datetime) -> Optional[Dict[str, int]]:
    """{billed_cents, refunded_cents, card_fee_cents, billing_fee_cents} for
    the balance rows created in [start, end); None with no key set."""
    key = _key()
    if not key:
        return None
    rows = _list("/balance_transactions", {"created[gte]": _ts(start), "created[lt]": _ts(end)}, key)
    billed = refunded = card_fee = billing_fee = 0
    for r in rows:
        if not _usd(r):
            continue
        kind = str(r.get("type") or "")
        if kind in CHARGE_TYPES:
            billed += _amount(r)
            card_fee += _amount(r, "fee")
        elif kind in REFUND_TYPES:
            refunded += -_amount(r)
            card_fee += _amount(r, "fee")
        elif kind == "stripe_fee":
            # Stripe Billing's 0.7% (and any other Stripe product fee) is its
            # own negative balance row, not a fee on the charge.
            billing_fee += -_amount(r)
    return {"billed_cents": billed, "refunded_cents": max(0, refunded),
            "card_fee_cents": card_fee, "billing_fee_cents": billing_fee}
