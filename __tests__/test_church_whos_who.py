"""One who's who for a church (church_whos_who.py, mission M-15), at the three test churches.

  1. it is assembled from what the church keeps: the office and its duties, everyone who leads (M-8's group
     leader rows), serving places and who is trained in each, the Sunday hub's parts; nothing stored
  2. one resolver for names and everyday words: "greeters", "the kids", "the screens" find their thing
  3. the four questions: a thing, a person, me, who do I go to; "nobody yet" is an answer, and a gap
  4. the walls: no email or phone ever; a Member login sees who leads what, and who handles a duty by name and
     role (D1), never another's other duties; who serves only on its own teams (D2)
  5. every answer fits one lookup result, at a church of 600
  6. it works at a church that isn't the platform owner's (Grace Baptist), with nothing switched for it
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import church_whos_who as ww  # noqa: E402
from church_three import GRACE, LOVE_CITY as LC, build, church  # noqa: E402

TEAM = "e0000000-0000-4000-8000-0000000000e1"
PLACE_G = "f0000000-0000-4000-8000-0000000000f1"
PLACE_U = "f0000000-0000-4000-8000-0000000000f2"


@pytest.fixture
def db(monkeypatch):
    db = build(monkeypatch)
    ww.forget()
    for g in db.t["groups"]:
        g.update(answers_to_contact_id=None, course_id=None, serve_option=None)
    for m in db.t["group_members"]:
        m.setdefault("co_leader", False)
    w = db.who[GRACE]
    db.t["groups"].append({"id": TEAM, "business_id": GRACE, "name": "Welcome Team", "active": True, "kind": "team",
                           "answers_to_contact_id": None, "course_id": None, "serve_option": None})
    db.t["group_members"].append({"group_id": TEAM, "business_id": GRACE, "contact_id": w["della"], "role": "leader",
                                  "co_leader": False})
    db.t["serve_teams"] = [{"group_id": TEAM, "business_id": GRACE, "owner": "volunteers"}]
    db.t["serve_positions"] = [
        {"id": PLACE_G, "business_id": GRACE, "group_id": TEAM, "name": "Greeter", "active": True, "sort": 0},
        {"id": PLACE_U, "business_id": GRACE, "group_id": TEAM, "name": "Usher", "active": True, "sort": 1}]
    db.t["serve_trained"] = [
        {"position_id": PLACE_G, "contact_id": w["leon"], "business_id": GRACE, "level": "trained"},
        {"position_id": PLACE_G, "contact_id": w["rita"], "business_id": GRACE, "level": "learning"}]
    db.t["academy_courses"] = db.t.get("academy_courses") or []
    db.t["academy_teachers"] = db.t.get("academy_teachers") or []
    db.t["worship_team"] = [{"business_id": GRACE, "name": "Dwight Fields", "email": "dwight@gracebaptist.org",
                             "roles": ["booth"], "status": "active"}]
    db.t["space_leaders"] = db.t.get("space_leaders") or []
    return db


def _pic(db, biz=GRACE):
    return ww.picture(church(db, biz))


def _office(pic):
    return {"key": "", "seat": "manager", "office": True}


def _member(pic, key=""):
    return {"key": key, "seat": "member", "office": False}


def test_it_is_assembled_from_the_office_the_leaders_and_the_teams(db):
    pic = _pic(db)
    names = {p["name"] for p in pic.people.values()}
    assert {"Sharon Wells", "Thelma Ross", "Yvette Long", "Della Hart", "Leon Jordan"} <= names
    youth = pic.find_thing("group", "Youth")
    assert [h["name"] for h in youth["holders"]] == ["Yvette Long"]
    greeter = pic.find_thing("place", "Greeter")
    assert greeter["of"] == "a place on Welcome Team"
    assert {(h["name"], h["how"]) for h in greeter["holders"]} == {
        ("Della Hart", "leads Welcome Team"), ("Leon Jordan", "serves in it"), ("Rita Jordan", "learning it")}
    sharon = next(p for p in pic.people.values() if p["name"] == "Sharon Wells")
    assert sharon["seat"] == "manager" and "The weekly text and email" in sharon["duties"]
    # Kept two minutes: the second ask reads nothing.
    assert ww.picture(church(db, GRACE)) is pic


@pytest.mark.parametrize("said, kind, name", [
    ("who leads the greeters?", "place", "Greeter"),
    ("Greeters", "place", "Greeter"),
    ("who's over the ushers", "place", "Usher"),
    ("who leads youth", "group", "Youth"),
    ("the teenagers", "group", "Youth"),
    ("who runs the screens on Sunday?", "sunday", "Media and tech"),
    ("who does the weekly text", "duty", "The weekly text and email"),
])
def test_one_resolver_reads_everyday_words(db, said, kind, name):
    hits = ww.find_things(_pic(db), said)
    assert hits and (hits[0]["kind"], hits[0]["name"]) == (kind, name), [(t["kind"], t["name"]) for t in hits]


def test_a_thing_says_who_how_and_who_they_answer_to(db):
    pic = _pic(db)
    out = ww.answer(pic, _office(pic), thing="who leads youth?")
    assert "Youth (ministry): Yvette Long (leader)." in out["text"] and out["found"] >= 1
    assert "Yvette Long answers to Daniel Moore" in out["text"]          # the leaders map's overseer


def test_nobody_yet_is_an_answer_and_a_gap(db):
    pic = _pic(db)
    out = ww.answer(pic, _office(pic), thing="who handles parking?")
    assert out["found"] == 0 and "Nothing in the church's records says who handles “who handles parking?”" in out["text"]
    assert out["gaps"] == ["nothing recorded for who handles parking?"]


def test_a_person_their_roles_duties_and_who_they_answer_to(db):
    pic = _pic(db)
    out = ww.answer(pic, _office(pic), person="Yvette")
    assert out["found"] == 1
    assert "Yvette Long" in out["text"] and "leads (ministry): Youth" in out["text"]
    assert "leads the Youth department" in out["text"] and "Answers to: Daniel Moore (oversees the Youth department)" in out["text"]
    assert "helps the Youth department as its office help" in ww.answer(pic, _office(pic), person="Sharon")["text"]
    assert "Youth (department): Daniel Moore, Yvette Long" in ww.directory(pic)
    leon = ww.answer(pic, _office(pic), person="Leon Jordan")["text"]
    assert "serves in it: Greeter on Welcome Team" in leon


def test_me_is_the_one_asking(db):
    pic = _pic(db)
    sharon = next(p for p in pic.people.values() if p["name"] == "Sharon Wells")
    me = ww.asker(pic, user_id=sharon["user_id"], seat="manager")
    out = ww.answer(pic, me, mine=True)
    assert out["text"].startswith("You: Sharon Wells") and "Office duties: " in out["text"]
    owner = ww.asker(pic, user_id=None, seat=None)
    assert ww.answer(pic, owner, mine=True)["text"].startswith("You: Samuel Gray")
    nobody = ww.answer(pic, {"key": "", "seat": "member", "office": False}, mine=True)
    assert nobody["found"] == 0 and "isn't tied to a person" in nobody["text"]


def test_the_one_asking_is_you_wherever_an_answer_names_them(db):
    """Kevin's tenth test call (2026-12-02): "Pastor KMJ is the only one on the Greeter team", about himself."""
    import church_playbooks as pb
    pic = _pic(db)
    key = lambda name: next(p["key"] for p in pic.people.values() if p["name"] == name)
    della = _member(pic, key("Della Hart"))
    greeters = ww.answer(pic, della, thing="who leads the greeters?")["text"]
    assert "you (the person asking) (leads Welcome Team)" in greeters and "Della Hart" not in greeters
    assert "Leon Jordan (serves in it)" in greeters                      # everyone else by name
    assert ww.answer(pic, della, person="Della Hart")["text"].startswith("You (the person asking): Della Hart")
    assert "Welcome Team: you (the person asking)" in ww.directory(pic, me=key("Della Hart"))
    assert "Welcome Team: Della Hart" in ww.directory(pic)               # the block without a login: by name
    daniel = {"key": key("Daniel Moore"), "seat": "manager", "office": True}
    youth = ww.answer(pic, daniel, thing="who leads youth?")["text"]
    assert "Yvette Long answers to you" in youth and "answers to Daniel Moore" not in youth
    assert "Answers to: you (oversees the Youth department)" in ww.answer(pic, daniel, person="Yvette")["text"]
    yvette = _member(pic, key("Yvette Long"))
    assert "you answer to Daniel Moore" in ww.answer(pic, yvette, thing="who leads youth?")["text"]
    book = pb.playbook(pic, pic.find_thing("place", "Greeter"), business_id=GRACE, me_key=key("Della Hart"))
    assert "Held by you (the person asking)" in book and "Della Hart" not in book
    assert "Held by Della Hart" in pb.playbook(pic, pic.find_thing("place", "Greeter"), business_id=GRACE)
    other = pb.person_playbook(pic, pic.people[key("Yvette Long")], business_id=GRACE, me_key=key("Daniel Moore"))
    assert "Who they answer to: you" in other["text"]


