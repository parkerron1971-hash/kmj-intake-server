"""
stripe_billing.py — subscription billing (Phase 5b of BILLING_PLAN).

Adds three endpoints:

    POST /billing/checkout      (authed)
        Body: { business_id }
        → { url } — a Stripe Checkout Session URL to start a subscription.
        Creates a Stripe Customer for the business on first use and
        persists stripe_customer_id back to the businesses row.

    POST /billing/portal        (authed)
        Body: { business_id }
        → { url } — a Stripe Customer Portal session for managing the
        payment method, switching plans, or canceling. Requires the
        business to already have a stripe_customer_id.

    POST /billing/webhook       (Stripe → us; signature-verified)
        Body: raw Stripe event JSON
        Header: Stripe-Signature
        Handles customer.subscription.{created,updated,deleted} and
        invoice.payment_failed. Persists subscription state onto the
        owning businesses row and logs every event to the
        stripe_webhook_events table (dedupe via the stripe_id UNIQUE
        constraint).

    GET  /billing/success | /cancel | /done   (no auth, HTML)
        Where Stripe returns the customer's browser after checkout and
        after the Customer Portal. Real pages, because checkout runs in
        its own tab: without them the last thing a practitioner saw
        after paying was the catch-all's 404.

    GET  /billing/status        (no auth)
        → { configured: bool, has_price_id: bool, has_webhook_secret: bool }
        Frontend uses this to decide whether to show the Start
        Subscription CTA at all.

═══════════════════════════════════════════════════════════════════════
ENV
═══════════════════════════════════════════════════════════════════════

    STRIPE_SECRET_KEY            — sk_live_… or sk_test_…
    STRIPE_WEBHOOK_SECRET        — whsec_… (from dashboard → Webhooks)
    STRIPE_PRICE_ID_DEFAULT      — price_… (the default subscription plan)
    STRIPE_SUCCESS_URL           — defaults to mysolutionist.app/billing/success
    STRIPE_CANCEL_URL            — defaults to mysolutionist.app/billing/cancel
    STRIPE_PORTAL_RETURN_URL     — defaults to mysolutionist.app/billing/done
    SUPABASE_URL                 — same as elsewhere
    SUPABASE_SERVICE_ROLE_KEY    — same as elsewhere

═══════════════════════════════════════════════════════════════════════
NOTES
═══════════════════════════════════════════════════════════════════════

  • Uses httpx + form-encoded calls (matching stripe_proxy.py), no new
    pip dependency.
  • Tenant authorization on /checkout + /portal: the JWT-verified user
    must own the business (businesses.owner_id == auth.uid()). The
    service role does the actual DB read.
  • Webhook signature: we verify the `t=…,v1=…` header using HMAC-SHA256
    of "<timestamp>.<body>" against STRIPE_WEBHOOK_SECRET. Rejects
    events older than 5 minutes (Stripe's recommended tolerance).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from typing import Any, Dict, Optional
from urllib.parse import quote

import ledger_unlock
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from auth_supabase import AuthedUser, require_user
from lead_admin import require_owner
from lead_admin import _service_headers, SUPABASE_URL


STRIPE_API_BASE = "https://api.stripe.com/v1"
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0)
SIGNATURE_TOLERANCE_S = 300  # 5 minutes; Stripe's recommended max skew


logger = logging.getLogger("stripe_billing")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] billing: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


router = APIRouter(prefix="/billing", tags=["billing"])


def _stripe_key() -> str:
    key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not key:
        raise HTTPException(500, "Stripe not configured (STRIPE_SECRET_KEY missing)")
    return key


def _stripe_headers(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Headers for a Stripe call, pinning the API version when one is set.

    Deliberately OPT-IN (STRIPE_API_VERSION, unset by default = the
    account's own version, which is what every call has always used).
    A pinned version is the right end state, but a WRONG version string
    400s every call including checkout, and that is not a failure worth
    risking to fix a display field. Set it in Railway once, verify a
    checkout, and it is pinned from then on.

    Whether or not it is pinned, _period_end below reads both shapes."""
    headers = dict(extra or {})
    version = (os.environ.get("STRIPE_API_VERSION") or "").strip()
    if version:
        headers["Stripe-Version"] = version
    return headers


def _success_url() -> str:
    return os.environ.get("STRIPE_SUCCESS_URL", "https://mysolutionist.app/billing/success")


def _cancel_url() -> str:
    return os.environ.get("STRIPE_CANCEL_URL", "https://mysolutionist.app/billing/cancel")


def _portal_return_url() -> str:
    return os.environ.get("STRIPE_PORTAL_RETURN_URL", "https://mysolutionist.app/billing/done")


async def _stripe_post(path: str, form: Dict[str, Any]) -> Dict[str, Any]:
    """POST form-encoded body to Stripe; return parsed JSON or raise."""
    # Flatten nested dicts to Stripe's bracket notation (e.g.
    # metadata[business_id]=…). Lists become indexed brackets too.
    flat: Dict[str, str] = {}
    for k, v in form.items():
        _flatten(flat, k, v)
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.post(
            f"{STRIPE_API_BASE}{path}",
            auth=(_stripe_key(), ""),
            data=flat,
            headers=_stripe_headers(
                {"Content-Type": "application/x-www-form-urlencoded"}),
        )
    if r.status_code >= 400:
        logger.error(f"Stripe {path} {r.status_code}: {r.text[:300]}")
        raise HTTPException(status_code=r.status_code, detail=f"Stripe error: {r.text[:200]}")
    return r.json()


def _flatten(out: Dict[str, str], key: str, value: Any) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(out, f"{key}[{k}]", v)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _flatten(out, f"{key}[{i}]", v)
    elif value is None:
        return
    elif isinstance(value, bool):
        out[key] = "true" if value else "false"
    else:
        out[key] = str(value)


async def _load_business(business_id: str) -> Dict[str, Any]:
    """Fetch a single businesses row by id via the service role. 404
    if missing."""
    headers = _service_headers()
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.get(
            f"{SUPABASE_URL}/rest/v1/businesses",
            headers=headers,
            params={"id": f"eq.{business_id}", "select": "*", "limit": "1"},
        )
    if r.status_code >= 400:
        raise HTTPException(status_code=r.status_code, detail="Failed to load business")
    rows = r.json()
    if not rows:
        raise HTTPException(status_code=404, detail="Business not found")
    return rows[0]


async def _patch_business(business_id: str, body: Dict[str, Any],
                          match: Optional[Dict[str, str]] = None) -> None:
    """PATCH a businesses row via the service role. Fire and check.
    `match` adds PostgREST filters, so a patch can apply only when the
    row is still in an expected state."""
    headers = _service_headers()
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.patch(
            f"{SUPABASE_URL}/rest/v1/businesses",
            headers=headers,
            params={"id": f"eq.{business_id}", **(match or {})},
            json=body,
        )
    if r.status_code >= 400:
        logger.error(f"patch business {business_id} {r.status_code}: {r.text[:200]}")
        raise HTTPException(status_code=r.status_code, detail="Failed to update business")


def _require_owner_of(user: AuthedUser, business: Dict[str, Any]) -> None:
    """Authorize: the JWT-verified user must own this business."""
    if business.get("owner_id") != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't own this business.",
        )


# ─── Founding-member seats (launch pricing, Kevin-ruled 2026-07-21) ───
# The founder price = Professional entitlements, lifetime-locked rate,
# capped at FOUNDER_SEAT_LIMIT seats. The cap is enforced at
# checkout-session creation, and the publicly shown seat count comes
# from REAL subscriptions in the DB — never a hand-typed number.

def _founder_seat_limit() -> int:
    try:
        return int(os.environ.get("FOUNDER_SEAT_LIMIT") or "50")
    except ValueError:
        return 50


def _founder_price_ids() -> list:
    return [pid for pid in (
        (os.environ.get("STRIPE_PRICE_ID_FOUNDER") or "").strip(),
        (os.environ.get("STRIPE_PRICE_ID_FOUNDER_ANNUAL") or "").strip(),
    ) if pid]


# The seats sold before the 2026-09-04 ladder sit on the OLD founder
# prices ($149 / $1,490). They are still founder seats — "existing
# founders keep their terms" — so the cap and the public count must see
# them, while checkout keeps routing new seats to the current price and
# feature_gates keeps them on the Professional grant they were promised.
# Env-overridable; the default is the two ids the ladder replaced.
FOUNDER_LEGACY_PRICE_IDS = [
    p.strip() for p in (os.environ.get("STRIPE_PRICE_ID_FOUNDER_LEGACY")
                        or "price_1Tvf57Rh4utPVrAs9hjaXzTZ,price_1Tvf57Rh4utPVrAs1nV73EsQ").split(",")
    if p.strip()
]


def _founder_seat_price_ids() -> list:
    """Every price a founder seat has ever been sold at: the current
    ids plus the legacy ones. This is what COUNTS a seat; checkout
    routes with _founder_price_ids alone."""
    out: list = []
    for pid in _founder_price_ids() + FOUNDER_LEGACY_PRICE_IDS:
        if pid and pid not in out:
            out.append(pid)
    return out


async def _founder_seats_taken() -> int:
    """Count businesses holding ANY founder price — current or legacy —
    with a live (or recoverable — past_due keeps the seat) subscription."""
    ids = _founder_seat_price_ids()
    if not ids:
        return 0
    headers = {**_service_headers(), "Prefer": "count=exact"}
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            r = await c.get(
                f"{SUPABASE_URL}/rest/v1/businesses",
                headers=headers,
                params={
                    "subscription_plan": f"in.({','.join(ids)})",
                    "subscription_status": "in.(active,trialing,past_due)",
                    "select": "id",
                    "limit": "1",
                },
            )
        if r.status_code >= 400:
            logger.warning(f"founder seat count failed: {r.status_code}")
            return 0
        content_range = r.headers.get("content-range") or ""
        return int(content_range.split("/")[-1])
    except (ValueError, httpx.HTTPError) as e:
        logger.warning(f"founder seat count failed: {e}")
        return 0


async def _founder_summary() -> Dict[str, Any]:
    """The founder offer's public shape (status + plans endpoints)."""
    ids = _founder_price_ids()
    out: Dict[str, Any] = {"configured": bool(ids)}
    if not ids:
        return out
    limit = _founder_seat_limit()
    taken = await _founder_seats_taken()
    out.update({
        "plan": "professional",
        "price_id": ids[0],
        "seat_limit": limit,
        "seats_taken": taken,
        "seats_left": max(0, limit - taken),
    })
    return out


async def _price_display(pid: str) -> Optional[Dict[str, Any]]:
    """Live display data for a Stripe price id, or None."""
    if not (pid and os.environ.get("STRIPE_SECRET_KEY")):
        return None
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            r = await c.get(f"{STRIPE_API_BASE}/prices/{pid}",
                            auth=(_stripe_key(), ""),
                            headers=_stripe_headers())
        if r.status_code < 400:
            pr = r.json()
            return {
                "unit_amount": pr.get("unit_amount"),
                "currency": pr.get("currency"),
                "interval": ((pr.get("recurring") or {}).get("interval")),
            }
    except Exception as e:
        logger.warning(f"price fetch {pid} failed: {e}")
    return None


# ─── Status (no auth) ──────────────────────────────────────────────────

@router.get("/status")
async def billing_status_endpoint():
    """Lets the frontend gate the Start Subscription button without
    needing to call /checkout speculatively."""
    import feature_gates
    return {
        "configured":         bool(os.environ.get("STRIPE_SECRET_KEY")),
        "has_price_id":       bool(os.environ.get("STRIPE_PRICE_ID_DEFAULT")),
        "has_webhook_secret": bool(os.environ.get("STRIPE_WEBHOOK_SECRET")),
        "tiers_configured":   {p: bool((os.environ.get(f"STRIPE_PRICE_ID_{p.upper()}") or "").strip())
                               for p in feature_gates.PLANS},
        "founder":            await _founder_summary(),
        "enforce":            feature_gates.enforcement_on(),
    }


@router.get("/access")
async def billing_access(business_id: str, user: AuthedUser = Depends(require_user)):
    """The app-shell gate: is this business allowed in? (2026-07-03,
    Kevin's ruling: no payment → lose access to the subscription.)

    Any authed user may ask (team members need the answer too — the
    state itself isn't sensitive). Frontend shows the paywall on
    'locked' and a warning banner on 'grace'. Fails OPEN ('full') on
    any internal error — a billing read must never brick the app."""
    import feature_gates
    try:
        import asyncio
        import usage_metering
        import no_card_trial
        import sample_church
        business = await _load_business(business_id)
        grandfathered = usage_metering.is_grandfathered_user(
            str(business.get("owner_id") or ""))
        # The sample church (sample_church.py, 2026-11-15): a church that
        # signed up into one looks around it instead of starting a trial.
        # applies() answers False at once for everyone while the switch is
        # off or nobody is listed to test it, so this is today's path.
        church_sample = False
        if not grandfathered and not (business.get("subscription_status") or "").strip():
            # The email is only the owner's to vouch for: a team member
            # opening the app says nothing about who signed up.
            owner_email = (user.email if str(user.id) == str(business.get("owner_id") or "")
                           else None)
            church_sample = await asyncio.to_thread(
                sample_church.applies, business, owner_email, grandfathered=False)
            # The no-card trial's second door. Signup starts it; a business
            # that missed it there (created before it existed, or the start
            # failed) gets it the first time the app shell asks. Only a
            # business with no status at all can qualify, so every other
            # load skips this without a read.
            # A sample church never has a trial (eligible() says so too).
            # The row is select=*, so its own column answers, with no read.
            # No church does either (eligible() says "church", 2026-11-16):
            # it stays locked / no_subscription, which is the app's plan
            # screen, and its own `type` answers that with no read.
            if (not church_sample and business.get("is_sample") is not True
                    and await asyncio.to_thread(
                        no_card_trial.start, business, "access", owner_email)):
                business = await _load_business(business_id)
        # A trial ends on whichever runs out first, the calendar or the
        # tank. access_state is pure, so the tank half is read here.
        trial_spent = usage_metering.trial_credits_exhausted(
            business_id, business)
        state = feature_gates.access_state(business, grandfathered, trial_spent,
                                           church_sample=church_sample)
        out = {
            "ok": True,
            **state,
            "subscription_status": business.get("subscription_status"),
            "trial_ends_at": business.get("trial_ends_at"),
            "plan": feature_gates.plan_of(business),
            "enforce": feature_gates.enforcement_on(),
            **no_card_trial.describe(business),
        }
        # A paused (or about to pause) plan, for the banner (plan_pause.py).
        import asyncio as _asyncio
        import plan_pause
        out["pause"] = await _asyncio.to_thread(plan_pause.describe, business.get("id"), fresh=True)
        if state.get("state") == "sample":
            out["sample"] = await _sample_block(
                business, church_sample,
                may_make=str(user.id) == str(business.get("owner_id") or ""))
        return out
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"/billing/access failed open: {e}")
        return {"ok": True, "state": "full", "reason": "error_fail_open"}


