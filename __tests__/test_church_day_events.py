"""What else is on the church calendar that day, in This Sunday (church_day_events.py, sunday_summary's `events`,
chief_sunday_hub.this_sunday).

Kevin's fourteenth test call (Monday 2026-12-07): "Tell me everything that's going on this Sunday" told what the
plan for the 13th still needed and never that the day is the Church Anniversary, which he had made in Services &
Events. Neither the This Sunday page's read nor Chief's read of it looked at Events.

At the hub's own made-up church (sunday_hub_fixture), on the coming service's day (Sunday 2030-01-06, 10:05am):
  * no events: nothing more is said
  * the call's shape: the anniversary at the service's time comes first, before the plan; the occasion that is the
    service itself (made for check-in) stays out
  * several: events by time, a later service in, an undated occasion out, the groups that meet on their own line
  * over days: an occasion whose room keeps an end day is on each day it runs; one date alone is its own day
  * repeats: a group on its cycle (every week, every other week, the first Sunday), a skipped date left out
  * the wall: an invite-only occasion for the owner and the people it was shared with or on its roster, never
    another office login; a church-only one for every login that reads This Sunday
  * the page's read carries `events`; a read that fails is named and the rest still answers
"""
from __future__ import annotations

import os
import sys
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sunday_hub_fixture import BIZ, PEOPLE, church  # noqa: E402,F401
from test_chief_sunday_hub import NEXT, hubc, run  # noqa: E402,F401

import church_day_events as cde  # noqa: E402

ROOM = "c0000000-0000-4000-8000-0000000000e1"
DAY = date(2030, 1, 6)            # the coming service's day, a Sunday; the service is at 10:05am
FRIEND = "d0000000-0000-4000-8000-0000000000f1"


def _room(db, roles=None):
    db.t["custom_modules"] = [{"id": ROOM, "business_id": BIZ, "name": "Services & Events", "archetype": "event_roster",
                               "is_active": True, "archetype_params": {"roles": roles or []}}]
    db.t.setdefault("module_entries", [])


def _entry(db, title, when, **more):
    row = {"id": f"e-{len(db.t['module_entries']) + 1}", "business_id": BIZ, "module_id": ROOM, "status": "active",
           "data": {"title": title, "date": when, "location": "Fellowship hall", **more}}
    db.t["module_entries"].append(row)
    return row


def _group(db, name, meet_day=6, meet_time="18:00:00", **more):
    db.t["groups"].append({"id": f"g-{name}", "business_id": BIZ, "name": name, "kind": "small_group", "active": True,
                           "meet_day": meet_day, "meet_time": meet_time, "meet_every": 1, "meet_from": None,
                           "meet_nth": None, "meet_skips": [], **more})


def _church():
    return {"id": BIZ, "owner_id": "u-owner"}


def _titles(items):
    return [i["title"] for i in items]


# ─── No events ───────────────────────────────────────────────────────

def test_a_day_with_nothing_else_on_says_nothing_more(hubc):
    _room(hubc.db)
    assert cde.on_day(_church(), DAY, PEOPLE["owner"]) == []
    text = run("this_sunday")["result"]
    assert "On the church calendar" not in text and "Groups meeting" not in text
    hubc.db.t.pop("custom_modules")          # a church with no events room at all
    assert cde.on_day(_church(), DAY, PEOPLE["owner"]) == []


# ─── The call's shape ────────────────────────────────────────────────

def test_the_anniversary_comes_first_and_the_service_itself_stays_out(hubc):
    """The fourteenth call: the Church Anniversary at the service's own time, and an occasion made for check-in that
    is the service itself."""
    _room(hubc.db, roles=[{"id": "greet", "label": "Greeters", "needed": 2}])
    _entry(hubc.db, "Church Anniversary", "2030-01-06T10:05", type="event", _visibility="public")
    _entry(hubc.db, "Morning Worship", "2030-01-06T10:05", type="service", _visibility="private",
           _checkin_day="2030-01-06")
    out = run("this_sunday")
    assert not out.get("failed"), out
    lines = out["result"].splitlines()
    assert lines[1].startswith("On the church calendar that day: Church Anniversary, at 10:05am, the service's time "
                               "(still needs Greeters, 2 more). Say this first, before what the plan still needs")
    assert lines[2].startswith("1. The plan"), "before what's missing"
    assert "Morning Worship" not in out["result"]


