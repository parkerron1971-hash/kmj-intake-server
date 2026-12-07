"""chief_guidebook.py — Chief's one lookup into the guidebook (mission M-15).

    guidebook {chapter} ............ the whole chapter, in its fixed order: what it is, who uses it, the how-tos
                                     by name, common questions, what Chief can do there and not yet, off-limits,
                                     related
    guidebook {chapter, section} ... one part ("chief", "off-limits") or one how-to ("how/offer-an-open-spot")

A read for anyone signed in to the church, filtered to the login's walls before Chief sees it (church_guidebook,
the screens' own `sees`, the login's areas and duties, and the verbs its lane allows). Its result is the receipt
the answer check reads. The table of contents is in Chief's instructions (church_guidebook.toc_block).

Switched by CHIEF_GUIDEBOOK: off | owner | on (default owner: Love City, for Kevin's testing).
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional, Tuple

VERB = "guidebook"
VERBS = (VERB,)
NOT_ON = "The guidebook isn't switched on for Chief here yet."

TOOL = {
    "name": VERB,
    "description": (
        "Opens a chapter of this church's guidebook (the same book as its Help Center), as this login may see it. "
        "Changes nothing. Call it for how a part of the system works, what it's for, who uses it, the steps to do "
        "something, or what you can and can't do there. chapter: an id from THE GUIDEBOOK's table of contents "
        "(\"serving\", \"money-out\"), or everyday words. section: one part (what, who, how, questions, chief, "
        "off-limits, related) or one how-to (\"how/offer-an-open-spot\")."),
    "input_schema": {"type": "object", "properties": {
        "chapter": {"type": "string", "description": "A chapter id from the table of contents, or everyday words"},
        "section": {"type": "string", "description": "Optional: one part, or how/<answer id> for one how-to"},
        "language": {"type": "string", "enum": ["en", "es"],
                     "description": "Optional: es for the Spanish chapter, where the church speaks Spanish"}},
        "required": ["chapter"]},
}

PROGRESS = {VERB: "reading the guidebook"}


def open_here(business_id: Any) -> bool:
    import church_guidebook
    return church_guidebook.open_here(business_id)


def _fail(msg: str) -> Dict[str, Any]:
    return {"type": VERB, "failed": True, "result": f"Failed: {msg}", "label": msg[:80]}


def _open(biz: Any, action: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any], str]:
    """(a refusal or None, the church's row, the signed-in login): someone signed in, a church, the switch open."""
    import church_guidebook as gb
    if action.get("_unattended"):
        return _fail("the guidebook is read when someone at the church asks."), {}, ""
    if gb.mode() == "off":
        return _fail(NOT_ON), {}, ""
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail("the guidebook is for someone signed in to the church."), {}, ""
    import sb_clients
    from urllib.parse import quote
    bid = str((biz or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{quote(bid, safe='')}"
                                        "&select=id,name,type,settings,owner_id&limit=1")
    if not isinstance(rows, list):
        return _fail("the church couldn't be read just now. Try again in a minute."), {}, ""
    import church_follow_up as cfu
    if not rows or not cfu.is_church(rows[0]):
        return _fail("the guidebook is for churches."), {}, ""
    if not gb.church_open(bid):
        return _fail(NOT_ON), {}, ""
    return None, rows[0], uid


def _scope():
    """The login's lane (chief_areas.current, set for the turn): None is the whole church (the owner, an Admin).
    A lane that can't be read refuses the read (LookupError), never opens every page."""
    try:
        import chief_areas
        return chief_areas.current()
    except Exception:  # noqa: BLE001
        raise LookupError("scope")


def _spanish(business: Dict[str, Any], action: Dict[str, Any]) -> bool:
    """Asked in Spanish where the church's languages are switched on (church_languages, M-15 PR 8)."""
    if str(action.get("language") or "").strip().lower() != "es":
        return False
    try:
        import church_languages
        return church_languages.church_open(business.get("id"))
    except Exception:  # noqa: BLE001 — can't tell: English
        return False


def _es_of(chapter_id: str) -> Optional[Dict[str, Any]]:
    import church_guidebook as gb
    return next((t for t in gb.translations().values() if t.get("translates") == chapter_id), None)


def _in_spanish(ch: Dict[str, Any]) -> Dict[str, Any]:
    """The chapter with its Spanish written parts where a translation has them; the pages, verbs and how-tos
    stay the English chapter's (one source per fact)."""
    es = _es_of(ch["id"])
    if not es:
        return ch
    return {**ch, **{k: es[k] for k in ("title", "what", "off_limits", "common", "spoken") if es.get(k)}}


def _read(business: Dict[str, Any], uid: str, action: Dict[str, Any]) -> Dict[str, Any]:
    import church_findway as cf
    import church_guidebook as gb
    said = str(action.get("chapter") or "").strip()[:120]
    if not said:
        return _fail("say which chapter: an id from the table of contents, or a few words.")
    ch = gb.find(said)
    if not ch:
        return _fail(f"no chapter matches “{said}”. Use an id from THE GUIDEBOOK's table of contents.")
    section = str(action.get("section") or "").strip()[:120]
    if not section and "#" in said:
        section = said.split("#", 1)[1]
    scope = _scope()
    duties = cf.duties_of(business, uid) if scope is not None else None
    allowed = None
    if scope is not None:
        import chief_areas
        allowed = lambda verb: chief_areas.refusal(verb, {}, scope) is None  # noqa: E731
    ours = ""
    if (not section or section.lower().lstrip("#") == "ours") and gb.readable(ch, scope, duties):
        import church_guide_answers
        ours = church_guide_answers.ours_for(business, uid, ch)
    spanish = _spanish(business, action)
    out = gb.chapter_text(_in_spanish(ch) if spanish else ch, section, scope=scope, duties=duties,
                          business_id=business["id"], allowed=allowed, ours=ours)
    if spanish and not _es_of(ch["id"]):
        out = {**out, "text": out["text"] + " (No Spanish chapter yet: say this in Spanish.)"}
    if not out["found"]:
        print(f"[guidebook] not found at {str(business['id'])[:8]}: {ch['id']}#{section[:40]}", flush=True)
    label = f"Guidebook: {ch['title']}" + (f" › {out['section']}" if out.get("section") else "")
    return {"type": VERB, "result": out["text"], "label": label[:80], "found": out["found"]}


async def handle(client, biz, action) -> Dict[str, Any]:
    action = action or {}
    refused, business, uid = await asyncio.to_thread(_open, biz, action)
    if refused:
        return refused
    try:
        return await asyncio.to_thread(_read, business, uid, action)
    except LookupError:
        return _fail("the guidebook couldn't be read for this login just now. Try again in a minute.")
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_guidebook] read failed: {type(e).__name__}", flush=True)
        return _fail("the guidebook couldn't be read just now. Try again in a minute.")


handle.open_here = open_here        # the answer check lists the verb only where this says yes
HANDLERS = {VERB: handle}
