"""chief_church_documents.py — Chief answers from the church's documents (M-17 PR 2).

Kevin, 2026-12-04, on the Church documents design: Chief answers from the bylaws and policies, quoting the line
and naming the version, and only from what the person asking may see.

    church_documents {q} .... the passages that hold every word asked, in the version in effect of each document
                              in effect this login may see and the office lets Chief answer from (church_documents
                              .search, chief=True, the library's own wall: outside the office never a draft, a
                              retired paper or a version still to start; a board's papers only to that board and
                              whoever sees every board). Each passage comes with its document, version, the day it
                              took effect and the part it's under, so the answer quotes it and names them

A read for anyone signed in to the church. Its result is the receipt the answer check reads. The words are the
church's own: defused like every church read. A scan has no words to search, and says so in the library, not here.

Switched by CHURCH_DOCUMENTS itself (church_documents.church_open): Chief reads where the office can.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Tuple

VERB = "church_documents"
VERBS = (VERB,)
NAV = {"tab": "operate", "sub": "documents"}
NOT_ON = "The church's documents aren't switched on here yet."
HITS_MAX = 6

TOOL = {
    "name": VERB,
    "description": (
        "Searches this church's own documents (bylaws, policies, agreements, the board's papers) for what they say, "
        "as this login may see them: only each document's version in effect. Changes nothing. Call it FIRST for "
        "\"what do our bylaws say about…\", \"what's the policy on…\", \"how many adults have to be in the room\", "
        "\"who can vote\", \"can we rent the hall\". q: the words to find (\"quorum\", \"two adults\", \"rides\"). "
        "Answer by quoting the line in quotation marks and naming the document and its version (\"the Child Safety "
        "Policy, version 3, says …\"). Nothing found is an answer: say the church's documents you can read don't "
        "say, and that the office keeps them; never answer a policy question from general knowledge as if it were "
        "the church's."),
    "input_schema": {"type": "object", "properties": {
        "q": {"type": "string", "description": "The words to find: two or three plain words work best"}},
        "required": ["q"]},
}

PROGRESS = {VERB: "reading the church's documents"}


def open_here(business_id: Any) -> bool:
    """For the answer check's list of what Chief can do: on at this church, without a read. Can't tell is no."""
    import church_documents as cd
    m = cd.mode()
    if not business_id or m == "off":
        return False
    if m == "on":
        return True
    try:
        import member_asks
        return member_asks.platform_church_kept(business_id) is True
    except Exception:  # noqa: BLE001
        return False


def _fail(msg: str) -> Dict[str, Any]:
    return {"type": VERB, "failed": True, "result": f"Failed: {msg}", "label": msg[:80], "nav": NAV}


NOT_HERE = "there's no document library like that for this business."


def _a_church(biz: Any) -> Optional[bool]:
    """Whether this business is a church: from its row when it came with its type, else one read. None: can't tell."""
    import church_follow_up as cfu
    row = biz if isinstance(biz, dict) and biz.get("type") else None
    if row is None:
        import sb_clients
        got = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{str((biz or {}).get('id') or '')}&select=id,type&limit=1")
        if not isinstance(got, list):
            return None
        row = got[0] if got else {}
    return cfu.is_church(row)


def _open(biz: Any, action: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """(a refusal or None, the login's standing in the library: church_documents._access, its own walls)."""
    church = _a_church(biz)
    if church is False:
        return _fail(NOT_HERE), {}              # a barber never hears about church documents (the review's N8)
    if action.get("_unattended"):
        return _fail("the church's documents are read when someone at the church asks."), {}
    import church_documents as cd
    if church is None:
        return _fail("the church's documents couldn't be read just now. Try again in a minute."), {}
    if cd.mode() == "off":
        return _fail(NOT_ON), {}
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail("the church's documents are for someone signed in to the church."), {}
    from auth_supabase import AuthedUser
    from fastapi import HTTPException
    try:
        me = cd._access(str((biz or {}).get("id") or ""), AuthedUser(id=uid, email="", role="authenticated"))
    except HTTPException as e:
        if e.status_code == 503:
            return _fail("the church's documents couldn't be read just now. Try again in a minute."), {}
        if e.status_code == 404 and e.detail == cd.NOT_CHURCH:
            return _fail("church documents are for churches."), {}
        return _fail(NOT_ON if e.status_code == 404 else "the church's documents are for a login at this church."), {}
    return None, me


def answer_text(church: str, q: str, hits: List[Dict[str, Any]]) -> str:
    if not hits:
        return (f"None of {church}'s documents you can read say anything about “{q}”. Say so plainly, and that the "
                "office keeps the church's documents; don't answer from general knowledge as if it were the church's. "
                "A scanned PDF can't be searched: the office can open it on the Church documents page.")
    lines = [f"From {church}'s documents, the version in effect of each (only what this login may see). Quote the "
             "line and name the document and its version:"]
    for h in hits[:HITS_MAX]:
        where = f", under “{h['section']}”" if h.get("section") else ""
        since = f", in effect since {h['since']}" if h.get("since") else ""
        version = f", version {h['n']}" if h.get("n") else ""
        lines.append(f"- {h['title']}{version}{since}{where}: “{h.get('snippet') or ''}”")
    if len(hits) > HITS_MAX:
        lines.append(f"({len(hits) - HITS_MAX} more passages say it too: ask with more words to narrow it.)")
    return "\n".join(lines)


def _read(me: Dict[str, Any], action: Dict[str, Any]) -> Dict[str, Any]:
    import church_documents as cd
    import untrusted_text
    q = cd._plain(action.get("q") or action.get("query"))[:120]
    if not q:
        return _fail("say what to look for in the church's documents: a few plain words.")
    got = cd.search(me, q, chief=True)
    hits = [h for h in got.get("hits") or [] if h.get("n")]       # quoted only from a version in effect
    church = cd._plain(me["biz"].get("name")) or "the church"
    if not hits:
        print(f"[church_documents] Chief found nothing at {str(me['biz']['id'])[:8]}", flush=True)
    return {"type": VERB, "result": untrusted_text.defuse(answer_text(church, got.get("q") or q, hits)),
            "label": f"Church documents: {q}"[:80], "nav": NAV, "found": len(hits)}


async def handle(client, biz, action) -> Dict[str, Any]:
    action = action or {}
    refused, me = await asyncio.to_thread(_open, biz, action)
    if refused:
        return refused
    try:
        return await asyncio.to_thread(_read, me, action)
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_church_documents] read failed: {type(e).__name__}", flush=True)
        return _fail("the church's documents couldn't be read just now. Try again in a minute; never guess what "
                     "they say.")


handle.open_here = open_here        # the answer check lists the verb only where this says yes
HANDLERS = {VERB: handle}