async def _sample_block(business: Dict[str, Any], church_sample: bool, *,
                        may_make: bool = False) -> Dict[str, Any]:
    """The `sample` block of /billing/access, for a sample row or a church
    looking around one: which business is the sample, whose it is, whether it
    is seeded yet, Chief's questions left, and the promise. A home with no
    sample yet gets it made here (idempotent), which covers a signup whose
    background ensure() failed and churches that signed up before this.
    Only the owner's own load makes one (`may_make`): any signed-in person
    may ask this endpoint, and a write belongs to the business's owner; the
    sample is theirs, and only they can open it. Anyone else reads.
    Never raises: the app's shell must not fall open over this block."""
    import asyncio
    import sample_church
    home_id = business.get("id")
    try:
        if not church_sample:
            # The row itself is the sample.
            home_id = business.get("sample_of")
            sample: Optional[Dict[str, Any]] = business
        elif may_make:
            sample = await asyncio.to_thread(sample_church.ensure, business)
        else:
            sample = await asyncio.to_thread(sample_church.sample_for, home_id)
        return await asyncio.to_thread(
            sample_church.access_block, home_id=home_id, sample=sample,
            owner_id=business.get("owner_id"))
    except Exception as e:
        logger.warning(f"/billing/access sample block failed: {type(e).__name__}: {e}")
        return {"business_id": None, "home_business_id": str(home_id) if home_id else None,
                "ready": False, "questions_left": None,
                "questions_of": sample_church.questions_of(),
                "read_posts": list(sample_church.READ_POSTS),
                "promise": None, "free_moves_left": None}


async def _plan_entry(plan: str) -> Dict[str, Any]:
    """One plan card's price data: monthly price id + live display, the
    annual variant (2 months free; checkout takes plan='<tier>_annual'), and
    the three-month one once its price is set (plan='<tier>_quarterly')."""
    pid = (os.environ.get(f"STRIPE_PRICE_ID_{plan.upper()}") or "").strip()
    entry: Dict[str, Any] = {"plan": plan, "configured": bool(pid), "price_id": pid or None}
    display = await _price_display(pid)
    if display:
        entry.update(display)
    annual_pid = (os.environ.get(f"STRIPE_PRICE_ID_{plan.upper()}_ANNUAL") or "").strip()
    if annual_pid:
        entry["annual_price_id"] = annual_pid
        annual_display = await _price_display(annual_pid)
        if annual_display:
            entry["annual_unit_amount"] = annual_display.get("unit_amount")
    # Every three months: on the card only when its price exists AND Stripe
    # can show the amount, so the page never offers a term with no figure.
    quarterly_pid = (os.environ.get(f"STRIPE_PRICE_ID_{plan.upper()}_QUARTERLY") or "").strip()
    if quarterly_pid:
        quarterly_display = await _price_display(quarterly_pid)
        if quarterly_display and quarterly_display.get("unit_amount") is not None:
            entry["quarterly_price_id"] = quarterly_pid
            entry["quarterly_unit_amount"] = quarterly_display.get("unit_amount")
    return entry


def _price_plans() -> Dict[str, Dict[str, Optional[str]]]:
    """Every plan price id we hold: {price_id: {plan, every}}, `every` being
    "month", "quarter" (every three months) or "year" (None for a retired
    price, whose term isn't written down). Read from the names of the env vars, so it asks Stripe nothing.

    The Billing page finds a business's own card by this. Without it the page
    knew only each plan's regular monthly and yearly ids, so a church on a
    FOUNDING price (a different id, church_founding) was shown a raw price id
    where its plan's name belongs and no card marked as its own."""
    import feature_gates
    out: Dict[str, Dict[str, Optional[str]]] = {}
    for env_key, plan in feature_gates.PRICE_ENV_TO_PLAN.items():
        pid = (os.environ.get(f"STRIPE_PRICE_ID_{env_key}") or "").strip()
        if pid:
            out[pid] = {"plan": plan, "every": ("year" if "_ANNUAL" in env_key else
                                                "quarter" if "_QUARTERLY" in env_key else "month")}
    for pid, plan in feature_gates.price_to_plan().items():
        out.setdefault(pid, {"plan": plan, "every": None})
    return out


def _plan_detail(fg, limits: Dict[str, Any], p: str) -> Dict[str, Any]:
    import chief_models
    import church_storage
    lim = limits.get(p) or {}
    return {
        "credits_monthly": lim.get("chief_messages_monthly"),
        "max_seats": lim.get("max_seats"),
        "max_businesses": lim.get("max_businesses"),
        "bank_connections": lim.get("plaid_connections"),
        "deep_analysis": chief_models.deep_analysis_label(p),
        "deep_model": chief_models.tier_deep_model_label(p),
        # Church plans: the size each is for, the texts and sermon clip hours
        # it includes. None on every other plan (not held to a text count).
        "texts_monthly": lim.get("texts_monthly"),
        "clip_hours_monthly": lim.get("clip_hours_monthly"),
        # The storage a church plan includes, in GB (church_storage). None on
        # every other plan, and on every plan until CHURCH_STORAGE is on for
        # everyone, so the cards don't promise it before then.
        "storage_gb": lim.get("storage_gb") if church_storage.cards_on() else None,
        "people_on_sunday": _people_on_sunday(p),
    }


def _plan_display(plan: str) -> str:
    import billing_limits
    return billing_limits.PLAN_DISPLAY.get(plan, plan.title())


def _people_on_sunday(plan: str) -> Optional[Dict[str, int]]:
    import pricing_config
    band = pricing_config.church_size_bands().get(plan)
    return {"from": band[0], "to": band[1]} if band else None


@router.get("/plans")
async def billing_plans(for_type: Optional[str] = None):
    """The configured tiers with live price display data from Stripe.
    Unconfigured tiers are listed with configured=false (pricing TBD).

    `for_type` (a business type, e.g. "barber") adds `audience_plans`:
    the plans sold only to that kind of business (Solo / Booked / Boss
    for barbers and salons), and only once each is offered. The public
    `plans` list never changes shape, so the site and every older caller
    read it as before. Checkout enforces the audience on the real
    business; this is just which cards to draw."""
    import feature_gates as fg
    out = [await _plan_entry(plan) for plan in fg.PLANS]
    audience_keys = fg.audience_plans_for(for_type) if for_type else []
    audience = [await _plan_entry(plan) for plan in audience_keys]

    # Founding-member offer: Professional at the locked launch rate,
    # first FOUNDER_SEAT_LIMIT seats. Seat counts are real.
    founder = await _founder_summary()
    if founder.get("configured"):
        display = await _price_display(founder.get("price_id") or "")
        if display:
            founder.update(display)

    # In FEATURE_MIN_PLAN order, so the cards list features the same way
    # for every plan; plan_features() is the one answer to "included?".
    # Unannounced gates stay off the cards until their screen ships.
    features_by_plan = {p: [f for f in fg.FEATURE_MIN_PLAN
                            if f in fg.plan_features(p) and f not in fg.UNANNOUNCED_FEATURES]
                        for p in list(fg.PLANS) + audience_keys}

    # The offer numbers per tier, for the plan cards. plan_limits() is
    # the single source of truth (env-dialed credits included); None on
    # a limit = unlimited. deep_analysis is the CUSTOMER wording
    # (Standard/Advanced/Maximum — vendor-neutral, 2026-08-19 ruling);
    # deep_model keeps the real model name for owner surfaces (Mission
    # Control). Both go None while a CHIEF_MODEL_DEEP override has the
    # tier ladder switched off — no surface may promise a difference
    # the override is currently denying.
    limits = fg.plan_limits()
    plan_details = {p: _plan_detail(fg, limits, p) for p in list(fg.PLANS) + audience_keys}
    # What Chief does for the business's marketing on each plan (plan B14):
    # one sentence per plan, so a Boss card says open chairs where the
    # marketing_week key alone would read as Professional's five posts.
    marketing_by_plan = {p: fg.MARKETING_LADDER[p] for p in list(fg.PLANS) + audience_keys
                         if p in fg.MARKETING_LADDER}

    # A church sees its own ladder (Small / Growing / Established / Large)
    # once offered, and the numbers around it: texts past the plan, one more
    # login, the move, and where a Multi-site quote starts.
    church_offer = None
    church_founding_state = None
    if any(p in fg.CHURCH_PLANS for p in audience_keys):
        import asyncio
        import church_founding
        import pricing_config
        import church_billing
        church_offer = {**pricing_config.church_offer(),
                        # One extra login on a plan paid by the year (church_billing).
                        "extra_login_year_cents": church_billing.extra_login_cents(church_billing.YEARLY),
                        "extra_login_quarter_cents": church_billing.extra_login_cents(church_billing.QUARTERLY),
                        "names": {p: _plan_display(p) for p in fg.CHURCH_PLANS}}
        # The founding churches' price: how many places are left (None while
        # the offer is off or the count can't be read: nothing is promised).
        founding = await asyncio.to_thread(church_founding.public_state)
        # While a place is open: the founding price per plan beside the regular
        # one the plan entries carry, and the offer's last day.
        prices = await asyncio.to_thread(church_founding.offer_prices) if founding else None
        church_founding_state = {"on": founding is not None, "spots": church_founding.spots(),
                                 "left": founding["left"] if founding else None,
                                 "ends": founding.get("ends") if founding else None,
                                 "prices": prices}

    price_plans = _price_plans()
    if church_founding_state is not None:
        # A church still on a price raised since it joined (STRIPE_PRICE_IDS_KEPT)
        # pays that price, not today's: its own card says what it really
        # charges (Small's $79 founding price, 2026-11-27).
        for pid, plan in fg.kept_price_ids().items():
            if plan in fg.CHURCH_PLANS and pid in price_plans:
                held = await asyncio.to_thread(church_founding.kept_price, pid)
                if held:
                    every = ("year" if held["year"] else
                             "quarter" if held["interval_count"] == 3 else "month")
                    price_plans[pid].update(every=every, kept_cents=held["unit_amount"])

    any_configured = any(e["configured"] for e in out)
    return {"ok": True, "plans": out, "founder": founder,
            "audience_plans": audience,
            "church_offer": church_offer,
            "church_founding": church_founding_state,
            "price_plans": price_plans,
            "features_by_plan": features_by_plan,
            "marketing_by_plan": marketing_by_plan,
            "plan_details": plan_details,
            "enforce": fg.enforcement_on(),
            "note": (None if any_configured else
                     "All features are free for every practitioner until pricing is locked.")}


@router.get("/entitlements")
async def billing_entitlements(biz: str, user: AuthedUser = Depends(require_user)):
    """Owner-scoped entitlements plus the additive edition service profile."""
    import feature_gates
    business = await _load_business(biz)
    _require_owner_of(user, business)
    out = feature_gates.entitlements(business)
    out["ok"] = True
    out["trial_ends_at"] = business.get("trial_ends_at")
    out["current_period_end"] = business.get("current_period_end")
    out["cancel_at_period_end"] = business.get("cancel_at_period_end")
    # 7/30 tier arc — the frontend FeatureGate reads this one payload;
    # grandfather/comp must ride along or the gate would lie to the
    # exact accounts require_feature() waves through.
    try:
        import usage_metering
        out["grandfathered"] = usage_metering.is_grandfathered_business(
            biz, business)
    except Exception:
        out["grandfathered"] = False
    out["comp_tier"] = (business.get("comp_tier") or None)
    import service_profile
    out["service_profile"] = service_profile.describe(business, out)
    return out


# ─── Checkout (authed) ─────────────────────────────────────────────────

class CheckoutBody(BaseModel):
    business_id: str
    price_id: Optional[str] = None  # explicit price override
    plan: Optional[str] = None      # 'starter' | 'professional' | 'practice'
    # Skip the free trial and pay today (2026-09-04, Kevin: "if a person
    # wants to bypass the 7 days trial"). The first charge lands at
    # checkout and the full monthly tank is theirs at once, instead of
    # the trial's smaller one. Off by default; the trial stays the door.
    skip_trial: bool = False
    promotion_code: Optional[str] = Field(default=None, max_length=64)


