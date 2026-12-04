"""church_playbooks.py — a plain-word playbook for each role at a church (mission M-15, step 2).

Kevin, 2026-12-01 (via KAI): role playbooks, then "teach me my role". This module only puts together what the
church's records already say; no model call, no new store. That keeps a playbook cheap and true, and every
church gets the same shape:

    1. In short ............ one line
    2. Yours ............... three to five things it is responsible for
    3. Your week ........... the rhythm by day (duty days, Sunday)
    4. Where it's done ..... the page in the menu's words, and what Chief can do for it (only the verbs that
                             exist and are switched on at this church)
    5. Who you answer to ... from the who's who (church_whos_who), never typed into a playbook
    6. Not yours ........... the walls ("giving isn't part of this role")

Where each part comes from:
    an office duty ....... church_duties.CATALOG (does, day, money) and chief_office.place (its page)
    a leader role ........ the church's own role (its title and definition) and church_roles.JOBS (does, gets,
                           sees, never, where)
    a group or a team .... M-8: the group's leader and co-leaders, its kind (church_leaders_all.KIND_WORD)
    a Sunday role ........ M-7: sunday_hub's roles and worship_team.CAN (what each part may change)
    a serving place ...... the team's places (serve_positions) and who is trained in them
    a department ......... the leaders map: leads, oversees
    a login .............. the seat: owner, Admin, Manager, Member, Viewer

    playbook(pic, thing, ...)   one thing's playbook: "what does a greeter do?", "the youth leader's playbook"
    person_playbook(pic, p,...) one person's, all their roles together: "teach me my role", "what's Dana's job?"

The church's own wording is the next step (M-15: the small notes table); until it lands, a playbook is
generated only.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

RESULT_MAX = 3500          # one result under the tool loop's cap, with room to spare
OWNS_MAX = 5               # "Yours": three to five things
WEEK_MAX = 8
WHERE_MAX = 6
CAN_MAX = 6                # what Chief can do, named in one playbook

# What Chief can do, in plain words. Every verb a playbook names is here, and each one must exist in
# chief_of_staff.ACTION_HANDLERS (test_church_playbooks pins it); a verb switched off at a church is left out.
VERB_SAYS: Dict[str, str] = {
    "whos_who": "say who does what and who to go to",
    "my_work": "read what's yours this week",
    "church_people": "read first-time guests, who's drifting and attendance",
    "everyone_who_leads": "list everyone who leads, and what has no leader",
    "list_map": "read the leaders map",
    "group_leaders": "read a group's leaders and who it answers to",
    "add_group_co_leader": "add a co-leader to a group",
    "set_group_lead": "name a group's leader",
    "serving_spot": "read a service's serving spots",
    "offer_serving_spot": "offer an open spot to the trained people on the team",
    "fill_serving_spots": "ask people for every open spot over the coming weeks",
    "serving_week": "read the volunteers' week",
    "this_sunday": "read this Sunday's plan and who serves",
    "sunday_roles": "read who holds each Sunday role",
    "give_sunday_role": "give someone a part on the Sunday team",
    "event_volunteers": "read and fill an event's volunteers",
    "ask_into_role": "ask someone into a role",
    "move_duty": "name who does an office duty",
    "team_week": "read the office team's week",
    "job_of": "read someone's job description",
    "monthly_report_draft": "draft the monthly report",
    "giving_counts": "read the giving counts",
}

DUTY_VERBS: Dict[str, Sequence[str]] = {
    "first_guests": ("church_people",),
    "care_visits": ("church_people",),
    "shepherding": ("church_people",),
    "groups": ("everyone_who_leads", "group_leaders"),
    "leaders_list": ("everyone_who_leads", "list_map"),
    "new_leaders": ("ask_into_role",),
    "serve_schedule": ("serving_spot", "fill_serving_spots", "serving_week"),
    "ministry_ops": ("serving_spot", "fill_serving_spots", "serving_week"),
    "serve_teams": ("serving_spot",),
    "events": ("event_volunteers",),
    "outreach_nights": ("event_volunteers",),
    "sunday_plan": ("this_sunday",),
    "production_schedule": ("this_sunday", "give_sunday_role"),
    "churchsavvy_team": ("give_sunday_role",),
    "monthly_report": ("monthly_report_draft",),
    "oversee_lanes": ("team_week", "job_of"),
    "deposit": ("giving_counts",),
}

JOB_VERBS: Dict[str, Sequence[str]] = {
    "senior": ("whos_who", "ask_into_role", "set_group_lead", "give_sunday_role", "move_duty"),
    "pastoral": ("church_people",),
    "prayer": (),
    "care": ("church_people",),
    "ministry": ("everyone_who_leads", "group_leaders"),
    "team": ("serving_spot", "offer_serving_spot", "fill_serving_spots"),
    "welcome": ("church_people",),
    "teach": ("group_leaders", "add_group_co_leader"),
    "kids": (),
    "office": ("team_week",),
}

# M-7's Sunday roles, in every church's words (sunday_hub's roles; worship_team.CAN for what each may change).
SUNDAY: Dict[str, Dict[str, Any]] = {
    "Sunday planner": {
        "short": "Plans the whole order of service with the worship leader and the pastor.",
        "owns": ["The order of service, from the first song to the last word",
                 "The song list and the words on the screens",
                 "Who serves when, with the schedulers"],
        "week": ["Tue: the order of service", "Wed: the worship and production teams", "Sun: the service"],
        "where": ["operate:serve-order", "operate:serve-schedule"],
        "verbs": ("this_sunday", "sunday_roles"),
        "never": ["Giving and the offering count", "Running the screens on Sunday (the booth does)"]},
    "Media and tech": {
        "short": "Runs the screens, the sound and the stream on Sunday.",
        "owns": ["The screens during the service", "The livestream", "Clips and covers after Sunday"],
        "week": ["Sat: the stream is ready", "Sun: the screens and the stream", "Mon: clips and covers"],
        "where": ["operate:sunday-home", "grow:live", "operate:worship-media"],
        "verbs": ("this_sunday",),
        "never": ["Changing the order of service (a planner or the worship leader does; on a Sunday the pastor "
                  "opened, media may)", "Giving"]},
}

# A group's leader, by its kind (M-8: one leader row, co-leaders, an answers-to).
GROUP: Dict[str, Dict[str, Any]] = {
    "serve team": {
        "short": "Leads a serving team: its places, its people and its Sundays.",
        "owns": ["The team's places and who is trained in each", "Each Sunday's spots filled",
                 "Welcoming new people onto the team", "A word of thanks to the team"],
        "week": ["Wed: who serves when", "Sun: the team serves"],
        "where": ["operate:serve-teams", "operate:serve-schedule"],
        "verbs": ("group_leaders", "add_group_co_leader", "serving_spot", "offer_serving_spot"),
        "never": ["Giving", "Prayer kept for the pastors", "People off the team"]},
    "small group": {
        "short": "Leads a small group: its gatherings and its people.",
        "owns": ["The group's gatherings", "Knowing who came and who's missing",
                 "Passing on a care need or a prayer request", "Raising up a co-leader"],
        "week": ["The group's own day: the gathering"],
        "where": ["operate:groups"],
        "verbs": ("group_leaders", "add_group_co_leader"),
        "never": ["Giving", "Prayer kept for the pastors"]},
    "class": {
        "short": "Leads a class: its lessons and its people.",
        "owns": ["The lessons", "Who came", "Following up with someone who missed"],
        "week": ["The class's own day"],
        "where": ["operate:groups", "build:course-studio"],
        "verbs": ("group_leaders", "add_group_co_leader"),
        "never": ["Giving", "Prayer kept for the pastors"]},
    "ministry": {
        "short": "Leads a ministry: its leaders, its people and what it does through the year.",
        "owns": ["The ministry's leaders and helpers", "Its gatherings and events",
                 "Its people known and cared for", "Asking for rooms and help through the office"],
        "week": ["The ministry's own days"],
        "where": ["operate:groups", "operate:leaders"],
        "verbs": ("group_leaders", "add_group_co_leader", "everyone_who_leads"),
        "never": ["Giving", "Prayer kept for the pastors", "People outside the ministry"]},
}
GROUP["group"] = GROUP["small group"]

SEAT: Dict[str, Dict[str, Any]] = {
    "owner": {"short": "The pastor's login: over the whole church, and the top of every chain.",
              "owns": ["Who leads what: roles, group leaders and Sunday roles", "The office's duties and lanes",
                       "Anything no one else holds"],
              "verbs": ("whos_who", "ask_into_role", "set_group_lead", "give_sunday_role", "move_duty"),
              "never": []},
    "admin": {"short": "An Admin login: does every office duty, money ones too.",
              "owns": ["Every office duty no one else is named for", "The office's week and its asks"],
              "verbs": ("whos_who", "team_week", "move_duty"), "never": []},
    "manager": {"short": "A Manager login: the office duties given to them, and the lanes they're in.",
                "owns": [], "verbs": ("whos_who", "team_week"),
                "never": ["Money duties, unless one is given to them"]},
    "member": {"short": "A Member login: what they lead, through this app and the Lead tab.",
               "owns": [], "verbs": ("whos_who",),
               "never": ["Other people's office duties", "Giving"]},
    "viewer": {"short": "A Viewer login: reads what it is shown, changes nothing.",
               "owns": [], "verbs": ("whos_who",), "never": ["Changing anything"]},
}

# Who to go to for the things around any role, by the office duty that holds each.
AROUND = (("the building or a room", ("building", "rooms")), ("care or a visit", ("care_visits",)),
          ("money or a pay-back", ("pay", "books")), ("the calendar", ("calendar",)))


def _plain(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _join(words: Iterable[str]) -> str:
    words = [w for w in words if w]
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _page(key: str) -> str:
    try:
        import church_findway
        p = church_findway.page(key)
        return _plain(p["where"]) if p else ""
    except Exception:  # noqa: BLE001 — a page we can't name is left out
        return ""


def _duty_place(key: str) -> str:
    try:
        import chief_office
        return _plain(chief_office.place(key) or "")
    except Exception:  # noqa: BLE001
        return ""


def _duty_key(label: str) -> str:
    import church_duties as cd
    n = _plain(label).lower()
    return next((k for k, d in cd.CATALOG.items() if d["label"].lower() == n), "")


# ─── What Chief can do, here ──────────────────────────────────────────

def chief_can(verbs: Iterable[str], business_id: Any, *, handlers: Optional[Dict[str, Any]] = None,
              allowed: Optional[Callable[[str], bool]] = None) -> List[str]:
    """The verbs among these that exist and are switched on at this church (the answer check's own rule,
    chief_truth._switched_off), and that this login may use (`allowed`), each once, in order."""
    if handlers is None:
        import chief_of_staff
        handlers = chief_of_staff.ACTION_HANDLERS
    import chief_truth
    out: List[str] = []
    for v in verbs:
        if v in out or v not in VERB_SAYS or v not in handlers:
            continue
        if chief_truth._switched_off(handlers[v], business_id):
            continue
        if allowed is not None and not allowed(v):
            continue
        out.append(v)
    return out


def _can_line(verbs: List[str]) -> str:
    return "Chief can " + "; ".join(f"{VERB_SAYS[v]} ({v})" for v in verbs[:CAN_MAX]) + "." if verbs else ""


# ─── One thing's parts ────────────────────────────────────────────────

def _blank(title: str, short: str = "") -> Dict[str, Any]:
    return {"title": title, "short": short, "owns": [], "week": [], "where": [], "verbs": [], "never": [],
            "answers": [], "kind": ""}


def duty_parts(key: str) -> Optional[Dict[str, Any]]:
    import church_duties as cd
    d = cd.CATALOG.get(key)
    if not d:
        return None
    b = _blank(f"the office duty “{d['label']}”", d["does"])
    b["kind"] = "duty"
    b["owns"] = [d["does"].rstrip(".")]
    if d.get("day"):
        b["week"] = [f"{d['day']}: {d['label']}"]
    where = _duty_place(key) or "; ".join(d.get("opens") or [])
    b["where"] = [where] if where else []
    b["verbs"] = list(DUTY_VERBS.get(key, ()))
    if not d.get("money"):
        b["never"] = ["Money (giving, the books, pay), unless a money duty is given too"]
    return b


def role_parts(defn: Dict[str, Any], church: str = "") -> Dict[str, Any]:
    """A church's own role (church_leader_roles' library row) with its job's words."""
    import church_job_descriptions as cjd
    import church_roles as cr
    title = _plain(defn.get("title")) or "This role"
    job = cr.JOBS.get(str(defn.get("job") or "")) or {}
    b = _blank(f"the role “{title}”", cjd.definition(defn, title, church) + ".")
    b["kind"] = "role"
    for k in ("does", "gets", "sees"):
        line = _plain(job.get(k)).rstrip(".")
        start = " ".join(line.lower().split()[:4])
        if line and not any(start in o.lower() for o in b["owns"]):     # the senior's gets is in its does
            b["owns"].append(line)
    if job.get("where"):
        b["where"] = [_plain(job["where"]).rstrip(".")]
    b["verbs"] = list(JOB_VERBS.get(str(defn.get("job") or ""), ()))
    b["job"] = str(defn.get("job") or "")
    never = _plain(job.get("never")).rstrip(".")
    if never and never.lower() != "nothing is hidden":
        b["never"] = [never]
    return b


