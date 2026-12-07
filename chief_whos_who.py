"""chief_whos_who.py — Chief's one lookup for who does what at a church (mission M-15).

Kevin, 2026-12-01: Chief must know each church's people, their roles and what they're responsible for, at
every church. Before this, "who leads the greeters?" took five or six reads, each with its own name matcher,
and "what am I responsible for?" had no read at all (kai/reviews/M-15-chief-people-roles.md).

    whos_who {thing}  ...... who holds it: "who leads the greeters?", "who does the van?"
    whos_who {person} ...... what someone does: their roles, duties, teams, who they answer to
    whos_who {me: true} .... the same for the one asking: "what am I responsible for?", "who do I answer to?"
    whos_who {topic} ....... who to go to: "who do I go to about a broken door?"
    whos_who {..., playbook: true}
                             the role's playbook (church_playbooks): what it's responsible for, its week, where it's
                             done and what Chief can do there, who they answer to, what isn't theirs. "Teach me my
                             role" is {me: true, playbook: true}
    whos_who {me: true, playbook: true, step: 1-5}
                             "teach me my role", one part a turn (church_playbooks.lesson): the role, your week,
                             where it's done, one real thing now, who to go to. Each part names the next. Offered
                             once, unasked, on someone's first chat after a role is given (teach_offer)

A read for anyone signed in to the church: the assembled who's who (church_whos_who) as this login may see it,
filtered before Chief sees it, sized to fit one result. Its result is the receipt the answer check reads, so a
true "Della leads Welcome" is never cut. Names in it are the church's words: defused like every church read.

The switches: CHIEF_WHOS_WHO off | owner | on, and CHIEF_ROLE_PLAYBOOKS the same for the playbook and "teach
me my role" (it needs the who's who on too). Both on for every church since 2026-12-02 (Kevin's "push for
everyone" after his tenth and eleventh calls, docs/M-15-PUSH-LIST.md); owner is the platform owner's own
churches only, the rollback.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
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
        "topic": {"type": "string", "description": "What they need help with, for who to go to"},
        "playbook": {"type": "boolean", "description": (
            "true for the role's playbook: what it's responsible for, its week, where it's done and what you can "
            "do there, who they answer to, what isn't theirs. \"Teach me my role\" and \"what am I supposed to "
            "do?\" are me: true with this; \"what does a greeter do?\" is thing with this")},
        "step": {"type": "integer", "description": (
            "With me: true and playbook: true, teach their role one part at a time: 1 the role, 2 their week, "
            "3 where it's done, 4 one real thing now, 5 who to go to. Each part says the next")}}},
}

PROGRESS = {VERB: "reading who does what"}


def mode() -> str:
    m = (os.environ.get("CHIEF_WHOS_WHO") or "on").strip().lower()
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


def playbooks_mode() -> str:
    if mode() == "off":
        return "off"
    m = (os.environ.get("CHIEF_ROLE_PLAYBOOKS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def playbooks_open(business_id: Any) -> bool:
    """The playbook: its own switch, read the way church_open reads the who's who's; both must be open."""
    m = playbooks_mode()
    if m == "off" or not business_id or not church_open(business_id):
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
    if action.get("playbook") in (True, "true", "yes", 1):
        if not playbooks_open(business["id"]):
            return _fail("role playbooks aren't switched on for Chief here yet. Answer from who does what "
                         "(whos_who without playbook) instead.")
        try:
            step = int(action.get("step") or 0)
        except (TypeError, ValueError):
            step = 0
        return _playbook(business, pic, me, thing=thing or topic, person="" if mine else person, mine=mine,
                         step=step if mine and 1 <= step <= 5 else 0)
    ans = ww.answer(pic, me, thing=thing, person="" if mine else person, mine=mine, topic=topic)
    for gap in ans["gaps"]:
        # The weekly "Chief couldn't answer" list reads these (M-15 §6); names stay out of the log.
        print(f"[whos_who] not recorded at {str(business['id'])[:8]}: {gap[:60]}", flush=True)
    said = thing or person or topic or "me"
    return {"type": VERB, "result": untrusted_text.defuse(ans["text"]),
            "label": f"Who does what: {said}"[:80], "nav": NAV_LEADERS, "found": ans["found"]}


def _allowed_for_turn():
    """The asker's own lane (chief_areas): a verb their login can't use isn't offered in their playbook."""
    try:
        import chief_areas
        scope = chief_areas.current()
    except Exception:  # noqa: BLE001
        return None
    if scope is None:
        return None
    return lambda verb: chief_areas.refusal(verb, {}, scope) is None