def test_go_to_reads_the_work_too(db):
    pic = _pic(db)
    out = ww.answer(pic, _office(pic), topic="who do I go to about the bulletin and announcements?")
    assert "Sharon Wells" in out["text"] and out["found"] >= 1


def test_the_walls_no_contact_details_and_members_see_the_directory(db):
    pic = _pic(db)
    for p in pic.people.values():
        assert not set(p) & {"email", "phone", "address"}
    sharon_as_member = ww.answer(pic, _member(pic), person="Sharon Wells")["text"]
    assert "Office duties" not in sharon_as_member and ww.MEMBER_TAIL in sharon_as_member
    assert "Office duties" in ww.answer(pic, _office(pic), person="Sharon Wells")["text"]
    for ask in ({"thing": "greeters"}, {"person": "Sharon"}, {"topic": "money"}):
        text = ww.answer(pic, _member(pic), **ask)["text"]
        assert "@" not in text and "$" not in text


KIDS = "e0000000-0000-4000-8000-0000000000e3"
PLACE_N = "f0000000-0000-4000-8000-0000000000f3"


def _kids_team(db):
    """A Kids team with one place, Nursery helper, where Doris King serves."""
    w = db.who[GRACE]
    db.t["groups"].append({"id": KIDS, "business_id": GRACE, "name": "Kids Team", "active": True, "kind": "team",
                           "answers_to_contact_id": None, "course_id": None, "serve_option": None})
    db.t["serve_teams"].append({"group_id": KIDS, "business_id": GRACE, "owner": "volunteers"})
    db.t["serve_positions"].append({"id": PLACE_N, "business_id": GRACE, "group_id": KIDS, "name": "Nursery helper",
                                    "active": True, "sort": 0})
    db.t["serve_trained"].append({"position_id": PLACE_N, "contact_id": w["doris"], "business_id": GRACE,
                                  "level": "trained"})
    ww.forget()


