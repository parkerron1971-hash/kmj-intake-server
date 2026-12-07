# reach_social.py: Reach, redesigned (mission M-18 step 3; Kevin approved the
# design 2026-12-07: "design is good"; the click-through and the review are in
# the app repo's worklog 2026-12-07-reach-redesign-build.md).
#
# The redesign's one switch. Everything it changes waits behind it:
#   - one place: Social media, with Create inside, in every business's own
#     words (Grow > Marketing, Create and Build > Social Media become its tabs);
#     Outreach moves to the Messages door, Video studio and Clips back to Media;
#   - one way to post: every "Make a post" opens Create at Start blank;
#   - send for a yes, enforced on the server; the safety checks; drafts from
#     Sunday; the week, the calendar and the results.
# With it off every business sees today's Reach, unchanged.
#
# REACH_SOCIAL = off | owner | on (default off: built dark). It launches for
# every church at once, on Kevin's word, by a PR that changes the default.
# Railway is the rollback: owner = the platform owner's own login and every
# login at a business the platform owner owns (so a volunteer there can try
# Send for a yes), off = nobody.
#
# GET /reach/status?business_id= tells the app for this login at that
# business ({"on": true|false}); the app draws the new Reach only then. It
# only decides what a page SHOWS: what the redesign adds on the server
# (approvals, safety) checks open_for again itself.
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

import business_access
from auth_supabase import AuthedUser, require_user

SWITCH = "REACH_SOCIAL"
DEFAULT = "off"
MODES = ("off", "owner", "on")


def mode() -> str:
    m = (os.environ.get(SWITCH) or DEFAULT).strip().lower()
    return m if m in MODES else "off"


def open_to(user: Any) -> bool:
    """The switch, for this login: on, or (owner) the platform owner's own
    login. A typo'd value reads as off."""
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        owner = (os.environ.get("PLATFORM_OWNER_EMAIL") or "kmjcreativesolution@gmail.com").strip().lower()
        return (getattr(user, "email", "") or "").strip().lower() == owner
    return False


def business_open(biz_id: Any) -> bool:
    """The switch, for this business: on, or (owner) a business the platform
    owner owns (member_asks.platform_church), so every login there sees it.
    An id that isn't one is a no."""
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        import member_asks
        return member_asks.platform_church(biz_id)
    return False


def open_for(user: Any, biz_id: Any) -> bool:
    """What the app and the server follow: the login or the business."""
    return open_to(user) or business_open(biz_id)


router = APIRouter(prefix="/reach", tags=["reach"])


@router.get("/status")
def reach_status(business_id: str, user: AuthedUser = Depends(require_user)):
    """Whether the new Reach is on for this login at this business. A login
    with no seat there hears no, the same as off: never a 403 the app has to
    tell apart."""
    try:
        business_access.assert_access(business_id, user, "viewer")
    except HTTPException as e:
        if e.status_code in (403, 404):
            return {"on": False}
        raise
    return {"on": open_for(user, business_id)}
