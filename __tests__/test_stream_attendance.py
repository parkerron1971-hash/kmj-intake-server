""""I'm here" on a streamed service counts as online attendance, and the
room is named for the message (stream_attendance.py, mission M-14). Kevin,
2026-11-30: "'I'm here' on a streamed service counts as online attendance".

The relay's side runs through the real stream router on the stream tests'
database; the team's and the member's side run through the real Live room
routers on the live tests' database.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import date, datetime, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import sb_clients  # noqa: E402
import live_router  # noqa: E402
import stream_attendance as sa  # noqa: E402
import stream_relay_router as sr  # noqa: E402
import test_live as tl  # noqa: E402
import test_stream_relay as base  # noqa: E402
from test_live import ANA, BEN, ENTRY, ORIGIN, _go_live, _member, _team, db  # noqa: E402,F401
from test_stream_relay import BIZ, EDT, _app, _key, _start, ready  # noqa: E402,F401

OTHER_ENTRY = "99999999-9999-4999-8999-999999999999"
# The stream tests' database starts every stream on this day (its pinned clock).
STREAM_DAY = date(2026, 10, 18)


@pytest.fixture
def sdb(monkeypatch):
    """The stream router's database, with a church calendar and a plan."""
    d = base.DB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", d.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", d.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", d.patch)
    monkeypatch.setattr(live_router, "_tell_members_live", lambda biz, row: d.t.setdefault("told", []).append(dict(row)))
    monkeypatch.setattr(sr, "_church_tz", lambda biz: EDT)
    monkeypatch.setattr(sr, "_plan_names", lambda biz, when: {"title": "A Light Has Dawned"})
    monkeypatch.setattr(live_router, "occasions", lambda biz: [
        {"id": ENTRY, "title": "Sunday Worship", "when": STREAM_DAY.isoformat()},
        {"id": OTHER_ENTRY, "title": "Midweek", "when": "2026-10-21"}])
    monkeypatch.setenv("LIVE_FLOW", "on")
    sr._cache.clear()
    return d


# ─── the relay opens a live service ──────────────────────────────────


def test_a_streamed_service_is_tied_to_todays_service_and_named_for_the_message(sdb, ready):
    c = _app()
    _start(c, _key(c))
    live = sdb.t["live_sessions"][0]
    assert live["entry_id"] == ENTRY and live["title"] == "A Light Has Dawned"
    assert sdb.t["told"][0]["title"] == "A Light Has Dawned"       # the members' alert says what is on


def test_with_no_service_dated_today_it_is_tied_to_nothing(sdb, ready, monkeypatch):
    monkeypatch.setattr(live_router, "occasions", lambda biz: [{"id": OTHER_ENTRY, "title": "Midweek", "when": "2026-10-21"}])
    c = _app()
    _start(c, _key(c))
    live = sdb.t["live_sessions"][0]
    assert live.get("entry_id") is None and live["title"] == "A Light Has Dawned"


def test_with_two_services_dated_today_it_does_not_guess(sdb, ready, monkeypatch):
    monkeypatch.setattr(live_router, "occasions", lambda biz: [
        {"id": ENTRY, "title": "9 AM", "when": STREAM_DAY.isoformat()},
        {"id": OTHER_ENTRY, "title": "11 AM", "when": STREAM_DAY.isoformat()}])
    c = _app()
    _start(c, _key(c))
    assert sdb.t["live_sessions"][0].get("entry_id") is None


def test_with_no_name_in_the_plan_it_stays_live_now(sdb, ready, monkeypatch):
    monkeypatch.setattr(sr, "_plan_names", lambda biz, when: {})
    c = _app()
    _start(c, _key(c))
    live = sdb.t["live_sessions"][0]
    assert live["title"] == "Live now" and live["entry_id"] == ENTRY


@pytest.mark.parametrize("mode", ["off", "nonsense"])
def test_switched_off_the_live_service_opens_as_it_always_did(sdb, ready, monkeypatch, mode):
    monkeypatch.setenv("LIVE_FLOW", mode)
    c = _app()
    _start(c, _key(c))
    live = sdb.t["live_sessions"][0]
    assert live["title"] == "Live now" and live.get("entry_id") is None


def test_owner_mode_is_the_platform_owners_churches_only(sdb, ready, monkeypatch):
    import member_asks
    monkeypatch.setenv("LIVE_FLOW", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda biz: False)
    c = _app()
    _start(c, _key(c))
    assert sdb.t["live_sessions"][0]["title"] == "Live now"


@pytest.mark.parametrize("broken", ["calendar", "write", "plan", "clock"])
def test_nothing_here_ever_stops_a_stream_going_live(sdb, ready, monkeypatch, broken):
    def boom(*a, **k):
        raise RuntimeError("down")
    if broken == "calendar":
        monkeypatch.setattr(live_router, "occasions", lambda biz: None)
    elif broken == "write":
        sdb.fail[("PATCH", "live_sessions")] = 1
    elif broken == "plan":
        monkeypatch.setattr(sr, "_plan_names", boom)
    else:
        monkeypatch.setattr(sr, "_church_tz", boom)
    c = _app()
    r = _start(c, _key(c))
    assert r.status_code == 200
    live = sdb.t["live_sessions"][0]
    assert live["status"] == "live" and sdb.t["told"]              # live, and members are told, either way
    if broken in ("write", "plan", "clock"):
        assert live.get("entry_id") is None and live["title"] == "Live now"