def _price_for_plan(plan):
    """Resolve a plan key -> Stripe price id from env. Accepts the tier
    names plus the variant keys in feature_gates.PRICE_ENV_TO_PLAN
    ('founder', 'professional_annual', …) — anything else falls through
    to the legacy single-plan default. The allow-list keeps arbitrary
    strings from probing env vars."""
    import feature_gates
    if plan:
        key = (plan or "").strip().upper()
        if key in feature_gates.PRICE_ENV_TO_PLAN:
            pid = (os.environ.get(f"STRIPE_PRICE_ID_{key}") or "").strip()
            if pid:
                return pid
    return (os.environ.get("STRIPE_PRICE_ID_DEFAULT") or "").strip()


# ─── One subscription per business ────────────────────────────────────
# Checkout always makes a NEW subscription, so "Switch plan" sent to
# Checkout left a business with two: two charges a month, the row following
# whichever Stripe wrote last, and a later cancel of the old one marking the
# business canceled while the new one went on charging. A plan change moves
# the plan item of the subscription it already has: the same card, the same
# renewal day, any extra logins left where they are, and a trial stays a
# trial.
HOLDS_A_SUBSCRIPTION = ("trialing", "active", "past_due", "unpaid", "paused", "incomplete")


def _held_subscription(biz: Dict[str, Any]) -> str:
    """The subscription this business already has, or "". A row with a
    status but no subscription id is a no-card trial, which has nothing to
    move and still buys through Checkout."""
    sub_id = (biz.get("stripe_subscription_id") or "").strip()
    return sub_id if sub_id and biz.get("subscription_status") in HOLDS_A_SUBSCRIPTION else ""


def _term_of(price: Optional[Dict[str, Any]]) -> tuple:
    """How often a Stripe price bills: ("month", 1), ("year", 1), and
    ("month", 3) for every three months. Twelve months is a year. ("", 1)
    when the price carries no interval."""
    rec = (price or {}).get("recurring") or {}
    interval = str(rec.get("interval") or "")
    try:
        count = int(rec.get("interval_count") or 1)
    except (TypeError, ValueError):
        count = 1
    if interval == "month" and count == 12:
        return ("year", 1)
    return (interval, count)


async def _price(price_id: str) -> Optional[Dict[str, Any]]:
    """A Stripe price as Stripe holds it (its amount and how often it bills),
    or None when it can't be read: the caller then does what it did before it
    could ask, so a read here never stops a plan change."""
    try:
        return await _stripe_get(f"/prices/{quote(price_id, safe='')}", [])
    except Exception as e:  # noqa: BLE001
        logger.warning(f"price {price_id} unreadable, switching without it: {type(e).__name__}: {e}")
        return None


# An upgrade is paid for the day it is taken (Kevin, 2026-11-16: "Yes build").
# Stripe's own default puts the difference on the NEXT bill, and on a yearly
# plan the next bill is the renewal: Starter to The Solutionist in month two
# was ten months on the higher plan before a cent of the difference was owed,
# and a cancel before that bill meant it never was. So a move to a dearer
# price on the same billing term is invoiced now, and it only happens if the
# card takes it (error_if_incomplete: Stripe answers 402 and changes nothing).
# A move to a cheaper price still leaves its credit for the next bill, and a
# change of term (monthly to yearly) is charged at once by Stripe already.
PAID_TODAY = {"proration_behavior": "always_invoice", "payment_behavior": "error_if_incomplete"}
CARD_REFUSED = ("Your card didn't take the charge, so nothing has changed. "
                "Update your card under Manage Subscription and try again, "
                "or write to us and we'll help.")


def _costs_more(old: Optional[Dict[str, Any]], new: Optional[Dict[str, Any]]) -> bool:
    try:
        return int((new or {}).get("unit_amount") or 0) > int((old or {}).get("unit_amount") or 0)
    except (TypeError, ValueError):
        return False


async def _switch_plan(biz: Dict[str, Any], sub_id: str, price_id: str,
                       plan: Optional[str]) -> Optional[Dict[str, Any]]:
    """Move the business's one subscription to this price. None when Stripe
    says that subscription has already ended, so the row was behind and
    Checkout is the right door after all. The webhook writes the change too;
    this writes it now so the page shows it at once.

    A dearer price on the same term is charged today (PAID_TODAY). A change
    of term takes a church's extra office logins and extra storage with it,
    because Stripe holds one subscription to one billing term
    (church_billing.logins_for_term, storage_for_term)."""
    import billing_limits
    import feature_gates
    path = f"/subscriptions/{quote(sub_id, safe='')}"
    sub = await _stripe_get(path, [])
    if sub.get("status") in ("canceled", "incomplete_expired"):
        return None
    if sub.get("status") not in ("trialing", "active"):
        raise HTTPException(409, "Your last payment didn't go through. "
                                 "Fix your card under Manage Subscription, then switch.")
    catalog = feature_gates.price_to_plan()
    items = ((sub.get("items") or {}).get("data")) or []
    item = next((it for it in items if ((it.get("price") or {}).get("id")) in catalog), None)
    if not item:
        raise HTTPException(409, "We can't change this subscription from here. Write to us and we'll do it for you.")
    name = billing_limits.PLAN_DISPLAY.get(plan or "", (plan or "your new plan").title())
    if (item.get("price") or {}).get("id") == price_id:
        return {"switched": True, "changed": False, "plan": plan, "plan_name": name}
    old_price = item.get("price") or {}
    new_price = await _price(price_id)
    form: Dict[str, Any] = {
        "items": [{"id": item["id"], "price": price_id}],
        "proration_behavior": "create_prorations",
        "cancel_at_period_end": False,
    }
    charged_today = False
    if new_price is not None and _term_of(new_price)[0]:
        if _term_of(new_price) != _term_of(old_price):
            import church_billing
            form["items"] += (church_billing.logins_for_term(items, _term_of(new_price))
                              + church_billing.storage_for_term(items, _term_of(new_price)))
        elif sub.get("status") == "active" and _costs_more(old_price, new_price):
            form.update(PAID_TODAY)
            charged_today = True
    try:
        updated = await _stripe_post(path, form)
    except HTTPException as e:
        if charged_today and e.status_code == 402:
            raise HTTPException(402, CARD_REFUSED)
        raise
    await _apply_subscription_state("customer.subscription.updated", updated, biz["id"])
    return {"switched": True, "changed": True, "plan": plan, "plan_name": name,
            "charged_today": charged_today}


@router.post("/checkout")
async def create_checkout(body: CheckoutBody, user: AuthedUser = Depends(require_user)):
    """Mint a Stripe Customer (if needed) + Checkout Session for a
    subscription, and return the Checkout URL the frontend opens. A business
    that already has a subscription gets no URL: its plan moves in place and
    the answer says `switched`."""
    import feature_gates
    requested = (body.plan or "").strip().lower()
    requested_base = next((requested[:-len(t)] for t in ("_annual", "_quarterly") if requested.endswith(t)),
                          requested)
    if requested_base in feature_gates.AUDIENCE_PLANS or requested in feature_gates.CHURCHSAVVY_PLANS:
        # Strict: an audience plan resolves to ITS price or nothing.
        # _price_for_plan falls back to the default (Professional) price,
        # which would put a barber who asked for Solo on a Professional
        # checkout while Solo's price isn't set yet. ChurchSavvy's the same.
        price_id = (body.price_id or
                    os.environ.get(f"STRIPE_PRICE_ID_{requested.upper()}") or "").strip()
        if not price_id:
            raise HTTPException(409, "That plan isn't open yet.")
    else:
        price_id = (body.price_id or _price_for_plan(body.plan)).strip()
    if not price_id:
        raise HTTPException(409, "Pricing is not configured yet (no Stripe price ids set). "
                                 "Everything stays free until pricing is locked.")
    # An explicit price must be one of OUR plan prices. The platform's
    # Stripe account can hold other recurring prices, and a subscription
    # on a price the catalog doesn't know resolves to no plan, which
    # limit_for answers with Starter's limits — so a raw price id from
    # the client was a way to buy Starter at any price in the account.
    # The app only ever sends `plan`; this closes the side door.
    if body.price_id:
        if price_id not in feature_gates.price_to_plan():
            raise HTTPException(400, "That isn't one of our plan prices.")

    # Founding-member cap: once the seats are gone, they're gone. Checked
    # against real subscriptions at session-creation time. (A race between
    # two simultaneous checkouts can momentarily oversell by one — accept
    # it; the founding member you'd have to claw back costs more in trust
    # than the seat.)
    plan_key = (body.plan or "").strip().lower()
    is_founder = plan_key.startswith("founder") or price_id in _founder_price_ids()
    if is_founder:
        limit = _founder_seat_limit()
        taken = await _founder_seats_taken()
        if taken >= limit:
            raise HTTPException(409, f"All {limit} founding seats are taken — "
                                     "the standard Professional plan is open.")

    biz = await _load_business(body.business_id)
    _require_owner_of(user, biz)
    # A sample church is never bought (sample_church.py): its home is, and
    # choosing a plan there starts the church and ends the sample.
    import sample_church
    await sample_church.refuse_async(biz, "checkout")

    # Plans sold to one kind of business: only that kind may buy, and
    # only once the plan is offered. Checked on the RESOLVED plan, so a
    # raw catalog price id for Solo is held to the same rule as plan=solo.
    resolved = feature_gates.price_to_plan().get(price_id)
    if resolved in feature_gates.AUDIENCE_PLANS:
        if resolved not in feature_gates.audience_plans_for(biz.get("type")):
            import billing_limits
            name = billing_limits.PLAN_DISPLAY.get(resolved, resolved.title())
            raise HTTPException(
                409, f"The {name} plan isn't available for this business.")
    # Church plans are priced by size with nothing held back, so no codes:
    # MINISTRY20 (20% off forever, open to any business) retires for them.
    church_plan = resolved in feature_gates.CHURCH_PLANS
    if church_plan and body.promotion_code:
        raise HTTPException(409, "Church plans don't take discount codes; the price is set by your church's size.")
    # The founding churches (church_founding, Kevin 2026-11-13): the first
    # churches keep the price they start at, so a founding church, or one
    # taking an open place, pays the founding price once a list price has
    # gone up. Unset, it is the list price. Before the switch below, so a
    # change of size moves to the same price.
    if church_plan:
        import church_founding
        price_id = await church_founding.checkout_price(biz, resolved, price_id)
    # ChurchSavvy on its own: churches on ChurchSavvy alone, once the
    # switch opens it, back to ChurchSavvy's own page (churchsavvy_billing).
    church_savvy = None
    if resolved in feature_gates.CHURCHSAVVY_PLANS:
        import churchsavvy_billing
        church_savvy = churchsavvy_billing.checkout_rules(biz, user, resolved)
    # One business, one subscription: a plan change moves the subscription
    # it already has, and only a business without one goes on to Checkout.
    sub_id = _held_subscription(biz)
    if sub_id:
        if body.promotion_code:
            raise HTTPException(409, "A code goes on a new subscription, and yours is already running.")
        switched = await _switch_plan(biz, sub_id, price_id, resolved)
        if switched is not None:
            return switched

    customer_id = biz.get("stripe_customer_id")
    if not customer_id:
        # Create a Customer keyed back to this business + auth user.
        cust = await _stripe_post("/customers", {
            "email": user.email,
            "name":  biz.get("name") or "Solutionist user",
            "metadata": {
                "business_id":   biz["id"],
                "auth_user_id":  user.id,
                "business_name": biz.get("name") or "",
            },
        })
        customer_id = cust["id"]
        await _patch_business(biz["id"], {"stripe_customer_id": customer_id})
        logger.info(f"Created Stripe customer {customer_id} for business {biz['id']}")

    # Mint the Checkout Session. (Pricing v2, 2026-07-12: the metered
    # PAYG overage line item is GONE — usage beyond the allowance draws
    # down prepaid credit packs instead. See /billing/credits/checkout.)
    line_items: list = [{"price": price_id, "quantity": 1}]
    discount_options = {"allow_promotion_codes": not (church_savvy or church_plan)}
    if body.promotion_code:
        from stripe_discounts import resolve_code
        promo = await resolve_code(body.promotion_code)
        discount_options = {"discounts": [{"promotion_code": promo["id"]}]}
    session = await _stripe_post("/checkout/sessions", {
        **discount_options,
        "mode": "subscription",
        "customer": customer_id,
        "line_items": line_items,
        "success_url": church_savvy["success_url"] if church_savvy
                       else _success_url() + "?session_id={CHECKOUT_SESSION_ID}",
        "cancel_url":  church_savvy["cancel_url"] if church_savvy else _cancel_url(),
        # Echo business_id in metadata so the webhook can resolve back
        # even if the customer object's metadata is missing it.
        "subscription_data": _subscription_data(biz, user, skip_trial=_pays_today(resolved, body.skip_trial)),
        "metadata": _checkout_metadata(biz, user, price_id, is_founder),
    })
    return {"url": session.get("url"), "id": session.get("id")}


def _checkout_metadata(biz, user, price_id: str, is_founder: bool) -> Dict[str, str]:
    """The Checkout Session's own metadata. A founder checkout carries
    founder_seat=1 so the success page can hand the new holder their
    Founding Charter. The charter's copy is the monthly seat, so an
    annual founder price says so and gets the plain page instead of a
    charter that would quote the wrong cadence."""
    meta = {"business_id": biz["id"], "auth_user_id": user.id}
    if is_founder:
        meta["founder_seat"] = "1"
        annual = (os.environ.get("STRIPE_PRICE_ID_FOUNDER_ANNUAL") or "").strip()
        if annual and price_id == annual:
            meta["founder_interval"] = "year"
    return meta


# ─── Prepaid credit packs (Pricing v2 Phase C, 2026-07-12) ────────────
# One-time payments via inline price_data — no dashboard products to
# configure. The webhook (checkout.session.completed with
# metadata.kind=credit_pack) grants the units; credit_ledger's UNIQUE
# stripe_payment_id makes retries harmless.

