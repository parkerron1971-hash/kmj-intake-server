# __tests__/test_chief_serving_spots.py
#
# Chief fills an open serving spot through the serving page's own routes (chief_serving_spots.py).
# Pins:
#   * the read shows who holds each spot and who on the team could take it, best first, and who can't and why
#   * an ask, an offer, a take-back and a fill are the page's own writes, as the signed-in login: the page's
#     checks refuse (away, on another spot then, not on the team, every spot taken) and nothing is written
#   * every receipt says asked and waiting, never filled; a yes is never taken back
#   * who may schedule which team is the page's (the owner every team; a Manager by the duty that schedules
#     a team's door), never Chief's
#   * nobody signed in, an unattended run, the switch off, Love City-only owner mode at another church, and a
#     church that isn't one are all refused before any read of the schedule; a tainted turn's write is held
#   * the registry keeps every verb Chief's alone and class C; plans never carry them

import asyncio
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from test_sunday_planning import (ANA, BIZ, JO, KENDRA, LEE, MARCUS, PRODUCTION, WELCOME, api, make_team, place,  # noqa: F401
                                  services, sundays, train, away)

import action_registry
import chief_church_assignments as cca
import chief_missions
import chief_serving_spots as css
import church_duties
import sunday_planning as sp
import worship_team as wt

SUN = "2026-10-25"


@pytest.fixture
def church(api, monkeypatch):
    """Love City as a church with owners on its teams: Production (Sound: Kendra, Jo; Slides: Marcus, Ana) is
    ChurchSavvy's by its name, Welcome (Doors: Ana, Lee) the Volunteers'. Three Sundays at 10:30."""
    db, as_ = api
    db.t["businesses"][0]["type"] = "church"
    sundays(as_, 3)
    prod = make_team(as_)
    sound, slides = place(prod, "Sound"), place(prod, "Slides")
    doors = place(make_team(as_, gid=WELCOME, places=("Doors",)), "Doors")
    train(as_, sound, [(KENDRA, "trained"), (JO, "trained")])
    train(as_, slides, [(MARCUS, "trained"), (ANA, "trained")])
    train(as_, doors, [(ANA, "trained"), (LEE, "trained")])
    standing = {"u-owner": {"role": "owner", "duties": frozenset()},
                "u-mgr": {"role": "manager", "duties": frozenset({"serve_schedule"})},
                "u-care": {"role": "manager", "duties": frozenset()}}
    monkeypatch.setattr(church_duties, "standing", lambda biz, uid: standing.get(uid, {"role": None}))
    seats = {("u-owner", BIZ): "owner", ("u-mgr", BIZ): "manager", ("u-care", BIZ): "manager"}
    monkeypatch.setattr(wt, "role_of", lambda biz, uid: seats.get((uid, biz)))
    monkeypatch.setattr(wt, "_manager_parts", lambda biz, user: set())
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "on")
    # The page's rule for which person a login is, the same rule Chief reads (chief_text_me.own_record).
    import chief_text_me
    monkeypatch.setattr(sp, "own_person", lambda biz, user: chief_text_me.own_record({"id": biz}, user.id)[0])
    who = {"uid": "u-owner"}
    monkeypatch.setattr(cca, "_turn_user", lambda: who["uid"])
    import chief_of_staff
    taint = {"n": 0}
    monkeypatch.setattr(chief_of_staff, "untrusted_taint", lambda: taint["n"])
    return {"db": db, "who": who, "taint": taint, "sound": sound, "slides": slides, "doors": doors,
            "svc": [s["id"] for s in services(db)]}


def run(verb, **action):
    return asyncio.run(css.HANDLERS[verb](None, {"id": BIZ}, action))


def rows(c):
    return c["db"].t["serve_assignments"]


# ─── The read ─────────────────────────────────────────────────────────

def test_the_read_shows_the_spot_and_who_could_take_it(church):
    away(church["db"], JO, SUN, SUN)
    out = run("serving_spot", day=SUN, place="sound")
    assert not out.get("failed"), out
    text = out["result"]
    assert text.startswith("Sound (Production), Sunday, Oct 25 at 10:30am") and "spot 1: open" in text
    assert "Could take it, best first: Kendra Lane (trained, 0 Sundays this month)" in text
    assert "Can't: Jo Park (away that day)" in text
    assert rows(church) == [], "a read writes nothing"


def test_the_read_with_no_place_is_the_days_open_spots(church):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    text = run("serving_spot", day=SUN)["result"]
    assert text.startswith("Open serving spots, Sunday, Oct 25 at 10:30am (Sunday service): 2.")
    assert "Slides (Production): 1 of 1 open" in text and "Doors (Welcome): 1 of 1 open" in text
    assert "Sound" not in text, "an asked spot isn't open"


def test_the_coming_sunday_when_no_day_is_said(church):
    assert "Sunday, Oct 25" in run("serving_spot", place="Doors")["result"]


def test_a_day_with_nothing_on_says_what_is_next(church):
    out = run("serving_spot", day="2026-10-27", place="Sound")
    assert out["failed"] and "Nothing is on Who serves when on 2026-10-27" in out["result"]
    assert "Sunday, Nov 1" in out["result"]


def test_a_day_with_two_services_needs_the_time(church):
    db = church["db"]
    first = next(s for s in db.t["worship_services"] if s["starts_at"].startswith(SUN))
    db.t["worship_services"].append({**first, "id": "55555555-5555-4555-8555-555555555555",
                                     "starts_at": first["starts_at"].replace("15:30", "17:00"), "title": "Second"})
    out = run("serving_spot", day=SUN, place="Sound")
    assert out["failed"] and "say which time" in out["result"]
    assert "Sunday, Oct 25 at 12:00pm" in run("serving_spot", day=SUN, time="12pm", place="Sound")["result"]


def test_an_unknown_place_names_the_real_ones(church):
    out = run("serving_spot", day=SUN, place="parking")
    assert out["failed"] and "Sound (Production)" in out["result"] and "Doors (Welcome)" in out["result"]


