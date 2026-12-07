"""
live_router.py — Live, the team's side (Kevin's church plan, 2026-09-30).

The church streams where it already does (YouTube, Facebook, Vimeo); in
the app the team starts a live service with that link, and members
watch it inside the member app (member_portal_live.py) with a chat that
is OURS: signed-in members only, first name and last initial, no links,
and moderated from here — hide a message, pause a person for this
service, close the chat. "I'm here" counts a member as online
attendance for the service the session is tied to. Prayer never goes
in the chat; the member app sends it privately to Prayer & care.

  GET   /live?business_id=                 now live (with chat + who's here) and recent
  GET   /live/occasions?business_id=       services and events from today on, for Go live
  POST  /live/start                        {business_id, title, stream_url, entry_id?}  (entry: one of the church's own)
  PATCH /live/{sid}                        {business_id, chat_open?, stream_url?, title?}
  POST  /live/{sid}/end                    {business_id}
  GET   /live/{sid}/chat?business_id=      every message (hidden ones flagged), who's here, who's paused
  POST  /live/{sid}/chat                   {business_id, body}  — the host's own message (pins itself)
  POST  /live/{sid}/messages/{mid}/hide    {business_id, hidden}
  POST  /live/{sid}/pin                    {business_id, message_id|null}  — pin to every member's chat, or unpin
  POST  /live/{sid}/mute                   {business_id, contact_id, muted}

Seats: any member of the team can watch the chat; running the service
and moderating is a manager's (kids_router.require). ChurchSavvy's team
(worship_team) runs it too: the Media, Booth and Admin parts may do all of
it, while ChurchSavvy is open to them (Kevin 2026-10-23, "Church Areas and
Keys": a Media team gets the media part already set up). The tables are
server-only (APPLY-2026-09-30-live.sql). Every read that fails is a 503,
never an empty chat.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import sb_clients
from auth_supabase import AuthedUser, require_user
import kids_router
from kids_router import _uuid

router = APIRouter(tags=["live"])


def require(business_id: str, user: AuthedUser, minimum: str) -> str:
    """The seat the live page needs, or a part on ChurchSavvy's team that
    runs the livestream. A seat is checked first and its refusal stands for
    anyone the team doesn't open it to."""
    try:
        # Called through its module, not an alias, so ownership_sweep
        # follows this gate to kids_router's.
        return kids_router.require(business_id, user, minimum)
    except HTTPException as refused:
        if refused.status_code != 403:
            raise
        import worship_team
        if worship_team.team_can(business_id, user, "live"):
            return "team"
        raise

BODY_MAX = 500
TITLE_MAX = 120
LINK_RE = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|co|me|ly|app|tv|link)\b)", re.IGNORECASE)


# ─── pure helpers (member_portal_live uses these too) ────────────────


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def author_for(name: Any) -> str:
    """'Ana Rivers' → 'Ana R.' — what other members see beside a message."""
    parts = [p for p in str(name or "").split() if p]
    if not parts:
        return "A member"
    return f"{parts[0][:40]} {parts[-1][0].upper()}." if len(parts) > 1 else parts[0][:40]


def clean_body(text: Any) -> str:
    return " ".join(str(text or "").split())[:BODY_MAX]


def has_link(text: str) -> bool:
    """Members can't post links in the chat (spam, and nothing to vet)."""
    return bool(LINK_RE.search(text or ""))


def valid_stream_url(url: str) -> bool:
    u = (url or "").strip()
    if not u:
        return True
    try:
        p = urlparse(u)
    except ValueError:
        return False
    return p.scheme == "https" and bool(p.hostname) and len(u) <= 500 and not any(c in u for c in "\r\n<>\"'")


