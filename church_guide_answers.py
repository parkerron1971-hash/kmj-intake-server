"""church_guide_answers.py — a church's answers to its guidebook's guided questions (mission M-15).

Kevin, 2026-12-02: team leaders' church notes are "yes, but structured": each chapter carries four guided
questions (guidebook/church/<id>.md, `questions:`), and a church's answers fill that chapter's "At our church"
part. No free-for-all editing. Where an answer is a fact the system keeps (a group's co-leader), the record's
own save does it, asked separately, never this table (kai/reviews/M-15-chief-guidebook.md, section 3).

    questions_for(business, uid, chapter) .... the chapter's questions this login may answer, each with the
                                               teams or groups it is for and the answers so far
    save(business, uid, chapter, ...) ........ checks the walls and the kind, keeps one answer per question per
                                               team (or the church), says the record's own save when there is one
    ours_text(chapter, rows, may) ............ "At our church" for the guidebook lookup: the answers, then the
                                               questions this login could still answer

    GET /church/guide/{chapter}?business_id=...           the questions and answers, as this login may see them
    PUT /church/guide/{chapter}/answers?business_id=...   one answer {question, for_id?, answer | clear}

WHO ANSWERS WHAT (section 3): the pastor and an Admin answer any chapter's questions; an office Manager those
of the chapters its areas show; a Member seat only the questions for a team or group it leads (group_members,
role leader, co-leaders too); a Viewer nothing. The walls are checked here, on the server, every time.

Kept in church_guide_answers (supabase/APPLY-2026-12-02-church-guide-answers.sql): church-written answers only,
a person-type answer keeps the person's record id. Until it is applied, reads say nothing and saves answer
503 ("needs one more update").

Switched by CHURCH_GUIDE_ANSWERS: off | owner | on (default owner: Love City, for Kevin's testing).
"""
from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException

import sb_clients
from auth_supabase import UserSession
from business_access import business_access

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/church/guide", tags=["church"])

TABLE = "church_guide_answers"
TEXT_MAX = 300
ALL_SEATS = ("owner", "admin")
OFFICE_SEAT = "manager"
LEADER_SEATS = ("member",)
NOT_READY = "Saving answers needs one more update to the church's records. It's on its way."
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_READY: Dict[str, float] = {}


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def mode() -> str:
    v = (os.environ.get("CHURCH_GUIDE_ANSWERS") or "owner").strip().lower()
    return v if v in ("off", "owner", "on") else "owner"


def church_open(business_id: Any) -> bool:
    m = mode()
    if m == "off" or not business_id:
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return bool(member_asks.platform_church(business_id))
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def ready() -> bool:
    """Whether the table is there (kept an hour once it is)."""
    if time.monotonic() - _READY.get("at", -1e9) < 3600:
        return True
    rows = sb_clients.sb_get_as_service(f"/{TABLE}?select=id&limit=1")
    if isinstance(rows, list):
        _READY["at"] = time.monotonic()
        return True
    return False


# ─── Who may answer ───────────────────────────────────────────────────

def _groups(business_id: str) -> Tuple[Dict[str, str], set]:
    """({group id: name} of the church's active groups, the ids that are Sunday serve teams)."""
    groups = sb_clients.sb_get_as_service(
        f"/groups?business_id=eq.{_q(business_id)}&active=eq.true&select=id,name&order=name.asc&limit=500")
    teams = sb_clients.sb_get_as_service(f"/serve_teams?business_id=eq.{_q(business_id)}&select=group_id&limit=500")
    if not isinstance(groups, list) or not isinstance(teams, list):
        raise LookupError("groups")
    return ({str(g["id"]): str(g.get("name") or "A group").strip() for g in groups},
            {str(t["group_id"]) for t in teams})


def _led(business_id: str, contact_id: str) -> set:
    """The groups this person leads or co-leads (group_members, role leader)."""
    if not contact_id:
        return set()
    rows = sb_clients.sb_get_as_service(
        f"/group_members?business_id=eq.{_q(business_id)}&contact_id=eq.{_q(contact_id)}&role=eq.leader"
        "&select=group_id&limit=100")
    if not isinstance(rows, list):
        raise LookupError("group_members")
    return {str(r["group_id"]) for r in rows}


