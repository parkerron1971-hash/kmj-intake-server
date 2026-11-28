"""
contractors_router.py — Phase F.1 v1 — Stripe outbound contractor payments.

Contractors are standalone (ruled — not contacts). Each contractor gets a
Stripe EXPRESS account (Stripe owns identity + W-9 + 1099-NEC delivery via
Tax Reporting). v1 funding model: transfers are sent from the PLATFORM
Stripe balance to the contractor's Express account — correct for current
production (LLC-consolidation ruling: the platform account is the money
home). The multi-practitioner funding model (destination charges / account
debits) is a surfaced fork for a future ruling.

LOCKED to an explicit list of businesses (M-6, Kevin 2026-11-27; first
locked 2026-10-31 to "the platform owner's businesses", which turned out to
mean every business that owner runs, his church included). Because the money
comes out of the platform's balance, a church paying its sound tech $300
here would pay with Solutionist's money, and Solutionist would be the payer
on the 1099. Only a business named in CONTRACTOR_PAYOUT_BUSINESS_IDS, and
never a church or nonprofit, may open a payout account or send a payment
(`_platform_money`); everyone else keeps the contractor records and the 1099
summary, and pays from their own bank. GET /contractors says which rails
this business may use (`payouts`), so the app offers no button that would
only be refused. The check runs twice: in each route, before anything is
recorded, and again in `_stripe_post` just before Stripe is called. A read
that fails is a no.

Every paid transfer auto-creates a PAID AP bill (is_1099_eligible=true,
contractor linked, paid_via='stripe_transfer'), so the GL books
Dr Expense / Cr AP + Dr AP / Cr Cash through the existing bills→GL pipeline
(the bills INSERT enqueue-trigger picks it up live), and the 1099 Summary
aggregates from bills as the single source of truth.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import sb_clients
from auth_supabase import AuthedUser, require_user
import billing_limits

logger = logging.getLogger("contractors_router")

router = APIRouter(prefix="/contractors", tags=["contractors"])

STRIPE_API_BASE = "https://api.stripe.com/v1"
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=10.0)
from app_base import app_base_url
_APP_BASE = app_base_url()

_BUCKETS = ("tax", "owner_pay", "operating", "savings", "other")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _secret_key() -> str:
    key = (os.environ.get("STRIPE_SECRET_KEY") or "").strip()
    if not key:
        raise HTTPException(503, "Stripe is not configured (STRIPE_SECRET_KEY missing).")
    return key


def _access(biz: str, user: AuthedUser, min_role: str = "viewer") -> Dict[str, Any]:
    """Seat-access arc (7/31): contractor lists are readable by any seat;
    create/onboard/refresh escalate to manager; PAY is admin (it moves
    real money via Stripe transfer)."""
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{biz}&select=id,name,type,owner_id&limit=1") or []
    if not rows:
        raise HTTPException(404, "business not found")
    row = rows[0]
    # A church's or nonprofit's payroll, contractors and period closes are its
    # books: the money wall is asked first, as the ledger asks it (gl_router).
    # Any other business isn't asked here. Contractors carry what was paid and
    # a taxpayer number's last four, so a login let in only by its giving tick
    # must hold Work to READ them as well as to change them (Kevin,
    # 2026-11-19; church_money_gate.require_pay_records).
    import church_money_gate
    passed = church_money_gate.require_pay_records(biz, user, row)
    if str(row.get("owner_id")) == str(user.id):
        return row
    # The church's accountant reads contractors (M-6, 2026-11-27), as payroll:
    # the wall lets them in, the seat ladder refused them for want of a seat.
    # Reads only; every write asks manager or admin and still meets the ladder.
    if min_role == "viewer" and passed.by == church_money_gate.ACCOUNTANT:
        return row
    from business_users_router import require_role
    require_role(biz, str(user.id), min_role)
    return row


def _owner(biz: str, user: AuthedUser) -> Dict[str, Any]:
    return _access(biz, user, "viewer")


def _owner_for_contractor(contractor_id: str, user: AuthedUser,
                          min_role: str = "viewer") -> Dict[str, Any]:
    rows = sb_clients.sb_get_as_service(
        f"/contractors?id=eq.{contractor_id}&select=*&limit=1") or []
    if not rows:
        raise HTTPException(404, "contractor not found")
    _access(str(rows[0]["business_id"]), user, min_role)
    return rows[0]


PLATFORM_MONEY_ONLY = ("Paying contractors through Solutionist isn't available for your business yet. "
                       "Pay them from your own bank and record it as a bill; the 1099 summary still counts it.")
PLATFORM_MONEY_UNREAD = ("Solutionist couldn't confirm this business just now, so no payout was started. "
                         "Nothing was sent. Try again shortly.")

# The businesses whose contractors may be paid from the PLATFORM's Stripe
# balance: an explicit list of businesses.id values, comma or space
# separated. Unset or empty: nobody.
PAYOUT_IDS_ENV = "CONTRACTOR_PAYOUT_BUSINESS_IDS"


def _canon(business_id: Any) -> str:
    s = str(business_id or "").strip().lower()
    try:
        from uuid import UUID
        return str(UUID(s))
    except ValueError:
        return s


def payout_business_ids() -> set:
    raw = os.environ.get(PAYOUT_IDS_ENV) or ""
    return {_canon(p) for p in raw.replace(",", " ").split() if p.strip()}


def _payout_verdict(biz: Any) -> Optional[str]:
    """None when this business may spend the platform balance on a payout,
    else the refusal's words. Both must hold:
      1. it is named in CONTRACTOR_PAYOUT_BUSINESS_IDS;
      2. it is not a church or nonprofit, ever, even if named (a church's
         money is its own; paying its contractor from Solutionist's balance
         makes Solutionist the payer).
    A read of the business that fails is a no (PLATFORM_MONEY_UNREAD)."""
    bid = _canon(biz)
    if not bid or bid not in payout_business_ids():
        return PLATFORM_MONEY_ONLY
    try:
        rows = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{bid}&select=id,type&limit=1")
    except Exception:
        logger.warning("[f1] payout check: business %s unreadable", bid[:8], exc_info=True)
        return PLATFORM_MONEY_UNREAD
    if not isinstance(rows, list) or not rows:
        return PLATFORM_MONEY_UNREAD
    import vertical_family
    import vertical_registry
    kind = rows[0].get("type")
    # "Never a church" means what it means everywhere else: vertical_family's
    # nonprofit list, and anything the registry resolves to a ministry or a
    # nonprofit (the alias `pastor` is a church but isn't on that list).
    if vertical_family.is_nonprofit_like(kind) or vertical_registry.resolve(kind or "") in ("ministry", "nonprofit"):
        return PLATFORM_MONEY_ONLY
    return None


def payouts_open(biz: Any) -> bool:
    """Whether this business's Contractors page may offer Stripe payouts."""
    return _payout_verdict(biz) is None


