"""church_documents.py — Church documents: the bylaws, the policies, what the church signed.

Kevin, 2026-12-04, on the Church documents design (artifact
EPABofNuLStyP34qRoJPpC, M-17): "Not just a way to upload bylaws and policies;
make those important documents VISIBLE, so people can see them when they're
in the system." Then, with the upgraded library: "build it", with these
answers: Church documents under Office, replacing Files & policies; a team's
leaders see which of their people have read the team's policies, nothing
more; soft reminders, with a per-policy "must read before serving" for kids
and youth; a tick (name, version, time) for policies and volunteer
agreements, DocuSeal for outside contracts, employment and the covenant;
members see the bylaws, the statement of faith and the annual minutes; office
logins with the Office area can send for signature; samples drafted from
common church practice, marked not legal advice; the members app's Church
documents under More, with search.

    a DOCUMENT .... a kind (Governing, Policies, Agreements & contracts,
                    Board), a title, the office's "In short", who sees it,
                    what people are asked to do with it, where else it shows
                    up, whether a team must read it before serving, and its
                    review (every so many months, by a day, by whom)
    WHO SEES IT ... everyone ... the church's people in the members app, and
                                 every login
                    teams ...... the people on those serving teams (groups
                                 of kind team), and the office
                    staff ...... the office's logins only (Office & staff)
                    board ...... one board's members, and whoever sees every
                                 board in Board & minutes (the owner,
                                 admins, the Manager who keeps the meetings)
    a VERSION ..... a file (PDF or Word, kept in the private church-documents
                    bucket) or typed words (a sample, or written in the
                    app); the words read out of it (the in-app reader and
                    search); its headings (the contents); what changed; the
                    day it takes effect; the board decision that adopted it.
                    The version in effect is the newest whose day has come:
                    a version that starts January 1 asks nobody anything
                    before then
    a READ ........ someone said they've read a version: one of the church's
                    people (the members app) or a login (here); a tick, an
                    e-signature, or with a room request. A new version asks
                    again

Who: every login of the church opens the library and sees what its audience
allows (above). The owner, admins and a login whose areas include the Office
(church_areas; every staff login while Who sees what is off) add, change and
retire documents. Board-only documents follow Board & minutes' own wall
(church_board): the owner, admins, the Manager who keeps the meetings, and
that board's own members. Members never reach this router; the members app
reads through member_portal_documents.py with the same audience rules.

Files never leave through storage's front door: the bucket has no policy, so
the only way to a file is a link this module signs after the audience check,
good for minutes.

  GET    /church/documents/status?business_id=         {enabled, ready, manage}
  GET    /church/documents?business_id=                the library: documents, needs, tiles, history, choices
  GET    /church/documents/search?business_id=&q=      words across the documents this login may see
  GET    /church/documents/samples?business_id=        the samples to start from (church_document_samples.py)
  POST   /church/documents/from-sample                 {business_id, key}: a draft from a sample
  GET    /church/documents/{id}?business_id=&n=        one document, a version to read (n, else the one in
                                                       effect), its versions, who has read it
  POST   /church/documents                             {business_id, kind, title, ...} a draft
  PATCH  /church/documents/{id}                        {business_id, title?, kind?, short?, audience?,
                                                       audience_teams?, audience_board?, ask?, places?,
                                                       must_read?, chief_answers?, review_months?, review_by?,
                                                       reviewer?, status?}
  DELETE /church/documents/{id}?business_id=           a draft nobody has read
  POST   /church/documents/{id}/versions               multipart: business_id, file? | body?, what_changed?,
                                                       effective_on?
  PATCH  /church/documents/{id}/versions/{n}           {business_id, what_changed?, effective_on?,
                                                       adopted_decision?}
  POST   /church/documents/{id}/read                   {business_id}: this login has read the version in effect
  POST   /church/documents/{id}/reviewed               {business_id}: reviewed, nothing to change; the next
                                                       review is review_months on
  GET    /church/documents/for-place?business_id=&place=   the documents that show up at a place (room_requests,
                                                       role_course) this login may see, read or not
  POST   /church/documents/{id}/send-for-signature     {business_id, people?}: the office sends the version in
                                                       effect for e-signature (church_documents_sign.py)
  GET    /church/documents/for-rental?business_id=&booking_id=   a rental's agreements: what may go to the renter,
                                                       what was sent and signed
  POST   /church/documents/{id}/send-to-renter         {business_id, booking_id}: an agreement in effect to the
                                                       rental's renter, by email
  GET    /church/documents/{id}/signed-copy?business_id=&person=   one signed copy (a person, a login or a rental's
                                                       booking id) {url}

The church's PEOPLE (no login) see documents through church_open (on, or
owner for the platform owner's church): the members app
(member_portal_documents.py), a room request (member_asks.py), a role course
(church_role_courses.py), each with person_sees: in effect, and everyone, a
team they're on, or a board they sit on. Chief answers from the documents a
login may see (chief_church_documents.py).

Switched by CHURCH_DOCUMENTS: off | owner | on, on when unset (Kevin's push for every church at once, after
both SQL files; it was built dark at off). Railway is the rollback: owner = the platform owner's own churches,
off = nobody, set on both services.
Until supabase/APPLY-2026-12-05-church-documents.sql is applied the status
says ready false and every other route answers 503, never 500.
"""
from __future__ import annotations

import io
import logging
import os
import re
import uuid
import zipfile
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import quote
from xml.etree import ElementTree
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

import business_access
import sb_clients
from auth_supabase import AuthedUser, require_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/church/documents", tags=["church"])

BUCKET = "church-documents"
KINDS = ("governing", "policy", "agreement", "board")
AUDIENCES = ("everyone", "teams", "staff", "board")
ASKS = ("have", "read", "sign")
# Where a document shows up beyond its page. "rentals": an agreement the office sends renters from a rental
# booking (church_documents_sign; APPLY-2026-12-05-church-documents-rentals.sql). Only an agreement.
PLACES = ("room_requests", "role_course", "rentals")
PEOPLE_PLACES = ("room_requests", "role_course")      # where the church's people meet a document
STATUSES = ("draft", "in_effect", "retired")
KEEPERS = ("owner", "admin")
WRITERS = ("owner", "admin", "manager")       # Kevin, K7: Manager and up; a Member-level login only reads
OFFICE_AREA = "office"
MEETINGS = "meetings"                 # church_duties: the one who keeps every board's minutes

TITLE_MAX, SHORT_MAX, REVIEWER_MAX, CHANGED_MAX, NAME_MAX = 160, 2000, 120, 2000, 200
BODY_MAX = 400_000
TYPED_MAX = 200_000
FILE_MAX = 25 * 1024 * 1024
XML_MAX = 40 * 1024 * 1024
OUTLINE_MAX, HEADING_MAX = 60, 140
TEAMS_MAX = 40
LINK_TTL = 600                         # a file's link lasts ten minutes
REVIEW_SOON_DAYS = 60
SNIPPET = 170
SEARCH_MAX = 20

KIND_WORDS = {"governing": "Governing", "policy": "Policies", "agreement": "Agreements & contracts",
              "board": "Board"}
AUDIENCE_WORDS = {"everyone": "Everyone at church", "teams": "A team", "staff": "Office & staff",
                  "board": "Board only"}
AUDIENCE_ICON = {"everyone": "globe", "teams": "users", "staff": "lock", "board": "gavel"}
ASK_WORDS = {"have": "Just have it", "read": "Read it and say so", "sign": "Sign it"}
NOT_CHURCH = "Church documents are for churches"
NOT_YOURS = "Only the owner, an admin or a Manager with the Office area adds and changes the church's documents."
NOT_READY = "Church documents aren't set up on our side yet. Try again soon."
SCANNED = ("This PDF is a scan, so its words can't be read out yet. It opens as the file; "
           "search and Chief can't look inside it.")
FIELDS = ("id,business_id,kind,title,short,audience,audience_teams,audience_board,ask,places,must_read,"
          "chief_answers,review_months,review_by,reviewer,status,sample_key,created_by,created_at,updated_at")
VERSION_FIELDS = ("id,document_id,n,file_path,file_name,mime,size_bytes,pages,source,scanned,what_changed,"
                  "effective_on,adopted_decision,outline,created_by,created_at")
READ_FIELDS = "id,document_id,version_n,contact_id,user_id,name,how,at"


# ─── The switch ───────────────────────────────────────────────────────

