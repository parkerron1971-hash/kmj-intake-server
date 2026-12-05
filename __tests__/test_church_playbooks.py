"""Role playbooks (church_playbooks.py, mission M-15 step 2), through whos_who {..., playbook: true}.

  1. one shape for every role: in short, yours, your week, where it's done (and what Chief can do), who you
     answer to and who to go to, what isn't yours
  2. put together from what the church keeps: a duty's catalog line, a role's own definition and its job, a
     group's kind, a Sunday role, a serving place; who answers to whom from the who's who
  3. a playbook only promises a Chief verb that exists, and only where its switch is on at this church
  4. "teach me my role" is the asker's playbook, every part of their role; a Member sees no one else's duties
  5. its own switch (CHIEF_ROLE_PLAYBOOKS, on for every church since 2026-12-02), and it needs the who's who on too
  6. at a church that isn't the platform owner's (Grace Baptist), and no church's words are anyone else's
"""
from __future__ import annotations

import asyncio
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import chief_of_staff  # noqa: E402,F401 — first, as Chief loads them
import chief_church_assignments as cca  # noqa: E402
import chief_whos_who as cww  # noqa: E402
import church_playbooks as pb  # noqa: E402
import church_whos_who as ww  # noqa: E402
from church_three import GRACE, LOVE_CITY as LC, church  # noqa: E402
from test_church_whos_who import db  # noqa: E402,F401 — Grace Baptist with a Welcome Team and its places

PARTS = ("1 In short:", "2 Yours:", "4 Where it's done:", "5 Who you answer to / who to go to:")


@pytest.fixture
def chief(db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CHIEF_WHOS_WHO", "on")
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "on")
    who = {"uid": church(db, GRACE)["owner_id"]}
    monkeypatch.setattr(cca, "_turn_user", lambda: who["uid"])
    return {"db": db, "who": who}


def ask(biz=GRACE, **action):
    return asyncio.run(cww.HANDLERS["whos_who"](None, {"id": biz}, {"playbook": True, **action}))


def test_every_verb_a_playbook_names_exists():
    named = set(pb.VERB_SAYS)
    for table in (pb.DUTY_VERBS, pb.JOB_VERBS):
        for verbs in table.values():
            assert set(verbs) <= named
    for table in (pb.SUNDAY, pb.GROUP, pb.SEAT):
        for row in table.values():
            assert set(row["verbs"]) <= named
    assert named <= set(chief_of_staff.ACTION_HANDLERS), named - set(chief_of_staff.ACTION_HANDLERS)
    import church_duties as cd
    import church_roles as cr
    assert set(pb.DUTY_VERBS) <= set(cd.CATALOG) | {cd.MINISTRY_OPS} and set(pb.JOB_VERBS) == set(cr.JOBS)


def test_a_verb_switched_off_here_is_never_promised(monkeypatch):
    def gated(*a, **k):
        return None
    gated.open_here = lambda bid: bid == "on-here"
    handlers = {"whos_who": gated, "serving_spot": lambda *a: None}
    assert pb.chief_can(["whos_who", "serving_spot", "no_such"], "on-here", handlers=handlers) == [
        "whos_who", "serving_spot"]
    assert pb.chief_can(["whos_who", "serving_spot"], "elsewhere", handlers=handlers) == ["serving_spot"]
    assert pb.chief_can(["whos_who"], "on-here", handlers=handlers, allowed=lambda v: False) == []


def test_a_place_on_a_team_is_one_shape_with_who_leads_it(chief, monkeypatch):
    out = ask(thing="what does a greeter do?")
    text = out["result"]
    assert not out.get("failed") and out["label"].startswith("Playbook")
    assert text.startswith("PLAYBOOK: serving as “Greeter” on Welcome Team")
    for part in PARTS + ("6 Not yours:",):
        assert part in text
    assert "Held by Della Hart" in text and "Leon Jordan" not in text      # who serves isn't who it's held by
    # Serving through Chief (CHIEF_SERVING_SPOTS) is the owner's church's by default, so Grace Baptist's playbook
    # points to the page and promises no verb that would refuse (the M-15 review's M2); switched on, it does.
    assert "Who serves when" in text and "(serving_spot)" not in text
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "on")
    assert "(serving_spot)" in ask(thing="what does a greeter do?")["result"]