def test_a_second_heartbeat_changes_nothing(sdb, ready, monkeypatch):
    c = _app()
    full = _key(c)
    _start(c, full)
    sdb.t["live_sessions"][0]["title"] = "The team renamed it"
    monkeypatch.setattr(sr, "_plan_names", lambda biz, when: {"title": "Something else"})
    _start(c, full)
    assert sdb.t["live_sessions"][0]["title"] == "The team renamed it" and len(sdb.t["told"]) == 1


# ─── pure ────────────────────────────────────────────────────────────


def test_a_title_a_person_typed_is_never_replaced(monkeypatch):
    monkeypatch.setenv("LIVE_FLOW", "on")
    monkeypatch.setattr(live_router, "occasions", lambda biz: [])
    wrote = []
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda path, body: wrote.append(body) or [body])
    row = {"id": "x", "title": "Easter Sunday", "entry_id": None}
    assert sa.dress(BIZ, row, datetime(2026, 12, 6, 11, tzinfo=EDT), "A Light Has Dawned") == row
    assert wrote == []


def test_which_occasion_is_todays(monkeypatch):
    day = date(2026, 12, 6)
    for got, want in (([{"id": "a", "when": "2026-12-06"}], "a"),
                      ([{"id": "a", "when": "2026-12-06T11:00"}], "a"),
                      ([{"id": "a", "when": "2026-12-06"}, {"id": "b", "when": "2026-12-06"}], ""),
                      ([{"id": "a", "when": "2026-12-07"}], ""), ([], ""), (None, None)):
        monkeypatch.setattr(live_router, "occasions", lambda biz, got=got: got)
        assert sa.occasion_on(BIZ, day) == want


# ─── the team ties it later, and earlier taps count ──────────────────


# `db` below is the Live room tests' own fixture (imported from test_live).


def _tie(t, sid, entry):
    return t.patch(f"/live/{sid}", json={"business_id": tl.BIZ, "entry_id": entry})


def test_tying_a_live_service_later_counts_everyone_who_already_tapped(db):
    t = _team()
    sid = _go_live(t, entry=None)
    _member().post("/my/live/here", headers=ORIGIN, follow_redirects=False)
    db.t["live_presence"].append({"session_id": sid, "contact_id": BEN, "business_id": tl.BIZ, "created_at": "z"})
    assert db.t["attendance"] == []                                 # tied to nothing: nobody was counted
    r = _tie(t, sid, ENTRY)
    assert r.status_code == 200 and r.json()["counted"] == 2 and r.json()["live"]["entry_id"] == ENTRY
    assert sorted((a["contact_id"], a["name"], a["method"], a["entry_id"]) for a in db.t["attendance"]) == sorted([
        (ANA, "Ana Rivers", "online", ENTRY), (BEN, "Ben Okafor", "online", ENTRY)])
    # and a tap after that counts once, as always
    _member().post("/my/live/here", headers=ORIGIN, follow_redirects=False)
    assert len(db.t["attendance"]) == 2


def test_someone_checked_in_at_the_door_is_not_counted_twice(db):
    t = _team()
    sid = _go_live(t, entry=None)
    _member().post("/my/live/here", headers=ORIGIN, follow_redirects=False)
    db.t["attendance"].append({"id": "a1", "business_id": tl.BIZ, "entry_id": ENTRY, "contact_id": ANA,
                               "name": "Ana Rivers", "method": "staff"})
    assert _tie(t, sid, ENTRY).json()["counted"] == 0
    assert [a["method"] for a in db.t["attendance"]] == ["staff"]


def test_tying_it_to_the_same_occasion_again_counts_nobody_again(db):
    t = _team()
    sid = _go_live(t, entry=None)
    _member().post("/my/live/here", headers=ORIGIN, follow_redirects=False)
    assert _tie(t, sid, ENTRY).json()["counted"] == 1
    again = _tie(t, sid, ENTRY).json()
    assert "counted" not in again and len(db.t["attendance"]) == 1


def test_an_empty_choice_unties_it_and_leaving_it_out_changes_nothing(db):
    t = _team()
    sid = _go_live(t)
    r = t.patch(f"/live/{sid}", json={"business_id": tl.BIZ, "chat_open": False})
    assert r.json()["live"]["entry_id"] == ENTRY and "counted" not in r.json()
    r = _tie(t, sid, "")
    assert r.status_code == 200 and r.json()["live"]["entry_id"] is None


def test_it_can_only_be_tied_to_the_churchs_own_occasion(db):
    t = _team()
    sid = _go_live(t, entry=None)
    r = _tie(t, sid, OTHER_ENTRY)
    assert r.status_code == 400 and "calendar" in r.json()["detail"]
    assert db.t["live_sessions"][0].get("entry_id") is None
    assert _tie(t, sid, "not-an-id").status_code in (400, 422)


def test_taps_that_cannot_be_read_are_said_not_counted_as_zero(db, monkeypatch):
    t = _team()
    sid = _go_live(t, entry=None)
    monkeypatch.setattr(live_router, "here", lambda biz, s: None)
    r = _tie(t, sid, ENTRY)
    assert r.status_code == 200 and r.json()["counted"] is None     # tied; the count is unknown, not 0
