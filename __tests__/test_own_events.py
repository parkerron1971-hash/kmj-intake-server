"""A login's own timed events (own_events.py, OWN_EVENTS): Chief's add, move and cancel on the business's own clock,
daylight saving, no end time, two at once, a likely duplicate, the wall between logins, the switch and the read.

The store below answers the module's real PostgREST paths (its filters are parsed, not matched), so a query that
dropped its login filter would show another login's rows here too. Made-up ids and titles only."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import own_events as oe

ET = ZoneInfo("America/New_York")
BIZ = {"id": "biz-one", "name": "Made-up Church"}
ME, YOU = "login-me", "login-you"
NOW = datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc)        # Monday, December 7, 3:00 PM on the church's clock


class Store:
    """own_events and tasks, behind the three service-role calls the module makes."""

    def __init__(self):
        self.rows, self.tasks, self.writes, self.n = [], [], [], 0
        self.businesses, self.businesses_fail = [], False

    @staticmethod
    def _filters(path):
        table, _, query = path.lstrip("/").partition("?")
        out = []
        for part in query.split("&"):
            key, _, val = part.partition("=")
            if key in ("select", "order", "limit"):
                continue
            op, _, arg = val.partition(".")
            out.append((key, op, unquote(arg)))
        return table, out

    @staticmethod
    def _keeps(row, filters):
        for key, op, arg in filters:
            v = row.get(key)
            if op == "eq" and str(v) != arg:
                return False
            if op == "neq" and str(v) == arg:
                return False
            if op == "is" and arg == "null" and v is not None:
                return False
            if op in ("gte", "lt"):
                at, lim = oe._ts(v), oe._ts(arg)
                if (op == "gte" and at < lim) or (op == "lt" and at >= lim):
                    return False
        return True

    def get(self, path, redact=False):
        table, f = self._filters(path)
        if table == "businesses":
            # The switch's own reads (reach_social.church_answer, owner_answer): None is sb_clients' failed read.
            return None if self.businesses_fail else [dict(r) for r in self.businesses if self._keeps(r, f)]
        rows = self.rows if table == "own_events" else self.tasks if table == "tasks" else []
        got = [dict(r) for r in rows if self._keeps(r, f)]
        return sorted(got, key=lambda r: str(r.get("starts_at") or "")) if table == "own_events" else got

    def post(self, path, body, prefer=None, redact=False):
        self.n += 1
        row = {"id": f"ev-{self.n}", "cancelled_at": None, **body}
        self.rows.append(row)
        self.writes.append(("post", body))
        return [dict(row)]

    def patch(self, path, body, redact=False):
        table, f = self._filters(path)
        hit = [r for r in (self.tasks if table == "tasks" else self.rows) if self._keeps(r, f)]
        for r in hit:
            r.update(body)
        self.writes.append(("patch", body))
        return [dict(r) for r in hit]


@pytest.fixture
def store(monkeypatch):
    s = Store()
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", s.get)
    monkeypatch.setattr(oe.sb_clients, "sb_post_as_service", s.post)
    monkeypatch.setattr(oe.sb_clients, "sb_patch_as_service", s.patch)
    monkeypatch.setattr(oe, "zone_of", lambda biz: ET)
    monkeypatch.setenv("OWN_EVENTS", "on")
    # BIZ is a church (its made-up id isn't one the server would read, so it is said here); every other business
    # goes through the real rule, reach_social.church_answer reading the store's businesses. Nothing kept between tests.
    import member_asks
    import reach_social
    monkeypatch.setattr(reach_social, "_CHURCH", {})
    monkeypatch.setattr(member_asks, "_OWNER_CACHE", {})
    real_church_here = reach_social.church_here
    monkeypatch.setattr(reach_social, "church_here", lambda bid: str(bid) == BIZ["id"] or real_church_here(bid))
    s.owned = {}
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: s.owned.get(str(bid), False))
    import chief_duties
    import chief_of_staff
    s.who = ME
    monkeypatch.setattr(chief_duties, "_turn_user", lambda: s.who)
    s.taint = 0
    monkeypatch.setattr(chief_of_staff, "untrusted_taint", lambda: s.taint)
    return s


def run(atype, now=NOW, **action):
    return oe._run(atype, BIZ, action, now)


def mine(store, who=ME):
    return [r for r in store.rows if r["user_id"] == who and r["cancelled_at"] is None]


# ─── The switch ───────────────────────────────────────────────────────

def test_unset_is_on_and_a_value_it_doesnt_know_is_off(monkeypatch):
    """Kevin, 2026-12-08: "push the calendar to every church". Unset or blank is on, so the rollback is
    OWN_EVENTS=owner or OWN_EVENTS=off."""
    monkeypatch.delenv("OWN_EVENTS", raising=False)
    assert oe.mode() == "on"
    for raw, want in (("", "on"), ("off", "off"), (" ON ", "on"), ("owner", "owner"), ("nonsense", "off")):
        monkeypatch.setenv("OWN_EVENTS", raw)
        assert oe.mode() == want, raw


def test_off_is_silent(store, monkeypatch):
    monkeypatch.setenv("OWN_EVENTS", "off")
    assert oe.mode() == "off" and oe.open_for("biz-one") is False and oe.open_here("biz-one") is False
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert out["failed"] and oe.NOT_ON in out["result"] and out["label"]
    assert store.writes == []
    assert oe.turn_line(BIZ, ME) == ""
    with pytest.raises(HTTPException) as e:
        asyncio.run(oe.read_mine("biz-one", "2026-12-07T00:00:00Z", "2026-12-14T00:00:00Z",
                                 user_session=SimpleNamespace(user=SimpleNamespace(id=ME)), _biz=BIZ))
    assert e.value.status_code == 404


def test_owner_mode_is_the_platform_owners_businesses(monkeypatch):
    import member_asks
    monkeypatch.setenv("OWN_EVENTS", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == "kevins")
    assert oe.open_for("kevins") is True and oe.open_for("someone-else") is False
    monkeypatch.setenv("OWN_EVENTS", "nonsense")
    assert oe.mode() == "off"


# Made-up businesses: a church and a business that isn't one, for the platform owner and for someone else.
KEVINS = {"id": "0b1c2d3e-4f50-4a61-8b72-c3d4e5f60718", "name": "A made-up church the platform owner owns",
          "type": "church"}
OTHER = {"id": "1c2d3e4f-5061-4b72-8c83-d4e5f6071829", "name": "Someone else's made-up church", "type": "church"}
KEVINS_SHOP = {"id": "2d3e4f50-6172-4c83-9d94-e5f607182930", "name": "A made-up shop the platform owner owns",
               "type": "barbershop"}
OTHERS_SHOP = {"id": "3e4f5061-7283-4d94-8ea5-f60718293041", "name": "Someone else's made-up shop",
               "type": "barbershop"}
OWNED = {KEVINS["id"]: True, KEVINS_SHOP["id"]: True, OTHER["id"]: False, OTHERS_SHOP["id"]: False}


@pytest.fixture
def at_launch(store, monkeypatch):
    """Unset (on), with the four businesses in the store and the platform owner's answer per business."""
    monkeypatch.delenv("OWN_EVENTS", raising=False)
    store.businesses = [{"id": b["id"], "type": b["type"]} for b in (KEVINS, OTHER, KEVINS_SHOP, OTHERS_SHOP)]
    store.owned = dict(OWNED)
    return store


@pytest.fixture
def at_owner(at_launch, monkeypatch):
    """OWN_EVENTS=owner (the rollback, and the default before the launch), the platform owner's answer kept."""
    import time as _time
    import member_asks
    monkeypatch.setenv("OWN_EVENTS", "owner")
    monkeypatch.setattr(member_asks, "_OWNER_CACHE", {bid: (_time.monotonic(), yes) for bid, yes in OWNED.items()})
    return at_launch


def _read(biz, who=ME):
    return asyncio.run(oe.read_mine(biz["id"], "2026-12-07T00:00:00Z", "2026-12-14T00:00:00Z",
                                    user_session=SimpleNamespace(user=SimpleNamespace(id=who)), _biz=biz))


def _add(biz, title="Staff meeting"):
    return oe._run("add_my_event", biz, {"title": title, "day": "2026-12-08", "time": "7 PM"}, NOW)


def _is_open(biz, store):
    """Everything the switch decides, at one business: the verbs Chief is given and offered, the write, the app's
    read and What's New."""
    import chief_of_staff as cos
    import chief_truth
    import platform_updates
    on = oe.open_for(biz["id"])
    oe.turn_begins()
    line = oe.turn_line(biz, ME)
    offered = [not chief_truth._switched_off(cos.ACTION_HANDLERS[v], biz["id"]) for v in oe.VERBS]
    before = len(store.writes)
    out = _add(biz)
    try:
        read = _read(biz)["events"]
    except HTTPException as e:
        read = e.status_code
    news = platform_updates.switch_on("own_events", biz["id"])
    return {"on": on, "line": '"type":"add_my_event"' in line, "offered": offered, "wrote": len(store.writes) > before,
            "refused": bool(out.get("failed")) and oe.NOT_ON in out["result"], "read": read, "news": news}


def test_a_church_the_platform_owner_doesnt_own_is_on(at_launch):
    got = _is_open(OTHER, at_launch)
    assert got["on"] and got["line"] and all(got["offered"]) and got["wrote"] and not got["refused"]
    assert [e["title"] for e in got["read"]] == ["Staff meeting"] and got["news"]


def test_the_platform_owners_church_and_his_business_that_isnt_one_are_on(at_launch):
    for biz in (KEVINS, KEVINS_SHOP):
        got = _is_open(biz, at_launch)
        assert got["on"] and got["line"] and all(got["offered"]) and got["wrote"], biz["name"]
        assert [e["title"] for e in got["read"]] == ["Staff meeting"] and got["news"], biz["name"]


def test_someone_elses_business_that_isnt_a_church_stays_off(at_launch):
    got = _is_open(OTHERS_SHOP, at_launch)
    assert not got["on"] and not got["line"] and not any(got["offered"])
    assert got["refused"] and not got["wrote"] and got["read"] == 404 and not got["news"]


def test_owner_mode_is_the_platform_owners_businesses_only(at_owner):
    for biz, want in ((KEVINS, True), (KEVINS_SHOP, True), (OTHER, False), (OTHERS_SHOP, False)):
        got = _is_open(biz, at_owner)
        assert got["on"] is want and got["line"] is want and all(o is want for o in got["offered"]), biz["name"]
        assert got["wrote"] is want and got["news"] is want, biz["name"]
        assert (got["read"] == 404) is (not want), biz["name"]


def test_off_still_turns_it_all_off_everywhere(at_launch, monkeypatch):
    monkeypatch.setenv("OWN_EVENTS", "off")
    for biz in (KEVINS, OTHER, KEVINS_SHOP, OTHERS_SHOP):
        got = _is_open(biz, at_launch)
        assert not got["on"] and not got["line"] and not any(got["offered"]), biz["name"]
        assert got["refused"] and got["read"] == 404 and not got["news"], biz["name"]
    assert at_launch.writes == []