def test_a_group_and_a_duty_say_their_own_work(chief):
    youth = ask(thing="the youth group")["result"]
    assert "leading “Youth” (ministry)" in youth and "Held by Yvette Long" in youth
    assert "Yvette Long answers to" in youth
    duty = ask(thing="the weekly text and email")["result"]
    assert "the office duty “The weekly text and email”" in duty and "3 Your week: Wed" in duty
    assert "Held by Sharon Wells" in duty and "Money (giving" in duty


def test_teach_me_my_role_is_every_part_of_mine(chief, monkeypatch):
    db = chief["db"]
    w = db.who[GRACE]
    chief["who"]["uid"] = "2a000000-0000-4000-8000-0000000000d1"
    db.t["business_users"].append({
        "business_id": GRACE, "user_id": chief["who"]["uid"], "role": "member", "status": "active",
        "contact_id": w["della"], "invited_email": "della@gracebaptist.org", "name": "Della Hart", "areas": [],
        "lane": None})
    text = ask(me=True)["result"]
    assert text.startswith("You")
    assert "leading “Welcome Team” (serve team)" in text and "a Member login" in text
    assert "Who you answer to:" in text and "Who to go to:" in text
    assert "(offer_serving_spot)" not in text            # off at Grace Baptist by default (the M-15 review's M2)
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "on")
    assert "(offer_serving_spot)" in ask(me=True)["result"]
    # A Member asking about the office: Sharon's roles, never her duties.
    sharon = ask(person="Sharon Wells")["result"]
    assert "The weekly text and email" not in sharon


BIBLE = "e0000000-0000-4000-8000-0000000000b1"


def test_a_member_seat_leader_with_no_role_row_is_themselves(chief):
    """The M-15 review's M3: a login was joined to its person only through the office's list (office seats and role
    holders). A Member seat tied to its record that leads a small group and serves as Greeter, with no role row, was
    told its login "isn't tied to a person", named in the third person, and never offered the lesson. Every active
    seat is now joined to its person."""
    import chief_whos_who as cww
    db = chief["db"]
    w = db.who[GRACE]
    uid = "2a000000-0000-4000-8000-0000000000e2"
    chief["who"]["uid"] = uid
    db.t["business_users"].append({
        "business_id": GRACE, "user_id": uid, "role": "member", "status": "active", "contact_id": w["leon"],
        "invited_email": "leon@example.com", "name": "Leon Jordan", "areas": [], "lane": None})
    db.t["groups"].append({"id": BIBLE, "business_id": GRACE, "name": "Tuesday Bible Study", "active": True,
                           "kind": "small_group", "answers_to_contact_id": None, "course_id": None,
                           "serve_option": None})
    db.t["group_members"].append({"group_id": BIBLE, "business_id": GRACE, "contact_id": w["leon"],
                                  "role": "leader", "co_leader": False})
    ww.forget()
    mine = ask(me=True)["result"]
    assert mine.startswith("You") and "isn't tied" not in mine, mine[:200]
    assert "Tuesday Bible Study" in mine and "Greeter" in mine
    part = ask(me=True, step=1)["result"]
    assert part.startswith("TEACH ME MY ROLE, part 1 of 5") and "isn't tied" not in part
    line = cww.turn_line(church(db, GRACE), uid)
    assert "Tuesday Bible Study: you" in line and "Leon Jordan" not in line
    pic = ww.picture(church(db, GRACE))
    assert pic.people[pic.by_login[uid]]["seat"] == "member"
    # A seat tied to no record stays unknown: nobody is guessed.
    db.t["business_users"][-1]["contact_id"] = None
    db.t["business_users"][-1]["invited_email"] = ""
    ww.forget()
    assert "isn't tied" in ask(me=True)["result"]


def test_the_owner_and_an_office_manager(chief):
    me = ask(me=True)["result"]
    assert "the role “Pastor”" in me and "the top of every chain" in me
    assert me.count("anything no one else holds") + me.count("Anything no one else holds") == 2   # once each
    sharon = ask(person="Sharon Wells")["result"]
    assert "their office duties" in sharon and "The weekly text and email" in sharon and "Wed" in sharon
    assert "a Manager login" in sharon


def test_a_role_nobody_holds_here_reads_from_its_kind(chief):
    text = ask(thing="what does a Manager do")["result"]
    assert "a Manager login" in text and "Money duties" in text
    gone = ask(thing="the zeppelin pilot")["result"]
    assert "no playbook for it yet" in gone


def test_every_playbook_fits_one_lookup(chief):
    for said in ({"me": True}, {"person": "Sharon Wells"}, {"thing": "greeter"}, {"thing": "youth"}):
        assert len(ask(**said)["result"]) <= pb.RESULT_MAX + 300
    for p in ww.picture(church(chief["db"], GRACE)).people.values():
        for bad in ("@", "phone"):
            assert bad not in ask(person=p["name"])["result"]


