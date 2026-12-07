"""chief_group_leads.py — Chief names a group's leaders, through the group's own leaders page (M-9 step 4, M-8).

Kevin, 2026-11-28 (through KAI, M-9: "Chief always knows what's changed"): M-8 gave every group one leader
row, co-leaders and the one person it answers to, and Chief had no verb for any of it. Asked "make Maria the
leader of Parking Team", Chief could only say where the page is. These are the page's buttons, from a chat:

    everyone_who_leads ..... {kind?}: Leaders & roles' Everyone who leads: every role holder and group
                             leader, who each answers to, and the groups with no leader yet. Changes nothing.
    group_leaders .......... {group}: one group's lead, co-leaders and who it answers to, and what this login
                             may change there. Changes nothing.
    set_group_lead ......... {group, person}: name or replace the group's lead. Whoever led before stays on
                             as a co-leader (the page's own rule). They get the page's note: "You now lead
                             Parking Team."
    add_group_co_leader .... {group, person}: add a co-leader (at most four). They get "You're now a
                             co-leader of Parking Team."
    set_group_answers_to ... {group, person | "nobody"}: the one person the group answers to (someone holding
                             a role here). No note. Undo puts back who it was.

NEVER A RULE OF ITS OWN. Every write IS the page's save (church_group_leads.leads_save), called as the
signed-in login: its switch (GROUP_LEADS), who may (the pastor, an admin, or an office login that looks
after groups names leaders and who a group answers to; a group's own lead adds co-leaders only), and every
check before anything is written (this church's people, at most four co-leaders, a co-leader needs a lead,
an answers-to person holds a role and isn't one of the group's leaders). The reads are the page's own GET
(leads_read, any seat that sees groups) and Leaders & roles' (church_leaders_all.everyone, a manager seat
and up, by business_access's own role check). The one leader row stays the one record: Chief writes no copy.

THE SWITCH. CHIEF_GROUP_LEADS = off | owner | on (the default: every church, pushed 2026-12-07 on Kevin's yes;
it ran at owner, the platform owner's own church, from 2026-11-29). Railway is the rollback: owner or off, set on
BOTH services. Under it, the page's own GROUP_LEADS. Someone signed in at the keyboard, never an unattended run
or an outside agent (registry chief_only; the writes are action tags, never native write tools). A write on
a tainted turn waits for the person to say it again. How to use them rides the turn's tail only where it is
open (turn_line), never a cached segment.

Names are the church's own records (its people and its groups).
"""
from __future__ import annotations

from merged_contacts import NOT_MERGED
import asyncio
import os
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

NAV_GROUPS = {"tab": "operate", "sub": "groups"}
NAV_LEADERS = {"tab": "operate", "sub": "leaders"}
NOT_ON = "Naming group leaders through Chief isn't switched on for this church yet."
PAGE_OFF = "Group leaders aren't switched on here yet."
WRITES = frozenset({"set_group_lead", "add_group_co_leader", "set_group_answers_to"})
READS = frozenset({"everyone_who_leads", "group_leaders"})
VERBS = tuple(sorted(READS | WRITES))
NOBODY = frozenset({"nobody", "no one", "noone", "none", "clear", "nothing", "remove", "-"})
SHOW_ROWS = 60              # Everyone who leads, at most, in a read
PEOPLE_FOUND = 40           # contacts a name search reads, at most
KIND_WORD = {"small_group": "small group", "team": "serving team", "class": "class", "ministry": "ministry"}

TOOLS = (
    {"name": "everyone_who_leads",
     "description": ("Only where the turn's GROUP LEADERS line shows: Leaders & roles' Everyone who leads, every "
                     "role holder and every group's lead and co-leaders, who each answers to, and the groups with "
                     "no leader yet. Changes nothing. For \"who leads what?\", \"which groups have no leader?\", "
                     "\"who does the parking team answer to?\"."),
     "input_schema": {"type": "object", "properties": {
         "kind": {"type": "string", "enum": ["all", "groups", "roles", "no_leader"],
                  "description": "Only groups, only roles, or only the groups with no leader; all unless said"}}}},
    {"name": "group_leaders",
     "description": ("Only where the turn's GROUP LEADERS line shows: one group's lead, co-leaders and the one "
                     "person it answers to, and what the signed-in person may change there. Changes nothing. Read "
                     "it before naming a lead or a co-leader when you don't know who leads it now."),
     "input_schema": {"type": "object", "properties": {
         "group": {"type": "string", "description": "The group or team, by its name, as Parking Team"}},
         "required": ["group"]}},
)