# ─── The writes ───────────────────────────────────────────────────────

def test_an_ask_is_the_pages_ask_and_says_asked_not_filled(church):
    out = run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    assert not out.get("failed"), out
    [r] = rows(church)
    assert (r["contact_id"], r["status"], r["position_id"], r["service_id"]) == (KENDRA, "asked", church["sound"],
                                                                               church["svc"][0])
    assert r["asked_by"] == "Pastor Kevin" and r["notified_at"] is None, "the page's asker; the sweep sends it"
    assert "Asked Kendra Lane to serve Sound (Production), Sunday, Oct 25" in out["result"]
    assert "asked, not filled" in out["result"] and "haven't said yes" in out["result"]
    assert "filled" not in out["label"].lower()


@pytest.mark.parametrize("person,why", [
    ("Jo", "away that Sunday"),
    ("Lee", "isn't on Production"),
])
def test_the_pages_checks_refuse_and_nothing_is_written(church, person, why):
    away(church["db"], JO, SUN, SUN)
    out = run("ask_to_serve", day=SUN, place="Sound", person=person)
    assert out["failed"] and why in out["result"], out
    assert out["result"].endswith("Nothing changed."), out
    assert rows(church) == []


def test_someone_already_on_another_spot_then_is_refused(church):
    run("ask_to_serve", day=SUN, place="Slides", person="Ana")
    out = run("ask_to_serve", day=SUN, place="Doors", person="Ana")
    assert out["failed"] and "already on Slides" in out["result"]
    assert len(rows(church)) == 1


def test_every_spot_taken_says_who_holds_it(church):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    out = run("ask_to_serve", day=SUN, place="Sound", person="Jo")
    assert out["failed"] and "Every Sound spot then is taken (spot 1: Kendra Lane, asked, not sent yet)" in out["result"]
    assert [r["contact_id"] for r in rows(church)] == [KENDRA]
    again = run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    assert again["failed"] and "already on Sound" in again["result"]


def test_an_offer_goes_to_the_whole_team(church):
    out = run("offer_serving_spot", day=SUN, place="Doors")
    [r] = rows(church)
    assert r["status"] == "offered" and r["contact_id"] is None
    assert "first yes takes it" in out["result"] and "still open" in out["result"]


def test_take_back_an_ask_never_a_yes(church):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    out = run("take_back_serving_ask", day=SUN, place="Sound", person="Kendra")
    assert not out.get("failed") and "Took back the ask to Kendra Lane" in out["result"]
    assert rows(church) == []
    run("ask_to_serve", day=SUN, place="Sound", person="Jo")
    rows(church)[0]["status"] = "yes"
    out = run("take_back_serving_ask", day=SUN, place="Sound", person="Jo")
    assert out["failed"] and "already said yes" in out["result"] and "Nothing changed." in out["result"]
    assert len(rows(church)) == 1


def test_a_sent_ask_taken_back_says_they_may_have_seen_it(church):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    rows(church)[0]["notified_at"] = "2026-10-21T15:15:00+00:00"
    assert "may have seen it" in run("take_back_serving_ask", day=SUN, place="Sound")["result"]


def test_fill_and_take_the_fill_back(church):
    out = run("fill_serving_spots", weeks=3)
    assert not out.get("failed"), out
    n = len(rows(church))
    assert n > 0 and f"Asked people for {n} open spot" in out["result"] and "can still be taken back" in out["result"]
    assert all(r["asked_by"] == sp.FILLED_BY for r in rows(church))
    rows(church)[0]["notified_at"] = "2026-10-21T15:15:00+00:00"       # one went out already: it stays
    back = run("take_back_serving_ask", fill=True)
    assert f"Took back {n - 1} asks" in back["result"]
    assert len(rows(church)) == 1


def test_fill_one_team_by_name(church):
    run("fill_serving_spots", weeks=2, team="welcome")
    assert {r["position_id"] for r in rows(church)} == {church["doors"]}
    out = run("fill_serving_spots", team="choir")
    assert out["failed"] and "isn't one of the Sunday teams" in out["result"]


# ─── Who may schedule: the page's, never Chief's ──────────────────────

def test_a_manager_schedules_only_the_teams_their_duty_opens(church):
    church["who"]["uid"] = "u-mgr"          # serve_schedule: the Volunteers' teams
    assert not run("ask_to_serve", day=SUN, place="Doors", person="Lee").get("failed")
    out = run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    assert out["failed"] and "Nothing changed." in out["result"]
    assert [r["position_id"] for r in rows(church)] == [church["doors"]]
    assert run("serving_spot", day=SUN, place="Sound")["failed"], "no suggestion where it couldn't ask"
    text = run("serving_spot", day=SUN)["result"]
    assert "Doors" not in text and "Sound" not in text, "only the teams this login schedules (Doors is asked)"


def test_a_login_that_schedules_nothing_hears_the_pages_refusal(church):
    church["who"]["uid"] = "u-care"
    for verb, action in (("serving_spot", {"place": "Doors"}), ("ask_to_serve", {"place": "Doors", "person": "Lee"}),
                         ("fill_serving_spots", {})):
        out = run(verb, day=SUN, **action) if verb != "fill_serving_spots" else run(verb)
        assert out["failed"], (verb, out)
        assert "Lee" not in out["result"] and "Doors (Welcome)" not in out["result"], "nothing about the team said"
    assert rows(church) == []


# ─── The gates before any read ────────────────────────────────────────

def test_nobody_signed_in_or_unattended_is_refused(church):
    church["who"]["uid"] = ""
    assert "signed in" in run("ask_to_serve", day=SUN, place="Sound", person="Kendra")["result"]
    church["who"]["uid"] = "u-owner"
    out = run("ask_to_serve", day=SUN, place="Sound", person="Kendra", _unattended=True)
    assert out["failed"] and "only when someone at the church asks" in out["result"]
    assert rows(church) == []


