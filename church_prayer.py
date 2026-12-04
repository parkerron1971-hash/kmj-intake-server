"""church_prayer.py — prayer shared with the prayer team reaches a member who leads.

Kevin, 2026-10-17: "In a church always have prayer connected to Pastoral
roles and for Pastor to be able to assign a direct leaders to oversee prayer
request … create and Intercessor leader now." Design canvas
BKNqVVNiyxfAGAa7UAVWUC, boards 2, 5, 7.

    the person chooses ........ "Our prayer team may pray over this with you"
                                or "Keep this with the pastors only"
                                (ministry_care_requests.prayer_team)
    words about danger ........ needs_pastor: someone hurting themselves or
                                someone else, abuse, or a death. Always the
                                pastor's, never a member's (a database trigger
                                refuses the hand-off too)
    a shared request .......... handed to a member holding a role that takes
                                prayer_shared (the Intercessor leader), the one
                                with the fewest waiting first; due in a day
    they pray, and say so ..... "I prayed", "Send a note" (an email from the
                                church), or pass it to an intercessor who
                                answers to them
    they hear at once ......... the moment it's handed to them (or the office
                                hands it on, or it's passed to them): an app
                                notice on their phone, an email, and a text
                                where the church texts and they said yes.
                                Never the request's words. In the church's
                                quiet hours the app notice waits for the
                                morning and the rest goes after quiet hours
    nobody waits .............. the sweep tells them once; on the day, a
                                reminder; a day late, the role they answer to
                                is told; three days late, one more step up.
                                Never in quiet hours
    the pastor hears .......... when they pray or send a note: a line on the
                                bell and the phones of whoever works People &
                                care; the person who asked hears "Someone
                                prayed for you"

The office (Prayer & care, private_care.py) still sees every request; a
member who leads sees only the ones handed to them: the request, a first
name, and how to reach them only when the person asked for a call and the
role allows it. Emails never carry the request's words.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import church_history
import sb_clients

logger = logging.getLogger(__name__)

DUE_DAYS = 1
LATE_LADDER = ((0, 1, "nudged"), (1, 2, "overseer_told"), (3, 3, "next_up"))

_DANGER = re.compile(
    r"\b(abus(e|ed|es|ing|ive)|molest\w*|rap(e|ed|ing)|sexual(ly)? assault\w*|assault(ed)?|"
    r"beat(s|ing)? (me|us|her|him)|hits? (me|us|her|him)|threaten\w* (me|us|to kill)|kill (him|her|them|me)|"
    r"overdos\w*|died|passed away|death|funeral|murder\w*|suicid\w*)\b", re.IGNORECASE)


def needs_pastor(text: Any) -> bool:
    """Words about someone in danger, abuse, or a death: the pastor's,
    always, whatever the person chose. The crisis floor is the one the
    member app's messages use (msg_screen.CRISIS_RE)."""
    s = str(text or "")
    try:
        from msg_screen import CRISIS_RE
        if CRISIS_RE.search(s):
            return True
    except Exception:
        pass
    return bool(_DANGER.search(s))


def _yes(v: Any) -> bool:
    if isinstance(v, list):
        return any(_yes(x) for x in v)
    return str(v or "").strip().lower() in ("yes", "true", "1", "on", "team", "share")


def consent_columns(submission: Dict[str, Any], *, share: Any = None, wants_call: Any = None) -> Dict[str, Any]:
    """The three columns every new care request carries. A request is shared
    with the prayer team only when the person said so; one that needs a
    pastor is never shared."""
    sub = submission or {}
    fields = sub.get("fields") if isinstance(sub.get("fields"), dict) else {}
    shared = _yes(share if share is not None else (sub.get("prayer_team") or fields.get("share") or fields.get("prayer_team")))
    call = _yes(wants_call if wants_call is not None else (sub.get("wants_call") or sub.get("follow_up") or fields.get("follow_up")))
    text = " ".join(str(sub.get(k) or "") for k in ("prayer_request", "message", "request"))
    danger = needs_pastor(text)
    return {"prayer_team": bool(shared and not danger), "wants_call": bool(call), "needs_pastor": danger}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _q(v: Any) -> str:
    from urllib.parse import quote
    return quote(str(v), safe="")


def _rows(path: str) -> Optional[List[Dict[str, Any]]]:
    rows = sb_clients.sb_get_as_service(path)
    return rows if isinstance(rows, list) else None


def first_name(name: Any) -> str:
    s = " ".join(str(name or "").split())
    return (s.split(" ")[0] if s else "") or "Someone"


# ─── Handing a shared request to a member who leads ───────────────────

def _prayer_holders(biz: str, stream: str = "prayer_shared") -> Optional[List[Dict[str, Any]]]:
    """Active holders of roles that take this stream, with their role."""
    import church_follow_up as cfu
    import church_roles as cr
    defs = cr.defs(biz)
    holders = cfu.roles(biz)
    if defs is None or holders is None:
        return None
    keys = {d["key"] for d in defs if stream in (d.get("handles") or [])}
    return [h for h in holders if h["status"] == "active" and h["role"] in keys]