def test_at_a_church_one_login_never_sees_anothers(at_launch):
    at_launch.who = YOU
    _add(OTHER, "Their meeting")
    at_launch.who = ME
    _add(OTHER, "My meeting")
    assert [e["title"] for e in _read(OTHER, ME)["events"]] == ["My meeting"]
    assert [e["title"] for e in _read(OTHER, YOU)["events"]] == ["Their meeting"]
    assert "Their meeting" not in oe.ahead(OTHER, ME, NOW)
    assert oe._run("cancel_my_event", OTHER, {"event": "Their meeting"}, NOW)["failed"]
    assert oe._run("move_my_event", OTHER, {"event": "Their meeting", "time": "8 PM"}, NOW)["failed"]
    assert len(mine(at_launch, YOU)) == 1 and mine(at_launch, YOU)[0]["starts_at"] == mine(at_launch, ME)[0]["starts_at"]


def test_a_read_that_fails_is_a_503_on_the_read_and_a_no_before_a_write(at_launch, monkeypatch):
    """The app keeps a 404's empty list without a word (useChurchCalendar: 'not-theirs'); a 503 says "your own
    events" didn't load, with Retry. So a failed read of whether it's on is never a 404, and never a write."""
    import member_asks
    at_launch.businesses_fail = True
    monkeypatch.setattr(member_asks, "_OWNER_CACHE", {})
    assert oe.open_for(OTHER["id"]) is False and oe.open_answer(OTHER["id"]) is None
    with pytest.raises(HTTPException) as e:
        _read(OTHER)
    assert e.value.status_code == 503 and e.value.detail == oe.CANT_TELL
    assert _add(OTHER)["failed"] and at_launch.writes == []
    assert oe.turn_line(OTHER, ME) == ""
    # Off is off, read or no read.
    monkeypatch.setenv("OWN_EVENTS", "off")
    with pytest.raises(HTTPException) as e:
        _read(OTHER)
    assert e.value.status_code == 404
    # The read works again: the church is on, and nothing failed was kept.
    monkeypatch.delenv("OWN_EVENTS", raising=False)
    at_launch.businesses_fail = False
    assert oe.open_answer(OTHER["id"]) is True and _read(OTHER)["events"] == []


def test_the_read_route_asks_once_more_after_a_no_that_was_a_failed_read(at_launch, monkeypatch):
    import reach_social
    calls = {"n": 0}
    real = reach_social.church_answer

    def first_fails(bid):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(bid)
    monkeypatch.setattr(reach_social, "church_answer", first_fails)
    assert [e["title"] for e in _read(OTHER)["events"]] == []          # asked again: a church, so it's on


def test_the_answer_check_backs_the_verbs_for_the_whole_turn_without_a_read(at_launch, monkeypatch):
    """open_here never reads. A church nobody has asked about yet isn't offered on a guess; once this turn's line
    gave Chief the verbs, they stay backed for the turn even when the kept answer has gone."""
    import chief_of_staff as cos
    import chief_truth
    import reach_social
    handler = cos.ACTION_HANDLERS["add_my_event"]
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda *a, **k: pytest.fail("open_here read"))
    oe.turn_begins()
    assert oe.open_here(OTHER["id"]) is False                           # nothing kept, no line yet: not offered
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", at_launch.get)
    assert '"type":"add_my_event"' in oe.turn_line(OTHER, ME)
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda *a, **k: pytest.fail("open_here read"))
    assert oe.open_here(OTHER["id"]) is True and not chief_truth._switched_off(handler, OTHER["id"])
    monkeypatch.setattr(reach_social, "_CHURCH", {})                   # the kept answer gone mid-turn
    assert oe.open_here(OTHER["id"]) is True
    assert oe.open_here(OTHERS_SHOP["id"]) is False                    # only the business the line was for
    oe.turn_begins()                                                    # a new turn: the kept answers only
    assert oe.open_here(OTHER["id"]) is False
    reach_social._CHURCH[OTHER["id"]] = (__import__("time").monotonic(), True)
    assert oe.open_here(OTHER["id"]) is True
    monkeypatch.setenv("OWN_EVENTS", "owner")
    assert oe.open_here(OTHER["id"]) is False                           # owner: a church isn't enough


# ─── The clock ────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,want", [("19:00", (19, 0)), ("7 PM", (19, 0)), ("7:30pm", (19, 30)),
                                      ("07:00:00", (7, 0)), ("12 AM", (0, 0)), ("12 p.m.", (12, 0)),
                                      ("noon", (12, 0)), ("midnight", (0, 0))])
def test_clock_words(raw, want):
    t = oe.clock_of(raw)
    assert (t.hour, t.minute) == want


@pytest.mark.parametrize("raw", ["25:00", "13 PM", "7:75", "seven", "", None])
def test_not_a_clock(raw):
    assert oe.clock_of(raw) is None


def test_add_with_no_end_says_the_day_and_time_back(store):
    out = run("add_my_event", title="Staff meeting", day="tomorrow", time="7 PM")
    assert not out.get("failed"), out
    row, = mine(store)
    assert oe._ts(row["starts_at"]) == datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)   # 7 PM EST
    assert row["ends_at"] is None and row["user_id"] == ME and row["business_id"] == "biz-one"
    assert "Tuesday, December 8 at 7:00 PM" in out["result"] and "Tuesday, December 8 at 7:00 PM" in out["label"]
    assert "Only you see it" in out["result"] and out["nav"] == oe.NAV and out["event_id"] == row["id"]


def test_tomorrow_is_the_churchs_tomorrow_not_utcs(store):
    late = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)          # Monday 10 PM on the church's clock
    run("add_my_event", now=late, title="Staff meeting", day="tomorrow", time="7 PM")
    assert oe._ts(mine(store)[0]["starts_at"]).astimezone(ET).date().isoformat() == "2026-12-08"


def test_the_clocks_go_forward_a_skipped_time_is_an_hour_later_and_said(store):
    out = run("add_my_event", now=datetime(2027, 3, 1, tzinfo=timezone.utc),
              title="Early prayer", day="2027-03-14", time="2:30 AM")
    row, = mine(store)
    assert oe._ts(row["starts_at"]) == datetime(2027, 3, 14, 7, 30, tzinfo=timezone.utc)  # 3:30 AM EDT
    assert "doesn't happen that day" in out["result"] and "3:30 AM" in out["result"]


def test_the_clocks_go_back_a_time_that_happens_twice_is_the_first(store):
    run("add_my_event", now=datetime(2027, 11, 1, tzinfo=timezone.utc),
        title="Early prayer", day="2027-11-07", time="1:30 AM")
    assert oe._ts(mine(store)[0]["starts_at"]) == datetime(2027, 11, 7, 5, 30, tzinfo=timezone.utc)  # EDT


def test_seven_pm_stays_seven_pm_across_the_change(store):
    before = datetime(2027, 3, 1, tzinfo=timezone.utc)
    run("add_my_event", now=before, title="Board", day="2027-03-13", time="7 PM")
    run("add_my_event", now=before, title="Elders", day="2027-03-15", time="7 PM")
    a, b = (oe._ts(r["starts_at"]) for r in mine(store))
    assert a.hour == 0 and b.hour == 23                               # EST then EDT in UTC
    assert a.astimezone(ET).hour == b.astimezone(ET).hour == 19


def test_an_end_time_and_minutes(store):
    out = run("add_my_event", title="Budget review", day="2026-12-08", time="7 PM", end_time="8:30 PM")
    assert "Tuesday, December 8 from 7:00 to 8:30 PM" in out["result"]
    run("add_my_event", title="Late call", day="2026-12-09", time="10 PM", end_time="1 AM")   # past midnight
    late = mine(store)[1]
    assert oe._ts(late["ends_at"]) - oe._ts(late["starts_at"]) == oe.timedelta(hours=3)
    assert run("add_my_event", title="Retreat", day="2026-12-10", time="9 AM", minutes=3000)["failed"]


def test_refusals_write_nothing(store):
    assert "already passed" in run("add_my_event", title="Staff meeting", day="2026-12-07", time="9 AM")["result"]
    assert run("add_my_event", title="", day="2026-12-08", time="7 PM")["failed"]
    assert run("add_my_event", title="Staff meeting", day="next-ish", time="7 PM")["failed"]
    assert run("add_my_event", title="Staff meeting", day="2026-12-08")["failed"]
    assert store.writes == []


def test_a_clock_that_cant_be_read_refuses(store, monkeypatch):
    monkeypatch.setattr(oe, "zone_of", lambda biz: None)
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert out["failed"] and "guessed clock" in out["result"] and store.writes == []


def test_unattended_and_tainted_turns_write_nothing(store):
    assert run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM", _unattended=True)["failed"]
    store.taint = 1
    held = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert held["failed"] and held["needs_confirmation"] and store.writes == []
    store.who = ""
    store.taint = 0
    assert "signed in" in run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")["result"]


# ─── Two at once, and a likely duplicate ──────────────────────────────

def test_two_at_once_are_both_kept_and_the_second_says_so(store):
    run("add_my_event", title="Budget review", day="2026-12-08", time="7 PM", end_time="8 PM")
    out = run("add_my_event", title="Call with the treasurer", day="2026-12-08", time="7:30 PM")
    assert len(mine(store)) == 2
    assert "same time as your “Budget review” (7:00 PM)" in out["result"]


def test_with_no_end_it_counts_as_an_hour(store):
    run("add_my_event", title="Budget review", day="2026-12-08", time="7 PM")
    assert "same time" in run("add_my_event", title="Call", day="2026-12-08", time="7:45 PM")["result"]
    at_eight = run("add_my_event", title="Visit", day="2026-12-08", time="8 PM")["result"]
    assert "“Budget review”" not in at_eight and "same time as your “Call” (7:45 PM)" in at_eight