def test_the_switch_and_love_city_first(church, monkeypatch):
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "off")
    assert run("serving_spot", day=SUN, place="Sound")["result"] == f"Failed: {css.NOT_ON}"
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    assert run("ask_to_serve", day=SUN, place="Sound", person="Kendra")["result"] == f"Failed: {css.NOT_ON}"
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: True)
    assert not run("ask_to_serve", day=SUN, place="Sound", person="Kendra").get("failed")
    monkeypatch.delenv("CHIEF_SERVING_SPOTS")
    assert css.mode() == "owner", "Love City first by default"


def test_the_pages_own_switch(church, monkeypatch):
    monkeypatch.setenv("SUNDAY_PLANNING", "off")
    assert run("serving_spot", day=SUN, place="Sound")["result"] == f"Failed: {css.PAGE_OFF}"


def test_only_churches(church):
    church["db"].t["businesses"][0]["type"] = "coaching"
    assert "for churches" in run("serving_spot", day=SUN, place="Sound")["result"]


def test_a_tainted_turn_holds_the_write_but_not_the_read(church):
    church["taint"]["n"] = 1
    out = run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    assert out["failed"] and out["needs_confirmation"] and "HELD" in out["result"]
    assert rows(church) == []
    assert not run("serving_spot", day=SUN, place="Sound").get("failed")


# ─── The turn's block ─────────────────────────────────────────────────

def test_the_block_shows_only_where_it_is_open(church, monkeypatch):
    import church_over as co
    monkeypatch.setattr(co.Church, "role", lambda self, uid: {"u-owner": "owner", "u-vol": None}.get(uid))
    biz = {"id": BIZ, "type": "church", "settings": {}}
    assert css.turn_line(biz, "u-owner") == css.BLOCK
    assert "never that the spot is filled" in css.BLOCK
    assert css.turn_line(biz, "u-vol") == "", "no office seat"
    assert css.turn_line({**biz, "type": "coaching"}, "u-owner") == ""
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "off")
    assert css.turn_line(biz, "u-owner") == ""


# ─── The registry, plans and the toolbox ──────────────────────────────

def test_every_verb_is_chiefs_alone_and_asking_is_class_c():
    for v in css.VERBS:
        entry = action_registry.classification(v)
        assert entry and entry.get("chief_only") is True, v
        assert not action_registry.may_expose_to_agent(v), v
    assert action_registry.classification("serving_spot")["effect"] == "read"
    for v in css.WRITES:
        assert action_registry.classification(v)["reversibility"] == "C", v
    assert action_registry.classification("fill_serving_spots").get("bulk") is True


def test_plans_never_ask_people_to_serve():
    assert css.WRITES <= chief_missions._FORBIDDEN_VERBS


def test_the_read_is_a_mid_turn_lookup_and_the_writes_are_tags():
    import chief_of_staff
    import chief_tool_loop
    assert set(css.VERBS) <= set(chief_of_staff.ACTION_HANDLERS)
    reads = {t["name"] for t in chief_tool_loop.read_tool_definitions()}
    writes = {t["name"] for t in chief_tool_loop.write_tool_definitions()}
    assert "serving_spot" in reads and not (css.WRITES & (reads | writes))


# ─── After the Codex cross-review ─────────────────────────────────────

def test_9am_never_means_a_9pm_service(church):
    db = church["db"]
    first = next(s for s in db.t["worship_services"] if s["starts_at"].startswith(SUN))
    first["starts_at"] = first["starts_at"][:11] + "14:00:00+00:00"            # 9:00am in Chicago
    db.t["worship_services"].append({**first, "id": "55555555-5555-4555-8555-555555555555",
                                     "starts_at": SUN + "T23:00:00+00:00", "title": "Night"})    # 6:00pm
    db.t["worship_services"].append({**first, "id": "66666666-6666-4666-8666-666666666666",
                                     "starts_at": "2026-10-26T02:00:00+00:00", "title": "Late"})  # 9:00pm, the 25th
    assert "at 9:00am" in run("serving_spot", day=SUN, time="9am", place="Sound")["result"]
    assert "at 9:00pm" in run("serving_spot", day=SUN, time="9pm", place="Sound")["result"]
    assert "at 9:00pm" not in run("serving_spot", day=SUN, time="9am", place="Sound")["result"]
    assert "at 6:00pm" in run("serving_spot", day=SUN, time="6", place="Sound")["result"], "a bare 6 may mean 6pm"
    out = run("serving_spot", day=SUN, time="9", place="Sound")
    assert out["failed"] and "say which time" in out["result"], "a bare 9 is both: asked, never guessed"


def test_a_yes_given_after_chief_looked_is_never_taken_back(church, monkeypatch):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    real = sp._asked_gate

    def they_say_yes_now(biz, who, row):
        real(biz, who, row)
        rows(church)[0]["status"] = "yes"          # the volunteer answers between Chief's look and the delete
    monkeypatch.setattr(sp, "_asked_gate", they_say_yes_now)
    out = run("take_back_serving_ask", day=SUN, place="Sound", person="Kendra")
    assert out["failed"] and "just said yes" in out["result"] and "Nothing changed." in out["result"]
    assert [r["status"] for r in rows(church)] == ["yes"]


# ─── On the team: add_to_serving_team (Kevin's seventh test call, 2026-11-30) ─────────────────────────────
# "Put me on the greeter team for this Sunday." Chief could ask someone to serve and could not put anyone on
# a team, so all it had was "isn't on Welcome. Add them to the team on Who serves when first".

def trained(c, place_id):
    return {r["contact_id"]: r["level"] for r in c["db"].t["serve_trained"] if r["position_id"] == place_id}


def on_team(c, gid):
    return {r["contact_id"] for r in c["db"].t["group_members"] if r["group_id"] == gid}


