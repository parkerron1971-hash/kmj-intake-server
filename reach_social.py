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
# REACH_SOCIAL = off | owner | on (default on: launched for every church on
# Kevin's yes, 2026-12-08; it was built dark, off). on = every login at a
# church (church_follow_up.is_church, the server's own rule) plus everything
# owner opens; every other business keeps today's Reach. Railway is the
# rollback: owner = the platform owner's own login and every login at a
# business the platform owner owns (so a volunteer there can try Send for a
# yes), off = nobody. Set it on BOTH services.
#
# GET /reach/status?business_id= tells the app for this login at that
# business ({"on": true|false}); the app draws the new Reach only then. It
# only decides what a page SHOWS: what the redesign adds on the server
# (approvals, safety) checks open_for again itself.
from __future__ import annotations

import os
import time
from typing import Any, Dict, Tuple

from fastapi import APIRouter, Depends, HTTPException

import business_access
from auth_supabase import AuthedUser, require_user

SWITCH = "REACH_SOCIAL"
DEFAULT = "on"
MODES = ("off", "owner", "on")
CHURCH_CACHE_SECONDS = 600
_CHURCH: Dict[str, Tuple[float, bool]] = {}


def mode() -> str:
    m = (os.environ.get(SWITCH) or DEFAULT).strip().lower()
    return m if m in MODES else "off"


def open_to(user: Any) -> bool:
    """The switch, for this login wherever it is: owner or on, the platform
    owner's own login (on opens other logins only at a church: business_open).
    A typo'd value reads as off."""
    if mode() not in ("owner", "on"):
        return False
    owner = (os.environ.get("PLATFORM_OWNER_EMAIL") or "kmjcreativesolution@gmail.com").strip().lower()
    return (getattr(user, "email", "") or "").strip().lower() == owner


def church_here(biz_id: Any) -> bool:
    """Whether this business is a church, by the server's own rule
    (church_follow_up.is_church: its type resolves to the ministry vertical).
    Kept ten minutes per replica. An id that isn't one, a read that fails and
    a type that can't be told are all a no; a failed read isn't kept."""
    bid = str(biz_id or "")
    hit = _CHURCH.get(bid)
    if hit and time.monotonic() - hit[0] < CHURCH_CACHE_SECONDS:
        return hit[1]
    try:
        import church_follow_up
        import member_asks
        import sb_clients
        if not member_asks.UUID_RE.match(bid):
            return False
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{bid}&select=type&limit=1")
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            return False
        yes = bool(church_follow_up.is_church(rows[0]))
    except Exception:  # noqa: BLE001 — can't tell: not a church, so today's Reach
        return False
    _CHURCH[bid] = (time.monotonic(), yes)
    return yes


def business_open(biz_id: Any) -> bool:
    """The switch, for this business. owner: a business the platform owner
    owns (member_asks.platform_church), so every login there sees it. on: a
    church (church_here), and still every business the platform owner owns;
    any other business keeps today's Reach. An id that isn't one is a no."""
    m = mode()
    if m == "off":
        return False
    if m == "on" and church_here(biz_id):
        return True
    import member_asks
    return bool(member_asks.platform_church(biz_id))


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
