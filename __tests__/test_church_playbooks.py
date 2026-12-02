"""Role playbooks (church_playbooks.py, mission M-15 step 2), through whos_who {..., playbook: true}.

  1. one shape for every role: in short, yours, your week, where it's done (and what Chief can do), who you
     answer to and who to go to, what isn't yours
  2. put together from what the church keeps: a duty's catalog line, a role's own definition and its job, a
     group's kind, a Sunday role, a serving place; who answers to whom from the who's who
  3. a playbook only promises a Chief verb that exists, and only where its switch is on at this church
  4. "teach me my role" is the asker's playbook, every part of their role; a Member sees no one else's duties
  5. its own switch (CHIEF_ROLE_PLAYBOOKS, default owner), and it needs the who's who on too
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


def test_a_place_on_a_team_is_one_shape_with_who_leads_it(chief):
    out = ask(thing="what does a greeter do?")
    text = out["result"]
    assert not out.get("failed") and out["label"].startswith("Playbook")
    assert text.startswith("PLAYBOOK: serving as “Greeter” on Welcome Team")
    for part in PARTS + ("6 Not yours:",):
        assert part in text
    assert "Held by Della Hart" in text and "Leon Jordan" not in text      # who serves isn't who it's held by
    assert "Who serves when" in text and "(serving_spot)" in text


def test_a_group_and_a_duty_say_their_own_work(chief):
    youth = ask(thing="the youth group")["result"]
    assert "leading “Youth” (ministry)" in youth and "Held by Yvette Long" in youth
    assert "Yvette Long answers to" in youth
    duty = ask(thing="the weekly text and email")["result"]
    assert "the office duty “The weekly text and email”" in duty and "3 Your week: Wed" in duty
    assert "Held by Sharon Wells" in duty and "Money (giving" in duty


def test_teach_me_my_role_is_every_part_of_mine(chief):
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
    assert "(offer_serving_spot)" in text
    # A Member asking about the office: Sharon's roles, never her duties.
    sharon = ask(person="Sharon Wells")["result"]
    assert "The weekly text and email" not in sharon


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
    monkeypatch.delenv("CHIEF_ROLE_PLAYBOOKS")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == LC)
    assert cww.playbooks_mode() == "owner" and not cww.playbooks_open(GRACE) and cww.playbooks_open(LC)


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