def stream_embed(url: str) -> str:
    """The player src for the stream link, or '' (the page links out).
    A YouTube CHANNEL link plays whatever that channel has live now."""
    from sermons_public import video_embed_src
    u = (url or "").strip()
    try:
        p = urlparse(u)
    except ValueError:
        return ""
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    m = re.match(r"^/channel/(UC[A-Za-z0-9_-]{10,40})(?:/live)?/?$", p.path or "")
    if p.scheme == "https" and host == "youtube.com" and m:
        return f"https://www.youtube.com/embed/live_stream?channel={m.group(1)}"
    return video_embed_src(u)


# ─── reads ───────────────────────────────────────────────────────────


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _unavailable() -> HTTPException:
    return HTTPException(503, "Live couldn't load just now. Please try again.")


def current(business_id: str) -> Optional[Dict[str, Any]]:
    """The church's live session, {} when none, None when the read failed.
    `hearts` (APPLY-2026-10-30-live-hearts.sql) and `pinned_message_id`
    (APPLY-2026-10-30-live-pin.sql) ride along, so the live room's poll
    reads them with the chat's version."""
    rows = sb_clients.sb_get_as_service(
        f"/live_sessions?business_id=eq.{_q(business_id)}&status=eq.live"
        f"&select=id,title,stream_url,entry_id,chat_open,chat_version,started_at,hearts,pinned_message_id&limit=1")
    if not isinstance(rows, list):
        return None
    return rows[0] if rows else {}


def session(business_id: str, sid: str) -> Dict[str, Any]:
    rows = sb_clients.sb_get_as_service(
        f"/live_sessions?id=eq.{_q(sid)}&business_id=eq.{_q(business_id)}"
        f"&select=id,title,stream_url,entry_id,status,chat_open,chat_version,started_at,ended_at,"
        f"hearts,pinned_message_id&limit=1")
    if not isinstance(rows, list):
        raise _unavailable()
    if not rows:
        raise HTTPException(404, "That live service isn't here.")
    return rows[0]


def messages(business_id: str, sid: str, include_hidden: bool, limit: int = 200) -> Optional[List[Dict[str, Any]]]:
    """Oldest first (the newest `limit`), or None when the read failed."""
    hidden = "" if include_hidden else "&hidden=eq.false"
    rows = sb_clients.sb_get_as_service(
        f"/live_chat?session_id=eq.{_q(sid)}&business_id=eq.{_q(business_id)}{hidden}"
        f"&select=id,contact_id,author,host,body,hidden,created_at&order=created_at.desc&limit={int(limit)}")
    if not isinstance(rows, list):
        return None
    return list(reversed(rows))


def here(business_id: str, sid: str) -> Optional[List[Dict[str, Any]]]:
    rows = sb_clients.sb_get_as_service(
        f"/live_presence?session_id=eq.{_q(sid)}&business_id=eq.{_q(business_id)}"
        f"&select=contact_id,created_at&order=created_at.asc&limit=5000")
    return rows if isinstance(rows, list) else None


def muted(business_id: str, sid: str) -> Optional[List[str]]:
    rows = sb_clients.sb_get_as_service(
        f"/live_mutes?session_id=eq.{_q(sid)}&business_id=eq.{_q(business_id)}&select=contact_id&limit=5000")
    return [str(r["contact_id"]) for r in rows] if isinstance(rows, list) else None