class CreditCheckoutBody(BaseModel):
    business_id: str
    pack: str  # 'small' | 'medium' | 'large'


@router.post("/credits/checkout")
async def create_credit_checkout(body: CreditCheckoutBody,
                                 user: AuthedUser = Depends(require_user)):
    """Mint a one-time-payment Checkout Session for a credit pack."""
    import credit_ledger
    # credit_packs() not the import-time CREDIT_PACKS snapshot: one
    # source of truth, so a repriced pack can never be sold at the old
    # unit count while the meter grants the new one.
    _packs = credit_ledger.credit_packs()
    p = _packs.get((body.pack or "").strip().lower())
    if not p:
        raise HTTPException(400, f"pack must be one of {sorted(_packs)}")
    if not os.environ.get("STRIPE_SECRET_KEY", "").strip():
        raise HTTPException(409, "Payments aren't configured yet — credits can't be "
                                 "purchased until Stripe is connected.")

    biz = await _load_business(body.business_id)
    _require_owner_of(user, biz)
    import sample_church
    await sample_church.refuse_async(biz, "credits")

    pack = (body.pack or "").strip().lower()
    payload: Dict[str, Any] = {
        "mode": "payment",
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": "usd",
                "unit_amount": p["cents"],
                "product_data": {
                    "name": credit_ledger.pack_name(p["units"]),
                    "description": ("Prepaid credits for anything that uses them, not "
                                    "just flyers. They never expire; your monthly plan "
                                    "allowance is always used first."),
                },
            },
        }],
        "success_url": _success_url() + "?credits=1&session_id={CHECKOUT_SESSION_ID}",
        "cancel_url":  _cancel_url(),
        "metadata": {
            "kind":         "credit_pack",
            "credit_pack":  pack,
            "credit_units": str(p["units"]),
            "business_id":  biz["id"],
            "auth_user_id": user.id,
        },
    }
    # Attach the existing Stripe customer when there is one (unified
    # billing history); packs work fine without a customer too.
    if biz.get("stripe_customer_id"):
        payload["customer"] = biz["stripe_customer_id"]
    else:
        payload["customer_email"] = user.email

    session = await _stripe_post("/checkout/sessions", payload)
    return {"url": session.get("url"), "id": session.get("id")}


