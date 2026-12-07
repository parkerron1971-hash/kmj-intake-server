"""Has only one login ever used this church? (2026-12-07)

Until 2026-12-07 the app kept Chief's chats on a device by church only
(solutionist-studio lib/chiefDeviceCopy). Since then each copy is kept by
login, and an old copy is handed back to a login only when the server's own
record of Chief's turns proves whose it is. That proof can miss: a question
asked before turns were saved, or a chat on a phone whose clock was off.

When a church has only ever had one login, its owner, an old copy at that
church can only be the owner's, so the app gives them all back. This says
whether that is so. The answer is yes only when nothing on record shows a
second login there:

- a seat (business_users) another login took or joined;
- a collaborator's or accountant's seat (business_collaborators) another
  login took or accepted;
- a Chief turn (chief_conversations) saved for another login;
- a metered call (api_usage) another login made there.

A member who leaves, or is removed, keeps a seat row (removal sets the
status, it deletes nothing), and deleting their own account leaves the
church's rows alone (account_lifecycle deletes them only with the church).
So a past member still counts.

Only the church's owner asks, and only about their own church. Any read that
fails answers 503, and the app takes that as no: nothing is given back that
the record can't vouch for.
"""
from __future__ import annotations

from typing import Any, Callable, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException

import business_access
import sb_clients
from auth_supabase import UserSession

router = APIRouter(prefix="/chief-device", tags=["chief"])

Get = Callable[..., Optional[Any]]


def _q(value: Any) -> str:
    return quote(str(value), safe="")


def evidence_paths(biz_id: str, owner_id: str) -> dict[str, str]:
    """The reads, one per kind of evidence. Each asks only for rows that
    could show another login; sole_login checks every row again."""
    b, o = _q(biz_id), _q(owner_id)
    return {
        # A seat someone else took (their login on it) or joined. A seat
        # with no login and no joined date is an invitation nobody took.
        "business_users": (f"/business_users?business_id=eq.{b}"
                           f"&or=(user_id.neq.{o},joined_at.not.is.null)"
                           "&select=user_id,joined_at&limit=50"),
        "business_collaborators": (f"/business_collaborators?business_id=eq.{b}"
                                   f"&or=(user_id.neq.{o},accepted_at.not.is.null)"
                                   "&select=user_id,accepted_at&limit=50"),
        # A turn or a metered call made by any login but the owner's.
        "chief_conversations": (f"/chief_conversations?business_id=eq.{b}"
                                f"&user_id=neq.{o}&select=user_id&limit=1"),
        "api_usage": (f"/api_usage?business_id=eq.{b}"
                      f"&user_id=neq.{o}&select=user_id&limit=1"),
    }


def _another(row: Any, owner_id: str, joined: str) -> bool:
    """Whether a row shows a login other than the owner's."""
    if not isinstance(row, dict):
        return True   # a row this can't read can't vouch for anything
    uid = row.get("user_id")
    if uid:
        return str(uid) != owner_id
    return bool(joined and row.get(joined))


def sole_login(biz_id: str, owner_id: str, get: Get = sb_clients.sb_get_as_service) -> Optional[bool]:
    """True when nothing on record shows a login other than the owner's at
    this church; False when something does; None when a read failed."""
    owner_id = str(owner_id or "")
    if not owner_id:
        return None
    joined_col = {"business_users": "joined_at", "business_collaborators": "accepted_at"}
    for table, path in evidence_paths(biz_id, owner_id).items():
        rows = get(path, redact=True)
        if rows is None or not isinstance(rows, list):
            return None
        if any(_another(r, owner_id, joined_col.get(table, "")) for r in rows):
            return False
    return True


@router.get("/sole-login")
def chief_sole_login(business_id: str,
                     biz: dict = Depends(business_access.business_access("owner")),
                     session: UserSession = Depends(sb_clients.authed_request)):
    """{"sole": true} when the church's owner is the only login it has ever
    had. A seat that only carries the owner's role is not the owner: the
    answer is about the login the church names as its owner."""
    owner_id = str(biz.get("owner_id") or "")
    if not owner_id or owner_id != str(session.user.id):
        return {"sole": False}
    sole = sole_login(business_id, owner_id)
    if sole is None:
        raise HTTPException(status_code=503, detail="couldn't check who has used this church")
    return {"sole": sole}