def test_the_very_same_event_is_not_added_twice(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    again = run("add_my_event", title="staff meeting", day="2026-12-08", time="19:00")
    assert len(mine(store)) == 1 and "Nothing new was added" in again["result"] and not again.get("failed")


def test_a_likely_duplicate_among_their_events_and_tasks(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="10 AM")
    store.tasks.append({"id": "t1", "business_id": "biz-one", "title": "Staff meeting, 7:00 PM",
                        "due_date": "2026-12-08", "status": "todo"})
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "You already have “Staff meeting” at 10:00 AM that day" in out["result"]
    assert "Your tasks also have “Staff meeting, 7:00 PM” due that day" in out["result"]
    assert len(mine(store)) == 2                                     # warned, still added
    assert store.tasks[0]["status"] == "todo"                        # the task is never touched


def test_unlike_names_and_done_tasks_say_nothing(store):
    run("add_my_event", title="Budget review", day="2026-12-08", time="10 AM")
    store.tasks.append({"id": "t1", "business_id": "biz-one", "title": "Staff meeting", "due_date": "2026-12-08",
                        "status": "done"})
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "may be the same" not in out["result"] and "same time" not in out["result"]


@pytest.mark.parametrize("a,b,want", [("Staff meeting, 10:00 AM", "staff meeting", True),
                                      ("Staff mtg", "Staff meeting", True),      # only a warning: worth it
                                      ("Staff lunch", "Staff meeting", False),
                                      ("Elders meeting", "Meeting with the elders", True),
                                      ("Staff meeting", "Budget review", False),
                                      ("", "Staff meeting", False)])
def test_alike(a, b, want):
    assert oe.alike(a, b) is want


# ─── Move and cancel ──────────────────────────────────────────────────

def test_move_keeps_its_length_and_says_where_it_was(store):
    run("add_my_event", title="Budget review", day="2026-12-08", time="7 PM", end_time="8:30 PM")
    out = run("move_my_event", event="budget review", day="2026-12-09", time="2 PM")
    assert not out.get("failed"), out
    row, = mine(store)
    assert oe._ts(row["starts_at"]) == datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc)
    assert oe._ts(row["ends_at"]) == datetime(2026, 12, 9, 20, 30, tzinfo=timezone.utc)
    assert "Wednesday, December 9 from 2:00 to 3:30 PM" in out["result"]
    assert "It was Tuesday, December 8 at 7:00 PM." in out["result"]