def test_a_member_hears_who_handles_a_duty_by_name_and_role_and_nothing_else_of_theirs(db):
    """Kevin's D1 (2026-12-04): a Member or Viewer may hear WHO handles an office duty ("who do I go to about the
    bulletin?"), name and role only, like a directory, never that person's tasks or other duties. The review's M1:
    the answer named her and then said another person's duties "stay with the office"."""
    pic = _pic(db)
    out = ww.answer(pic, _member(pic), topic="who do I go to about the bulletin and announcements?")["text"]
    assert "Sharon Wells, Office & Leadership (does it)" in out                    # name and role
    assert ww.MEMBER_TAIL in out and "stay with the office" not in out           # says what it does
    sharon = ww.answer(pic, _member(pic), person="Sharon Wells")["text"]
    assert "Office duties" not in sharon and "The weekly text and email" not in sharon   # never her other duties
    office = ww.answer(pic, _office(pic), person="Sharon Wells")["text"]
    assert "Office duties" in office and "The weekly text and email" in office    # the office sees them
    assert ww.MEMBER_TAIL not in office


def test_a_member_sees_who_serves_only_on_its_own_teams_and_the_office_sees_every_team(db):
    """Kevin's D2 (2026-12-04): a Member-seat person sees serving lists only for their own teams, the kids team's
    volunteers above all; staff and Admins still see all."""
    _kids_team(db)
    pic = _pic(db)
    key = lambda name: next(p["key"] for p in pic.people.values() if p["name"] == name)  # noqa: E731
    leon = _member(pic, key("Leon Jordan"))                                       # a Greeter on Welcome Team
    assert ww.own_teams(pic, leon) == {"Welcome Team"}
    # The kids team, asked by a member of another team: never who serves there.
    kids = ww.answer(pic, leon, thing="nursery helper")["text"]
    assert "Doris King" not in kids and ww.TEAM_ONLY in kids and "nobody is recorded" not in kids
    doris = ww.answer(pic, leon, person="Doris King")["text"]
    assert "Doris King" in doris and "Kids Team" not in doris and "Nursery helper" not in doris
    assert "isn't yours is shared with that team and the office" in doris        # said, never "nothing recorded"
    # Their own team: everyone on it, by name, themselves as "you".
    greeters = ww.answer(pic, leon, thing="greeters")["text"]
    assert "Rita Jordan (learning it)" in greeters and "you (the person asking) (serves in it)" in greeters
    assert "Leon Jordan" not in ww.answer(pic, leon, thing="greeters")["text"]
    # Its team's leader on a Member seat sees the team too.
    della = _member(pic, key("Della Hart"))
    assert "Leon Jordan (serves in it)" in ww.answer(pic, della, thing="greeters")["text"]
    assert "Doris King" not in ww.answer(pic, della, thing="nursery helper")["text"]
    # A Member on no team: no team's volunteers, and the leader is still named (who leads what).
    nobody = _member(pic)
    greet = ww.answer(pic, nobody, thing="greeters")["text"]
    assert "Leon Jordan" not in greet and "Rita Jordan" not in greet and "Della Hart (leads Welcome Team)" in greet
    # The office (an Admin, a Manager) sees every team.
    admin = {"key": key("Thelma Ross"), "seat": "admin", "office": True}
    assert "Doris King (serves in it)" in ww.answer(pic, admin, thing="nursery helper")["text"]
    assert "Nursery helper on Kids Team" in ww.answer(pic, admin, person="Doris King")["text"]
    assert "Leon Jordan (serves in it)" in ww.answer(pic, _office(pic), thing="greeters")["text"]
    # Anyone sees their own serving in full.
    mine = ww.answer(pic, _member(pic, key("Doris King")), mine=True)["text"]
    assert "Nursery helper on Kids Team" in mine


