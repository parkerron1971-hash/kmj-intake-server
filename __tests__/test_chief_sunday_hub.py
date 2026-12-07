"""Chief and the one Sunday hub, through the hub's own routes (chief_sunday_hub.py; M-9 step 4, the M-7 verbs).
At the hub's own test church (sunday_hub_fixture: one login for each way Sunday work is given out):

  * this_sunday is the hub's summary, step by step, for the coming service or the day (and time) said; the
    offering only where the giving gate lets this login see it; a login with no Sunday role hears the wall
  * sunday_roles is the hub's own rule asked of each person: Pastor, Planner, Team leader with their team,
    Media & tech, Ministry operations; behind Sunday setup's gate
  * give_sunday_role and take_back_sunday_role are Sunday setup's own change of parts, for someone on the
    Sunday team; never their last part; an office login, a team leader, ministry operations and Pastor are
    pointed where they are given; undo is the other one
  * open_sunday_live_changes is the pastor's mark (owner and Admin seats only); undo closes it again
  * nobody signed in, unattended, the switches, and a tainted turn's write are refused before anything
  * the registry: every verb Chief's alone, the writes class A with paired inverses; plans never carry them
"""
from __future__ import annotations

import asyncio
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sunday_hub_fixture import BIZ, PEOPLE, WORSHIP, church  # noqa: E402,F401

import action_inverse  # noqa: E402
import action_registry  # noqa: E402
import chief_church_assignments as cca  # noqa: E402
import chief_church_schedule as ccs  # noqa: E402
import chief_missions  # noqa: E402
import chief_sunday_hub as csh  # noqa: E402
import worship_show as wsh  # noqa: E402

SONG = "a0000000-0000-4000-8000-000000000001"
PAST = "b0000000-0000-4000-8000-000000000001"       # Sunday 2026-10-25, 11:05 in the church's zone
NEXT = "b0000000-0000-4000-8000-000000000009"       # the coming service, whenever the tests run
ITEMS = wsh.clean_items([
    {"id": "i1", "kind": "countdown", "title": "We start soon", "minutes": 5},
    {"id": "i2", "kind": "song", "song_id": SONG, "minutes": 6},
    {"id": "i3", "kind": "text", "title": "Grace upon grace", "minutes": 35, "who": "Pastor Kevin",
     "slides": [{"text": "Grace upon grace"}]},
])


@pytest.fixture
def hubc(church, monkeypatch):
    for sid, starts in ((PAST, "2026-10-25T16:05:00Z"), (NEXT, "2030-01-06T16:05:00Z")):
        church.db.t["worship_services"].append({"id": sid, "business_id": BIZ, "title": "Sunday service",
                                                "starts_at": starts, "items": copy.deepcopy(ITEMS), "notes": "",
                                                "archived_at": None, "is_template": False, "kind": "service",
                                                "updated_at": None})
    church.db.t["worship_songs"] = [{"id": SONG, "business_id": BIZ, "title": "It Is Well", "song_key": "D",
                                     "sections": [{"id": "v1", "label": "Verse 1", "lines": ["When peace"]}],
                                     "archived_at": None, "has_words": True}]
    # Every office login is a seat row, as in a real church (the fixture fakes role_of by uid).
    from sunday_hub_fixture import SEATS
    for uid, role in SEATS.items():
        if uid != "u-owner" and not any(s["user_id"] == uid for s in church.db.t["business_users"]):
            church.db.t["business_users"].append({"business_id": BIZ, "user_id": uid, "role": role, "status": "active",
                                                  "name": uid[2:].title(), "invited_email": f"{uid[2:]}@gracegrove.org"})
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "on")
    who = {"uid": "u-owner"}
    monkeypatch.setattr(cca, "_turn_user", lambda: who["uid"])
    monkeypatch.setattr(ccs, "_email", lambda uid: next((p.email for p in PEOPLE.values() if p.id == uid), ""))
    import chief_of_staff
    taint = {"n": 0}
    monkeypatch.setattr(chief_of_staff, "untrusted_taint", lambda: taint["n"])
    church.who_uid, church.taint = who, taint
    return church


def run(verb, **action):
    return asyncio.run(csh.HANDLERS[verb](None, {"id": BIZ}, action))


def _member(db, name):
    return next(m for m in db.t["worship_team"] if m["name"] == name)


