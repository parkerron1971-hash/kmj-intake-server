"""List live Stripe subscriptions whose business no longer exists. READ ONLY.

Before billing_on_delete.py, deleting a business or an account left its
subscription running on the platform's Stripe account. This finds any that
were left behind, so the platform owner can look at each one and decide.
It cancels NOTHING and writes nothing: every call is a GET.

    STRIPE_SECRET_KEY=sk_live_... SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... \
        python scripts/stripe_orphan_subscriptions.py

A subscription counts as its business's when any of these finds the row:
its metadata business_id, the row's stripe_subscription_id, or the row's
stripe_customer_id. "Live" means any status but canceled and
incomplete_expired. One set to end at the period end is still listed
(it is live until then), and says so.

Output goes to the terminal only. Don't paste it into a commit or a PR.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import httpx

ENDED = ("canceled", "incomplete_expired")


def _stripe_pages(key: str):
    after = None
    with httpx.Client(timeout=30.0) as c:
        while True:
            params = [("status", "all"), ("limit", "100"), ("expand[]", "data.customer")]
            if after:
                params.append(("starting_after", after))
            r = c.get("https://api.stripe.com/v1/subscriptions", params=params, auth=(key, ""))
            r.raise_for_status()
            page = r.json()
            yield from page.get("data") or []
            if not page.get("has_more") or not page.get("data"):
                return
            after = page["data"][-1]["id"]


def _businesses(url: str, service: str):
    """Every business row's id and Stripe ids, in keyset pages (a short
    read must never look like "no business")."""
    rows, last = [], None
    headers = {"apikey": service, "Authorization": f"Bearer {service}"}
    with httpx.Client(timeout=30.0) as c:
        while True:
            params = {"select": "id,stripe_customer_id,stripe_subscription_id",
                      "order": "id", "limit": "1000"}
            if last:
                params["id"] = f"gt.{last}"
            r = c.get(f"{url}/rest/v1/businesses", params=params, headers=headers)
            r.raise_for_status()
            page = r.json()
            rows.extend(page)
            if len(page) < 1000:
                return rows
            last = page[-1]["id"]


def _when(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else "-"


def _period_end(sub):
    ends = [it.get("current_period_end") for it in ((sub.get("items") or {}).get("data") or [])
            if it.get("current_period_end")]
    return min(ends) if ends else sub.get("current_period_end")


def main() -> int:
    key = (os.environ.get("STRIPE_SECRET_KEY") or "").strip()
    url = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
    service = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    if not (key and url and service):
        print("Set STRIPE_SECRET_KEY, SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.", file=sys.stderr)
        return 2
    rows = _businesses(url, service)
    ids = {str(r["id"]) for r in rows}
    subs_on_rows = {r["stripe_subscription_id"] for r in rows if r.get("stripe_subscription_id")}
    customers_on_rows = {r["stripe_customer_id"] for r in rows if r.get("stripe_customer_id")}

    live, orphans = 0, []
    for sub in _stripe_pages(key):
        if sub.get("status") in ENDED:
            continue
        live += 1
        cust = sub.get("customer") if isinstance(sub.get("customer"), dict) else {"id": sub.get("customer")}
        biz = (sub.get("metadata") or {}).get("business_id") or (cust.get("metadata") or {}).get("business_id")
        if (biz and str(biz) in ids) or sub["id"] in subs_on_rows or cust.get("id") in customers_on_rows:
            continue
        price = (((sub.get("items") or {}).get("data") or [{}])[0].get("price") or {})
        orphans.append({
            "subscription": sub["id"], "status": sub.get("status"),
            "ends_at_period_end": bool(sub.get("cancel_at_period_end")),
            "next_charge_or_end": _when(_period_end(sub)), "started": _when(sub.get("created")),
            "customer": cust.get("id"), "customer_name": cust.get("name") or "-",
            "business_id_in_metadata": biz or "-",
            "price": price.get("nickname") or price.get("lookup_key") or price.get("id") or "-",
        })

    print(f"Businesses in the database: {len(rows)}")
    print(f"Live subscriptions on the platform's Stripe account: {live}")
    print(f"Live with no business: {len(orphans)}")
    for o in orphans:
        print("  " + "  ".join(f"{k}={v}" for k, v in o.items()))
    if orphans:
        print("Nothing was cancelled. Look at each one in the Stripe Dashboard before deciding.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
