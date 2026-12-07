"""Sunday plans, Church Savvy runs (sunday_split.py; mission M-16, Kevin's yes
to all seven suggestions, 2026-12-04).

Pins:
  * SUNDAY_SPLIT is on by default (pushed for every church, 2026-12-05);
    owner opens it to the platform owner's login alone; off to nobody; a
    typo reads as off; never without SUNDAY_HUB
  * /worship/status says `sunday_split` only to a login it is on for
  * GET /worship/live?service_id=… carries `plan_rev`, the plan's last
    change: a save through the plan route changes it on the very next poll,
    and so does the pastor opening the Sunday for live changes; a row written
    somewhere else is heard within REV_SECONDS
  * many booths polling read the row at most once every REV_SECONDS
  * another church's service, or a service taken out, has no revision; a
    failed read keeps the revision the booth already has
  * without service_id, or with the switch off, the poll answers exactly as
    before"""
from __future__ import annotations

import copy
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sb_clients  # noqa: E402
import sunday_live  # noqa: E402
import sunday_split  # noqa: E402
import worship_show as wsh  # noqa: E402
from sunday_hub_fixture import BIZ, PEOPLE, church  # noqa: E402,F401

S1 = "b0000000-0000-4000-8000-000000000001"
OTHER = "c0000000-0000-4000-8000-000000000009"
OTHER_BIZ = "99999999-9999-4999-8999-999999999999"
ITEMS = wsh.clean_items([
    {"id": "i1", "kind": "countdown", "title": "We start soon", "minutes": 5},
    {"id": "i2", "kind": "section", "title": "The Word"},
])


@pytest.fixture
def split(church, monkeypatch):
    church.app.include_router(sunday_live.router)
    monkeypatch.setenv("SUNDAY_SPLIT", "on")
    monkeypatch.setattr(sunday_split, "_REVS", {})
    church.db.t["worship_services"].append({"id": S1, "business_id": BIZ, "title": "Sunday service",
                                            "starts_at": "2026-12-06T16:05:00Z", "items": copy.deepcopy(ITEMS),
                                            "notes": "", "archived_at": None, "is_template": False,
                                            "kind": "service", "updated_at": "2026-12-04T10:00:00+00:00"})
    church.db.t["worship_services"].append({"id": OTHER, "business_id": OTHER_BIZ, "title": "Not yours",
                                            "items": [], "archived_at": None, "updated_at": "2026-12-01T00:00:00+00:00"})
    return church