def test_another_persons_playbook_keeps_their_other_teams_out_for_a_member(chief, monkeypatch):
    """The same wall through Chief's lookup: a Member asking for Doris's playbook hears her deacon role, never where
    she serves on the kids team; the owner hears it."""
    monkeypatch.setenv("CHIEF_ROLE_PLAYBOOKS", "on")
    db = chief["db"]
    _kids_team(db)
    owner_view = ask(person="Doris King", playbook=True)["result"]
    assert "Nursery helper" in owner_view
    w = db.who[GRACE]
    uid = "2a000000-0000-4000-8000-0000000000e4"
    db.t["business_users"].append({"business_id": GRACE, "user_id": uid, "role": "member", "status": "active",
                                   "contact_id": w["della"], "invited_email": "della@gracebaptist.org",
                                   "name": "Della Hart", "areas": [], "lane": None})
    chief["who"]["uid"] = uid
    ww.forget()
    member_view = ask(person="Doris King", playbook=True)["result"]
    assert "Doris King" in member_view and "Nursery helper" not in member_view and "Kids Team" not in member_view


def test_every_answer_fits_one_lookup_at_a_church_of_600(db):
    pic = _pic(db)
    team = pic.find_thing("place", "Greeter")
    for n in range(600):
        p = pic.person(contact_id=f"x{n}", name=f"Person {n:03d} Serving")
        ww._hold(team, ww._who_ref(p), "serves in it")
        pic.role(p, "serving", "Greeter on Welcome Team", how="serves in it")
        pic.things.append(ww._thing("group", f"Group {n:03d}", of="small group"))
    for ask in ({"thing": "greeters"}, {"person": "Serving"}, {"topic": "group"}):
        out = ww.answer(pic, _office(pic), **ask)
        assert len(out["text"]) <= ww.RESULT_MAX, ask
    assert "and 593 more" in ww.answer(pic, _office(pic), thing="greeters")["text"]
    assert len(ww.directory(pic)) <= 1800 + 60


def test_love_city_too_and_one_record_per_lead(db):
    pic = _pic(db, LC)
    youth = pic.find_thing("group", "Youth")
    assert [h["name"] for h in youth["holders"]] == ["Yolanda Reed"]
    assert pic.find_thing("place", "Greeter") is None          # Grace's teams are Grace's


def test_a_failed_read_is_a_lookup_error_never_a_short_picture(db, monkeypatch):
    import sb_clients
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, *a, **k: None if path.startswith("/group_members") else real(path, *a, **k))
    with pytest.raises(LookupError):
        ww.picture(church(db, GRACE))



# ─── Chief's verb (chief_whos_who) ────────────────────────────────────

import asyncio  # noqa: E402

import chief_church_assignments as cca  # noqa: E402
import chief_whos_who as cww  # noqa: E402


@pytest.fixture
def chief(db, monkeypatch):
    """Grace Baptist, Chief's switch on, its owner at the keyboard."""
    monkeypatch.setenv("CHIEF_WHOS_WHO", "on")
    who = {"uid": church(db, GRACE)["owner_id"]}
    monkeypatch.setattr(cca, "_turn_user", lambda: who["uid"])
    return {"db": db, "who": who}


def ask(biz=GRACE, **action):
    return asyncio.run(cww.HANDLERS["whos_who"](None, {"id": biz}, action))