def test_before_adding_the_ask_is_refused_and_offers_to_add(church):
    out = run("ask_to_serve", day=SUN, place="Sound", person="Lee")
    assert out["failed"] and "isn't on Production yet" in out["result"]
    assert "I can add them to the team first" in out["result"] and "Nothing changed." in out["result"]
    assert rows(church) == []


def test_adding_puts_them_on_the_place_and_the_team_and_then_they_can_be_asked(church):
    out = run("add_to_serving_team", place="Sound", person="Lee")
    assert not out.get("failed"), out
    assert out["result"].startswith("Added Lee Ford to Sound (Production), trained for it.")
    assert "Nobody has been asked to serve" in out["result"] and out["label"] == "Added Lee: Sound"
    assert trained(church, church["sound"]) == {KENDRA: "trained", JO: "trained", LEE: "trained"}, "nobody taken off"
    assert LEE in on_team(church, PRODUCTION)
    assert rows(church) == [], "adding asks nobody"
    asked = run("ask_to_serve", day=SUN, place="Sound", person="Lee")
    assert not asked.get("failed"), asked
    assert [r["contact_id"] for r in rows(church)] == [LEE]


def test_a_team_named_by_its_own_name_with_one_place(church):
    out = run("add_to_serving_team", place="welcome", person="Kendra Lane")
    assert not out.get("failed") and "to Doors (Welcome)" in out["result"]
    assert trained(church, church["doors"])[KENDRA] == "trained"


def test_a_team_with_two_places_asks_which(church):
    out = run("add_to_serving_team", place="Production", person="Lee")
    assert out["failed"] and "Production has Sound and Slides: say which place" in out["result"]
    assert LEE not in trained(church, church["sound"])


def test_learning_and_a_change_of_level(church):
    out = run("add_to_serving_team", place="Sound", person="Lee", level="learning")
    assert "still learning it" in out["result"] and trained(church, church["sound"])[LEE] == "learning"
    out = run("add_to_serving_team", place="Sound", person="Lee")
    assert out["result"] == "Lee Ford is now marked trained for it on Sound (Production)."
    assert run("add_to_serving_team", place="Sound", person="Lee", level="expert")["failed"]


def test_someone_already_there_changes_nothing(church):
    before = list(church["db"].t["serve_trained"])
    out = run("add_to_serving_team", place="Sound", person="Kendra")
    assert not out.get("failed") and "is already on Sound (Production), trained. Nothing changed." in out["result"]
    assert church["db"].t["serve_trained"] == before


def test_a_name_the_church_does_not_have_or_that_names_two(church):
    out = run("add_to_serving_team", place="Sound", person="Zed Nobody")
    assert out["failed"] and "isn't among the church's people" in out["result"] and "Nothing changed." in out["result"]
    church["db"].t["contacts"].append({"id": "c-lee-2", "business_id": BIZ, "name": "Lee Fordham", "birthdate": None})
    out = run("add_to_serving_team", place="Sound", person="Lee")
    assert out["failed"] and "could be Lee Ford and Lee Fordham: say the full name" in out["result"]
    assert not run("add_to_serving_team", place="Sound", person="Lee Ford").get("failed"), "the exact name names one"
    out = run("add_to_serving_team", place="Sound", person="Not Here")
    assert out["failed"], "someone at another church is not this church's"


def test_me_is_the_person_speaking(church, monkeypatch):
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, "") if uid == "u-owner" else (None, chief_text_me.NOT_KNOWN))
    out = run("add_to_serving_team", place="Doors", person="me")
    assert not out.get("failed") and "You are already on Doors" in out["result"] and out["to_me"]
    out = run("add_to_serving_team", place="Sound", person="me")
    # Said to the person speaking as "you" (Kevin's tenth test call); the label keeps the name for the history.
    assert out["result"].startswith("Added you to Sound (Production), trained for it. You're on the Production team")
    assert out["label"] == "Added Lee: Sound" and out["say"] == "I added you to Sound, on the Production team."
    church["who"]["uid"] = "u-mgr"
    out = run("add_to_serving_team", place="Doors", person="me")
    assert out["failed"] and "can't tell which of the church's people you are" in out["result"]


def test_adding_is_the_pages_to_allow_never_chiefs(church):
    church["who"]["uid"] = "u-mgr"          # serve_schedule: the Volunteers' teams, not Production
    out = run("add_to_serving_team", place="Sound", person="Lee")
    assert out["failed"] and "Nothing changed." in out["result"] and LEE not in trained(church, church["sound"])
    assert "Lee Ford" not in out["result"], "the team's gate comes before anyone is looked up"
    # On a team this login does schedule, finding a person by name is still the page's own finder's to allow
    # (sunday_planning.find_people); here it refuses this login, and Chief adds nobody.
    out = run("add_to_serving_team", place="Doors", person="Kendra")
    assert out["failed"] and KENDRA not in trained(church, church["doors"])
    church["who"]["uid"] = "u-care"          # schedules nothing
    out = run("add_to_serving_team", place="Doors", person="Marcus")
    assert out["failed"] and "Marcus" not in out["result"] and MARCUS not in trained(church, church["doors"])


def test_adding_is_refused_unattended_switched_off_and_held_on_a_tainted_turn(church, monkeypatch):
    assert run("add_to_serving_team", place="Sound", person="Lee", _unattended=True)["failed"]
    church["taint"]["n"] = 1
    out = run("add_to_serving_team", place="Sound", person="Lee")
    assert out["failed"] and out.get("needs_confirmation")
    church["taint"]["n"] = 0
    monkeypatch.setenv("CHIEF_SERVING_SPOTS", "off")
    assert run("add_to_serving_team", place="Sound", person="Lee")["result"] == f"Failed: {css.NOT_ON}"
    assert LEE not in trained(church, church["sound"])