def _from_table(title: str, row: Dict[str, Any], kind: str) -> Dict[str, Any]:
    b = _blank(title, row["short"])
    b["kind"] = kind
    b["owns"] = list(row.get("owns") or [])
    b["week"] = list(row.get("week") or [])
    b["where"] = [w for w in (_page(k) for k in row.get("where") or []) if w]
    b["verbs"] = list(row.get("verbs") or ())
    b["never"] = list(row.get("never") or [])
    return b


def group_parts(name: str, of: str) -> Dict[str, Any]:
    row = GROUP.get(_plain(of).lower()) or GROUP["group"]
    return _from_table(f"leading “{_plain(name)}”" + (f" ({of})" if of else ""), row, "group")


def sunday_parts(label: str) -> Optional[Dict[str, Any]]:
    row = SUNDAY.get(label)
    return _from_table(f"the Sunday role “{label}”", row, "sunday") if row else None


def place_parts(name: str, team: str) -> Dict[str, Any]:
    b = _blank(f"serving as “{_plain(name)}” on {team}", f"Serves on {team} as {_plain(name)} on the Sundays "
                                                         "they're asked, and says yes or no in the app.")
    b["kind"] = "place"
    b["owns"] = [f"Saying yes or no when asked to serve as {_plain(name)}", "Being there on time on the day",
                 f"Telling {team}'s leader early when they can't"]
    b["week"] = ["Sun: serving, on the Sundays they said yes to"]
    b["where"] = [w for w in (_page("operate:serve-schedule"),) if w]
    b["verbs"] = ["serving_spot"]
    b["never"] = ["Giving", "Changing the schedule (the team's leader does)"]
    return b