def test_the_verb_answers_each_question_for_the_one_signed_in(chief):
    out = ask(thing="who leads the greeters?")
    assert not out.get("failed") and "Della Hart (leads Welcome Team)" in out["result"]
    assert out["nav"] == cww.NAV_LEADERS and out["label"].startswith("Who does what")
    assert ask(me=True)["result"].startswith("You: Samuel Gray")
    assert "Yvette Long" in ask(person="Yvette")["result"]
    assert "Sharon Wells" in ask(topic="the bulletin and announcements")["result"]
    assert ask()["failed"]                                         # nothing asked: say what to look up


def test_a_member_seat_gets_the_directory_and_its_own_in_full(chief):
    db = chief["db"]
    w = db.who[GRACE]
    seat = {"business_id": GRACE, "user_id": "2a000000-0000-4000-8000-0000000000d1", "role": "member",
            "status": "active", "contact_id": w["della"], "invited_email": "della@gracebaptist.org",
            "name": "Della Hart", "areas": [], "lane": None}
    db.t["business_users"].append(seat)
    import church_over
    monkeypatch_role = church_over.Church.role
    chief["who"]["uid"] = seat["user_id"]
    sharon = ask(person="Sharon Wells")["result"]
    assert "Office duties" not in sharon and ww.MEMBER_TAIL in sharon
    assert church_over.Church.role is monkeypatch_role


def test_the_switch_owner_mode_is_the_platform_owners_churches(chief, monkeypatch):
    monkeypatch.setenv("CHIEF_WHOS_WHO", "off")
    assert cww.NOT_ON.rstrip(".") in ask(thing="youth")["result"]
    monkeypatch.setenv("CHIEF_WHOS_WHO", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == LC)
    assert cww.NOT_ON.rstrip(".") in ask(thing="youth")["result"]          # Grace isn't the owner's
    monkeypatch.delenv("CHIEF_WHOS_WHO")
    assert cww.mode() == "on"                     # every church since 2026-12-02; owner is Love City, the rollback
    assert cww.HANDLERS["whos_who"].open_here is cww.open_here


def test_nobody_signed_in_or_unattended_is_refused(chief):
    chief["who"]["uid"] = ""
    assert ask(thing="youth")["failed"]
    chief["who"]["uid"] = church(chief["db"], GRACE)["owner_id"]
    assert ask(thing="youth", _unattended=True)["failed"]


def test_the_turn_block_carries_the_directory_only_where_it_is_open(chief, monkeypatch):
    biz = church(chief["db"], GRACE)
    line = cww.turn_line(biz, chief["who"]["uid"])
    assert line.startswith("WHO'S WHO (on here).") and "Youth: Yvette Long" in line and len(line) < 1600
    monkeypatch.setenv("CHIEF_WHOS_WHO", "off")
    assert cww.turn_line(biz, chief["who"]["uid"]) == ""
    assert cww.turn_line({"id": "x", "type": "coach"}, "u") == ""


def test_wired_classified_placed_and_offered(chief):
    import action_registry as ar
    import chief_areas
    import chief_lean_brief
    import chief_of_staff
    import chief_tool_loop
    assert chief_of_staff.ACTION_HANDLERS["whos_who"] is cww.HANDLERS["whos_who"]
    assert ar.effect("whos_who") == "read" and ar.classification("whos_who").get("chief_only")
    assert chief_areas.VERBS["whos_who"] == (chief_areas.ALL,)
    assert "whos_who" in chief_lean_brief.CHURCH_VERBS
    assert "whos_who" in {t["name"] for t in chief_tool_loop.read_tool_definitions()}


def test_the_block_names_job_descriptions_verbs_only_where_they_answer(chief, monkeypatch):
    # Pushed to every church 2026-12-02 while job descriptions (CHURCH_ASSIGNMENTS) stay the owner's: a church
    # without them isn't sent to job_of or whose_job, which would refuse.
    biz = church(chief["db"], GRACE)
    monkeypatch.setenv("CHURCH_ASSIGNMENTS", "on")
    line = cww.turn_line(biz, chief["who"]["uid"])
    assert "job_of and whose_job" in line and "{drill}" not in line
    monkeypatch.setenv("CHURCH_ASSIGNMENTS", "off")
    line = cww.turn_line(biz, chief["who"]["uid"])
    assert line.startswith("WHO'S WHO (on here).") and "job_of" not in line and "whose_job" not in line
    # everyone_who_leads is Chief's group leads' (CHIEF_GROUP_LEADS), the owner's church's by default (M-15 M2).
    assert "Don't chain list_map for those; use it to drill in" in line and "everyone_who_leads" not in line
    monkeypatch.setenv("CHIEF_GROUP_LEADS", "on")
    monkeypatch.setenv("GROUP_LEADS", "on")
    line = cww.turn_line(biz, chief["who"]["uid"])
    assert "Don't chain list_map and everyone_who_leads for those; use them" in line
