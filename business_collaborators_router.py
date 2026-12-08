"""
business_collaborators_router.py — Phase I.3 PR3 — accountant collaborators.

Owner invites an accountant by email → token link (+ best-effort email) →
invitee accepts. The owner-facing management ships here; the full
accountant-operates-the-business experience is the v2 accountant arc.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import ledger_unlock
import sb_clients
import bank_money
from auth_supabase import AuthedUser, require_user
import billing_limits

logger = logging.getLogger("business_collaborators_router")

router = APIRouter(prefix="/collaborators", tags=["collaborators"])

from app_base import app_base_url
_APP_BASE = app_base_url()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _biz_id(biz: Any) -> str:
    """The business id as it may go into a PostgREST path, or the 404 a
    business that doesn't exist gets. An id is letters, digits, hyphens and
    underscores (business_users_router.safe_id), so the value returned is
    the id itself. Before 2026-11-18 it went into every path here as it
    arrived, and one ending in an encoded "#" dropped the filters after it."""
    from business_access import _business_path_id
    return _business_path_id(biz)


def _row_id(v: Any, what: str) -> str:
    """A row's id as it may go into a path, or a 404 for one that isn't an id."""
    from business_users_router import safe_id
    v = "" if v is None else str(v)
    if not safe_id(v):
        raise HTTPException(404, f"{what} not found")
    return quote(v, safe="")


def _owner(biz: str, user: AuthedUser) -> Dict[str, Any]:
    """Seat-access arc (7/31): collaborator management is an ADMIN
    surface — the owner passes, and so does an active admin seat. Lower
    ranks still 403 inside require_role."""
    biz = _biz_id(biz)
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{biz}&select=id,name,owner_id&limit=1") or []
    if not rows:
        raise HTTPException(404, "business not found")
    row = rows[0]
    if str(row.get("owner_id")) == str(user.id):
        return row
    from business_users_router import require_role
    require_role(biz, str(user.id), "admin")
    return row


def is_active_accountant(business_id: str, user_id: str) -> bool:
    """Reusable check for future cross-router grants (accountant can read
    reports / propose closes / run reconciliation)."""
    from business_users_router import safe_id
    business_id, user_id = str(business_id or ""), str(user_id or "")
    if not safe_id(business_id) or not safe_id(user_id):
        return False         # an id that isn't shaped like one names no business and no login
    rows = sb_clients.sb_get_as_service(
        f"/business_collaborators?business_id=eq.{quote(business_id, safe='')}&user_id=eq.{quote(user_id, safe='')}"
        f"&status=eq.active&role=eq.accountant&select=id&limit=1") or []
    return bool(rows)


class InviteBody(BaseModel):
    email: str
    role: str = "accountant"


@router.get("/overview")
def accountant_overview(biz: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Category D — the accountant-side dashboard feed: a curated CPA view
    (period statuses, pending close signatures, reconciliation queue,
    journal recency) without the practitioner's operational noise.
    Accessible to the owner AND active accountant collaborators."""
    biz = _biz_id(biz)
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{biz}&select=id,name,owner_id&limit=1") or []
    if not rows:
        raise HTTPException(404, "business not found")
    if str(rows[0].get("owner_id")) != str(user.id) \
            and not is_active_accountant(biz, str(user.id)):
        raise HTTPException(403, "not authorized")

    periods = sb_clients.sb_get_as_service(
        f"/accounting_periods?business_id=eq.{biz}"
        f"&order=period_start.desc&limit=24"
        f"&select=id,period_type,period_start,period_end,status,closed_at,closed_via") or []

    pending_closes = []
    try:
        import chief_bookkeeping
        pending_closes = [p for p in chief_bookkeeping.list_proposals(biz, "pending")
                          if p.get("proposal_type") == "propose_period_close"]
    except Exception as e:
        logger.warning(f"[collab] overview proposals failed: {e}")

    unmatched = sb_clients.sb_get_as_service(
        f"/plaid_transactions?business_id=eq.{biz}&pending=eq.false"
        f"&excluded_from_books=eq.false&reconciliation_status=eq.unmatched"
        f"&amount=lt.0&select=transaction_id&limit=500") or []
    uncategorized = sb_clients.sb_get_as_service(
        f"/plaid_transactions?business_id=eq.{biz}&pending=eq.false"
        f"&excluded_from_books=eq.false"
        f"&{bank_money.uncategorized_filter()}"
        f"&select=transaction_id&limit=500") or []
    recent_jes = sb_clients.sb_get_as_service(
        f"/journal_entries?business_id=eq.{biz}&status=eq.active"
        f"&order=created_at.desc&limit=8"
        f"&select=entry_date,description,source_type,is_reversal") or []
    overrides = sb_clients.sb_get_as_service(
        f"/period_edit_overrides?business_id=eq.{biz}"
        f"&order=override_at.desc&limit=5"
        f"&select=override_at,source_type,override_reason") or []

    return {
        "ok": True, "business": {"id": rows[0]["id"], "name": rows[0].get("name")},
        "is_owner": str(rows[0].get("owner_id")) == str(user.id),
        "periods": periods,
        "pending_close_proposals": pending_closes,
        "reconciliation_queue": len(unmatched),
        "uncategorized": len(uncategorized),
        "recent_journal_entries": recent_jes,
        "recent_overrides": overrides,
    }


