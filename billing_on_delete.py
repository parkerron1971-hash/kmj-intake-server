"""
billing_on_delete.py — a deleted church or business stops paying first.

Deleting a business (or the account that owns it) removed every row and
left its Stripe subscription running on the platform account, so a
church that left could be charged again next month: a chargeback, and a
pastor who rightly feels cheated (M-10 customer journey, "money problems
happen silently").

stop_billing(biz) runs BEFORE anything is deleted, for every delete path
(account_lifecycle._delete_business, which the one-business delete, the
whole-account delete and the sample church cleanup all go through):

  * It finds every subscription the business holds: the one on its row
    (businesses.stripe_subscription_id) and every other one on its own
    Stripe customer (a customer is minted per business, never shared).
  * A running one (active, trialing) is set to end at the period end,
    the same as cancelling in the Billing portal (stripe_billing
    _portal_settings: subscription_cancel mode at_period_end). What was
    paid for runs out; nothing renews. No refund is made here.
  * One that is behind on payment (past_due, unpaid, incomplete, paused)
    ends NOW: nothing paid is left to run out, and ending it stops
    Stripe retrying the card of a church that has left.
  * Already ended, or already set to end: nothing to do. Every call is
    safe to repeat, and each change carries an Idempotency-Key.
  * If Stripe can't be reached, or refuses, it raises BillingNotStopped
    and the caller deletes NOTHING. A business with no Stripe ids makes
    no Stripe call at all.

Each change, and each failure, is written to the action ledger. Not the
deleted business's own ledger: account erasure removes that one with
the business (ledger_erase_business, by design). The platform's own
business keeps it (PLATFORM_BUSINESS_ID, else the platform-books row),
as a platform billing record the way api_usage is kept.

scripts/stripe_orphan_subscriptions.py lists, read-only, any live
subscription whose business is already gone.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

logger = logging.getLogger("billing_on_delete")

VERB = "billing:cancel_on_delete"

ENDED = ("canceled", "incomplete_expired")
# Paid up: let it run to the end of what was paid for, as the portal does.
AT_PERIOD_END = ("active", "trialing")
# Behind on payment, or never started: end it now so nothing retries.
NOW = ("past_due", "unpaid", "incomplete", "paused")

REFUSED = ("We couldn't stop this plan's billing with Stripe just now, so nothing was "
           "deleted. Please try again in a minute. If it keeps happening, write to us "
           "and we'll stop it for you.")
# Deleting a whole account stops every business's plan first, so when the
# third refuses, the first two may already be set to end (M-11 review).
REFUSED_ACCOUNT = ("We couldn't stop billing for one of your plans with Stripe just now, so "
                   "nothing was deleted. Any plan we had already set to end will still end at "
                   "the end of its paid period. Please try again in a minute. If it keeps "
                   "happening, write to us and we'll finish it for you.")


class BillingNotStopped(Exception):
    """A subscription could not be stopped. The delete must not go on."""


def _key() -> str:
    return (os.environ.get("STRIPE_SECRET_KEY") or "").strip()


async def _stripe(method: str, path: str, *, params: Optional[list] = None,
                  form: Optional[Dict[str, str]] = None,
                  idem: Optional[str] = None) -> httpx.Response:
    import stripe_billing as sb
    headers = sb._stripe_headers({"Idempotency-Key": idem} if idem else None)
    async with httpx.AsyncClient(timeout=sb.HTTP_TIMEOUT) as c:
        return await c.request(method, f"{sb.STRIPE_API_BASE}{path}",
                               auth=(_key(), ""), params=params, data=form,
                               headers=headers)


def _customer_missing(r: httpx.Response) -> bool:
    """Stripe's "No such customer": a customer made under the other key
    (test vs live) or deleted in the Dashboard. Only that exact answer:
    any other refusal is still a refusal."""
    if r.status_code not in (400, 404):
        return False
    try:
        err = (r.json() or {}).get("error") or {}
    except Exception:  # noqa: BLE001
        return False
    return err.get("code") == "resource_missing" and err.get("param") == "customer"


async def _subscriptions_of(biz: Dict[str, Any], missing: Optional[List[str]] = None
                            ) -> List[Dict[str, Any]]:
    """Every subscription this business holds, read fresh from Stripe.
    Raises BillingNotStopped when a read fails: "couldn't read" is never
    "has none". A customer Stripe has never heard of (in this key's mode)
    bills nobody: it is added to `missing` and counts as none, so the
    business can still be deleted (M-11 review)."""
    found: Dict[str, Dict[str, Any]] = {}
    customer = (biz.get("stripe_customer_id") or "").strip()
    if customer:
        after = None
        while True:
            params = [("customer", customer), ("status", "all"), ("limit", "100")]
            if after:
                params.append(("starting_after", after))
            r = await _stripe("GET", "/subscriptions", params=params)
            if _customer_missing(r):
                if missing is not None:
                    missing.append(customer)
                break
            if r.status_code >= 400:
                raise BillingNotStopped(f"list subscriptions of {customer}: "
                                        f"{r.status_code} {r.text[:200]}")
            page = r.json() or {}
            for s in page.get("data") or []:
                if s.get("id"):
                    found[s["id"]] = s
            if not page.get("has_more") or not page.get("data"):
                break
            after = page["data"][-1]["id"]
    sub_id = (biz.get("stripe_subscription_id") or "").strip()
    if sub_id and sub_id not in found:
        r = await _stripe("GET", f"/subscriptions/{quote(sub_id, safe='')}")
        if r.status_code == 404:
            pass                     # Stripe has no such subscription: nothing bills
        elif r.status_code >= 400:
            raise BillingNotStopped(f"read subscription {sub_id}: {r.status_code} {r.text[:200]}")
        else:
            found[sub_id] = r.json() or {}
    return list(found.values())


def _plan_for(sub: Dict[str, Any]) -> Optional[str]:
    """What to do with one subscription: 'period_end', 'now' or None."""
    status = sub.get("status")
    if status in ENDED:
        return None
    if status in NOW:
        return "now"
    # active / trialing, and any status Stripe adds later: the gentle
    # path, unless it is already set to end before it next charges.
    if sub.get("cancel_at_period_end"):
        return None
    cancel_at = sub.get("cancel_at")
    if cancel_at:
        import stripe_billing as sb
        end = sb._period_end(sub)
        if end and int(cancel_at) <= int(end):
            return None
    return "period_end"


async def _stop_one(sub: Dict[str, Any], business_id: str) -> str:
    sid = quote(sub["id"], safe="")
    how = _plan_for(sub)
    if how == "now":
        r = await _stripe("DELETE", f"/subscriptions/{sid}",
                          idem=f"delete-business-{business_id}-{sub['id']}-now")
    else:
        r = await _stripe("POST", f"/subscriptions/{sid}",
                          form={"cancel_at_period_end": "true",
                                "metadata[ended_by]": "business_deleted",
                                "metadata[deleted_business_id]": business_id},
                          idem=f"delete-business-{business_id}-{sub['id']}-period-end")
    if r.status_code == 404:
        return "gone"
    if r.status_code >= 400:
        # Cancelling one that is already cancelled is a 400 with
        # resource_missing or "canceled": the job is done either way.
        text = r.text or ""
        if "canceled" in text and r.status_code == 400:
            return "gone"
        raise BillingNotStopped(f"stop subscription {sub['id']}: {r.status_code} {text[:200]}")
    return how or "gone"


async def _load_ids(business_id: str) -> Dict[str, Any]:
    import sb_clients
    rows = await asyncio.to_thread(
        sb_clients.sb_get_as_service,
        f"/businesses?id=eq.{quote(business_id, safe='')}"
        "&select=id,name,stripe_customer_id,stripe_subscription_id&limit=1")
    if rows is None:
        raise BillingNotStopped(f"could not read business {business_id} to check its billing")
    return rows[0] if rows else {"id": business_id}


def _platform_business_id(deleting: str) -> Optional[str]:
    """Where the platform keeps its own ledger rows: PLATFORM_BUSINESS_ID,
    else the platform-books business. Never the business being deleted."""
    try:
        import platform_suite
        pid = platform_suite.platform_id()
    except Exception:  # noqa: BLE001
        pid = None
    if not pid:
        try:
            import sb_clients
            rows = sb_clients.sb_get_as_service(
                "/businesses?settings->>platform_books=eq.true&select=id&limit=1") or []
            pid = rows[0]["id"] if rows else None
        except Exception:  # noqa: BLE001
            pid = None
    return None if not pid or str(pid) == str(deleting) else str(pid)


def _record(biz: Dict[str, Any], actor_id: Optional[str], *, ok: bool,
            stopped: List[Dict[str, str]], error: Optional[str] = None) -> None:
    business_id = str(biz.get("id"))
    where = _platform_business_id(business_id)
    line = (f"[billing] delete of business {business_id}: "
            f"{'stopped ' + str(len(stopped)) + ' subscription(s)' if ok else 'REFUSED: ' + str(error)}"
            f" {stopped}")
    (logger.warning if ok else logger.error)(line)
    print(line, flush=True)
    if not where:
        logger.error(f"[billing] no platform business to hold the ledger row for {business_id}; "
                     "set PLATFORM_BUSINESS_ID")
        return
    try:
        import audit_log
        audit_log.record(
            where, actor_type="user" if actor_id else "system", actor_id=actor_id or "account_lifecycle",
            verb=VERB, ok=ok, error=error,
            summary=(f"Stopped billing for a deleted business ({len(stopped)} subscription(s))" if ok
                     else "Refused a delete: its billing couldn't be stopped"),
            payload={"deleted_business_id": business_id, "subscriptions": stopped},
            target_type="business", target_id=business_id, source="account_lifecycle",
            authorized_by="owner of the deleted business")
    except Exception as e:  # noqa: BLE001
        logger.error(f"[billing] ledger row for {business_id} not written: {e}")


async def stop_billing(biz: Dict[str, Any], actor_id: Optional[str] = None) -> List[Dict[str, str]]:
    """Stop every subscription `biz` holds before it is deleted. Returns
    what was done, one {id, status, done} per subscription touched.
    Raises BillingNotStopped (the caller deletes nothing) when Stripe
    can't confirm it."""
    business_id = str(biz.get("id") or "")
    if not business_id:
        return []
    if "stripe_customer_id" not in biz and "stripe_subscription_id" not in biz:
        biz = {**biz, **await _load_ids(business_id)}
    if not (biz.get("stripe_customer_id") or biz.get("stripe_subscription_id")):
        return []                                    # never billed: no Stripe call
    stopped: List[Dict[str, str]] = []
    missing: List[str] = []
    try:
        if not _key():
            raise BillingNotStopped("STRIPE_SECRET_KEY is not set")
        subs = await _subscriptions_of(biz, missing)
        for customer in missing:
            # Logged and in the ledger: nothing to stop, and why.
            logger.warning(f"[billing] business {business_id}: Stripe has no customer {customer} "
                           "(another key's, or deleted); nothing bills it")
            stopped.append({"id": customer, "status": "no_such_customer", "done": "nothing_bills"})
        for sub in subs:
            if not sub.get("id") or _plan_for(sub) is None:
                continue
            done = await _stop_one(sub, business_id)
            stopped.append({"id": sub["id"], "status": str(sub.get("status")), "done": done})
    except BillingNotStopped as e:
        await asyncio.to_thread(_record, biz, actor_id, ok=False, stopped=stopped, error=str(e))
        raise
    except Exception as e:  # noqa: BLE001 — a transport error is a refusal too
        await asyncio.to_thread(_record, biz, actor_id, ok=False, stopped=stopped,
                                error=f"{type(e).__name__}: {e}")
        raise BillingNotStopped(str(e)) from e
    if stopped:
        await asyncio.to_thread(_record, biz, actor_id, ok=True, stopped=stopped)
    return stopped