def test_its_own_switch_and_the_who_s_who_under_it(chief, monkeypatch):
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "off")
    assert "aren't switched on" in ask(me=True)["result"]
    assert not ask(me=True, playbook=False).get("failed")                  # the who's who still answers
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "on")
    monkeypatch.setenv("CHIEF_WHOS_WHO", "off")
    assert cww.playbooks_mode() == "off"
    monkeypatch.setenv("CHIEF_WHOS_WHO", "owner")
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == LC)
    assert cww.playbooks_mode() == "owner" and not cww.playbooks_open(GRACE) and cww.playbooks_open(LC)
    # Every church since 2026-12-02: unset is on, under the who's who's own switch.
    monkeypatch.delenv("CHIEF_ROLE_PLAYBOOKS")
    monkeypatch.delenv("CHIEF_WHOS_WHO")
    assert cww.mode() == "on" and cww.playbooks_mode() == "on" and cww.playbooks_open(GRACE)


def test_the_turn_block_says_playbooks_only_where_they_are_on(chief, monkeypatch):
    biz = church(chief["db"], GRACE)
    assert "playbook: true" in cww.turn_line(biz, chief["who"]["uid"])
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "off")
    line = cww.turn_line(biz, chief["who"]["uid"])
    assert line.startswith("WHO'S WHO") and "playbook: true" not in line


def test_the_tool_offers_the_playbook():
    assert "playbook" in cww.TOOL["input_schema"]["properties"]
    assert "teach me my role" in cww.TOOL["input_schema"]["properties"]["playbook"]["description"].lower()


def test_no_church_s_own_words_in_the_tables():
    import re
    text = repr((pb.SUNDAY, pb.GROUP, pb.SEAT, pb.VERB_SAYS, pb.AROUND))
    for word in ("Love City", "Love Works", "Leaderschool", "Executive Pastor", "YWD", "Teen Bible"):
        assert word not in text
    assert not re.search(r"[\w.]+@[\w.]+", text)



# ─── "Teach me my role": five parts, one a turn, offered once ─────────

def _della_signs_in(chief):
    db = chief["db"]
    w = db.who[GRACE]
    chief["who"]["uid"] = "2a000000-0000-4000-8000-0000000000d1"
    db.t["business_users"].append({
        "business_id": GRACE, "user_id": chief["who"]["uid"], "role": "member", "status": "active",
        "contact_id": w["della"], "invited_email": "della@gracebaptist.org", "name": "Della Hart", "areas": [],
        "lane": None})
    return w["della"]


def test_teach_me_my_role_is_five_parts_each_naming_the_next(chief):
    _della_signs_in(chief)
    parts = [ask(me=True, step=n)["result"] for n in range(1, 6)]
    for n, text in enumerate(parts, 1):
        assert text.startswith(f"TEACH ME MY ROLE, part {n} of 5")
        if n < 5:
            assert f"step: {n + 1}" in text and "Ask if they're ready" in text
    assert "Welcome Team" in parts[0] and "They answer to:" in parts[0]
    assert "Sun:" in parts[1]
    assert "Who serves when" in parts[2] and "Want me to open it?" in parts[2] and "navigate" not in parts[2]
    assert "wait for their yes" in parts[3]
    assert "Who to go to:" in parts[4] and "Not theirs:" in parts[4] and "last part" in parts[4]
    assert ask(me=True, step=1)["label"] == "Playbook: teach me my role, part 1"