def test_move_only_the_time_keeps_the_day(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    run("move_my_event", event="Staff meeting", time="6 PM")
    assert oe._ts(mine(store)[0]["starts_at"]).astimezone(ET).isoformat().startswith("2026-12-08T18:00")
    assert run("move_my_event", event="Staff meeting")["failed"]


def test_cancel_keeps_the_row_and_its_line_goes(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    out = run("cancel_my_event", event="Staff meeting")
    assert "Took off your calendar: Staff meeting, Tuesday, December 8 at 7:00 PM" in out["result"]
    assert len(store.rows) == 1 and store.rows[0]["cancelled_at"]
    assert mine(store) == [] and oe.ahead(BIZ, ME, NOW) == ""
    assert run("cancel_my_event", event="Staff meeting")["failed"]   # nothing left by that name


def test_two_that_fit_asks_which_and_changes_nothing(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Staff meeting", day="2026-12-15", time="7 PM")
    store.writes.clear()
    out = run("cancel_my_event", event="Staff meeting")
    assert out["failed"] and "say which one" in out["result"] and store.writes == []
    assert not run("cancel_my_event", event="Staff meeting", day="2026-12-15").get("failed")
    assert [oe._ts(r["starts_at"]).astimezone(ET).day for r in mine(store)] == [8]


# ─── The wall between logins ──────────────────────────────────────────

def test_one_login_never_sees_or_changes_anothers(store):
    store.who = YOU
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    store.who = ME
    assert oe.ahead(BIZ, ME, NOW) == ""
    assert run("cancel_my_event", event="Staff meeting")["failed"]
    assert run("move_my_event", event="Staff meeting", time="2 PM")["failed"]
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "same time" not in out["result"] and "may be the same" not in out["result"]
    assert len(mine(store, YOU)) == 1 and len(mine(store, ME)) == 1
    assert oe._ts(mine(store, YOU)[0]["starts_at"]).astimezone(ET).hour == 19


def test_the_read_route_gives_only_their_own(store):
    store.who = YOU
    run("add_my_event", title="Their meeting", day="2026-12-08", time="9 AM")
    store.who = ME
    run("add_my_event", title="My meeting", day="2026-12-08", time="7 PM")
    got = asyncio.run(oe.read_mine("biz-one", "2026-12-07T00:00:00Z", "2026-12-14T00:00:00Z",
                                   user_session=SimpleNamespace(user=SimpleNamespace(id=ME)), _biz=BIZ))
    assert [e["title"] for e in got["events"]] == ["My meeting"]
    assert got["minutes_when_no_end"] == 60 and got["zone"] == "America/New_York"
    assert set(got["events"][0]) == {"id", "title", "starts_at", "ends_at", "location", "notes"}
    with pytest.raises(HTTPException):
        asyncio.run(oe.read_mine("biz-one", "2026-12-07T00:00:00Z", "2027-06-01T00:00:00Z",
                                 user_session=SimpleNamespace(user=SimpleNamespace(id=ME)), _biz=BIZ))


# ─── The turn's line ──────────────────────────────────────────────────

def test_the_turn_line_has_the_verbs_and_their_week(store, monkeypatch):
    monkeypatch.setattr(oe, "datetime", datetime)
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    week = oe.ahead(BIZ, ME, NOW)
    assert week == "Tue Dec 8, 7:00 PM: Staff meeting (id ev1)"
    line = oe.turn_line(BIZ, ME)
    assert '"type":"add_my_event"' in line and "NOT as a task" in line
    assert oe.turn_line(BIZ, "") == ""


# ─── Chief knows the verbs ────────────────────────────────────────────

def test_registered_everywhere_chief_looks():
    import action_registry
    import chief_areas
    import chief_of_staff as cos
    for v in oe.VERBS:
        assert v in cos.ACTION_HANDLERS and cos.ACTION_HANDLERS[v].open_here is oe.open_here
        assert action_registry.REGISTRY[v]["chief_only"] is True
        assert chief_areas.VERBS[v] == (chief_areas.ALL,)
        assert v in oe.PROGRESS
    assert " A meeting of your own" in cos.SESSION_NEEDS_A_PERSON  # the split the session refusal makes


def test_a_session_with_nobody_points_to_their_own_calendar_when_on(store):
    import chief_of_staff as cos
    out = asyncio.run(cos.handle_create_session(None, BIZ, {"title": "Staff meeting"}))
    assert out["failed"] and "add_my_event" in out["result"] and "as a task" not in out["result"]


# ─── The account-1 review's tests (2026-12-07) ────────────────────────
# Written by the review and not run there; adapted only where the fakes needed it (each says how).

# 1. Must-fix 1: the ledger holds no title, time or place, on success or on a refusal.
def test_the_ledger_holds_nothing_of_the_event(store, monkeypatch):
    import json
    import audit_log
    import chief_of_staff as cos
    made = run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM", location="Clinic")
    run("add_my_event", title="Doctor, test results", day="2026-12-08", time="9 AM")
    which = run("cancel_my_event", event="Doctor, test results", day="2026-12-08")
    assert which["failed"]
    kept = []
    monkeypatch.setattr(audit_log.sb_clients, "sb_post_as_service",
                        lambda path, row, **k: kept.append(row) or [{"id": 1}])
    audit_log.record_chief_turn(user_id=ME, business_id="biz-one", source="desktop", taken=[made, which],
                                action_failed=cos._action_failed)
    said = json.dumps(kept)
    assert len(kept) == 2
    for private in ("Doctor", "Clinic", "7:00", "9:00", "December 8"):
        assert private not in said
    # It happened, and nothing more. A failed try says only that, on both its lines (the recheck, 2026-12-07).
    assert [r.get("summary") for r in kept] == [audit_log.PRIVATE_SAID, audit_log.PRIVATE_NOT_CHANGED]
    assert kept[1].get("error") == audit_log.PRIVATE_NOT_CHANGED and not kept[0].get("error")
    assert made["label"] and "Doctor" in made["result"]                       # the person still hears it all


def _team_read(monkeypatch, rows):
    import chief_team_conversations as team
    import chief_turns_by_login
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setattr(team, "_asker", lambda: "login-owner")
    monkeypatch.setattr(team, "_who", lambda biz, uid: {"name": "Dana Example", "role": "member"})
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda path, **k: rows)
    return team.read_sync({**BIZ, "owner_id": "login-owner"}, {"person": "Dana"})


# 2. Must-fix 2: the pastor's read of the team never shows it.
def test_the_pastor_never_reads_it_through_the_team(store, monkeypatch):
    import json
    import chief_of_staff as cos
    made = run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    row = {**cos._conversation_row("biz-one", "Put doctor, test results on my calendar", "Doctor is on for 7 PM.",
                                   [made]), "user_id": ME}
    assert "doctor" not in json.dumps(_team_read(monkeypatch, [row])).lower()


def test_a_refused_verb_makes_the_turn_private_too(store):
    import chief_of_staff as cos
    import chief_turns_by_login
    tried = run("cancel_my_event", event="Doctor, test results")
    assert tried["failed"]
    row = cos._conversation_row("biz-one", "Take the doctor off my calendar", "Nothing by that name.", [tried])
    assert chief_turns_by_login.is_private(row)
    other = cos._conversation_row("biz-one", "Who's serving Sunday?", "Dana and Lee.", [])
    assert not chief_turns_by_login.is_private(other)


def test_a_turn_that_ran_no_verb_but_named_their_week_is_private(store, monkeypatch):
    """"What's on my calendar?" runs no verb: the reply naming one of the week's events makes it theirs alone."""
    oe.turn_begins()
    run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    oe.turn_begins()                                   # a new turn: nothing tried in it yet
    monkeypatch.setattr(oe, "datetime", datetime)
    oe.ahead(BIZ, ME, NOW)                             # the turn's line is read; its titles are noted
    assert oe.private_this_turn("What's on my calendar?", "Tomorrow at 7 PM: Doctor, test results.")
    assert not oe.private_this_turn("Who's serving Sunday?", "Dana and Lee.")


def test_the_holder_reaches_the_save_from_a_worker_thread(store):
    """The verbs run in asyncio.to_thread, a copy of the turn's context: the mark is made on the turn's own holder,
    so the save sees it."""
    async def turn():
        oe.turn_begins()
        await oe.HANDLERS["cancel_my_event"](None, BIZ, {"event": "Nothing by this name"})
        await asyncio.to_thread(oe.note_week, ["Doctor, test results"])
        return oe.private_this_turn("Who's serving?", "Dana.")
    assert asyncio.run(turn()) is True
    assert oe.private_this_turn("x", "y") is False      # outside the turn: nothing is held


def test_the_export_leaves_out_anothers_private_turns(store):
    import account_lifecycle as al
    import audit_log
    import chief_of_staff as cos
    made = run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    theirs = {**cos._conversation_row("biz-one", "Put the doctor on my calendar", "Doctor, 7 PM.", [made]),
              "user_id": ME}
    owners = {**cos._conversation_row("biz-one", "Put the doctor on my calendar", "Doctor, 7 PM.", [made]),
              "user_id": "login-owner"}
    plain = {**cos._conversation_row("biz-one", "Who's serving?", "Dana.", []), "user_id": ME}
    assert al._not_theirs_left_out("chief_conversations", [theirs, owners, plain], "login-owner") == [owners, plain]
    acts = [{"user_id": ME, "action_type": "add_my_event", "label": made["label"], "summary": made["result"],
             "nav": "{'tab': 'operate'}"},
            {"user_id": "login-owner", "action_type": "add_my_event", "label": "Mine", "summary": "Mine"},
            {"user_id": ME, "action_type": "create_task", "label": "Task added", "summary": "ok"}]
    out = al._not_theirs_left_out("chief_activity", acts, "login-owner")
    assert out[0]["label"] == audit_log.PRIVATE_SAID and out[0]["summary"] is None and out[0]["nav"] is None
    assert out[1] == acts[1] and out[2] == acts[2]
    assert al._not_theirs_left_out("contacts", [{"id": 1}], "login-owner") == [{"id": 1}]


def test_the_overnight_notes_never_read_a_private_turn(store, monkeypatch):
    import business_brain
    import chief_brain_pass as cbp
    import chief_of_staff as cos
    made = run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    private = {**cos._conversation_row("biz-one", "Put the doctor on my calendar", "Doctor, 7 PM.", [made]),
               "started_at": "2026-12-07T19:00:00Z"}
    plain = {**cos._conversation_row("biz-one", "Who's serving?", "Dana.", []), "started_at": "2026-12-07T19:01:00Z"}
    monkeypatch.setattr(cbp, "_owners_own", lambda bid: "")
    monkeypatch.setattr(business_brain, "has_columns", lambda *a, **k: False)
    monkeypatch.setattr(cbp.sb_clients, "sb_get_as_service",
                        lambda path, **k: [private, plain] if path.startswith("/chief_conversations") else [])
    got = cbp.gather("biz-one", NOW)
    assert got["conversations"] == [plain]


def test_the_weekly_couldnt_answer_list_never_reads_a_private_turn():
    import chief_quality
    import chief_turns_by_login
    import guidebook_nightly as gn
    wall = chief_quality.WALL_PREFIXES[0] + "."
    private = {"messages": [{"role": "user", "content": "Move my doctor visit to Friday"},
                            {"role": "assistant", "content": wall}], "metadata": dict(chief_turns_by_login.PRIVATE)}
    plain = {"messages": [{"role": "user", "content": "Who leads the youth group"},
                          {"role": "assistant", "content": wall}], "metadata": {}}
    said = " ".join(l["said"] for l in gn.misses([], [], [private, plain]))
    assert "youth group" in said and "doctor" not in said.lower()


# 3. Must-fix 3: the time settles which of two.
def test_the_time_says_which_of_two_on_one_day(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="9 AM")
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    out = run("cancel_my_event", event="Staff meeting", day="2026-12-08", time="7 PM")
    assert not out.get("failed"), out
    assert [oe._ts(r["starts_at"]).astimezone(ET).hour for r in mine(store)] == [9]
    out = run("move_my_event", event="Staff meeting", from_day="2026-12-08", from_time="9 AM", time="10 AM")
    assert not out.get("failed"), out
    assert [oe._ts(r["starts_at"]).astimezone(ET).hour for r in mine(store)] == [10]


def test_an_exact_name_wins(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Staff meeting prep", day="2026-12-08", time="5 PM")
    assert not run("cancel_my_event", event="Staff meeting", day="2026-12-08").get("failed")
    assert [r["title"] for r in mine(store)] == ["Staff meeting prep"]


def test_a_short_id_names_one_of_two_alike(store):
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Staff meeting", day="2026-12-15", time="7 PM")
    which = run("cancel_my_event", event="Staff meeting")
    assert which["failed"] and "(id ev1)" in which["result"] and "(id ev2)" in which["result"]
    assert not run("cancel_my_event", event_id="ev2").get("failed")
    assert [oe._ts(r["starts_at"]).astimezone(ET).day for r in mine(store)] == [8]


# 4. Must-fix 3: every alphabet, and a title with no words left.
def test_titles_in_any_alphabet(store):
    run("add_my_event", title="직원 회의", day="2026-12-08", time="7 PM")
    run("add_my_event", title="성경 공부", day="2026-12-08", time="7 PM")
    assert len(mine(store)) == 2
    assert not run("cancel_my_event", event="직원 회의").get("failed")
    assert [r["title"] for r in mine(store)] == ["성경 공부"]


def test_a_title_like_one_on_one_can_be_moved_and_cancelled(store):
    run("add_my_event", title="1:1", day="2026-12-08", time="2 PM")
    assert not run("move_my_event", event="1:1", time="3 PM").get("failed")
    assert oe._ts(mine(store)[0]["starts_at"]).astimezone(ET).hour == 15
    assert not run("cancel_my_event", event="1:1").get("failed")
    assert mine(store) == []


# 5. Should-fix 1: a bare hour is asked about.
def test_a_bare_hour_is_asked_about(store):
    out = run("add_my_event", title="Staff meeting", day="tomorrow", time="7")
    assert out["failed"] and "morning or the evening" in out["result"]
    assert store.writes == []
    assert oe.clock_of("7") is None and oe.clock_of("7:30") is None and oe.clock_of("12:00") is None
    assert oe.clock_of("19:00").hour == 19 and oe.clock_of("07:00").hour == 7     # a 24-hour clock is a clock


# 6. Should-fix 2 and 3: never the wrong one.
def test_a_near_name_or_an_unread_day_changes_nothing(store):
    run("add_my_event", title="Lunch with Kim", day="2026-12-08", time="noon")
    run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    store.writes.clear()
    near = run("cancel_my_event", event="Lunch with Tim")
    assert near["failed"] and "Lunch with Kim" in near["result"]                 # asked about, by its name
    assert run("cancel_my_event", event="Staff meeting", day="Friday")["failed"]   # Dec 8 is a Tuesday
    assert run("move_my_event", event="Staff meeting", from_time="seven-ish", time="8 PM")["failed"]
    assert store.writes == []


def test_every_word_said_in_a_longer_title_is_a_fit(store):
    run("add_my_event", title="Weekly staff meeting", day="2026-12-08", time="7 PM")
    assert not run("cancel_my_event", event="staff meeting").get("failed")


# 7. Should-fix 4: someone else's task is not "your task".
def test_someone_elses_task_is_not_named(store):
    store.tasks.append({"id": "t1", "business_id": "biz-one", "title": "Staff meeting agenda",
                        "due_date": "2026-12-08", "status": "todo", "assigned_to": YOU})
    store.tasks.append({"id": "t2", "business_id": "biz-one", "title": "Staff meeting notes",
                        "due_date": "2026-12-08", "status": "todo", "assigned_contact_id": "person-1"})
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "agenda" not in out["result"] and "notes" not in out["result"]
    store.tasks.append({"id": "t3", "business_id": "biz-one", "title": "Staff meeting room",
                        "due_date": "2026-12-09", "status": "todo", "assigned_to": ME})
    assert "Staff meeting room" in run("add_my_event", title="Staff meeting", day="2026-12-09", time="7 PM")["result"]


# 8. Should-fix 5: no time zone anywhere is not UTC. (No `store` fixture: it replaces zone_of.)
def test_no_time_zone_set_is_not_guessed(monkeypatch):
    import business_marketing
    monkeypatch.delenv("PLATFORM_DEFAULT_TZ", raising=False)
    monkeypatch.setattr(business_marketing.sb_clients, "sb_get_as_service", lambda path, **k: [])
    assert oe.zone_of({"id": "biz-one", "settings": {}, "owner_id": "login-owner"}) is None
    monkeypatch.setenv("PLATFORM_DEFAULT_TZ", "America/New_York")               # the platform's default isn't theirs
    assert oe.zone_of({"id": "biz-one", "settings": {}, "owner_id": "login-owner"}) is None


def test_their_own_time_zone_is_used(monkeypatch):
    import business_marketing
    hours = {"id": "biz-one", "owner_id": "o", "settings": {"availability": {"timezone": "America/Chicago"}}}
    assert oe.zone_of(hours).key == "America/Chicago"
    monkeypatch.setattr(business_marketing.sb_clients, "sb_get_as_service",
                        lambda path, **k: [{"timezone": "America/Denver"}])
    assert oe.zone_of({"id": "biz-one", "settings": {}, "owner_id": "o"}).key == "America/Denver"
    monkeypatch.setattr(business_marketing.sb_clients, "sb_get_as_service", lambda path, **k: None)
    assert oe.zone_of({"id": "biz-one", "settings": {}, "owner_id": "o"}) is None   # unread: refuse


def test_no_time_zone_asks_for_one(store, monkeypatch):
    monkeypatch.setattr(oe, "zone_of", lambda biz: None)
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert out["failed"] and "set_business_timezone" in out["result"] and store.writes == []
    assert "set_business_timezone" in oe.turn_line(BIZ, ME)


# 9. Small: the words alone catch it when the small model doesn't answer.
def test_on_your_calendar_needs_a_receipt(store):
    import chief_call_check
    ask = "Put a staff meeting on my calendar for tomorrow at 7 PM."
    assert chief_call_check.blocked("It's on your calendar for tomorrow at 7 PM.", [], ask)
    made = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert not chief_call_check.blocked("It's on your calendar for tomorrow at 7 PM.", [made], ask)


# Should-fix 7 and 8, and a move across a clock change.
def test_undo_is_its_own_verbs_and_switch_off_leaves_the_shared_words_as_today():
    import inspect
    import chief_prompt
    import mcp_server
    assert "never undo_last" in oe.BLOCK and "cancel_my_event" in oe.BLOCK
    assert "add_my_event" not in inspect.getsource(chief_prompt)
    assert "add_my_event" not in inspect.getsource(mcp_server)


def test_a_move_across_the_clock_change_keeps_its_real_length(store):
    # Saturday Nov 6 2027 11 PM to Sunday 2 AM is four hours on the clock's face but four real hours too only if
    # measured as moments: the clocks go back at 2 AM on Nov 7.
    run("add_my_event", title="Lock-in", day="2027-11-06", time="10 PM", minutes=240)
    row, = mine(store)
    long = oe._ts(row["ends_at"]) - oe._ts(row["starts_at"])
    assert not run("move_my_event", event="Lock-in", day="2027-11-13").get("failed")
    row, = mine(store)
    assert oe._ts(row["ends_at"]) - oe._ts(row["starts_at"]) == long


# ─── The recheck's tests (2026-12-07, at aa09098c) ────────────────────
# Written by the review and not run there; as written, except where a note says why.

def _saved(monkeypatch, message, reply, taken=()):
    """The row a turn really saves, through _archive_turn. Call it last: it replaces the store's post."""
    import chief_of_staff as cos
    import chief_turns_by_login
    kept = []
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setattr(cos.sb_clients, "sb_post_as_service", lambda path, row, **k: kept.append(row) or [{"id": 1}])
    token = cos._TURN_USER_ID.set(ME)
    try:
        asyncio.run(cos._archive_turn(None, BIZ, message, reply, list(taken)))
    finally:
        cos._TURN_USER_ID.reset(token)
    return kept[0]


# Cases 1 and 4: no verb was sent, and nothing is on the calendar yet.
@pytest.mark.parametrize("reply", ["Is that in the morning or the evening?",
                                   "No action ran in this request. I couldn't verify my proposed answer."])
def test_an_ask_with_no_verb_is_private(store, monkeypatch, reply):
    import chief_turns_by_login
    oe.turn_begins()
    oe.turn_line(BIZ, ME)
    row = _saved(monkeypatch, "Put doctor, test results on my calendar tomorrow at 7", reply)
    assert chief_turns_by_login.is_private(row)


def test_the_block_never_tells_chief_to_ask_before_it_sends():
    assert "ask which before adding" not in oe.BLOCK


# Case 2: other words for the same event.
def test_other_words_for_it_are_private(store, monkeypatch):
    import chief_turns_by_login
    run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    row = _saved(monkeypatch, "Anything tomorrow evening?", "Yes, your doctor’s appointment is at 7.")
    assert chief_turns_by_login.is_private(row)


# Case 3: just cancelled, or further off than a week.
def test_a_cancelled_or_later_event_is_still_private(store, monkeypatch):
    run("add_my_event", title="Doctor, test results", day="2026-12-08", time="7 PM")
    run("cancel_my_event", event="Doctor, test results")
    run("add_my_event", title="Biopsy", day="2026-12-28", time="9 AM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert oe.private_this_turn("What did I just take off?", "Doctor, test results.")
    assert oe.private_this_turn("And after Christmas?", "The biopsy, on the 28th.")


# Ordinary work stays readable.
def test_an_everyday_word_doesnt_hide_a_turn(store):
    run("add_my_event", title="Rest", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Staff meeting", day="2026-12-09", time="7 PM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert not oe.private_this_turn("Who has the rest of the staff keys?", "Lee does.")


# Case 5: the app's own copy of the pastor's chat never feeds the overnight note.
def test_the_overnight_notes_skip_a_copy_with_no_login(store, monkeypatch):
    import business_brain
    import chief_brain_pass as cbp
    import chief_turns_by_login
    paths = []
    monkeypatch.setenv("CHIEF_TURNS_BY_LOGIN", "on")
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setattr(business_brain, "has_columns", lambda *a, **k: False)
    monkeypatch.setattr(cbp.sb_clients, "sb_get_as_service", lambda path, **k: paths.append(path) or (
        [{"owner_id": "login-owner"}] if path.startswith("/businesses") else []))
    cbp.gather("biz-one", NOW)
    read = next(p for p in paths if p.startswith("/chief_conversations"))
    assert "user_id.is.null" not in read and "login-owner" in read


# Should-fix 1 and 2: never the wrong one.
def test_a_name_and_an_id_that_disagree_change_nothing(store):
    run("add_my_event", title="Doctor", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Staff meeting", day="2026-12-09", time="7 PM")
    doctor = next(r for r in mine(store) if r["title"] == "Doctor")
    store.writes.clear()
    assert run("cancel_my_event", event="Staff meeting", event_id=oe.short_id(doctor["id"]))["failed"]
    assert store.writes == []


def test_a_number_in_a_name_is_part_of_the_name(store):
    run("add_my_event", title="Week 3 class", day="2026-12-08", time="7 PM")
    store.writes.clear()
    assert run("cancel_my_event", event="Week 4 class")["failed"]
    assert store.writes == []


# Should-fix 4: the zone set earlier in the same turn is seen.
def test_a_zone_just_set_is_read_again(monkeypatch):
    import business_marketing
    fresh = {"id": "biz-one", "owner_id": "o", "settings": {"availability": {"timezone": "America/Chicago"}}}
    monkeypatch.setattr(business_marketing.sb_clients, "sb_get_as_service",
                        lambda path, **k: [fresh] if path.startswith("/businesses") else [])
    assert oe.zone_of({"id": "biz-one", "owner_id": "o", "settings": {}}).key == "America/Chicago"


# ─── With the recheck's fixes: W1's own ──────────────────────────────

# The backstop: asking about their own calendar marks the turn where the switch is on, whatever Chief did.
@pytest.mark.parametrize("asked", ["What’s on my calendar Thursday?", "Am I free at 3?", "what do I have tomorrow",
                                   "Move my appointment to Friday", "Is my schedule clear?"])
def test_asking_about_their_own_calendar_is_private(store, asked):
    oe.turn_begins()
    oe.turn_line(BIZ, ME)
    assert oe.private_this_turn(asked, "Nothing yet.")
    assert not oe.private_this_turn("Who’s serving Sunday?", "Dana and Lee.")


def test_the_backstop_is_only_where_the_switch_is_on(store, monkeypatch):
    monkeypatch.setenv("OWN_EVENTS", "off")
    oe.turn_begins()
    assert oe.turn_line(BIZ, ME) == ""
    assert not oe.private_this_turn("What’s on my calendar Thursday?", "The staff meeting.")


def test_one_distinctive_word_marks_it_and_everyday_titles_need_all_their_words(store):
    run("add_my_event", title="Staff meeting", day="2026-12-09", time="7 PM")
    run("add_my_event", title="Dentist", day="2026-12-30", time="9 AM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert oe.private_this_turn("Anything on the 30th?", "Your dentist, at 9.")
    assert oe.private_this_turn("When is it?", "The staff meeting is Wednesday at 7.")
    assert not oe.private_this_turn("Who leads the staff devotion?", "Lee.")
    assert not oe.private_this_turn("Is the meeting room free?", "Yes.")


def test_a_name_in_two_titles_asks_which(store):
    run("add_my_event", title="1:1 with Kim", day="2026-12-08", time="9 AM")
    run("add_my_event", title="Lunch with Kim", day="2026-12-08", time="12 PM")
    store.writes.clear()
    out = run("cancel_my_event", event="Kim")
    assert out["failed"] and "say which one" in out["result"] and store.writes == []
    assert not run("cancel_my_event", event="1:1 with Kim").get("failed")
    assert [r["title"] for r in mine(store)] == ["Lunch with Kim"]


def test_a_name_and_an_id_that_agree_act(store):
    run("add_my_event", title="Doctor", day="2026-12-08", time="7 PM")
    doctor = next(r for r in mine(store) if r["title"] == "Doctor")
    assert not run("cancel_my_event", event="doctor", event_id=oe.short_id(doctor["id"])).get("failed")
    assert mine(store) == []


def test_week_3_is_still_found_by_its_own_name(store):
    run("add_my_event", title="Week 3 class", day="2026-12-08", time="7 PM")
    run("add_my_event", title="Week 4 class", day="2026-12-15", time="7 PM")
    assert not run("cancel_my_event", event="Week 4 class").get("failed")
    assert [r["title"] for r in mine(store)] == ["Week 3 class"]


def test_a_login_that_cant_set_the_zone_is_told_who_can(store, monkeypatch):
    import chief_areas
    monkeypatch.setattr(oe, "zone_of", lambda biz: None)
    token = chief_areas.TURN.set({"areas": ["people_care", "kids_youth", "groups_classes"], "role": "manager",
                                  "lane": "people_care"})
    try:
        out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
        line = oe.turn_line(BIZ, ME)
    finally:
        chief_areas.TURN.reset(token)
    assert out["failed"] and "owner or an admin" in out["result"] and "set_business_timezone" not in out["result"]
    assert "owner or an admin" in line and "set_business_timezone" not in line.split("Not yet here:")[1]
    assert store.writes == []
    # The owner or an admin (Chief keeps them to no areas): set it, then send it again in the same reply.
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "set_business_timezone" in out["result"] and "same reply" in out["result"]


def test_an_hour_without_am_or_pm_is_tried_and_says_what_is_missing(store):
    out = run("add_my_event", title="Doctor", day="2026-12-08", time="7")
    assert out["failed"] and "morning or the evening" in out["result"] and store.writes == []
    assert "Never ask first" in oe.BLOCK and "even when something is missing" in oe.BLOCK


def test_the_login_block_wins_over_the_shared_task_line_only_where_on(store, monkeypatch):
    """The shared guide still maps "Put my staff meeting on my calendar Tuesday at 10" to a task (unchanged, for
    every business where the switch is off); the login's own block names that line and replaces it."""
    import chief_prompt
    shared = open(chief_prompt.__file__, encoding="utf-8").read()
    assert '"Put my staff meeting on my calendar Tuesday at 10" → create_task' in shared
    line = oe.turn_line(BIZ, ME)
    assert '"Put my staff meeting on my calendar Tuesday at 10" (create_task) for this login' in line
    assert "NOT as a task" in line
    monkeypatch.setenv("OWN_EVENTS", "off")
    assert oe.turn_line(BIZ, ME) == ""


def test_the_receipt_promises_the_calendar_only(store):
    out = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "Only you see it on the calendar." in out["result"]
    again = run("add_my_event", title="Staff meeting", day="2026-12-08", time="7 PM")
    assert "Nothing new was added. Only you see it on the calendar." in again["result"]
    import pathlib
    chapter = (pathlib.Path(__file__).resolve().parents[1] / "guidebook" / "church" / "your-week.md").read_text(
        encoding="utf-8")
    assert "Only you see it on the calendar" in chapter and "stay yours" not in chapter


def test_the_weekly_list_reads_only_turns_with_a_login(monkeypatch):
    import chief_turns_by_login
    import guidebook_nightly as gn
    monkeypatch.delenv("GUIDEBOOK_NIGHTLY", raising=False)
    reads = []

    async def fake_rows(c, headers, table, params):
        reads.append((table, dict(params)))
        return []

    async def fake_post(c, headers, table, row):
        return None

    async def fake_already(*a, **k):
        return False

    monkeypatch.setattr(gn, "_rows", fake_rows)
    monkeypatch.setattr(gn, "_post", fake_post)
    monkeypatch.setattr(gn, "_already", fake_already)
    monkeypatch.setattr(gn, "_service_headers", lambda: {})
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    asyncio.run(gn.misses_tick(NOW))
    turns = [p for t, p in reads if t == "chief_conversations"]
    assert turns and all(p.get("user_id") == "not.is.null" for p in turns)
    # Where turns don't keep a login yet, every row is read, as before.
    reads.clear()
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: False)
    asyncio.run(gn.misses_tick(NOW))
    assert all("user_id" not in p for t, p in reads if t == "chief_conversations")
    # With CHIEF_TURNS_BY_LOGIN off, turns are saved with no login again: every row is read then too.
    reads.clear()
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setenv("CHIEF_TURNS_BY_LOGIN", "off")
    asyncio.run(gn.misses_tick(NOW))
    turns = [p for t, p in reads if t == "chief_conversations"]
    assert turns and all("user_id" not in p for p in turns)


# ─── An open Calendar or Home reads again (the app review of #1818) ──
# The app reads again on the chat's change event (useRereadOnChange), which the chat sends only for a result that
# carries data_changed.business_id. Each of the three verbs gets it on success, from the dispatcher, and nothing else
# rides on it: the business id only, never a title or a time.

def test_all_three_tell_an_open_calendar_to_read_again_and_nothing_more(store, monkeypatch):
    from unittest.mock import AsyncMock
    import chief_of_staff as chief
    import policy_engine
    monkeypatch.setattr(chief, "_gate_class_c", AsyncMock(return_value=("pass", None)))
    monkeypatch.setattr(chief, "_record_undoable", AsyncMock())
    monkeypatch.setattr(policy_engine, "evaluate", lambda *a, **k: type("V", (), {"allowed": True, "rule": "test"})())
    from datetime import timedelta
    day = (datetime.now(ET) + timedelta(days=30)).date().isoformat()      # the verbs run on the real clock
    acts = [{"type": "add_my_event", "title": "Doctor", "day": day, "time": "7 PM"},
            {"type": "move_my_event", "event": "Doctor", "time": "8 PM"},
            {"type": "cancel_my_event", "event": "Doctor"}]
    out = asyncio.run(chief._execute_actions(None, dict(BIZ), acts, user_id=ME))
    assert [o.get("data_changed") for o in out] == [{"business_id": "biz-one"}] * 3, [o.get("result") for o in out]
    again = asyncio.run(chief._execute_actions(None, dict(BIZ), [{"type": "cancel_my_event", "event": "Doctor"}],
                                               user_id=ME))
    assert again[0].get("failed") and "data_changed" not in again[0]


# ─── One word of a title isn't enough (the account-1 recheck at 9a5e823a) ──
# One distinctive word marks a turn only with the event's own time or date, or "my" or "your" just before it.
# All of a title's words, two or more, still do on their own. Church words and the church's own name are everyday.
# "What do I have" counts only at the end of the question or before a time word.

@pytest.mark.parametrize("title, asked, said", [
    ("Lunch with Kim", "Who has keys to the hall?", "Kim and Lee do."),
    ("Meeting with the pastor", "Who approves the flyer?", "The pastor does."),
    ("Easter planning", "Who is singing at Easter?", "Dana."),
    ("Reunión con Kim", "¿Quién sirve el domingo?", "Dana sirve con Lee.")])
def test_one_word_of_a_title_doesnt_hide_ordinary_work(store, title, asked, said):
    run("add_my_event", title=title, day="2026-12-28", time="9 AM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert not oe.private_this_turn(asked, said)


def test_what_do_i_have_to_do_is_ordinary_work(store):
    oe.turn_begins()
    oe.turn_line(BIZ, ME)
    assert not oe.private_this_turn("What do I have to do to add a visitor?", "Open People and press Add.")
    assert oe.private_this_turn("What do I have on Thursday?", "Nothing yet.")
    assert oe.private_this_turn("What do I have?", "Nothing yet.")
    assert oe.private_this_turn("what do I have tomorrow", "Nothing yet.")


def test_the_pastor_isnt_told_nobody_talked(store, monkeypatch):
    import chief_of_staff as cos
    import chief_team_conversations as team
    import chief_turns_by_login
    made = run("add_my_event", title="Doctor", day="2026-12-08", time="7 PM")
    row = {**cos._conversation_row("biz-one", "Put the doctor on my calendar", "It's on.", [made]), "user_id": ME}
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setattr(team, "_asker", lambda: "login-owner")
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda path, **k: [row])
    out = team.read_sync({**BIZ, "owner_id": "login-owner"}, {})
    assert "Nobody" not in out["result"] and "doctor" not in str(out).lower()


def test_one_word_with_the_events_own_time_is_still_private(store):
    run("add_my_event", title="Lunch with Kim", day="2026-12-28", time="12 PM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert oe.private_this_turn("Anything on the 28th?", "Kim, at 12.")


def test_my_or_your_just_before_the_word_still_marks_it(store):
    run("add_my_event", title="Doctor", day="2026-12-28", time="9 AM")
    oe.turn_begins()
    oe.ahead(BIZ, ME, NOW)
    assert oe.private_this_turn("Is everything ready?", "Your doctor's appointment is on the calendar.")
    assert not oe.private_this_turn("Who is the doctor on call?", "Dr. Lee.")
    # A number alone isn't its time: "at 9" is, "9 people" isn't.
    assert not oe.private_this_turn("How many came to the doctor's talk?", "9 people.")
    assert oe.private_this_turn("Anything at 9?", "The doctor.")


def test_the_churchs_own_name_never_gives_a_title_away(store):
    run("add_my_event", title="Grace Hill board prep", day="2026-12-28", time="9 AM")
    oe.turn_begins()
    oe.ahead({**BIZ, "name": "Grace Hill Church"}, ME, NOW)
    assert not oe.private_this_turn("When is the Grace Hill picnic?", "On the 28th.")
    # All of the title's words, as before, still do.
    assert oe.private_this_turn("Grace Hill board prep?", "Done.")


def test_with_own_events_open_every_team_answer_says_calendar_turns_are_left_out(store, monkeypatch):
    import chief_of_staff as cos
    import chief_team_conversations as team
    import chief_turns_by_login
    made = run("add_my_event", title="Doctor", day="2026-12-08", time="7 PM")
    mine = {**cos._conversation_row("biz-one", "Put the doctor on my calendar", "It's on.", [made]), "user_id": ME,
            "ended_at": "2026-12-07T19:00:00+00:00"}
    oe.turn_begins()
    theirs = {**cos._conversation_row("biz-one", "Who has the hall keys?", "Lee does.", []), "user_id": YOU,
              "ended_at": "2026-12-07T19:30:00+00:00"}
    monkeypatch.setattr(chief_turns_by_login, "keeps_login", lambda: True)
    monkeypatch.setattr(team, "_asker", lambda: "login-owner")
    monkeypatch.setattr(team, "_who", lambda biz, uid: {"name": {ME: "Dana", YOU: "Lee"}[uid], "role": "admin"})
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda path, **k: [mine, theirs])
    owner_biz = {**BIZ, "owner_id": "login-owner"}
    told = team.read_sync(owner_biz, {})["result"]
    assert "Turns about someone's own calendar aren't included." in told and "Dana" not in told
    # Dana's only turn was her own calendar's: the pastor hears "nothing to show", never "nobody".
    about = team.read_sync(owner_biz, {"person": "Dana"})["result"]
    assert "Nobody" not in about and "no conversation with chief to show" in about.lower()
    assert "doctor" not in about.lower()
    # Said every time it is open, even when nothing was left out: it gives nobody away.
    monkeypatch.setattr(oe.sb_clients, "sb_get_as_service", lambda path, **k: [theirs])
    assert "Turns about someone's own calendar aren't included." in team.read_sync(owner_biz, {})["result"]


def test_a_zone_set_earlier_in_the_turn_is_the_one_used(store, monkeypatch):
    seen = []
    monkeypatch.setattr(oe, "zone_of", lambda biz: seen.append(dict(biz)) or ET)
    run("add_my_event", title="Doctor", day="2026-12-28", time="9 AM")
    # The verb reads the church's row again (only its id is passed), never the turn's copy from before the change.
    assert seen and seen[0] == {"id": "biz-one"}


# ─── A meeting saved as a task before the calendar ────────────────────
#
# Kevin's test call (2026-12-08): "it just couldn't adjust what was there before the upgrade". Made-up tasks only.
# W9's review (2026-12-08): the yes is their very next message, a yes and nothing more, to the reply that asked;
# what runs is what was offered; only a login on the church's team, and the close is written as the person.

import json as _json
import re as _re


def _task(tid, title="Staff meeting, 7:00 PM", due="2026-12-08", to=None, contact=None, status="todo"):
    return {"id": tid, "business_id": BIZ["id"], "title": title, "due_date": due, "status": status,
            "assigned_to": to, "assigned_contact_id": contact}


class _Turns:
    """This login's turns here, counted, ended and answered as chief_chat does: chief_holds counts each and keeps
    the reply it ended on; the turn's words and whether it is a call are chief_of_staff's; a plain yes heard clearly
    on a call is chief_spoken_yes's."""

    def __init__(self, store):
        self.store = store

    def begin(self, words="", voice=False, clear=None):
        import chief_holds
        import chief_of_staff
        import chief_spoken_yes
        chief_holds.turn_began(self.store.who, BIZ["id"])
        chief_of_staff._TURN_WORDS.set(words)
        chief_of_staff._TURN_IS_VOICE.set(voice)
        heard = chief_spoken_yes.plain_yes(words) if clear is None else clear
        chief_spoken_yes._CLEAR_YES.set(bool(voice and heard))

    def end(self, reply):
        import chief_holds
        chief_holds.reply_said(self.store.who, BIZ["id"], reply)
        chief_holds.turn_ended(self.store.who, BIZ["id"])

    def offer(self, atype="move_my_event", reply=None, **action):
        """A turn that asks for the move (or cancel) and ends on Chief asking the offer's question: the server's own
        (its label), or `reply`, Chief's own words in that same reply."""
        self.begin(f"{atype} please")
        out = run(atype, **(action or {"event": "Staff meeting", "time": "2 PM"}))
        self.end(reply if reply is not None else out.get("label") or "")
        return out


@pytest.fixture
def turns(store, monkeypatch):
    """Counted turns; a team seat (member) and the person's own token, which the store's as-person write honours as
    the database would; no offer, count or word kept from another test."""
    import business_users_router
    import chief_holds
    import chief_of_staff
    import chief_spoken_yes
    monkeypatch.setattr(oe, "_OFFERS", {})
    chief_holds.clear()
    store.role, store.jwt = "member", "token-of-the-person"
    monkeypatch.setattr(business_users_router, "role_of", lambda bid, uid: store.role)
    monkeypatch.setattr(oe.sb_clients, "get_current_user_jwt", lambda: store.jwt)
    store.as_person = []

    def patch_as_user(path, body, jwt):
        store.as_person.append(jwt)
        if store.role not in ("owner", "admin", "manager", "member"):
            return []                               # the database's rule for tasks: nothing changes, nothing said
        return store.patch(path, body)
    monkeypatch.setattr(oe.sb_clients, "sb_patch_as_user", patch_as_user)
    yield _Turns(store)
    chief_holds.clear()
    chief_of_staff._TURN_WORDS.set("")
    chief_of_staff._TURN_IS_VOICE.set(False)
    chief_spoken_yes._CLEAR_YES.set(False)


def _send(action):
    return run(action["type"], **{k: v for k, v in action.items() if k != "type"})


def _line_action(line):
    """The action the turn's line gives on their yes."""
    m = _re.search(r"\[ACTION:(\{.*?\})\]", line.split("THEY HAVE JUST SAID YES", 1)[-1])
    return _json.loads(m.group(1)) if m and "THEY HAVE JUST SAID YES" in line else None


MOVE = {"type": "add_my_event", "title": "Staff meeting", "day": "2026-12-08", "time": "2:00 PM", "from_task": "task-1"}
CLOSE = {"type": "cancel_my_event", "from_task": "task-1"}


def test_a_move_is_offered_and_runs_on_their_next_message_yes(store, turns):
    store.tasks = [_task("task-1")]
    out = turns.offer()
    assert out["failed"] and out["needs_confirmation"] and "saved as a task" in out["result"]
    ask = ("Want me to put Staff meeting on your calendar Tuesday, December 8 at 2:00 PM and close the task due "
           "Tuesday, December 8 at 7:00 PM?")
    assert out["label"].endswith(ask) and "“Staff meeting, 7:00 PM” isn't on your calendar" in out["label"]
    assert "[ACTION:" not in out["result"] and "from_task" not in out["result"]      # never sent on this turn
    assert store.writes == [] and store.tasks[0]["status"] == "todo"
    turns.begin("Yes")
    line = oe.turn_line(BIZ, ME, "Yes", False)
    assert _line_action(line) == MOVE and ask in line
    done = _send(_line_action(line))
    assert not done.get("failed") and "Tuesday, December 8 at 2:00 PM" in done["result"]
    assert "Closed the task “Staff meeting, 7:00 PM”, due Tuesday, December 8." in done["result"]
    assert "may be the same" not in done["result"]
    assert [(r["title"], r["user_id"]) for r in mine(store)] == [("Staff meeting", ME)]
    assert store.tasks[0]["status"] == "done" and store.tasks[0]["completed_at"]
    assert store.as_person == ["token-of-the-person"]                   # written as the person, never the server
    # One yes, one use: sent again, nothing is added twice and the task stays closed.
    again = _send(MOVE)
    assert again["failed"] and "already closed" in again["result"] and len(mine(store)) == 1


def test_a_cancel_offers_to_close_the_task_and_closes_it_on_their_yes(store, turns):
    store.tasks = [_task("task-1")]
    out = turns.offer("cancel_my_event", event="Staff meeting")
    assert out["needs_confirmation"]
    assert out["label"].endswith("Want me to close the task “Staff meeting, 7:00 PM”, due Tuesday, December 8 at 7:00 PM?")
    turns.begin("yes please")
    assert _line_action(oe.turn_line(BIZ, ME, "yes please", False)) == CLOSE
    done = _send(CLOSE)
    assert not done.get("failed") and "Closed the task “Staff meeting, 7:00 PM”, due Tuesday, December 8" in done["result"]
    assert done["nav"] == oe.TASKS_NAV and store.tasks[0]["status"] == "done" and store.rows == []


def test_the_same_turn_changes_nothing(store, turns):
    store.tasks = [_task("task-1")]
    turns.begin("move my staff meeting to 2 PM")
    run("move_my_event", event="Staff meeting", time="2 PM")
    for action in (MOVE, CLOSE):
        out = _send(action)
        assert out["failed"] and out.get("needs_confirmation")
    assert store.writes == [] and store.tasks[0]["status"] == "todo"


@pytest.mark.parametrize("words", ["no", "No, leave it.", "What time is the service on Sunday?",
                                   "yes, but make it 3", "Yes and also text Dana"])
def test_anything_but_a_yes_changes_nothing_even_with_from_task(store, turns, words):
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin(words)
    assert _line_action(oe.turn_line(BIZ, ME, words, False)) is None
    for action in (MOVE, dict(MOVE, time="3 PM"), CLOSE):
        out = _send(action)
        assert out["failed"] and out.get("needs_confirmation")             # offered again in its own words
    assert store.rows == [] and store.tasks[0]["status"] == "todo" and store.as_person == []


def test_a_yes_two_turns_later_changes_nothing(store, turns):
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin("What else is on today?")
    turns.end("Nothing else today.")
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) is None
    assert _send(MOVE)["failed"] and store.rows == [] and store.tasks[0]["status"] == "todo"


def test_a_yes_after_a_turn_in_between_or_too_late_on_a_call_changes_nothing(store, turns):
    import chief_holds
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin("Hold on, someone's at the door")                       # a turn of theirs with no reply yet
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) is None and _send(MOVE)["failed"]
    oe._OFFERS.clear()
    turns.offer()
    key = (ME, BIZ["id"])
    chief_holds._ended_at[key] = chief_holds._ended_at[key] - 120       # the question ended two minutes ago
    turns.begin("Yes.", voice=True)
    assert _line_action(oe.turn_line(BIZ, ME, "Yes.", True)) is None and _send(MOVE)["failed"]
    assert store.rows == [] and store.tasks[0]["status"] == "todo"


def test_a_question_in_between_then_the_kept_question_word_for_word_runs_it(store, turns):
    # Kevin's ninth call: he asked something first, Chief answered and asked again; his yes to that must not loop.
    # While the offer waits, the turn's line gives Chief the kept question to ask again, word for word.
    store.tasks = [_task("task-1")]
    out = turns.offer()
    ask = out["label"][out["label"].index("Want me to"):]
    turns.begin("What time is it now?")
    line = oe.turn_line(BIZ, ME, "What time is it now?", False)
    assert "WAITING FOR THEIR YES" in line and ask in line and _line_action(line) is None
    turns.end(f"It's 3:00 PM. {ask}")
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) == MOVE
    assert not _send(MOVE).get("failed") and len(mine(store)) == 1 and store.tasks[0]["status"] == "done"


def test_the_question_in_chiefs_own_words_a_turn_later_is_asked_again(store, turns):
    # After the offer's own reply, only the kept question word for word: their words may have changed which task.
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin("What time is it now?")
    turns.end("It's 3:00 PM. Should I put Staff meeting on your calendar Tuesday at 2 PM and close the task?")
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) is None
    assert _send(MOVE)["failed"] and store.rows == [] and store.tasks[0]["status"] == "todo"


@pytest.mark.parametrize("tasks,kept,asked_now", [
    # The same name on the 8th and the 15th: the close of the 8th kept, then "Sorry, I meant the 15th".
    ([("task-1", "Staff meeting, 7:00 PM", "2026-12-08"), ("task-2", "Staff meeting, 7:00 PM", "2026-12-15")],
     {"type": "cancel_my_event", "event": "Staff meeting", "day": "2026-12-08"},
     "Got it, the Staff meeting on December 15. Want me to close that task?"),
    # A task whose name holds the same words.
    ([("task-1", "Staff meeting, 7:00 PM", "2026-12-08"), ("task-2", "Staff meeting budget, 9:00 AM", "2026-12-08")],
     {"type": "cancel_my_event", "event": "Staff meeting", "time": "7 PM"},      # both fit the name: the time picks
     "Got it, the Staff meeting budget task. Want me to close that task?"),
    # A kept move, and then the other one.
    ([("task-1", "Staff meeting, 7:00 PM", "2026-12-08"), ("task-2", "Staff meeting, 7:00 PM", "2026-12-15")],
     {"type": "move_my_event", "event": "Staff meeting", "from_day": "2026-12-08", "time": "2 PM"},
     "Got it, the one on the 15th. Want me to put Staff meeting on your calendar Tuesday, December 8 at 2:00 PM and "
     "close the task?")])
def test_a_yes_never_closes_the_other_task_of_the_same_name(store, turns, tasks, kept, asked_now):
    store.tasks = [_task(tid, title, due=due) for tid, title, due in tasks]
    out = turns.offer(kept["type"], **{k: v for k, v in kept.items() if k != "type"})
    assert out["needs_confirmation"] and "due Tuesday, December 8" in out["label"]
    turns.begin("Sorry, I meant the other one")
    turns.end(asked_now)
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) is None
    for action in (CLOSE, dict(CLOSE, from_task="task-2"), MOVE):
        assert _send(action)["failed"]
    assert [t["status"] for t in store.tasks] == ["todo", "todo"] and store.rows == []


@pytest.mark.parametrize("kept,asked_now", [
    # The close kept; they changed their mind, and Chief asked the move in its own words with no action sent.
    ("cancel_my_event", "Want me to put Staff meeting on your calendar Tuesday at 2 PM and close the task?"),
    # The move to December 8 kept; Chief asked about the 15th at the same time.
    ("move_my_event", "Want me to put Staff meeting on your calendar Tuesday, December 15 at 2:00 PM and close the "
                      "task?"),
    # The move to 2 PM kept; the time changed, the offered one still in the question.
    ("move_my_event", "Want me to put Staff meeting on your calendar Tuesday, December 8 from 1 PM to 2 PM and close "
                      "the task?"),
    ("move_my_event", "Want me to put Staff meeting on your calendar today at 2 PM and close the task?"),   # the 8th is tomorrow
    ("move_my_event", "Want me to put Staff meeting on your calendar Tuesday, January 8 at 2 PM and close the task?"),
    # W9's second recheck: other wordings of the move after a kept close, and of another week after a kept move.
    ("cancel_my_event", "Want me to schedule Staff meeting for Tuesday at 2 PM and close the task?"),
    ("cancel_my_event", "Want me to set Staff meeting for Tuesday at 2 PM and close the task?"),
    ("cancel_my_event", "Should I change Staff meeting to 2 PM and close the task?"),
    ("cancel_my_event", "Want me to do that and close the task?"),
    ("move_my_event", "Want me to put Staff meeting on your calendar next Tuesday at 2 PM and close the task?"),
    ("move_my_event", "Want me to put Staff meeting on your calendar Tuesday the fifteenth at 2 PM and close the "
                      "task?"),
    ("move_my_event", "Want me to put Staff meeting on your calendar the following Tuesday at 2 PM and close the "
                      "task?"),
    ("move_my_event", "Want me to put Staff meeting on your calendar Tuesday at 2 PM or close the task?")])
def test_a_yes_to_a_changed_question_never_runs_the_kept_offer(store, turns, kept, asked_now):
    store.tasks = [_task("task-1")]
    turns.offer(kept, **({"event": "Staff meeting"} if kept == "cancel_my_event" else
                         {"event": "Staff meeting", "time": "2 PM"}))
    turns.begin("Actually, change it")
    turns.end(asked_now)
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) is None
    for action in (MOVE, CLOSE):
        assert _send(action)["failed"]
    assert store.rows == [] and store.tasks[0]["status"] == "todo"