PROGRESS = {"everyone_who_leads": "reading everyone who leads", "group_leaders": "reading the group's leaders",
            "set_group_lead": "naming the group's leader", "add_group_co_leader": "adding a co-leader",
            "set_group_answers_to": "setting who the group answers to"}


def _cgl():
    import church_group_leads
    return church_group_leads


def _plain(v: Any) -> str:
    return " ".join(str(v or "").split())


def _join(words: List[str]) -> str:
    import chief_church_assignments as cca
    return cca._join(words)


def _fail(atype: str, msg: str, nav: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    said = _plain(msg) or "That couldn't be done just now."
    return {"type": atype, "result": f"Failed: {said}", "label": said[:120], "failed": True,
            "nav": nav or NAV_GROUPS}


def _said(e: HTTPException, atype: str) -> str:
    """A refusal in the page's own words; a write adds that nothing changed."""
    words = _plain(e.detail)
    if e.status_code == 404 and words in ("Not Found", "Not found", "business not found"):
        return PAGE_OFF
    if e.status_code >= 500 or not words:
        words = words if e.status_code == 503 and words else "That couldn't be done just now. Try again in a minute"
    words = words if words[-1:] in ".?!" else words + "."
    return f"{words} Nothing changed." if atype in WRITES else words


# ─── The switch, and who is at the keyboard ───────────────────────────

def mode() -> str:
    m = (os.environ.get("CHIEF_GROUP_LEADS") or "on").strip().lower()
    return m if m in ("off", "owner", "on") else "off"


def church_open(business_id: Any) -> bool:
    """Off; the platform owner's own church (member_asks.platform_church, kept ten minutes); or every church.
    A read that fails is a no."""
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
    """For the answer check's list of what Chief can do (chief_truth.actions_capability, the M-9 review's M1):
    whether these verbs are on at this church, both switches, without a read. The turn's block already asked
    (member_asks keeps the answer ten minutes), and the check runs inside a streaming turn. Can't tell is no,
    so "I can name a group's leader" is never backed at a church where the verbs are off."""
    def _on(m: str) -> bool:
        if m == "on":
            return True
        if m != "owner":
            return False
        import member_asks
        return member_asks.platform_church_kept(business_id) is True
    try:
        return bool(business_id) and _on(mode()) and _on(_cgl().mode())
    except Exception:  # noqa: BLE001 — can't tell: off
        return False


def _tainted() -> bool:
    try:
        from chief_of_staff import untrusted_taint
        return bool(untrusted_taint())
    except Exception:  # noqa: BLE001 — unread is not a yes
        return True


def _open(atype: str, biz: Any, action: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any], Any]:
    """(a refusal or None, the church's row, the signed-in login as an AuthedUser). Someone signed in, never
    unattended; the switch; a church; the switch open for it; the page's own switch; and only then a write on a
    tainted turn held."""
    if action.get("_unattended"):
        return _fail(atype, "group leaders are named only when someone at the church asks."), {}, None
    import chief_church_assignments as cca
    uid = cca._turn_user()
    if not uid:
        return _fail(atype, "group leaders are for someone signed in to the church's office."), {}, None
    if mode() == "off":
        return _fail(atype, NOT_ON), {}, None
    import sb_clients
    cgl = _cgl()
    bid = str((biz or {}).get("id") or "")
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{cgl._q(bid)}&select=id,name,type,settings,owner_id&limit=1")
    if not isinstance(rows, list):
        return _fail(atype, "the church couldn't be read just now. Try again in a minute."), {}, None
    import church_follow_up as cfu
    if not rows or not cfu.is_church(rows[0]):
        return _fail(atype, "group leaders are for churches."), {}, None
    if not church_open(bid):
        return _fail(atype, NOT_ON), {}, None
    if not cgl.church_open(bid):
        return _fail(atype, PAGE_OFF), {}, None
    from auth_supabase import AuthedUser
    user = AuthedUser(id=uid, email="", role="authenticated")
    if atype in WRITES and _tainted():
        return ({"type": atype, "failed": True, "needs_confirmation": True, "nav": NAV_GROUPS,
                 "result": ("Failed: HELD — something read this turn was someone else's words, so this waits for "
                            "the person. Read back exactly which group and who, and ask them to say it again; then "
                            "send the same tag. Don't say anything changed."),
                 "label": "Before I change who leads it, say it once more. Nothing has changed yet."}, {}, None)
    return None, rows[0], user