def login(business: Dict[str, Any], uid: str) -> Dict[str, Any]:
    """{seat, scope, duties, contact_id} for this login at this church. LookupError when it can't be read."""
    import business_users_router
    import chief_areas
    import church_findway as cf
    bid = str(business["id"])
    if str(business.get("owner_id") or "") == str(uid):
        return {"seat": "owner", "scope": None, "duties": None, "contact_id": ""}
    seat = business_users_router.role_of(bid, uid)
    if not seat:
        raise LookupError("seat")
    scope = chief_areas.scope_for(bid, uid, business.get("owner_id"))
    who = business_users_router.seat_person(bid, uid) or {}
    return {"seat": seat, "scope": scope, "duties": cf.duties_of(business, uid),
            "contact_id": str(who.get("contact_id") or "")}


def targets(business_id: str, me: Dict[str, Any], ch: Dict[str, Any], q: Dict[str, Any],
            groups: Optional[Tuple[Dict[str, str], set]] = None, led: Optional[set] = None) -> List[Dict[str, str]]:
    """What this login may answer one question for: [{id, name}], where id "" is the whole church. Empty: none.
    `groups` and `led` (the groups this login leads) when already read, for many questions at once."""
    import church_guidebook as gb
    seat = me.get("seat")
    if seat in ALL_SEATS:
        whole = True
    elif seat == OFFICE_SEAT:
        whole = gb.readable(ch, me.get("scope"), me.get("duties"))
    elif seat in LEADER_SEATS:
        whole = False
    else:
        return []
    if q["for"] == "church":
        return [{"id": "", "name": "the whole church"}] if whole else []
    names, teams = groups or _groups(business_id)
    if not whole and led is None:
        led = _led(business_id, str(me.get("contact_id") or ""))
    pool = set(names) if whole else (led or set()) & set(names)
    want = (lambda g: g in teams) if q["for"] == "team" else (lambda g: g not in teams)  # noqa: E731
    return [{"id": g, "name": names[g]} for g in sorted(pool, key=lambda g: names[g].lower()) if want(g)]


# ─── The answers ──────────────────────────────────────────────────────

def clean(q: Dict[str, Any], value: Any) -> Tuple[Any, Optional[str]]:
    """(the answer as kept, or None with why it can't be kept) for the question's kind."""
    kind = q["kind"]
    if kind == "text":
        s = re.sub(r"\s+", " ", str(value or "")).strip()
        if not s:
            return None, "say the answer in a few words."
        if len(s) > TEXT_MAX:
            return None, f"keep it to {TEXT_MAX} characters."
        return s, None
    if kind == "time":
        m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*([ap])?\.?\s*m?\.?\s*", str(value or "").lower())
        if not m:
            return None, "say a time, like 9:15 am."
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if ap == "p" and h < 12:
            h += 12
        if ap == "a" and h == 12:
            h = 0
        if h > 23 or mi > 59:
            return None, "say a time, like 9:15 am."
        return f"{h:02d}:{mi:02d}", None
    if kind == "choice":
        opts = [str(o) for o in q.get("options") or []]
        hit = next((o for o in opts if o.lower() == str(value or "").strip().lower()), None)
        return (hit, None) if hit else (None, "pick one of: " + "; ".join(opts) + ".")
    if kind == "yesno":
        if isinstance(value, bool):
            return value, None
        s = str(value or "").strip().lower()
        if s in ("yes", "y", "true"):
            return True, None
        if s in ("no", "n", "false"):
            return False, None
        return None, "say yes or no."
    if kind == "number":
        try:
            n = int(str(value).strip())
        except (TypeError, ValueError):
            return None, "say a number."
        return (n, None) if 0 <= n <= 100000 else (None, "say a number from 0 to 100,000.")
    if kind == "days":
        got = value if isinstance(value, list) else re.split(r"[,\s]+(?:and\s+)?", str(value or ""))
        days = [d for d in DAYS if any(str(x).strip().lower()[:3] == d[:3] for x in got if str(x).strip())]
        return (days, None) if days else (None, "say the days, like Sunday and Wednesday.")
    if kind == "person":
        cid = str(value or "").strip()
        if not re.fullmatch(r"[0-9a-f-]{36}", cid):
            return None, "pick someone from the church's people."
        return cid, None
    return None, "this question can't be answered here."