# ─── Several ─────────────────────────────────────────────────────────

def test_several_events_by_time_and_the_groups_on_their_own_line(hubc):
    _room(hubc.db)
    _entry(hubc.db, "Baptism class", "2030-01-06T15:00", type="class")
    _entry(hubc.db, "Church Anniversary", "2030-01-06T10:05", type="event")
    _entry(hubc.db, "Evening Service", "2030-01-06T18:30", type="service")      # its own service, hours later
    _entry(hubc.db, "Planning the picnic", "", type="event")                     # no date yet: not on a day
    _entry(hubc.db, "Monday prayer", "2030-01-07T18:00", type="event")           # the next day
    _group(hubc.db, "Youth Night")
    _group(hubc.db, "Tuesday Moms Circle", meet_day=1)
    items = cde.on_day(_church(), DAY, PEOPLE["owner"])
    assert _titles(items) == ["Church Anniversary", "Baptism class", "Evening Service", "Youth Night"]
    assert [i["kind"] for i in items] == ["event", "event", "service", "group"]
    assert items[0]["with_service"] and not items[1]["with_service"]
    lines = run("this_sunday")["result"].splitlines()
    assert lines[1].startswith("On the church calendar that day: Church Anniversary, at 10:05am, the service's time; "
                               "Baptism class, at 3pm; Evening Service, at 6:30pm.")
    groups = next(i for i, ln in enumerate(lines) if ln.startswith("Groups meeting that day"))
    assert lines[groups] == "Groups meeting that day: Youth Night, at 6pm."
    assert groups > next(i for i, ln in enumerate(lines) if ln.startswith("1. The plan"))


def test_at_most_six_are_named(hubc):
    _room(hubc.db)
    for h in range(8):
        _entry(hubc.db, f"Workshop {h}", f"2030-01-06T{12 + h}:00", type="event")
    assert len(cde.on_day(_church(), DAY, PEOPLE["owner"])) == cde.MAX_ITEMS


# ─── Over days ───────────────────────────────────────────────────────

def test_an_event_over_days_is_on_each_of_them(hubc):
    _room(hubc.db)
    _entry(hubc.db, "Men's Retreat", "2030-01-04T18:00", type="event", end_date="2030-01-06")
    _entry(hubc.db, "Youth Lock-in", "2030-01-05T19:00", type="event")   # the stock room: one date, its own day
    items = cde.on_day(_church(), DAY, PEOPLE["owner"])
    assert _titles(items) == ["Men's Retreat"]
    assert items[0]["first_day"] == "2030-01-04" and items[0]["last_day"] == "2030-01-06"
    assert items[0]["time"] is None, "its start time is the first day's"
    assert cde.line(items) == "Men's Retreat, Fri Jan 4 to Sun Jan 6"
    assert _titles(cde.on_day(_church(), date(2030, 1, 7), PEOPLE["owner"])) == []
    assert _titles(cde.on_day(_church(), date(2030, 1, 5), PEOPLE["owner"])) == ["Youth Lock-in", "Men's Retreat"]


# ─── Repeats ─────────────────────────────────────────────────────────

def test_a_group_meets_on_its_own_cycle(hubc):
    _room(hubc.db)
    _group(hubc.db, "Every Sunday")
    _group(hubc.db, "Every other Sunday", meet_every=2, meet_from="2029-12-30")
    _group(hubc.db, "First Sundays", meet_every=4, meet_nth=1)
    _group(hubc.db, "Skipped today", meet_skips=["2030-01-06"])
    _group(hubc.db, "No time set", meet_time=None)
    # Every kind the table keeps, as the church calendar reads them (useChurchCalendar: every active group).
    _group(hubc.db, "Worship team rehearsal", kind="team")
    _group(hubc.db, "Membership class", kind="class", meet_time="09:00:00")
    assert _titles(cde.on_day(_church(), DAY, PEOPLE["owner"])) == [
        "Membership class", "Every Sunday", "First Sundays", "Worship team rehearsal"]
    assert _titles(cde.on_day(_church(), date(2030, 1, 13), PEOPLE["owner"])) == [
        "Membership class", "Every other Sunday", "Every Sunday", "Skipped today", "Worship team rehearsal"]


