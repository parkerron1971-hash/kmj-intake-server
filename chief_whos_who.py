"""chief_whos_who.py — Chief's one lookup for who does what at a church (mission M-15).

Kevin, 2026-12-01: Chief must know each church's people, their roles and what they're responsible for, at
every church. Before this, "who leads the greeters?" took five or six reads, each with its own name matcher,
and "what am I responsible for?" had no read at all (kai/reviews/M-15-chief-people-roles.md).

    whos_who {thing}  ...... who holds it: "who leads the greeters?", "who does the van?"
    whos_who {person} ...... what someone does: their roles, duties, teams, who they answer to
    whos_who {me: true} .... the same for the one asking: "what am I responsible for?", "who do I answer to?"
    whos_who {topic} ....... who to go to: "who do I go to about a broken door?"

A read for anyone signed in to the church: the assembled who's who (church_whos_who) as this login may see it,
filtered before Chief sees it, sized to fit one result. Its result is the receipt the answer check reads, so a
true "Della leads Welcome" is never cut. Names in it are the church's words: defused like every church read.

The switch: CHIEF_WHOS_WHO off | owner | on (default owner: the platform owner's own churches, for Kevin's
testing). "Push for everyone" is setting it to on (docs/M-15-PUSH-LIST.md).
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

NAV_LEADERS = {"tab": "operate", "sub": "leaders"}
NOT_ON = "The church's who's who isn't switched on for Chief here yet."
VERB = "whos_who"
VERBS = (VERB,)

TOOL = {
    "name": VERB,
    "description": (
        "Who does what at this church, from its own records (the office and its duties, every group's and team's "
        "leaders, serving places, Sunday roles, departments, roles), as this login may see it. Changes nothing. "
        "Call it FIRST for: who leads or does something (thing: \"the greeters\", \"the van\", \"kids\"), what "
        "someone does (person), what the person asking is responsible for or who they answer to (me: true), and "
        "who to go to about something (topic). Everyday words work (\"the screens\", \"the teens\"). \"Nobody is "
        "recorded\" is a true answer: say it and who can name someone, never guess a name."),
    "input_schema": {"type": "object", "properties": {
        "thing": {"type": "string", "description": "A group, team, place, ministry, role, duty or everyday word"},
        "person": {"type": "string", "description": "Someone's name, as said"},
        "me": {"type": "boolean", "description": "true for the person asking: their roles, duties, who they answer to"},
        "topic": {"type": "string", "description": "What they need help with, for who to go to"}}},
}

PROGRESS = {VERB: "reading who does what"}


def mode() -> str:
    m = (os.environ.get("CHIEF_WHOS_WHO") or "owner").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    """Off; the platform owner's own churches (member_asks.platform_church, kept ten minutes); or every
    church. A read that fails is a no."""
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


def open_here(business_id: Any) -> bool:
    """For the answer check's list of what Chief can do: on at this church, without a read (owner mode is the
    answer the turn's block already asked for). Can't tell is no."""
    m = mode()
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
    return {"type": VERB, "failed": True, "result": f"Failed: {msg}", "label": msg[:80], "nav": NAV_LEADERS}


def _open(biz: Any, action: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any], str]:
    """(a refusal or None, the church's row, the signed-in login). Someone signed in, never unattended; a church;
    the switch open for it."""
    if action.get("_unattended"):
        return _fail("the church's who's who is read when someone at the church asks."), {}, ""
    if mode() == "off":
        return _fail(NOT_ON), {}, ""
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail("the church's who's who is for someone signed in to the church."), {}, ""
    import sb_clients
    from urllib.parse import quote
    bid = str((biz or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{quote(bid, safe='')}"
                                        "&select=id,name,type,settings,owner_id&limit=1")
    if not isinstance(rows, list):
        return _fail("the church couldn't be read just now. Try again in a minute."), {}, ""
    import church_follow_up as cfu
    if not rows or not cfu.is_church(rows[0]):
        return _fail("the who's who is for churches."), {}, ""
    if not church_open(bid):
        return _fail(NOT_ON), {}, ""
    return None, rows[0], uid


def _seat(business: Dict[str, Any], uid: str) -> Optional[str]:
    if uid and uid == str(business.get("owner_id") or ""):
        return "owner"
    import church_over as co
    return co.Church(business).role(uid)


def _read(business: Dict[str, Any], uid: str, action: Dict[str, Any]) -> Dict[str, Any]:
    import church_whos_who as ww
    import untrusted_text
    seat = _seat(business, uid)
    if not seat:
        return _fail("the church's who's who is for someone with a login at this church.")
    pic = ww.picture(business)
    me = ww.asker(pic, user_id=uid, seat=seat)
    thing = ww._plain(action.get("thing"))[:120]
    person = ww._plain(action.get("person"))[:80]
    topic = ww._plain(action.get("topic"))[:160]
    mine = action.get("me") in (True, "true", "yes", 1) or person.lower() in ("me", "myself", "i")
    if not (thing or person or topic or mine):
        return _fail("say what or who to look up: a thing, a person, me, or a topic.")
    ans = ww.answer(pic, me, thing=thing, person="" if mine else person, mine=mine, topic=topic)
    for gap in ans["gaps"]:
        # The weekly "Chief couldn't answer" list reads these (M-15 §6); names stay out of the log.
        print(f"[whos_who] not recorded at {str(business['id'])[:8]}: {gap[:60]}", flush=True)
    said = thing or person or topic or "me"
    return {"type": VERB, "result": untrusted_text.defuse(ans["text"]),
            "label": f"Who does what: {said}"[:80], "nav": NAV_LEADERS, "found": ans["found"]}


async def handle(client, biz, action) -> Dict[str, Any]:
    action = action or {}
    refused, business, uid = await asyncio.to_thread(_open, biz, action)
    if refused:
        return refused
    try:
        return await asyncio.to_thread(_read, business, uid, action)
    except LookupError:
        return _fail("the church's who's who couldn't be read just now. Try again in a minute; never guess a name.")
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_whos_who] read failed: {type(e).__name__}", flush=True)
        return _fail("the church's who's who couldn't be read just now. Try again in a minute.")


handle.open_here = open_here        # the answer check lists the verb only where this says yes
HANDLERS = {VERB: handle}


# ─── The turn's block ─────────────────────────────────────────────────

BLOCK_HEAD = (
    "WHO'S WHO (on here). For who leads or does something, what someone does, what the person asking is "
    "responsible for or who they answer to, and who to go to about something, call whos_who FIRST: one read, "
    "everyday words work, and it is filtered for this login. Don't chain list_map, everyone_who_leads, job_of "
    "and whose_job for those; use them to drill in or before a change. \"Nobody is recorded\" is an answer.")


def turn_line(business: Dict[str, Any], user_id: Any) -> str:
    """The block for this turn's tail, with the church's directory (who leads what) when it is short enough,
    only where the switch is open for this church; '' otherwise and on any failure."""
    try:
        if not user_id or mode() == "off":
            return ""
        import church_follow_up as cfu
        if not cfu.is_church(business or {}) or not church_open((business or {}).get("id")):
            return ""
        import church_whos_who as ww
        import untrusted_text
        directory = ww.directory(ww.picture(business), max_chars=900)
        tail = f"\nWho leads what (from the church's records): {untrusted_text.defuse(directory)}" if directory else ""
        return BLOCK_HEAD + tail + "\n"
    except Exception as e:  # noqa: BLE001 — a read that fails leaves it out, never the turn
        print(f"[chief_whos_who] the turn's block wasn't read: {type(e).__name__}", flush=True)
        return ""