def _person_ok(business_id: str, contact_id: str) -> bool:
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{_q(business_id)}&id=eq.{_q(contact_id)}&select=id&limit=1")
    return isinstance(rows, list) and bool(rows)


def read(business_id: str, chapter: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
    """The church's answers (one chapter's, or all), or None when they can't be read."""
    if not ready():
        return []
    path = (f"/{TABLE}?business_id=eq.{_q(business_id)}&language=eq.en"
            "&select=chapter,question_id,for_id,answer,answered_name,answered_at&order=answered_at.asc&limit=1000")
    if chapter:
        path += f"&chapter=eq.{_q(chapter)}"
    rows = sb_clients.sb_get_as_service(path)
    return rows if isinstance(rows, list) else None


def _names(business_id: str, ids: List[str]) -> Dict[str, str]:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    rows = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{_q(business_id)}&id=in.({','.join(_q(i) for i in ids)})"
        "&select=id,name&limit=200")
    return {str(r["id"]): str(r.get("name") or "").strip() or "someone" for r in rows or [] if isinstance(r, dict)}


def said(q: Dict[str, Any], answer: Any, people: Dict[str, str]) -> str:
    """An answer in words."""
    if q["kind"] == "time" and isinstance(answer, str) and re.fullmatch(r"\d{2}:\d{2}", answer):
        h, m = int(answer[:2]), answer[3:]
        return f"{h % 12 or 12}:{m} {'am' if h < 12 else 'pm'}"
    if q["kind"] == "yesno":
        return "yes" if answer else "no"
    if q["kind"] == "days" and isinstance(answer, list):
        return ", ".join(d.title() for d in answer)
    if q["kind"] == "person":
        return people.get(str(answer), "someone on the church's roll")
    return str(answer)


