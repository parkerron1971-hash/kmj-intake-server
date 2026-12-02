"""care_respond.py — the pastor and the office answer a prayer request.

Kevin, 2026-12-02: "Is there a specific place where the pastor or the prayer
team can RESPOND to a prayer request that's been sent? I looked and didn't
see one." The prayer team could ("I prayed", "Send a note", pass it on, on
the member app's Lead tab: church_prayer.py). Prayer & care could only mark
a request prayed, with no record of who did it, and had no way to write to
the person or to say a prayer was answered. Every request in Prayer & care
now carries one row of answers:

    Pray ............... private_care.update_request(prayed=True), as
                         before (the person can hear the church prayed, if
                         prayer alerts are on); who did it is kept
                         (prayed_by)
    Send a note ........ an email from the church to the person who asked:
                         one of three kind notes, with a line of the
                         sender's own if they want one. It never repeats
                         the request
    Mark answered ...... answered_at / answered_by; the request is finished
                         (prayed and closed), and the app offers the
                         "rejoicing with you" note
    Pass to the
    prayer team ........ private_care.update_request(leader_contact_id=…),
                         as before: only a request the person shared, never
                         one that needs a pastor

Who may: whoever may act on the request in Prayer & care (care_access, then
private_care._request): the pastor sees every request; a login sees what was
handed to it and, working People & care, what was shared. A request that
needs a pastor stays with the pastors, because nobody else can reach it.
It is the same for every church: nothing here reads a switch or a name.

The columns arrive with supabase/APPLY-2026-12-02-care-respond.sql. They are
read on their own (read / attach), so the inbox loads the same before and
after; only "Send a note" and "Mark answered" wait for them, and say so.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import sb_clients

logger = logging.getLogger(__name__)

FIELDS = "id,prayed_by,noted_at,noted_by,noted_kind,answered_at,answered_by"
LINE_MAX = 500

# The three notes: a subject and what it says, in the church's voice.
# "{church}" is the church's name. None of them repeats the request.
NOTES: Dict[str, tuple] = {
    "prayed": ("We prayed for you today",
               ["We prayed for you today.", "{church} is with you."]),
    "praying": ("We’re still praying for you",
                ["We wanted you to know we’re still praying for you.", "{church} is with you."]),
    "answered": ("We’re rejoicing with you",
                 ["We heard how your prayer was answered, and we’re rejoicing with you.",
                  "Thank you for letting {church} pray with you."]),
}

# The member app's asks that land in Prayer & care but aren't prayers
# (member_asks, member_portal_church): a note about praying doesn't fit them.
NOT_PRAYER = {"help", "visit", "life_event", "group_interest"}

NOT_READY = ("Answering from Prayer & care needs one more update on our side. "
             "Nothing was sent or changed.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _plain(v: Any) -> str:
    return " ".join(str(v or "").split())


# ─── Reading what was answered ────────────────────────────────────────

def read(biz: str, ids: List[str]) -> Optional[Dict[str, Dict[str, Any]]]:
    """Each request's answers by id; None when they couldn't be read (the
    columns aren't there yet, or the read failed)."""
    ids = [str(i) for i in ids if i]
    if not ids:
        return {}
    rows = sb_clients.sb_get_as_service(
        f"/ministry_care_requests?business_id=eq.{biz}&id=in.({','.join(ids)})"
        f"&select={FIELDS}&limit={len(ids)}")
    if not isinstance(rows, list):
        return None
    return {str(r.get("id")): r for r in rows if r.get("id")}


def attach(rows: List[Dict[str, Any]], biz: str, names: Dict[str, str]) -> Optional[bool]:
    """Puts who prayed, the note sent and the answer on each row, with the
    name of whoever did each (`names`: user id → name, the list's own map).
    True when they could be read; False when not (the rows are left as they
    were and the app hides what needs them)."""
    got = read(biz, [str(r.get("id") or "") for r in rows])
    if got is None:
        return False
    for r in rows:
        a = got.get(str(r.get("id") or "")) or {}
        for k in ("prayed_by", "noted_at", "noted_by", "noted_kind", "answered_at", "answered_by"):
            r[k] = a.get(k)
        for k in ("prayed_by", "noted_by", "answered_by"):
            r[f"{k}_name"] = names.get(str(a.get(k) or ""), "") if a.get(k) else ""
    return True


# ─── Who is writing ───────────────────────────────────────────────────

def sender_name(biz: str, caller: Any) -> str:
    """The name the note is signed with: the owner's name from the church's
    settings, or the login's person. '' when there's none (the note is then
    signed by the church)."""
    import private_care
    if caller is not None and caller.user_id:
        try:
            mate = next((t for t in private_care._team(biz) if t["user_id"] == caller.user_id), None)
        except Exception:
            mate = None
        if mate and mate.get("name"):
            return _plain(mate["name"])
        got = sb_clients.sb_get_as_service(f"/businesses?id=eq.{biz}&select=owner_id&limit=1")
        if isinstance(got, list) and got and str(got[0].get("owner_id") or "") == caller.user_id:
            return private_care._owner_name(biz)
    return ""


def _first(sub: Dict[str, Any]) -> str:
    first = _plain(sub.get("first_name"))
    if not first:
        whole = _plain(sub.get("name") or sub.get("full_name"))
        first = whole.split(" ")[0] if whole else ""
    return first


# ─── Send a note ──────────────────────────────────────────────────────

def _one(biz: str, rid: str) -> Dict[str, Any]:
    """The request's submission and answers, as the service."""
    base = f"/ministry_care_requests?id=eq.{rid}&business_id=eq.{biz}"
    rows = sb_clients.sb_get_as_service(f"{base}&select=submission,{FIELDS}&limit=1")
    if isinstance(rows, list):
        if not rows:
            raise HTTPException(404, "That request isn't here any more")
        return rows[0]
    if isinstance(sb_clients.sb_get_as_service(f"{base}&select=id&limit=1"), list):
        raise HTTPException(503, NOT_READY)
    raise HTTPException(503, "That request couldn't be reached. Nothing was sent. Try again.")


def compose(kind: str, *, first: str, church: str, sender: str, line: str) -> tuple:
    """(subject, html body) for one note. Every piece is escaped."""
    subject, said = NOTES[kind]
    church = church or "Your church"
    lines = [f"Hi {html.escape(first)}," if first else "Hi,"]
    lines += [html.escape(s.format(church=church)) for s in said]
    if line:
        lines.append(html.escape(line))
    lines.append(f"— {html.escape(sender)}, for {html.escape(church)}" if sender else f"— {html.escape(church)}")
    import church_follow_up as cfu
    return subject, cfu._mail_html(lines, "", "")


async def send_note(business_id: str, request_id: str, kind: str, line: Optional[str], caller: Any) -> Dict[str, Any]:
    """Email the person who asked one of the three notes, from the church,
    signed by whoever sent it. Kept: when, who, which."""
    import church_follow_up as cfu
    import private_care
    biz = private_care._uuid(business_id, "business")
    rid = private_care._uuid(request_id, "request")
    if kind not in NOTES:
        raise HTTPException(400, "Pick one of the notes")
    extra = _plain(line)
    if len(extra) > LINE_MAX:
        raise HTTPException(400, f"Your line can be up to {LINE_MAX} characters")
    await asyncio.to_thread(private_care._request, biz, rid, caller)   # 404 when it isn't theirs
    row = await asyncio.to_thread(_one, biz, rid)
    sub = row.get("submission") or {}
    if str(sub.get("kind") or "") in NOT_PRAYER:
        raise HTTPException(400, "Notes go with prayer requests")
    email = _plain(sub.get("email"))
    if not email or "@" not in email:
        raise HTTPException(400, "They left a phone number, not an email. Call or text them yourself."
                            if _plain(sub.get("phone")) else "They left no email, so a note can’t be sent")
    got = await asyncio.to_thread(sb_clients.sb_get_as_service, f"/businesses?id=eq.{biz}&select=id,name&limit=1")
    if not isinstance(got, list) or not got:
        raise HTTPException(503, "That note didn’t send. Try again in a moment.")
    business = got[0]
    sender = await asyncio.to_thread(sender_name, biz, caller)
    subject, body = compose(kind, first=_first(sub), church=_plain(business.get("name")), sender=sender, line=extra)
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    ok = await cfu._email(business, email, _plain(sub.get("name")), subject, body,
                          f"care-note-{rid}-{kind}-{day}{'-' + hashlib.sha1(extra.encode()).hexdigest()[:8] if extra else ''}")
    if not ok:
        raise HTTPException(503, "That note didn’t send. Try again in a moment.")
    now = _now()
    stamp = {"noted_at": now, "noted_by": caller.user_id if caller else None, "noted_kind": kind, "updated_at": now}
    saved = await asyncio.to_thread(sb_clients.sb_patch_as_service,
                                    f"/ministry_care_requests?id=eq.{rid}&business_id=eq.{biz}", stamp)
    if not isinstance(saved, list) or not saved:
        # The email went: say so, and that it isn't on the request.
        logger.warning("care note sent but not recorded for business %s", biz[:8])
    out = {k: stamp[k] for k in ("noted_at", "noted_by", "noted_kind")}
    out["noted_by_name"] = sender
    return {"ok": True, "sent_to": email, "recorded": bool(isinstance(saved, list) and saved), "request": out}


# ─── Mark answered ────────────────────────────────────────────────────

def mark_answered(business_id: str, request_id: str, answered: bool, caller: Any) -> Dict[str, Any]:
    """Answered: kept with who and when, and the request is finished
    (prayed, if nobody had marked it, and closed). Not answered: the mark
    comes off; anything else stays as it is."""
    import private_care
    biz = private_care._uuid(business_id, "business")
    rid = private_care._uuid(request_id, "request")
    current = private_care._request(biz, rid, caller)
    if read(biz, [rid]) is None:
        raise HTTPException(503, NOT_READY)
    now = _now()
    stamp = ({"answered_at": now, "answered_by": caller.user_id if caller else None, "updated_at": now}
             if answered else {"answered_at": None, "answered_by": None, "updated_at": now})
    saved = sb_clients.sb_patch_as_service(f"/ministry_care_requests?id=eq.{rid}&business_id=eq.{biz}", stamp)
    if not isinstance(saved, list) or not saved:
        raise HTTPException(503, "That didn't save. Nothing was changed. Try again.")
    out: Dict[str, Any] = {"ok": True, "request": {"id": rid}}
    if answered:
        moved = private_care.update_request(
            biz, rid, status="closed", prayed=None if current.get("prayed_at") else True, caller=caller)
        out["request"] = dict(moved.get("request") or {"id": rid})
    out["request"].update(answered_at=stamp["answered_at"], answered_by=stamp["answered_by"])
    out["request"]["answered_by_name"] = sender_name(biz, caller) if answered else ""
    return out