def _names(business_id: str, ids: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for i in range(0, len(ids), 150):
        rows = sb_clients.sb_get_as_service(
            f"/contacts?business_id=eq.{_q(business_id)}&id=in.({','.join(ids[i:i + 150])})&select=id,name")
        if not isinstance(rows, list):
            raise _unavailable()
        out.update({str(r["id"]): r.get("name") or "" for r in rows})
    return out


def occasions(business_id: str) -> Optional[List[Dict[str, Any]]]:
    """Go live's "Counts as attendance for": the church's services and
    events dated from yesterday on (the page keeps today's and later on
    the person's own clock), soonest first. Read here because a part on
    ChurchSavvy's team has no seat to read Services & Events with. None
    when a read failed."""
    import church_checkin
    from events_rsvp_router import _parse_day, resolve_fields
    mods = church_checkin._roster(business_id)
    if mods is None:
        return None
    fields = {str(m["id"]): resolve_fields(m.get("archetype_params")) for m in mods}
    entries = church_checkin._entries(business_id, list(fields))
    if entries is None:
        return None
    since = datetime.now(timezone.utc).date() - timedelta(days=1)
    dated = []
    for e in entries:
        f = fields.get(str(e.get("module_id")))
        data = e.get("data") or {}
        day = _parse_day(data.get(f["date_field"])) if f else None
        if day is None or day < since:
            continue
        dated.append((day, str(data.get(f["date_field"]) or ""), {
            "id": str(e["id"]), "title": str(data.get(f["title_field"]) or "").strip() or "Untitled",
            "when": str(data.get(f["date_field"]) or "")}))
    dated.sort(key=lambda d: (d[0], d[1]))
    return [o for _, _, o in dated[:24]]


# ─── team routes ─────────────────────────────────────────────────────


class StartIn(BaseModel):
    business_id: str
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    stream_url: str = ""
    entry_id: Optional[str] = None


class PatchIn(BaseModel):
    business_id: str
    chat_open: Optional[bool] = None
    stream_url: Optional[str] = None
    title: Optional[str] = Field(default=None, max_length=TITLE_MAX)
    # Which service or event "I'm here" counts for (stream_attendance, M-14):
    # an id sets it, "" clears it, left out it is untouched.
    entry_id: Optional[str] = None


class BizIn(BaseModel):
    business_id: str


class ChatIn(BaseModel):
    business_id: str
    body: str = Field(min_length=1, max_length=2000)


class HideIn(BaseModel):
    business_id: str
    hidden: bool


class MuteIn(BaseModel):
    business_id: str
    contact_id: str
    muted: bool


class PinIn(BaseModel):
    business_id: str
    message_id: Optional[str] = None


def pin(business_id: str, sid: str, mid: Optional[str]) -> bool:
    """Pin a message to the top of every member's chat (None unpins), on a
    live service, bumping chat_version in the same update so every phone
    picks it up (live_pin, APPLY-2026-10-30-live-pin.sql). False when it
    didn't save: the message isn't this service's or is hidden, the
    service has ended, or the database didn't answer."""
    return sb_clients.sb_post_as_service(
        "/rpc/live_pin", {"p_session": sid, "p_business": business_id, "p_message": mid}) is True


def _saved_one(rows: Any) -> Dict[str, Any]:
    if not isinstance(rows, list) or not rows:
        raise HTTPException(503, "That didn't save. Please try again.")
    return rows[0]


@router.get("/live")
def live_overview(business_id: str = Query(...), user: AuthedUser = Depends(require_user)):
    biz = _uuid(business_id, "business_id")
    require(biz, user, "member")
    cur = current(biz)
    if cur is None:
        raise _unavailable()
    recent = sb_clients.sb_get_as_service(
        f"/live_sessions?business_id=eq.{_q(biz)}&status=eq.ended"
        f"&select=id,title,started_at,ended_at&order=started_at.desc&limit=10")
    if not isinstance(recent, list):
        raise _unavailable()
    live = None
    if cur:
        people = here(biz, cur["id"])
        if people is None:
            raise _unavailable()
        live = {**cur, "embed": stream_embed(cur.get("stream_url") or ""), "here": len(people)}
    for r in recent:
        people = here(biz, r["id"])
        r["here"] = len(people) if people is not None else None
    return {"live": live, "recent": recent}


@router.get("/live/occasions")
def live_occasions(business_id: str = Query(...), user: AuthedUser = Depends(require_user)):
    biz = _uuid(business_id, "business_id")
    require(biz, user, "manager")
    got = occasions(biz)
    if got is None:
        raise _unavailable()
    return {"occasions": got}


@router.post("/live/start")
def live_start(body: StartIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    url = body.stream_url.strip()
    if not valid_stream_url(url):
        raise HTTPException(400, "Paste the stream's https:// link (YouTube, Facebook or Vimeo).")
    entry = own_occasion(biz, body.entry_id)
    cur = current(biz)
    if cur is None:
        raise _unavailable()
    if cur:
        raise HTTPException(409, "You're already live. End that service first.")
    rows = sb_clients.sb_post_as_service("/live_sessions", {
        "business_id": biz, "title": " ".join(body.title.split())[:TITLE_MAX], "stream_url": url,
        "entry_id": entry, "status": "live", "chat_open": True, "started_by": str(user.id)})
    if not isinstance(rows, list) or not rows:
        # Two managers pressing Go live at once: the database keeps one.
        again = current(biz)
        if again:
            raise HTTPException(409, "You're already live. End that service first.")
        raise HTTPException(503, "Going live didn't save. Please try again.")
    _tell_members_live(biz, rows[0])
    return {"ok": True, "live": {**rows[0], "embed": stream_embed(url), "here": 0}}


def own_occasion(biz: str, entry_id: Optional[str]) -> Optional[str]:
    """The occasion a live service counts attendance for, checked: "I'm
    here" checks members in to it, so it must be one of this church's own.
    None for none."""
    entry = _uuid(entry_id, "entry_id") if entry_id else None
    if entry:
        found = sb_clients.sb_get_as_service(
            f"/module_entries?id=eq.{_q(entry)}&business_id=eq.{_q(biz)}&status=eq.active&select=id&limit=1")
        if not isinstance(found, list):
            raise _unavailable()
        if not found:
            raise HTTPException(400, "That service isn't on this church's calendar. Pick another, or don't count attendance.")
    return entry


def _tell_members_live(biz: str, row: Dict[str, Any]) -> None:
    """Members who turned "Live now" on hear about it, once per service,
    off the request (member_push.py checks the church's switch)."""
    import threading

    def run():
        import member_push
        church = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{biz}&select=id,name,settings&limit=1") or []
        if church:
            member_push.send(church[0], "live", title=f"{church[0].get('name') or 'Church'} is live",
                             body=row.get("title") or "Tap to watch", url="/my/live",
                             ref_id=str(row.get("id")))

    threading.Thread(target=run, daemon=True).start()


@router.patch("/live/{sid}")
def live_patch(sid: str, body: PatchIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    if s["status"] != "live":
        raise HTTPException(409, "That service has ended.")
    patch: Dict[str, Any] = {"updated_at": now_iso()}
    if body.chat_open is not None:
        patch["chat_open"] = body.chat_open
    if body.stream_url is not None:
        if not valid_stream_url(body.stream_url):
            raise HTTPException(400, "Paste the stream's https:// link (YouTube, Facebook or Vimeo).")
        patch["stream_url"] = body.stream_url.strip()
    if body.title is not None and body.title.strip():
        patch["title"] = " ".join(body.title.split())[:TITLE_MAX]
    tied = None
    if body.entry_id is not None:
        tied = own_occasion(biz, body.entry_id.strip())
        patch["entry_id"] = tied
    row = _saved_one(sb_clients.sb_patch_as_service(
        f"/live_sessions?id=eq.{_q(s['id'])}&business_id=eq.{_q(biz)}&status=eq.live", patch))
    out: Dict[str, Any] = {"ok": True, "live": {**row, "embed": stream_embed(row.get("stream_url") or "")}}
    if tied and tied != (s.get("entry_id") or None):
        # Everyone who already tapped "I'm here" is counted for it too.
        import stream_attendance
        out["counted"] = stream_attendance.count_earlier(biz, str(s["id"]), tied)
    return out


@router.post("/live/{sid}/end")
def live_end(sid: str, body: BizIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    if s["status"] == "ended":
        return {"ok": True}
    _saved_one(sb_clients.sb_patch_as_service(
        f"/live_sessions?id=eq.{_q(s['id'])}&business_id=eq.{_q(biz)}&status=eq.live",
        {"status": "ended", "ended_at": now_iso(), "updated_at": now_iso()}))
    return {"ok": True}


@router.get("/live/{sid}/chat")
def live_chat(sid: str, business_id: str = Query(...), user: AuthedUser = Depends(require_user)):
    biz = _uuid(business_id, "business_id")
    require(biz, user, "member")
    s = session(biz, _uuid(sid, "session"))
    msgs, people, paused = messages(biz, s["id"], True), here(biz, s["id"]), muted(biz, s["id"])
    if msgs is None or people is None or paused is None:
        raise _unavailable()
    names = _names(biz, sorted({str(p["contact_id"]) for p in people}))
    return {"session": s, "v": s.get("chat_version") or 0, "messages": msgs, "muted": paused,
            "here": [{"contact_id": p["contact_id"], "name": names.get(str(p["contact_id"]), "")} for p in people]}


@router.post("/live/{sid}/chat")
def live_host_message(sid: str, body: ChatIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    if s["status"] != "live":
        raise HTTPException(409, "That service has ended.")
    text = clean_body(body.body)
    if not text:
        raise HTTPException(400, "Write a message first.")
    row = _saved_one(sb_clients.sb_post_as_service("/live_chat", {
        "business_id": biz, "session_id": s["id"], "contact_id": None, "author": "Host", "host": True, "body": text}))
    # The host's newest message pins itself, as the live room did before
    # there was a pin; the team can unpin it or pin another. The message
    # is saved either way, so a pin that didn't take is only said.
    pinned = pin(biz, s["id"], str(row["id"]))
    return {"ok": True, "message": row, "pinned": pinned}


@router.post("/live/{sid}/pin")
def live_pin(sid: str, body: PinIn, user: AuthedUser = Depends(require_user)):
    """Pin one message (the host's or a member's) to the top of every
    member's chat, or unpin with message_id null. A manager's, like the
    rest of moderation."""
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    if s["status"] != "live":
        raise HTTPException(409, "That service has ended.")
    mid = _uuid(body.message_id, "message") if body.message_id else None
    if not pin(biz, s["id"], mid):
        raise HTTPException(409 if mid else 503, "That message can't be pinned. It may be hidden, or not in this service."
                            if mid else "That didn't save. Please try again.")
    return {"ok": True, "pinned_message_id": mid}


@router.post("/live/{sid}/messages/{mid}/hide")
def live_hide(sid: str, mid: str, body: HideIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    patch = ({"hidden": True, "hidden_by": str(user.id), "hidden_at": now_iso()} if body.hidden
             else {"hidden": False, "hidden_by": None, "hidden_at": None})
    row = _saved_one(sb_clients.sb_patch_as_service(
        f"/live_chat?id=eq.{_q(_uuid(mid, 'message'))}&session_id=eq.{_q(s['id'])}&business_id=eq.{_q(biz)}", patch))
    return {"ok": True, "message": row}


@router.post("/live/{sid}/mute")
def live_mute(sid: str, body: MuteIn, user: AuthedUser = Depends(require_user)):
    biz = _uuid(body.business_id, "business_id")
    require(biz, user, "manager")
    s = session(biz, _uuid(sid, "session"))
    cid = _uuid(body.contact_id, "contact_id")
    if body.muted:
        rows = sb_clients.sb_post_as_service(
            "/live_mutes?on_conflict=session_id,contact_id",
            {"session_id": s["id"], "contact_id": cid, "business_id": biz, "muted_by": str(user.id)},
            prefer="return=representation,resolution=ignore-duplicates")
        if rows is None:
            raise HTTPException(503, "That didn't save. Please try again.")
    else:
        if not sb_clients.sb_delete_as_service(
                f"/live_mutes?session_id=eq.{_q(s['id'])}&contact_id=eq.{_q(cid)}&business_id=eq.{_q(biz)}"):
            raise HTTPException(503, "That didn't save. Please try again.")
    return {"ok": True, "muted": body.muted}