def _platform_money(biz: Any) -> None:
    """Payouts spend the platform's own Stripe balance: refuse unless
    _payout_verdict says yes (403), or 503 when the business couldn't be read."""
    why = _payout_verdict(biz)
    if why == PLATFORM_MONEY_UNREAD:
        raise HTTPException(503, why)
    if why:
        raise HTTPException(403, why)


async def _stripe_post(path: str, data: Dict[str, Any]) -> Dict[str, Any]:
    if path in ('/transfers', '/accounts'):
        _platform_money(data.get('metadata[business_id]'))
    if path == '/transfers':
        from financial_policy import require_operational_write
        require_operational_write(data.get('metadata[business_id]'))
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        r = await client.post(f"{STRIPE_API_BASE}{path}", auth=(_secret_key(), ""), data=data)
    body = r.json() if r.content else {}
    if r.status_code >= 400:
        msg = ((body.get("error") or {}).get("message")) or f"stripe {path} failed ({r.status_code})"
        logger.warning(f"[f1] stripe POST {path} -> {r.status_code}: {msg}")
        raise HTTPException(502, msg)
    return body


async def _stripe_get(path: str) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        r = await client.get(f"{STRIPE_API_BASE}{path}", auth=(_secret_key(), ""))
    body = r.json() if r.content else {}
    if r.status_code >= 400:
        msg = ((body.get("error") or {}).get("message")) or f"stripe {path} failed ({r.status_code})"
        raise HTTPException(502, msg)
    return body


# ─── CRUD + onboarding ───────────────────────────────────────────────