def _svc(db, sid):
    return next(s for s in db.t["worship_services"] if s["id"] == sid)


# ─── This Sunday ─────────────────────────────────────────────────────

def test_this_sunday_is_the_hubs_summary_for_the_coming_service(hubc):
    out = run("this_sunday")
    assert not out.get("failed"), out
    assert out["service_id"] == NEXT
    text = out["result"]
    assert text.startswith("Sunday service, Sunday Jan 6, 10:05am:")
    assert "1. The plan: 3 items" in text and "“Grace upon grace”" in text and "by Pastor Kevin" in text
    assert "2. Songs: 1, words ready for 1." in text
    assert "Not open for live changes" in text
    assert out["nav"] == csh.NAV_SUNDAY


def test_a_day_and_a_time_pick_the_service(hubc):
    out = run("this_sunday", day="2026-10-25")
    assert out["service_id"] == PAST and "Sunday Oct 25, 11:05am" in out["result"]
    none = run("this_sunday", day="2026-10-26")
    assert none["failed"] and "Nothing is planned on 2026-10-26" in none["result"]
    wrong = run("this_sunday", day="2026-10-25", time="9am")
    assert wrong["failed"] and "No service starts then" in wrong["result"]


def test_a_login_with_no_sunday_role_hears_the_wall(hubc):
    hubc.who_uid["uid"] = "u-carer"
    out = run("this_sunday")
    assert out["failed"] and "Sunday plans open to the church's Sunday roles" in out["result"]


def test_this_sunday_says_the_askers_own_spots_as_theirs(hubc, monkeypatch):
    """Kevin's thirteenth test call: "Only one Welcome volunteer has said yes." was his own yes, read as a count."""
    import chief_serving_spots
    asked = []

    def _yours(bid, user, service_id, day):
        asked.append((bid, getattr(user, "id", None), service_id, day))
        return "Yours that day: Greeter (Welcome), spot 1: you (Pastor Kevin), said yes."
    monkeypatch.setattr(chief_serving_spots, "yours_at", _yours)
    out = run("this_sunday")
    lines = out["result"].splitlines()
    assert "Yours that day: Greeter (Welcome), spot 1: you (Pastor Kevin), said yes." in lines
    assert asked == [(BIZ, "u-owner", NEXT, "2030-01-06")], "this service, its day on the church's clock"
    if any(ln.startswith("4. Serving") for ln in lines):
        serving = next(i for i, ln in enumerate(lines) if ln.startswith("4. Serving"))
        assert lines[serving + 1].startswith("Yours that day")
    monkeypatch.setattr(chief_serving_spots, "yours_at", lambda *a: "")
    assert "Yours that day" not in run("this_sunday")["result"]


# ─── Who does what on Sunday ─────────────────────────────────────────

def test_sunday_roles_by_the_hubs_own_rule(hubc):
    out = run("sunday_roles")
    assert not out.get("failed"), out
    lines = {ln.split(":", 1)[0]: ln for ln in out["result"].splitlines()}
    assert "Pastor Kevin" in lines["Pastor"] and "Admin" in lines["Pastor"]
    assert "Planner" in lines["Planner"] and "Csadmin" in lines["Planner"]
    assert "Renee (Worship)" in lines["Team leader"] and "Lee Ford (Welcome)" in lines["Team leader"]
    assert "Sam (Booth)" in lines["Media & tech"] and "Streamer" in lines["Media & tech"]
    assert "Ministry" in lines["Ministry operations"]
    assert "Carer" not in out["result"] and "Viewer" not in out["result"]


def test_sunday_roles_is_for_whoever_sets_sunday_up(hubc):
    hubc.who_uid["uid"] = "u-booth"
    out = run("sunday_roles")
    assert out["failed"] and "Only an admin changes the setup" in out["result"]


# ─── Parts ───────────────────────────────────────────────────────────

