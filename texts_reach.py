"""
texts_reach.py — who reads a church's texts, email replies and member
messaging, and the Texts list (M-23 step 3, group 2).

At a church these open for the owner, every Admin, a login with no area
picked yet (it keeps the whole church, as today), whoever is over the
lanes (the oversee_lanes duty), and:
  texts          People & care, Office; the weekly text and first-time
                 guests duties
  email replies  People & care, Office, Messages & safety; the church email
                 duty
  messaging      Messages & safety, Kids & youth; the chat rules duty; a
                 safety officer
The database keeps the same rule (APPLY-2026-12-09-church-texts-messaging.sql:
church_area_reach, church_messaging_reach), and this reads exactly what it
reads: the business's type (the church wall, chief_areas.WALLED_TYPES), the
login's active seat, its picked areas, and the duties given to it by name
(church_duty_holders). So the Texts page, Chief and the app's own reads never
disagree about who sees what. A business behind no wall is unchanged.

Worship & media open Texts to reach their volunteers (the menu's own reason,
churchStructure.tsx): for them the list holds the conversations with the
people on a Sunday serving team (serve_teams), and nothing else, and never a
text that became a prayer or care request (prayer_texts). Every other
church login the texts don't open for is told whose they are.

  GET /sms/list/{business_id}     the Texts list: {view, messages, bindings, unread}
  GET /sms/unread/{business_id}   the Texts badge: {view, unread}

`require` is the same check, after each route's own seat check, for the Texts routes that read or change one
conversation (sms_service, text_room, new_here): a whole-church room (the
prayer list, naming a number, New here) asks for the whole church.

Reads use the service role, after this check; nothing here writes. A read
that fails is a 503, never a yes.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, Iterable, List, Optional, Set
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException

import sb_clients
from auth_supabase import AuthedUser, require_user

logger = logging.getLogger("texts_reach")
router = APIRouter(tags=["texts"])

ALL = "all"
VOLUNTEERS = "volunteers"
# Every area a church login can be given (church_areas.AREA_ORDER; the SQL lists the same eight).
KNOWN_AREAS = ("worship_media", "people_care", "giving_money", "kids_youth", "groups_classes", "messages_safety",
               "website_outreach", "office")
OVERSEE = "oversee_lanes"
TEXTS_AREAS = ("people_care", "office")
TEXTS_DUTIES = ("weekly_text", "first_guests")
REPLIES_AREAS = ("people_care", "office", "messages_safety")
REPLIES_DUTIES = ("church_email",)
MESSAGING_AREAS = ("messages_safety", "kids_youth")
MESSAGING_DUTIES = ("chat_rules",)
VOLUNTEER_AREAS = ("worship_media",)
# The columns the Text room reads (src/core/components/texting/types.ts SMS_SELECT).
SMS_SELECT = ("id,business_id,contact_id,phone_number,message,direction,status,telnyx_id,media_urls,created_at,"
              "read,sent_by")
LIST_LIMIT = 200
BINDINGS_LIMIT = 50
UNREAD_CAP = 99
IDS_PER_READ = 100

NOT_YOURS = ("Texts aren't open to this login. They're People & care's and the Office's; the owner or an Admin "
             "can open them in Logins & areas.")
VOLUNTEERS_ONLY = ("Texts here hold your volunteers' conversations. This one isn't a volunteer's: People & care "
                   "and the Office keep the rest.")
BUSY = "Texts couldn't be read just now. Try again in a minute."


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _uuid(value: Any, what: str = "business") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        raise HTTPException(400, f"That {what} isn't valid")


def _need(path: str) -> List[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(path)
    if not isinstance(rows, list):
        raise HTTPException(503, BUSY)
    return rows


# ─── Who the rule lets in ─────────────────────────────────────────────

def standing(business_id: str, user_id: Any) -> Optional[Dict[str, Any]]:
    """What the database's rule reads about this login here, or None when no
    rule stands in front of it: a business behind no church wall, or its
    owner. {admin, open (a seat with no area the church knows), areas,
    duties, seated}. A read that fails is a 503."""
    import chief_areas
    biz, uid = str(business_id), str(user_id or "")
    rows = _need(f"/businesses?id=eq.{_q(biz)}&select=id,type,owner_id&limit=1")
    if not rows:
        raise HTTPException(404, "business not found")
    if not chief_areas.walled_type(rows[0].get("type")) or (uid and str(rows[0].get("owner_id") or "") == uid):
        return None
    out: Dict[str, Any] = {"admin": False, "open": False, "areas": set(), "duties": set(), "seated": False}
    if not uid:
        return out
    seats = [s for s in _need(f"/business_users?business_id=eq.{_q(biz)}&user_id=eq.{_q(uid)}&status=eq.active"
                              "&select=role,areas,revoked_at&limit=5") if not s.get("revoked_at")]
    if not seats:
        return out
    out["seated"] = True
    for s in seats:
        picked = s.get("areas") if isinstance(s.get("areas"), list) else []
        known = {a for a in picked if a in KNOWN_AREAS}
        out["admin"] = out["admin"] or s.get("role") == "admin"
        out["open"] = out["open"] or not known
        out["areas"] |= known
    out["duties"] = {str(r.get("duty")) for r in _need(
        f"/church_duty_holders?business_id=eq.{_q(biz)}&user_id=eq.{_q(uid)}&select=duty&limit=200")}
    return out


def reach(st: Optional[Dict[str, Any]], areas: Iterable[str], duties: Iterable[str] = ()) -> bool:
    """church_area_reach, on a standing: True when the rule lets this login in."""
    if st is None:
        return True
    if not st["seated"]:
        return False
    return (st["admin"] or st["open"] or bool(st["areas"] & set(areas))
            or bool(st["duties"] & (set(duties) | {OVERSEE})))


def texts_open(st: Optional[Dict[str, Any]]) -> bool:
    return reach(st, TEXTS_AREAS, TEXTS_DUTIES)


def replies_open(st: Optional[Dict[str, Any]]) -> bool:
    return reach(st, REPLIES_AREAS, REPLIES_DUTIES)


# ─── The Texts routes' check ──────────────────────────────────────────

def texts_view(business_id: str, user: AuthedUser) -> str:
    """ALL or VOLUNTEERS for this login at this business, or a 403 naming
    whose the texts are. The area part only: a route asks for its seat level
    first (business_access.assert_access), as every Texts route already did."""
    st = standing(str(business_id), user.id)
    if texts_open(st):
        return ALL
    if st and st["areas"] & set(VOLUNTEER_AREAS):
        return VOLUNTEERS
    raise HTTPException(403, NOT_YOURS)


def view(business_id: str, user: AuthedUser, min_role: str = "viewer") -> str:
    """The seat level (business_access: 404 without one), then texts_view."""
    import business_access
    business_access.assert_access(str(business_id), user, min_role)
    return texts_view(business_id, user)


def chunks(ids: Iterable[str], n: int = IDS_PER_READ) -> List[List[str]]:
    ids = sorted(set(ids))
    return [ids[i:i + n] for i in range(0, len(ids), n)]


def volunteer_ids(business_id: str) -> Set[str]:
    """The people on the church's Sunday serving teams: the members of each
    team's group (serve_teams.group_id, group_members)."""
    biz = _q(business_id)
    teams = [str(t["group_id"]) for t in _need(f"/serve_teams?business_id=eq.{biz}&select=group_id&limit=200")
             if t.get("group_id")]
    out: Set[str] = set()
    for chunk in chunks(teams):
        for m in _need(f"/group_members?business_id=eq.{biz}&group_id=in.({','.join(_q(t) for t in chunk)})"
                       "&select=contact_id&limit=5000"):
            if m.get("contact_id"):
                out.add(str(m["contact_id"]))
    return out