@router.get("")
def list_contractors(biz: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    _owner(biz, user)
    rows = sb_clients.sb_get_as_service(
        f"/contractors?business_id=eq.{biz}&order=created_at.desc&select=*&limit=500") or []
    # How this business may send money to a contractor THROUGH Solutionist.
    # The app shows a rail's buttons only when it is true here; otherwise the
    # page is records, paid from the business's own bank. Another rail (a
    # Moov payout from the business's own account, M-6 step 3) adds its key.
    return {"ok": True, "contractors": rows, "payouts": {"stripe": payouts_open(biz)}}


class ContractorBody(BaseModel):
    business_id: str
    name: str
    email: Optional[str] = None
    default_category: str = "operating"
    is_1099_eligible: bool = True
    notes: Optional[str] = None


@router.post("")
def create_contractor(body: ContractorBody,
                      user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    _access(body.business_id, user, "manager")
    billing_limits.require_feature(body.business_id, "contractor_payments")
    if not (body.name or "").strip():
        raise HTTPException(400, "name is required")
    if body.default_category not in _BUCKETS:
        raise HTTPException(400, f"default_category must be one of {_BUCKETS}")
    res = sb_clients.sb_post_as_service("/contractors", {
        "business_id": body.business_id, "name": body.name.strip(),
        "email": (body.email or "").strip().lower() or None,
        "default_category": body.default_category,
        "is_1099_eligible": body.is_1099_eligible, "notes": body.notes,
        "onboarding_status": "invited",
    })
    row = (res or [None])[0] if isinstance(res, list) else res
    return {"ok": True, "contractor": row}


class ContractorPatchBody(BaseModel):
    business_id: str
    name: Optional[str] = None
    email: Optional[str] = None
    default_category: Optional[str] = None
    is_1099_eligible: Optional[bool] = None
    notes: Optional[str] = None


@router.patch("/{contractor_id}")
def update_contractor(contractor_id: str, body: ContractorPatchBody,
                      user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    _owner_for_contractor(contractor_id, user, min_role="manager")
    patch: Dict[str, Any] = {"updated_at": _now_iso()}
    for f in ("name", "email", "is_1099_eligible", "notes"):
        v = getattr(body, f)
        if v is not None:
            patch[f] = v
    if body.default_category is not None:
        if body.default_category not in _BUCKETS:
            raise HTTPException(400, f"default_category must be one of {_BUCKETS}")
        patch["default_category"] = body.default_category
    sb_clients.sb_patch_as_service(
        f"/contractors?id=eq.{contractor_id}&business_id=eq.{body.business_id}", patch)
    return {"ok": True}


@router.post("/{contractor_id}/onboarding-link")
async def onboarding_link(contractor_id: str,
                          user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Create the Express account (once) + a fresh onboarding link. Emails
    the link when possible; always returns it so the practitioner can share
    it manually (collaborators pattern)."""
    c = _owner_for_contractor(contractor_id, user, min_role="manager")
    billing_limits.require_feature(str(c["business_id"]), "contractor_payments")
    _platform_money(c["business_id"])
    biz_rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{c['business_id']}&select=name&limit=1") or [{}]
    biz_name = biz_rows[0].get("name") or "the business"

    acct_id = c.get("stripe_account_id")
    if not acct_id:
        acct = await _stripe_post("/accounts", {
            "type": "express",
            "email": c.get("email") or "",
            "capabilities[transfers][requested]": "true",
            "metadata[business_id]": str(c["business_id"]),
            "metadata[contractor_id]": str(contractor_id),
            "metadata[source]": "solutionist_f1",
        })
        acct_id = acct["id"]
        sb_clients.sb_patch_as_service(
            f"/contractors?id=eq.{contractor_id}",
            {"stripe_account_id": acct_id, "onboarding_status": "pending",
             "updated_at": _now_iso()})

    link = await _stripe_post("/account_links", {
        "account": acct_id,
        "refresh_url": f"{_APP_BASE}?contractor_onboarding=refresh",
        "return_url": f"{_APP_BASE}?contractor_onboarding=done",
        "type": "account_onboarding",
    })
    url = link.get("url")

    email_sent = False
    if c.get("email"):
        try:
            from email_sender import send_via_resend
            await send_via_resend(
                to_email=c["email"], to_name=c.get("name"),
                from_email="payments@mysolutionist.app", from_name="Solutionist System",
                reply_to=None,
                subject=f"{biz_name} wants to pay you — set up your payout account",
                body=(f"{biz_name} uses Solutionist System to send contractor payments.\n\n"
                      f"Set up your secure payout account with Stripe (takes ~5 minutes):\n"
                      f"{url}\n\nStripe handles your identity, W-9, and 1099 delivery. "
                      f"This link expires after a few days — ask {biz_name} for a fresh "
                      f"one if needed."))
            email_sent = True
        except Exception as e:
            logger.warning(f"[f1] onboarding email not sent: {e}")

    return {"ok": True, "onboarding_url": url, "stripe_account_id": acct_id,
            "email_sent": email_sent}


@router.post("/{contractor_id}/refresh-status")
async def refresh_status(contractor_id: str,
                         user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    # Seat-access arc: escalated to manager — this endpoint WRITES the
    # contractor's onboarding status (viewer seats stay read-only).
    c = _owner_for_contractor(contractor_id, user, min_role="manager")
    acct_id = c.get("stripe_account_id")
    if not acct_id:
        return {"ok": True, "onboarding_status": c.get("onboarding_status")}
    acct = await _stripe_get(f"/accounts/{acct_id}")
    if acct.get("payouts_enabled"):
        status = "active"
    elif acct.get("details_submitted"):
        status = "restricted" if (acct.get("requirements") or {}).get("currently_due") else "active"
    else:
        status = "pending"
    patch: Dict[str, Any] = {"onboarding_status": status, "updated_at": _now_iso()}
    if status == "active" and not c.get("onboarded_at"):
        patch["onboarded_at"] = _now_iso()
    sb_clients.sb_patch_as_service(f"/contractors?id=eq.{contractor_id}", patch)
    return {"ok": True, "onboarding_status": status,
            "payouts_enabled": bool(acct.get("payouts_enabled"))}


# ─── Pay ─────────────────────────────────────────────────────────────

class PayBody(BaseModel):
    business_id: str
    amount: float
    description: Optional[str] = None
    category: Optional[str] = None      # defaults to the contractor's default


@router.post("/{contractor_id}/pay")
async def pay(contractor_id: str, body: PayBody, request: Request,
              user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Send a Stripe Transfer (platform balance → contractor Express) and
    record it: outbound_transfers row + auto-created PAID AP bill
    (is_1099_eligible per contractor) → GL books it via the bills pipeline."""
    c = _owner_for_contractor(contractor_id, user, min_role="admin")  # moves money
    if str(c["business_id"]) != body.business_id:
        raise HTTPException(403, "contractor belongs to a different business")
    from financial_policy import require_operational_write
    require_operational_write(body.business_id)
    import ledger_unlock
    ledger_unlock.require_unlock(request, str(user.id), scope=ledger_unlock.SCOPE_DANGER,
                                 business_id=body.business_id)
    billing_limits.require_feature(body.business_id, "contractor_payments")
    _platform_money(body.business_id)
    if body.amount <= 0:
        raise HTTPException(400, "amount must be positive")
    if c.get("onboarding_status") != "active" or not c.get("stripe_account_id"):
        raise HTTPException(409, "contractor hasn't finished payout onboarding yet")
    category = body.category or c.get("default_category") or "operating"
    if category not in _BUCKETS:
        raise HTTPException(400, f"category must be one of {_BUCKETS}")

    # Record first (status 'created') so a Stripe success is never lost.
    res = sb_clients.sb_post_as_service("/outbound_transfers", {
        "business_id": body.business_id, "contractor_id": contractor_id,
        "amount": round(body.amount, 2), "currency": "USD", "status": "created",
        "description": body.description,
    })
    ot = (res or [None])[0] if isinstance(res, list) else res
    if not ot:
        raise HTTPException(500, "failed to record transfer")

    try:
        transfer = await _stripe_post("/transfers", {
            "amount": int(round(body.amount * 100)),
            "currency": "usd",
            "destination": c["stripe_account_id"],
            "description": (body.description or f"Payment to {c.get('name')}")[:200],
            "metadata[business_id]": body.business_id,
            "metadata[contractor_id]": contractor_id,
            "metadata[source_type]": "contractor_payment",
            "metadata[source_id]": ot["id"],
        })
    except HTTPException as e:
        sb_clients.sb_patch_as_service(
            f"/outbound_transfers?id=eq.{ot['id']}",
            {"status": "failed", "failed_at": _now_iso(),
             "failure_message": str(e.detail)[:500]})
        raise

    # Auto-create the PAID AP bill (F15/F5) — the bills INSERT trigger
    # enqueues it and the GL converges (Dr Expense/Cr AP + Dr AP/Cr Cash).
    bill_res = sb_clients.sb_post_as_service("/bills", {
        "business_id": body.business_id, "vendor_name": c.get("name"),
        "description": body.description or f"Contractor payment ({transfer.get('id')})",
        "amount": round(body.amount, 2), "category": category,
        "subcategory": "contractor", "status": "paid",
        "due_date": _now_iso()[:10], "paid_at": _now_iso(),
        "paid_amount": round(body.amount, 2), "paid_via": "stripe_transfer",
        "is_1099_eligible": bool(c.get("is_1099_eligible", True)),
        "contractor_id": contractor_id, "recurrence_index": 0,
    })
    bill = (bill_res or [None])[0] if isinstance(bill_res, list) else bill_res

    sb_clients.sb_patch_as_service(
        f"/outbound_transfers?id=eq.{ot['id']}",
        {"status": "paid", "paid_at": _now_iso(),
         "stripe_transfer_id": transfer.get("id"),
         "bill_id": (bill or {}).get("id")})

    return {"ok": True, "transfer_id": transfer.get("id"),
            "outbound_transfer_id": ot["id"], "bill_id": (bill or {}).get("id"),
            "amount": round(body.amount, 2)}


def stripe_paid_words(name: Any) -> str:
    """Why a Stripe-paid contractor's bills can't take another payment
    (account-2 review S3): the 1099 summary marks the whole person as
    Stripe's, Stripe's 1099 counts only Stripe transfers, so a check or bank
    payment linked to them would be on no 1099 at all."""
    who = str(name or "This contractor").strip() or "This contractor"
    return (f"{who} is paid through Stripe, and Stripe's 1099 only counts what went through Stripe. A payment "
            f"made another way stays typed in under their name, so the 1099 report keeps it for a 1099 you file.")


class LinkBillsBody(BaseModel):
    business_id: str
    vendor_name: str


@router.post("/{contractor_id}/link-bills")
def link_bills(contractor_id: str, body: LinkBillsBody,
               user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Link the 1099 bills typed in under a vendor's name to this contractor
    (M-6, 2026-11-27). A church that paid its guest speaker by check and
    entered a 1099 bill got a "Manual 1099 needed" row that could never get
    a W-9 or a draft: the bill named no contractor. This links every
    1099-eligible bill of this business with no contractor whose vendor
    name is the same, ignoring case and spaces at the ends, so the 1099
    summary counts them under the contractor and the draft can be made.
    Nothing about the money changes: amounts, dates and the books stay."""
    c = _owner_for_contractor(contractor_id, user, min_role="manager")
    if str(c["business_id"]) != str(body.business_id):
        raise HTTPException(403, "contractor belongs to a different business")
    if c.get("stripe_account_id"):
        raise HTTPException(409, stripe_paid_words(c.get("name")))
    name = (body.vendor_name or "").strip().lower()
    if not name:
        raise HTTPException(400, "vendor_name is required")
    biz = str(c["business_id"])
    try:
        rows = sb_clients.sb_get_all_as_service(
            f"/bills?business_id=eq.{biz}&is_1099_eligible=eq.true&contractor_id=is.null"
            f"&select=id,vendor_name", strict=True) or []
    except sb_clients.PartialRead:
        raise HTTPException(503, "The bills couldn't all be read just now, so none were linked. Try again shortly.")
    ids = [str(r["id"]) for r in rows if (r.get("vendor_name") or "").strip().lower() == name]
    for n in range(0, len(ids), 60):
        chunk = ",".join(ids[n:n + 60])
        sb_clients.sb_patch_as_service(
            f"/bills?business_id=eq.{biz}&contractor_id=is.null&id=in.({chunk})",
            {"contractor_id": str(contractor_id), "updated_at": _now_iso()})
    logger.info(f"[f1] linked {len(ids)} bill(s) to contractor={str(contractor_id)[:8]} biz={biz[:8]}")
    return {"ok": True, "linked": len(ids)}


# ─── No longer working with them: archive, restore, delete (Kevin, 2026-11-28) ─
# Archive is the normal way: archived_on holds the day (their last job, or
# today), they leave the list and the Bills picker, and every bill, transfer
# and 1099 of theirs stays: the 1099 summary reads bills, never this flag.
# Delete is only for someone added by mistake and never paid: no paid bill,
# no transfer, no Stripe account. A bill names its contractor
# (ON DELETE SET NULL), so a delete with a bill still naming them would
# quietly drop it from their 1099: delete asks first, every time.
# The owner's or an Admin's, through the money wall (_access at "admin").
# archived_on comes with supabase/APPLY-2026-11-28-contractors-archive.sql;
# until then archive and restore answer 503 ARCHIVE_NOT_READY.

ARCHIVE_NOT_READY = "Archiving contractors is being switched on. Try again shortly."
CONTRACTOR_PAID_KEEP = "They’ve been paid, so archive them instead: their 1099 records must be kept."
CONTRACTOR_BILL_NAMES = ("A bill in Bills names them. Take them off that bill or delete it first, "
                         "or archive them instead.")
CONTRACTOR_STRIPE_KEEP = "They have a payout account through Solutionist, so archive them instead."
CONTRACTOR_CHECK_503 = "Their payments couldn't be checked just now, so nothing was deleted. Try again."
_UUID_FULL = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _contractor_id(v: Any) -> str:
    if not isinstance(v, str) or not _UUID_FULL.fullmatch(v):
        raise HTTPException(400, "That contractor id isn't valid.")
    return v.lower()


class ContractorArchiveBody(BaseModel):
    last_day: Optional[str] = None


def _patch_archive(cid: str, biz: str, patch: Dict[str, Any]) -> None:
    if sb_clients.sb_patch_as_service(f"/contractors?id=eq.{cid}&business_id=eq.{biz}", patch) is not None:
        return
    err = sb_clients.last_error() or {}
    if err.get("code") in ("PGRST204", "42703"):          # the column isn't there yet
        raise HTTPException(503, ARCHIVE_NOT_READY)
    raise HTTPException(503, "That didn't save. Nothing changed. Try again.")


def contractor_delete_refusal(c: Dict[str, Any]) -> Optional[str]:
    """Why this contractor can't be deleted, or None when nothing of theirs is kept."""
    cid, biz = str(c["id"]), str(c["business_id"])
    if c.get("stripe_account_id"):
        return CONTRACTOR_STRIPE_KEEP
    transfers = sb_clients.sb_get_as_service(
        f"/outbound_transfers?business_id=eq.{biz}&contractor_id=eq.{cid}&select=id&limit=1")
    bills = sb_clients.sb_get_as_service(
        f"/bills?business_id=eq.{biz}&contractor_id=eq.{cid}&select=id,status&limit=1000")
    if not isinstance(transfers, list) or not isinstance(bills, list):
        raise HTTPException(503, CONTRACTOR_CHECK_503)    # never "never paid" from a failed read
    if transfers or any(b.get("status") == "paid" for b in bills):
        return CONTRACTOR_PAID_KEEP
    if any(b.get("status") != "cancelled" for b in bills):
        return CONTRACTOR_BILL_NAMES
    return None


@router.post("/{contractor_id}/archive")
def archive_contractor(contractor_id: str, body: ContractorArchiveBody,
                       user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    cid = _contractor_id(contractor_id)
    c = _owner_for_contractor(cid, user, min_role="admin")
    biz = str(c["business_id"])
    day = (body.last_day or "").strip() or date.today().isoformat()
    try:
        on = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(400, "last_day must be YYYY-MM-DD")
    if on > date.fromordinal(date.today().toordinal() + 1):
        raise HTTPException(400, "Their last job can't be in the future. Archive them after it.")
    patch = {"archived_on": on.isoformat(), "updated_at": _now_iso()}
    _patch_archive(cid, biz, patch)
    logger.info(f"[f1] contractor archived biz={biz[:8]}")
    return {"ok": True, "contractor": {**c, **patch}}


@router.post("/{contractor_id}/restore")
def restore_contractor(contractor_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    cid = _contractor_id(contractor_id)
    c = _owner_for_contractor(cid, user, min_role="admin")
    patch = {"archived_on": None, "updated_at": _now_iso()}
    _patch_archive(cid, str(c["business_id"]), patch)
    return {"ok": True, "contractor": {**c, **patch}}


@router.delete("/{contractor_id}")
def delete_contractor(contractor_id: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    cid = _contractor_id(contractor_id)
    c = _owner_for_contractor(cid, user, min_role="admin")
    why = contractor_delete_refusal(c)
    if why:
        raise HTTPException(409, why)
    biz = str(c["business_id"])
    if not sb_clients.sb_delete_as_service(f"/contractors?id=eq.{cid}&business_id=eq.{biz}"):
        raise HTTPException(503, "They weren't deleted: the change didn't go through. Try again.")
    logger.info(f"[f1] contractor deleted biz={biz[:8]}")
    return {"ok": True, "deleted": cid}


@router.get("/transfers")
def list_transfers(biz: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    _owner(biz, user)
    rows = sb_clients.sb_get_as_service(
        f"/outbound_transfers?business_id=eq.{biz}"
        f"&order=created_at.desc&select=*,contractors(name)&limit=500") or []
    return {"ok": True, "transfers": rows}


# ═══════════════════════════════════════════════════════════════════════
# Rails Arc 2 — W-9 tax profile for MANUALLY-paid contractors
# ═══════════════════════════════════════════════════════════════════════
#
# Stripe Express contractors never need this (Stripe Tax Reporting owns
# their W-9 + 1099-NEC). This is for the 1099 Summary's "Manual 1099
# needed" rows. The TIN is Fernet-encrypted (tin_crypto) — the full
# value decrypts only inside the 1099 draft-PDF endpoint.


class TaxProfileBody(BaseModel):
    tax_name: str                       # legal name as it appears on the W-9
    tax_id_type: str                    # 'ssn' | 'ein'
    tin: str = ""                       # full 9 digits; empty = keep existing
    address_line1: str = ""
    address_line2: str = ""
    city: str = ""
    state: str = ""
    zip: str = ""


@router.put("/{contractor_id}/tax-profile")
def put_tax_profile(contractor_id: str, body: TaxProfileBody,
                    user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    import tin_crypto

    # TIN entry is the OWNER's act alone — same rule as the draft-1099
    # PDF that decrypts it.
    c = _owner_for_contractor(contractor_id, user, min_role="owner")
    if body.tax_id_type not in ("ssn", "ein"):
        raise HTTPException(400, "tax_id_type must be 'ssn' or 'ein'")
    if not (body.tax_name or "").strip():
        raise HTTPException(400, "tax_name is required")

    patch: Dict[str, Any] = {
        "tax_name": body.tax_name.strip()[:120],
        "tax_id_type": body.tax_id_type,
        "tax_address": {
            "line1": body.address_line1.strip()[:120],
            "line2": body.address_line2.strip()[:120],
            "city": body.city.strip()[:80],
            "state": body.state.strip()[:40],
            "zip": body.zip.strip()[:20],
        },
        "w9_received_at": _now_iso(),
    }
    if (body.tin or "").strip():
        ciphertext, last4 = tin_crypto.encrypt_tin(body.tin)
        patch["tin_encrypted"] = ciphertext
        patch["tin_last4"] = last4
    elif not c.get("tin_encrypted"):
        raise HTTPException(400, "tin is required (none on file yet)")

    sb_clients.sb_patch_as_service(f"/contractors?id=eq.{contractor_id}", patch)
    logger.info(f"[f1] tax profile saved contractor={contractor_id[:8]} "
                f"type={body.tax_id_type} tin_updated={bool((body.tin or '').strip())}")
    return {"ok": True, "tin_last4": patch.get("tin_last4") or c.get("tin_last4")}


@router.get("/{contractor_id}/tax-profile")
def get_tax_profile(contractor_id: str,
                    user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Everything EXCEPT the TIN — display shows last4 only. The full
    TIN appears nowhere but the draft PDF."""
    c = _owner_for_contractor(contractor_id, user)
    return {
        "ok": True,
        "contractor_id": contractor_id,
        "name": c.get("name"),
        "tax_name": c.get("tax_name"),
        "tax_id_type": c.get("tax_id_type"),
        "tin_last4": c.get("tin_last4"),
        "has_tin": bool(c.get("tin_encrypted")),
        "tax_address": c.get("tax_address") or {},
        "w9_received_at": c.get("w9_received_at"),
        "stripe_managed": bool(c.get("stripe_account_id")),
    }