def test_give_and_take_back_a_part_with_undo(hubc):
    db = hubc.db
    out = run("give_sunday_role", person="Sam", part="media")
    assert not out.get("failed"), out
    assert out["result"].startswith("Sam is now Media on the Sunday team (their parts: Booth and Media).")
    assert "Nobody was sent a note." in out["result"]
    assert _member(db, "Sam")["roles"] == ["booth", "media"]
    inv = action_inverse.build_inverse("give_sunday_role", {}, out)
    assert inv == {"type": "take_back_sunday_role", "member_id": _member(db, "Sam")["id"], "part": "media"}
    back = run("take_back_sunday_role", **{k: v for k, v in inv.items() if k != "type"})
    assert not back.get("failed"), back
    assert _member(db, "Sam")["roles"] == ["booth"]
    assert action_inverse.build_inverse("take_back_sunday_role", {}, back)["type"] == "give_sunday_role"
    # Never their last part.
    last = run("take_back_sunday_role", person="Sam", part="booth")
    assert last["failed"] and "only part" in last["result"] and _member(db, "Sam")["roles"] == ["booth"]
    again = run("give_sunday_role", person="Sam", part="booth")
    assert "already Booth" in again["result"]


@pytest.mark.parametrize("role,says", [("media & tech", "Booth (runs the screens on Sunday) or Media"),
                                       ("team leader", "set_group_lead"),
                                       ("ministry operations", "People › Duties"),
                                       ("pastor", "Only the owner gives an Admin seat")])
def test_roles_that_arent_a_part_are_pointed_where_they_are_given(hubc, role, says):
    out = run("give_sunday_role", person="Sam", part=role)
    assert out["failed"] and says in out["result"] and "Nothing changed" in out["result"]


def test_an_office_login_or_someone_not_on_the_team(hubc):
    out = run("give_sunday_role", person="Lee", part="planner")
    assert out["failed"] and "office login" in out["result"] and "duties" in out["result"]
    out = run("give_sunday_role", person="Dolores Umbridge", part="planner")
    assert out["failed"] and "isn't on the Sunday team yet" in out["result"]


def test_parts_are_sunday_setups_to_change(hubc):
    hubc.who_uid["uid"] = "u-planner"
    out = run("give_sunday_role", person="Sam", part="media")
    assert out["failed"] and "Only an admin changes the setup" in out["result"]
    assert _member(hubc.db, "Sam")["roles"] == ["booth"]


# ─── Live changes ────────────────────────────────────────────────────

def test_the_pastor_opens_a_sunday_for_live_changes_and_undo_closes_it(hubc):
    out = run("open_sunday_live_changes")
    assert not out.get("failed"), out
    assert out["result"].startswith("Sunday Jan 6, 10:05am is open for live changes until Sunday is over")
    assert _svc(hubc.db, NEXT)["live_ok_until"] and _svc(hubc.db, NEXT)["live_ok_by"] == "u-owner"
    assert "is already open" in run("open_sunday_live_changes")["result"]
    inv = action_inverse.build_inverse("open_sunday_live_changes", {}, out)
    assert inv == {"type": "open_sunday_live_changes", "service_id": NEXT, "on": False}
    closed = run("open_sunday_live_changes", **{k: v for k, v in inv.items() if k != "type"})
    assert not closed.get("failed") and "closed for live changes" in closed["result"]
    assert _svc(hubc.db, NEXT)["live_ok_until"] is None


def test_a_quoted_false_closes_it(hubc):
    """The M-9 review's S4: `on is not False` read "on":"false" (a string) as open."""
    assert not run("open_sunday_live_changes", service_id=NEXT, on=True).get("failed")
    closed = run("open_sunday_live_changes", service_id=NEXT, on="false")
    assert not closed.get("failed") and "closed for live changes" in closed["result"]
    assert _svc(hubc.db, NEXT)["live_ok_until"] is None
    assert "isn't open for live changes" in run("open_sunday_live_changes", service_id=NEXT, on="no")["result"]
    assert "isn't open for live changes" in run("open_sunday_live_changes", service_id=NEXT, on=0)["result"]
    assert "is open for live changes" in run("open_sunday_live_changes", service_id=NEXT, on="true")["result"]
    assert csh._opens(None) and csh._opens("yes") and not csh._opens(" OFF ") and not csh._opens(False)


def test_only_the_pastor_or_an_admin_opens_it(hubc):
    hubc.who_uid["uid"] = "u-planner"
    out = run("open_sunday_live_changes")
    assert out["failed"] and "Nothing changed" in out["result"]
    assert not _svc(hubc.db, NEXT).get("live_ok_until")
    hubc.who_uid["uid"] = "u-admin"
    assert not run("open_sunday_live_changes").get("failed")


# ─── Refused before anything ─────────────────────────────────────────

