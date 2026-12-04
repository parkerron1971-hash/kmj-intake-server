"""Sunday plans, Church Savvy runs (sunday_split.py; mission M-16, Kevin's yes
to all seven suggestions, 2026-12-04).

Pins:
  * SUNDAY_SPLIT is off by default while it is built; owner opens it to the
    platform owner's login alone; on to every church; a typo reads as off;
    never without SUNDAY_HUB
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
    (None, "on", False, False), ("off", "on", False, False), ("owner", "on", True, False),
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