@router.get("/credits/{business_id}")
async def credits_overview_endpoint(business_id: str,
                                    user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Credits-surfacing (2026-08-01) — the CreditsCard read. MEMBER+
    (role-ranked seat access, unlike the owner-only /billing/usage):
    every seat that can spend AI actions may see the balance.

    Shape: { ok, monthly: {allowance, used, remaining, resets_at},
    packs: {granted, used, remaining}, total_remaining, low, catalog }.
    Consumption order (documented in usage_metering.credits_overview):
    monthly allowance first — packs only burn beyond it."""
    from business_users_router import require_role
    require_role(business_id, str(user.id), "member")
    import usage_metering
    return usage_metering.credits_overview(business_id)


@router.get("/usage")
async def billing_usage(biz: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """The Plan & Usage meter's one read: weighted usage vs allowance,
    prepaid credit balance, and the pack catalog."""
    import credit_ledger
    import usage_metering
    biz_row = await _load_business(biz)
    _require_owner_of(user, biz_row)
    s = usage_metering.usage_summary(biz, biz_row)
    s["credits"] = credit_ledger.summary(biz)
    s["packs"] = credit_ledger.credit_packs()
    # A church plan's texts this month (church_texts.py); None on any other plan.
    import asyncio
    import church_texts
    # subscription_plan holds the Stripe price id, so the plan comes from
    # church_plan_of (price -> plan, comp_tier first), never the column itself.
    s["texts"] = await asyncio.to_thread(church_texts.summary, biz,
                                         church_texts.church_plan_of(biz_row))
    return s


# ─── The no-card trial's phone check (no_card_trial.py) ──────────────
# A verified phone unlocks the free site build. Owner only: it is the
# owner's own phone, and the one free build per person rides on it.

class TrialPhoneSendBody(BaseModel):
    business_id: str
    phone: str = Field(..., max_length=32)


class TrialPhoneVerifyBody(BaseModel):
    business_id: str
    phone: str = Field(..., max_length=32)
    code: str = Field(..., max_length=12)
    token: str = Field(..., max_length=200)


@router.post("/trial/phone/send")
async def trial_phone_send(body: TrialPhoneSendBody,
                           user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    import asyncio
    import no_card_trial
    biz = await _load_business(body.business_id)
    _require_owner_of(user, biz)
    try:
        return await asyncio.to_thread(no_card_trial.send_phone_code,
                                       body.business_id, body.phone)
    except no_card_trial.PhoneError as e:
        raise HTTPException(400, {"error": "phone_check", "message": str(e)})
    except Exception as e:
        logger.warning(f"trial phone send failed: {type(e).__name__}: {e}")
        raise HTTPException(503, {"error": "phone_check",
                                  "message": "The phone check isn't available just now — "
                                             "try again in a moment."})


@router.post("/trial/phone/verify")
async def trial_phone_verify(body: TrialPhoneVerifyBody,
                             user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    import asyncio
    import no_card_trial
    biz = await _load_business(body.business_id)
    _require_owner_of(user, biz)
    try:
        return await asyncio.to_thread(no_card_trial.verify_phone_code, body.business_id,
                                       body.phone, body.code, body.token)
    except no_card_trial.PhoneError as e:
        raise HTTPException(400, {"error": "phone_check", "message": str(e)})
    except Exception as e:
        logger.warning(f"trial phone verify failed: {type(e).__name__}: {e}")
        raise HTTPException(503, {"error": "phone_check",
                                  "message": "The phone check isn't available just now — "
                                             "try again in a moment."})


@router.get("/trial/preview-token")
async def trial_preview_token(business_id: str,
                              user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """The editor's key to a no-card trial's site preview
    (no_card_trial.preview_ok). The preview addresses need no sign-in, so
    while the site is preview-only they show it only with this token;
    the app adds it as ?pv=. Any seat on the business may preview its
    site, so member+, like the credits card. `needed` says whether the
    previews are gated right now — the app can skip the token when not."""
    from business_users_router import require_role
    require_role(business_id, str(user.id), "member")
    import no_card_trial
    try:
        needed = no_card_trial.blocks(business_id) is not None
        token = no_card_trial.preview_token(business_id) if needed else None
    except Exception as e:
        logger.warning(f"preview token failed open: {type(e).__name__}: {e}")
        return {"ok": True, "needed": False, "token": None}
    return {"ok": True, "needed": needed, "token": token,
            "expires_in": no_card_trial.PREVIEW_TTL_SECONDS if needed else None}


def _pays_today(plan, asked: bool = False) -> bool:
    """Whether this checkout charges the first month now, with no free days.
    Always when the person asked to pay today. And for a church plan (Kevin,
    2026-11-13: "we should remove the 7 days for free"): a church's move is
    done by hand and starts once the first month is paid, so choosing the
    plan is the payment. That goes for a church that is still looking around
    without a card too: its first month starts the day it chooses, not on
    the date its look-around would have ended.
    pricing_config.church_free_week() brings the free days back."""
    if asked:
        return True
    import feature_gates
    import pricing_config
    return plan in feature_gates.CHURCH_PLANS and not pricing_config.church_free_week()


def _subscription_data(biz, user, skip_trial: bool = False):
    """Checkout subscription_data: metadata + a free trial for FIRST
    subscriptions only (re-subscribers do not get a second trial), and
    none at all when the person chose to pay today."""
    data = {
        "metadata": {"business_id": biz["id"], "auth_user_id": user.id},
    }
    # 7, per Kevin, 2026-08-24. The marketing site quotes this same env
    # var (marketing_pages._trial_days), so the "N days free" on the page
    # and trial_period_days on the subscription cannot drift apart.
    try:
        trial_days = int(os.environ.get("BILLING_TRIAL_DAYS") or "7")
    except ValueError:
        trial_days = 7
    # A business on (or past) a no-card trial already HAS its trial. A card
    # added mid-trial keeps the same end date — the card unlocks the rest
    # of the tank, it does not restart the week; once that trial is over,
    # Checkout is a plain subscription. (no_card_trial.checkout_trial)
    import no_card_trial
    no_card = None if skip_trial else no_card_trial.checkout_trial(biz)
    if no_card is not None:
        if no_card.get("trial_end"):
            data["trial_end"] = no_card["trial_end"]
        data["metadata"]["from_no_card_trial"] = "true"
    elif trial_days > 0 and not biz.get("stripe_subscription_id") and not skip_trial:
        data["trial_period_days"] = trial_days
    if skip_trial:
        data["metadata"]["skipped_trial"] = "true"
    return data


# ─── Portal (authed) ───────────────────────────────────────────────────
# Stripe opens a portal session with the settings it's handed, or the
# account's saved default, and refuses when there is neither. The live
# account never saved a default (2026-11-06: no configurations at all), so
# the portal's settings live here and every session carries them. Plan
# changes stay in the app, where a church's extra logins are looked after
# and the price is shown first: the portal is the card, the invoices and
# cancelling, which runs to the end of the paid period.
PORTAL_MARK = "solutionist_billing"
PORTAL_REASONS = ("too_expensive", "unused", "too_complex", "missing_features",
                  "switched_service", "low_quality", "customer_service", "other")
_portal_configuration_id: Optional[str] = None


def _portal_settings() -> Dict[str, Any]:
    return {
        "metadata": {"made_by": PORTAL_MARK},
        "business_profile": {
            "headline": "Your plan, your card and your invoices",
            "privacy_policy_url": "https://mysolutionist.app/privacy",
            "terms_of_service_url": "https://mysolutionist.app/terms",
        },
        "features": {
            "customer_update": {"enabled": True, "allowed_updates": ["email", "address"]},
            "invoice_history": {"enabled": True},
            "payment_method_update": {"enabled": True},
            # Cancelling asks why (optional): the same reasons the app's own
            # cancel flow offers (plan_cancel.REASONS), so Mission Control and
            # the win-back note read one list whichever door was used.
            "subscription_cancel": {"enabled": True, "mode": "at_period_end",
                                    "cancellation_reason": {"enabled": True,
                                                            "options": list(PORTAL_REASONS)}},
            "subscription_update": {"enabled": False},
        },
    }


def _asks_why(config: Dict[str, Any]) -> bool:
    """Whether a portal configuration already asks the cancellation reason."""
    cancel = ((config.get("features") or {}).get("subscription_cancel") or {})
    return bool((cancel.get("cancellation_reason") or {}).get("enabled"))


async def _portal_configuration() -> Optional[str]:
    """The id of our portal settings, made once if Stripe doesn't hold them.
    Remembered per process; replicas find the same one by its mark. None when
    Stripe won't answer, so the session falls back to the account's default
    rather than a read here costing someone the portal."""
    global _portal_configuration_id
    if _portal_configuration_id:
        return _portal_configuration_id
    try:
        got = await _stripe_get("/billing_portal/configurations",
                                [("active", "true"), ("limit", "100")])
        ours = next((c for c in got.get("data") or []
                     if (c.get("metadata") or {}).get("made_by") == PORTAL_MARK), None)
        if ours and not _asks_why(ours):
            # Ours from before the reason was asked: brought up to date once.
            # A refusal leaves the portal as it was, still usable.
            try:
                await _stripe_post(f"/billing_portal/configurations/{ours['id']}",
                                   {"features": _portal_settings()["features"]})
            except Exception as e:
                logger.error(f"portal configuration update failed: {type(e).__name__}: {e}")
        ours = ours or await _stripe_post("/billing_portal/configurations", _portal_settings())
        _portal_configuration_id = ours.get("id")
    except Exception as e:
        logger.error(f"portal configuration failed: {type(e).__name__}: {e}")
    return _portal_configuration_id


class PortalBody(BaseModel):
    business_id: str


@router.post("/portal")
async def create_portal(body: PortalBody, request: Request,
                        user: AuthedUser = Depends(require_user)):
    """Mint a Stripe Customer Portal session URL for managing the
    existing subscription. 400 if the business has never had a customer."""
    # STEP-UP. Behind this door the card and the bank details change.
    # Stripe re-authenticates for some of it, but not all, and the URL
    # is a bearer link once minted.
    ledger_unlock.require_unlock(request, str(user.id), ledger_unlock.SCOPE_DANGER,
                                 business_id=body.business_id)
    biz = await _load_business(body.business_id)
    _require_owner_of(user, biz)
    customer_id = biz.get("stripe_customer_id")
    if not customer_id:
        raise HTTPException(
            status_code=400,
            detail="This business has no Stripe customer yet. Start a subscription first.",
        )
    import churchsavvy_billing
    session = await _stripe_post("/billing_portal/sessions", {
        "customer": customer_id,
        "configuration": await _portal_configuration(),
        "return_url": churchsavvy_billing.billing_page() if churchsavvy_billing.standalone(biz)
                      else _portal_return_url(),
    })
    return {"url": session.get("url")}


# ─── Where Stripe sends the browser back to ───────────────────────────
# Checkout returns the customer's tab to success_url / cancel_url, and
# the Customer Portal returns it to STRIPE_PORTAL_RETURN_URL. All three
# default to mysolutionist.app/billing/{success,cancel,done} — and
# NOTHING served those paths. They fell past public_site's catch-all and
# answered `{"detail":"Not found"}`.
#
# Checkout opens in a NEW TAB (AccessGate.checkout → window.open), so the
# last thing a practitioner saw after handing over a card was raw 404
# JSON. The subscription was real — the webhook wrote it, the app's
# focus-recheck cleared the wall — but nobody believes a payment that
# ends in "Not found". These three routes are that missing ending.
#
# They live on the billing router, which is registered well before
# public_site_router, so the catch-all can never shadow them again.

APP_HOME = "https://system.mysolutionist.app"


def _valid_session_id(sid: str) -> bool:
    """A Stripe Checkout Session id, and nothing else — this value comes
    off a query string and gets interpolated into an API path."""
    return (sid.startswith("cs_") and len(sid) <= 120
            and all(c.isalnum() or c == "_" for c in sid))


async def _peek_checkout_session(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Read a finished Checkout Session back, fail-soft. None when Stripe
    isn't configured, the id isn't one, or the call fails — the page
    still renders, just without the specifics."""
    sid = (session_id or "").strip()
    if not _valid_session_id(sid) or not os.environ.get("STRIPE_SECRET_KEY", "").strip():
        return None
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            r = await c.get(f"{STRIPE_API_BASE}/checkout/sessions/{sid}",
                            auth=(_stripe_key(), ""),
                            headers=_stripe_headers())
        if r.status_code >= 400:
            logger.warning(f"session peek {sid} → {r.status_code}")
            return None
        return r.json()
    except Exception as e:
        logger.warning(f"session peek {sid} failed: {e}")
        return None


def _billing_page(*, title: str, eyebrow: str, heading: str,
                  body_html: str, cta_label: str = "Open your workspace",
                  cta_href: str = APP_HOME) -> HTMLResponse:
    """Render one of the return pages in the marketing shell. Falls back
    to a plain, self-contained page if the shell can't be imported — a
    person who just paid must never see a stack trace or a 404."""
    content = f"""
<section class="page-hero">
  <span class="orb orb-1" aria-hidden></span>
  <div class="container" style="max-width:640px;">
    <span class="eyebrow reveal">{eyebrow}</span>
    <h1 class="reveal reveal-delay-1">{heading}</h1>
    <div class="lead reveal reveal-delay-2" style="margin:16px auto 0;">{body_html}</div>
    <p class="reveal reveal-delay-3" style="margin-top:26px;">
      <a class="btn-primary" href="{cta_href}">{cta_label} &rarr;</a>
    </p>
  </div>
</section>
"""
    try:
        import marketing_pages
        html = marketing_pages._render_shell(
            title=title, description=heading,
            content_html=content, path="/billing", active="")
    except Exception as e:
        logger.warning(f"billing return page shell failed: {e}")
        html = (f"<!doctype html><meta charset=utf-8>"
                f"<meta name=viewport content='width=device-width,initial-scale=1'>"
                f"<title>{title}</title>"
                f"<body style='font:16px/1.6 system-ui,sans-serif;background:#0c0d10;"
                f"color:#e8e9ec;margin:0;padding:64px 24px;text-align:center'>"
                f"<h1 style='font-size:28px'>{heading}</h1>{body_html}"
                f"<p><a style='color:#7aa2ff' href='{cta_href}'>{cta_label} &rarr;</a></p>")
    return HTMLResponse(html)


@router.get("/success", include_in_schema=False)
async def billing_success(session_id: Optional[str] = None,
                          credits: Optional[str] = None):
    """Stripe's success_url. Confirms what was actually bought (read back
    from the session when we can) and points the tab at the app."""
    sess = await _peek_checkout_session(session_id)
    mode = (sess or {}).get("mode") or ("payment" if credits else "subscription")
    paid = (sess or {}).get("payment_status") in ("paid", "no_payment_required")
    complete = (sess or {}).get("status") == "complete"

    if credits or mode == "payment":
        heading = "Your credits are on the way."
        body = ("<p>The pack is added to your balance as soon as Stripe confirms "
                "the payment &mdash; usually within a few seconds. Your monthly "
                "allowance is always spent first; packs never expire.</p>")
        eyebrow = "Payment received"
    else:
        heading = "You're in."
        # A checkout that opened a trial has no charge yet, and saying
        # "payment received" over a $0 trial start is a lie the first
        # invoice would expose.
        trialing = bool(((sess or {}).get("subscription") and
                         (sess or {}).get("amount_total") == 0))
        eyebrow = "Subscription started"
        opening = ("<p>Your subscription is active. Welcome to the "
                   "Solutionist System.</p>") if not trialing else (
                  "<p>Your trial has started and your subscription is set up. "
                  "You won't be charged until the trial ends.</p>")
        body = opening + (
            "<p style='font-size:14px;opacity:.75;margin-top:12px;'>"
            "This tab can be closed &mdash; your workspace is in the tab you "
            "came from, and it unlocks on its own the moment Stripe confirms. "
            "If it still shows the paywall, hit <em>Check again</em> there.</p>")

    if sess and not (complete or paid):
        # Bank debits and other delayed methods complete the session
        # before the money moves. Don't promise what hasn't cleared.
        eyebrow = "Payment processing"
        heading = "Almost there."
        body = ("<p>Your payment method takes a little longer to clear. We'll "
                "switch your account on the moment it does &mdash; no action "
                "needed from you.</p>")
    elif (sess and not credits and mode == "subscription"
          and _is_founder_charter_session(sess)):
        # A founding seat that went through: the holder gets their
        # Founding Charter. Any failure building it falls through to the
        # plain page below, never an error.
        try:
            return await _founder_charter_page(sess)
        except Exception as e:
            logger.warning(f"founder charter page failed, plain page instead: {e}")

    return _billing_page(title="Subscription started", eyebrow=eyebrow,
                         heading=heading, body_html=body)


def _is_founder_charter_session(sess: Dict[str, Any]) -> bool:
    """A founder-seat checkout (create_checkout marks it) on the monthly
    founder price, the only cadence the charter's copy describes."""
    meta = sess.get("metadata") or {}
    return (str(meta.get("founder_seat") or "") == "1"
            and str(meta.get("founder_interval") or "") != "year")


async def _founder_charter_page(sess: Dict[str, Any]) -> HTMLResponse:
    """The Founding Charter for a finished founder checkout. Every value
    on it is read, not typed: the business row, the live founder count,
    the pricing dials. Raises on anything missing; the caller falls back
    to the plain success page."""
    import founder_charter
    import marketing_pages
    import pricing_config

    meta = sess.get("metadata") or {}
    business_id = str(meta.get("business_id") or "").strip()
    if not business_id:
        raise ValueError("founder session without a business_id")
    biz = await _load_business(business_id)

    limit = _founder_seat_limit()
    taken = await _founder_seats_taken()
    # The webhook that writes the founder price onto the business can
    # land after Stripe redirects the tab here. Until it does, this seat
    # is not in the count yet, so it is the next one.
    if (biz.get("subscription_plan") or "") not in _founder_seat_price_ids():
        taken += 1
    seat = min(max(taken, 1), max(limit, 1))

    prices = pricing_config.tier_price_cents()
    trial = bool(sess.get("subscription") and sess.get("amount_total") == 0)
    html = founder_charter.render_page(
        {
            "business_name": biz.get("name") or "",
            "seat": seat,
            "seat_limit": limit,
            "price_dollars": prices["founder"] // 100,
            "list_dollars": prices["professional"] // 100,
            "credits": pricing_config.founder_credits(),
            "issued": founder_charter.issued_date(),
            "trial": trial,
            "app_home": APP_HOME,
        },
        render_shell=marketing_pages._render_shell,
    )
    return HTMLResponse(html)


@router.get("/cancel", include_in_schema=False)
async def billing_cancel():
    """Stripe's cancel_url — they backed out of checkout. Nothing was
    charged, and nothing about their account changed."""
    return _billing_page(
        title="Checkout canceled",
        eyebrow="Nothing was charged",
        heading="No card, no charge.",
        body_html=("<p>You closed the checkout before it finished, so nothing "
                   "moved. Your account is exactly where you left it, and you "
                   "can start again whenever you're ready.</p>"),
        cta_label="Back to your workspace")


@router.get("/done", include_in_schema=False)
async def billing_portal_done():
    """The Customer Portal's return_url — they finished managing the
    subscription and clicked back."""
    return _billing_page(
        title="Billing updated",
        eyebrow="Billing",
        heading="All set.",
        body_html=("<p>Any change you made in the billing portal is saved. "
                   "Plan and payment changes reach your workspace within a "
                   "few seconds.</p>"),
        cta_label="Back to your workspace")



# ─── Webhook (Stripe → us) ─────────────────────────────────────────────

def _verify_stripe_signature(payload: bytes, sig_header: str, secret: str) -> None:
    """Validate Stripe's `Stripe-Signature` header. Raises 400 on
    any mismatch (missing parts, bad HMAC, stale timestamp)."""
    if not sig_header:
        raise HTTPException(400, "Missing Stripe-Signature header")
    parts: Dict[str, str] = {}
    for chunk in sig_header.split(","):
        if "=" in chunk:
            k, v = chunk.strip().split("=", 1)
            parts.setdefault(k, v)
    timestamp = parts.get("t")
    signature = parts.get("v1")
    if not timestamp or not signature:
        raise HTTPException(400, "Malformed Stripe-Signature header")
    try:
        ts = int(timestamp)
    except ValueError:
        raise HTTPException(400, "Stripe-Signature timestamp not an int")
    if abs(time.time() - ts) > SIGNATURE_TOLERANCE_S:
        raise HTTPException(400, "Stripe-Signature timestamp outside tolerance window")
    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(400, "Invalid Stripe signature")


async def _record_webhook(event: Dict[str, Any], business_id: Optional[str], error: Optional[str] = None) -> None:
    """Insert the event into stripe_webhook_events. The UNIQUE constraint
    on stripe_id dedupes — if Stripe retries, we get a 409 and just
    swallow it (we already processed)."""
    from datetime import datetime, timezone
    headers = _service_headers()
    # PRODUCTION stripe_webhook_events shape (PR3): id = Stripe event.id is
    # the PK (dedupes via 409), payload lives in `raw`, errors in
    # `processed_error`. (The old drafted billing-migration.sql shape is
    # superseded — see 2026_06_09_phasee_billing.sql.)
    body = {
        "id":            event.get("id"),
        "type":          event.get("type"),
        "livemode":      bool(event.get("livemode")),
        "business_id":   business_id,
        "raw":           event,
        "processed_at":  None if error else datetime.now(timezone.utc).isoformat(),
        "processed_error": error,
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.post(
            f"{SUPABASE_URL}/rest/v1/stripe_webhook_events",
            headers={**headers, "Prefer": "return=minimal"},
            json=body,
        )
    if r.status_code == 409:
        logger.info(f"webhook {event.get('id')} already recorded (dedupe)")
        return
    if r.status_code >= 400:
        logger.error(f"record webhook {r.status_code}: {r.text[:200]}")
        # Don't raise — we'd rather lose the audit row than 500 the webhook
        # and trigger Stripe retry storms over a logging issue.


def _resolve_business_id(event: Dict[str, Any]) -> Optional[str]:
    """Pull business_id out of the event payload. Tries the subscription's
    metadata first, then the customer's metadata."""
    obj = (event.get("data") or {}).get("object") or {}
    meta = obj.get("metadata") or {}
    bid = meta.get("business_id")
    if bid:
        return bid
    return None


async def _resolve_business_id_async(event):
    """Metadata first; else look the business up by Stripe customer id
    (covers invoice.* events, which carry no subscription metadata)."""
    bid = _resolve_business_id(event)
    if bid:
        return bid
    obj = (event.get("data") or {}).get("object") or {}
    customer = obj.get("customer")
    if not customer:
        return None
    headers = _service_headers()
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.get(
            f"{SUPABASE_URL}/rest/v1/businesses",
            headers=headers,
            params={"stripe_customer_id": f"eq.{customer}", "select": "id", "limit": "1"},
        )
    rows = r.json() if r.status_code < 400 else []
    return rows[0]["id"] if rows else None


def _period_end(sub_obj: Dict[str, Any]) -> Optional[int]:
    """When the current billing period ends, from either shape.

    THE BUG THIS FIXES: Stripe's Basil version (2025-03-31) REMOVED
    current_period_start/end from the Subscription object and moved them
    onto each subscription item, which each track their own period. We
    pin no API version, so live calls run at the account's version —
    Basil or later — and `sub_obj.get("current_period_end")` has been
    coming back None. businesses.current_period_end has been writing
    NULL, and /billing/entitlements has been serving that null to every
    surface that wants to say when a subscription renews.

    Item first (the current shape), subscription second (pre-Basil, or
    if STRIPE_API_VERSION pins an older one). Our subscriptions carry a
    single item, so item[0] IS the period; on a mixed-interval
    subscription the earliest end is the honest answer to "when does
    this renew", because that is when the customer is next charged."""
    ends = [it.get("current_period_end")
            for it in (((sub_obj.get("items") or {}).get("data")) or [])
            if it.get("current_period_end")]
    if ends:
        return min(ends)
    return sub_obj.get("current_period_end")


def _ts_to_iso(ts: Optional[int]) -> Optional[str]:
    if not ts:
        return None
    from datetime import datetime, timezone
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()


async def _church_first_start(business_id: str, sub_id: Optional[str]) -> bool:
    """Is this `active` event a church's FIRST subscription going live?

    Asked of the row as it was before this event's patch:
      · a church (church_billing.is_church, the kind of business), and
      · no Stripe subscription yet (whatever its status: nothing, or a
        no-card trial that ran or is running), or this very subscription
        still at its first payment (`incomplete`, a card that needed a
        second step).
    A renewal, a plan change, a past-due payment recovering or a second
    subscription after a cancelled one all answer False. Stripe can send
    two events for one start at once; both may answer True, and
    first_run_arc.begin() is idempotent, so one arc and at most one
    re-stamp either way. Never raises: an unreadable row answers False."""
    try:
        before = await _load_business(business_id)
    except Exception as e:  # noqa: BLE001 - a day-one nicety never fails the webhook
        logger.warning(f"[first-run] church start check skipped for {business_id}: {e}")
        return False
    import church_billing
    if not church_billing.is_church(before):
        return False
    held = str(before.get("stripe_subscription_id") or "").strip()
    if not held:
        return True
    was = str(before.get("subscription_status") or "").strip().lower()
    return held == str(sub_id or "").strip() and was in ("", "incomplete")


async def _apply_subscription_state(event_type: str, sub_obj: Dict[str, Any], business_id: Optional[str]) -> None:
    """Map a Stripe subscription object onto our businesses row."""
    if not business_id:
        logger.warning(f"{event_type}: no business_id resolvable; skipping DB update")
        return

    status_value = sub_obj.get("status")
    if event_type == "customer.subscription.deleted":
        status_value = "canceled"

    # Plan: the item whose price is one of our plans (and product nickname,
    # if available). We just store the price id as the "plan" string;
    # frontend can map to a human-friendly name later. A church's extra
    # logins are a second item on the same subscription, in no promised
    # order, so items[0] could be the logins; the first item that maps to a
    # plan wins, and items[0] only when none does (the old behavior).
    items = ((sub_obj.get("items") or {}).get("data")) or []
    import feature_gates as fg
    _plans = fg.price_to_plan()
    _plan_item = next((it for it in items if ((it.get("price") or {}).get("id")) in _plans),
                      items[0] if items else None)
    price_id = (((_plan_item or {}).get("price") or {}).get("id")) if _plan_item else None

    patch = {
        "stripe_subscription_id":  sub_obj.get("id"),
        "subscription_status":     status_value,
        "subscription_plan":       price_id,
        "trial_ends_at":           _ts_to_iso(sub_obj.get("trial_end")),
        "current_period_end":      _ts_to_iso(_period_end(sub_obj)),
        "cancel_at_period_end":    bool(sub_obj.get("cancel_at_period_end")),
    }
    # 7/30 tier arc — businesses.tier was DEAD DATA: written once as
    # 'starter' at onboarding and never touched by Stripe, so every
    # tier-chip and upsell-exemption read lied. Store the resolved plan
    # key alongside the raw price id (founder → professional). Canceled
    # subscriptions drop back to 'starter'. Requires the 2026-07-30
    # tier-vocab migration (the old CHECK only allowed starter|pro|
    # enterprise) — fails soft via retry-without-tier if unapplied.
    #
    # Every plan key in feature_gates.ALL_PLANS is the mirror's to write.
    # Until supabase/APPLY-2026-11-16-tier-all-plans.sql the CHECK did not
    # list the church plans, so a church's patch was refused, retried
    # without `tier`, and the row kept whatever it held before (the first
    # paying church kept the no-card trial's 'professional').
    plan_key = _plans.get(price_id or "")
    if status_value == "canceled":
        patch["tier"] = "starter"
    elif plan_key and status_value in ("trialing", "active"):
        patch["tier"] = plan_key
    # A church's first start, read BEFORE the patch so the row still shows
    # what it was before this event (see _church_first_start). Only an
    # `active` event asks: `trialing` opens the arc for everyone below.
    church_first_start = False
    if status_value == "active":
        church_first_start = await _church_first_start(business_id, sub_obj.get("id"))
    # The subscription the church's row held before this event's patch, so
    # the storage count is lowered only from the church's own subscription
    # (church_billing.sync_extra_storage). Read only once storage is sold.
    import church_billing
    storage_sync = plan_key in fg.CHURCH_PLANS or church_billing.has_storage_item(items)
    held_before = None
    if storage_sync and church_billing.extra_storage_prices():
        held_before = await church_billing.held_subscription(business_id)
    try:
        await _patch_business(business_id, patch)
    except Exception:
        # Unknown column / stale CHECK — ship the billing truth without
        # the tier mirror rather than losing the webhook. Said aloud
        # (Railway shows print() only): a plan the CHECK doesn't know
        # needs its migration, and the silent fallback hid the church
        # plans' missing one until the first church paid.
        if "tier" in patch:
            print(f"[billing] tier mirror refused for {str(business_id)[:8]} "
                  f"(tier={patch['tier']}); saved without it", flush=True)
        patch.pop("tier", None)
        await _patch_business(business_id, patch)
    logger.info(f"Updated business {business_id} → {status_value} ({price_id})")
    # A church's extra office logins, as the subscription carries them now.
    if plan_key in fg.CHURCH_PLANS or church_billing.extra_login_quantity(items):
        await church_billing.sync_extra_logins(business_id, items, status_value)
    # And the blocks of storage it bought (church_storage adds them to its
    # room). Lowered only on positive evidence; see sync_extra_storage.
    if storage_sync:
        await church_billing.sync_extra_storage(business_id, items, status_value,
                                                sub_id=sub_obj.get("id"), held_before=held_before)
    # Its first paid month on a church plan takes a founding place while one
    # is left (church_founding). Never fails the webhook: the patch above is
    # what it exists for, and every renewal tries again.
    if plan_key in fg.CHURCH_PLANS and status_value == "active":
        try:
            import church_founding
            await church_founding.claim(business_id, plan_key, price_id)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"founding place for {business_id} not taken this time: {e}")
    # A card arrived: a no-card trial's "coming soon" lifts now, not when
    # this process's cache expires (other replicas follow within a minute).
    try:
        import no_card_trial
        no_card_trial.forget(business_id)
    except Exception:
        pass
    # The church started for real, so its sample church goes
    # (sample_church.py, 2026-11-15). Any plan, active or trialing: either
    # way the home has a subscription now and will never look around a
    # sample again. end() marks it and deletes it in the background; a home
    # with no sample (every business today) costs one read. Never fails the
    # webhook.
    ended_sample = None
    if status_value in ("active", "trialing"):
        try:
            import sample_church
            ended_sample = await sample_church.end(business_id)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[sample] end for {business_id} failed (non-fatal): {e}")

    # Day one starts HERE. A subscription entering `trialing` is the only
    # place the system learns a trial has begun, and until now nothing
    # reacted to it — the trial_ends_at above was written and that was
    # the end of it.
    #
    # Gated on the STATUS, not the event type: Stripe can deliver
    # `updated` ahead of `created`, and begin() is idempotent, so
    # whichever arrives first opens the arc and the other stands down.
    #
    # Best-effort, off the event loop, and swallowed. The patch above is
    # what this webhook exists for; losing a billing event over a day-one
    # nicety would be the wrong trade. first_run_arc is sync (sb_clients
    # uses a blocking client), so it must not run on the loop.
    #
    # A church plan is paid at checkout, so a church arrives `active`, never
    # `trialing`, and its day one is this moment: the day it chose its plan.
    #   · A church that looked around a sample church skipped the signup
    #     door (launch_access.create_business): the arc opens here for the
    #     homes whose sample just ended.
    #   · Every other church has had no trial since 2026-11-16 (no_card_trial
    #     says "church"): it signed up, met its plans and paid, maybe days
    #     later. Its signup-door arc moves to today (begin()'s one re-stamp,
    #     before Chief's introduction, which a church can't have had while
    #     its plans stood in front of Chief), or opens here if it has none.
    #     Only on its FIRST subscription going live (_church_first_start):
    #     a renewal, a plan change or a recovered payment never asks, so a
    #     church that has been running for months can never be handed a
    #     first week, even one with no arc row.
    # Every other active subscription still opens nothing.
    if status_value == "trialing" or (
            status_value == "active" and (ended_sample or church_first_start)):
        try:
            import asyncio
            import first_run_arc
            await asyncio.to_thread(
                first_run_arc.begin, business_id,
                source="subscription",
                trial_ends_at=patch.get("trial_ends_at"))
        except Exception as e:
            logger.warning(f"[first-run] arc begin failed (non-fatal): {e}")


# ─── Event order is not state ─────────────────────────────────────────
# Stripe does not deliver events in order. Creative Genius's last payment
# failed and Stripe cancelled the subscription in the same second
# (2026-09-18): `customer.subscription.deleted` set the row to canceled,
# then `invoice.payment_failed` blindly set it back to past_due, and the
# business kept a seat for two weeks after Stripe ended it.
# `invoice.paid` had the mirror bug (a late payment re-activated a
# cancelled row). So billing events now apply the subscription as Stripe
# holds it NOW, fetched by id, and only fall back to the event's own
# payload, guarded so it never undoes a cancellation, when Stripe cannot
# be read.

_NOT_CANCELED = {"or": "(subscription_status.is.null,subscription_status.neq.canceled)"}


async def _current_subscription(sub_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """The subscription as Stripe holds it now, or None if unreadable."""
    if not sub_id:
        return None
    try:
        return await _stripe_get(f"/subscriptions/{sub_id}", [])
    except Exception as e:
        logger.warning(f"subscription {sub_id} unreadable, using the event payload: {e}")
        return None


def _invoice_subscription_id(inv: Dict[str, Any]) -> Optional[str]:
    """The subscription an invoice belongs to (older and newer API shapes)."""
    sub = inv.get("subscription")
    if isinstance(sub, dict):
        sub = sub.get("id")
    if not sub:
        sub = ((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription")
    return sub or None


async def _apply_invoice_outcome(inv: Dict[str, Any], business_id: Optional[str],
                                 fallback_status: str) -> None:
    """An invoice event changes a business only through its subscription:
    apply that subscription's current state, or, if Stripe can't be read,
    the fallback status without ever overwriting a cancellation. A
    one-off invoice (no subscription) changes nothing here."""
    if not business_id:
        return
    sub_id = _invoice_subscription_id(inv)
    if not sub_id:
        return
    current = await _current_subscription(sub_id)
    if current:
        await _apply_subscription_state("customer.subscription.updated", current, business_id)
        return
    await _patch_business(business_id, {"subscription_status": fallback_status},
                          match=_NOT_CANCELED)
    logger.info(f"invoice event: business {business_id} → {fallback_status} (unless canceled)")


async def _handle_invoice_payment_failed(inv: Dict[str, Any], business_id: Optional[str]) -> None:
    """A failed payment: apply the subscription's current state (usually
    past_due; canceled when this was the last retry)."""
    await _apply_invoice_outcome(inv, business_id, "past_due")


# ─── Kevin hears about a new customer (2026-11-16) ────────────────────
# Kevin, the day the first church paid: "build notification through
# mission control that will let me know when someone new subscribes and
# payment went through." One alert per new subscription, from invoice.paid:
#   - its first money, paid straight away or when its free days end;
#   - or, when it starts with nothing charged, that it started and when
#     the first charge comes.
# Renewals, upgrades and extra logins never alert. The alert rides the
# owner alert inbox (dev_alerts, source "customers"): a push to Kevin's
# phone that opens Subscriptions, his quiet hours, the inbox in Mission
# Control, and Today shows it for three days (platform_today). Kevin turns
# it off in the Dev Desk's alert settings ("New customers"). Best effort:
# nothing here ever changes what the webhook does or answers.

_owner_tasks: set = set()


async def _event_recorded(event_id: Optional[str]) -> bool:
    """Whether this Stripe event was handled before (a redelivery). An
    unreadable table counts as not handled: the alert's own 30-minute
    dedupe still holds."""
    if not event_id:
        return False
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
            r = await c.get(f"{SUPABASE_URL}/rest/v1/stripe_webhook_events",
                            headers=_service_headers(),
                            params={"id": f"eq.{event_id}", "select": "id", "limit": "1"})
        return r.status_code < 400 and bool(r.json())
    except Exception:
        return False


async def _paid_before(sub_id: str, invoice_id: Optional[str]) -> Optional[bool]:
    """Whether the subscription had money paid on an earlier invoice. None
    when Stripe can't be read: say nothing rather than call a renewal new."""
    try:
        got = await _stripe_get("/invoices", [("subscription", sub_id), ("status", "paid"),
                                              ("limit", "100")])
    except Exception as e:
        logger.warning(f"new customer check: invoices for {sub_id} unreadable: {e}")
        return None
    return any(i.get("id") != invoice_id and int(i.get("amount_paid") or 0) > 0
               for i in (got.get("data") or []))


def _dollars(cents: int) -> str:
    return f"${cents // 100:,}" if cents % 100 == 0 else f"${cents / 100:,.2f}"


def _term_words(term: tuple) -> str:
    interval, count = term
    if interval == "year":
        return "yearly"
    if interval == "month" and count == 3:
        return "every 3 months"
    if interval == "month":
        return "monthly"
    return ""


def _plan_item(sub: Dict[str, Any]) -> tuple:
    """(plan key, price) of the subscription's plan, not its extra logins."""
    import feature_gates
    plans = feature_gates.price_to_plan()
    items = ((sub.get("items") or {}).get("data")) or []
    for it in items:
        price = it.get("price") or {}
        if plans.get(price.get("id") or ""):
            return plans[price["id"]], price
    return None, (items[0].get("price") if items else None)


def new_customer_words(kind: str, *, name: str, church: bool, plan_label: str,
                       term: str, cents: int, first_charge: Optional[str]) -> tuple:
    """The alert's (title, body), in Kevin's words. kind: "paid" (a new
    subscription paid straight away), "first" (its first payment after free
    days), "started" (nothing charged yet)."""
    who = "church" if church else "customer"
    name = (name or f"A new {who}")[:48]
    plan = ", ".join(x for x in (f"{plan_label} plan" if plan_label else "", term) if x)
    lead = f"{plan}. " if plan else ""
    if kind == "paid":
        return (f"New {who}: {name} paid {_dollars(cents)}",
                f"{lead}They subscribed and the first payment went through.")
    if kind == "first":
        return (f"{name}'s first payment went through: {_dollars(cents)}",
                f"{lead}Their free days are over and they are now paying.")
    when = (f"The first charge is due {first_charge}." if first_charge
            else "Nothing was charged (a full discount).")
    return (f"New {who}: {name} subscribed", f"{lead}Nothing charged yet. {when}")


async def tell_owner_new_customer(inv: Dict[str, Any], business_id: Optional[str]) -> Optional[str]:
    """Raise the new-customer alert for this paid invoice, if it is one.
    Returns how it was delivered, or None when it isn't a new customer."""
    sub_id = _invoice_subscription_id(inv)
    if not sub_id:
        return None
    cents = int(inv.get("amount_paid") or 0)
    reason = inv.get("billing_reason") or ""
    if cents > 0:
        if reason == "subscription_create":
            kind = "paid"
        else:
            earlier = await _paid_before(sub_id, inv.get("id"))
            if earlier is not False:
                return None
            kind = "first"
    elif reason == "subscription_create":
        kind = "started"
    else:
        return None

    import billing_limits
    import dev_alerts
    import feature_gates
    biz: Dict[str, Any] = {}
    if business_id:
        try:
            biz = await _load_business(business_id)
        except Exception:
            biz = {}
    sub = await _current_subscription(sub_id) or {}
    plan, price = _plan_item(sub)
    plan = plan or feature_gates.plan_of(biz) or ""
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        config = await dev_alerts.settings(c)
        first_charge = None
        if kind == "started" and sub.get("trial_end"):
            from zoneinfo import ZoneInfo
            from datetime import datetime as _dt
            day = _dt.fromtimestamp(int(sub["trial_end"]), ZoneInfo(config.tz))
            first_charge = f"{day:%a %b} {day.day}"
        title, body = new_customer_words(
            kind, name=str(biz.get("name") or inv.get("customer_name") or ""),
            church=plan in feature_gates.CHURCH_PLANS,
            plan_label=billing_limits.PLAN_DISPLAY.get(plan, ""),
            term=_term_words(_term_of(price)), cents=cents, first_charge=first_charge)
        return await dev_alerts.raise_alert(
            c, source="customers", kind=kind, key=f"invoice:{inv.get('id') or sub_id}",
            level="info", title=title, body=body, nav="studio:platform-subscriptions")


async def _tell_owner_safely(inv: Dict[str, Any], business_id: Optional[str]) -> None:
    try:
        await tell_owner_new_customer(inv, business_id)
    except Exception as e:
        logger.warning(f"new customer alert failed for {inv.get('id')}: {e}")
        print(f"[billing] new customer alert failed for {inv.get('id')}: {e}", flush=True)


def _schedule_owner_alert(inv: Dict[str, Any], business_id: Optional[str]) -> None:
    """In the background: Stripe's webhook answer never waits on a push."""
    import asyncio
    task = asyncio.create_task(_tell_owner_safely(inv, business_id))
    _owner_tasks.add(task)
    task.add_done_callback(_owner_tasks.discard)


# ─── Phase E v1.1 — numeric-limit surfaces (gate-ready, dormant) ─────

@router.get("/chief-usage")
async def chief_usage_endpoint(biz: str,
                               user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Arc 19 — WEIGHTED usage summary (allotment, overage estimate,
    2x-cap state, grandfather). BillingPanel + Chief drawer read this."""
    biz_row = await _load_business(biz)
    _require_owner_of(user, biz_row)
    import usage_metering
    return usage_metering.usage_summary(biz, biz_row)


@router.get("/can-create-business")
def can_create_business_endpoint(user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Business-cap check for onboarding another business. Advisory until
    creation moves behind the backend (creation is a direct PostgREST
    insert today — surfaced in the E v1.1 ship report)."""
    import billing_limits
    return billing_limits.can_create_business(str(user.id))


@router.get("/seats")
async def seats_endpoint(biz: str,
                         user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    biz_row = await _load_business(biz)
    _require_owner_of(user, biz_row)
    import billing_limits
    return billing_limits.can_add_seat(biz, biz_row)


# ─── One-click catalog bootstrap (owner-only, 2026-07-21) ─────────────
# Creates the locked pricing catalog IN STRIPE using the server's own
# key — no dashboard clicking. Idempotent: every price carries a
# lookup_key, so re-runs find and reuse instead of duplicating. Env
# stays the source of truth for resolution — the response hands back
# the exact block to paste into Railway.

BOOTSTRAP_CATALOG = [
    # (env_key, lookup_key, product_name, unit_amount_cents, interval)
    # Amounts follow the 2026-09-04 ladder ($79 / $149 / $299, Founder
    # $99); annual = two months free. A lookup key that still points at
    # a price with a DIFFERENT amount is left out of the env block (see
    # bootstrap_prices) — it must never hand back a stale price to paste.
    ("STRIPE_PRICE_ID_STARTER",             "solutionist_starter_monthly",      "Solutionist Starter",       7900,   "month"),
    ("STRIPE_PRICE_ID_STARTER_ANNUAL",      "solutionist_starter_annual",       "Solutionist Starter",       79000,  "year"),
    ("STRIPE_PRICE_ID_PROFESSIONAL",        "solutionist_professional_monthly", "Solutionist Professional",  14900,  "month"),
    ("STRIPE_PRICE_ID_PROFESSIONAL_ANNUAL", "solutionist_professional_annual",  "Solutionist Professional",  149000, "year"),
    # Display name "The Solutionist" (Kevin's 2026-08-19 rename ruling:
    # the top tier is the brand's namesake) — plan key + lookup_key stay
    # `practice`; only what the checkout page shows changed.
    ("STRIPE_PRICE_ID_PRACTICE",            "solutionist_practice_monthly",     "The Solutionist",           29900,  "month"),
    ("STRIPE_PRICE_ID_PRACTICE_ANNUAL",     "solutionist_practice_annual",      "The Solutionist",           299000, "year"),
    ("STRIPE_PRICE_ID_FOUNDER",             "solutionist_founder_monthly",      "Solutionist Professional — Founding Member", 9900,  "month"),
    ("STRIPE_PRICE_ID_FOUNDER_ANNUAL",      "solutionist_founder_annual",       "Solutionist Professional — Founding Member", 99000, "year"),
    # Barber and salon plans (2026-10-04). Creating the prices sells
    # nothing: checkout still refuses each plan until PLAN_<KEY>_OFFERED.
    ("STRIPE_PRICE_ID_SOLO",                "solutionist_solo_monthly",         "Solutionist Solo",          4900,   "month"),
    ("STRIPE_PRICE_ID_SOLO_ANNUAL",         "solutionist_solo_annual",          "Solutionist Solo",          49000,  "year"),
    ("STRIPE_PRICE_ID_BOOKED",              "solutionist_booked_monthly",       "Solutionist Booked",        7900,   "month"),
    ("STRIPE_PRICE_ID_BOOKED_ANNUAL",       "solutionist_booked_annual",        "Solutionist Booked",        79000,  "year"),
    ("STRIPE_PRICE_ID_BOSS",                "solutionist_boss_monthly",         "Solutionist Boss",          9900,   "month"),
    ("STRIPE_PRICE_ID_BOSS_ANNUAL",         "solutionist_boss_annual",          "Solutionist Boss",          99000,  "year"),
    # ChurchSavvy on its own (2026-10-24, Kevin: "the pricing is good").
    # Monthly only. Creating them sells nothing: checkout refuses these
    # plans until CHURCHSAVVY_BILLING opens them (churchsavvy_billing).
    ("STRIPE_PRICE_ID_CS_SCREENS",          "churchsavvy_screens_monthly",      "ChurchSavvy",               2000,   "month"),
    ("STRIPE_PRICE_ID_CS_PLANNING",         "churchsavvy_planning_monthly",     "ChurchSavvy Planning",      1500,   "month"),
    ("STRIPE_PRICE_ID_CS_BOTH",             "churchsavvy_both_monthly",         "ChurchSavvy and Planning",  2900,   "month"),
    # Churches by size. The regular prices since 2026-11-14 (Kevin: "go with
    # board C, Jan 31, build it"), on new lookup keys: the 2026-11-03 keys
    # still name the old amounts, which are the founding prices now, so their
    # ids belong in the _FOUNDING vars (church_founding, docs/FOUNDING_CHURCHES.md).
    # Creating them sells nothing: checkout refuses them until
    # PLAN_CHURCH_OFFERED=1, and only to churches.
    # Small rose again on 2026-11-27 (Kevin): regular $129, founding $99, on
    # their own keys (_2026_11b). The keys they replace still name $99 / $79,
    # and the one church on the $79 price keeps it through STRIPE_PRICE_IDS_KEPT,
    # so those keys are out of the catalog: a run must never hand them back.
    ("STRIPE_PRICE_ID_CHURCH_SMALL",              "solutionist_church_small_monthly_2026_11b",      "Solutionist Small Church",       12900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_SMALL_ANNUAL",       "solutionist_church_small_annual_2026_11b",       "Solutionist Small Church",       129000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING",            "solutionist_church_growing_monthly_2026_11",     "Solutionist Growing Church",     24900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING_ANNUAL",     "solutionist_church_growing_annual_2026_11",      "Solutionist Growing Church",     249000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED",        "solutionist_church_established_monthly_2026_11", "Solutionist Established Church", 49900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED_ANNUAL", "solutionist_church_established_annual_2026_11",  "Solutionist Established Church", 499000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE",              "solutionist_church_large_monthly_2026_11",       "Solutionist Large Church",       89900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE_ANNUAL",       "solutionist_church_large_annual_2026_11",        "Solutionist Large Church",       899000, "year"),
    # The founding prices: the 2026-11-03 prices, reused by their keys (a
    # re-run hands back the same ids, never new ones). Small's are its own
    # since 2026-11-27: $99 a month.
    ("STRIPE_PRICE_ID_CHURCH_SMALL_FOUNDING",              "solutionist_church_small_monthly_founding_2026_11b", "Solutionist Small Church", 9900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_SMALL_ANNUAL_FOUNDING",       "solutionist_church_small_annual_founding_2026_11b",  "Solutionist Small Church", 99000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING_FOUNDING",            "solutionist_church_growing_monthly",     "Solutionist Growing Church",     19900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING_ANNUAL_FOUNDING",     "solutionist_church_growing_annual",      "Solutionist Growing Church",     199000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED_FOUNDING",        "solutionist_church_established_monthly", "Solutionist Established Church", 39900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED_ANNUAL_FOUNDING", "solutionist_church_established_annual",  "Solutionist Established Church", 399000, "year"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE_FOUNDING",              "solutionist_church_large_monthly",       "Solutionist Large Church",       69900,  "month"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE_ANNUAL_FOUNDING",       "solutionist_church_large_annual",        "Solutionist Large Church",       699000, "year"),
    # One more office login on a church plan, $15 a month each (church_billing).
    ("STRIPE_PRICE_ID_EXTRA_LOGIN",               "solutionist_extra_login_monthly",        "Solutionist extra office login", 1500,   "month"),
    # The same login on a church plan paid by the year: ten months' worth, as
    # the plans are. Stripe holds one subscription to one billing term, so a
    # yearly church can't carry the monthly login price (2026-11-16).
    ("STRIPE_PRICE_ID_EXTRA_LOGIN_ANNUAL",        "solutionist_extra_login_annual",         "Solutionist extra office login", 15000,  "year"),
    # Every three months (Kevin, 2026-11-16: "it would function like monthly
    # payment just every three months"; no discount, "the price is already
    # low for founding"). Three months' price, on the plans sold today: the
    # public three and the churches, regular and founding. "quarter" here is
    # Stripe's interval=month, interval_count=3 (_recurring). Creating them
    # sells nothing: the Billing page offers the term only for a plan whose
    # _QUARTERLY price id is set.
    ("STRIPE_PRICE_ID_STARTER_QUARTERLY",                     "solutionist_starter_quarterly",                     "Solutionist Starter",            23700,  "quarter"),
    ("STRIPE_PRICE_ID_PROFESSIONAL_QUARTERLY",                "solutionist_professional_quarterly",                "Solutionist Professional",       44700,  "quarter"),
    ("STRIPE_PRICE_ID_PRACTICE_QUARTERLY",                    "solutionist_practice_quarterly",                    "The Solutionist",                89700,  "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_SMALL_QUARTERLY",                "solutionist_church_small_quarterly_2026_11b",       "Solutionist Small Church",       38700,  "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING_QUARTERLY",              "solutionist_church_growing_quarterly_2026_11",      "Solutionist Growing Church",     74700,  "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED_QUARTERLY",          "solutionist_church_established_quarterly_2026_11",  "Solutionist Established Church", 149700, "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE_QUARTERLY",                "solutionist_church_large_quarterly_2026_11",        "Solutionist Large Church",       269700, "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_SMALL_QUARTERLY_FOUNDING",       "solutionist_church_small_quarterly_founding_2026_11b", "Solutionist Small Church",    29700,  "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_GROWING_QUARTERLY_FOUNDING",     "solutionist_church_growing_quarterly_founding",     "Solutionist Growing Church",     59700,  "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_ESTABLISHED_QUARTERLY_FOUNDING", "solutionist_church_established_quarterly_founding", "Solutionist Established Church", 119700, "quarter"),
    ("STRIPE_PRICE_ID_CHURCH_LARGE_QUARTERLY_FOUNDING",       "solutionist_church_large_quarterly_founding",       "Solutionist Large Church",       209700, "quarter"),
    ("STRIPE_PRICE_ID_EXTRA_LOGIN_QUARTERLY",                 "solutionist_extra_login_quarterly",                 "Solutionist extra office login", 4500,   "quarter"),
    # 100 GB more storage on a church plan, $5 a month a block (Kevin,
    # 2026-11-17: "build"; church_billing, church_storage). Quantity = blocks.
    # Priced per term like the login: one subscription, one billing term.
    # Creating them sells nothing: the storage page offers it only once
    # STRIPE_PRICE_ID_EXTRA_STORAGE is set and CHURCH_STORAGE is on.
    ("STRIPE_PRICE_ID_EXTRA_STORAGE",             "solutionist_extra_storage_monthly",      "Solutionist extra storage, 100 GB", 500,  "month"),
    ("STRIPE_PRICE_ID_EXTRA_STORAGE_ANNUAL",      "solutionist_extra_storage_annual",       "Solutionist extra storage, 100 GB", 5000, "year"),
    ("STRIPE_PRICE_ID_EXTRA_STORAGE_QUARTERLY",   "solutionist_extra_storage_quarterly",    "Solutionist extra storage, 100 GB", 1500, "quarter"),
]


def _recurring(interval: str) -> Dict[str, Any]:
    """The catalog's interval as Stripe's `recurring`: "quarter" is every
    three months, which Stripe writes as interval=month, interval_count=3."""
    if interval == "quarter":
        return {"interval": "month", "interval_count": 3}
    return {"interval": interval}


async def _stripe_get(path: str, params: list) -> Dict[str, Any]:
    """GET from Stripe with repeated-key params (lookup_keys[] etc.)."""
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as c:
        r = await c.get(f"{STRIPE_API_BASE}{path}",
                        auth=(_stripe_key(), ""), params=params,
                        headers=_stripe_headers())
    if r.status_code >= 400:
        logger.error(f"Stripe GET {path} {r.status_code}: {r.text[:300]}")
        raise HTTPException(status_code=r.status_code,
                            detail=f"Stripe error: {r.text[:200]}")
    return r.json()


@router.post("/bootstrap-prices")
async def bootstrap_prices(_owner=Depends(require_owner)):
    """Create the locked pricing catalog (4 products, 8 recurring
    prices, the MINISTRY20 promo) in Stripe. Owner-only; safe to
    re-run — existing lookup_keys are reused, never duplicated."""
    if not os.environ.get("STRIPE_SECRET_KEY", "").strip():
        raise HTTPException(409, "STRIPE_SECRET_KEY is not set on the server.")

    # 1. What already exists, by lookup key.
    # Stripe takes at most 10 lookup keys per list call; the catalog has
    # grown past 25, so ask ten at a time.
    existing: Dict[str, Dict[str, Any]] = {}
    keys = [lk for (_e, lk, _n, _a, _i) in BOOTSTRAP_CATALOG]
    for i in range(0, len(keys), 10):
        params = [("lookup_keys[]", lk) for lk in keys[i:i + 10]]
        params.append(("limit", "100"))
        for price in (await _stripe_get("/prices", params)).get("data", []):
            if price.get("lookup_key"):
                existing[price["lookup_key"]] = price

    # 2. Existing products by exact name, so a partial earlier run (or a
    #    hand-made product) is reused rather than duplicated.
    products_by_name: Dict[str, str] = {}
    products_name_by_id: Dict[str, str] = {}
    prods = await _stripe_get("/products", [("active", "true"), ("limit", "100")])
    for prod in prods.get("data", []):
        products_by_name.setdefault(prod.get("name") or "", prod["id"])
        products_name_by_id[prod["id"]] = prod.get("name") or ""

    env: Dict[str, str] = {}
    created: list = []
    reused: list = []
    renamed: list = []
    mismatched: list = []
    for env_key, lookup_key, product_name, amount, interval in BOOTSTRAP_CATALOG:
        price = existing.get(lookup_key)
        if price and (price.get("unit_amount") != amount
                      or _term_of(price) != _term_of({"recurring": _recurring(interval)})):
            # The key still names an OLD price (the ladder moved after it
            # was created). Pasting it would put every new checkout back
            # on that price, so it stays out of the block; the live env
            # value is left as it is. Nothing is created over it either.
            mismatched.append({"lookup_key": lookup_key,
                               "found_cents": price.get("unit_amount"),
                               "catalog_cents": amount})
            continue
        if price:
            env[env_key] = price["id"]
            reused.append(lookup_key)
            # A catalog rename must reach the LIVE product on re-run —
            # the checkout page shows this name. Price ids never change,
            # so reused prices would otherwise pin the old name forever.
            prod_id = str(price.get("product") or "")
            if prod_id and products_name_by_id.get(prod_id, product_name) != product_name:
                await _stripe_post(f"/products/{prod_id}", {"name": product_name})
                products_name_by_id[prod_id] = product_name
                renamed.append(product_name)
            continue
        product_id = products_by_name.get(product_name)
        if not product_id:
            prod = await _stripe_post("/products", {"name": product_name})
            product_id = prod["id"]
            products_by_name[product_name] = product_id
        price = await _stripe_post("/prices", {
            "product": product_id,
            "currency": "usd",
            "unit_amount": amount,
            "recurring": _recurring(interval),
            "lookup_key": lookup_key,
            "nickname": lookup_key,
        })
        env[env_key] = price["id"]
        created.append(lookup_key)

    # 3. MINISTRY20 — 20% off forever for churches/nonprofits. NON-FATAL:
    #    the catalog + env block must come back even if the promo step
    #    trips (2026-07-21: newer Stripe API versions renamed the
    #    promotion_codes `coupon` param to `promotion` — try modern
    #    shape first, fall back to legacy).
    promo_state = "reused"
    try:
        promos = await _stripe_get("/promotion_codes", [("code", "MINISTRY20"), ("limit", "1")])
        if not promos.get("data"):
            # Reuse an existing matching coupon (e.g. from a prior run
            # that failed at the promo-code step) before creating one.
            coupon_id = None
            for cp in (await _stripe_get("/coupons", [("limit", "100")])).get("data", []):
                if cp.get("name") == "Ministry & Nonprofit" and cp.get("percent_off") == 20:
                    coupon_id = cp["id"]
                    break
            if not coupon_id:
                coupon = await _stripe_post("/coupons", {
                    "percent_off": 20, "duration": "forever",
                    "name": "Ministry & Nonprofit",
                })
                coupon_id = coupon["id"]
            try:
                await _stripe_post("/promotion_codes", {
                    "code": "MINISTRY20",
                    "promotion": {"type": "coupon", "coupon": coupon_id},
                })
            except HTTPException:
                await _stripe_post("/promotion_codes", {
                    "code": "MINISTRY20", "coupon": coupon_id,
                })
            promo_state = "created"
    except HTTPException as e:
        promo_state = f"failed: {str(e.detail)[:140]}"

    env["STRIPE_PRICE_ID_DEFAULT"] = env.get("STRIPE_PRICE_ID_PROFESSIONAL", "")
    env["FOUNDER_SEAT_LIMIT"] = (os.environ.get("FOUNDER_SEAT_LIMIT") or "50").strip()
    railway_block = "\n".join(f"{k}={v}" for k, v in env.items() if v)
    # Which of these differ from the running env (i.e. still need Railway)?
    env_pending = [k for k, v in env.items()
                   if v and (os.environ.get(k) or "").strip() != v]
    return {"ok": True, "env": env, "railway_block": railway_block,
            "created": created, "reused": reused, "renamed": renamed,
            "mismatched": mismatched,
            "ministry_promo": promo_state, "env_pending": env_pending}


@router.post("/webhook")
async def stripe_webhook(request: Request, stripe_signature: Optional[str] = Header(None, alias="Stripe-Signature")):
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
    if not secret:
        raise HTTPException(500, "Stripe webhook not configured (STRIPE_WEBHOOK_SECRET missing)")

    payload = await request.body()
    _verify_stripe_signature(payload, stripe_signature or "", secret)

    try:
        event = json.loads(payload)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON payload")

    event_type = event.get("type") or ""
    obj = (event.get("data") or {}).get("object") or {}
    business_id = await _resolve_business_id_async(event)
    error_msg: Optional[str] = None

    try:
        if event_type in ("customer.subscription.created",
                          "customer.subscription.updated",
                          "customer.subscription.deleted"):
            # The subscription as it is now, not as this (possibly late)
            # event saw it. Falls back to the payload when unreadable.
            current = await _current_subscription(obj.get("id"))
            if current:
                await _apply_subscription_state("customer.subscription.updated",
                                                current, business_id)
            else:
                await _apply_subscription_state(event_type, obj, business_id)
            if business_id:
                import event_spine
                event_spine.emit("subscription_updated", business_id,
                                 {"stripe_event": event_type,
                                  "status": obj.get("status")},
                                 source="stripe_webhook")
            # A plan that just turned past due: its owner hears, once per
            # invoice (card_failed.py), whichever event comes first.
            state = (current or obj).get("status")
            fresh = not await _event_recorded(event.get("id"))
            if state in ("past_due", "unpaid") and fresh:
                import card_failed
                card_failed.schedule(card_failed.on_past_due_subscription, current or obj, business_id)
            # A cancel made in the billing portal, its reason, a cancel taken
            # back, or the plan ending: recorded, and Kevin told with the
            # reason (plan_cancel.py). A redelivered event is skipped.
            if fresh and event_type != "customer.subscription.created":
                import plan_cancel
                plan_cancel.schedule(event, current or obj, business_id)
        elif event_type == "invoice.payment_failed":
            await _handle_invoice_payment_failed(obj, business_id)
            # The church is emailed and Kevin alerted (card_failed.py),
            # once per invoice; a redelivered event is skipped.
            if not await _event_recorded(event.get("id")):
                import card_failed
                card_failed.schedule(card_failed.on_failed_invoice, obj, business_id)
            if business_id:
                import event_spine
                event_spine.emit("subscription_updated", business_id,
                                 {"stripe_event": event_type,
                                  "status": "past_due"},
                                 source="stripe_webhook")
        elif event_type in ("invoice.payment_succeeded", "invoice.paid"):
            # Recovery: a successful payment clears past_due, through the
            # subscription's current state, never re-activating a
            # cancelled one.
            await _apply_invoice_outcome(obj, business_id, "active")
            # A new customer tells Kevin (once: a redelivered event is skipped).
            if not await _event_recorded(event.get("id")):
                _schedule_owner_alert(obj, business_id)
        elif event_type == "checkout.session.completed":
            meta = obj.get("metadata") or {}
            if meta.get("kind") == "credit_pack":
                # Prepaid credit pack (Pricing v2): grant the units.
                # Guard on paid status — async payment methods complete
                # the session before money moves.
                if obj.get("payment_status") == "paid" and business_id:
                    import credit_ledger
                    ok = credit_ledger.grant_pack(
                        business_id, meta.get("credit_pack") or "",
                        obj.get("payment_intent") or obj.get("id") or "")
                    if not ok:
                        error_msg = f"credit grant failed for session {obj.get('id')}"
                    else:
                        import event_spine
                        event_spine.emit("credits_granted", business_id,
                                         {"credit_pack": meta.get("credit_pack") or ""},
                                         source="stripe_webhook")
                elif not business_id:
                    error_msg = "credit_pack session missing business_id"
            elif meta.get("kind") == "church_move":
                # A church paid for its move (church_billing): its record and
                # the Mission Control ticket, once per session.
                if business_id:
                    import church_billing
                    error_msg = await church_billing.record_paid_move(business_id, obj)
                else:
                    error_msg = "church_move session missing business_id"
            # Subscription checkouts: the subsequent
            # customer.subscription.created carries the real state —
            # this event stays audit-only for those, EXCEPT the Meta
            # Conversions signal: this is the one event carrying the
            # customer's email AND what the checkout charged, which is
            # exactly what ad optimization needs (growth arc Rung 2).
            elif obj.get("mode") == "subscription":
                try:
                    import asyncio
                    import meta_capi
                    if meta_capi.configured():
                        _cap_email = (obj.get("customer_details") or {}).get("email")
                        if _cap_email:
                            asyncio.create_task(meta_capi.send_event(
                                "Subscribe", email=_cap_email,
                                event_id=obj.get("id"),
                                value_cents=obj.get("amount_total") or 0,
                                currency=obj.get("currency") or "usd"))
                except Exception as _cap_e:
                    logger.warning(f"capi subscribe schedule failed: {_cap_e}")
        elif event_type == "checkout.session.async_payment_succeeded":
            # Delayed payment methods (bank debits) land here instead.
            meta = obj.get("metadata") or {}
            if meta.get("kind") == "credit_pack" and business_id:
                import credit_ledger
                ok = credit_ledger.grant_pack(
                    business_id, meta.get("credit_pack") or "",
                    obj.get("payment_intent") or obj.get("id") or "")
                if not ok:
                    error_msg = f"credit grant failed for session {obj.get('id')}"
                else:
                    import event_spine
                    event_spine.emit("credits_granted", business_id,
                                     {"credit_pack": meta.get("credit_pack") or ""},
                                     source="stripe_webhook")
            elif meta.get("kind") == "church_move" and business_id:
                import church_billing
                error_msg = await church_billing.record_paid_move(business_id, obj)
        else:
            logger.info(f"Ignoring unhandled event type: {event_type}")
    except HTTPException as e:
        error_msg = f"{e.status_code}: {e.detail}"
    except Exception as e:
        error_msg = str(e)
        logger.exception(f"Error handling {event_type}")

    await _record_webhook(event, business_id, error=error_msg)

    # Always 200 unless signature failed (raised earlier). Returning
    # non-200 makes Stripe retry, which would re-trigger an error path.
    if error_msg:
        # 200 + body so Stripe stops retrying, but the row in
        # stripe_webhook_events is left with processed_at NULL + error
        # populated for triage.
        return {"received": True, "error": error_msg}
    return {"received": True}