def department_parts(name: str, how: str) -> Dict[str, Any]:
    over = how.startswith("oversee")
    b = _blank(f"{'overseeing' if over else 'leading'} the {_plain(name)} department",
               (f"Oversees the {name} department: its leader answers to them." if over else
                f"Leads the {name} department: its people, its leaders and its work."))
    b["kind"] = "department"
    b["owns"] = (["The department's leader, and helping them lead", "The department's place on the leaders map"]
                 if over else ["The department's people and helpers", "Its work through the year",
                               "Asking the office for rooms, posts and help"])
    b["where"] = [w for w in (_page("operate:leaders"),) if w]
    b["verbs"] = ["everyone_who_leads", "list_map"]
    b["never"] = ["Giving", "Prayer kept for the pastors"]
    return b


def teacher_parts(name: str) -> Dict[str, Any]:
    return group_parts(name, "class")


def kids_parts() -> Dict[str, Any]:
    b = _blank("leading Kids check-in", "Leads the kids rooms on Sunday: check-in, the rooms and safe pick-up.")
    b["kind"] = "kids"
    b["owns"] = ["Every child checked in and picked up by the right adult", "The kids rooms and their helpers",
                 "Allergies and notes read before the service"]
    b["week"] = ["Sun: check-in and the kids rooms"]
    b["where"] = [w for w in (_page("operate:kids"), _page("operate:stations")) if w]
    b["never"] = ["Giving", "Prayer", "Adults' records"]
    return b