def test_nobody_signed_in_unattended_and_tainted(hubc):
    hubc.who_uid["uid"] = ""
    assert run("this_sunday")["failed"]
    hubc.who_uid["uid"] = "u-owner"
    assert "only when someone at the church asks" in run("open_sunday_live_changes", _unattended=True)["result"]
    hubc.taint["n"] = 1
    held = run("give_sunday_role", person="Sam", part="media")
    assert held["failed"] and held.get("needs_confirmation") and _member(hubc.db, "Sam")["roles"] == ["booth"]
    assert not run("this_sunday").get("failed")                      # a read isn't held


def test_the_switches(hubc, monkeypatch):
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "off")
    assert csh.NOT_ON.rstrip(".") in run("this_sunday")["result"]
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    assert csh.NOT_ON.rstrip(".") in run("this_sunday")["result"]
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == BIZ)
    assert not run("this_sunday").get("failed")
    monkeypatch.setenv("SUNDAY_HUB", "off")
    assert csh.PAGE_OFF.rstrip(".") in run("this_sunday")["result"]
    monkeypatch.delenv("CHIEF_SUNDAY_HUB")
    assert csh.mode() == "on"                          # every church since 2026-12-07
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    assert csh.church_open(BIZ)


def test_the_block_shows_only_where_it_is_open(hubc, monkeypatch):
    biz = hubc.db.t["businesses"][0]
    assert "SUNDAY HUB" in csh.turn_line(biz, "u-owner")
    assert csh.turn_line(biz, "") == "" and csh.turn_line(biz, "u-nobody") == ""
    monkeypatch.setenv("SUNDAY_HUB", "off")
    assert csh.turn_line(biz, "u-owner") == ""


# ─── The registry ────────────────────────────────────────────────────

def test_every_verb_is_chiefs_alone_the_writes_are_a_and_paired():
    for verb in csh.VERBS:
        assert action_registry.REGISTRY[verb].get("chief_only") is True, verb
    for verb in csh.READS:
        assert action_registry.effect(verb) == "read", verb
    for verb in csh.WRITES:
        assert action_registry.reversibility(verb) == "A", verb
        assert action_inverse.can_undo(verb), verb
    assert csh.WRITES <= chief_missions._FORBIDDEN_VERBS
    assert {t["name"] for t in csh.TOOLS} == set(csh.READS)
    import chief_of_staff
    assert set(csh.VERBS) <= set(chief_of_staff.ACTION_HANDLERS)


def test_the_leaders_prompt_names_the_sunday_roles_and_points_at_the_block():
    """Kevin's second call (2026-11-29): "What can you do with roles and leaders?" could only speak of roles and
    the leaders map. The leaders text names the Sunday roles as the hub's own, and reads or changes them only
    through the block, which reaches a turn only where CHIEF_SUNDAY_HUB lets Chief use it."""
    import inspect
    import chief_prompt
    src = inspect.getsource(chief_prompt._build_system_prompt)
    line = next(ln for ln in src.splitlines() if "Sunday roles are the Sunday hub's own" in ln)
    for words in ("Pastor", "Planner", "Team leader", "Media & tech", "Ministry operations", "Sunday setup",
                  "SUNDAY HUB block when it is in this turn", "without it, say where they're set"):
        assert words in line, words
    assert csh.BLOCK.startswith("SUNDAY HUB"), "the block the line points at"
    # The M-9 review's M2: the shared line reaches every church, the verbs only Love City. "Name the Sunday
    # roles too" is said only where the verbs are on: in the block, the uncached tail.
    assert "name the Sunday roles too" not in line
    assert "name the Sunday roles too" in csh.BLOCK


def test_the_verbs_are_open_only_where_the_block_is_and_never_read(monkeypatch):
    """open_here is the answer check's question (chief_truth.actions_capability lists a verb whose handler
    carries it only where it says yes). It never reads: owner mode is the kept answer from the turn's block."""
    import member_asks
    kept = {"lc": True}
    monkeypatch.setattr(member_asks, "platform_church_kept", lambda bid: kept.get(bid))
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: pytest.fail("open_here must not read"))
    monkeypatch.setenv("SUNDAY_HUB", "on")
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "on")
    assert csh.open_here("lc") and csh.open_here("grace") and not csh.open_here("")
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "owner")
    assert csh.open_here("lc") and not csh.open_here("grace")
    kept.clear()
    assert not csh.open_here("lc"), "not kept is a no, never a guess"
    kept["lc"] = True
    monkeypatch.setenv("SUNDAY_HUB", "off")
    assert not csh.open_here("lc"), "the hub's own switch"
    monkeypatch.setenv("SUNDAY_HUB", "on")
    monkeypatch.setenv("CHIEF_SUNDAY_HUB", "off")
    assert not csh.open_here("lc")
    assert all(csh.HANDLERS[v].open_here is csh.open_here for v in csh.VERBS)