@pytest.mark.parametrize("asked_now", [
    "Should I move Staff meeting from 7:00 PM to 2:00 PM on Tuesday, December 8th and close the task?",
    "Okay, want me to put it on Tuesday the 8th at 2:00 PM and close the Staff meeting task?",
    "Want me to put Staff meeting on your calendar tomorrow at 2 PM and close the task?"])     # the 8th is tomorrow
def test_the_same_move_in_chiefs_own_words_is_still_the_question(store, turns, asked_now):
    store.tasks = [_task("task-1")]
    turns.offer(reply=asked_now)                    # in the reply that made the offer: nothing could change yet
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) == MOVE


@pytest.mark.parametrize("asked_now", ["Should I go ahead and close the Staff meeting task?",
                                       "Okay, do you want me to close that task?"])
def test_the_same_close_in_chiefs_own_words_still_closes(store, turns, asked_now):
    store.tasks = [_task("task-1")]
    turns.offer("cancel_my_event", reply=f"It's “Staff meeting, 7:00 PM”, due tomorrow. {asked_now}",
                event="Staff meeting")
    turns.begin("Yes")
    assert _line_action(oe.turn_line(BIZ, ME, "Yes", False)) == CLOSE
    assert not _send(CLOSE).get("failed") and store.tasks[0]["status"] == "done"