def seat_parts(seat: str) -> Optional[Dict[str, Any]]:
    row = SEAT.get(seat)
    if not row:
        return None
    b = _blank({"owner": "the pastor's login"}.get(seat, f"a {seat.title()} login"), row["short"])
    b["kind"] = "seat"
    b["owns"] = list(row["owns"])
    b["verbs"] = list(row["verbs"])
    b["never"] = list(row["never"])
    return b


# ─── Rendering ────────────────────────────────────────────────────────

def _around(pic: Any, me_key: str = "") -> List[str]:
    """Who to go to for the things around a role: whoever does each office duty, else the owner and Admins."""
    out = []
    for what, keys in AROUND:
        names: List[str] = []
        for k in keys:
            import church_duties as cd
            t = pic.find_thing("duty", cd.CATALOG[k]["label"]) if k in cd.CATALOG else None
            names += [h["name"] for h in (t or {}).get("holders") or [] if h.get("key") != me_key]
        names = list(dict.fromkeys(names))[:3]
        out.append(f"{what}: {_join(names) if names else 'the owner or an Admin'}")
    return out


def render(b: Dict[str, Any], verbs: List[str]) -> str:
    lines = [f"PLAYBOOK: {b['title']}"]
    if b["short"]:
        lines.append(f"1 In short: {b['short']}")
    if b["owns"]:
        lines.append("2 Yours: " + "; ".join(dict.fromkeys(b["owns"][:OWNS_MAX])) + ".")
    if b["week"]:
        lines.append("3 Your week: " + "; ".join(dict.fromkeys(b["week"][:WEEK_MAX])) + ".")
    where = "; ".join(dict.fromkeys(w for w in b["where"][:WHERE_MAX] if w))
    can = _can_line(verbs)
    if where or can:
        lines.append("4 Where it's done: " + " ".join(x for x in ((where + ".") if where else "", can) if x))
    if b["answers"]:
        lines.append("5 Who you answer to / who to go to: " + "; ".join(b["answers"]) + ".")
    if b["never"]:
        lines.append("6 Not yours: " + "; ".join(dict.fromkeys(b["never"])) + ".")
    return "\n".join(lines)


