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
# business ({"on": true|false}); the app draws the new Reach only then. When
# it can't tell (a read failed: the login check, the church or the owner) it answers 503,
# which the app asks again about; a {"on": false} the app keeps for the visit. It
# only decides what a page SHOWS: what the redesign adds on the server
# (approvals, safety) checks open_for again itself.
from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException

import business_access
from auth_supabase import AuthedUser, require_user

SWITCH = "REACH_SOCIAL"
DEFAULT = "on"
MODES = ("off", "owner", "on")
CHURCH_CACHE_SECONDS = 600
CANT_TELL = "Reach couldn't be checked just now. Ask again."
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


def church_answer(biz_id: Any) -> Optional[bool]:
    """Whether this business is a church, by the server's own rule
    (church_follow_up.is_church: its type resolves to the ministry vertical):
    True or False when the server can tell, None when the read failed.
    Kept ten minutes per replica; a failed read isn't kept, so the next ask
    reads again. An id that isn't one, no such business and a type the
    server can't place are a no."""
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
    except Exception:  # noqa: BLE001 — the read failed: can't tell
        return None
    if not isinstance(rows, list):
        return None                      # sb_clients' failed read
    if not rows or not isinstance(rows[0], dict):
        return False                     # no such business
    try:
        yes = bool(church_follow_up.is_church(rows[0]))
    except Exception:  # noqa: BLE001 — a type it can't place: not a church
        yes = False
    _CHURCH[bid] = (time.monotonic(), yes)
    return yes


def church_kept(biz_id: Any) -> Optional[bool]:
    """church_answer if this replica has it kept, else None: never a read (own_events.open_here, the answer
    check's list of what Chief can do, which must not wait on one)."""
    hit = _CHURCH.get(str(biz_id or ""))
    if hit and time.monotonic() - hit[0] < CHURCH_CACHE_SECONDS:
        return hit[1]
    return None


def church_here(biz_id: Any) -> bool:
    """church_answer as a yes or no: a read that failed is a no for now (Chief's
    turn, What's New). /reach/status says can't-tell instead (reach_status)."""
    return church_answer(biz_id) is True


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


def owner_answer(biz_id: Any) -> Optional[bool]:
    """member_asks.platform_church's answer, telling a failed read apart: True
    or False when the server can tell, None when the owner or the owner's email
    couldn't be read. Only /reach/status asks it, and only after a no; every
    other feature keeps platform_church as it is. A kept answer is used as it
    is, so a business already told apart is never read twice."""
    import member_asks
    kept = member_asks.platform_church_kept(biz_id)
    if kept is not None:
        return kept
    bid = str(biz_id or "")
    if not member_asks.UUID_RE.match(bid):
        return False
    try:
        import messaging_router
        import sb_clients
        rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{bid}&select=owner_id&limit=1")
        if not isinstance(rows, list):
            return None                  # sb_clients' failed read
        if not rows or not isinstance(rows[0], dict) or not rows[0].get("owner_id"):
            return False                 # no such business, or nobody owns it
        email = messaging_router.owner_email_read(str(rows[0]["owner_id"]))
    except Exception:  # noqa: BLE001 — the read failed: can't tell
        return None
    if email is None:
        return None                      # the owner's email couldn't be read
    return email == member_asks._platform_email()


router = APIRouter(prefix="/reach", tags=["reach"])


@router.get("/status")
def reach_status(business_id: str, user: AuthedUser = Depends(require_user)):
    """Whether the new Reach is on for this login at this business. A login
    with no seat there hears no, the same as off: never a 403 the app has to
    tell apart.

    Never a no it can't stand behind. The app keeps a {"on": false} for the
    whole visit, so where a read failed it answers 503, which the app asks
    again about (reachSocial.ts: an answer that isn't OK is a no for now, not
    kept). Otherwise one failed read would hide the page from a church, or
    from the staff at a business the platform owner owns, until a reload."""
    import sb_clients
    m = mode()
    failed = sb_clients.failures()
    try:
        business_access.assert_access(business_id, user, "viewer")
    except HTTPException as e:
        if e.status_code in (403, 404):
            # assert_access answers 404 when one of its own reads fails, too. This thread's sb_clients
            # failures tell the two apart (the endpoint is sync: one request, one thread).
            if m != "off" and sb_clients.failures() != failed:
                raise HTTPException(503, CANT_TELL) from e
            return {"on": False}
        raise
    if open_for(user, business_id):
        return {"on": True}
    if m != "off":
        # Each once more: a read that failed inside open_for is read again, and a yes now is a yes. An answer
        # already kept isn't read again.
        church = church_answer(business_id) if m == "on" else False
        owner = owner_answer(business_id)
        if church or owner:
            return {"on": True}
        if church is None or owner is None:
            raise HTTPException(503, CANT_TELL)
    return {"on": False}