@router.post("/invite")
async def invite(biz: str, body: InviteBody, request: Request,
                 user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    # STEP-UP on the GRANT only — an accountant invite reaches the books.
    # Revoke stays open; the brake never gets a gate. The password was
    # confirmed for THIS business (ledger_unlock: an access unlock names one).
    biz = _biz_id(biz)
    ledger_unlock.require_unlock(request, str(user.id), ledger_unlock.SCOPE_ACCESS, business_id=biz)
    biz_row = _owner(biz, user)
    # Gate the INVITE only: accepting an already-sent invite and revoking
    # access must never be plan-locked.
    billing_limits.require_feature(biz, "accountant_collaborator")
    if body.role not in ("accountant", "viewer", "editor"):
        raise HTTPException(400, "invalid role")
    email = (body.email or "").strip().lower()
    if "@" not in email:
        raise HTTPException(400, "a valid email is required")

    res = sb_clients.sb_post_as_service("/business_collaborators", {
        "business_id": biz, "invited_email": email, "role": body.role,
        "status": "pending", "invited_by": str(user.id),
    })
    row = (res or [None])[0] if isinstance(res, list) else res
    if not row:
        raise HTTPException(500, "failed to create invitation")
    accept_url = f"{_APP_BASE}/accept-invite?token={row.get('token')}"

    email_sent = False
    try:
        from email_sender import send_via_resend
        await send_via_resend(
            to_email=email, to_name=None,
            from_email="invites@mysolutionist.app", from_name="Solutionist System",
            reply_to=None,
            subject=f"{biz_row.get('name')} invited you to collaborate on their books",
            body=(f"You've been invited to collaborate as a {body.role} on "
                  f"{biz_row.get('name')}'s bookkeeping in Solutionist System.\n\n"
                  f"Accept your invitation: {accept_url}\n\n"
                  f"This link expires in 7 days. If you don't have an account yet, "
                  f"you'll be able to create one."))
        email_sent = True
    except Exception as e:
        # Per the I.3 stop condition: if email can't send, return the link so
        # the owner can share it manually. Don't fail the invite.
        logger.warning(f"[collaborators] invite email not sent: {e}")

    return {"ok": True, "collaborator": row, "email_sent": email_sent, "accept_url": accept_url}


@router.get("")
def list_collaborators(biz: str, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    biz = _biz_id(biz)
    _owner(biz, user)
    rows = sb_clients.sb_get_as_service(
        f"/business_collaborators?business_id=eq.{biz}"
        f"&order=invited_at.desc&limit=200"
        f"&select=id,invited_email,role,status,invited_at,accepted_at,expiration_at") or []
    # Mark expired pendings (display-only; status flips lazily here).
    now = _now_iso()
    for r in rows:
        if r.get("status") == "pending" and (r.get("expiration_at") or "") < now:
            r["status"] = "expired"
    return {"ok": True, "collaborators": rows}


class AcceptBody(BaseModel):
    token: str


# An invitation's token is a uuid (gen_random_uuid() in the table's migration).
_TOKEN = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_USED = "this invitation has already been used; ask for a new one"


@router.post("/accept")
def accept(body: AcceptBody, user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Invitee accepts via the token link (must be signed in).

    A link works once, as the team invite's does (business_users_router.accept):
    only a link still waiting is taken (the write names status pending), and
    the row is read back to see whose it is. The person whose record is active
    is told they're already in, a person whose own record expired is told to
    ask for a new one, and anyone else is refused."""
    token = str(body.token or "").strip()
    if not _TOKEN.fullmatch(token):
        raise HTTPException(404, "invitation not found")
    rows = sb_clients.sb_get_as_service(
        f"/business_collaborators?token=eq.{quote(token, safe='')}&select=*&limit=1")
    if not isinstance(rows, list):
        raise HTTPException(503, "the invitation couldn't be read just now; try the link again")
    if not rows:
        raise HTTPException(404, "invitation not found")
    inv = rows[0]
    if inv.get("status") == "revoked":
        raise HTTPException(409, "this invitation was revoked")
    if inv.get("status") == "active" or inv.get("user_id") or inv.get("accepted_at"):
        if inv.get("user_id") and str(inv.get("user_id")) == str(user.id):
            if inv.get("status") == "active":
                return {"ok": True, "already": True, "business_id": inv.get("business_id"), "role": inv.get("role")}
            if inv.get("status") == "expired":
                raise HTTPException(409, "this invitation has expired; ask for a new one")
        raise HTTPException(409, _USED)
    if (inv.get("expiration_at") or "") < _now_iso():
        sb_clients.sb_patch_as_service(
            f"/business_collaborators?id=eq.{quote(str(inv['id']), safe='')}&status=eq.pending", {"status": "expired"})
        raise HTTPException(409, "this invitation has expired")
    where = f"/business_collaborators?id=eq.{quote(str(inv['id']), safe='')}"
    sb_clients.sb_patch_as_service(
        f"{where}&status=eq.pending",
        {"status": "active", "user_id": str(user.id), "accepted_at": _now_iso()})
    back = sb_clients.sb_get_as_service(f"{where}&select=status,user_id&limit=1")
    row = back[0] if isinstance(back, list) and back and isinstance(back[0], dict) else None
    if not row or (row.get("status") == "pending" and not row.get("user_id")):
        raise HTTPException(503, "the invitation couldn't be accepted just now; try the link again")
    if row.get("status") == "revoked":
        raise HTTPException(409, "this invitation was revoked")
    if row.get("status") != "active" or str(row.get("user_id") or "") != str(user.id):
        raise HTTPException(409, _USED)
    return {"ok": True, "business_id": inv.get("business_id"), "role": inv.get("role")}


@router.post("/{collaborator_id}/revoke")
def revoke(collaborator_id: str, biz: str,
           user: AuthedUser = Depends(require_user)) -> Dict[str, Any]:
    """Stop a collaborator's access: this business's row and no other's.

    Both ids went into the path as they arrived, the business filter last.
    A row id ending in an encoded "#" made everything after it a URL
    fragment, so the business filter never reached the database: an owner
    or Admin of one business could revoke another tenant's collaborator by
    its row id. Both are now ids or a 404, both quoted, and the business
    comes first in the path."""
    biz = _biz_id(biz)
    row = _row_id(collaborator_id, "collaborator")
    _owner(biz, user)
    sb_clients.sb_patch_as_service(
        f"/business_collaborators?business_id=eq.{biz}&id=eq.{row}",
        {"status": "revoked", "revoked_at": _now_iso()})
    return {"ok": True}