def _fit(blocks: List[str], tail: str = "") -> str:
    out: List[str] = []
    used = len(tail)
    for i, blk in enumerate(blocks):
        if used + len(blk) + 2 > RESULT_MAX:
            out.append(f"…and {len(blocks) - i} more; ask about one by name.")
            break
        out.append(blk)
        used += len(blk) + 2
    return "\n\n".join(out + ([tail] if tail else []))


# ─── A thing's playbook, and a person's ──────────────────────────────

def thing_parts(pic: Any, t: Dict[str, Any], defs: Sequence[Dict[str, Any]] = (),
                church: str = "") -> Optional[Dict[str, Any]]:
    kind = t["kind"]
    if kind == "duty":
        return duty_parts(_duty_key(t["name"]))
    if kind == "role":
        d = next((d for d in defs if _plain(d.get("title")).lower() == t["name"].lower()), None)
        return role_parts(d, church) if d else None
    if kind == "group":
        return group_parts(t["name"], t.get("of") or "")
    if kind == "sunday":
        return sunday_parts(t["name"])
    if kind == "place":
        return place_parts(t["name"], t.get("team") or "a Sunday team")
    if kind == "department":
        return department_parts(t["name"], "leads")
    if kind == "class":
        return teacher_parts(t["name"])
    if kind == "kids":
        return kids_parts()
    return None


def playbook(pic: Any, t: Dict[str, Any], *, business_id: Any, defs: Sequence[Dict[str, Any]] = (),
             church: str = "", allowed: Optional[Callable[[str], bool]] = None,
             handlers: Optional[Dict[str, Any]] = None, me_key: str = "") -> str:
    """One thing's playbook, with who holds it and who they answer to from the who's who. The asker
    (me_key) is "you" (call 10: never the asker in the third person)."""
    import church_whos_who as ww
    b = thing_parts(pic, t, defs, church)
    if not b:
        return ""
    holders = [h for h in t.get("holders") or [] if h.get("how") not in ("serves in it", "learning it")]
    if holders:
        plain = ("leader", "holds it", "does it", "leads it")
        b["answers"].append("Held by " + _join(list(dict.fromkeys(
            ww._who(h, me_key) + ("" if h.get("how") in plain or str(h.get("how") or "").startswith("leads ")
                         else f" ({h['how']})") for h in holders))[:6]))
        ups = []
        for h in holders:
            p = pic.people.get(h.get("key") or "")
            if p and p.get("answers_to"):
                up = ww._up(pic, p["answers_to"], me_key)
                ups.append(f"you answer to {up}" if ww._is_me(p.get("key"), me_key) else f"{p['name']} answers to {up}")
        b["answers"] += list(dict.fromkeys(ups))[:4]
    elif t["kind"] != "duty":
        b["answers"].append("Nobody is recorded for it yet; the owner or an Admin can name someone")
    b["answers"].append("for the rest, " + "; ".join(_around(pic)))
    return render(b, chief_can(b["verbs"], business_id, handlers=handlers, allowed=allowed))