def _playbook(business: Dict[str, Any], pic: Any, me: Dict[str, Any], *, thing: str, person: str,
              mine: bool, step: int = 0) -> Dict[str, Any]:
    """The playbook for a thing, a person or the asker, as this login may see it."""
    import church_over as co
    import church_playbooks as pb
    import church_whos_who as ww
    import untrusted_text
    bid = business["id"]
    try:
        defs = co.Church(business).defs or []
    except Exception:  # noqa: BLE001 — without the role library a role's playbook is left out, not the rest
        defs = []
    church = ww._plain(business.get("name")) or "the church"
    said = thing or person or "me"
    text, found = "", 0
    if mine:
        p = pic.people.get(me["key"]) if me.get("key") else None
        if not p:
            text = ("Your login isn't tied to a person on the church's roll yet, so no role of yours is recorded. "
                    "The owner or an Admin can link it in Logins & areas.")
        elif step:
            got = pb.lesson(pic, p, step, business_id=bid, defs=defs, church=church, allowed=_allowed_for_turn())
            text, found = got["text"], got["found"]
            said = f"teach me my role, part {step}"
        else:
            got = pb.person_playbook(pic, p, business_id=bid, defs=defs, church=church,
                                     allowed=_allowed_for_turn(), you=True)
            text, found = got["text"], got["found"]
    elif person:
        hits = ww.find_people(pic, person)
        if not hits:
            text = f"No one named “{person}” is in the church's who's who, so there's no playbook to read."
        elif len(hits) > 1:
            text = (f"{len(hits)} people match “{person}”: " + ", ".join(h["name"] for h in hits[:ww.SHOW_NAMES])
                    + ". Ask with their whole name.")
        else:
            p = hits[0]
            if not ww._may_see_duties(me, p):
                # Another's office duties, and their serving on a team that isn't the asker's (Kevin's D1, D2).
                p = {**ww.seen(pic, p, me), "seat": None}
            own = ww._is_me(p.get("key"), me)            # asked by their own name: it's theirs, said as "you"
            got = pb.person_playbook(pic, p, business_id=bid, defs=defs, church=church,
                                     allowed=_allowed_for_turn() if own else None, you=own,
                                     me_key=me.get("key") or "")
            text, found = got["text"], got["found"]
    else:
        blocks = [b for b in (pb.playbook(pic, t, business_id=bid, defs=defs, church=church, me_key=me.get("key") or "")
                              for t in ww.find_things(pic, thing, top=2)) if b]
        if not blocks:
            g = pb.generic(thing)
            if g:
                g["answers"].append("nobody here is recorded in it by that name; who to go to: "
                                    + "; ".join(pb._around(pic)))
                blocks = [pb.render(g, pb.chief_can(g["verbs"], bid))]
        text = pb._fit(blocks) if blocks else (
            f"No role, group, team, Sunday role or office duty called “{thing}” is recorded here, so there's no "
            "playbook for it yet. The owner or an Admin can give the role on Leaders & roles.")
        found = len(blocks)
    if not found:
        print(f"[whos_who] no playbook at {str(bid)[:8]}: {said[:60]}", flush=True)
    return {"type": VERB, "result": untrusted_text.defuse(text), "label": f"Playbook: {said}"[:80],
            "nav": NAV_LEADERS, "found": found}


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
    "everyday words work, and it is filtered for this login.{drill} \"Nobody is recorded\" is an answer.")
# The verbs to drill in with, each named only where it answers (chief_truth._switched_off, each handler's own
# open_here): everyone_who_leads is CHIEF_GROUP_LEADS's, job_of and whose_job job descriptions' (CHURCH_ASSIGNMENTS).
# A church with the who's who and not those isn't sent to a verb that refuses (the M-15 review's M2).
DRILL_VERBS = ("list_map", "everyone_who_leads", "job_of", "whose_job")


def _drill(business: Dict[str, Any]) -> str:
    try:
        import chief_of_staff
        import chief_truth
        handlers = chief_of_staff.ACTION_HANDLERS
        bid = (business or {}).get("id")
        verbs = [v for v in DRILL_VERBS if v in handlers and not chief_truth._switched_off(handlers[v], bid)]
    except Exception:  # noqa: BLE001 — can't tell: name none
        verbs = []
    if not verbs:
        return ""
    named = verbs[0] if len(verbs) == 1 else ", ".join(verbs[:-1]) + " and " + verbs[-1]
    return f" Don't chain {named} for those; use {'it' if len(verbs) == 1 else 'them'} to drill in or before a change."


def _block_head(business: Dict[str, Any]) -> str:
    return BLOCK_HEAD.format(drill=_drill(business))
PLAYBOOK_LINE = (
    " Playbooks are on here too: for \"teach me my role\", \"what am I supposed to do?\" or \"what does a greeter "
    "do?\", call whos_who with playbook: true (me: true for the asker). To teach their role, call it with me: "
    "true, playbook: true, step: 1, then step 2 to 5 as they say yes to each part, one part a turn.")