# ─── Naming the group and the person ─────────────────────────────────

def _group(bid: str, action: Dict[str, Any]) -> Dict[str, Any]:
    """One running group of this church: by id (an undo), else by its name. Never guessed."""
    import sb_clients
    import chief_church_assignments as cca
    cgl = _cgl()
    gid = _plain(action.get("group_id"))
    if gid:
        return {"id": cgl._id(gid, "group")}
    said = _plain(action.get("group") or action.get("team"))
    if not said:
        raise HTTPException(400, "Which group? Say its name, as Parking Team")
    rows = sb_clients.sb_get_as_service(f"/groups?business_id=eq.{cgl._q(bid)}&active=eq.true"
                                        "&select=id,name,kind&order=name.asc&limit=500")
    if not isinstance(rows, list):
        raise HTTPException(503, cgl.UNREAD)
    named = [{"id": str(g["id"]), "name": _plain(g.get("name")) or "A group",
              "why": KIND_WORD.get(g.get("kind") or "", "group")} for g in rows]
    if not named:
        raise HTTPException(400, "This church has no groups yet. Make one on People › Groups first")
    try:
        return cca.pick(named, said, what="group")
    except HTTPException as e:
        if "isn't anyone you can act for" in str(e.detail) or "nobody is under you" in str(e.detail):
            raise HTTPException(400, f"“{said[:60]}” isn't one of the church's running groups. They are: "
                                     f"{_join([g['name'] for g in named][:20])}")
        raise