def test_on_a_call_each_part_is_said_not_read_and_never_given_a_count(chief):
    """Kevin's tenth test call (2026-12-02): parts of 112, 94, 87 and 90 words, with "on a call two or three
    sentences" in the part. As for every call answer (2026-11-30), length is judgment: no count, no cut. On a
    call a part says how to say it and hands over only what can be said."""
    import re
    import chief_of_staff
    import church_whos_who as ww
    pic = ww.picture(church(chief["db"], GRACE))
    yvette = next(p for p in pic.people.values() if p["name"] == "Yvette Long")
    blocks = pb._person_blocks(pic, yvette, [], "Grace Baptist")
    assert len(blocks) == 2, "two roles to teach"
    typed = {n: pb.lesson(pic, yvette, n, business_id=GRACE, call=False)["text"] for n in range(1, 6)}
    said = {n: pb.lesson(pic, yvette, n, business_id=GRACE, call=True)["text"] for n in range(1, 6)}
    count = re.compile(r"\b(?:\d+|one|two|three|four|five)\s+(?:words|sentences)\b", re.I)
    for n in range(1, 6):
        assert not count.search(typed[n]) and not count.search(said[n]), n
        assert pb.CALL_SAY in said[n] and pb.CALL_SAY not in typed[n]
        assert f"step: {n + 1}" in said[n] if n < 5 else "last part" in said[n]       # the next part, still
        assert said[n].replace(pb.CALL_SAY, "").count("; ") <= typed[n].count("; "), n                       # never more to say
    # Part 1: the first role, and the other by name only.
    assert typed[1].count("\n- ") == 2 and said[1].count("\n- ") == 1
    assert "They also hold 1 other role." in said[1] and blocks[1]["title"] not in said[1]
    # Part 2 and 3: what can be said aloud of their week and where it's done.
    week = next(line for line in said[2].split("\n") if line.startswith("Their week: "))
    assert len(week[len("Their week: "):].split("; ")) <= pb.CALL_WEEK
    where = next(line for line in said[3].split("\n") if line.startswith("Where it's done: "))
    assert len(where.rstrip(".")[len("Where it's done: "):].split("; ")) <= pb.CALL_WHERE
    # The office's own list (my_work) is offered only to an office login: it refuses anyone else.
    assert "my_work" not in said[2] and "my_work" not in typed[2]                  # Yvette has no office seat
    sharon = next(p for p in pic.people.values() if p["name"] == "Sharon Wells")
    assert "my_work" in pb.lesson(pic, sharon, 2, business_id=GRACE, call=True)["text"]
    owner = next(p for p in pic.people.values() if p.get("seat") == "owner")
    assert "my_work" not in pb.lesson(pic, owner, 2, business_id=GRACE, call=True)["text"]
    # On a real turn the call is read from the turn's own mark.
    tok = chief_of_staff._TURN_IS_VOICE.set(True)
    try:
        assert pb.CALL_SAY in pb.lesson(pic, yvette, 1, business_id=GRACE)["text"]
    finally:
        chief_of_staff._TURN_IS_VOICE.reset(tok)
    assert pb.CALL_SAY not in pb.lesson(pic, yvette, 1, business_id=GRACE)["text"]
    # The church skill's steps carry no count either.
    import church_skills as cs
    steps = next(s for s in cs.skills() if s["name"] == "teach-me-my-role")
    assert not count.search(repr(steps)) and "face to face" in repr(steps)


def test_part_two_leads_with_their_own_serving_before_the_churchs_open_spots(chief):
    """Kevin's twelfth call (2026-12-04): part 2 listed the church's open spots and never said he'd been asked to
    usher that Sunday and hadn't answered, or that he was on Usher the Sunday after. Part 2 now opens with the
    asker's own serving (serving_spot {"me": true}), for anyone, even a role with no serving read of its own, and
    only then what the church needs filled; where the serving read is off or not theirs, it isn't offered."""
    import chief_of_staff
    import church_whos_who as ww
    pic = ww.picture(church(chief["db"], GRACE))

    def spot(*a, **k):
        return {}

    spot.open_here = lambda bid: True
    on = {**chief_of_staff.ACTION_HANDLERS, "serving_spot": spot}
    owner = next(p for p in pic.people.values() if p.get("seat") == "owner")
    yvette = next(p for p in pic.people.values() if p["name"] == "Yvette Long")
    for who in (owner, yvette):
        for call in (False, True):
            part = pb.lesson(pic, who, 2, business_id=GRACE, handlers=on, call=call)["text"]
            assert pb.OWN_SERVING in part, (who["name"], call)
            assert 'serving_spot {"me": true}' in part and "haven't said yet" in part
            assert part.index(pb.OWN_SERVING) < part.index("Their week: "), "theirs leads the part"
            if "on their plate" in part:
                assert part.index(pb.OWN_SERVING) < part.index("on their plate") and "After their own serving" in part
    # Whoever leads the Welcome Team still hears the church's open spots, after their own.
    lead = next(p for p in pic.people.values()
                if any("serving_spot" in b["verbs"] for b in pb._person_blocks(pic, p, [], "Grace Baptist")))
    part = pb.lesson(pic, lead, 2, business_id=GRACE, handlers=on, call=False)["text"]
    assert "After their own serving" in part and part.index(pb.OWN_SERVING) < part.index("serving_spot, ")
    # The serving page off at this church, or the read not this login's: no line for it, and the plate reads as before.
    spot_off = lambda *a, **k: {}  # noqa: E731
    spot_off.open_here = lambda bid: False
    for kw in ({"handlers": {**on, "serving_spot": spot_off}},
               {"handlers": on, "allowed": lambda verb: verb != "serving_spot"}):
        part = pb.lesson(pic, lead, 2, business_id=GRACE, call=False, **kw)["text"]
        assert pb.OWN_SERVING not in part and "After their own serving" not in part, kw