@pytest.mark.parametrize("said,start,end", [
    ({"time": "1 PM", "end_time": "2:30 PM"}, (13, 0), (14, 30)),            # an end in the same half of the day
    ({"time": "2 PM", "minutes": "90"}, (14, 0), (15, 30)),                   # a length in minutes
    ({"time": "11 PM", "end_time": "1 AM"}, (23, 0), (1, 0))])               # an end after midnight
def test_a_move_with_an_end_runs_on_the_yes_to_the_servers_own_question(store, turns, said, start, end):
    store.tasks = [_task("task-1")]
    out = turns.offer(event="Staff meeting", **said)
    assert out["needs_confirmation"]
    turns.begin("Yes")
    action = _line_action(oe.turn_line(BIZ, ME, "Yes", False))
    assert action and action["from_task"] == "task-1"
    done = _send(action)
    assert not done.get("failed") and store.tasks[0]["status"] == "done"
    row = mine(store)[0]
    s, e = oe._ts(row["starts_at"]).astimezone(ET), oe._ts(row["ends_at"]).astimezone(ET)
    assert (s.hour, s.minute) == start and (e.hour, e.minute) == end


def test_a_name_with_a_full_stop_in_it_can_be_moved(store, turns):
    store.tasks = [_task("task-1", "Lunch with Dr. Example, 12:30 PM")]
    out = turns.offer(event="Lunch with Dr. Example", time="2 PM")
    assert out["needs_confirmation"]
    turns.begin("Yes")
    action = _line_action(oe.turn_line(BIZ, ME, "Yes", False))
    assert action and action["title"] == "Lunch with Dr. Example" and action["time"] == "2:00 PM"
    done = _send(action)
    assert not done.get("failed") and store.tasks[0]["status"] == "done" and len(mine(store)) == 1