def _person_blocks(pic: Any, p: Dict[str, Any], defs: Sequence[Dict[str, Any]], church: str) -> List[Dict[str, Any]]:
    import church_over as co
    out: List[Dict[str, Any]] = []
    for r in p.get("roles") or []:
        kind, what, how = r["kind"], r["what"], r.get("how") or ""
        b: Optional[Dict[str, Any]] = None
        if kind == "role":
            d = next((d for d in defs if _plain(d.get("title")).lower() == what.lower()), None)
            b = role_parts(d, church) if d else None
            if b and r.get("asked"):
                b["short"] = "(Asked; hasn't said yes yet.) " + b["short"]
        elif kind == "group":
            of = how[how.find("(") + 1:how.rfind(")")] if "(" in how else ""
            b = group_parts(what, of)
            if how.startswith("co-leads"):
                b["title"] = "co-" + b["title"]
        elif kind == "department" and not how.startswith("helps"):
            b = department_parts(what, how)
        elif kind == "sunday":
            b = sunday_parts(what.split(" (")[0])
        elif kind == "serving":
            name, _, team = what.partition(" on ")
            b = place_parts(name, team or "a Sunday team")
        elif kind == "teacher":
            b = teacher_parts(what)
        elif kind == "kids":
            b = kids_parts()
        if b:
            out.append(b)
    seat = p.get("seat") or ""
    if seat in co.KEEPS_ALL or seat == "owner":
        senior = any(b.get("job") == "senior" for b in out)
        s = None if (seat == "owner" and senior) else seat_parts("owner" if seat == "owner" else "admin")
        if s:
            out.insert(0, s)
    else:
        keys = [k for k in (_duty_key(lbl) for lbl in p.get("duties") or []) if k]
        if keys:
            import church_duties as cd
            b = _blank("their office duties", f"{len(keys)} office "
                                              f"dut{'y' if len(keys) == 1 else 'ies'} given to them by name.")
            b["kind"] = "duties"
            for k in keys:
                d = duty_parts(k) or {}
                b["owns"].append(f"{cd.CATALOG[k]['label']}: {cd.CATALOG[k]['does'].rstrip('.')}")
                b["week"] += d.get("week") or []
                b["where"] += d.get("where") or []
                b["verbs"] += list(d.get("verbs") or [])
            if not any(cd.CATALOG[k].get("money") for k in keys):
                b["never"] = ["Money (giving, the books, pay)"]
            out.insert(0, b)
        s = seat_parts(seat) if seat in ("manager", "member", "viewer") else None
        if s:
            out.append(s)
    return out


def person_playbook(pic: Any, p: Dict[str, Any], *, business_id: Any, defs: Sequence[Dict[str, Any]] = (),
                    church: str = "", allowed: Optional[Callable[[str], bool]] = None,
                    handlers: Optional[Dict[str, Any]] = None, you: bool = False,
                    me_key: str = "") -> Dict[str, Any]:
    """{text, found}: one person's playbook, each of their roles in the same six parts, then who they answer
    to and who to go to (the who's who, once)."""
    blocks = _person_blocks(pic, p, defs, church)
    who = "You" if you else p["name"]
    if not blocks:
        return {"text": f"{who}: nothing they lead or hold is recorded yet, so there's no playbook to read. The "
                        "owner or an Admin can give a role on Leaders & roles, or name them a group's leader.",
                "found": 0}
    texts = [render(b, chief_can(b["verbs"], business_id, handlers=handlers, allowed=allowed)) for b in blocks]
    import church_whos_who as ww
    up = (ww._up(pic, p["answers_to"], me_key) + (f" ({p['answers_why']})" if p.get("answers_why") else "")) if p.get("answers_to") \
        else (p.get("answers_fallback") or ("no one: the top of every chain" if p.get("seat") == "owner"
                                            else "not recorded yet (the leaders map or the group sets it)"))
    tail = f"Who {'you answer' if you else 'they answer'} to: {up}. Who to go to: " + "; ".join(
        _around(pic, p.get("key") or "")) + "."
    head = f"{who}" + (f", {p['title']}" if p.get("title") and p["title"] != p["name"] else "") + \
        f": {len(blocks)} part{'s' if len(blocks) != 1 else ''} to {'your' if you else 'their'} role."
    return {"text": head + "\n\n" + _fit(texts, tail), "found": len(blocks)}