SWITCHES = ("CHIEF_SERVING_SPOTS", "CHURCH_ASSIGNMENTS", "CHURCH_SCHEDULE", "CHURCH_WEEK", "CHIEF_GROUP_LEADS")


def _said_at(db, bid):
    """Everything the playbooks, the lesson, the WHO'S WHO block and the guidebook's "what Chief can do here" say at
    this church, for every person on its who's who."""
    import chief_whos_who as cww
    import church_guidebook as gb
    import church_whos_who as ww
    biz = church(db, bid)
    pic = ww.picture(biz)
    out = [cww.turn_line(biz, biz["owner_id"])]
    for p in pic.people.values():
        out.append(pb.person_playbook(pic, p, business_id=bid, church="Grace Baptist", you=True)["text"])
        out += [pb.lesson(pic, p, n, business_id=bid, call=False)["text"] for n in range(1, 6)]
    out += [gb.chapter_text(ch, "chief", business_id=bid)["text"] for ch in gb.chapters().values()]
    return chr(10).join(out)


def test_no_ability_switched_off_at_a_church_is_promised_there(chief, monkeypatch):
    """The M-15 review's M2: since the push (#2250), at every church but the owner's, playbooks and "teach me my
    role" promised serving, job-description and volunteers'-week abilities that are off there, and part 2 sent Chief
    to serving_spot, which refuses. Each now carries its own switch (open_here), so a church where it's off never
    hears it offered; switched on, it is."""
    import re
    import chief_church_jobs
    import chief_church_schedule
    import chief_group_leads
    import chief_of_staff
    import chief_serving_spots
    closed = (set(chief_serving_spots.VERBS) | set(chief_church_jobs.HANDLERS) | set(chief_church_schedule.HANDLERS)
              | set(chief_group_leads.VERBS))
    verbs = set(chief_of_staff.ACTION_HANDLERS)

    def named(text):
        return {w for w in re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", text) if w in verbs}

    for s in SWITCHES:
        monkeypatch.delenv(s, raising=False)                 # every one at its default: the owner's church's
    said = named(_said_at(chief["db"], GRACE))
    assert not said & closed, sorted(said & closed)
    assert pb.OWN_SERVING not in _said_at(chief["db"], GRACE)
    for s in SWITCHES + ("GROUP_LEADS",):
        monkeypatch.setenv(s, "on")
    opened = named(_said_at(chief["db"], GRACE)) & closed
    assert {"offer_serving_spot", "serving_spot"} <= opened, sorted(opened)    # the same people, switched on
    assert pb.OWN_SERVING in _said_at(chief["db"], GRACE)


def test_each_switched_verb_carries_its_own_switch(monkeypatch):
    """Without a read, from each verb's own switch: on; owner, only the owner's church as already known (kept);
    off, or can't tell, no."""
    import chief_church_jobs
    import chief_church_schedule
    import chief_of_staff
    import chief_serving_spots
    import member_asks
    handlers = chief_of_staff.ACTION_HANDLERS
    cases = {"serving_spot": "CHIEF_SERVING_SPOTS", "offer_serving_spot": "CHIEF_SERVING_SPOTS",
             "job_of": "CHURCH_ASSIGNMENTS", "whose_job": "CHURCH_ASSIGNMENTS", "who_is_away": "CHURCH_SCHEDULE",
             "serving_week": "CHURCH_WEEK"}
    for verb in set(chief_serving_spots.VERBS) | set(chief_church_jobs.HANDLERS) | set(chief_church_schedule.HANDLERS):
        assert getattr(handlers[verb], "open_here", None), verb
    kept = {}
    monkeypatch.setattr(member_asks, "platform_church_kept", lambda bid: kept.get(bid))
    for verb, switch in cases.items():
        gate = handlers[verb].open_here
        monkeypatch.setenv(switch, "on")
        assert gate(GRACE) and not gate(""), verb
        monkeypatch.setenv(switch, "owner")
        assert not gate(GRACE), verb                         # not known to be the owner's: no read, no
        kept[LC] = True
        assert gate(LC), verb
        kept.clear()
        monkeypatch.setenv(switch, "off")
        assert not gate(LC), verb


def test_a_page_is_asked_about_and_opened_only_on_a_yes(chief):
    """Kevin's eleventh call (2026-12-02): part 3 opened Leaders & roles on its own. The part asks ("Want me to
    open it?") and never hands Chief a verb's name as a go; typed or said, and the skill says the same."""
    import church_whos_who as ww
    pic = ww.picture(church(chief["db"], GRACE))
    yvette = next(p for p in pic.people.values() if p["name"] == "Yvette Long")
    for call in (False, True):
        part = pb.lesson(pic, yvette, 3, business_id=GRACE, call=call)["text"]
        assert "Want me to open it?" in part and "only when they say yes, never on your own" in part, call
        assert "navigate" not in part.lower() and "Offer to open" not in part, call
    # Part 4 with nothing Chief can do: the same ask, never an open.
    bare = pb.lesson(pic, yvette, 4, business_id=GRACE, call=True, allowed=lambda v: False)["text"]
    assert "Nothing in this role" in bare and "Want me to open it?" in bare and "navigate" not in bare
    import church_skills as cs
    steps = repr(next(s for s in cs.skills() if s["name"] == "teach-me-my-role"))
    assert "Want me to open Leaders & roles?" in steps and "never on your own" in steps
    assert "offer to open the page; navigate" not in steps


def test_a_step_is_only_for_the_askers_own_role(chief):
    assert "TEACH ME MY ROLE" not in ask(person="Sharon Wells", step=2)["result"]
    assert "TEACH ME MY ROLE" not in ask(me=True, step=9)["result"]            # out of range: the whole playbook


def _lead_since(chief, cid, when):
    for m in chief["db"].t["group_members"]:
        if m["contact_id"] == cid and m["role"] == "leader":
            m["created_at"] = when


def test_offered_once_on_the_first_chat_after_a_role_is_given(chief, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import church_skills
    cid = _della_signs_in(chief)
    now = datetime.now(timezone.utc)
    _lead_since(chief, cid, (now - timedelta(days=2)).isoformat())
    cww._STARTS.clear()
    saved = {"rows": []}
    monkeypatch.setattr(church_skills, "_saved_turns", lambda b, u, n: saved["rows"])
    biz = church(chief["db"], GRACE)
    pic = ww.picture(biz)
    assert cww.teach_offer(biz, chief["who"]["uid"], pic)                       # never chatted since
    assert "NEW IN A ROLE" in cww.turn_line(biz, chief["who"]["uid"])
    saved["rows"] = [{"ended_at": (now - timedelta(days=3)).isoformat()}]
    assert cww.teach_offer(biz, chief["who"]["uid"], pic)                       # last chat was before the role
    saved["rows"] = [{"ended_at": (now - timedelta(hours=1)).isoformat()}]
    assert not cww.teach_offer(biz, chief["who"]["uid"], pic)                   # offered on that chat already
    assert "NEW IN A ROLE" not in cww.turn_line(biz, chief["who"]["uid"])
    saved["rows"] = None
    assert not cww.teach_offer(biz, chief["who"]["uid"], pic)                   # can't read the turns: no offer


def test_an_old_role_or_no_role_is_never_offered(chief, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import church_skills
    cid = _della_signs_in(chief)
    monkeypatch.setattr(church_skills, "_saved_turns", lambda b, u, n: [])
    biz = church(chief["db"], GRACE)
    _lead_since(chief, cid, (datetime.now(timezone.utc) - timedelta(days=60)).isoformat())
    cww._STARTS.clear()
    assert not cww.teach_offer(biz, chief["who"]["uid"], ww.picture(biz))
    chief["who"]["uid"] = "2a000000-0000-4000-8000-0000000000ff"              # a login with no person
    assert not cww.teach_offer(biz, chief["who"]["uid"], ww.picture(biz))
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "off")
    assert "NEW IN A ROLE" not in cww.turn_line(biz, church(chief["db"], GRACE)["owner_id"])


def test_the_skill_carries_the_steps_and_names_only_whos_who():
    import church_skills as cs
    s = next(s for s in cs.skills() if s["name"] == "teach-me-my-role")
    assert s["actions"] == ["whos_who"] and s["needs"] == ["role_playbooks"]
    assert [x["name"] for x in cs.matching("can you teach me my role?")][:1] == ["teach-me-my-role"]
    assert "step: 1" in s["body"] and "One part a turn" in s["body"]