def test_the_turn_is_taught_to_add_before_it_asks():
    assert '"type":"add_to_serving_team"' in css.BLOCK and "add first, then ask" in css.BLOCK
    assert "Adding asks nobody to serve" in css.BLOCK
    assert "add_to_serving_team" in css.WRITES


def test_me_not_on_the_team_is_added_and_put_on_with_one_tag(church, monkeypatch):
    """Kevin, 2026-12-03: one read-back, one yes, done. Call 10 took three yeses: add, then the ask offered, then
    its read-back. The pastor isn't on Production: one ask_to_serve adds him and puts him on."""
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    out = run("ask_to_serve", day=SUN, place="Sound", person="me")
    assert not out.get("failed"), out
    assert out["result"].startswith("Added you to Sound (Production), trained for it, and to the Production team. "
                                    "You're on Sound (Production), Sunday, Oct 25 at 10:30am")
    assert out["say"] == "I added you to Sound and put you on it, Sunday, Oct 25 at 10:30am (Sunday service)."
    assert [(r["contact_id"], r["status"]) for r in rows(church)] == [(LEE, "yes")]


def test_one_message_adds_then_asks_in_that_order(church, monkeypatch):
    """"Put me on Sound this Sunday": the two tags of one reply, run in the order written, as a turn runs them."""
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    first = run("add_to_serving_team", place="Sound", person="me")
    then = run("ask_to_serve", day=SUN, place="Sound", person="me")
    assert not first.get("failed") and not then.get("failed")
    assert then["result"] == ("You're on Sound (Production), Sunday, Oct 25 at 10:30am (Sunday service), with your "
                              "own yes: no ask goes out to you.")
    assert then["label"].startswith("Put Lee on Sound") and then["to_me"] and then["say"].startswith("You're on Sound")
    assert [(r["contact_id"], r["status"], r["notified_at"]) for r in rows(church)] == [(LEE, "yes", None)]


def test_two_held_actions_are_read_back_as_one_sentence_in_the_order_they_run():
    import chief_hold_words
    import chief_of_staff as cos
    ask = (", I need your spoken go-ahead — nothing has run yet. Say \"go ahead\" or \"send it\" and I will do it.")
    held = []
    for action in ({"type": "add_to_serving_team", "place": "Greeters", "person": "me"},
                   {"type": "ask_to_serve", "place": "Greeters", "person": "me", "day": "2026-12-06", "time": "10:30am"}):
        what = chief_hold_words.says({}, action)
        held.append({"type": action["type"], "failed": True, "needs_confirmation": True, "hold_plain": True,
                     "hold_what": what, "hold_target": "", "hold_ask": ask, "label": f"Before I {what}{ask}",
                     "result": "Failed: HELD FOR A SPOKEN YES"})
    said = cos._deterministic_fallback_reply(held)
    assert said == ("Before I add you to Greeters, and then ask you to serve on Greeters, Sunday, December 6 at "
                    "10:30am, I need your spoken go-ahead — nothing has run yet. Say \"go ahead\" or \"send it\" and I "
                    "will do it.")
    assert said.count("I need your spoken go-ahead") == 1



# ─── Kevin's eighth test call: the add's own sentence, and the speaker named by their own name ───────────

def test_the_add_has_one_plain_sentence_for_a_call(church, monkeypatch):
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    assert run("add_to_serving_team", place="Sound", person="me")["say"] == "I added you to Sound, on the Production team."
    assert run("add_to_serving_team", place="Slides", person="Kendra Lane")["say"] == (
        "I added Kendra Lane to Slides, on the Production team.")
    import chief_receipts
    assert chief_receipts.receipt_text(run("add_to_serving_team", place="Doors", person="Kendra Lane")) == (
        "I added Kendra Lane to Doors, on the Welcome team.")


def test_the_speaker_named_by_their_own_name_is_the_speaker(church, monkeypatch):
    """The church calls this login "Pat Rivers"; their record is "Lee Ford". "Put Pat Rivers on Sound", said
    by them, is "put me on Sound": a search for the name they said would find nobody."""
    import chief_text_me
    import church_over
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    monkeypatch.setattr(church_over.Church, "login_name", lambda self, uid: "Pat Rivers")
    out = run("add_to_serving_team", place="Sound", person="Pat Rivers")
    assert not out.get("failed") and out["result"].startswith("Added you to Sound (Production)")
    asked = run("ask_to_serve", day=SUN, place="Sound", person="pat rivers")
    assert not asked.get("failed") and [r["contact_id"] for r in rows(church)] == [LEE]


def test_someone_elses_name_is_still_looked_up_by_that_name(church, monkeypatch):
    import chief_text_me
    import church_over
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    monkeypatch.setattr(church_over.Church, "login_name", lambda self, uid: "Pat Rivers")
    out = run("add_to_serving_team", place="Sound", person="Marcus Hill")
    assert out["result"].startswith("Added Marcus Hill to Sound")
    assert run("ask_to_serve", day=SUN, place="Sound", person="Kendra")["result"].startswith("Asked Kendra Lane")


# ─── Kevin's tenth test call, 2026-12-03: "I've asked Pastor KMJ to serve", said to Pastor KMJ ─────────────

def test_the_speaker_named_by_their_records_own_name_is_you(church, monkeypatch):
    """The model may name the speaker's record ("Lee Ford") rather than say "me": still the person speaking."""
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    out = run("add_to_serving_team", place="Sound", person="Lee Ford", level="learning")
    assert out["result"].startswith("Added you to Sound (Production), still learning it. You're on the Production")
    assert out["label"] == "Added Lee: Sound" and out["to_me"]
    asked = run("ask_to_serve", day=SUN, place="Sound", person="Lee Ford")
    assert asked["result"].startswith("You're on Sound (Production)") and asked["to_me"]
    assert "Lee Ford" not in asked["result"] and asked["label"].startswith("Put Lee on Sound")


