"""content_approval.py: the owner's website dial.

What is left after the old straight-to-Facebook path was retired
(2026-12-07, meta_retired.py). This module used to hold the other half
of post_approval's gate for that path: GET /posts/pending, and
POST /posts/{id}/approve and /unapprove, which recorded an approval for
one connected Facebook Page and queued a publish_post to carry it. With
no Page to post to and publish_post refusing, those three were a door to
a room that no longer exists, so they are gone. Nothing in the app called
them.

What stays is the dial (GET and POST /content/{business_id}/autonomy):
whether a planned post may go on the owner's OWN website news page
without a per-post approval (site_publish). It never reaches social
accounts; `social_always_approved` says so as a fact.

Ownership is checked against businesses.owner_id. RLS is not the gate
here because these routes read and write through the service role.
"""
from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import sb_clients
from auth_supabase import AuthedUser, require_user

logger = logging.getLogger("content_approval")
router = APIRouter(prefix="/content", tags=["content_approval"])


# ─── Helpers ─────────────────────────────────────────────────────────

def _own_business(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    rows = sb_clients.sb_get_as_service(
        f"/businesses?id=eq.{business_id}&select=id,owner_id,settings&limit=1") or []
    if not rows:
        raise HTTPException(404, "business not found")
    if str(rows[0].get("owner_id")) != str(user.id):
        raise HTTPException(403, "not authorized for this business")
    return rows[0]


class AutonomyBody(BaseModel):
    value: str                            # approve_all | auto_site


# ─── Routes ──────────────────────────────────────────────────────────

@router.get("/{business_id}/autonomy")
def get_autonomy(business_id: str, user: AuthedUser = Depends(require_user)):
    """The dial, and — deliberately — what it cannot reach.

    `social_always_approved` is returned as a fact, not a setting. A
    reader of this endpoint should not have to infer from an absence
    that Facebook has no automatic mode; absence is how people conclude
    a switch simply hasn't shipped yet.
    """
    import site_publish
    biz = _own_business(business_id, user)
    return {"ok": True,
            "value": site_publish.setting(biz.get("settings") or {}),
            "values": list(site_publish.VALUES),
            "social_always_approved": True}


@router.post("/{business_id}/autonomy")
def set_autonomy(business_id: str, body: AutonomyBody,
                 user: AuthedUser = Depends(require_user)):
    import site_publish
    if body.value not in site_publish.VALUES:
        raise HTTPException(400, f"value must be one of {', '.join(site_publish.VALUES)}")
    biz = _own_business(business_id, user)
    settings = {**(biz.get("settings") or {}), site_publish.SETTING_KEY: body.value}
    sb_clients.sb_patch_as_service(f"/businesses?id=eq.{business_id}",
                                   {"settings": settings})
    return {"ok": True, "value": body.value, "social_always_approved": True}