# ─── On the day of a service (Kevin's thirteenth test call, 2026-12-06) ─────────────────────────────────────
# Asked at 5:17 PM on a Sunday, "Tell me everything that's going on this Sunday" read next Sunday's plan: the
# coming service is counted from three hours ago, and the morning's had passed. On a service day the read with
# nothing said is today's service, and names the next one. The test church's zone is Chicago: PAST is Sunday
# 2026-10-25 at 11:05am, NEXT is in 2030.
from datetime import datetime as _dt, timezone as _tz  # noqa: E402


def _at(monkeypatch, iso):
    monkeypatch.setattr(csh, "_now", lambda: _dt.fromisoformat(iso).astimezone(_tz.utc))


def test_on_a_service_day_this_sunday_is_todays_service_with_the_next_one_named(hubc, monkeypatch):
    _at(monkeypatch, "2026-10-25T22:00:00+00:00")          # 5 PM in Chicago, six hours after the service
    out = run("this_sunday")
    assert not out.get("failed"), out
    assert out["service_id"] == PAST
    text = out["result"]
    assert text.startswith("Sunday service, today, Sunday Oct 25, 11:05am:")
    assert text.splitlines()[-1] == ("The next service: Sunday service, Sunday Jan 6, 10:05am. Not read here: "
                                     "say its day to read it.")


def test_before_the_service_today_it_is_still_todays(hubc, monkeypatch):
    _at(monkeypatch, "2026-10-25T13:00:00+00:00")          # 8 AM in Chicago
    out = run("this_sunday")
    assert out["service_id"] == PAST and "today, Sunday Oct 25" in out["result"]


def test_on_another_day_it_is_the_coming_service_as_before(hubc, monkeypatch):
    _at(monkeypatch, "2026-10-24T18:00:00+00:00")          # the Saturday before
    out = run("this_sunday")
    assert out["service_id"] == PAST and out["result"].startswith("Sunday service, Sunday Oct 25, 11:05am:")
    assert "today" not in out["result"] and "The next service" not in out["result"]
    _at(monkeypatch, "2026-10-26T15:00:00+00:00")          # the Monday after
    out = run("this_sunday")
    assert out["service_id"] == NEXT and "The next service" not in out["result"]


def test_a_day_said_is_the_day_read_even_on_a_service_day(hubc, monkeypatch):
    _at(monkeypatch, "2026-10-25T22:00:00+00:00")
    out = run("this_sunday", day="2030-01-06")
    assert out["service_id"] == NEXT and "today" not in out["result"] and "The next service" not in out["result"]


def test_two_services_today_read_the_coming_one_as_before(hubc, monkeypatch):
    early = "b0000000-0000-4000-8000-000000000002"
    hubc.db.t["worship_services"].append({"id": early, "business_id": BIZ, "title": "Early service",
                                          "starts_at": "2026-10-25T14:00:00Z", "items": copy.deepcopy(ITEMS),
                                          "notes": "", "archived_at": None, "is_template": False,
                                          "kind": "service", "updated_at": None})
    _at(monkeypatch, "2026-10-25T17:30:00+00:00")          # 12:30: the 9:00 began over three hours ago
    out = run("this_sunday")
    assert out["service_id"] == PAST and "today" not in out["result"]


def test_the_shared_service_picker_is_unchanged(hubc, monkeypatch):
    """Only the read moves to today. Opening Sunday for live changes still takes the coming service."""
    _at(monkeypatch, "2026-10-25T22:00:00+00:00")
    from auth_supabase import AuthedUser
    owner = AuthedUser(id="u-owner", email=PEOPLE["owner"].email, role="authenticated")
    assert csh._service({"id": BIZ}, owner, {})["id"] == NEXT