def test_anyone_else_is_still_named(church, monkeypatch):
    import chief_text_me
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: ("c-someone-else", ""))
    out = run("add_to_serving_team", place="Sound", person="Lee Ford")
    assert out["result"].startswith("Added Lee Ford to Sound (Production)") and "to_me" not in out
    assert out["say"] == "I added Lee Ford to Sound, on the Production team."


def test_when_the_speakers_record_cant_be_read_the_name_is_said(church, monkeypatch):
    import chief_text_me

    def _boom(biz, uid):
        raise RuntimeError("down")
    monkeypatch.setattr(chief_text_me, "own_record", _boom)
    out = run("add_to_serving_team", place="Sound", person="Lee Ford")
    assert not out.get("failed") and out["result"].startswith("Added Lee Ford to Sound (Production)")


# ─── Kevin, 2026-12-03: "service at 11, leaders by 10:30" ───────────────────────────────────────────────────

def _arrive_by(church, gid, at):
    for t in church["db"].t["serve_teams"]:
        if str(t["group_id"]) == str(gid):
            t["call_time"] = at


def test_each_receipt_says_when_the_team_arrives(church, monkeypatch):
    """Love City's service is at 11 and its people are there by 10:30: Chief had the service time and never the
    arrival, so 10:30 read as a second service time."""
    import chief_text_me
    from test_sunday_planning import WELCOME
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    _arrive_by(church, WELCOME, "10:00:00")
    read = run("serving_spot", day=SUN, place="Doors")
    assert read["result"].split("\n")[0].endswith("The Welcome team arrives by 10:00am.")
    assert "The Welcome team arrives by 10:00am." in run("serving_spot", day=SUN)["result"]
    asked = run("ask_to_serve", day=SUN, place="Doors", person="Ana")
    assert asked["result"].startswith("Asked Ana") and "The Welcome team arrives by 10:00am." in asked["result"]
    offered = run("offer_serving_spot", day="2026-11-01", place="Doors")
    assert offered["result"].endswith("The Welcome team arrives by 10:00am.")


def test_the_speaker_hears_the_service_and_the_arrival(church, monkeypatch):
    import chief_text_me
    from test_sunday_planning import WELCOME
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (LEE, ""))
    _arrive_by(church, WELCOME, "10:00:00")
    run("take_back_serving_ask", day=SUN, place="Doors", person="me")
    out = run("ask_to_serve", day="2026-11-01", place="Doors", person="me")
    assert out["say"] == "You're on Doors, Sunday, Nov 1 at 10:30am (Sunday service). The Welcome team arrives by 10:00am."


def test_a_team_with_no_arrival_time_says_nothing_about_one(church):
    assert "arrives" not in run("serving_spot", day=SUN, place="Sound")["result"]
    assert css._arrive({"name": "Media Team", "call_time": "10:15"}) == " The Media Team arrives by 10:15am."


# ─── Kevin, 2026-12-03: putting yourself on, by what you may do ───────────────────────────────────────────
# "when the asker asks to be put on a team or spot for themselves and is ALLOWED to (pastor, admin, a
# scheduler, the team's leader), Chief adds them on the FIRST yes ... A volunteer without scheduling rights
# asking for themselves gets an ask sent to that team's leader or scheduler ("I've asked [leader] to add
# you"), never a direct add. When adding someone else, default to asking that person."
# Welcome (Doors) is the Volunteers' team: the owner, an Admin and a serve_schedule Manager schedule it.
# Production (Sound, Slides) is ChurchSavvy's: not the serve_schedule Manager's.

ME = {"u-owner": LEE, "u-admin": MARCUS, "u-mgr": ANA, "u-lead": JO, "u-vol": KENDRA}


@pytest.fixture
def seats(church, monkeypatch):
    """Five logins, each its own person: the pastor (Lee), an Admin (Marcus), the volunteer scheduler (Ana),
    Welcome's own leader (Jo, with the one Sunday hub), and a volunteer with a member seat (Kendra)."""
    import chief_text_me
    import church_duties
    import sunday_hub
    standing = {"u-owner": {"role": "owner", "duties": frozenset()},
                "u-admin": {"role": "admin", "duties": frozenset()},
                "u-mgr": {"role": "manager", "duties": frozenset({"serve_schedule"})},
                "u-lead": {"role": "manager", "duties": frozenset()},
                "u-vol": {"role": None, "duties": frozenset()}}
    monkeypatch.setattr(church_duties, "standing", lambda biz, uid: standing.get(uid, {"role": None}))
    roles = {"u-owner": "owner", "u-admin": "admin", "u-mgr": "manager", "u-lead": "manager", "u-vol": "member"}
    monkeypatch.setattr(wt, "role_of", lambda biz, uid: roles.get(uid))
    monkeypatch.setattr(chief_text_me, "own_record", lambda biz, uid: (ME.get(uid), "") if uid in ME else (None, "x"))
    # Welcome's leader is Jo; the hub tells the page which teams a login leads.
    from test_sunday_planning import WELCOME
    church["db"].t.setdefault("group_members", []).append({"business_id": BIZ, "group_id": WELCOME,
                                                           "contact_id": JO, "role": "leader"})
    monkeypatch.setattr(sp, "_hub_on", lambda user: True)
    monkeypatch.setattr(sunday_hub, "standing", lambda biz, user: {
        "leads": [{"group_id": WELCOME}] if user.id == "u-lead" else [], "duties": frozenset(),
        "contact_id": ME.get(user.id)})
    told = {"leaders": [], "office": []}
    import sunday_leading as sl
    import church_schedule_tell as cst

    def _tell(biz, me, team, what, ctx):
        told["leaders"].append((what, me["id"], team["name"], ctx["place"]))
        return 1
    monkeypatch.setattr(sl, "tell", _tell)
    monkeypatch.setattr(cst, "to_login", lambda ch, uid, **k: told["office"].append((uid, k["title"])) or {"rang": 1})
    church["told"] = told
    return church


def as_login(church, uid):
    church["who"]["uid"] = uid