def _poll(c, who="booth", sid=S1):
    params = {"business_id": BIZ}
    if sid:
        params["service_id"] = sid
    r = c.as_(who).get("/worship/live", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _row(c, sid=S1):
    return next(s for s in c.db.t["worship_services"] if s["id"] == sid)


# ─── the switch ───────────────────────────────────────────────────────

@pytest.mark.parametrize("value,hub,owner,other", [
    (None, "on", True, True), ("off", "on", False, False), ("owner", "on", True, False),
    ("on", "on", True, True), ("ON ", "on", True, True), ("onn", "on", False, False),
    ("on", "off", False, False)])
def test_the_switch(monkeypatch, value, hub, owner, other):
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", PEOPLE["owner"].email)
    monkeypatch.setenv("SUNDAY_HUB", hub)
    if value is None:
        monkeypatch.delenv("SUNDAY_SPLIT", raising=False)
    else:
        monkeypatch.setenv("SUNDAY_SPLIT", value)
    assert sunday_split.open_to(PEOPLE["owner"]) is owner
    assert sunday_split.open_to(PEOPLE["booth"]) is other


def test_status_says_it_only_where_it_is_on(split, monkeypatch):
    def status(who):
        return split.as_(who).get("/worship/status", params={"business_id": BIZ}).json()
    assert status("owner")["sunday_split"] is True and status("booth")["sunday_split"] is True
    monkeypatch.setenv("SUNDAY_SPLIT", "owner")
    assert status("owner")["sunday_split"] is True and "sunday_split" not in status("booth")
    monkeypatch.setenv("SUNDAY_SPLIT", "off")
    assert "sunday_split" not in status("owner")
    assert status("owner")["sunday_hub"] is True                    # the hub is untouched


# ─── the plan's revision on the live poll ─────────────────────────────

def test_off_or_without_a_service_the_poll_is_as_before(split, monkeypatch):
    assert set(_poll(split, sid=None)) == {"rev", "state"}
    monkeypatch.setenv("SUNDAY_SPLIT", "off")
    assert set(_poll(split)) == {"rev", "state"}


def test_a_save_reaches_the_next_poll(split):
    first = _poll(split)["plan_rev"]
    assert first and first.startswith("2026-12-04T10:00:00")
    items = copy.deepcopy(ITEMS)
    items.reverse()
    r = split.as_("owner").put(f"/worship/services/{S1}", json={"business_id": BIZ, "items": items})
    assert r.status_code == 200, r.text
    second = _poll(split)["plan_rev"]
    assert second and second != first                               # no wait for the cache
    assert second.split("|")[0] == _row(split)["updated_at"]
    assert _poll(split, who="owner")["plan_rev"] == second           # every reader, the same revision


def test_opening_the_sunday_for_live_changes_changes_it(split):
    before = _poll(split)["plan_rev"]
    r = split.as_("owner").put(f"/worship/services/{S1}/live-ok", json={"business_id": BIZ, "on": True})
    assert r.status_code == 200, r.text
    opened = _poll(split)["plan_rev"]
    assert opened != before and opened.split("|")[1] == _row(split)["live_ok_until"]
    split.as_("owner").put(f"/worship/services/{S1}/live-ok", json={"business_id": BIZ, "on": False})
    assert _poll(split)["plan_rev"].split("|")[1] == ""


def test_a_change_written_elsewhere_is_heard_within_rev_seconds(split, monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(sunday_split.time, "monotonic", lambda: clock["t"])
    first = _poll(split)["plan_rev"]
    _row(split)["updated_at"] = "2026-12-04T10:05:00+00:00"          # another copy of the server saved it
    clock["t"] += sunday_split.REV_SECONDS / 2
    assert _poll(split)["plan_rev"] == first                          # read a moment ago
    clock["t"] += sunday_split.REV_SECONDS
    assert _poll(split)["plan_rev"].startswith("2026-12-04T10:05:00")


def test_many_booths_read_the_row_once_per_window(split, monkeypatch):
    clock = {"t": 50.0}
    monkeypatch.setattr(sunday_split.time, "monotonic", lambda: clock["t"])
    reads = []
    real = sb_clients.sb_get_as_service

    def counting(path, **kw):
        if path.startswith("/worship_services?id=eq."):
            reads.append(path)
        return real(path, **kw)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", counting)
    for who in ("booth", "streamer", "owner", "booth", "booth"):
        _poll(split, who=who)
    assert len(reads) == 1
    clock["t"] += sunday_split.REV_SECONDS + 0.1
    _poll(split)
    assert len(reads) == 2


def test_another_churchs_service_or_one_taken_out_has_none(split):
    assert _poll(split, sid=OTHER)["plan_rev"] is None
    r = split.as_("owner").delete(f"/worship/services/{S1}", params={"business_id": BIZ})
    assert r.status_code == 200, r.text
    assert _poll(split)["plan_rev"] is None


def test_a_failed_read_keeps_what_the_booth_has(split, monkeypatch):
    clock = {"t": 10.0}
    monkeypatch.setattr(sunday_split.time, "monotonic", lambda: clock["t"])
    have = _poll(split)["plan_rev"]
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **kw: None if path.startswith("/worship_services?id=eq.") else real(path, **kw))
    clock["t"] += sunday_split.REV_SECONDS + 1
    assert _poll(split)["plan_rev"] == have


def test_a_bad_service_id_is_refused(split):
    r = split.as_("booth").get("/worship/live", params={"business_id": BIZ, "service_id": "not-an-id"})
    assert r.status_code == 400


def test_an_old_row_has_no_revision():
    assert sunday_split.rev_of({}) is None
    assert sunday_split.rev_of({"updated_at": None, "live_ok_until": None}) is None
    assert sunday_split.rev_of({"updated_at": "x"}) == "x|"


# ─── one copy of the plan (M-16 must-fix 1) ───────────────────────────

def _save(c, who="owner", **body):
    return c.as_(who).put(f"/worship/services/{S1}", json={"business_id": BIZ, **body})


def test_a_save_from_the_copy_in_hand_goes_in_and_says_the_new_copy(split):
    base = _row(split)["updated_at"]
    items = copy.deepcopy(ITEMS)
    items.reverse()
    r = _save(split, items=items, if_updated_at=base)
    assert r.status_code == 200, r.text
    assert r.json()["service"]["updated_at"] == _row(split)["updated_at"] != base


def test_a_save_from_an_old_copy_is_refused_and_writes_nothing(split):
    old = _row(split)["updated_at"]
    assert _save(split, title="Moved by the pastor", if_updated_at=old).status_code == 200
    items = copy.deepcopy(ITEMS)
    items.reverse()
    r = _save(split, items=items, if_updated_at=old)                 # Monday's copy, saved on Friday
    assert r.status_code == 409 and "changed somewhere else" in r.json()["detail"]
    assert [i["id"] for i in _row(split)["items"]] == ["i1", "i2"]   # the other change is kept
    assert _row(split)["title"] == "Moved by the pastor"


def test_the_same_moment_written_another_way_is_the_same_copy(split):
    z = _row(split)["updated_at"].replace("+00:00", "Z")
    assert _save(split, title="Same copy", if_updated_at=z).status_code == 200


def test_a_page_that_doesnt_say_its_copy_saves_as_before(split):
    _save(split, title="Changed elsewhere")
    assert _save(split, title="Older page").status_code == 200


def test_two_saves_at_once_only_the_current_copy_writes(split, monkeypatch):
    real = sb_clients.sb_patch_as_service

    def someone_saved_first(path, fields, *a, **k):
        if path.startswith("/worship_services?") and "updated_at=eq." in path:
            _row(split)["updated_at"] = "2026-12-04T10:00:01+00:00"  # landed between the read and the write
        return real(path, fields, *a, **k)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", someone_saved_first)
    r = _save(split, title="Mine", if_updated_at=_row(split)["updated_at"])
    assert r.status_code == 409
    assert _row(split)["title"] == "Sunday service"


# ─── slides only, in the week (M-16 decision 8) ───────────────────────

WEEK = wsh.clean_items([
    {"id": "i1", "kind": "countdown", "title": "We start soon", "minutes": 5},
    {"id": "i2", "kind": "section", "title": "The Word"},
    {"id": "i3", "kind": "text", "title": "Welcome", "who": "Pastor", "minutes": 3,
     "slides": [{"kicker": "", "text": "Welcome home"}]},
    {"id": "i4", "kind": "announcement", "title": "Picnic", "body": "After service", "minutes": 1},
])


@pytest.fixture
def week(split):
    _row(split)["items"] = copy.deepcopy(WEEK)
    return split


def _with(change):
    items = copy.deepcopy(WEEK)
    change(items)
    return items


def test_media_builds_the_slides_in_the_week(week):
    def words(items):
        items[2]["slides"] = [{"kicker": "", "text": "Welcome home, church"}, {"kicker": "", "text": "Take a seat"}]
    r = _save(week, "booth", items=_with(words))
    assert r.status_code == 200, r.text
    assert len(_row(week)["items"][2]["slides"]) == 2


def test_a_page_that_sends_the_name_and_time_back_unchanged_still_saves_the_slides(week):
    def words(items):
        items[2]["slides"] = [{"kicker": "", "text": "Hello"}]
    row = _row(week)
    r = _save(week, "booth", items=_with(words), title=row["title"], starts_at=row["starts_at"].replace("+00:00", "Z"))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("what,change", [
    ("moving an item", lambda items: items.reverse()),
    ("adding an item", lambda items: items.append({"id": "i9", "kind": "section", "title": "New"})),
    ("taking one out", lambda items: items.pop(3)),
    ("who's on it", lambda items: items[2].update(who="Someone else")),
    ("how long", lambda items: items[2].update(minutes=10)),
    ("its notes", lambda items: items[2].update(notes="Bring the mic")),
    ("a section's name", lambda items: items[1].update(title="The Message")),
    ("an announcement's words", lambda items: items[3].update(body="Cancelled")),
])
def test_in_the_week_the_order_and_the_plans_details_stay_the_planners(week, what, change):
    items = wsh.clean_items(_with(change))
    r = _save(week, "booth", items=items)
    assert r.status_code == 403, what
    assert r.json()["detail"] == sunday_live.SLIDES_ONLY
    assert [i["id"] for i in _row(week)["items"]] == ["i1", "i2", "i3", "i4"]


def test_in_the_week_media_doesnt_rename_or_move_the_sunday(week):
    r = _save(week, "booth", title="Renamed")
    assert r.status_code == 403 and r.json()["detail"] == sunday_live.SLIDES_ONLY


def test_on_a_sunday_the_pastor_opened_media_may_change_the_order_as_before(week):
    # Opening a Sunday lasts until its day ends on the church's clock, so the
    # service has to be on the real clock's day: the fixture's fixed date
    # passed on 2026-12-07 and turned this test red from then on.
    _row(week)["starts_at"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert week.as_("owner").put(f"/worship/services/{S1}/live-ok", json={"business_id": BIZ, "on": True}).status_code == 200
    items = copy.deepcopy(WEEK)
    items.reverse()
    assert _save(week, "booth", items=items).status_code == 200


def test_with_the_split_off_media_still_saves_nothing_in_the_week(week, monkeypatch):
    monkeypatch.setenv("SUNDAY_SPLIT", "off")
    def words(items):
        items[2]["slides"] = [{"kicker": "", "text": "Hello"}]
    r = _save(week, "booth", items=_with(words))
    assert r.status_code == 403 and r.json()["detail"] == sunday_live.NOT_OPENED


def test_the_planner_still_changes_everything_in_the_week(week):
    items = copy.deepcopy(WEEK)
    items.reverse()
    assert _save(week, "planner", items=items).status_code == 200


def test_the_services_list_says_who_builds_the_slides_only(week, monkeypatch):
    def listing(who):
        r = week.as_(who).get("/worship/services", params={"business_id": BIZ})
        assert r.status_code == 200, r.text
        return r.json()
    assert listing("booth").get("can_slides") is True                 # media & tech, in the week
    assert "can_slides" not in listing("planner")                    # the planner writes the whole plan
    assert "can_slides" not in listing("worship")                    # a team leader has their own scope
    monkeypatch.setenv("SUNDAY_SPLIT", "off")
    assert "can_slides" not in listing("booth")                      # off: today's answer