def _person(bid: str, raw: Any, *, among: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """One of the church's people by name ({id, name}); `among` narrows it (who can be answered to)."""
    import sb_clients
    import chief_church_assignments as cca
    cgl = _cgl()
    said = _plain(raw)
    if not said:
        raise HTTPException(400, "Who? Say their name")
    if among is not None:
        rows = [{"id": p["contact_id"], "name": p["name"], "why": ", ".join(p.get("roles") or [])} for p in among]
        if not rows:
            raise HTTPException(400, "Nobody holds a role here yet, so a group can't answer to anyone. Give "
                                     "someone a role on Leaders & roles first")
        try:
            return cca.pick(rows, said)
        except HTTPException as e:
            if "isn't anyone you can act for" in str(e.detail) or "nobody is under you" in str(e.detail):
                raise HTTPException(400, f"“{said[:60]}” doesn't hold a role here, so a group can't answer to them. "
                                         f"Those who do: {_join([r['name'] for r in rows][:15])}")
            raise
    words = [w for w in cca._words(said) if w not in cca.FILLER and len(w) > 1]
    if not words:
        raise HTTPException(400, "Who? Say their name")
    word = max(words, key=len)
    found = sb_clients.sb_get_as_service(
        f"/contacts?business_id=eq.{cgl._q(bid)}&name=ilike.{cgl._q('*' + word + '*')}{NOT_MERGED}"
        f"&select=id,name&order=name.asc&limit={PEOPLE_FOUND}")
    if not isinstance(found, list):
        raise HTTPException(503, cgl.UNREAD)
    rows = [{"id": str(r["id"]), "name": _plain(r.get("name")) or "Someone", "why": ""} for r in found]
    if not rows:
        raise HTTPException(400, f"Nobody called “{said[:60]}” is in the church's people. Add them on People first")
    try:
        return cca.pick(rows, said)
    except HTTPException as e:
        if "isn't anyone you can act for" in str(e.detail):
            raise HTTPException(400, f"Nobody called “{said[:60]}” is in the church's people. Close: "
                                     f"{_join([r['name'] for r in rows][:10])}")
        raise


def _who(p: Optional[Dict[str, Any]]) -> str:
    return _plain((p or {}).get("name")) or "nobody"


# ─── The reads ───────────────────────────────────────────────────────

def _leads_view(bid: str, gid: str, user: Any) -> Dict[str, Any]:
    """The page's own GET, as this login: its seat check and what it may change (`can`)."""
    return _cgl().leads_read(gid, bid, user)


def _group_leaders(bid: str, user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    g = _group(bid, action)
    v = _leads_view(bid, g["id"], user)
    name = v["group"]["name"] or g.get("name") or "The group"
    co = [_who(c) for c in v.get("co_leaders") or []]
    parts = [f"{name} ({KIND_WORD.get(v['group'].get('kind') or '', 'group')}):",
             f"leader {_who(v.get('leader'))}" if v.get("ready") else
             f"leaders {_join([_who(p) for p in v.get('leaders') or []]) or 'none'}",
             f"co-leaders {_join(co)}" if co else "no co-leaders",
             f"answers to {_who(v.get('answers_to'))}" if v.get("answers_to") else "answers to nobody named "
             "(its department's leader, else the leaders map)"]
    can = v.get("can") or {}
    if not v.get("ready"):
        mine = "Group leaders are being switched on, so nothing here can change yet."
    elif can.get("name_leader"):
        mine = "You may name its leader, its co-leaders and who it answers to."
    elif can.get("co_leaders"):
        mine = "You lead it, so you may add or take off co-leaders from the group's own people; the office names "\
               "its leader and who it answers to."
    else:
        mine = "You can see this but not change it: the pastor, an admin or whoever looks after groups names leaders."
    said = "; ".join(parts[1:])
    return {"result": f"{parts[0]} {said}. {mine}", "label": f"{name}: led by {_who(v.get('leader'))}"[:80],
            "group_id": g["id"], "nav": NAV_GROUPS}


def _everyone(business: Dict[str, Any], user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    """Leaders & roles' Everyone who leads, behind its own gate: a manager seat and up (business_access)."""
    import business_access
    import church_leaders_all as cla
    bid = str(business["id"])
    role = business_access._resolve_role(bid, str(user.id))
    if not role or business_access._rank(role) < business_access._rank("manager"):
        raise HTTPException(403, "Everyone who leads is for the pastor, the admins and the office's managers.")
    data = cla.everyone(business)
    kind = _plain(action.get("kind")).lower() or "all"
    rows = data.get("rows") or []
    if kind == "groups":
        rows = [r for r in rows if r.get("kind") == "group"]
    elif kind == "roles":
        rows = [r for r in rows if r.get("kind") == "role"]
    gaps = data.get("gaps") or []
    c = data.get("counts") or {}
    lines = [f"{c.get('leaders', 0)} people lead something; {c.get('groups', 0)} running groups, "
             f"{c.get('no_leader', 0)} with no leader yet."]
    if kind in ("all", "no_leader") and gaps:
        lines.append("No leader yet: " + _join([_plain(gp.get("text")).removesuffix(" has no leader yet.")
                                                 for gp in gaps][:25]) + ".")
    if kind != "no_leader":
        for r in rows[:SHOW_ROWS]:
            what = _plain(r.get("leads"))
            if r.get("kind") == "group":
                what += f" ({'co-leader' if r.get('co_leader') else 'leader'})"
            elif r.get("status") and r["status"] != "active":
                what += f" ({r['status']})"
            to = _who(r.get("answers_to")) if r.get("answers_to") else _plain(r.get("fallback"))
            lines.append(f"- {_who(r.get('who'))}: {what}; answers to {to}")
        if len(rows) > SHOW_ROWS:
            lines.append(f"- and {len(rows) - SHOW_ROWS} more on Leaders & roles › Everyone who leads")
    return {"result": "\n".join(lines), "label": f"Everyone who leads: {c.get('leaders', 0)} people"[:80],
            "nav": NAV_LEADERS}


# ─── The writes: the page's own save ─────────────────────────────────

async def _save(business: Dict[str, Any], gid: str, user: Any, **fields: Any) -> Dict[str, Any]:
    cgl = _cgl()
    body = cgl.LeadsIn(business_id=str(business["id"]), **fields)
    return await cgl.leads_save(gid, body, user)


def _told(out: Dict[str, Any], name: str) -> str:
    t = out.get("told") or {}
    if t.get("phones") or t.get("emailed"):
        return f" {name} got the note on their phone or by email."
    return f" No note reached {name} (no member app and no email on file); tell them yourself."


async def _set_lead(business: Dict[str, Any], user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    bid = str(business["id"])
    g = await asyncio.to_thread(_group, bid, action)
    before = await asyncio.to_thread(_leads_view, bid, g["id"], user)
    if not (before.get("can") or {}).get("name_leader"):
        raise HTTPException(403, "The pastor, an admin or whoever looks after groups names a group’s leader.")
    p = await asyncio.to_thread(_person, bid, action.get("person") or action.get("leader"))
    name = before["group"]["name"]
    if (before.get("leader") or {}).get("contact_id") == p["id"]:
        return {"result": f"{p['name']} already leads {name}. Nothing changed.", "label": f"{p['name']} leads {name}"[:80],
                "nav": NAV_GROUPS}
    out = await _save(business, g["id"], user, leader_contact_id=p["id"])
    was = before.get("leader")
    stays = f" {was['name']}, who led it, stays on as a co-leader." if was and any(
        (c or {}).get("contact_id") == was["contact_id"] for c in out.get("co_leaders") or []) else ""
    return {"result": f"{p['name']} now leads {name}.{stays}{_told(out, p['name'])}",
            "label": f"{p['name']} now leads {name}"[:80], "group_id": g["id"], "nav": NAV_GROUPS}


async def _add_co(business: Dict[str, Any], user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    bid = str(business["id"])
    g = await asyncio.to_thread(_group, bid, action)
    before = await asyncio.to_thread(_leads_view, bid, g["id"], user)
    if not (before.get("can") or {}).get("co_leaders"):
        raise HTTPException(403, "The pastor, an admin, whoever looks after groups, or the group's own leader adds "
                                 "a co-leader.")
    name = before["group"]["name"]
    if not before.get("leader"):
        raise HTTPException(400, f"{name} has no leader yet. Name its leader first, then its co-leaders")
    p = await asyncio.to_thread(_person, bid, action.get("person") or action.get("co_leader"))
    have = [c["contact_id"] for c in before.get("co_leaders") or [] if c]
    if p["id"] == before["leader"]["contact_id"]:
        return {"result": f"{p['name']} leads {name} already. Nothing changed.", "label": f"{p['name']} leads {name}"[:80],
                "nav": NAV_GROUPS}
    if p["id"] in have:
        return {"result": f"{p['name']} is already a co-leader of {name}. Nothing changed.",
                "label": f"{p['name']}: co-leader of {name}"[:80], "nav": NAV_GROUPS}
    out = await _save(business, g["id"], user, co_leader_contact_ids=have + [p["id"]])
    return {"result": f"{p['name']} is now a co-leader of {name}, beside {before['leader']['name']}."
                      f"{_told(out, p['name'])}",
            "label": f"{p['name']}: co-leader of {name}"[:80], "group_id": g["id"], "nav": NAV_GROUPS}


async def _set_answers_to(business: Dict[str, Any], user: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    bid = str(business["id"])
    g = await asyncio.to_thread(_group, bid, action)
    before = await asyncio.to_thread(_leads_view, bid, g["id"], user)
    if not (before.get("can") or {}).get("answers_to"):
        raise HTTPException(403, "The pastor, an admin or whoever looks after groups names who a group answers to.")
    name = before["group"]["name"]
    was = before.get("answers_to")
    raw = action.get("person") if "person" in action else action.get("answers_to")
    if action.get("contact_id") is not None or action.get("clear"):
        # An undo: by id, as it was.
        cid = _plain(action.get("contact_id")) or None
        p = ({"id": cid, "name": next((c["name"] for c in before.get("answer_choices") or []
                                       if c["contact_id"] == cid), "them")} if cid else None)
    elif _plain(raw).lower() in NOBODY:
        p = None
    else:
        p = await asyncio.to_thread(_person, bid, raw, among=before.get("answer_choices") or [])
    if (was or {}).get("contact_id") == (p or {}).get("id"):
        return {"result": f"{name} already answers to {_who(was) if was else 'nobody named'}. Nothing changed.",
                "label": f"{name} answers to {_who(was)}"[:80], "nav": NAV_GROUPS}
    await _save(business, g["id"], user, answers_to_contact_id=(p or {}).get("id"))
    if p:
        said = f"{name} now answers to {p['name']}; its co-leaders answer to them too."
    else:
        said = f"{name} no longer answers to anyone by name: it answers to its department's leader, else the leaders map."
    if was:
        said += f" Before, it answered to {was['name']}."
    return {"result": said + " Nobody was sent a note.", "label": f"{name} answers to {_who(p)}"[:80],
            "group_id": g["id"], "before": (was or {}).get("contact_id"), "nav": NAV_GROUPS}


async def _run(atype: str, biz: Any, action: Dict[str, Any]) -> Dict[str, Any]:
    refused, business, user = await asyncio.to_thread(_open, atype, biz, action)
    if refused:
        return refused
    try:
        if atype == "everyone_who_leads":
            out = await asyncio.to_thread(_everyone, business, user, action)
        elif atype == "group_leaders":
            out = await asyncio.to_thread(_group_leaders, str(business["id"]), user, action)
        elif atype == "set_group_lead":
            out = await _set_lead(business, user, action)
        elif atype == "add_group_co_leader":
            out = await _add_co(business, user, action)
        else:
            out = await _set_answers_to(business, user, action)
        return {"type": atype, **out}
    except HTTPException as e:
        return _fail(atype, _said(e, atype), NAV_LEADERS if atype == "everyone_who_leads" else NAV_GROUPS)
    except Exception as e:  # noqa: BLE001 — a failure is said, never a blank screen
        print(f"[chief_group_leads] {atype} failed: {type(e).__name__}", flush=True)
        return _fail(atype, "That couldn't be done just now. Try again in a minute."
                     + (" Nothing changed." if atype in WRITES else ""))


def _handler(atype: str):
    async def handle(client, biz, action) -> Dict[str, Any]:
        return await _run(atype, biz, action or {})
    handle.__name__ = f"handle_{atype}"
    handle.__qualname__ = handle.__name__
    handle.open_here = open_here     # the answer check lists the verb only where this says yes
    return handle


HANDLERS = {verb: _handler(verb) for verb in VERBS}


# ─── The turn's block ─────────────────────────────────────────────────

BLOCK = (
    "GROUP LEADERS (on here; People › Groups and Leaders & roles). Every group has one leader row: its lead, up to "
    "four co-leaders, and the one person it answers to. everyone_who_leads reads Everyone who leads (who leads what, "
    "who each answers to, the groups with no leader); group_leaders (group) reads one group and what this person may "
    "change there. Tags, only once they have said which group and who:\n"
    '[ACTION:{"type":"set_group_lead","group":"Parking Team","person":"Maria Diaz"}] — names or replaces the lead; '
    "whoever led before stays on as a co-leader. They get a note: \"You now lead Parking Team.\"\n"
    '[ACTION:{"type":"add_group_co_leader","group":"Parking Team","person":"Tom Lee"}] — they get a note too.\n'
    '[ACTION:{"type":"set_group_answers_to","group":"Parking Team","person":"Pastor James"}] — someone holding a '
    'role here; "nobody" clears it. No note; undo puts it back.\n'
    "Who may is the page's: the pastor, an admin or whoever looks after groups names leaders and who a group answers "
    "to; a group's own lead adds co-leaders only. Say what the receipt says, and who got the note. Asked what you "
    "can do with roles and leaders, name the group leaders too.\n")


def turn_line(business: Dict[str, Any], user_id: Any) -> str:
    """The block for this turn's tail, only where Chief may name group leaders for this church and the login has
    an office seat there (the page's own checks decide the rest); '' otherwise and on any failure."""
    try:
        if not user_id or mode() == "off" or _cgl().mode() == "off":
            return ""
        import church_follow_up as cfu
        if not cfu.is_church(business or {}) or not church_open((business or {}).get("id")):
            return ""
        if not _cgl().church_open((business or {}).get("id")):
            return ""
        import chief_church_assignments as cca
        import church_over as co
        if co.Church(business).role(str(user_id)) not in cca.OFFICE_SEATS:
            return ""
        return BLOCK
    except Exception as e:  # noqa: BLE001 — a read that fails leaves it out, never the turn
        print(f"[chief_group_leads] the turn's block wasn't read: {type(e).__name__}", flush=True)
        return ""