def placed(church):
    return sorted((r["contact_id"], r["status"]) for r in rows(church))


@pytest.mark.parametrize("uid", ["u-owner", "u-admin", "u-mgr", "u-lead"])
def test_whoever_may_schedule_the_team_is_put_on_with_their_own_yes(seats, uid):
    as_login(seats, uid)
    out = run("ask_to_serve", day=SUN, place="Doors", person="me")
    assert not out.get("failed"), (uid, out["result"])
    assert "You're on Doors (Welcome), Sunday, Oct 25 at 10:30am (Sunday service), with your own yes" in out["result"]
    assert placed(seats) == [(ME[uid], "yes")], "on it, said yes: no ask is sent to themselves"
    assert seats["told"] == {"leaders": [], "office": []}


@pytest.mark.parametrize("uid", ["u-owner", "u-admin", "u-mgr", "u-lead"])
def test_anyone_else_is_asked_not_put_on(seats, uid):
    as_login(seats, uid)
    other = LEE if uid != "u-owner" else ANA
    name = {LEE: "Lee Ford", ANA: "Ana Cruz"}[other]
    out = run("ask_to_serve", day=SUN, place="Doors", person=name)
    assert not out.get("failed"), (uid, out["result"])
    assert out["result"].startswith(f"Asked {name} to serve Doors (Welcome)") and "they haven't said yes yet" in out["result"]
    assert placed(seats) == [(other, "asked")]


def test_a_volunteer_asking_for_themselves_asks_the_teams_leader(seats):
    as_login(seats, "u-vol")
    out = run("ask_to_serve", day=SUN, place="Doors", person="me")
    assert not out.get("failed"), out["result"]
    assert out["result"].startswith("Asked Jo Park to put you on Doors (Welcome), Sunday, Oct 25 at 10:30am")
    assert "You aren't on it until they do" in out["result"]
    assert out["say"] == "I've asked Jo Park to put you on Doors, Sunday, Oct 25 at 10:30am (Sunday service)."
    assert placed(seats) == [], "never put on"
    assert seats["told"]["leaders"] == [("wants", KENDRA, "Welcome", "Doors")]


def test_a_volunteer_asking_for_someone_else_is_refused(seats):
    as_login(seats, "u-vol")
    out = run("ask_to_serve", day=SUN, place="Doors", person="Lee Ford")
    assert out["failed"] and "Nothing changed" in out["result"]
    assert placed(seats) == [] and seats["told"] == {"leaders": [], "office": []}


def test_a_team_with_no_leader_asks_whoever_schedules_it(seats, monkeypatch):
    """Production has no leader: the logins that schedule ChurchSavvy's teams, else the pastor, are told."""
    import church_duties as cd
    monkeypatch.setattr(cd, "manager_holders", lambda biz, duty: [])
    import church_over
    monkeypatch.setattr(church_over.Church, "login_name", lambda self, uid: "Pat Rivers")
    as_login(seats, "u-vol")
    out = run("ask_to_serve", day=SUN, place="Slides", person="me")
    assert not out.get("failed"), out["result"]
    assert out["result"].startswith("Asked Pat Rivers to put you on Slides (Production)")
    assert [t[1] for t in seats["told"]["office"]] == ["Kendra Lane would like to serve Slides"]
    assert placed(seats) == []


def test_the_scheduler_on_a_team_they_dont_schedule_asks_its_leader_too(seats, monkeypatch):
    """Ana schedules the Volunteers' teams, not ChurchSavvy's: for Sound she is the volunteer."""
    import church_duties as cd
    monkeypatch.setattr(cd, "manager_holders", lambda biz, duty: ["u-owner"])
    as_login(seats, "u-mgr")
    out = run("ask_to_serve", day=SUN, place="Sound", person="me")
    assert not out.get("failed") and out["result"].startswith("Asked ") and "to put you on Sound" in out["result"]
    assert placed(seats) == []


def test_an_ask_of_your_own_already_there_becomes_your_yes(seats):
    as_login(seats, "u-owner")
    assert run("ask_to_serve", day=SUN, place="Doors", person="Lee Ford")["result"].startswith("You're on")
    again = run("ask_to_serve", day=SUN, place="Doors", person="me")
    assert again["failed"] and "You are already on Doors then, and said yes" in again["result"]
    assert placed(seats) == [(LEE, "yes")]


def test_away_that_sunday_is_said_and_nothing_changes(seats):
    away(seats["db"], LEE, SUN, SUN)
    out = run("ask_to_serve", day=SUN, place="Doors", person="me")
    assert out["failed"] and "away that Sunday" in out["result"] and placed(seats) == []


def test_only_your_own_yes_is_given_by_the_page(seats):
    """The page's own check, under Chief's: "yes" is only for the person asking."""
    from fastapi import HTTPException
    as_login(seats, "u-owner")
    board = sp._Board(BIZ, SUN, 1)
    svc = next(s for s in board.services if s["day"] == SUN)
    from auth_supabase import AuthedUser
    with pytest.raises(HTTPException) as e:
        sp.ask({"business_id": BIZ, "service_id": svc["id"], "position_id": seats["doors"], "contact_id": ANA,
                "slot": 1, "yes": True}, AuthedUser(id="u-owner", email="", role="authenticated"))
    assert e.value.status_code == 403 and placed(seats) == []


def test_the_read_back_says_which(seats):
    import chief_hold_words as chw
    held = {"type": "ask_to_serve", "day": SUN, "place": "Doors", "person": "me"}
    as_login(seats, "u-owner")
    assert chw.says({"id": BIZ}, dict(held)) == "put you on Doors, Sunday, October 25"
    assert chw.question(dict(held)) == "Should I put you on?"
    sound = dict(held, place="Sound")
    assert chw.says({"id": BIZ}, sound) == "add you to Sound on the Production team and put you on it, Sunday, October 25"
    as_login(seats, "u-vol")
    assert chw.says({"id": BIZ}, dict(held)) == "ask Jo Park, who leads Welcome, to put you on Doors, Sunday, October 25"
    assert chw.question(dict(held)) == "Should I ask them?"
    other = dict(held, person="Lee Ford")
    assert chw.says({"id": BIZ}, other) == "ask Lee Ford to serve on Doors, Sunday, October 25"