# ─── The wall ────────────────────────────────────────────────────────

def test_an_invite_only_event_keeps_its_wall(hubc, monkeypatch):
    import chief_serving_spots
    _room(hubc.db)
    _entry(hubc.db, "Leaders' lunch", "2030-01-06T12:30", type="event", _visibility="invite", _invited=[FRIEND])
    _entry(hubc.db, "Elders' meeting", "2030-01-06T13:30", type="event", _visibility="private")
    me = {"id": ""}
    monkeypatch.setattr(chief_serving_spots, "_my_id", lambda bid, user: me["id"])
    assert _titles(cde.on_day(_church(), DAY, PEOPLE["owner"])) == ["Leaders' lunch", "Elders' meeting"]
    assert _titles(cde.on_day(_church(), DAY, PEOPLE["planner"])) == ["Elders' meeting"], "not shared with them"
    me["id"] = FRIEND
    assert _titles(cde.on_day(_church(), DAY, PEOPLE["planner"])) == ["Leaders' lunch", "Elders' meeting"]
    me["id"] = "someone-on-its-roster"
    hubc.db.t["module_entries"][0]["data"]["signups"] = [{"contact_id": "someone-on-its-roster", "status": "yes"}]
    assert "Leaders' lunch" in _titles(cde.on_day(_church(), DAY, PEOPLE["planner"]))
    me["id"] = ""
    hubc.who_uid["uid"] = "u-planner"
    text = run("this_sunday")["result"]
    assert "Elders' meeting" in text and "Leaders' lunch" not in text


# ─── The page's read ─────────────────────────────────────────────────

def test_the_pages_read_carries_the_days_events_and_names_a_failed_read(hubc, monkeypatch):
    import sunday_summary
    _room(hubc.db)
    _entry(hubc.db, "Church Anniversary", "2030-01-06T10:05", type="event")
    s = sunday_summary.sunday_summary(NEXT, BIZ, PEOPLE["owner"])
    assert _titles(s["events"]) == ["Church Anniversary"] and s["unavailable"] == []

    def boom(*a, **k):
        raise RuntimeError("the church calendar couldn't be read")
    monkeypatch.setattr(cde, "on_day", boom)
    s = sunday_summary.sunday_summary(NEXT, BIZ, PEOPLE["owner"])
    assert s["events"] is None and s["unavailable"] == ["events"] and s["plan"] is not None
    assert "Didn't load just now: events." in run("this_sunday")["result"]


def test_a_failed_read_of_the_rooms_raises_rather_than_saying_nothing(hubc, monkeypatch):
    import sb_clients
    _room(hubc.db)
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: None if path.startswith("/module_entries") else real(path, **k))
    with pytest.raises(RuntimeError):
        cde.on_day(_church(), DAY, PEOPLE["owner"])


# ─── Keeping the answer short ────────────────────────────────────────

def test_a_coming_service_leaves_out_the_empty_after_step_and_a_past_one_keeps_it(hubc):
    """Before its day, "no sermon draft yet; no offering recorded" is true of every coming Sunday: on the
    fourteenth call it took a sentence of the answer the anniversary should have had."""
    assert "6. After" not in run("this_sunday")["result"]
    assert "6. After: " in run("this_sunday", day="2026-10-25")["result"]


def test_a_team_with_no_spots_that_day_says_nothing(hubc, monkeypatch):
    import sunday_summary
    real = sunday_summary.sunday_summary

    def with_an_empty_team(*a, **k):
        s = real(*a, **k)
        s["serving"]["teams"] = [*(s["serving"].get("teams") or []),
                                 {"name": "Nursery", "filled": 0, "asked": 0, "open": 0},
                                 {"name": "Parking", "filled": 0, "asked": 0, "open": 2}]
        return s
    monkeypatch.setattr(sunday_summary, "sunday_summary", with_an_empty_team)
    serving = next(ln for ln in run("this_sunday")["result"].splitlines() if ln.startswith("4. Serving"))
    assert "Nursery" not in serving and "Parking 0 yes, 0 asked, 2 open" in serving