# ─── "Teach me my role": the asker's playbook, one part at a time ──────
#
# Five parts, one a turn, in the chat or on a call (kai/reviews/M-15-chief-people-roles.md section 4). No store
# for where they are: each part's result names the next, and the turn's WHO'S WHO block tells Chief how to
# ask for it, so a "yes" three turns later still finds the next part.

LESSON = {1: "the role", 2: "your week", 3: "where it's done", 4: "one real thing now", 5: "who to go to"}
PLATE_VERBS = ("my_work", "this_sunday", "serving_spot", "serving_week", "team_week")

# On a call a part is said, not read (Kevin's tenth test call, 2026-12-02: parts of 112, 94, 87 and 90 words,
# where the line said "on a call two or three sentences"). As for every call answer (Kevin, 2026-11-30), the
# length is Chief's judgment, never a count and never a cut: the part says how to say it, and hands over
# only what can be said, so a lead pastor's seven roles are one role and the others by name.
CALL_SAY = ("This is a call, so say it the way you'd tell them face to face: the heart of this part, in your own "
            "words, warmly. The lines below are for you, not for reading out; they can always ask for more.")
CALL_WEEK = 3
CALL_WHERE = 2
CALL_NEVER = 2
# A page is opened only on a yes (Kevin's eleventh call, 2026-12-02: part 3 opened Leaders & roles by itself,
# because the part said "Offer to open the first one for them (navigate)" and a verb's name reads as a go).
ASK_OPEN = ("Ask if they'd like you to open {what} for them, as a question (\"Want me to open it?\"), and stop "
            "there. Open it only when they say yes, never on your own.")
# Part 2 leads with the asker's own serving (Kevin's twelfth call, 2026-12-04: it listed the church's open spots
# and never said he'd been asked to usher that Sunday and hadn't answered, or that he was on Usher the Sunday after).
OWN_SERVING = ("Start with their own serving: read it first with serving_spot {\"me\": true}, and open this part "
               "with what it shows of theirs. First what they're asked for and haven't answered yet (\"you're asked "
               "to … and haven't said yet\"; they say yes or no in the member app), then what they're on (\"you're on "
               "…\"). Only after that, anything the church still needs filled. If it shows nothing of theirs, say so "
               "in a few words and go on.")


def _on_call() -> bool:
    """This turn is a call (chief_of_staff's own mark); False outside a turn or on any failure."""
    try:
        import chief_of_staff
        return bool(chief_of_staff._on_a_call())
    except Exception:  # noqa: BLE001
        return False