def require(business_id: str, user: AuthedUser, *, contact_id: Optional[str] = None, whole: bool = False) -> str:
    """The check a Texts route makes after its seat check and before it
    reads or changes a text. A login with the whole church's texts passes.
    Worship & media pass for one of their volunteers' conversations
    (contact_id), and never for a room that's the whole church's (`whole`)
    or a number not tied to a person. Returns the login's view."""
    v = texts_view(business_id, user)
    if v == ALL:
        return v
    if whole or not contact_id or str(contact_id) not in volunteer_ids(business_id):
        raise HTTPException(403, VOLUNTEERS_ONLY)
    return v


# ─── A text that became a prayer or care request ─────────────────────
# Kevin, 2026-12-09: Worship & media see their volunteers' conversations,
# but any text that became a prayer or care request is hidden from them.
# "Add to prayer" in the Text room (text_room.add_prayer) is how a text
# becomes one, and it keeps the text's id on the request
# (ministry_care_requests.submission.sms_message_id), so the request names
# the text exactly. The database's rule keeps Worship & media out of every
# text already; their volunteers' texts reach them only through the server's
# Texts routes, which leave those out. The request's own words are never read here.

def prayer_texts(business_id: str, message_ids: Iterable[Any]) -> Set[str]:
    """Which of these texts a prayer or care request was made from. Asked only
    about the texts in hand, so no page of the church's requests is ever cut
    short; a read that fails is a 503, never "none of them"."""
    found: Set[str] = set()
    for chunk in chunks(str(i) for i in message_ids if i):
        for r in _need(f"/ministry_care_requests?business_id=eq.{_q(business_id)}"
                       f"&submission->>sms_message_id=in.({','.join(_q(i) for i in chunk)})"
                       f"&select=sms_message_id:submission->>sms_message_id&limit=1000"):
            if r.get("sms_message_id"):
                found.add(str(r["sms_message_id"]))
    return found