TEACH_OFFER = (
    " NEW IN A ROLE: this person was given a role recently and this is their first chat since. Once, early in your "
    "reply and after their question, offer to walk them through it (\"Want me to teach you your role? Five short "
    "parts.\"). On a yes, whos_who with me: true, playbook: true, step: 1. Don't offer again if they pass.")

QUESTIONS_OFFER = (
    " After the last part (or if they pass on it), offer once to save their team's answers to their chapter's guided "
    "questions (\"Want to save a few answers about how your team does things, so I can tell people?\"): the "
    "questions are in guidebook {chapter, section: \"ours\"}, one at a time, each saved with guide_answer.")


def questions_offer(business_id: Any) -> str:
    """The guided questions' offer, after "teach me my role", where they're switched on (church_guide_answers)."""
    try:
        import church_guide_answers
        return QUESTIONS_OFFER if church_guide_answers.church_open(business_id) else ""
    except Exception:  # noqa: BLE001 — no offer is today's Chief
        return ""


OFFER_DAYS = 30            # a role given longer ago than this is not new
STARTS_SECONDS = 600       # a login's latest role start, kept per replica
_STARTS: Dict[Tuple[str, str], Tuple[float, Optional[str]]] = {}


def _latest_start(business_id: str, contact_id: str) -> Optional[str]:
    """When this person was last given a role: a leader role said yes to (or given), or made a group's leader.
    None when nothing or a read fails. Kept ten minutes."""
    import time
    from urllib.parse import quote
    import sb_clients
    key = (business_id, contact_id)
    hit = _STARTS.get(key)
    if hit and time.monotonic() - hit[0] < STARTS_SECONDS:
        return hit[1]
    b, c = quote(business_id, safe=""), quote(contact_id, safe="")
    roles = sb_clients.sb_get_as_service(f"/church_leader_roles?business_id=eq.{b}&contact_id=eq.{c}"
                                         "&status=eq.active&select=invited_at,answered_at&limit=50")
    leads = sb_clients.sb_get_as_service(f"/group_members?business_id=eq.{b}&contact_id=eq.{c}&role=eq.leader"
                                         "&select=created_at&limit=50")
    if not isinstance(roles, list) or not isinstance(leads, list):
        return None                                 # can't tell: not kept, asked again next turn
    times = [str(r.get("answered_at") or r.get("invited_at") or "") for r in roles]
    times += [str(r.get("created_at") or "") for r in leads]
    latest = max((t for t in times if t), default=None)
    if len(_STARTS) > 500:
        _STARTS.clear()
    _STARTS[key] = (time.monotonic(), latest)
    return latest


def _when(v: Any) -> Optional[datetime]:
    try:
        at = datetime.fromisoformat(str(v or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def teach_offer(business: Dict[str, Any], user_id: Any, pic: Any, now: Optional[datetime] = None) -> bool:
    """Whether to offer "teach me my role" on this turn: a role given in the last OFFER_DAYS, and no saved turn of
    this login's since it was given. No store: this turn is saved, so the next one has a turn after the start and
    the offer isn't made again. Any read that fails is no offer."""
    try:
        key = pic.by_login.get(str(user_id or "")) or ""
        p = pic.people.get(key) if key else None
        if not p or not p.get("contact_id"):
            return False
        start = _when(_latest_start(str(business["id"]), str(p["contact_id"])))
        now = now or datetime.now(timezone.utc)
        if not start or not (timedelta(0) <= now - start <= timedelta(days=OFFER_DAYS)):
            return False
        import church_skills
        rows = church_skills._saved_turns(business["id"], user_id, 1)
        if rows is None:
            return False
        last = church_skills._ended(rows[0]) if rows else None
        return last is None or last < start
    except Exception as e:  # noqa: BLE001 — no offer is today's Chief
        print(f"[chief_whos_who] the offer wasn't read: {type(e).__name__}", flush=True)
        return False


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
        pic = ww.picture(business)
        me = pic.by_login.get(str(user_id)) or (
            pic.owner_key if str((business or {}).get("owner_id") or "") == str(user_id) else "")
        directory = ww.directory(pic, max_chars=900, me=me)
        tail = f"\nWho leads what (from the church's records): {untrusted_text.defuse(directory)}" if directory else ""
        books = playbooks_open((business or {}).get("id"))
        head = _block_head(business) + (PLAYBOOK_LINE if books else "")
        if books and teach_offer(business, user_id, pic):
            head += TEACH_OFFER + questions_offer((business or {}).get("id"))
            print(f"[whos_who] teach-me offered at {str(business['id'])[:8]}", flush=True)
        return head + tail + "\n"
    except Exception as e:  # noqa: BLE001 — a read that fails leaves it out, never the turn
        print(f"[chief_whos_who] the turn's block wasn't read: {type(e).__name__}", flush=True)
        return ""
