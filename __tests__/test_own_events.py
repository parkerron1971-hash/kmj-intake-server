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
        rows = self.rows if table == "own_events" else self.tasks
        got = [dict(r) for r in rows if self._keeps(r, f)]
        return sorted(got, key=lambda r: str(r.get("starts_at") or "")) if table == "own_events" else got

    def post(self, path, body, prefer=None, redact=False):
        self.n += 1
        row = {"id": f"ev-{self.n}", "cancelled_at": None, **body}
        self.rows.append(row)
        self.writes.append(("post", body))
        return [dict(row)]

    def patch(self, path, body, redact=False):
        _, f = self._filters(path)
        hit = [r for r in self.rows if self._keeps(r, f)]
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

def test_off_by_default_and_off_is_silent(store, monkeypatch):
    monkeypatch.delenv("OWN_EVENTS", raising=False)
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
    assert week == "Tue Dec 8, 7:00 PM: Staff meeting"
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