def shown(business_id: str, v: str, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The texts this view shows: every one for ALL; for VOLUNTEERS, none that became a prayer or care request."""
    if v == ALL or not messages:
        return list(messages)
    hidden = prayer_texts(business_id, [m.get("id") for m in messages])
    return [m for m in messages if str(m.get("id")) not in hidden]


def visible_unread(business_id: str, contact_ids: Iterable[str]) -> List[str]:
    """Worship & media's unread incoming texts from these people, leaving out any that became a prayer or care
    request: what their badge counts and what opening a conversation marks read."""
    unread: List[str] = []
    for chunk in chunks(str(c) for c in contact_ids if c):
        unread += [str(r["id"]) for r in _need(
            f"/sms_messages?business_id=eq.{_q(business_id)}&direction=eq.inbound&read=eq.false"
            f"&contact_id=in.({','.join(_q(c) for c in chunk)})&select=id&limit=1000") if r.get("id")]
    hidden = prayer_texts(business_id, unread)
    return [i for i in unread if i not in hidden]


# ─── The Texts list and its badge ─────────────────────────────────────

def _unread(biz: str, ids: Optional[Set[str]]) -> int:
    """Unread incoming texts: the business's (ids None), or only these people's, leaving out any that became a
    prayer or care request."""
    if ids is not None:
        return min(len(visible_unread(biz, ids)), UNREAD_CAP)
    n = sb_clients.sb_count_as_service(
        f"/sms_messages?business_id=eq.{_q(biz)}&direction=eq.inbound&read=eq.false&select=id")
    if n is None:
        raise HTTPException(503, BUSY)
    return min(n, UNREAD_CAP)


def texts_list(business_id: str, user: AuthedUser) -> Dict[str, Any]:
    biz = _uuid(business_id)
    v = view(biz, user)
    if v == ALL:
        messages = _need(f"/sms_messages?business_id=eq.{_q(biz)}&order=created_at.desc&limit={LIST_LIMIT}"
                         f"&select={SMS_SELECT}")
        bindings = _need(f"/sms_bindings?business_id=eq.{_q(biz)}&select=customer_phone,bound_at"
                         f"&order=bound_at.desc&limit={BINDINGS_LIMIT}")
        return {"view": v, "messages": messages, "bindings": bindings, "unread": _unread(biz, None)}
    ids = volunteer_ids(biz)
    messages: List[Dict[str, Any]] = []
    for chunk in chunks(ids):
        messages += _need(f"/sms_messages?business_id=eq.{_q(biz)}&contact_id=in.({','.join(_q(i) for i in chunk)})"
                          f"&order=created_at.desc&limit={LIST_LIMIT}&select={SMS_SELECT}")
    messages = shown(biz, v, messages)
    messages.sort(key=lambda m: str(m.get("created_at") or ""), reverse=True)
    return {"view": v, "messages": messages[:LIST_LIMIT], "bindings": [],
            "unread": _unread(biz, ids) if ids else 0}


@router.get("/sms/list/{business_id}")
def get_texts_list(business_id: str, user: AuthedUser = Depends(require_user)):
    """The Texts list, newest first (at most 200 texts and 50 keyword
    numbers), with the unread count the list holds. `view` says which:
    "all", or "volunteers" for Worship & media (no keyword numbers)."""
    return texts_list(business_id, user)


@router.get("/sms/unread/{business_id}")
def get_texts_unread(business_id: str, user: AuthedUser = Depends(require_user)):
    """The Texts badge: the unread incoming texts in this login's list (at most 99)."""
    biz = _uuid(business_id)
    v = view(biz, user)
    if v == ALL:
        return {"view": v, "unread": _unread(biz, None)}
    ids = volunteer_ids(biz)
    return {"view": v, "unread": _unread(biz, ids) if ids else 0}