def lesson(pic: Any, p: Dict[str, Any], step: int, *, business_id: Any, defs: Sequence[Dict[str, Any]] = (),
           church: str = "", allowed: Optional[Callable[[str], bool]] = None,
           handlers: Optional[Dict[str, Any]] = None, call: Optional[bool] = None) -> Dict[str, Any]:
    """{text, found}: one part of the asker's own role, with what to say and the next part to offer. On a
    call (`call`, else the turn's own mark) it hands over what can be said aloud, and says how."""
    step = step if step in LESSON else 1
    call = _on_call() if call is None else call
    blocks = _person_blocks(pic, p, defs, church)
    if not blocks:
        return {"text": "Nothing you lead or hold is recorded yet, so there's no role to walk through. The owner or "
                        "an Admin can give you a role on Leaders & roles, or name you a group's leader.", "found": 0}
    lines = [f"TEACH ME MY ROLE, part {step} of 5: {LESSON[step]}. "
             + (CALL_SAY if call else "Say it in your own words, warmly.")]
    if step == 1:
        # On a call: the role at the heart of it (a senior pastor's own role, else the first), and the others
        # only as a number, since the parts to come cover them. Typed, every role.
        main = next((b for b in blocks if b.get("job") == "senior"), blocks[0])
        for b in [main] if call else blocks:
            owns = "; ".join(list(dict.fromkeys(b["owns"]))[:3])
            lines.append(f"- {b['title']}: {b['short']}" + (f" Theirs: {owns}." if owns else ""))
        others = len(blocks) - 1
        if call and others:
            lines.append(f"They also hold {others} other role{'s' if others != 1 else ''}. The parts to come cover "
                         "them, so here it's enough to say there are others.")
        up = p.get("answers_to") or ("no one: the top of every chain" if p.get("seat") == "owner"
                                     else "not recorded yet")
        lines.append(f"They answer to: {up}.")
    elif step == 2:
        # Their own serving first, for anyone, whatever their roles' verbs (a senior pastor's have no serving read):
        # it's theirs to hear (chief_serving_spots._my_serving).
        if chief_can(["serving_spot"], business_id, handlers=handlers, allowed=allowed):
            lines.append(OWN_SERVING)
        week = list(dict.fromkeys(w for b in blocks for w in b["week"]))[:CALL_WEEK if call else WEEK_MAX]
        lines.append("Their week: " + ("; ".join(week) if week else
                                      "no set days are recorded; it follows the Sundays and gatherings they're "
                                      "given") + ".")
        mine = [v for b in blocks for v in b["verbs"] if v in PLATE_VERBS]
        # my_work is the office's own list (church_map_asks.OFFICE): offered to anyone else, it refuses, and on
        # Kevin's tenth call that refusal was said aloud in part 2.
        office = ["my_work"] if p.get("seat") in ("manager", "admin") else []
        plate = chief_can(list(dict.fromkeys(office + [v for v in mine if v != "my_work" or office])), business_id,
                          handlers=handlers, allowed=allowed)
        if plate:
            lines.append(("After their own, to say what else is on their plate (what the church needs filled), "
                          if OWN_SERVING in lines else "To say what's on their plate right now, ") +
                         "read it first with: " + ", ".join(plate) +
                         ". Say only what that read shows" + (", and on a call what matters in it for them, not "
                                                              "each item it lists." if call else "."))
    elif step == 3:
        where = list(dict.fromkeys(w for b in blocks for w in b["where"] if w))[:CALL_WHERE if call else WHERE_MAX]
        lines.append("Where it's done: " + ("; ".join(where) if where else "this app and the member app's Lead tab")
                     + ".")
        lines.append(ASK_OPEN.format(what="the first one"))
    elif step == 4:
        can = chief_can([v for b in blocks for v in b["verbs"]], business_id, handlers=handlers, allowed=allowed)
        if can:
            lines.append(_can_line(can))
            lines.append("Offer one real thing from that list to do together now. Read back exactly what you'll do "
                         "and wait for their yes (on a call, a plain yes) before doing it.")
        else:
            lines.append("Nothing in this role is something Chief can do for them here yet. Say so plainly. "
                         + ASK_OPEN.format(what="the page where they do it"))
    else:
        lines.append("Who to go to: " + "; ".join(_around(pic, p.get("key") or "")) + ".")
        never = list(dict.fromkeys(n for b in blocks for n in b["never"]))[:CALL_NEVER if call else None]
        if never:
            lines.append("Not theirs: " + "; ".join(never) + ".")
    if step < 5:
        lines.append(f"Next: part {step + 1}, {LESSON[step + 1]}. Ask if they're ready; on their yes call whos_who "
                     f"with me: true, playbook: true, step: {step + 1}.")
    else:
        lines.append("This was the last part. Tell them they can ask about any part again, any time.")
    return {"text": "\n".join(lines), "found": len(blocks)}


def generic(word: str) -> Optional[Dict[str, Any]]:
    """A playbook by a role's kind when no record at this church names it ("what does a Manager do?",
    "a small group leader"): a seat, a Sunday role, a group's kind or a leader role's job."""
    import church_roles as cr
    w = _plain(word).lower()
    for seat in ("admin", "manager", "member", "viewer"):
        if re.search(rf"\b{seat}s?\b", w):
            return seat_parts(seat)
    for label in SUNDAY:
        if label.lower() in w or (label == "Media and tech" and re.search(r"\b(media|tech|booth)\b", w)):
            return sunday_parts(label)
    for kind in ("serve team", "small group", "class", "ministry"):
        if kind in w:
            return group_parts(kind.title(), kind)
    for key, job in cr.JOBS.items():
        if job["label"].lower() in w:
            return role_parts({"title": job["label"], "job": key})
    return None