def test_a_yes_to_a_reply_that_never_asked_changes_nothing(store, turns):
    store.tasks = [_task("task-1")]
    turns.begin("move my staff meeting to 2 PM")
    run("move_my_event", event="Staff meeting", time="2 PM")
    turns.end("It's saved as a task. Let me know what you'd like to do.")     # the question was never asked
    turns.begin("Yes")
    assert _send(MOVE)["failed"] and store.rows == [] and store.tasks[0]["status"] == "todo"
    turns.begin("move my staff meeting to 2 PM")
    run("move_my_event", event="Staff meeting", time="2 PM")
    turns.end("Want me to put Staff meeting on your calendar Tuesday at 4:00 PM and close the task?")   # not 2 PM
    turns.begin("Yes")
    assert _send(MOVE)["failed"] and store.rows == []


@pytest.mark.parametrize("words,clear,runs", [
    ("Yes.", None, True), ("Yeah, go ahead.", None, True),
    ("Yes.", False, False),                 # heard unclearly, or said over Chief: chief_spoken_yes says not clear
    ("We'll see about that.", None, False), ("Yes, but at three.", None, False)])
def test_on_a_call_only_a_clear_plain_yes_runs_it(store, turns, words, clear, runs):
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin(words, voice=True, clear=clear)
    assert (_line_action(oe.turn_line(BIZ, ME, words, True)) == MOVE) is runs
    out = _send(MOVE)
    assert bool(out.get("failed")) is not runs and (len(mine(store)) == 1) is runs
    assert (store.tasks[0]["status"] == "done") is runs