def mode() -> str:
    m = (os.environ.get("CHURCH_DOCUMENTS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def open_to(user: Any) -> bool:
    """The switch, for this login: on, or (owner) the platform owner's own login."""
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        owner = (os.environ.get("PLATFORM_OWNER_EMAIL") or "kmjcreativesolution@gmail.com").strip().lower()
        return (getattr(user, "email", "") or "").strip().lower() == owner
    return False


def church_open(biz_id: Any) -> bool:
    """The switch, for this church: on, or (owner) the platform owner's own
    churches (member_asks.platform_church, as church_duties.church_open), so
    every login there can try it as the office, a viewer and a board member
    (Kevin, K1). An id that isn't one is a no."""
    m = mode()
    if m == "on":
        return True
    if m == "owner":
        import member_asks
        return member_asks.platform_church(biz_id)
    return False


def office_open(user: Any, biz_id: Any) -> bool:
    """What the routes follow: the login (open_to) or the church (church_open)."""
    return open_to(user) or church_open(biz_id)


# ─── Small things ─────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _plain(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _text(v: Any, most: int) -> str:
    """Words someone typed: kept as written (line breaks too), trimmed."""
    return str(v or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:most]


def _uuid(v: Any, what: str) -> str:
    try:
        return str(uuid.UUID(str(v)))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, f"That {what} isn't one we know.")


def _need(path: str) -> List[Dict[str, Any]]:
    """A read that must answer: a failed one (or the tables before their
    migration) is a 503, never an empty library."""
    rows = sb_clients.sb_get_as_service(path)
    if not isinstance(rows, list):
        raise HTTPException(503, "The church's documents couldn't be read just now. Try again.")
    return rows


def _all(path: str, key: str = "id", *, strict: bool = True) -> List[Dict[str, Any]]:
    """Every row a read matches, page by page past the project's 1,000-row
    limit. `path` has no limit or order of its own and selects `key` (unique
    within the filter). A page that fails is a 503, never a short list; with
    strict=False a first page that fails (a table before its migration) is
    no rows."""
    try:
        rows = sb_clients.sb_get_all_as_service(path, key=key, strict=strict)
    except sb_clients.PartialRead:
        raise HTTPException(503, "The church's documents couldn't be read just now. Try again.")
    return rows or []


def _count(path: str) -> int:
    """How many rows a read matches, counted by the database (no rows read,
    so no row limit). A count that can't be read is a 503, never a zero."""
    n = sb_clients.sb_count_as_service(path)
    if n is None:
        raise HTTPException(503, "The church's documents couldn't be read just now. Try again.")
    return n


def _saved(got: Any, what: str = "That didn't save. Try again.") -> Dict[str, Any]:
    if not isinstance(got, list) or not got:
        raise HTTPException(503, what)
    return got[0]


def _chunks(ids: Iterable[Any], n: int = 100) -> Iterable[List[str]]:
    ids = sorted({str(i) for i in ids if i})
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _tz(biz_id: str) -> ZoneInfo:
    try:
        import outside_calendar
        return ZoneInfo(outside_calendar.business_timezone(biz_id) or "UTC")
    except (ZoneInfoNotFoundError, ValueError, Exception):
        return ZoneInfo("UTC")


def _today(biz_id: str) -> date:
    return _now().astimezone(_tz(biz_id)).date()


def _day(v: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def day_words(d: Optional[date]) -> str:
    """'January 1, 2026'."""
    return f"{d:%B} {d.day}, {d.year}" if d else ""


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def _ready(biz_id: str) -> bool:
    """The three tables answer (one migration makes them)."""
    return isinstance(sb_clients.sb_get_as_service(
        f"/church_document_reads?business_id=eq.{_q(biz_id)}&select=id&limit=1"), list)


# ─── Who's asking ─────────────────────────────────────────────────────

def _business(biz_id: str) -> Dict[str, Any]:
    rows = _need(f"/businesses?id=eq.{_q(biz_id)}&select=id,name,type,owner_id,settings&limit=1")
    if not rows:
        raise HTTPException(404, "business not found")
    return rows[0]


def in_office(biz_id: str, uid: str, role: str) -> bool:
    """The owner and admins always; a staff login while Who sees what is
    off, or when its areas are the whole church or include the Office. A
    view that couldn't be read is a 503, never a yes."""
    if role in KEEPERS:
        return True
    import church_areas
    if church_areas.mode() != "on":
        return True
    view = church_areas.my_areas(biz_id, uid, role)
    if view is None:
        raise HTTPException(503, "Your areas couldn't be read just now. Try again.")
    areas = view.get("areas")
    return areas is None or OFFICE_AREA in (areas or [])


def _boards_seen(biz_id: str, user: AuthedUser, role: str) -> Tuple[bool, Set[str]]:
    """(sees every board, the boards this login sits on), by Board & minutes'
    own wall (church_board.sees_every_board, boards_of_login), so a change
    there follows here. A read that fails is a 503, never "no boards"."""
    import church_board
    every = church_board.sees_every_board(biz_id, user, role)
    return every, (set() if every else church_board.boards_of_login(biz_id, str(user.id)))


def _access(business_id: Any, user: AuthedUser, *, ready: bool = True) -> Dict[str, Any]:
    """The church and this login's standing. 404 when the switch is closed
    to them, they have no login here, or it isn't a church."""
    if mode() == "off":
        raise HTTPException(404, "Not Found")
    biz_id = _uuid(business_id, "church")
    if not office_open(user, biz_id):
        raise HTTPException(404, "Not Found")
    role = business_access.assert_access(biz_id, user, "viewer")
    biz = _business(biz_id)
    import church_follow_up as cfu
    if not cfu.is_church(biz):
        raise HTTPException(404, NOT_CHURCH)
    if ready and not _ready(biz_id):
        raise HTTPException(503, NOT_READY)
    office = in_office(biz_id, str(user.id), role)
    every_board, boards = _boards_seen(biz_id, user, role)
    return {"biz": biz, "role": role, "uid": str(user.id), "user": user, "office": office,
            "manage": office and role in WRITERS, "every_board": every_board, "boards": boards}


def _manages(me: Dict[str, Any]) -> None:
    if not me["manage"]:
        raise HTTPException(403, NOT_YOURS)


def login_sees(me: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    """Whether this login may see this document (and its files). Outside the
    office only what's in effect, a board's papers too (Kevin, K3: a board's
    drafts are the office's); a board's papers only to that board and the
    logins that see every board."""
    if not me["manage"] and doc.get("status") != "in_effect":
        return False
    if doc.get("audience") == "board":
        return me["every_board"] or str(doc.get("audience_board") or "") in me["boards"]
    return me["manage"] or doc.get("audience") in ("everyone", "staff", "teams")


# ─── The church's people (the members app, a room request, a role course) ─

def person_teams(biz_id: str, contact_id: str) -> Tuple[Set[str], Set[str]]:
    """(the serving teams this person is on, the ones they lead: a leader or
    a co-leader, group_members role leader)."""
    teams = {str(t["id"]) for t in teams_of(biz_id)}
    rows = _need(f"/group_members?business_id=eq.{_q(biz_id)}&contact_id=eq.{_q(contact_id)}"
                 "&select=group_id,role&limit=500")
    on = {str(r.get("group_id")) for r in rows if str(r.get("group_id")) in teams}
    leads = {str(r.get("group_id")) for r in rows if str(r.get("group_id")) in teams and r.get("role") == "leader"}
    return on, leads


def person_boards(biz_id: str, contact_id: str) -> Set[str]:
    """The boards this person sits on (Board & minutes, an active member row
    with their name on the roll); none before its tables exist. A failed
    read shows fewer documents, never more."""
    rows = sb_clients.sb_get_as_service(
        f"/church_board_members?business_id=eq.{_q(biz_id)}&contact_id=eq.{_q(contact_id)}&active=eq.true"
        "&select=board_id&limit=100")
    return {str(r["board_id"]) for r in rows if r.get("board_id")} if isinstance(rows, list) else set()


def person_reads(biz_id: str, current: Dict[str, int], *, contact_id: Optional[str] = None,
                 user_id: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """One person's read of each document's version in effect ({document id:
    n}): {document id: their read}. Only their own reads are read."""
    if not current or not (contact_id or user_id):
        return {}
    who = f"contact_id=eq.{_q(contact_id)}" if contact_id else f"user_id=eq.{_q(user_id)}"
    out: Dict[str, Dict[str, Any]] = {}
    for ids in _chunks(current):
        for r in _all(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=in.({','.join(ids)})"
                      f"&{who}&select={READ_FIELDS}"):
            did = str(r.get("document_id"))
            if current.get(did) == int(r.get("version_n") or 0):
                out[did] = r
    return out


def person_sees(doc: Dict[str, Any], teams: Set[str], boards: Set[str]) -> bool:
    """Whether one of the church's people sees a document: only in effect;
    everyone at church; a team's document when they're on one of its teams;
    a board's when they sit on it. The office's own papers never."""
    if doc.get("status") != "in_effect":
        return False
    aud = doc.get("audience")
    if aud == "everyone":
        return True
    if aud == "teams":
        return bool(teams & {str(t) for t in doc.get("audience_teams") or []})
    if aud == "board":
        return str(doc.get("audience_board") or "") in boards
    return False


def record_read(biz_id: str, doc_id: str, n: int, *, name: str, how: str,
                contact_id: Optional[str] = None, user_id: Optional[str] = None, at: Optional[str] = None) -> None:
    """Someone has read (or signed) version n. Once per person per version:
    a tick said twice keeps the first; an e-signature replaces a tick, since
    the signed copy is the stronger record. `at`: when they e-signed, for a
    signature filed late (church_documents_sign.signed_unfiled)."""
    if how not in ("tick", "esign", "room_request") or not (contact_id or user_id):
        raise HTTPException(400, "That read isn't one we keep.")
    who = "contact_id" if contact_id else "user_id"
    row = {"business_id": biz_id, "document_id": str(doc_id), "version_n": int(n), "name": (_plain(name) or "Someone")[:120],
           "how": how, who: str(contact_id or user_id)}
    if how == "esign":
        row["at"] = at or _iso(_now())
    got = sb_clients.sb_post_as_service(
        f"/church_document_reads?on_conflict=document_id,version_n,{who}", row,
        prefer=("resolution=merge-duplicates,return=representation" if how == "esign"
                else "resolution=ignore-duplicates,return=representation"))
    if got is None:
        raise HTTPException(503, "That didn't save. Try again.")


def twin_read(biz: Dict[str, Any], doc_id: str, n: int, *, contact_email: str = "",
              login_email: str = "") -> Optional[Dict[str, Any]]:
    """One person, two ways in (the review's N8): someone on the roll who is
    also a login, by the same email on their record and their sign-in. On an
    Everyone document the read they gave one way counts the other way too,
    so they're counted once. None when there's no such read."""
    biz_id = str(biz["id"])
    if contact_email:
        import church_board
        em = contact_email.strip().lower()
        if not biz.get("owner_id"):
            # The members app's church row has no owner_id, and the pastor is a login too (the review's S1).
            got = _need(f"/businesses?id=eq.{_q(biz_id)}&select=id,owner_id&limit=1")
            biz = {**biz, "owner_id": (got[0] if got else {}).get("owner_id")}
        uids = [u for u, e in church_board._seat_emails(biz).items() if e and e == em]
        if not uids:
            return None
        rows = _need(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(doc_id)}"
                     f"&version_n=eq.{int(n)}&user_id=in.({','.join(_q(u) for u in uids)})&select={READ_FIELDS}&limit=1")
        return rows[0] if rows else None
    if login_email and "@" in login_email:
        em = login_email.strip().lower()
        like = em.replace("*", "")
        cids = [str(c["id"]) for c in _need(f"/contacts?business_id=eq.{_q(biz_id)}&email=ilike.{_q(like)}"
                                             "&select=id,email&limit=20")
                if str(c.get("email") or "").strip().lower() == em]
        if not cids:
            return None
        rows = _need(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(doc_id)}"
                     f"&version_n=eq.{int(n)}&contact_id=in.({','.join(cids)})&select={READ_FIELDS}&limit=1")
        return rows[0] if rows else None
    return None


def login_email(me: Dict[str, Any]) -> str:
    return str(getattr(me.get("user"), "email", "") or "").strip().lower()


def for_place(biz_id: str, place: str, *, contact_id: Optional[str] = None, contact_email: str = "",
              me: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The documents in effect that show up at a place (with every room
    request, in a role's course) and that this person (a contact) or this
    login may see: [{id, title, short, kind, n, pages, read_at, how}], read_at
    being when they said they'd read the version in effect (None: not yet).
    A contact who is also a login (contact_email) and read an Everyone
    document in the office has read it here too (N8), so it isn't asked
    again or counted twice."""
    if place not in PEOPLE_PLACES:
        return []
    docs = [d for d in documents_of(biz_id) if d.get("status") == "in_effect" and place in (d.get("places") or [])]
    if contact_id:
        teams, _ = person_teams(biz_id, contact_id)
        boards = person_boards(biz_id, contact_id)
        docs = [d for d in docs if person_sees(d, teams, boards)]
    elif me is not None:
        docs = [d for d in docs if login_sees(me, d)]
    else:
        docs = [d for d in docs if d.get("audience") == "everyone"]
    if not docs:
        return []
    ids = [str(d["id"]) for d in docs]
    today = _today(biz_id)
    versions = versions_of(biz_id, ids)
    now_n = currents(versions, today)
    reads = person_reads(biz_id, now_n, contact_id=contact_id,
                         user_id=None if contact_id or me is None else me["uid"])
    out: List[Dict[str, Any]] = []
    for d in docs:
        did = str(d["id"])
        if did not in now_n:
            continue
        current = next(v for v in versions if str(v.get("document_id")) == did and int(v.get("n") or 0) == now_n[did])
        mine = reads.get(did)
        if not mine and contact_id and "@" in contact_email and d.get("audience") == "everyone":
            mine = twin_read({"id": biz_id}, did, now_n[did], contact_email=contact_email)
        out.append({"id": did, "title": d.get("title") or "", "short": d.get("short") or "", "kind": d.get("kind"),
                    "n": now_n[did], "pages": current.get("pages"), "read_at": (mine or {}).get("at"),
                    "how": (mine or {}).get("how")})
    return out


def unread_at(docs: List[Dict[str, Any]], agreed: Iterable[Any]) -> List[Dict[str, Any]]:
    """Of a place's documents (for_place), the ones still to read that the
    person didn't tick "we've read it and agree" for."""
    said = {str(a) for a in agreed or []}
    return [d for d in docs if not d.get("read_at") and d["id"] not in said]


# ─── Reading the words out of a file ──────────────────────────────────

def _is_heading(line: str) -> bool:
    """A line read from a file that looks like a heading: ARTICLE IV,
    Section 2, '3.1 Quorum' (eight words or fewer), or ALL CAPS."""
    s = line.strip()
    if not s or len(s) > HEADING_MAX or s.endswith((".", ",", ";", ":")) and not s[:1].isdigit():
        return False
    if s.startswith("#"):
        return True
    if s.isupper() and len(s) >= 3 and any(c.isalpha() for c in s):
        return True
    low = s.lower()
    if re.match(r"^(article|section|part|chapter)\s+[\divxlc]+\b", low):
        return True
    return bool(re.match(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+[A-Z][^.]{1,80}$", s)) and len(s.split()) <= 8


def outline_of(body: str, *, marked: bool = False) -> List[str]:
    """The document's headings, in order: in typed words (marked) only the
    '# ' lines; in words read from a file also the lines that look like
    headings (ARTICLE IV, 2. Duty to disclose, ALL CAPS)."""
    out: List[str] = []
    for line in (body or "").replace("\f", "\n").split("\n"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            h = s.lstrip("#").strip()
        elif not marked and _is_heading(s):
            h = s
        else:
            continue
        h = _plain(h)[:HEADING_MAX]
        if h and h not in out:
            out.append(h)
        if len(out) >= OUTLINE_MAX:
            break
    return out


# ─── A PDF's words, shaped for reading ────────────────────────────────
# A PDF hands back its words a printed line at a time: no blank line between paragraphs, no mark on a heading, a
# sentence cut wherever the page ran out of width. Read as it came, the office's reader ran every line into one
# wall of text and the members app made every printed line its own paragraph (Kevin, 2026-12-06: the bylaws
# "looks mashed together"). reflow rebuilds the shape the way typed words carry it: a part's heading on a '# '
# line, a sub-heading on a '## ' line, each paragraph and numbered item on one line, a blank line between, a
# bullet as '- '. Only for reading (reading_of): what's kept is the file and the words as read from it.

_ROMAN = re.compile(r"^([IVXLC]{1,6})\.\s+\S")
_LETTER = re.compile(r"^([A-Z])\.\s+\S")
_MARKS = "•▪◦‣⁃"      # the bullets a PDF prints, Symbol font's too
_PDF_BULLET = re.compile(f"^(?:[-*]\\s+|[{_MARKS}]\\s*)(?=\\S)")
_ITEM = re.compile(f"^(?:\\d{{1,2}}[.)](?:\\s+|(?=[A-Z]))|[a-z][.)]\\s+|\\([\\w]{{1,3}}\\)\\s*|[-*]\\s+|[{_MARKS}]\\s*)\\S")
_ENDS = (".", "!", "?", ":", ";", ")", "\"", "”")
_SENTENCE = (".", "!", "?", ":")
_FFFD_POSSESSIVE = re.compile("(?<=[A-Za-z])�(?=s\\b)")       # 'Board�s': a curly quote the PDF lost


def _ends_clause(s: str) -> bool:
    return s.endswith((".", ",", ";"))


def _caps(s: str) -> bool:
    """An ALL CAPS heading ('BYLAWS', 'CHURCH OFFICERS'), never a bracketed '(NASB)' or a lone 'KJV'."""
    letters = sum(c.isalpha() for c in s)
    return s[:1].isalpha() and s.isupper() and (letters >= 5 or len(s.split()) >= 2 and letters >= 3)


def _pdf_starts_part(s: str) -> bool:
    return bool(_ROMAN.match(s) or _LETTER.match(s) or re.match(r"^(article|section)\s+[\divxlc]+\b", s.lower()))


def _pdf_heading(s: str, nxt: str) -> bool:
    """A printed line that heads a part: ALL CAPS, ARTICLE/Section n, 'IV. Officers', 'A. Core Values:', or a short
    numbered title ('2. Deacons:') that a paragraph follows."""
    if len(s) > 90 or _ends_clause(s) and not s.endswith(":"):
        return False
    if re.match(r"^(article|section|part|chapter)\s+[\divxlc]+\b", s.lower()) or _caps(s):
        return True
    if (_ROMAN.match(s) or _LETTER.match(s)) and len(s.split()) <= 10:
        return True
    return bool(re.match(r"^\d{1,2}\.\s*[A-Z]", s)) and len(s.split()) <= 6 and bool(nxt) \
        and not _ITEM.match(nxt) and not _pdf_starts_part(nxt) and len(nxt) > len(s)


def reflow(body: str) -> str:
    """A PDF's words with their paragraphs, headings ('# ' a part, '## ' within one), numbered items and bullets
    rebuilt. Page breaks (form feeds) are kept, moved to the end of a paragraph that runs over the page."""
    text = _FFFD_POSSESSIVE.sub("’", body or "")
    pages = [[ln.strip() for ln in pg.split("\n")] for pg in text.split("\f")]
    widths = sorted(len(ln) for pg in pages for ln in pg if len(ln) >= 20)
    full = 0.8 * widths[int(len(widths) * 0.9) - 1] if len(widths) >= 5 else 10 ** 6    # a printed line that's full
    out: List[List[str]] = [[]]                 # blocks, page by page
    para: List[str] = []
    prev = ""                                   # the printed line before, "" after a blank line or a heading
    page_due = 0                                # page breaks waiting for the paragraph they cut to end
    letter = ""                                 # the last 'A.'-style letter seen: 'I.' after 'H.' is a letter

    def close() -> None:
        nonlocal para, page_due
        if para:
            joined = para[0]
            for line in para[1:]:
                joined += line if re.search(r"[a-z]-$", joined) and line[:1].islower() else f" {line}"
            out[-1].append(_PDF_BULLET.sub("- ", joined, count=1))
            para = []
        while page_due:
            out.append([])
            page_due -= 1

    def level(s: str) -> str:
        """'# ' for a part (ALL CAPS, ARTICLE, 'IV.'), '## ' for what's inside one ('A.', '2.', 'Preamble'). A lone
        I, V or X is a letter only right after the letter before it ('H.' then 'I.'); C and L are always letters."""
        nonlocal letter
        lt = _LETTER.match(s)
        if lt and (lt.group(1) not in "IVX" or letter and ord(lt.group(1)) == ord(letter) + 1):
            letter = lt.group(1)
            return "## "
        if _ROMAN.match(s) or re.match(r"^(article|part|chapter)\s", s.lower()) or _caps(s):
            letter = ""                         # a new part starts its letters again
            return "# "
        return "## "

    for pi, lines in enumerate(pages):
        if pi:
            if para and prev and len(prev) >= full and not _ends_clause(prev):
                page_due += 1                   # the paragraph carries on over the page
            else:
                close()
                out.append([])
                prev = ""
        for i, s in enumerate(lines):
            if not s:
                close()
                prev = ""
                continue
            nxt = next((x for x in lines[i + 1:] if x), "") or next(
                (x for pg in pages[pi + 1:] for x in pg if x), "")          # the next page's first line
            if s.startswith("#"):
                close()
                hashes = len(s) - len(s.lstrip("#"))
                out[-1].append("#" * min(hashes, 2) + " " + s.lstrip("#").strip())
                prev = ""
                continue
            titled = (len(s.split()) <= 6 and len(s) <= 50 and s[:1].isupper() and not _ends_clause(s)
                      and nxt[:1].isupper() and not _ITEM.match(s))       # 'Preamble', 'About God'
            heading = _pdf_heading(s, nxt) or titled
            # A new block: after a blank line or a heading, at a numbered item or a part, after a printed line that
            # stopped short and finished its sentence (a short line mid-sentence is a wrap before a long word), or
            # at a heading after a finished sentence.
            ended = prev.endswith(_ENDS) or len(prev) < 0.5 * full
            starts = (not para or not prev or bool(_ITEM.match(s)) or _pdf_starts_part(s) or _caps(s)
                      or len(prev) < full and ended and not (s[:1].islower() and not prev.endswith(_SENTENCE[:3]))
                      or heading and prev.endswith(_SENTENCE))
            if starts and heading:
                close()
                out[-1].append(level(s) + s)
                prev = ""
                continue
            if starts:
                close()
            if _LETTER.match(s) and not para:
                level(s)                        # a lettered paragraph still counts in the letters' run
            para.append(s)
            prev = s
    close()

    def page_text(blocks: List[str]) -> str:
        joined = ""
        for k, b in enumerate(blocks):
            if k:
                joined += "\n" if b.startswith("- ") and blocks[k - 1].startswith("- ") else "\n\n"
            joined += b
        return joined
    return "\f".join(page_text(pg) for pg in out)


def reading_of(body: str, source: str, outline: Iterable[Any] = ()) -> Tuple[str, List[str], str]:
    """(the words to show, their outline, how to read them) for one version. A PDF's words come reflowed and are
    read as marked from then on: their headings are their '#' lines and nothing else, and their outline is the
    parts ('# ') when there are headings inside them too (the library's Contents, the members app's jumps). Every
    other version is shown as it is."""
    if source != "pdf" or not (body or "").strip():
        return body or "", [str(h) for h in outline or []], source
    shaped = reflow(body)
    heads = outline_of(shaped, marked=True)
    parts = outline_of("\n".join(ln for ln in shaped.replace("\f", "\n").split("\n") if ln.startswith("# ")),
                       marked=True)
    return shaped, (parts if parts and len(parts) < len(heads) else heads) or [str(h) for h in outline or []], "typed"


def pdf_words(raw: bytes) -> Tuple[str, int, bool]:
    """(the words, page by page with a form feed between pages; how many
    pages; whether it reads as a scan). A PDF that won't open is a 400."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:  # noqa: BLE001
                raise HTTPException(400, "That PDF has a password. Save a copy without one and try again.")
        pages = []
        for p in reader.pages:
            try:
                pages.append((p.extract_text() or "").strip())
            except Exception:  # noqa: BLE001 — one bad page doesn't lose the rest
                pages.append("")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That PDF couldn't be opened. Try saving it again, or as Word.")
    text = "\f".join(re.sub(r"[ \t]+\n", "\n", pg) for pg in pages)[:BODY_MAX]
    letters = sum(1 for c in text if c.isalpha())
    scanned = bool(pages) and letters < 40 * len(pages)
    return text, len(pages), scanned


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_words(raw: bytes) -> str:
    """The words of a Word file (.docx), headings marked '# ' and list items
    '- ', paragraphs a blank line apart. Read from word/document.xml with
    the standard library: no macros run, no DOCTYPE is accepted, and a file
    that unzips past 40 MB is refused."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > XML_MAX:
                raise HTTPException(400, "That Word file is too large to read. Save it as a PDF and try again.")
            xml = z.read(info)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "That Word file couldn't be opened. Save it again as .docx, or as a PDF.")
    if b"<!DOCTYPE" in xml[:4096].upper() or b"<!ENTITY" in xml.upper():
        raise HTTPException(400, "That Word file couldn't be read. Save it as a PDF and try again.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise HTTPException(400, "That Word file couldn't be read. Save it as a PDF and try again.")
    lines: List[str] = []
    for p in root.iter(f"{_W}p"):
        words = "".join(t.text or "" for t in p.iter(f"{_W}t")).strip()
        if not words:
            continue
        style = ""
        ppr = p.find(f"{_W}pPr")
        if ppr is not None:
            st = ppr.find(f"{_W}pStyle")
            style = (st.get(f"{_W}val") or "") if st is not None else ""
            listed = ppr.find(f"{_W}numPr") is not None
        else:
            listed = False
        low = style.lower()
        if low.startswith("heading") or low in ("title", "subtitle"):
            lines.append(f"# {_plain(words)}")
        elif listed or low.startswith("list"):
            lines.append(f"- {words}")
        else:
            lines.append(words)
    return "\n\n".join(lines)[:BODY_MAX]


def read_file(name: str, raw: bytes) -> Dict[str, Any]:
    """What a version keeps of an uploaded file, judged from its bytes and
    not from what the browser said: a PDF or a Word file (.docx), up to
    25 MB. Anything else is a 400 in words."""
    if not raw:
        raise HTTPException(400, "That file is empty.")
    if len(raw) > FILE_MAX:
        raise HTTPException(413, "That file is too large. Choose one under 25 MB.")
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    if raw[:5] == b"%PDF-":
        body, pages, scanned = pdf_words(raw)
        return {"mime": "application/pdf", "ext": "pdf", "source": "pdf", "body": body, "pages": pages,
                "scanned": scanned}
    if raw[:4] == b"PK\x03\x04" and ext in ("docx", ""):
        body = docx_words(raw)
        return {"mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "ext": "docx",
                "source": "docx", "body": body, "pages": None, "scanned": False}
    if ext == "doc":
        raise HTTPException(400, "That's an older Word file. Save it as .docx or as a PDF and try again.")
    raise HTTPException(400, "Choose a PDF or a Word file (.docx).")


def _display_name(name: Any, ext: str) -> str:
    base = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", " ", str(name or "")).strip().rsplit("/", 1)[-1]
    base = _plain(base)[:NAME_MAX]
    return base or f"document.{ext}"


# ─── Storage ──────────────────────────────────────────────────────────

def _storage_url(path: str) -> str:
    return f"{(os.environ.get('SUPABASE_URL') or '').rstrip('/')}/storage/v1/object/{BUCKET}/{path}"


def storage_put(path: str, data: bytes, media: str) -> Tuple[bool, int, str]:
    import httpx
    import storage_links
    try:
        r = httpx.post(_storage_url(path), headers={**storage_links.service_headers(), "Content-Type": media},
                       content=data, timeout=90)
        return r.is_success, r.status_code, r.text[:300]
    except Exception:  # noqa: BLE001
        logger.warning("church documents: upload failed", exc_info=True)
        return False, 0, ""


def storage_drop(path: str) -> None:
    import httpx
    import storage_links
    try:
        httpx.request("DELETE", _storage_url(path), headers=storage_links.service_headers(), timeout=15)
    except Exception:  # noqa: BLE001
        logger.info("church documents: file delete skipped", exc_info=True)


def file_key(biz_id: str, doc_id: str, path: Any) -> bool:
    """True only for a path this module could have made for this document."""
    import storage_links
    biz = storage_links.canonical_business_id(biz_id)
    if not biz or not isinstance(path, str):
        return False
    head = f"{biz}/{doc_id}/"
    return path.startswith(head) and bool(re.fullmatch(r"\d{1,3}-(signed-)?[0-9a-f]{32}\.(pdf|docx)", path[len(head):]))


def links(biz_id: str, doc_id: str, v: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The file's two links (to view, to download), signed for minutes, or
    None when the version is typed words."""
    path = v.get("file_path")
    if not path or not file_key(biz_id, doc_id, path):
        return None
    import storage_links
    name = v.get("file_name") or f"document.{str(path).rsplit('.', 1)[-1]}"
    return {"name": name, "mime": v.get("mime") or "", "size": int(v.get("size_bytes") or 0),
            "view_url": storage_links.signed_url_sync(BUCKET, path, ttl=LINK_TTL),
            "download_url": storage_links.signed_url_sync(BUCKET, path, ttl=LINK_TTL, download_as=name)}


# ─── Reading the rows ─────────────────────────────────────────────────

def documents_of(biz_id: str) -> List[Dict[str, Any]]:
    rows = _all(f"/church_documents?business_id=eq.{_q(biz_id)}&select={FIELDS}")
    rows.sort(key=lambda d: (str(d.get("created_at") or ""), str(d.get("id"))))
    return rows


def _document(me: Dict[str, Any], doc_id: Any) -> Dict[str, Any]:
    """One document of this church this login may see; any other reads as
    missing."""
    did = _uuid(doc_id, "document")
    rows = _need(f"/church_documents?id=eq.{_q(did)}&business_id=eq.{_q(me['biz']['id'])}&select={FIELDS}&limit=1")
    if not rows or not login_sees(me, rows[0]):
        raise HTTPException(404, "That document isn't here.")
    return rows[0]


def versions_of(biz_id: str, doc_ids: Iterable[str], *, body: bool = False) -> List[Dict[str, Any]]:
    """The documents' versions, newest first within each document."""
    out: List[Dict[str, Any]] = []
    fields = VERSION_FIELDS + (",body" if body else "")
    for ids in _chunks(doc_ids):
        out += _all(f"/church_document_versions?business_id=eq.{_q(biz_id)}&document_id=in.({','.join(ids)})"
                    f"&select={fields}")
    out.sort(key=lambda v: (str(v.get("document_id")), -int(v.get("n") or 0)))
    return out


def reads_of(biz_id: str, current: Dict[str, int]) -> List[Dict[str, Any]]:
    """Every read of each document's version in effect ({document id: n}),
    newest first: only what's counted is read, page by page."""
    out: List[Dict[str, Any]] = []
    for ids in _chunks(current):
        ns = ",".join(str(n) for n in sorted({int(current[i]) for i in ids}))
        rows = _all(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=in.({','.join(ids)})"
                    f"&version_n=in.({ns})&select={READ_FIELDS}")
        out += [r for r in rows if current.get(str(r.get("document_id"))) == int(r.get("version_n") or 0)]
    out.sort(key=lambda r: (str(r.get("at") or ""), str(r.get("id") or "")), reverse=True)
    return out


def read_count(biz_id: str, doc_id: str, n: int) -> int:
    """How many have read one version (an "everyone" document's number)."""
    return _count(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(doc_id)}"
                  f"&version_n=eq.{int(n)}&select=id")


def newest_reads(biz_id: str, doc_id: str, n: int, most: int = 200) -> List[Dict[str, Any]]:
    """The newest reads of one version (the names an "everyone" document shows the office)."""
    return _need(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(doc_id)}"
                 f"&version_n=eq.{int(n)}&select={READ_FIELDS}&order=at.desc&limit={int(most)}")


def currents(versions: List[Dict[str, Any]], today: date) -> Dict[str, int]:
    """{document id: the number of its version in effect}, for the documents that have one."""
    by_doc: Dict[str, List[Dict[str, Any]]] = {}
    for v in versions:
        by_doc.setdefault(str(v.get("document_id")), []).append(v)
    out: Dict[str, int] = {}
    for did, vs in by_doc.items():
        now, _ = in_effect(vs, today)
        if now:
            out[did] = int(now["n"])
    return out


def in_effect(versions: List[Dict[str, Any]], today: date) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(the version in effect: the newest whose day has come; the next one
    waiting for its day), from one document's versions. A version with no
    day is a draft (Kevin, K6: it waits until someone puts it in effect),
    and counts as neither."""
    now, coming = None, None
    for v in sorted(versions, key=lambda x: -int(x.get("n") or 0)):
        d = _day(v.get("effective_on"))
        if d is None:
            continue
        if d <= today:
            now = v
            break
        coming = v
    return now, coming


def draft_of(versions: List[Dict[str, Any]], current: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The newest version still a draft (no day), newer than the one in effect."""
    top = int(current["n"]) if current else 0
    drafts = [v for v in versions if not v.get("effective_on") and int(v.get("n") or 0) > top]
    return max(drafts, key=lambda v: int(v.get("n") or 0)) if drafts else None


def readable(versions: List[Dict[str, Any]], today: date) -> List[Dict[str, Any]]:
    """The versions someone outside the office may read: the one in effect
    and older ones, never one still to start or a draft (Kevin, K2)."""
    return [v for v in versions if (_day(v.get("effective_on")) or date.max) <= today]


def teams_of(biz_id: str) -> List[Dict[str, Any]]:
    """The church's serving teams (groups of kind team), by name."""
    return _need(f"/groups?business_id=eq.{_q(biz_id)}&kind=eq.team&active=eq.true&select=id,name&order=name.asc&limit=500")


def _team_names(biz_id: str, ids: List[str]) -> List[Dict[str, str]]:
    """The names of teams a document still names that are no longer active."""
    if not ids:
        return []
    rows = _need(f"/groups?business_id=eq.{_q(biz_id)}&id=in.({','.join(_q(i) for i in ids[:TEAMS_MAX])})"
                 "&select=id,name&limit=50")
    named = {str(r["id"]): r.get("name") or "A team" for r in rows}
    return [{"id": i, "name": named.get(i, "A team")} for i in ids]


def boards_of(biz_id: str) -> List[Dict[str, Any]]:
    rows = sb_clients.sb_get_as_service(f"/church_boards?business_id=eq.{_q(biz_id)}&archived=eq.false"
                                        "&select=id,name&order=sort.asc,created_at.asc&limit=100")
    return rows if isinstance(rows, list) else []


def _names(biz_id: str, ids: Iterable[Any]) -> Dict[str, str]:
    got: Dict[str, str] = {}
    for chunk in _chunks(ids):
        for c in _need(f"/contacts?business_id=eq.{_q(biz_id)}&id=in.({','.join(chunk)})&select=id,name&limit=200"):
            if _plain(c.get("name")):
                got[str(c["id"])] = _plain(c.get("name"))
    return got


def login_names(biz: Dict[str, Any]) -> Dict[str, str]:
    """Each login's name as the office knows it: uid → name."""
    import church_duties as cd
    biz_id = str(biz["id"])
    try:
        names = cd._names(biz_id, biz, cd._seats(biz_id))
    except HTTPException:
        return {}
    return {str(k): _plain(v) for k, v in (names or {}).items() if _plain(v) and "@" not in str(v)}


def expected_readers(biz: Dict[str, Any], docs: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Who each document asks to read it, by document id: a team's people
    (group_members), a board's members, or the office's logins. Everyone at
    church asks no list (it's counted, not chased). A document to sign leaves
    out anyone under 18 by their birthday (under_18)."""
    biz_id = str(biz["id"])
    team_ids = {str(t) for d in docs if d.get("audience") == "teams" for t in (d.get("audience_teams") or [])}
    board_ids = {str(d["audience_board"]) for d in docs if d.get("audience") == "board" and d.get("audience_board")}
    members: List[Dict[str, Any]] = []
    for gid in sorted(team_ids):                       # group_members has no id: page each team by person
        members += _all(f"/group_members?business_id=eq.{_q(biz_id)}&group_id=eq.{_q(gid)}"
                        "&select=group_id,contact_id,role", key="contact_id")
    board_rows: List[Dict[str, Any]] = []
    for ids in _chunks(board_ids):
        board_rows += _all(f"/church_board_members?business_id=eq.{_q(biz_id)}&board_id=in.({','.join(ids)})"
                           "&active=eq.true&select=id,board_id,contact_id,user_id,name", strict=False)
    names = _names(biz_id, [m.get("contact_id") for m in members] + [b.get("contact_id") for b in board_rows])

    staff: List[Dict[str, Any]] = []
    if any(d.get("audience") == "staff" for d in docs):
        logins = login_names(biz)
        seats = _need(f"/business_users?business_id=eq.{_q(biz_id)}&status=eq.active&select=user_id&limit=500")
        uids = [str(s["user_id"]) for s in seats if s.get("user_id")]
        owner = str(biz.get("owner_id") or "")
        if owner and owner not in uids:
            uids.insert(0, owner)
        staff = [{"user_id": u, "contact_id": None, "name": logins.get(u) or "An office login"} for u in uids]
    out: Dict[str, List[Dict[str, Any]]] = {}
    for d in docs:
        did, aud = str(d["id"]), d.get("audience")
        people: List[Dict[str, Any]] = []
        if aud == "teams":
            want = {str(t) for t in d.get("audience_teams") or []}
            seen: Set[str] = set()
            for m in members:
                cid = str(m.get("contact_id") or "")
                if str(m.get("group_id")) in want and cid and cid not in seen and cid in names:
                    seen.add(cid)
                    people.append({"contact_id": cid, "user_id": None, "name": names[cid]})
        elif aud == "board":
            for b in board_rows:
                if str(b.get("board_id")) == str(d.get("audience_board")):
                    cid = str(b.get("contact_id") or "") or None
                    people.append({"contact_id": cid, "user_id": str(b.get("user_id") or "") or None,
                                   "name": names.get(cid or "") or _plain(b.get("name")) or "A member"})
        elif aud == "staff":
            people = [dict(p) for p in staff]
        people.sort(key=lambda p: p["name"].lower())
        out[did] = people
    signing = [str(d["id"]) for d in docs if d.get("ask") == "sign"]
    ids = {p["contact_id"] for did in signing for p in out.get(did, []) if p.get("contact_id")}
    young = under_18(biz_id, ids) if ids else set()
    for did in signing:                     # someone under 18 never signs, so a document to sign never lists them
        out[did] = [p for p in out[did] if p.get("contact_id") not in young]
    return out


def under_18(biz_id: str, contact_ids: Iterable[Any]) -> Set[str]:
    """The contacts under 18 by the birthday on their record. Kevin (M-17 K2): nothing they do counts as signing,
    so a document to sign doesn't ask them: they're not on the office's Still to sign list or in its counts, and
    the office's Send for signature never reaches them. No birthday on record isn't under 18 here: the office
    has no youth space to go by."""
    import member_spaces as msp
    out: Set[str] = set()
    for chunk in _chunks(contact_ids):
        for c in _need(f"/contacts?business_id=eq.{_q(biz_id)}&id=in.({','.join(chunk)})&select=id,birthdate&limit=200"):
            a = msp.age(c)
            if a is not None and a < msp.ADULT_AGE:
                out.add(str(c["id"]))
    return out


def _read_by(reads: List[Dict[str, Any]], person: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    for r in reads:
        if person.get("contact_id") and str(r.get("contact_id") or "") == person["contact_id"]:
            return r
        if person.get("user_id") and str(r.get("user_id") or "") == person["user_id"]:
            return r
    return None


def read_state(doc: Dict[str, Any], current: Optional[Dict[str, Any]], reads: List[Dict[str, Any]],
               expected: List[Dict[str, Any]], total: Optional[int] = None) -> Dict[str, Any]:
    """Who has read the version in effect, and who still hasn't: {asked,
    n, read, of, done: [...], waiting: [...]}. `of` is None for Everyone at
    church (counted, not chased): its number is `total`, counted by the
    database, and `reads` only its newest names."""
    n = int(current.get("n")) if current else None
    mine = [r for r in reads if str(r.get("document_id")) == str(doc["id"]) and n and int(r.get("version_n") or 0) == n]
    asked = doc.get("ask") in ("read", "sign") and current is not None
    if doc.get("audience") == "everyone" or not expected:
        return {"asked": asked, "n": n, "read": total if total is not None else len(mine),
                "of": None if doc.get("audience") == "everyone" else 0,
                "done": [{"name": r.get("name") or "Someone", "at": r.get("at"), "how": r.get("how")} for r in mine[:200]],
                "waiting": []}
    done, waiting = [], []
    for p in expected:
        r = _read_by(mine, p)
        if r:
            done.append({"name": p["name"], "at": r.get("at"), "how": r.get("how"), "contact_id": p.get("contact_id"),
                         "user_id": p.get("user_id")})
        else:
            waiting.append({"name": p["name"], "contact_id": p.get("contact_id"), "user_id": p.get("user_id")})
    return {"asked": asked, "n": n, "read": len(done), "of": len(expected), "done": done, "waiting": waiting}


def _decisions(biz_id: str, ids: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """Board decisions by id, each with its board's name, in the words a
    version's 'adopted by' line says."""
    got: Dict[str, Dict[str, Any]] = {}
    rows: List[Dict[str, Any]] = []
    for chunk in _chunks(ids):
        r = sb_clients.sb_get_as_service(
            f"/church_board_decisions?business_id=eq.{_q(biz_id)}&id=in.({','.join(chunk)})"
            "&select=id,board_id,motion,votes_for,votes_against,votes_abstain,result,decided_on&limit=200")
        rows += r if isinstance(r, list) else []
    boards = {str(b["id"]): b.get("name") or "The board" for b in boards_of(biz_id)} if rows else {}
    for d in rows:
        board = boards.get(str(d.get("board_id")), "The board")
        vote = f"{int(d.get('votes_for') or 0)} to {int(d.get('votes_against') or 0)}"
        got[str(d["id"])] = {"id": str(d["id"]), "board": board, "vote": vote, "result": d.get("result"),
                             "day": d.get("decided_on"), "motion": _plain(d.get("motion"))[:300],
                             "words": f"{board} · {vote} · {day_words(_day(d.get('decided_on')))}".strip(" ·")}
    return got


# ─── The shape the app reads ──────────────────────────────────────────

def _version_view(v: Dict[str, Any], current_n: Optional[int], coming_n: Optional[int],
                  decisions: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    n = int(v.get("n") or 0)
    return {"n": n, "effective_on": v.get("effective_on"), "effective_words": day_words(_day(v.get("effective_on"))),
            "what_changed": v.get("what_changed") or "", "file_name": v.get("file_name") or "",
            "mime": v.get("mime") or "", "size": int(v.get("size_bytes") or 0), "pages": v.get("pages"),
            "source": v.get("source") or "typed", "scanned": bool(v.get("scanned")),
            "outline": list(v.get("outline") or [])[:OUTLINE_MAX], "created_at": v.get("created_at"),
            "adopted": decisions.get(str(v.get("adopted_decision") or "")), "current": n == current_n,
            "coming": n == coming_n, "draft": not v.get("effective_on")}


_YEARS = {1: "every year", 2: "every two years", 3: "every three years", 4: "every four years", 5: "every five years"}


def _every(months: Optional[int]) -> str:
    """How often a document is reviewed, in words: every year, every two years, every 18 months."""
    if not months:
        return ""
    m = int(months)
    return _YEARS.get(m // 12, f"every {m // 12} years") if m % 12 == 0 else f"every {m} months"


def _review(doc: Dict[str, Any], today: date) -> Dict[str, Any]:
    by = _day(doc.get("review_by"))
    months = doc.get("review_months")
    every = _every(months)
    if not by:
        return {"by": None, "words": "", "every": every, "months": months or None, "soon": False, "overdue": False,
                "who": doc.get("reviewer") or ""}
    days = (by - today).days
    return {"by": by.isoformat(), "every": every, "months": months or None, "who": doc.get("reviewer") or "",
            "soon": 0 <= days <= REVIEW_SOON_DAYS, "overdue": days < 0,
            "words": (f"Review was due {day_words(by)}" if days < 0 else f"Review due {day_words(by)}")}


def card(doc: Dict[str, Any], versions: List[Dict[str, Any]], reads: List[Dict[str, Any]],
         expected: List[Dict[str, Any]], today: date, team_names: Dict[str, str],
         board_names: Dict[str, str], total: Optional[int] = None, *, full: bool = True) -> Dict[str, Any]:
    """One document as the library's shelves show it. Outside the office
    (full=False) a version still to start is only its day."""
    current, coming = in_effect(versions, today)
    aud = doc.get("audience") or "staff"
    if aud == "teams":
        names = [team_names[str(t)] for t in doc.get("audience_teams") or [] if str(t) in team_names]
        aud_words = " & ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "") or "A team"
    elif aud == "board":
        aud_words = board_names.get(str(doc.get("audience_board") or ""), "A board") + " only"
    else:
        aud_words = AUDIENCE_WORDS[aud]
    if doc.get("status") == "draft":
        meta = f"Version {max(int(v.get('n') or 0) for v in versions)} · a draft" if versions else "A draft, no file yet"
    elif current:
        d = _day(current.get("effective_on"))
        meta = f"Version {current['n']}" + (f" · in effect {day_words(d)}" if d else "")
    elif coming:
        meta = (f"Version {coming['n']} · in effect {day_words(_day(coming.get('effective_on')))}" if full
                else f"Takes effect {day_words(_day(coming.get('effective_on')))}")
    else:
        meta = "No file yet"
    return {
        "id": str(doc["id"]), "kind": doc.get("kind"), "title": doc.get("title") or "", "short": doc.get("short") or "",
        "status": doc.get("status"), "audience": aud, "audience_words": aud_words, "audience_icon": AUDIENCE_ICON[aud],
        "audience_teams": [str(t) for t in doc.get("audience_teams") or []],
        "audience_board": str(doc.get("audience_board") or "") or None,
        "ask": doc.get("ask"), "places": list(doc.get("places") or []), "must_read": bool(doc.get("must_read")),
        "chief_answers": doc.get("chief_answers") is not False, "sample_key": doc.get("sample_key"),
        "meta": meta, "versions": len(versions) if full else len(readable(versions, today)),
        "version": ({"n": int(current["n"]), "effective_on": current.get("effective_on"),
                     "source": current.get("source"), "pages": current.get("pages"),
                     "outline": list(current.get("outline") or [])[:8], "what_changed": current.get("what_changed") or ""}
                    if current else None),
        "coming": ({"n": int(coming["n"]), "effective_on": coming.get("effective_on"),
                    "effective_words": day_words(_day(coming.get("effective_on")))} if coming and full else None),
        "reads": {k: v for k, v in read_state(doc, current, reads, expected, total).items()
                  if k in ("asked", "n", "read", "of")},
        "review": _review(doc, today), "updated_at": doc.get("updated_at"),
    }


def history(cards: List[Dict[str, Any]], versions: List[Dict[str, Any]], decisions: Dict[str, Dict[str, Any]],
            docs: Dict[str, Dict[str, Any]], today: date, *, full: bool = True) -> List[Dict[str, Any]]:
    """How the church came to govern this way: each version of a governing
    document or a policy that has a day, with the vote that adopted it, and
    the next review. Oldest first, the last eight."""
    out: List[Dict[str, Any]] = []
    for v in versions:
        doc = docs.get(str(v.get("document_id")))
        d = _day(v.get("effective_on"))
        if not doc or not d or doc.get("kind") not in ("governing", "policy") or doc.get("status") == "draft":
            continue
        if d > today and not full:
            continue
        n = int(v.get("n") or 0)
        title = doc.get("title") or ""
        what = f"{title}, version {n}" if n > 1 else f"{title} adopted"
        dec = decisions.get(str(v.get("adopted_decision") or ""))
        sub = dec["words"] if dec else (f"In effect {day_words(d)}" if d > today else day_words(d))
        out.append({"day": d.isoformat(), "year": str(d.year), "title": what, "sub": sub, "kind": doc.get("kind"),
                    "doc_id": str(doc["id"]), "n": n, "next": d > today})
    out.sort(key=lambda h: h["day"])
    out = out[-8:]
    if out:
        last = max(range(len(out)), key=lambda i: (not out[i]["next"], out[i]["day"]))
        out[last]["now"] = True
    due = sorted((c for c in cards if c["status"] == "in_effect" and c["review"]["by"]), key=lambda c: c["review"]["by"])
    if due:
        c = due[0]
        when = f"{'was due' if c['review']['overdue'] else 'by'} {day_words(_day(c['review']['by']))}"
        out.append({"day": c["review"]["by"], "year": "Next", "title": f"{c['title']} review",
                    "sub": " · ".join(x for x in (c["review"]["who"], when) if x),
                    "kind": "next", "doc_id": c["id"], "n": None, "next": True, "review": True})
    return out


def needs(cards: List[Dict[str, Any]], states: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What needs the office: a review due within two months (or past), and
    a document people were asked to read that some haven't."""
    out: List[Dict[str, Any]] = []
    for c in cards:
        if c["status"] != "in_effect":
            continue
        rv = c["review"]
        if rv["by"] and (rv["soon"] or rv["overdue"]):
            out.append({"kind": "review", "doc_id": c["id"], "title": c["title"],
                        "line": (f"{c['title']} was due for its review on {day_words(_day(rv['by']))}." if rv["overdue"]
                                 else f"{c['title']} is due for its review by {day_words(_day(rv['by']))}."),
                        "sub": rv["who"] or "", "urgent": rv["overdue"], "day": rv["by"]})
    for c in cards:
        st = states.get(c["id"]) or {}
        if c["status"] != "in_effect" or not st.get("asked") or not st.get("waiting"):
            continue
        k = len(st["waiting"])
        who = st["waiting"][0]["name"] if k == 1 else f"{k} people"
        did = "signed" if c["ask"] == "sign" else "read"
        out.append({"kind": "read", "doc_id": c["id"], "title": c["title"],
                    "line": f"{who} {'hasn’t' if k == 1 else 'haven’t'} {did} the {c['title']}.",
                    "sub": ("They must read it before serving." if c["must_read"] else f"{c['audience_words']}"),
                    "urgent": bool(c["must_read"]), "day": None, "count": k})
    out.sort(key=lambda x: (not x["urgent"], x["kind"] != "review", x.get("day") or ""))
    return out[:6]


def library(me: Dict[str, Any]) -> Dict[str, Any]:
    biz = me["biz"]
    biz_id = str(biz["id"])
    today = _today(biz_id)
    docs = [d for d in documents_of(biz_id) if login_sees(me, d)]
    ids = [str(d["id"]) for d in docs]
    versions = versions_of(biz_id, ids) if ids else []
    now_n = currents(versions, today)
    everyone = {str(d["id"]) for d in docs if d.get("audience") == "everyone"}
    reads = reads_of(biz_id, {k: v for k, v in now_n.items() if k not in everyone})
    counts = {did: read_count(biz_id, did, now_n[did]) for did in everyone if did in now_n}
    teams = teams_of(biz_id)
    boards = boards_of(biz_id)
    team_names = {str(t["id"]): t.get("name") or "A team" for t in teams}
    board_names = {str(b["id"]): b.get("name") or "A board" for b in boards}
    expected = expected_readers(biz, docs) if docs else {}
    by_doc: Dict[str, List[Dict[str, Any]]] = {}
    for v in versions:
        by_doc.setdefault(str(v["document_id"]), []).append(v)
    cards, states = [], {}
    for d in docs:
        vs = by_doc.get(str(d["id"]), [])
        c = card(d, vs, reads, expected.get(str(d["id"]), []), today, team_names, board_names,
                 counts.get(str(d["id"])), full=me["manage"])
        cards.append(c)
        current, _ = in_effect(vs, today)
        states[c["id"]] = read_state(d, current, reads, expected.get(str(d["id"]), []), counts.get(str(d["id"])))
    decisions = _decisions(biz_id, [v.get("adopted_decision") for v in versions if v.get("adopted_decision")])
    year0 = datetime(today.year, 1, 1, tzinfo=_tz(biz_id))
    reads_year = sum(_count(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=in.({','.join(chunk)})"
                            f"&at=gte.{_q(_iso(year0))}&select=id") for chunk in _chunks(ids))
    live = [c for c in cards if c["status"] == "in_effect"]
    return {
        "church": biz.get("name") or "",
        "me": {"manage": me["manage"], "role": me["role"]},
        "documents": cards,
        "needs": needs(cards, states) if me["manage"] else [],
        "tiles": {"documents": len(live), "everyone": sum(1 for c in live if c["audience"] == "everyone"),
                  "reads_year": reads_year,
                  "agreements": sum(1 for c in live if c["kind"] == "agreement")},
        "history": history(cards, versions, decisions, {str(d["id"]): d for d in docs}, today, full=me["manage"]),
        "choices": {"teams": [{"id": str(t["id"]), "name": t.get("name") or ""} for t in teams],
                    "boards": [{"id": str(b["id"]), "name": b.get("name") or ""} for b in boards]
                    if me["every_board"] else [{"id": str(b["id"]), "name": b.get("name") or ""}
                                                for b in boards if str(b["id"]) in me["boards"]]},
        "today": today.isoformat(),
    }


def _at(v: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def detail(me: Dict[str, Any], doc_id: Any, n: Any = None) -> Dict[str, Any]:
    """One document: the version to read (n, else the one in effect), its
    file's links, its versions, and who has read the version in effect."""
    biz = me["biz"]
    biz_id = str(biz["id"])
    doc = _document(me, doc_id)
    did = str(doc["id"])
    today = _today(biz_id)
    every_version = versions_of(biz_id, [did])
    current, coming = in_effect(every_version, today)
    # Outside the office: the version in effect and older ones, never one
    # still to start or a draft (Kevin, K2); any other number isn't here.
    versions = every_version if me["manage"] else readable(every_version, today)
    want = None
    if n not in (None, ""):
        try:
            want = int(n)
        except (TypeError, ValueError):
            raise HTTPException(400, "That version isn't one we know.")
    if want:
        shown = next((v for v in versions if int(v.get("n") or 0) == want), None)
    elif me["manage"]:
        shown = current or coming or (versions[0] if versions else None)
    else:
        shown = current
    if want and not shown:
        raise HTTPException(404, "That version isn't here.")
    draft = draft_of(every_version, current) if me["manage"] and doc.get("status") != "draft" else None
    body = ""
    if shown:
        got = _need(f"/church_document_versions?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(did)}"
                    f"&n=eq.{int(shown['n'])}&select=body&limit=1")
        body = (got[0].get("body") if got else "") or ""
    # A PDF's words come shaped for reading (reflow): its source stays "pdf", its outline is the reflowed headings.
    body, shown_outline, _ = reading_of(body, (shown or {}).get("source") or "typed", (shown or {}).get("outline") or [])
    if shown and shown.get("source") == "pdf" and body.strip():
        _keep_outline(biz_id, shown, shown_outline)
    total: Optional[int] = None
    if current and doc.get("audience") == "everyone":
        total = read_count(biz_id, did, int(current["n"]))
        reads = newest_reads(biz_id, did, int(current["n"]))
        if not any(str(r.get("user_id") or "") == me["uid"] for r in reads):
            reads += _need(f"/church_document_reads?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(did)}"
                           f"&version_n=eq.{int(current['n'])}&user_id=eq.{_q(me['uid'])}&select={READ_FIELDS}&limit=1")
    else:
        reads = reads_of(biz_id, {did: int(current["n"])}) if current else []
    teams = {str(t["id"]): t.get("name") or "A team" for t in teams_of(biz_id)}
    boards = {str(b["id"]): b.get("name") or "A board" for b in boards_of(biz_id)}
    expected = expected_readers(biz, [doc]).get(did, [])
    sent: Optional[Dict[str, Any]] = None
    if doc.get("ask") == "sign" and current:
        import church_documents_sign as cds
        try:
            asked_rows = cds.asked_rows(biz_id, did, int(current["n"]))
        except HTTPException:
            asked_rows = []
        reads = reads + cds.signed_unfiled(biz_id, did, int(current["n"]), asked_rows, reads)   # S2
        sent = cds.statuses(asked_rows)
    state = read_state(doc, current, reads, expected, total)
    decisions = _decisions(biz_id, [v.get("adopted_decision") for v in versions if v.get("adopted_decision")])
    mine = next((r for r in reads if current and int(r.get("version_n") or 0) == int(current["n"])
                 and str(r.get("user_id") or "") == me["uid"]), None)
    if not mine and current and doc.get("audience") == "everyone":
        mine = twin_read(biz, did, int(current["n"]), login_email=login_email(me))
    c = card(doc, every_version, reads, expected, today, teams, boards, total, full=me["manage"])
    gone = [t for t in c["audience_teams"] if t not in teams] if me["manage"] else []
    if sent is not None and me["manage"]:
        for p in state.get("waiting") or []:
            p["sent"] = sent.get(cds.key_of(p))
    return {
        "document": c,
        "reading": ({"n": int(shown["n"]), "body": body, "outline": shown_outline,
                     "source": shown.get("source") or "typed", "scanned": bool(shown.get("scanned")),
                     "scanned_words": SCANNED if shown.get("scanned") else "", "pages": shown.get("pages"),
                     "sample_note": _sample_note() if shown.get("source") == "sample" else "",
                     "file": links(biz_id, did, shown), "current": bool(current) and int(shown["n"]) == int(current["n"]),
                     "draft": not shown.get("effective_on"),
                     "effective_words": day_words(_day(shown.get("effective_on"))),
                     "what_changed": shown.get("what_changed") or ""} if shown else None),
        "versions": [_version_view(v, int(current["n"]) if current else None, int(coming["n"]) if coming else None,
                                   decisions) for v in versions],
        "reads": state if me["manage"] else {k: state[k] for k in ("asked", "n", "read", "of")},
        "audience": {"teams": [{"id": t, "name": teams[t]} for t in c["audience_teams"] if t in teams],
                     "archived": _team_names(biz_id, gone),
                     "board": ({"id": c["audience_board"], "name": boards.get(c["audience_board"], "A board")}
                               if c["audience_board"] else None)},
        "draft": ({"n": int(draft["n"]), "created_at": draft.get("created_at"),
                   "what_changed": draft.get("what_changed") or ""} if draft else None),
        "until": (day_words(_day(coming.get("effective_on"))) if coming and not current else ""),
        "today": today.isoformat(),
        "me": {"manage": me["manage"], "read_at": (mine or {}).get("at"), "how": (mine or {}).get("how"),
               "may_read": bool(current) and doc.get("status") == "in_effect" and asked_of(me, doc, expected)},
    }


# ─── Search: words across the documents this login may see ────────────

def _words(q: str) -> List[str]:
    ws = [w for w in re.findall(r"[\w'’-]+", (q or "").lower()) if len(w) >= 2]
    stop = {"the", "a", "an", "of", "to", "our", "we", "is", "are", "what", "does", "do", "say", "about", "and",
            "for", "on", "in", "it", "can", "who", "how", "many", "much", "any", "policy", "says"}
    keep = [w for w in ws if w not in stop]
    return (keep or ws)[:6]


_BULLET = re.compile(r"^\s*(?:[-*•]\s+)")


def _snippet(body: str, words: List[str], *, marked: bool = False) -> Tuple[str, str]:
    """(the passage that holds the most of the words asked, in plain words,
    the heading it falls under). The passage is the body line itself (a
    list item without its dash), widened to the line after it when it is
    short and cut around the words when it is long; it never runs into the
    next part. A body line wins over a heading that merely names the words;
    a heading is the answer only when nothing under it says them, and then
    the passage is the first line under it. In marked words (typed, or a PDF's
    reflowed) only a '#' line is a heading."""
    lines = body.replace("\f", "\n").split("\n")
    best: Optional[Tuple[int, int, str]] = None      # (words found, line, its heading)
    heading_hit: Optional[Tuple[int, str]] = None
    section = ""
    heads: Set[int] = set()
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        low_line = s.lower()
        if s.startswith("#") or not marked and _is_heading(s):
            heads.add(idx)
            section = _plain(s.lstrip("#"))[:HEADING_MAX]
            if heading_hit is None and any(w in low_line for w in words):
                heading_hit = (idx, section)
            continue
        k = sum(1 for w in words if w in low_line)
        if k and (best is None or k > best[0]):
            best = (k, idx, section)
            if k == len(words):
                break

    def body_line(at: int) -> Optional[int]:
        for n in range(at, len(lines)):
            st = lines[n].strip()
            if not st:
                continue
            if n in heads or st.startswith("#") or not marked and _is_heading(st):
                return None
            return n
        return None

    if best is not None:
        at, section = best[1], best[2]
    elif heading_hit is not None:
        found = body_line(heading_hit[0] + 1)
        if found is None:
            return "", heading_hit[1]
        at, section = found, heading_hit[1]
    else:
        return "", ""
    text = _plain(_BULLET.sub("", lines[at]))
    nxt = body_line(at + 1)
    if len(text) < SNIPPET // 2 and nxt is not None:
        text = f"{text} {_plain(_BULLET.sub('', lines[nxt]))}"
    if len(text) > SNIPPET:
        low = text.lower()
        first = min((low.find(w) for w in words if low.find(w) >= 0), default=0)
        lo = max(0, first - SNIPPET // 3)
        cut = text[lo:lo + SNIPPET]
        if lo > 0:
            cut = "…" + cut.split(" ", 1)[-1]
        if lo + SNIPPET < len(text):
            cut = cut.rsplit(" ", 1)[0] + "…"
        text = cut
    return text, section


def search(me: Dict[str, Any], q: str, *, chief: bool = False,
           sees: Optional[Any] = None) -> Dict[str, Any]:
    """The passages that hold every word asked, in the version in effect of
    each document in effect this login may see (Chief only where the
    document lets it answer). A draft or a retired document the office may
    see is found by its title and In short, never quoted as what the church
    says. `sees` replaces the login's wall for one of the church's people
    (the members app passes person_sees with their teams and boards)."""
    biz_id = str(me["biz"]["id"])
    words = _words(q)
    if not words:
        return {"q": _plain(q)[:120], "hits": []}
    today = _today(biz_id)
    wall = sees if sees is not None else (lambda d: login_sees(me, d))
    docs = {str(d["id"]): d for d in documents_of(biz_id) if wall(d)
            and (not chief or (d.get("chief_answers") is not False and d.get("status") == "in_effect"))}
    if not docs:
        return {"q": _plain(q)[:120], "hits": []}
    versions = versions_of(biz_id, list(docs))
    current: Dict[str, int] = {}
    since: Dict[str, str] = {}
    for did, d in docs.items():
        if d.get("status") != "in_effect":
            continue
        now, _ = in_effect([v for v in versions if str(v["document_id"]) == did], today)
        if now:
            current[did] = int(now["n"])
            since[did] = day_words(_day(now.get("effective_on")))
    hits: List[Dict[str, Any]] = []
    filt = "".join(f"&body=ilike.{_q('*' + w.replace('*', '') + '*')}" for w in words)
    # Only the versions in effect are read, grouped by their number: older versions holding the same words can never
    # crowd the current one out of the page (the review's N3).
    by_n: Dict[int, List[str]] = {}
    for did, n in current.items():
        by_n.setdefault(n, []).append(did)
    for n, dids in sorted(by_n.items()):
        for ids in _chunks(dids):
            rows = _need(f"/church_document_versions?business_id=eq.{_q(biz_id)}&document_id=in.({','.join(ids)})"
                         f"&n=eq.{int(n)}{filt}&select=document_id,n,body,source&order=document_id.asc&limit=200")
            hits += _passages(rows, current, docs, since, words)
    low = [w for w in words]
    office = sees is None and bool(me.get("manage"))
    for did, d in docs.items():
        if did in {h["doc_id"] for h in hits}:
            continue
        if did not in current and not office:
            continue        # nothing in effect yet: outside the office, a coming version's In short isn't shown (N2)
        hay = f"{d.get('title') or ''} {d.get('short') or ''}".lower()
        if all(w in hay for w in low):
            hits.append({"doc_id": did, "title": d.get("title") or "", "kind": d.get("kind"),
                         "n": current.get(did), "snippet": _plain(d.get("short"))[:SNIPPET * 2], "section": "",
                         "since": since.get(did, "")})
    return {"q": _plain(q)[:120], "hits": hits[:SEARCH_MAX]}


def _passages(rows: List[Dict[str, Any]], current: Dict[str, int], docs: Dict[str, Dict[str, Any]],
              since: Dict[str, str], words: List[str]) -> List[Dict[str, Any]]:
    """A passage from each version in effect that holds the words."""
    hits: List[Dict[str, Any]] = []
    for r in rows:
        did = str(r["document_id"])
        if current.get(did) != int(r.get("n") or 0):
            continue
        body, _, _ = reading_of(r.get("body") or "", r.get("source") or "typed")
        text, section = _snippet(body, words, marked=r.get("source") == "pdf")
        d = docs[did]
        hits.append({"doc_id": did, "title": d.get("title") or "", "kind": d.get("kind"), "n": int(r["n"]),
                     "snippet": text, "section": section, "since": since.get(did, "")})
    return hits


# ─── Writing ──────────────────────────────────────────────────────────

def _teams_ok(biz_id: str, raw: Any, kept: Iterable[Any] = ()) -> List[str]:
    """The teams a document is for: the church's serving teams, and any the
    document already had (a team archived since stays until the office
    unticks it, so it never locks Settings). Only a new unknown id is
    refused."""
    if not isinstance(raw, list):
        raise HTTPException(400, "Choose the teams that see it.")
    ids = list(dict.fromkeys(_uuid(t, "team") for t in raw))[:TEAMS_MAX]
    known = {str(t["id"]) for t in teams_of(biz_id)} | {str(k) for k in kept or []}
    if any(t not in known for t in ids):
        raise HTTPException(400, "One of those teams isn't this church's.")
    return ids


def _board_ok(me: Dict[str, Any], raw: Any) -> str:
    bid = _uuid(raw, "board")
    if bid not in {str(b["id"]) for b in boards_of(str(me["biz"]["id"]))}:
        raise HTTPException(400, "That board isn't this church's.")
    if not (me["every_board"] or bid in me["boards"]):
        raise HTTPException(403, "Only that board's members, the owner or an admin file its documents.")
    return bid


def clean_fields(me: Dict[str, Any], body: Dict[str, Any], doc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The fields a create or a change may set, checked. A document's
    audience is checked as a whole (teams need teams, a board needs its
    board)."""
    biz_id = str(me["biz"]["id"])
    out: Dict[str, Any] = {}
    if "title" in body:
        t = _plain(body.get("title"))[:TITLE_MAX]
        if not t:
            raise HTTPException(400, "Give the document a title.")
        out["title"] = t
    if "kind" in body:
        if body.get("kind") not in KINDS:
            raise HTTPException(400, "Choose what kind of document it is.")
        out["kind"] = body["kind"]
    if "short" in body:
        out["short"] = _text(body.get("short"), SHORT_MAX)
    if "ask" in body:
        if body.get("ask") not in ASKS:
            raise HTTPException(400, "Choose what people are asked to do with it.")
        out["ask"] = body["ask"]
    if "places" in body:
        places = body.get("places") or []
        if not isinstance(places, list) or any(p not in PLACES for p in places):
            raise HTTPException(400, "Choose where else it shows up.")
        out["places"] = list(dict.fromkeys(places))
    # Only an agreement goes to renters: its kind as saved, or as it's being changed to.
    kind = out.get("kind") or (doc or {}).get("kind") or body.get("kind")
    places_now = out.get("places") if "places" in out else list((doc or {}).get("places") or [])
    if "rentals" in places_now and kind != "agreement":
        raise HTTPException(400, "Only an agreement goes to renters.")
    for flag in ("must_read", "chief_answers"):
        if flag in body:
            out[flag] = bool(body.get(flag))
    if "review_months" in body:
        m = body.get("review_months")
        if m in (None, "", 0):
            out["review_months"] = None
        else:
            try:
                m = int(m)
            except (TypeError, ValueError):
                raise HTTPException(400, "Enter how often it's reviewed in months.")
            if not 1 <= m <= 120:
                raise HTTPException(400, "Enter how often it's reviewed, from 1 to 120 months.")
            out["review_months"] = m
    if "review_by" in body:
        raw = body.get("review_by")
        if raw in (None, ""):
            out["review_by"] = None
        else:
            d = _day(raw)
            if not d:
                raise HTTPException(400, "Enter the review day as a date.")
            out["review_by"] = d.isoformat()
    if "reviewer" in body:
        out["reviewer"] = _plain(body.get("reviewer"))[:REVIEWER_MAX]
    if "status" in body:
        if body.get("status") not in STATUSES:
            raise HTTPException(400, "That isn't a state a document can be in.")
        if body["status"] == "draft" and doc is not None and doc.get("status") != "draft":
            raise HTTPException(400, "A document that's been in effect stays on the record: retire it instead.")
        out["status"] = body["status"]
    aud = body.get("audience", (doc or {}).get("audience", "staff"))
    if "audience" in body or "audience_teams" in body or "audience_board" in body:
        if aud not in AUDIENCES:
            raise HTTPException(400, "Choose who sees it.")
        out["audience"] = aud
        out["audience_teams"] = _teams_ok(biz_id, body.get("audience_teams", (doc or {}).get("audience_teams") or []),
                                          (doc or {}).get("audience_teams") or []) if aud == "teams" else []
        if aud == "teams" and not out["audience_teams"]:
            raise HTTPException(400, "Choose the teams that see it.")
        out["audience_board"] = _board_ok(me, body.get("audience_board", (doc or {}).get("audience_board"))) \
            if aud == "board" else None
    kind = out.get("kind", (doc or {}).get("kind"))
    if kind == "board" and out.get("audience", (doc or {}).get("audience")) not in ("board", "everyone", "staff"):
        raise HTTPException(400, "A board's papers are seen by the board, the office or everyone.")
    must = out.get("must_read", (doc or {}).get("must_read"))
    if must and out.get("audience", (doc or {}).get("audience")) != "teams":
        out["must_read"] = False
    return out


def create(me: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    _manages(me)
    biz_id = str(me["biz"]["id"])
    if "title" not in body or "kind" not in body:
        raise HTTPException(400, "Give the document a title and a kind.")
    fields = clean_fields(me, {**body, "audience": body.get("audience") or "staff"})
    fields.pop("status", None)
    if body.get("sample_key"):
        fields["sample_key"] = _plain(body.get("sample_key"))[:60]
    row = _saved(sb_clients.sb_post_as_service("/church_documents", {
        "business_id": biz_id, **fields, "status": "draft", "created_by": me["uid"]}))
    return {"id": str(row["id"]), **detail(me, row["id"])}


def change(me: Dict[str, Any], doc_id: Any, body: Dict[str, Any]) -> Dict[str, Any]:
    _manages(me)
    doc = _document(me, doc_id)
    fields = clean_fields(me, body, doc)
    biz_id = str(me["biz"]["id"])
    undated: List[Dict[str, Any]] = []
    if fields.get("status") == "in_effect":
        have = versions_of(biz_id, [str(doc["id"])])
        if not have:
            raise HTTPException(400, "Add the file or the words first, then put it in effect.")
        if doc.get("status") == "draft":
            undated = [v for v in have if not v.get("effective_on")]
    start = _today(biz_id)
    if undated and body.get("effective_on") not in (None, ""):
        start = _day(body.get("effective_on"))
        if not start:
            raise HTTPException(400, "Enter the day it takes effect as a date.")
    months = fields.get("review_months", doc.get("review_months"))
    if months and "review_by" not in fields and not doc.get("review_by") and \
            (fields.get("status", doc.get("status")) == "in_effect"):
        fields["review_by"] = _add_months(_today(biz_id), int(months)).isoformat()
    if not fields:
        return detail(me, doc["id"])
    fields["updated_at"] = _iso(_now())
    _saved(sb_clients.sb_patch_as_service(
        f"/church_documents?id=eq.{_q(doc['id'])}&business_id=eq.{_q(biz_id)}", fields))
    if undated:
        # Its words take effect today, the day it went in effect, not the day they were typed.
        _saved(sb_clients.sb_patch_as_service(
            f"/church_document_versions?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(doc['id'])}"
            f"&effective_on=is.null", {"effective_on": start.isoformat()}))
    return detail(me, doc["id"])


def remove(me: Dict[str, Any], doc_id: Any) -> Dict[str, Any]:
    """A draft nobody has read goes, with its files. Anything else is
    retired, never deleted: its history is the church's record."""
    _manages(me)
    doc = _document(me, doc_id)
    biz_id = str(me["biz"]["id"])
    if doc.get("status") != "draft" or _count(f"/church_document_reads?business_id=eq.{_q(biz_id)}"
                                              f"&document_id=eq.{_q(doc['id'])}&select=id"):
        raise HTTPException(400, "A document that's been in effect is retired, not deleted, so its record stays.")
    paths = [v.get("file_path") for v in versions_of(biz_id, [str(doc["id"])]) if v.get("file_path")]
    if not sb_clients.sb_delete_as_service(f"/church_documents?id=eq.{_q(doc['id'])}&business_id=eq.{_q(biz_id)}"):
        raise HTTPException(503, "That didn't delete. Try again.")
    for p in paths:
        if file_key(biz_id, str(doc["id"]), p):
            storage_drop(p)
    return {"deleted": str(doc["id"])}


def add_version(me: Dict[str, Any], doc_id: Any, *, file_name: str = "", raw: Optional[bytes] = None,
                typed: str = "", what_changed: str = "", effective_on: Any = None,
                source: str = "typed") -> Dict[str, Any]:
    """A new version: a file read for its words, or typed words. The next
    number after the newest. It is a draft, with no day, until someone puts
    it in effect (Kevin, K6): change_version with put_in_effect, or the
    document going in effect. Nobody is asked again until then.
    `effective_on` is no longer read here; it stays a parameter so an older
    app's form still adds the version (as a draft)."""
    _manages(me)
    doc = _document(me, doc_id)
    biz_id = str(me["biz"]["id"])
    did = str(doc["id"])
    d: Optional[date] = None
    have = versions_of(biz_id, [did])
    n = max([int(v.get("n") or 0) for v in have] or [0]) + 1
    if n > 999:
        raise HTTPException(400, "That's the most versions one document keeps.")
    row: Dict[str, Any] = {"business_id": biz_id, "document_id": did, "n": n, "what_changed": _text(what_changed, CHANGED_MAX),
                           "effective_on": d.isoformat() if d else None, "created_by": me["uid"]}
    path = None
    if raw is not None:
        got = read_file(file_name, raw)
        import storage_links
        biz = storage_links.canonical_business_id(biz_id)
        if not biz or not storage_links.has_service_key():
            raise HTTPException(503, storage_links.UPLOAD_NOT_CONFIGURED)
        path = f"{biz}/{did}/{n}-{uuid.uuid4().hex}.{got['ext']}"
        ok, status, text = storage_put(path, raw, got["mime"])
        if not ok:
            logger.warning("church documents: upload refused %s %s", status, text[:200])
            raise HTTPException(503, storage_links.upload_refusal(status, text) if status else storage_links.UPLOAD_UNREACHABLE)
        row.update({"file_path": path, "file_name": _display_name(file_name, got["ext"]), "mime": got["mime"],
                    "size_bytes": len(raw), "pages": got["pages"], "body": got["body"], "source": got["source"],
                    "scanned": got["scanned"],
                    "outline": reading_of(got["body"], got["source"])[1] if got["source"] == "pdf"
                    else outline_of(got["body"])})
    else:
        words = _text(typed, TYPED_MAX)
        if not words:
            raise HTTPException(400, "Add a PDF or a Word file, or type the words.")
        row.update({"body": words, "source": "sample" if source == "sample" else "typed", "outline": outline_of(words, marked=True)})
    made = sb_clients.sb_post_as_service("/church_document_versions", row)
    if not isinstance(made, list) or not made:
        if path:
            storage_drop(path)
        raise HTTPException(503, "That version didn't save. Try again.")
    sb_clients.sb_patch_as_service(f"/church_documents?id=eq.{_q(did)}&business_id=eq.{_q(biz_id)}",
                                   {"updated_at": _iso(_now())})
    return detail(me, did, n)


def change_version(me: Dict[str, Any], doc_id: Any, n: int, body: Dict[str, Any]) -> Dict[str, Any]:
    _manages(me)
    doc = _document(me, doc_id)
    biz_id = str(me["biz"]["id"])
    did = str(doc["id"])
    rows = _need(f"/church_document_versions?business_id=eq.{_q(biz_id)}&document_id=eq.{_q(did)}&n=eq.{int(n)}"
                 "&select=id,effective_on&limit=1")
    if not rows:
        raise HTTPException(404, "That version isn't here.")
    fields: Dict[str, Any] = {}
    if "what_changed" in body:
        fields["what_changed"] = _text(body.get("what_changed"), CHANGED_MAX)
    if body.get("put_in_effect") or "effective_on" in body:
        raw = body.get("effective_on")
        d = _day(raw) if raw not in (None, "") else None
        if raw not in (None, "") and not d:
            raise HTTPException(400, "Enter the day it takes effect as a date.")
        if body.get("put_in_effect"):
            d = d or _today(biz_id)             # "Put it in effect": today, or the day picked
        if not d and rows[0].get("effective_on"):
            raise HTTPException(400, "A version that has its day keeps one: change the day instead.")
        if d:
            fields["effective_on"] = d.isoformat()
    if "adopted_decision" in body:
        raw = body.get("adopted_decision")
        if raw in (None, ""):
            fields["adopted_decision"] = None
        else:
            dec = _uuid(raw, "decision")
            if dec not in _decisions(biz_id, [dec]):
                raise HTTPException(400, "That decision isn't one of this church's.")
            fields["adopted_decision"] = dec
    if fields:
        _saved(sb_clients.sb_patch_as_service(f"/church_document_versions?id=eq.{_q(rows[0]['id'])}"
                                              f"&business_id=eq.{_q(biz_id)}", fields))
    return detail(me, did, n)


def _keep_outline(biz_id: str, version: Dict[str, Any], outline: List[str]) -> None:
    """A PDF version kept before its words were reflowed holds the headings read line by line ('(NASB)', '3. Dies'),
    and the library's Contents shows them. The first time it's opened, it keeps the reflowed ones: once, since
    they match from then on. A refusal only leaves the old list showing on the shelf."""
    if list(version.get("outline") or []) == outline or not version.get("id"):
        return
    try:
        sb_clients.sb_patch_as_service(f"/church_document_versions?id=eq.{_q(version['id'])}"
                                       f"&business_id=eq.{_q(biz_id)}", {"outline": outline})
        version["outline"] = outline
    except Exception:  # noqa: BLE001 — the reading itself is already right
        logger.warning("church documents: couldn't keep a reflowed outline", exc_info=True)


def asked_of(me: Dict[str, Any], doc: Dict[str, Any], expected: List[Dict[str, Any]]) -> bool:
    """Whether this login is one of the people a document asks to read it:
    everyone at church, or a login on its list (the office's logins, a
    board member's). A team's people are its members, who say so in the
    members app; a login's tick there would count nowhere."""
    if (doc.get("ask") or "have") == "have":
        return False
    if doc.get("audience") == "everyone":
        return True
    return any(str(p.get("user_id") or "") == me["uid"] for p in expected)


def mark_read(me: Dict[str, Any], doc_id: Any) -> Dict[str, Any]:
    """This login has read the version in effect and says so. Saying it
    twice keeps the first time."""
    doc = _document(me, doc_id)
    biz_id = str(me["biz"]["id"])
    current, _ = in_effect(versions_of(biz_id, [str(doc["id"])]), _today(biz_id))
    if not current or doc.get("status") != "in_effect":
        raise HTTPException(400, "There's no version in effect to read yet.")
    if not asked_of(me, doc, expected_readers(me["biz"], [doc]).get(str(doc["id"]), [])):
        raise HTTPException(400, "This document isn't asked of you. A team's people say so in the members app.")
    if doc.get("audience") == "everyone" and twin_read(me["biz"], str(doc["id"]), int(current["n"]),
                                                       login_email=login_email(me)):
        return detail(me, doc["id"])        # read in the members app already: counted once
    name = login_names(me["biz"]).get(me["uid"]) or "An office login"
    record_read(biz_id, str(doc["id"]), int(current["n"]), name=name, how="tick", user_id=me["uid"])
    return detail(me, doc["id"])


def reviewed(me: Dict[str, Any], doc_id: Any) -> Dict[str, Any]:
    """Reviewed, and nothing to change: the next review is review_months on
    from today (a year when it has none)."""
    _manages(me)
    doc = _document(me, doc_id)
    biz_id = str(me["biz"]["id"])
    months = int(doc.get("review_months") or 12)
    _saved(sb_clients.sb_patch_as_service(
        f"/church_documents?id=eq.{_q(doc['id'])}&business_id=eq.{_q(biz_id)}",
        {"review_by": _add_months(_today(biz_id), months).isoformat(), "review_months": months,
         "updated_at": _iso(_now())}))
    return detail(me, doc["id"])


# ─── Samples (church_document_samples.py) ─────────────────────────────

def _sample_note() -> str:
    import church_document_samples as cds
    return cds.NOTE


def samples(me: Dict[str, Any]) -> Dict[str, Any]:
    """The samples a church can start from, each saying whether this church
    already started one from it (and which document)."""
    _manages(me)
    import church_document_samples as cds
    started = {str(d.get("sample_key")): str(d["id"]) for d in documents_of(str(me["biz"]["id"]))
               if d.get("sample_key") and d.get("status") != "retired"}
    return {"note": cds.NOTE, "samples": [{**s, "started": started.get(s["key"])} for s in cds.listing()]}


def from_sample(me: Dict[str, Any], key: Any) -> Dict[str, Any]:
    """A draft from a sample: its settings, its first version the sample's
    words with the church's name in them, and the teams whose names fit (a
    team's document with none stays with the office until it picks)."""
    _manages(me)
    import church_document_samples as cds
    s = cds.get(key)
    if not s:
        raise HTTPException(404, "That sample isn't one we have.")
    biz_id = str(me["biz"]["id"])
    teams = cds.teams_for(s, teams_of(biz_id)) if (s.get("teams_like") or s.get("all_teams")) else []
    audience = "teams" if teams else s.get("audience", "staff")
    row = _saved(sb_clients.sb_post_as_service("/church_documents", {
        "business_id": biz_id, "kind": s["kind"], "title": s["title"], "short": s["short"], "ask": s["ask"],
        "places": list(s.get("places") or []), "must_read": bool(s.get("must_read")) and audience == "teams",
        "review_months": s.get("review_months"), "audience": audience, "audience_teams": teams,
        "audience_board": None, "status": "draft", "sample_key": s["key"], "created_by": me["uid"]}))
    try:
        return add_version(me, row["id"], typed=cds.words_for(s, me["biz"].get("name") or ""), source="sample",
                           what_changed="Started from Solutionist's sample.")
    except HTTPException:
        sb_clients.sb_delete_as_service(f"/church_documents?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz_id)}")
        raise


# ─── Routes ───────────────────────────────────────────────────────────

@router.get("/status")
def documents_status(business_id: str, user: AuthedUser = Depends(require_user)):
    try:
        me = _access(business_id, user, ready=False)
    except HTTPException as e:
        if e.status_code in (403, 404):
            return {"enabled": False, "ready": False, "manage": False}
        raise
    return {"enabled": True, "ready": _ready(str(me["biz"]["id"])), "manage": me["manage"]}


@router.get("")
def documents_library(business_id: str, user: AuthedUser = Depends(require_user)):
    return library(_access(business_id, user))


@router.get("/search")
def documents_search(business_id: str, q: str = "", user: AuthedUser = Depends(require_user)):
    return search(_access(business_id, user), q)


# Before /{doc_id}, which would otherwise read "samples" as a document id.
@router.get("/samples")
def documents_samples(business_id: str, user: AuthedUser = Depends(require_user)):
    return samples(_access(business_id, user))


@router.post("/from-sample")
def documents_from_sample(body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    got = from_sample(_access((body or {}).get("business_id"), user), (body or {}).get("key"))
    return {"id": got["document"]["id"], **got}


@router.get("/for-place")
def documents_for_place(business_id: str, place: str, user: AuthedUser = Depends(require_user)):
    """The documents in effect that show up at a place (room_requests, role_course) this login may see, and
    whether it has read each one's version in effect: the room booking sheet's "we've read it and agree"."""
    me = _access(business_id, user)
    if place not in PEOPLE_PLACES:
        raise HTTPException(400, "That isn't a place documents show up.")
    return {"documents": for_place(str(me["biz"]["id"]), place, me=me)}


@router.get("/for-rental")
def documents_for_rental(business_id: str, booking_id: str, user: AuthedUser = Depends(require_user)):
    """A rental booking's agreements: the ones the office may send the renter, and what was sent and signed."""
    import church_documents_sign as cds
    return cds.rental_agreements(_access(business_id, user), booking_id)


@router.get("/{doc_id}")
def documents_detail(doc_id: str, business_id: str, n: Optional[str] = None,
                     user: AuthedUser = Depends(require_user)):
    return detail(_access(business_id, user), doc_id, n)


@router.post("/{doc_id}/send-for-signature")
async def documents_send_for_signature(doc_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    """The office sends the version in effect to everyone it asks who hasn't signed (or `people`, by id)."""
    import asyncio
    import church_documents_sign as cds
    me = await asyncio.to_thread(_access, (body or {}).get("business_id"), user)
    people = (body or {}).get("people")
    out = await cds.send(me, doc_id, people if isinstance(people, list) else None)
    return {**out, "detail": await asyncio.to_thread(detail, me, doc_id)}


@router.post("/{doc_id}/send-to-renter")
async def documents_send_to_renter(doc_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    """The office sends an agreement in effect to a rental's renter to sign, by email (church_documents_sign)."""
    import asyncio
    import church_documents_sign as cds
    me = await asyncio.to_thread(_access, (body or {}).get("business_id"), user)
    return await cds.send_to_renter(me, doc_id, (body or {}).get("booking_id"))


@router.get("/{doc_id}/signed-copy")
def documents_signed_copy(doc_id: str, business_id: str, person: str, user: AuthedUser = Depends(require_user)):
    """The office opens one person's signed copy: {url}, good for minutes. A plain def, so FastAPI runs it off the
    event loop and the access check stays a direct call (the ownership sweep follows calls, not to_thread's
    arguments); the copy itself may be fetched from DocuSeal, which is async."""
    import anyio.from_thread
    import church_documents_sign as cds
    me = _access(business_id, user)
    return anyio.from_thread.run(cds.signed_copy, me, doc_id, person)


@router.post("")
def documents_create(body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    return create(_access((body or {}).get("business_id"), user), body or {})


@router.patch("/{doc_id}")
def documents_change(doc_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    return change(_access((body or {}).get("business_id"), user), doc_id, body or {})


@router.delete("/{doc_id}")
def documents_delete(doc_id: str, business_id: str, user: AuthedUser = Depends(require_user)):
    return remove(_access(business_id, user), doc_id)


@router.post("/{doc_id}/versions")
def documents_add_version(doc_id: str, business_id: str = Form(...), file: Optional[UploadFile] = File(None),
                          body: str = Form(""), what_changed: str = Form(""), effective_on: str = Form(""),
                          user: AuthedUser = Depends(require_user)):
    me = _access(business_id, user)
    raw = file.file.read(FILE_MAX + 1) if file is not None else None
    return add_version(me, doc_id, file_name=(file.filename or "") if file is not None else "", raw=raw,
                       typed=body, what_changed=what_changed, effective_on=effective_on or None)


@router.patch("/{doc_id}/versions/{n}")
def documents_change_version(doc_id: str, n: int, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    return change_version(_access((body or {}).get("business_id"), user), doc_id, n, body or {})


@router.post("/{doc_id}/read")
def documents_read(doc_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    return mark_read(_access((body or {}).get("business_id"), user), doc_id)


@router.post("/{doc_id}/reviewed")
def documents_reviewed(doc_id: str, body: Dict[str, Any], user: AuthedUser = Depends(require_user)):
    return reviewed(_access((body or {}).get("business_id"), user), doc_id)