def _waiting(biz: str) -> Optional[Dict[str, int]]:
    rows = _rows(f"/ministry_care_requests?business_id=eq.{_q(biz)}&leader_contact_id=not.is.null"
                 "&leader_prayed_at=is.null&select=leader_contact_id&limit=2000")
    if rows is None:
        return None
    out: Dict[str, int] = {}
    for r in rows:
        k = str(r["leader_contact_id"])
        out[k] = out.get(k, 0) + 1
    return out


def on_new(business_id: str, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """After a care request is saved: hand it to a prayer leader when the
    person shared it and nothing in it needs a pastor. Never raises; the
    request is already saved for the office either way."""
    try:
        if not row or not row.get("id") or not row.get("prayer_team") or row.get("needs_pastor") or row.get("leader_contact_id"):
            return None
        biz = str(business_id)
        import church_follow_up as cfu
        bizs = _rows(f"/businesses?id=eq.{_q(biz)}&select=id,name,type&limit=1")
        if not bizs or not cfu.is_church(bizs[0]):
            return None
        people, load = _prayer_holders(biz), _waiting(biz)
        if people is None or load is None:
            logger.warning("prayer hand-off skipped: roles could not be read (business %s)", biz[:8])
            return None
        if not people:
            return None  # no one leads prayer yet: it waits with the pastor
        pick = sorted(people, key=lambda h: (load.get(h["contact_id"], 0), h["name"].casefold()))[0]
        now = _now()
        out = sb_clients.sb_patch_as_service(
            f"/ministry_care_requests?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz)}&leader_contact_id=is.null",
            {"leader_contact_id": pick["contact_id"], "leader_role": pick["role"], "leader_assigned_at": _iso(now),
             "leader_due_at": _iso(now + timedelta(days=DUE_DAYS)), "leader_late_level": 0, "updated_at": _iso(now)})
        if not (isinstance(out, list) and out):
            return None
        # History never carries the request, nor who asked
        church_history.note(biz, "church:prayer_handed", f"Handed a shared prayer request to {pick['name']}",
                            target_type="care_request", target_id=row["id"])
        tell_soon(biz, row["id"])
        return out[0]
    except Exception:
        logger.warning("prayer hand-off failed for business %s", str(business_id)[:8], exc_info=True)
        return None


# ─── The leader's side ────────────────────────────────────────────────

# leader_told_at too: without it the sweep read every late request as never
# told and told it again on each pass (a test database that ignores
# `select` hid it; 2026-12-04).
_SEL = ("id,created_at,submission,contact_id,prayer_team,wants_call,needs_pastor,leader_contact_id,leader_role,"
        "leader_assigned_at,leader_due_at,leader_told_at,leader_prayed_at,leader_noted_at,leader_late_level")


def _sees_reach(biz: str, role_key: str) -> bool:
    import church_roles as cr
    d = next((x for x in (cr.defs(biz) or []) if x["key"] == role_key), None)
    return bool(d and "reach" in (d.get("sees") or []))


def item(row: Dict[str, Any], *, reach: bool) -> Dict[str, Any]:
    """A request as a member who leads sees it: a first name, the words,
    where it came from, and how to reach them only when they asked for a
    call and the role may see that."""
    sub = row.get("submission") or {}
    can_reach = bool(row.get("wants_call") and reach)
    return {
        "id": str(row["id"]), "first": first_name(sub.get("name")),
        "text": " ".join(str(sub.get("prayer_request") or sub.get("message") or "").split())[:4000],
        "source": str(sub.get("source") or "Prayer request"), "created_at": row.get("created_at"),
        "due_at": row.get("leader_due_at"), "wants_call": bool(row.get("wants_call")),
        "phone": (sub.get("phone") or "") if can_reach else "", "email_ok": bool(sub.get("email")),
        "email": (sub.get("email") or "") if can_reach else "",
        "prayed_at": row.get("leader_prayed_at"), "noted_at": row.get("leader_noted_at"),
        "role": row.get("leader_role") or "",
    }


def leader_prayers(business_id: str, leader_contact_id: str) -> Optional[Dict[str, Any]]:
    """The Prayer list: requests handed to this member and not yet prayed,
    plus how many they prayed over in the last 30 days."""
    biz, lid = str(business_id), str(leader_contact_id)
    since = _iso(_now() - timedelta(days=30))
    rows = _rows(f"/ministry_care_requests?business_id=eq.{_q(biz)}&leader_contact_id=eq.{_q(lid)}"
                 f"&or=(leader_prayed_at.is.null,leader_prayed_at.gte.{_q(since)})&select={_SEL}"
                 "&order=leader_due_at.asc&limit=200")
    if rows is None:
        return None
    reach_by_role: Dict[str, bool] = {}
    out = []
    today = _now() - timedelta(hours=20)
    for r in rows:
        # Prayed over: it stays on the list that day, so a note can follow.
        done = cfu_parse(r.get("leader_prayed_at"))
        if done and done < today:
            continue
        k = r.get("leader_role") or ""
        if k not in reach_by_role:
            reach_by_role[k] = _sees_reach(biz, k)
        out.append(item(r, reach=reach_by_role[k]))
    prayed = sum(1 for r in rows if r.get("leader_prayed_at"))
    return {"requests": out, "prayed_30": prayed}


def _mine(biz: str, rid: str, lid: str) -> Dict[str, Any]:
    import church_follow_up as cfu
    rid = cfu._uid(rid, "request")
    rows = _rows(f"/ministry_care_requests?id=eq.{_q(rid)}&business_id=eq.{_q(biz)}&select={_SEL}&limit=1")
    if rows is None:
        raise HTTPException(503, "That couldn’t be loaded. Try again in a moment.")
    if not rows or str(rows[0].get("leader_contact_id") or "") != lid:
        raise HTTPException(404, "That request isn’t handed to you")
    return rows[0]


def prayed(business_id: str, leader: Dict[str, Any], request_id: str) -> Dict[str, Any]:
    biz, lid = str(business_id), str(leader["id"])
    row = _mine(biz, request_id, lid)
    if row.get("leader_prayed_at"):
        return row
    now = _iso(_now())
    out = sb_clients.sb_patch_as_service(
        f"/ministry_care_requests?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz)}&leader_contact_id=eq.{_q(lid)}",
        {"leader_prayed_at": now, "updated_at": now})
    if not isinstance(out, list) or not out:
        raise HTTPException(503, "That didn’t save. Try again.")
    # The office's "marked prayed" too, when no one marked it yet.
    sb_clients.sb_patch_as_service(
        f"/ministry_care_requests?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz)}&prayed_at=is.null", {"prayed_at": now})
    answered(biz, leader, row, "prayed")
    return out[0]


def answered(business_id: str, leader: Dict[str, Any], row: Dict[str, Any], what: str) -> None:
    """Someone on the prayer team answered (Kevin, 2026-12-04: "The pastor
    gets a line when someone responds"): a History line; the pastor and
    whoever works People & care get a line on the bell and their phones
    (member_asks.notify, the care asks' own way); after "I prayed", the
    person who asked hears "Someone prayed for you" (their Prayer
    notification, the office's Mark prayed's own). Never the request's words
    or who asked. Never raises: what they did is saved either way."""
    biz, rid = str(business_id), str(row["id"])
    name = " ".join(str(leader.get("name") or "").split()) or "Someone on the prayer team"
    did = "prayed over a shared prayer request" if what == "prayed" else "sent a note to the person who asked for prayer"
    try:
        church_history.note(biz, f"church:prayer_{what}", f"{name} {did}", target_type="care_request", target_id=rid)
    except Exception:
        logger.info("prayer answer: history line skipped", exc_info=True)
    if notices_mode() == "off":
        return
    try:
        import member_asks
        member_asks.notify(biz, "people_care", f"{first_name(name)} {'prayed' if what == 'prayed' else 'sent a note'}",
                           f"{name} {did}. Open Prayer & care to see it.", "operate:care", f"prayer-{what}-{rid}")
    except Exception:
        logger.warning("prayer answer: the pastor's line failed (business %s)", biz[:8], exc_info=True)
    if what == "prayed":
        try:
            import member_push
            member_push.tell_prayed(biz, row.get("contact_id"), rid)
        except Exception:
            logger.warning("prayer answer: the person who asked wasn't told (business %s)", biz[:8], exc_info=True)


def tell_office_new(business_id: str, row: Optional[Dict[str, Any]]) -> None:
    """A prayer request from the member app (its Prayer page, a group's wall,
    a post) rings the pastor and whoever works People & care, as the website
    form's and Ask the church's do (2026-12-04: Jessica's test rang no one in
    the office). No name and no words: Prayer & care asks for a password."""
    if not row or not row.get("id") or notices_mode() == "off":
        return
    try:
        import member_asks
        shared = bool(row.get("prayer_team")) and not row.get("needs_pastor")
        member_asks.notify(str(business_id), "people_care", "A new prayer request",
                           "Someone sent a prayer request from the member app"
                           + (" and shared it with the prayer team." if shared else ".")
                           + " Open Prayer & care to see it.", "operate:care", f"prayer-new-{row['id']}")
    except Exception:
        logger.warning("new prayer: the office's line failed (business %s)", str(business_id)[:8], exc_info=True)


NOTE_SUBJECT = "We prayed for you today"


async def send_note(business: Dict[str, Any], leader: Dict[str, Any], request_id: str) -> bool:
    """An email from the church to the person who asked: "We prayed for you
    today." Their own words are never repeated in it. Once per request."""
    import asyncio
    import church_follow_up as cfu
    biz, lid = str(business["id"]), str(leader["id"])
    row = await asyncio.to_thread(_mine, biz, request_id, lid)
    sub = row.get("submission") or {}
    if row.get("leader_noted_at"):
        return True
    if not sub.get("email"):
        raise HTTPException(400, "They left no email, so a note can’t be sent")
    church = " ".join(str(business.get("name") or "Your church").split())
    body = cfu._mail_html([f"Hi {html.escape(first_name(sub.get('name')))},",
                           f"We prayed for you today. {html.escape(church)} is with you.",
                           f"— {html.escape(first_name(leader.get('name')))}, for the prayer team"], "", "")
    ok = await cfu._email(business, str(sub["email"]), str(sub.get("name") or ""), NOTE_SUBJECT, body,
                          f"prayer-note-{row['id']}")
    if not ok:
        raise HTTPException(503, "That note didn’t send. Try again in a moment.")
    now = _iso(_now())
    await asyncio.to_thread(sb_clients.sb_patch_as_service,
                            f"/ministry_care_requests?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz)}",
                            {"leader_noted_at": now, "updated_at": now})
    await asyncio.to_thread(answered, biz, leader, row, "noted")
    return True


def pass_targets(business_id: str, leader: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """Who a prayer leader can pass a request to: members holding a role
    that takes passed-on prayer and answers to one of this leader's roles,
    or, where the church's map is open, to this leader as a person (their
    holder row's answers-to)."""
    import church_follow_up as cfu
    import church_map
    import church_roles as cr
    biz, lid = str(business_id), str(leader["id"])
    defs, holders, mp = cr.defs(biz), cfu.roles(biz), church_map.opened(biz)
    if defs is None or holders is None or mp is None:
        return None
    mine = {d["id"] for d in defs if any(h["contact_id"] == lid and h["status"] == "active" and h["role"] == d["key"]
                                          for h in holders)}
    passed = {d["key"] for d in defs if "prayer_passed" in (d.get("handles") or [])}
    keys = {d["key"] for d in defs if d.get("reports_to") in mine and d["key"] in passed}

    def under(h: Dict[str, Any]) -> bool:
        return h["role"] in keys or bool(mp and h["role"] in passed and mp.answers_to(h["contact_id"], h["role"]) == lid)
    return [{"contact_id": h["contact_id"], "name": h["name"], "role": h["role"]}
            for h in holders if h["status"] == "active" and under(h) and h["contact_id"] != lid]


def pass_on(business_id: str, leader: Dict[str, Any], request_id: str, to_contact_id: str) -> Dict[str, Any]:
    biz, lid = str(business_id), str(leader["id"])
    row = _mine(biz, request_id, lid)
    if row.get("leader_prayed_at"):
        raise HTTPException(400, "You’ve already prayed over this one")
    targets = pass_targets(biz, leader)
    if targets is None:
        raise HTTPException(503, "That couldn’t be checked. Try again in a moment.")
    to = next((t for t in targets if t["contact_id"] == str(to_contact_id)), None)
    if not to:
        raise HTTPException(400, "Pick someone who prays with you")
    now = _now()
    out = sb_clients.sb_patch_as_service(
        f"/ministry_care_requests?id=eq.{_q(row['id'])}&business_id=eq.{_q(biz)}&leader_contact_id=eq.{_q(lid)}",
        {"leader_contact_id": to["contact_id"], "leader_role": to["role"], "leader_assigned_at": _iso(now),
         "leader_due_at": _iso(now + timedelta(days=DUE_DAYS)), "leader_told_at": None, "leader_late_level": 0,
         "updated_at": _iso(now)})
    if not isinstance(out, list) or not out:
        raise HTTPException(503, "That didn’t save. Try again.")
    # Where it went, for the office's history (2026-12-04). Names only.
    church_history.note(biz, "church:prayer_passed",
                        f"{' '.join(str(leader.get('name') or '').split()) or 'Someone on the prayer team'} passed "
                        f"a shared prayer request to {to['name']}", target_type="care_request", target_id=row["id"])
    tell_soon(biz, row["id"])
    return out[0]


# ─── The office hands a shared prayer to someone else (2026-11-18) ─────
#
# The care desk (Kevin, 2026-11-18): the owner sees who on the prayer team
# has a shared prayer, and can hand it to a different one. The same people
# a request could reach on its own (a role that takes prayer_shared) or be
# passed to (a role that takes prayer_passed); never a request kept with the
# pastors or one that needs a pastor (the database's care_leader_guard
# refuses those too), never one already prayed over.

def office_people(business_id: str) -> Optional[List[Dict[str, Any]]]:
    """Who prays with the prayer team: one row a person, with their role's
    title and how many they have waiting. None when the roles can't be read."""
    import church_roles as cr
    biz = str(business_id)
    lead, passed = _prayer_holders(biz, "prayer_shared"), _prayer_holders(biz, "prayer_passed")
    load = _waiting(biz)
    if lead is None or passed is None:
        return None
    defs = cr.defs(biz) or []
    out: Dict[str, Dict[str, Any]] = {}
    for h, leads in [(h, True) for h in lead] + [(h, False) for h in passed]:
        cid = str(h["contact_id"])
        if cid in out:
            out[cid]["leads"] = out[cid]["leads"] or leads
            continue
        out[cid] = {"contact_id": cid, "name": h["name"], "role": h["role"],
                    "role_title": cr.title_of(h["role"], defs), "leads": leads,
                    "waiting": (load or {}).get(cid, 0)}
    return sorted(out.values(), key=lambda p: (not p["leads"], p["waiting"], p["name"].casefold()))


def office_hand(business_id: str, row: Dict[str, Any], to_contact_id: Any) -> Dict[str, Any]:
    """The columns that hand one shared prayer to a member of the prayer
    team, due in a day, the late steps starting over. Raises for anything
    that isn't the person's shared, unprayed prayer or isn't one of them."""
    import church_follow_up as cfu
    if "needs_pastor" not in row or "prayer_team" not in row:
        # The read that carries these failed: never guess.
        raise HTTPException(503, "That couldn't be checked just now. Nothing was changed. Try again.")
    if row.get("needs_pastor"):
        raise HTTPException(400, "This request needs a pastor. It never goes to the prayer team.")
    if row.get("prayer_team") is not True:
        raise HTTPException(400, "They kept this with the pastors, so it can't go to the prayer team.")
    if row.get("leader_prayed_at"):
        raise HTTPException(400, "Someone on the prayer team already prayed over this one.")
    cid = cfu._uid(to_contact_id, "person")
    people = office_people(business_id)
    if people is None:
        raise HTTPException(503, "The prayer team couldn't be read just now. Try again.")
    to = next((p for p in people if p["contact_id"] == cid), None)
    if not to:
        raise HTTPException(400, "Pick someone on the prayer team.")
    now = _now()
    return {"leader_contact_id": cid, "leader_role": to["role"], "leader_assigned_at": _iso(now),
            "leader_due_at": _iso(now + timedelta(days=DUE_DAYS)), "leader_told_at": None,
            "leader_late_level": 0}


# ─── The office's Prayer & care list ──────────────────────────────────

def office_fields(rows: List[Dict[str, Any]], business_id: str) -> List[Dict[str, Any]]:
    """What the office sees about a request's way through the prayer team:
    shared or not, a call wanted, a pastor needed, who has it, prayed, noted."""
    import church_follow_up as cfu
    import church_roles as cr
    ids = {str(r["leader_contact_id"]) for r in rows if r.get("leader_contact_id")}
    people = cfu._contacts(str(business_id), ids) or {} if ids else {}
    defs = cr.defs(str(business_id)) or [] if ids else []
    out = []
    for r in rows:
        lid = str(r.get("leader_contact_id") or "")
        p = people.get(lid) if lid else None
        out.append({**r,
                    "prayer_team": bool(r.get("prayer_team")), "wants_call": bool(r.get("wants_call")),
                    "needs_pastor": bool(r.get("needs_pastor")),
                    "leader": ({"name": p["name"], "role_title": cr.title_of(r.get("leader_role") or "", defs)} if p else None),
                    "leader_prayed_at": r.get("leader_prayed_at"), "leader_noted_at": r.get("leader_noted_at"),
                    # When it was given to them and when they were told
                    # (Kevin, 2026-12-04: "we couldn't see WHERE it went").
                    "leader_assigned_at": r.get("leader_assigned_at"), "leader_told_at": r.get("leader_told_at"),
                    # The office sees the day's due time and how far up the
                    # late steps it went (Kevin, 2026-11-18: nobody waits).
                    "leader_due_at": r.get("leader_due_at"),
                    "leader_late_level": int(r.get("leader_late_level") or 0)})
    return out


# ─── Where it went (Kevin, 2026-12-04) ────────────────────────────────
#
# "Jessica tested it. One of the intercessors received the prayer request,
# but we couldn't see WHERE it went (who it was given to)." Each request in
# Prayer & care now carries its way through the prayer team: who has it and
# since when (office_fields), a status, and its history, read from History
# (audit_log), whose lines name people and never the request or who asked.

HISTORY_STEPS = {
    "church:prayer_handed": "handed", "church:prayer_reassigned": "handed", "church:prayer_passed": "passed",
    "church:leader_told": "told", "church:prayer_late": "late", "church:prayer_prayed": "prayed",
    "church:prayer_noted": "noted",
}


def history(business_id: str, ids: List[str]) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """Each request's steps through the prayer team, oldest first: handed,
    told (and how), reminded, escalated, prayed, a note, passed on. None when
    History couldn't be read (the list still loads, without it)."""
    biz = str(business_id)
    want = sorted({str(i) for i in ids if i})
    out: Dict[str, List[Dict[str, Any]]] = {}
    verbs = ",".join(sorted(HISTORY_STEPS))
    for i in range(0, len(want), 100):
        rows = _rows(f"/audit_log?business_id=eq.{_q(biz)}&target_type=eq.care_request"
                     f"&target_id=in.({','.join(want[i:i + 100])})&verb=in.({verbs})"
                     "&select=created_at,verb,summary,target_id&order=created_at.asc&limit=1000")
        if rows is None:
            return None
        for r in rows:
            step = HISTORY_STEPS.get(str(r.get("verb") or ""))
            if not step:
                continue
            line = " ".join(str(r.get("summary") or "").split())
            if step == "late":
                step = "reminded" if line.startswith("Nudged") else "escalated"
            out.setdefault(str(r.get("target_id")), []).append({"at": r.get("created_at"), "step": step, "line": line})
    for steps in out.values():
        steps.sort(key=lambda s: str(s.get("at") or ""))
    return out


def status_of(row: Dict[str, Any], steps: List[Dict[str, Any]]) -> str:
    """Where a shared prayer stands, in the office's words: answered, noted
    (a note was sent), prayed, passed (passed on and waiting with the next
    one), waiting. '' for a request that never went to the prayer team."""
    if row.get("answered_at"):
        return "answered"
    if row.get("leader_noted_at") or row.get("noted_at"):
        return "noted"
    if row.get("leader_prayed_at") or row.get("prayed_at"):
        return "prayed"
    if not row.get("leader_contact_id"):
        return ""
    moves = [s.get("step") for s in steps if s.get("step") in ("handed", "passed")]
    return "passed" if moves and moves[-1] == "passed" else "waiting"


# ─── Nobody waits ─────────────────────────────────────────────────────

def late_step(row: Dict[str, Any], now: datetime) -> Optional[tuple]:
    if row.get("leader_prayed_at") or not row.get("leader_contact_id"):
        return None
    due = cfu_parse(row.get("leader_due_at"))
    if not due or now < due:
        return None
    level = int(row.get("leader_late_level") or 0)
    best = None
    for days, lvl, kind in LATE_LADDER:
        if now >= due + timedelta(days=days) and lvl > level:
            best = (lvl, kind)
    return best


def cfu_parse(ts: Any) -> Optional[datetime]:
    import church_follow_up as cfu
    return cfu._parse(ts)


def _sample_church():
    import sample_church   # sample_church.py, BE-3
    return sample_church


def _stats() -> Dict[str, int]:
    return {"told": 0, "held": 0, "nudged": 0, "overseer_told": 0, "next_up": 0}


async def sweep(now: Optional[datetime] = None) -> Dict[str, int]:
    """Across churches: tell a prayer leader once that a request is theirs
    (when telling them the moment it was handed didn't), remind them on the
    day, and climb their chain when it waits. In a church's quiet hours only
    an app notice that waits for the morning. Emails carry a first name,
    never the request."""
    import asyncio
    now = now or _now()
    stats = _stats()
    rows = await asyncio.to_thread(
        _rows, "/ministry_care_requests?leader_contact_id=not.is.null&leader_prayed_at=is.null&leader_late_level=lt.3"
               f"&or=(leader_told_at.is.null,leader_due_at.lt.{_q(_iso(now))})&select=business_id,{_SEL}"
               "&order=leader_due_at.asc&limit=500" + _sample_church().exclude())
    if not rows:
        return stats
    import sample_church
    rows = await asyncio.to_thread(sample_church.drop_samples, rows)   # BE-3
    by_biz: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by_biz.setdefault(str(r["business_id"]), []).append(r)
    for biz_id, items in by_biz.items():
        try:
            await _sweep_church(biz_id, items, now, stats)
        except Exception:
            logger.warning("prayer sweep failed for business %s", biz_id[:8], exc_info=True)
    return stats


# ─── Telling them (Kevin, 2026-12-04) ─────────────────────────────────
#
# "Make sure NOTIFICATIONS go out when a request is handed to someone."
# Jessica's test reached its intercessor by email alone, ten minutes after
# it was handed, at midnight. Now the moment a shared prayer is handed to
# someone (on_new, pass_on, the office's hand-on) they hear every way the
# church has: the app (member_push kind "prayer", which they can turn off),
# an email, and a text where the church has its own number and they said
# yes to its texts. Never the request's words; never who asked on a lock
# screen or in a text. In quiet hours the app notice waits for the morning
# and the email and the text go after quiet hours.

LEAD_PAGE = "/my/lead/prayer"
PUSH_KIND = "prayer"
TEXT_EVENT = "prayer_handed"
TOLD_TITLE = "A prayer request is waiting for you"


def notices_mode() -> str:
    """PRAYER_NOTICES: on (the default) tells them the moment it's handed to
    them, and tells the pastor and the person who asked when the prayer
    team answers. Off is the rollback (as before 2026-12-04: the ten-minute
    sweep's email, and nothing when they answer) and the tests' setting, so
    no thread outlives a test's fakes."""
    import os
    return "off" if (os.environ.get("PRAYER_NOTICES") or "on").strip().lower() == "off" else "on"


def tell_soon(business_id: Any, request_id: Any) -> None:
    """Right after a hand-off: tell them now, on a thread, instead of at the
    next sweep. Never raises; the sweep still tells them if this can't."""
    if notices_mode() == "off":
        return
    import threading

    def run() -> None:
        try:
            import asyncio
            asyncio.run(tell_now(str(business_id), str(request_id)))
        except Exception:
            logger.warning("prayer hand-off: telling them now failed (business %s)", str(business_id)[:8],
                           exc_info=True)
    threading.Thread(target=run, daemon=True).start()


async def tell_now(business_id: str, request_id: str, now: Optional[datetime] = None) -> Dict[str, int]:
    """Tell whoever this request was just handed to: the sweep's first step
    for one request. Nothing when they were told already, it was prayed
    over, or it's a sample church's."""
    import asyncio
    import sample_church
    now = now or _now()
    stats = _stats()
    rows = await asyncio.to_thread(
        _rows, f"/ministry_care_requests?id=eq.{_q(request_id)}&business_id=eq.{_q(business_id)}"
               "&leader_contact_id=not.is.null&leader_prayed_at=is.null&leader_told_at=is.null"
               f"&select=business_id,{_SEL}&limit=1")
    rows = await asyncio.to_thread(sample_church.drop_samples, rows or [])
    if rows:
        await _sweep_church(str(business_id), rows, now, stats, climb=False)
    return stats


def _ring(biz: Dict[str, Any], r: Dict[str, Any], church: str) -> int:
    """The app notice that a request is theirs: no name, no words. Its ref is
    the hand-off, so it rings once however often it's tried, and in quiet
    hours member_push keeps it for the morning (wait)."""
    import member_push
    return member_push.send(biz, PUSH_KIND, title=TOLD_TITLE,
                            body=f"Someone asked {church} for prayer. Open your Lead tab to pray over it.",
                            url=LEAD_PAGE, contact_ids=[str(r["leader_contact_id"])],
                            ref_id=f"prayer-told:{r['id']}:{r.get('leader_assigned_at')}",
                            tag=f"prayer-lead-{r['id']}", wait=True)


def _own_number(biz_id: str) -> bool:
    """The church texts from its own number (sms_numbers, active)."""
    rows = sb_clients.sb_get_as_service(
        f"/sms_numbers?business_id=eq.{_q(biz_id)}&status=eq.active&select=id&limit=1")
    return isinstance(rows, list) and bool(rows)


async def _text(biz_id: str, leader: Dict[str, Any], link: str) -> bool:
    """A short text, where the church texts from its own number and they
    said yes to its texts (sms_routing.text_people: STOP always wins, the
    church's name first). False when none went."""
    import asyncio
    if not leader.get("phone") or not await asyncio.to_thread(_own_number, biz_id):
        return False
    words = "A prayer request is waiting for you. " + (f"Open your Lead tab to pray over it: {link}" if link
                                                         else "Open your Lead tab in the church's app to pray over it.")
    try:
        import sms_routing
        out = await sms_routing.text_people(
            biz_id, [{"id": str(leader["contact_id"]), "name": leader.get("name") or "", "phone": leader["phone"]}],
            words, event=TEXT_EVENT)
    except Exception:
        logger.warning("prayer hand-off: the text didn't go (business %s)", biz_id[:8], exc_info=True)
        return False
    return bool((out or {}).get("sent"))


def _claim_told(r: Dict[str, Any], stamp: str) -> bool:
    """Take the telling while it's still theirs and untold. One caller wins:
    the moment it was handed, or the sweep."""
    got = sb_clients.sb_patch_as_service(
        f"/ministry_care_requests?id=eq.{_q(r['id'])}&business_id=eq.{_q(r['business_id'])}"
        f"&leader_contact_id=eq.{_q(r['leader_contact_id'])}&leader_told_at=is.null&leader_prayed_at=is.null"
        "&select=id", {"leader_told_at": stamp})
    return isinstance(got, list) and bool(got)


def _release_told(r: Dict[str, Any], stamp: str) -> None:
    sb_clients.sb_patch_as_service(
        f"/ministry_care_requests?id=eq.{_q(r['id'])}&business_id=eq.{_q(r['business_id'])}"
        f"&leader_told_at=eq.{_q(stamp)}&select=id", {"leader_told_at": None})


def _ways(ways: List[str]) -> str:
    return ways[0] if len(ways) == 1 else ", ".join(ways[:-1]) + " and " + ways[-1]


async def _tell(biz: Dict[str, Any], r: Dict[str, Any], leader: Optional[Dict[str, Any]], who: str,
                church: str, link: str, now: datetime, stats: Dict[str, int]) -> None:
    """Tell them it's theirs, every way the church has. When none reaches
    them, the office hears instead. Nothing is marked told unless one did."""
    import asyncio
    import church_follow_up as cfu
    biz_id, rid = str(biz["id"]), str(r["id"])
    stamp = _iso(now)
    if not await asyncio.to_thread(_claim_told, r, stamp):
        return   # told already, or it moved on since it was read
    ways: List[str] = []
    if await asyncio.to_thread(_ring, biz, r, church):
        ways.append("app notice")
    if leader and leader.get("email"):
        if await cfu._email(biz, leader["email"], leader["name"], TOLD_TITLE,
                            cfu._mail_html([f"Hi {html.escape(first_name(leader['name']))},",
                                            f"{html.escape(who)} asked {html.escape(church)} for prayer and "
                                            "agreed to share it with the prayer team. It’s yours to pray over "
                                            "today."], link, "Open your Lead tab"),
                            f"prayer-told-{rid}-{r.get('leader_assigned_at')}"):
            ways.append("email")
    if leader and await _text(biz_id, leader, link):
        ways.append("text")
    name = leader["name"] if leader else "a prayer leader"
    if ways:
        line = f"Told {name} by {_ways(ways)}: a shared prayer request is theirs to pray over"
    else:
        if not await cfu._office_alert(biz_id, "A prayer leader couldn’t be told",
                                       f"A shared prayer request went to {name}, who has no email, no app notices "
                                       "and no texts from the church, so they haven’t been told.",
                                       f"prayer-noemail-{rid}", None):
            await asyncio.to_thread(_release_told, r, stamp)
            return
        line = f"Told the office: {name} has a shared prayer request and couldn’t be reached"
    await asyncio.to_thread(church_history.note, biz_id, "church:leader_told", line,
                            target_type="care_request", target_id=rid)
    stats["told"] += 1


async def _sweep_church(biz_id: str, items: List[Dict[str, Any]], now: datetime, stats: Dict[str, int],
                        climb: bool = True) -> None:
    import asyncio
    import church_follow_up as cfu
    import church_roles as cr
    import member_push
    bizs = await asyncio.to_thread(_rows, f"/businesses?id=eq.{_q(biz_id)}&select=id,name,type,owner_id,settings&limit=1")
    if not bizs:
        return
    biz = bizs[0]
    import church_map
    defs = await asyncio.to_thread(cr.defs, biz_id)
    holders = await asyncio.to_thread(cfu.roles, biz_id)
    mp = await asyncio.to_thread(church_map.opened, biz_id)
    if defs is None or holders is None or mp is None:
        return
    held = cr.active_holders(holders)
    people = {h["contact_id"]: h for h in holders}
    origin = await asyncio.to_thread(cfu.site_origin, biz_id)
    link = f"{origin}{LEAD_PAGE}" if origin else ""
    church = " ".join(str(biz.get("name") or "Your church").split())
    dmap = cr.by_key(defs)
    # The church's quiet hours (Text → Texting hours; member_push.quiet_hour,
    # False when its clock can't be read).
    quiet = await asyncio.to_thread(member_push.quiet_hour, biz, now)
    for r in items:
        rid, lid = str(r["id"]), str(r["leader_contact_id"])
        leader = people.get(lid)
        who = first_name((r.get("submission") or {}).get("name"))
        if not r.get("leader_told_at"):
            if quiet:
                # Only the app notice, kept for the morning; the email and
                # the text after quiet hours, when its ref keeps it from
                # ringing twice.
                await asyncio.to_thread(_ring, biz, r, church)
                stats["held"] += 1
            else:
                await _tell(biz, r, leader, who, church, link, now, stats)
        if not climb or quiet:
            continue
        rung = late_step(r, now)
        if not rung:
            continue
        level, kind = rung
        delivered = False
        role = dmap.get(r.get("leader_role") or "")
        # Where the church's map is open, the leader's person chain
        # (church_map.chain_for): their department, or who they answer to.
        above = (church_map.chain_for(mp, defs, held, lid, role, skip={lid}) if mp
                 else cr.chain_above(role, defs, held, skip={lid}))
        line = ""  # what History says, when something went out
        if kind == "nudged":
            # The app too (2026-12-04), once per due time; no name on it.
            ways = []
            if await asyncio.to_thread(
                    member_push.send, biz, PUSH_KIND, title="A prayer request is due today",
                    body="It’s waiting on your Lead tab. Tap “I prayed” when you have.", url=LEAD_PAGE,
                    contact_ids=[lid], ref_id=f"prayer-nudge:{rid}:{r.get('leader_due_at')}",
                    tag=f"prayer-lead-{rid}"):
                ways.append("app notice")
            if leader and leader.get("email"):
                if await cfu._email(biz, leader["email"], leader["name"], f"{who}’s prayer request is due today",
                                    cfu._mail_html([f"Hi {html.escape(first_name(leader['name']))},",
                                                    f"{html.escape(who)}’s prayer request is waiting. When you’ve "
                                                    "prayed, tap “I prayed” on your Lead tab."], link, "Open your Lead tab"),
                                    f"prayer-nudge-{rid}-{r.get('leader_due_at')}"):
                    ways.append("email")
                delivered = bool(ways)
            else:
                delivered = True
            if ways:
                line = f"Nudged {leader['name'] if leader else 'a prayer leader'} by {_ways(ways)}: a shared prayer request is due today"
        else:
            step = 0 if kind == "overseer_told" else 1
            if len(above) > step:
                target_role, target = above[step]
            elif above:
                target_role, target = above[-1]
            else:
                target_role, target = None, []
            late = "a day" if kind == "overseer_told" else "three days"
            # The rung is climbed only when the person above was told (one
            # email went out, or no one above has an email to send to) and
            # the office's alert stands; otherwise the next sweep tries again.
            mailable = [p for p in target if p.get("email")]
            sent_any = not mailable
            for p in mailable:
                ok = await cfu._email(biz, p["email"], p.get("name") or "",
                                      f"A prayer request has waited {late}",
                                      cfu._mail_html([f"{html.escape(who)}’s prayer request has waited {late} with "
                                                      f"{html.escape(leader['name'] if leader else 'the prayer team')}. "
                                                      + ("Hand it to someone else in Prayer & care?" if kind == "next_up" else
                                                         "They answer to you.")], "", ""),
                                      f"prayer-{kind}-{rid}-{r.get('leader_due_at')}-{p['contact_id']}")
                sent_any = sent_any or ok
            names = ", ".join(p["name"] for p in target) or "no one above them"
            alerted = await cfu._office_alert(
                biz_id, "A prayer request is waiting" if kind == "overseer_told" else "Hand a prayer request to someone else?",
                f"{who}’s request has waited {late} with {leader['name'] if leader else 'the prayer team'}. "
                f"Told: {names}{' (' + target_role['title'] + ')' if target_role else ''}.",
                f"prayer-{kind}-{rid}-{r.get('leader_due_at')}", None)
            delivered = bool(alerted and sent_any)
            line = (f"A shared prayer request has waited {late} with {leader['name'] if leader else 'the prayer team'}. "
                    f"Told {', '.join(p['name'] for p in target) or 'the office'}"
                    + (", and asked the office to hand it on" if kind == "next_up" else ""))
        if not delivered:
            continue
        await asyncio.to_thread(sb_clients.sb_patch_as_service,
                                f"/ministry_care_requests?id=eq.{_q(rid)}&business_id=eq.{_q(biz_id)}",
                                {"leader_late_level": level})
        if line:
            await asyncio.to_thread(church_history.note, biz_id, "church:prayer_late", line,
                                    target_type="care_request", target_id=rid)
        stats[kind] += 1