def save(business: Dict[str, Any], uid: str, chapter: str, question: str, answer: Any = None, *,
         for_id: str = "", clear: bool = False, me: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Keep one answer. {ok, said, before, then?} or {ok: False, status, why}."""
    import church_guidebook as gb
    ch = gb.chapters().get(str(chapter or ""))
    if not ch:
        return {"ok": False, "status": 404, "why": "no chapter by that id."}
    q = next((x for x in ch.get("questions") or [] if x["id"] == str(question or "")), None)
    if not q:
        return {"ok": False, "status": 404, "why": "that chapter has no question by that id."}
    bid = str(business["id"])
    if not church_open(bid):
        return {"ok": False, "status": 403, "why": "the guided questions aren't switched on here yet."}
    if not ready():
        return {"ok": False, "status": 503, "why": NOT_READY}
    me = me or login(business, uid)
    may = targets(bid, me, ch, q)
    for_id = str(for_id or "")
    if q["for"] == "church":
        for_id = ""
    elif not for_id and len(may) == 1:
        for_id = may[0]["id"]
    target = next((t for t in may if t["id"] == for_id), None)
    if not target:
        why = ("this login doesn't answer that question." if not may else
               "say which one it's for: " + ", ".join(t["name"] for t in may) + ".")
        return {"ok": False, "status": 403 if not may else 400, "why": why}
    before_rows = sb_clients.sb_get_as_service(
        f"/{TABLE}?business_id=eq.{_q(bid)}&chapter=eq.{_q(ch['id'])}&question_id=eq.{_q(q['id'])}"
        f"&for_id=eq.{_q(for_id)}&language=eq.en&select=answer&limit=1")
    if not isinstance(before_rows, list):
        return {"ok": False, "status": 503, "why": "the answers couldn't be read just now. Try again in a minute."}
    before = before_rows[0]["answer"] if before_rows else None
    where = (f"business_id=eq.{_q(bid)}&chapter=eq.{_q(ch['id'])}&question_id=eq.{_q(q['id'])}"
             f"&for_id=eq.{_q(for_id)}&language=eq.en")
    if clear:
        if not sb_clients.sb_delete_as_service(f"/{TABLE}?{where}"):
            return {"ok": False, "status": 503, "why": "the answer couldn't be cleared just now."}
        return {"ok": True, "said": "", "before": before, "chapter": ch["id"], "question": q["id"], "for_id": for_id,
                "for": target["name"]}
    value, why = clean(q, answer)
    if why:
        return {"ok": False, "status": 400, "why": why}
    if q["kind"] == "person" and not _person_ok(bid, value):
        return {"ok": False, "status": 400, "why": "pick someone from the church's people."}
    import business_users_router
    # A member-app leader has no login (uid ""): their name comes with `me` (member_portal_playbook).
    who = (business_users_router.seat_person(bid, uid) or {}) if uid and me.get("seat") != "owner" else {}
    row = {"business_id": bid, "chapter": ch["id"], "question_id": q["id"], "for_kind": q["for"], "for_id": for_id,
           "answer": value, "language": "en", "answered_by": str(uid) if uid else None,
           "answered_name": str(me.get("name") or who.get("name") or "")[:80]
           or ("the pastor" if me.get("seat") == "owner" else ""),
           "answered_at": datetime.now(timezone.utc).isoformat()}
    res = sb_clients.sb_post_as_service(
        f"/{TABLE}?on_conflict=business_id,chapter,question_id,for_id,language", row,
        prefer="resolution=merge-duplicates,return=representation")
    if not isinstance(res, list):
        return {"ok": False, "status": 503, "why": "the answer couldn't be saved just now. Try again in a minute."}
    people = _names(bid, [value]) if q["kind"] == "person" else {}
    out = {"ok": True, "said": said(q, value, people), "before": before, "chapter": ch["id"], "question": q["id"],
           "for_id": for_id, "for": target["name"]}
    if q["saves"] != "ours":
        # The record's own save, asked separately (it asks the person first, as the page does).
        out["then"] = {"verb": q["saves"], "group_id": for_id, "contact_id": value}
    return out


def questions_for(business: Dict[str, Any], uid: str, chapter: str,
                  me: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The chapter's questions this login may answer, with the answers so far, or None for no such chapter."""
    import church_guidebook as gb
    ch = gb.chapters().get(str(chapter or ""))
    if not ch:
        return None
    bid = str(business["id"])
    me = me or login(business, uid)
    groups = _groups(bid) if any(q["for"] != "church" for q in ch.get("questions") or []) else ({}, set())
    rows = read(bid, ch["id"]) or []
    people = _names(bid, [str(r["answer"]) for r in rows
                          if any(q["kind"] == "person" and q["id"] == r["question_id"] for q in ch["questions"])])
    out = []
    for q in ch.get("questions") or []:
        may = targets(bid, me, ch, q, groups)
        if not may:
            continue
        got = {str(r["for_id"]): r for r in rows if r["question_id"] == q["id"]}
        out.append({**{k: q[k] for k in ("id", "ask", "kind", "for", "saves")}, "options": q.get("options") or [],
                    "for_whom": [{**t, "answer": got[t["id"]]["answer"] if t["id"] in got else None,
                                  "said": said(q, got[t["id"]]["answer"], people) if t["id"] in got else "",
                                  "by": (got.get(t["id"]) or {}).get("answered_name") or ""} for t in may]})
    return {"chapter": ch["id"], "title": ch["title"], "questions": out, "ready": ready()}


def ours_text(ch: Dict[str, Any], rows: List[Dict[str, Any]], *, open_questions: Optional[List[Dict[str, Any]]] = None,
              group_names: Optional[Dict[str, str]] = None, people: Optional[Dict[str, str]] = None) -> str:
    """"At our church" for the guidebook lookup: each answer with whose it is, then the questions this login
    could still answer (with their ids, for guide_answer)."""
    qs = {q["id"]: q for q in ch.get("questions") or []}
    names, people = group_names or {}, people or {}
    lines = []
    for r in rows:
        q = qs.get(r.get("question_id"))
        if not q:
            continue
        team = names.get(str(r.get("for_id") or ""), "") if r.get("for_id") else ""
        by = r.get("answered_name") or "someone at the church"
        lines.append(f"- {q['ask']} {said(q, r.get('answer'), people)}" + (f" (for {team})" if team else "")
                     + f" ({by}'s answer, {str(r.get('answered_at') or '')[:10]})")
    if not lines:
        lines.append("No answers yet.")
    todo = [q for q in open_questions or []
            if any(not t.get("answer") and t.get("answer") is not False for t in q.get("for_whom") or [])]
    if todo:
        lines.append("Questions this login can answer (on their word, guide_answer with the chapter and question "
                     "id; the records win if an answer disagrees with them):")
        for q in todo:
            whom = ", ".join(t["name"] for t in q["for_whom"] if t["answer"] is None)
            opts = f"; one of: {', '.join(q['options'])}" if q.get("options") else ""
            lines.append(f"- {q['id']}: {q['ask']} ({q['kind']}{opts}; for {whom})")
    return "\n".join(lines)


def ours_for(business: Dict[str, Any], uid: str, ch: Dict[str, Any]) -> str:
    """The guidebook lookup's "At our church", or "" when the answers are off, not there yet or unreadable."""
    try:
        bid = str(business["id"])
        if not church_open(bid) or not ready():
            return ""
        got = questions_for(business, uid, ch["id"]) or {}
        rows = read(bid, ch["id"]) or []
        names = _groups(bid)[0] if any(r.get("for_id") for r in rows) else {}
        people = _names(bid, [str(r["answer"]) for r in rows if isinstance(r.get("answer"), str)
                              and re.fullmatch(r"[0-9a-f-]{36}", r["answer"])])
        return ours_text(ch, rows, open_questions=got.get("questions"), group_names=names, people=people)
    except Exception as e:  # noqa: BLE001 — the book reads the same without the answers
        print(f"[guide_answers] ours not read: {type(e).__name__}", flush=True)
        return ""


# ─── Routes ───────────────────────────────────────────────────────────

def _gate(business: Dict[str, Any]) -> None:
    import church_follow_up as cfu
    if not cfu.is_church(business):
        raise HTTPException(404, "not found")
    if not church_open(business["id"]):
        raise HTTPException(403, "The guided questions aren't switched on here yet.")


@router.get("/{chapter}")
def guide_questions(chapter: str, business_id: str,
                    session: UserSession = Depends(sb_clients.authed_request),
                    biz: Dict[str, Any] = Depends(business_access("member"))):
    _gate(biz)
    try:
        got = questions_for(biz, str(session.user.id), chapter)
    except LookupError:
        raise HTTPException(503, "The questions couldn't be read just now. Try again in a minute.")
    if got is None:
        raise HTTPException(404, "No chapter by that id.")
    return got


@router.put("/{chapter}/answers")
def guide_answer_save(chapter: str, business_id: str, body: Dict[str, Any] = Body(...),
                      session: UserSession = Depends(sb_clients.authed_request),
                      biz: Dict[str, Any] = Depends(business_access("member"))):
    _gate(biz)
    try:
        out = save(biz, str(session.user.id), chapter, str(body.get("question") or ""), body.get("answer"),
                   for_id=str(body.get("for_id") or ""), clear=bool(body.get("clear")))
    except LookupError:
        raise HTTPException(503, "The answer couldn't be saved just now. Try again in a minute.")
    if not out.get("ok"):
        raise HTTPException(out.get("status") or 400, out.get("why") or "That answer couldn't be saved.")
    return out