# --- The speaker's own serving (Kevin's twelfth test call, 2026-12-04) -----------------------------------
# "Teach me my role", part 2, "your week", listed the church's open spots and never said he had been asked to usher
# that Sunday and hadn't answered, or that he was on Usher the Sunday after. His Usher ask was on a place with no
# open spot left, so the day's read of open spots never showed it.

def _as(monkeypatch, cid):
    monkeypatch.setattr(css, "_my_id", lambda bid, user: cid)


def test_my_own_serving_says_what_im_asked_and_what_i_said_yes_to(church, monkeypatch):
    run("ask_to_serve", day=SUN, place="Doors", person="Ana")
    run("ask_to_serve", day=sp_day(church, 1), place="Slides", person="Ana")
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")              # someone else's: never in mine
    doors, slides, _ = rows(church)
    doors["notified_at"] = "2026-10-22T12:12:30+00:00"
    slides["status"] = "yes"
    before = [dict(r) for r in rows(church)]
    _as(monkeypatch, ANA)
    out = run("serving_spot", me=True)
    assert not out.get("failed"), out
    text = out["result"]
    assert text.startswith("Your own serving, Sun Oct 25 10:30am to ")
    assert ("- Doors (Welcome), Sunday, Oct 25 at 10:30am (Sunday service): you were asked and haven't answered "
            "yet (it went to you Thu, Oct 22): you aren't on it until you say yes.") in text
    assert "- Slides (Production), Sunday, Nov 1 at 10:30am (Sunday service): you said yes." in text
    assert text.index("Doors (Welcome), Sunday, Oct 25") < text.index("Slides (Production), Sunday, Nov 1")
    assert "Kendra" not in text and "Sound" not in text
    assert "Places you're on: Slides (Production, trained); Doors (Welcome, trained)." in text
    assert rows(church) == before, "a read writes nothing"


def test_nothing_asked_of_me_is_said_plainly_with_the_places_im_on(church, monkeypatch):
    _as(monkeypatch, LEE)
    text = run("serving_spot", me=True, weeks=2)["result"]
    assert text.startswith("Your own serving, Sun Oct 25 10:30am to Sun Nov 1 10:30am: nothing.")
    assert "Places you're on: Doors (Welcome, trained)." in text


def test_a_login_with_no_person_of_its_own_is_told_why(church, monkeypatch):
    _as(monkeypatch, "")
    out = run("serving_spot", me=True)
    assert not out.get("failed") and "isn't tied to a person on the church's roll" in out["result"]


def test_my_own_serving_needs_no_scheduling_duty(church, monkeypatch):
    run("ask_to_serve", day=SUN, place="Sound", person="Kendra")
    church["who"]["uid"] = "u-care"                                          # a Manager who schedules nothing
    _as(monkeypatch, KENDRA)
    text = run("serving_spot", me=True)["result"]
    assert "- Sound (Production), Sunday, Oct 25 at 10:30am (Sunday service): you're asked, and it hasn't gone to " \
           "you yet: you aren't on it until you say yes." in text


def test_the_days_read_says_my_own_spot_even_when_its_place_is_full(church, monkeypatch):
    run("ask_to_serve", day=SUN, place="Doors", person="Ana")                # Doors has one spot: now none open
    _as(monkeypatch, ANA)
    text = run("serving_spot", day=SUN)["result"]
    assert "Doors (Welcome): 1 of 1 open" not in text
    assert ("Yours that day: Doors (Welcome), spot 1: you (Ana Cruz), asked, not sent yet: your own ask, so you "
            "aren't on it until you say yes") in text
    _as(monkeypatch, LEE)
    assert "Yours that day" not in run("serving_spot", day=SUN)["result"]


def test_chief_is_told_how_to_read_your_own_serving():
    props = css.TOOL["input_schema"]["properties"]
    assert props["me"]["type"] == "boolean" and props["weeks"]["type"] == "integer"
    assert "\"when am I serving?\"" in css.TOOL["description"] and "your week" in css.TOOL["description"]
    assert 'serving_spot with "me": true reads the person you are talking with\'s own serving' in css.BLOCK


def sp_day(church, n):
    from test_sunday_planning import services as _svcs
    return _svcs(church["db"])[n]["starts_at"][:10]


def test_another_read_can_say_my_own_spots_at_one_service(church, monkeypatch):
    """Kevin's thirteenth test call (2026-12-06): the Sunday hub read gave Welcome's one yes as a count, and Chief
    said "Only one Welcome volunteer has said yes." It was him. yours_at is the line that read adds."""
    run("ask_to_serve", day=SUN, place="Doors", person="Ana")
    svc = next(s for s in css._sp()._Board(BIZ, SUN, 1).services if s["day"] == SUN)
    _as(monkeypatch, ANA)
    assert css.yours_at(BIZ, None, svc["id"], SUN).startswith(
        "Yours that day: Doors (Welcome), spot 1: you (Ana Cruz), asked, not sent yet")
    assert css.yours_at(BIZ, None, "not-that-service", SUN) == ""
    _as(monkeypatch, LEE)
    assert css.yours_at(BIZ, None, svc["id"], SUN) == "", "nothing of Lee's that day"
    _as(monkeypatch, "")
    assert css.yours_at(BIZ, None, svc["id"], SUN) == "", "a login with no person of its own"
    _as(monkeypatch, ANA)
    monkeypatch.setattr(css, "_sp", lambda: (_ for _ in ()).throw(RuntimeError("the board didn't load")))
    assert css.yours_at(BIZ, None, svc["id"], SUN) == "", "a read that fails says nothing, never the read"