def test_a_yes_to_the_move_never_runs_as_only_the_close_or_at_another_time(store, turns):
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin("Yes")
    out = _send(CLOSE)                                                  # the move was offered, not the close
    assert out["failed"] and out["needs_confirmation"] and store.tasks[0]["status"] == "todo"
    store.tasks = [_task("task-1")]
    oe._OFFERS.clear()
    turns.offer()
    turns.begin("Yes")
    done = _send(dict(MOVE, time="5 PM", title="Something else"))       # written differently with the yes
    assert not done.get("failed") and [(r["title"], oe._ts(r["starts_at"]).astimezone(ET).hour)
                                       for r in mine(store)] == [("Staff meeting", 14)]


def test_only_the_newest_offer_is_kept(store, turns):
    store.tasks = [_task("task-1"), _task("task-2", "Board meeting, 6:00 PM")]
    turns.begin("move my staff meeting to 2 PM")
    run("move_my_event", event="Staff meeting", time="2 PM")
    out = run("cancel_my_event", event="Board meeting")
    turns.end(out["label"])
    turns.begin("Yes")
    assert _send(MOVE)["failed"] and store.rows == []                   # the older offer is gone
    assert store.tasks[0]["status"] == "todo"


def test_a_viewer_or_a_login_with_no_seat_is_never_offered_a_task(store, turns):
    store.tasks = [_task("task-1")]
    for role in ("viewer", None):
        store.role = role
        out = turns.offer()
        assert out["failed"] and not out.get("needs_confirmation") and "saved as a task" not in out["result"]
        assert "nothing on your calendar from today on" in out["result"] and "Staff meeting, 7" not in out["result"]
    # Even with an offer kept from when they had a seat, a yes changes nothing once they haven't.
    store.role = "member"
    turns.offer()
    store.role = "viewer"
    turns.begin("Yes")
    for action in (MOVE, CLOSE):
        out = _send(action)
        assert out["failed"] and "team" in out["result"]
    assert store.rows == [] and store.tasks[0]["status"] == "todo" and store.as_person == []


def test_the_database_has_the_last_word_on_the_close(store, turns, monkeypatch):
    store.tasks = [_task("task-1")]
    turns.offer("cancel_my_event", event="Staff meeting")
    turns.begin("Yes")
    store.jwt = None                                                    # no token of theirs: never the server's
    out = _send(CLOSE)
    assert out["failed"] and "still on your tasks" in out["result"] and store.tasks[0]["status"] == "todo"
    turns.offer("cancel_my_event", event="Staff meeting")
    turns.begin("Yes")
    store.jwt = "token-of-the-person"
    monkeypatch.setattr(oe.sb_clients, "sb_patch_as_user", lambda path, body, jwt: None)   # the answer lost
    out = _send(CLOSE)
    assert out["failed"] and "couldn't tell whether" in out["result"]


def test_someone_elses_task_is_never_offered_named_or_closed(store, turns):
    store.tasks = [_task("theirs", "Budget meeting, 7:00 PM", to=YOU), _task("a-persons", "Visit, 9:00 AM",
                                                                             contact="contact-1")]
    for event in ("Budget meeting", "Visit"):
        out = turns.offer(event=event, time="2 PM")
        assert out["failed"] and "saved as a task" not in out["result"] and "from_task" not in out["result"]
    turns.begin("Yes")
    for tid in ("theirs", "a-persons"):
        for atype in ("add_my_event", "cancel_my_event"):
            out = run(atype, title="Budget meeting", day="2026-12-08", time="2 PM", from_task=tid)
            assert out["failed"] and "isn't one of yours" in out["result"] and "Budget" not in out["result"]
    assert [t["status"] for t in store.tasks] == ["todo", "todo"] and store.rows == []


def test_two_tasks_that_fit_ask_which_and_the_day_picks_one(store, turns):
    store.tasks = [_task("tue"), _task("next-tue", due="2026-12-15")]
    turns.begin("move it")
    out = run("move_my_event", event="Staff meeting", time="2 PM")
    assert out["failed"] and "Ask which one they mean" in out["result"] and not out.get("needs_confirmation")
    assert "December 8" in out["result"] and "December 15" in out["result"] and store.writes == []
    out = run("move_my_event", event="Staff meeting", from_day="2026-12-15", time="2 PM")
    assert out["needs_confirmation"] and "December 15 at 2:00 PM" in out["label"]
    assert oe._OFFERS[(ME, BIZ["id"])]["task"] == "next-tue"


def test_only_an_open_task_from_today_on_with_a_time_in_its_name(store, turns):
    store.tasks = [_task("done", status="done"), _task("past", due="2026-12-06"), _task("no-time", "Staff meeting")]
    out = turns.offer()
    assert out["failed"] and "saved as a task" not in out["result"]
    assert "nothing on your calendar from today on" in out["result"]


def test_their_own_event_wins_over_a_task_with_the_same_name(store, turns):
    store.tasks = [_task("task-1")]
    run("add_my_event", title="Staff meeting", day="2026-12-09", time="7 PM")
    out = turns.offer()
    assert not out.get("failed") and "Moved on your calendar" in out["result"]
    assert store.tasks[0]["status"] == "todo"


def test_a_move_needs_the_new_day_or_time_and_says_it_is_a_task(store, turns):
    store.tasks = [_task("task-1")]
    out = turns.offer(event="Staff meeting")
    assert out["failed"] and "saved as a task" in out["result"] and "new day or time" in out["result"]
    assert not out.get("needs_confirmation") and store.writes == []


def test_a_yes_with_no_offer_or_no_turn_count_changes_nothing(store, turns):
    store.tasks = [_task("task-1")]
    turns.begin("move it")
    turns.end("Want me to close that task?")
    turns.begin("Yes")
    out = _send(CLOSE)                                         # nothing offered before (a restart): offered now
    assert out["failed"] and out["needs_confirmation"] and store.tasks[0]["status"] == "todo"
    import chief_holds
    turns.offer("cancel_my_event", event="Staff meeting")
    chief_holds.set_this_turn(None)                            # a path with no counted turn: never a yes
    assert _send(CLOSE)["failed"] and store.tasks[0]["status"] == "todo"


def test_off_changes_no_task(store, turns, monkeypatch):
    store.tasks = [_task("task-1")]
    turns.offer()
    turns.begin("Yes")
    monkeypatch.setenv("OWN_EVENTS", "off")
    assert oe.turn_line(BIZ, ME, "Yes", False) == ""
    for out in (run("move_my_event", event="Staff meeting", time="2 PM"), _send(CLOSE), _send(MOVE)):
        assert out["failed"] and oe.NOT_ON in out["result"]
    assert store.tasks[0]["status"] == "todo" and store.writes == []


@pytest.mark.parametrize("title,clock,name", [
    ("Staff meeting, 7:00 PM", (19, 0), "Staff meeting"), ("Staff meeting at 7pm", (19, 0), "Staff meeting"),
    ("7 PM staff meeting", (19, 0), "staff meeting"), ("Board - 19:00", (19, 0), "Board"),
    ("1:1 with Kim", None, "1:1 with Kim"), ("Lunch at 12:30", None, "Lunch at 12:30")])
def test_the_time_in_a_tasks_name(title, clock, name):
    got, rest = oe.task_time(title)
    assert (got and (got.hour, got.minute)) == (clock and clock) or (got is None and clock is None)
    assert rest == name
