"""church_help_center.py — the Help Center reads the guidebook (mission M-15, PR 4's server half).

Kevin, 2026-12-02: the Help Center IS the guidebook, approved as mocked (kai/reviews/M-15-chief-guidebook.md,
section 2). People read the same chapters Chief opens with its lookup, walled the same way, so a pastor, an
Admin and a greeter each see their own version.

    GET /church/guidebook?business_id=...            the front page: "Start here" for this login, then the
                                                     chapters this login has, grouped the way a church thinks
    GET /church/guidebook/{chapter}?business_id=...  one chapter in its fixed parts, with their stable ids

The walls are the screens' (church_guidebook.readable / how_items: each page's `sees`, the login's areas and
duties): a chapter whose pages this login has none of is left off the front page and answers 403. "What Chief
can do here" is the chapter's verbs that exist, are switched on at this church and this login's lane allows, in
plain words (guidebook/plain.json). "At our church" is the church's answers (church_guide_answers) and the
questions this login may answer, when that switch is on.

Switched by CHIEF_GUIDEBOOK, the book's one switch (default owner: Love City). Off, the front page says
{"on": false} and the app keeps today's Help Center.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException

import sb_clients
from auth_supabase import UserSession
from business_access import business_access

router = APIRouter(prefix="/church/guidebook", tags=["church"])

PLAIN = Path(__file__).with_name("guidebook") / "plain.json"
WORDS_A_MINUTE = 200
START_READS = 4          # "Start here": at most this many chapters before the questions and Chief
SEAT_WORD = {"owner": "pastor", "admin": "office", "manager": "office"}


@lru_cache(maxsize=1)
def plain() -> Dict[str, str]:
    """Each Chief ability in plain words, by verb."""
    try:
        return dict(json.loads(PLAIN.read_text(encoding="utf-8")).get("verbs") or {})
    except Exception:  # noqa: BLE001 — CI holds the file; at runtime a verb without words is left out
        return {}


def minutes(ch: Dict[str, Any]) -> int:
    """About how long a chapter takes to read: its written parts and how-tos."""
    words = len(str(ch.get("what") or "").split()) + len(str(ch.get("spoken") or "").split())
    words += sum(len(q.split()) + len(a.split()) for q, a in ch.get("common") or [])
    words += sum(len(i["q"].split()) + len(i["a"].split()) for i in how_all(ch))
    return max(1, math.ceil(words / WORDS_A_MINUTE))


def how_all(ch: Dict[str, Any]) -> List[Dict[str, Any]]:
    import church_guidebook as gb
    return gb.how_items(ch, None)


def _path(p: str) -> Optional[str]:
    return None if not p or p.startswith("a module page") else p


def _seat_word(me: Dict[str, Any], leads: bool) -> str:
    seat = str(me.get("seat") or "")
    if seat in SEAT_WORD:
        return SEAT_WORD[seat]
    return "team leader" if leads else "member"


def _allowed(scope: Optional[Dict[str, Any]]):
    if scope is None:
        return None
    import chief_areas
    return lambda verb: chief_areas.refusal(verb, {}, scope) is None


def _me(biz: Dict[str, Any], uid: str) -> Dict[str, Any]:
    import church_guide_answers as cga
    try:
        return cga.login(biz, uid)
    except LookupError:
        raise HTTPException(503, "Your place at the church couldn't be read just now. Try again in a minute.")


def _gate(biz: Dict[str, Any]) -> bool:
    import church_follow_up as cfu
    import church_guidebook as gb
    if not cfu.is_church(biz):
        raise HTTPException(404, "not found")
    return gb.church_open(biz.get("id"))


def _answers_on(bid: str) -> bool:
    import church_guide_answers as cga
    try:
        return cga.mode() != "off" and cga.church_open(bid)
    except Exception:  # noqa: BLE001
        return False


def _open_questions(biz: Dict[str, Any], me: Dict[str, Any], mine: List[Dict[str, Any]]):
    """({chapter: questions this login may answer and nobody has}, whether it answers for a team or group),
    from one read of the answers, the groups and what this login leads."""
    import church_guide_answers as cga
    bid = str(biz["id"])
    if not cga.ready():
        return {}, False
    try:
        groups = cga._groups(bid)
        led = cga._led(bid, str(me.get("contact_id") or "")) if me.get("seat") in cga.LEADER_SEATS else set()
        rows = cga.read(bid)
    except LookupError:
        return {}, False
    if rows is None:
        return {}, False
    have = {(r["chapter"], r["question_id"], str(r.get("for_id") or "")) for r in rows}
    out: Dict[str, int] = {}
    leads = False
    for ch in mine:
        for q in ch.get("questions") or []:
            may = cga.targets(bid, me, ch, q, groups, led=led)
            leads = leads or (bool(may) and q["for"] != "church")
            n = sum(1 for t in may if (ch["id"], q["id"], t["id"]) not in have)
            if n:
                out[ch["id"]] = out.get(ch["id"], 0) + n
    return out, leads


def front_page(biz: Dict[str, Any], me: Dict[str, Any]) -> Dict[str, Any]:
    """The chapters this login has, grouped; and Start here: the chapters for this seat in the book's order, the
    chapters it has questions to answer in first, then the questions, then "teach me my role" with Chief."""
    import church_guidebook as gb
    bid = str(biz["id"])
    scope, duties = me.get("scope"), me.get("duties")
    mine = [ch for ch in gb.chapters().values() if gb.readable(ch, scope, duties)]
    groups: List[Dict[str, Any]] = []
    for ch in mine:
        if not groups or groups[-1]["name"] != ch["group"]:
            groups.append({"name": ch["group"], "chapters": []})
        groups[-1]["chapters"].append({"id": ch["id"], "title": ch["title"], "covers": ch.get("covers") or ""})

    open_q, leads = _open_questions(biz, me, mine) if _answers_on(bid) else ({}, False)
    word = _seat_word(me, leads)
    ranked = sorted((ch for ch in mine if word in (ch.get("for") or []) or ch["id"] in open_q),
                    key=lambda c: (c["id"] != "your-week", c["id"] not in open_q))
    start: List[Dict[str, Any]] = [{"kind": "read", "chapter": ch["id"], "title": ch["title"],
                                    "minutes": minutes(ch)} for ch in ranked[:START_READS]]
    for cid, n in open_q.items():
        start.append({"kind": "questions", "chapter": cid, "title": gb.chapters()[cid]["title"], "count": n})
    start.append({"kind": "chief", "ask": "Teach me my role"})
    return {"on": True, "as": word, "groups": groups, "chapters": len(mine), "start_here": start}


def chapter_page(biz: Dict[str, Any], uid: str, me: Dict[str, Any], ch: Dict[str, Any]) -> Dict[str, Any]:
    """One chapter in its fixed parts, as this login may see it."""
    import church_findway as cf
    import church_guide_answers as cga
    import church_guidebook as gb
    bid = str(biz["id"])
    scope, duties = me.get("scope"), me.get("duties")
    words = plain()
    can = [{"verb": v, "words": words[v]}
           for v in gb.chief_verbs(ch, bid, allowed=_allowed(scope)) if v in words]
    not_yet = []
    for n in ch.get("not_yet") or []:
        p = cf.page(n.get("page"))
        mine = bool(p) and cf.shown_to(p, scope, duties)
        not_yet.append({"does": str(n.get("does") or ""), "where": (p or {}).get("where") if mine else None,
                        "path": _path(cf._path(p)) if mine else None})
    chs = gb.chapters()
    related = [{"id": r, "title": chs[r]["title"]} for r in ch.get("related") or []
               if r in chs and gb.readable(chs[r], scope, duties)]
    ours: Dict[str, Any] = {"on": False}
    if _answers_on(bid):
        try:
            got = cga.questions_for(biz, uid, ch["id"], me=me) or {}
            rows = cga.read(bid, ch["id"]) or []
            names = cga._groups(bid)[0] if any(r.get("for_id") for r in rows) else {}
            qs = {q["id"]: q for q in ch.get("questions") or []}
            person = [str(r["answer"]) for r in rows if (qs.get(r["question_id"]) or {}).get("kind") == "person"]
            people = cga._names(bid, person)
            answers = [{"question": r["question_id"], "ask": qs[r["question_id"]]["ask"],
                        "for_id": r.get("for_id") or "", "for": names.get(str(r.get("for_id") or ""), ""),
                        "said": cga.said(qs[r["question_id"]], r.get("answer"), people),
                        "by": r.get("answered_name") or "", "when": str(r.get("answered_at") or "")[:10]}
                       for r in rows if r.get("question_id") in qs]
            ours = {"on": True, "ready": cga.ready(), "answers": answers, "questions": got.get("questions") or []}
        except LookupError:
            ours = {"on": True, "ready": False, "answers": [], "questions": []}
    return {
        "id": ch["id"], "title": ch["title"], "group": ch["group"], "covers": ch.get("covers") or "",
        "checked": str(ch.get("checked") or ""), "spoken": ch.get("spoken") or "",
        "what": ch.get("what") or "",
        "who": gb.who_part(ch),
        "ours": ours,
        "how": [{**i, "path": _path(i["path"])} for i in gb.how_items(ch, scope, duties)],
        "questions": [{"q": q, "a": a} for q, a in ch.get("common") or []],
        "chief": {"can": can, "not_yet": not_yet, "never": gb.never_lines(ch)},
        "off_limits": list(ch.get("off_limits") or []),
        "related": related,
    }


# ─── Routes ───────────────────────────────────────────────────────────

@router.get("")
def guidebook_front(business_id: str, session: UserSession = Depends(sb_clients.authed_request),
                    biz: Dict[str, Any] = Depends(business_access("viewer"))):
    import church_findway as cf
    if not _gate(biz):
        return {"on": False}
    uid = str(session.user.id)
    # The book as the app draws this login's menu here (church_findway.REACH and MENU), for this request only.
    token, menu = cf.bind_reach(session.user, biz.get("id")), cf.bind_menu(session.user, biz.get("id"))
    try:
        return front_page(biz, _me(biz, uid))
    finally:
        cf.MENU.reset(menu)
        cf.REACH.reset(token)


@router.get("/{chapter}")
def guidebook_chapter(chapter: str, business_id: str, session: UserSession = Depends(sb_clients.authed_request),
                      biz: Dict[str, Any] = Depends(business_access("viewer"))):
    import church_findway as cf
    if not _gate(biz):
        raise HTTPException(404, "The guidebook isn't switched on here yet.")
    token, menu = cf.bind_reach(session.user, biz.get("id")), cf.bind_menu(session.user, biz.get("id"))
    try:
        return _chapter_route(chapter, biz, str(session.user.id))
    finally:
        cf.MENU.reset(menu)
        cf.REACH.reset(token)


def _chapter_route(chapter: str, biz: Dict[str, Any], uid: str) -> Dict[str, Any]:
    import church_guidebook as gb
    ch = gb.chapters().get(str(chapter or "").split("#", 1)[0])
    if not ch:
        raise HTTPException(404, "No chapter by that id.")
    me = _me(biz, uid)
    if not gb.readable(ch, me.get("scope"), me.get("duties")):
        raise HTTPException(403, f"“{ch['title']}” isn't part of your areas. The pastor or an Admin handles it.")
    return chapter_page(biz, uid, me, ch)
