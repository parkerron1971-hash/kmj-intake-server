"""chief_guide_answer.py — Chief saves a church's answer to one of its guidebook's guided questions (mission M-15).

    guide_answer {chapter, question, answer, for?} ... one answer, on the person's own word, through the same
                                                       save as the Help Center (church_guide_answers.save):
                                                       the same walls, the same kinds
    guide_answer {chapter, question, for?, clear: true}  takes an answer back

The questions a login may answer are in the guidebook lookup's "At our church" part (section "ours"), with
their ids. `for` is the team or group it's for, by name or id, when the login answers for more than one.
A question whose answer is a fact the system keeps (a group's co-leader) says the record's own verb to call
next, which asks the person first as the page does; this verb never writes the record itself.

Never unattended. Undo puts back the answer before (or takes it back when there was none).
Switched by CHURCH_GUIDE_ANSWERS: off | owner | on (default owner).
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict

VERB = "guide_answer"
PROGRESS = {VERB: "saving your church's answer"}


def open_here(business_id: Any) -> bool:
    import church_guide_answers
    return church_guide_answers.church_open(business_id)


def _fail(msg: str) -> Dict[str, Any]:
    return {"type": VERB, "failed": True, "result": f"Failed: {msg}", "label": msg[:80]}


def _for_id(business: Dict[str, Any], said: str) -> str:
    """A team or group named in words, to its id ("" when none matches; the save then lists the choices)."""
    import church_guide_answers as cga
    said = str(said or "").strip()
    if not said:
        return ""
    names, _ = cga._groups(str(business["id"]))
    if said in names:
        return said
    low = said.lower()
    hits = [g for g, n in names.items() if n.lower() == low] or [g for g, n in names.items() if low in n.lower()]
    return hits[0] if len(hits) == 1 else ""


def _run(action: Dict[str, Any], uid: str, biz: Dict[str, Any]) -> Dict[str, Any]:
    import church_follow_up as cfu
    import church_guide_answers as cga
    import sb_clients
    from urllib.parse import quote
    bid = str((biz or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{quote(bid, safe='')}"
                                        "&select=id,name,type,settings,owner_id&limit=1")
    if not isinstance(rows, list):
        return _fail("the church couldn't be read just now. Try again in a minute.")
    if not rows or not cfu.is_church(rows[0]):
        return _fail("guided questions are for churches.")
    business = rows[0]
    for_id = _for_id(business, str(action.get("for") or action.get("for_id") or ""))
    out = cga.save(business, uid, str(action.get("chapter") or ""), str(action.get("question") or ""),
                   action.get("answer"), for_id=for_id, clear=bool(action.get("clear")))
    if not out.get("ok"):
        return _fail(out.get("why") or "that answer couldn't be saved.")
    import church_guidebook as gb
    ch = gb.chapters()[out["chapter"]]
    q = next(x for x in ch["questions"] if x["id"] == out["question"])
    whom = f" for {out['for']}" if out.get("for_id") else ""
    if action.get("clear"):
        text = f"Took back the answer to “{q['ask']}”{whom}."
    else:
        text = f"Saved{whom}: “{q['ask']}” {out['said']}. It's in the guidebook's At our church for {ch['title']}."
    if out.get("then"):
        text += (f" The answer is also a record the system keeps: to make it so, call {out['then']['verb']} for "
                 "that group and person on their yes (it asks the person first, as the page does).")
    return {"type": VERB, "result": text, "label": f"Saved an answer in {ch['title']}"[:80],
            "chapter": out["chapter"], "question": out["question"], "for_id": out["for_id"],
            "before": out.get("before"), "then": out.get("then")}


async def handle(client, biz, action) -> Dict[str, Any]:
    action = action or {}
    if action.get("_unattended"):
        return _fail("a church's answers are saved on someone's own word, in the conversation.")
    import church_guide_answers as cga
    if cga.mode() == "off" or not open_here((biz or {}).get("id")):
        return _fail("the guided questions aren't switched on here yet.")
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail("answers are saved for someone signed in to the church.")
    try:
        return await asyncio.to_thread(_run, action, uid, biz)
    except LookupError:
        return _fail("the church's teams couldn't be read just now. Try again in a minute.")
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_guide_answer] failed: {type(e).__name__}", flush=True)
        return _fail("that answer couldn't be saved just now. Try again in a minute.")


handle.open_here = open_here
HANDLERS = {VERB: handle}

PROMPT = (
    " GUIDED QUESTIONS: each chapter's \"At our church\" part (guidebook {chapter, section: \"ours\"}) has the "
    "church's own answers and the questions this login can still answer, with their ids. When someone gives an "
    "answer, or says yes to your offer to save one, save it: "
    "[ACTION:{\"type\":\"guide_answer\",\"chapter\":\"serving\",\"question\":\"arrive\",\"answer\":\"9:15 am\","
    "\"for\":\"Welcome Team\"}]. Only on their word, one question at a time; the records win if an answer "
    "disagrees with them.")
