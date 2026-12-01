# __tests__/test_chief_today_on_the_business_clock.py
#
# Kevin's eighth test call, 2026-12-01 01:43 UTC: 8:43 PM on Monday, November 30, in Michigan. Asked when the
# Sunday after this one is, Chief said "December 13" (right) and "Today is Tuesday, December 1" (wrong). The
# turn was told the date in UTC and nothing else, so every evening Chief's "today" was tomorrow.
#
#   * the turn's time block says today's date, weekday and time on the business's own clock, and its zone;
#   * no UTC at all: a run_at is written on that clock and the scheduler places it;
#   * a clock that can't be read is said as UTC, never guessed;
#   * the hints (early morning, late in the day, Monday, Friday) follow the business's clock too.

from __future__ import annotations

import asyncio
import datetime as dt
from zoneinfo import ZoneInfo

import pytest

import chief_of_staff as chief

BIZ = {"id": "biz-1", "owner_id": "user-1", "settings": {}}


def _at(moment: dt.datetime):
    class Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)
    return Frozen


@pytest.fixture
def world(monkeypatch):
    import business_marketing
    state = {"zone": ZoneInfo("America/Detroit"), "reads": 0}

    def business_tz(row):
        state["reads"] += 1
        if state["zone"] is None:
            raise RuntimeError("unread")
        return state["zone"]

    async def no_rows(*a, **k):
        return []
    monkeypatch.setattr(business_marketing, "business_tz", business_tz)
    monkeypatch.setattr(chief, "_sb", no_rows)
    chief._CLOCK_SEEN.clear()
    yield state
    chief._CLOCK_SEEN.clear()


def _block(monkeypatch, moment):
    monkeypatch.setattr(chief, "datetime", _at(moment))
    return asyncio.run(chief._get_time_context(None, BIZ["id"], BIZ))


CALL_8 = dt.datetime(2026, 12, 1, 1, 43, tzinfo=dt.timezone.utc)


def test_call_eights_moment_is_monday_evening_not_tuesday(world, monkeypatch):
    block = _block(monkeypatch, CALL_8)
    assert block.startswith("TIME CONTEXT:\n- Today is Monday, 2026-11-30, on this business's own clock "
                            "(America/Detroit). It is about 8:43 PM there.")
    assert "Tuesday" not in block and "UTC" not in block, "no UTC anywhere: there is no sum for Chief to do"
    assert "tomorrow at nine in the morning is 2026-12-01T09:00:00" in block and "no Z and no offset" in block
    assert "It's late in the day" in block and "It's Monday" in block


def test_before_this_change_the_same_moment_read_tuesday():
    """What the turn was told on the call, kept here as the record of the fault."""
    assert f"Today is {CALL_8.strftime('%A')}, {CALL_8.date().isoformat()} (UTC)." == "Today is Tuesday, 2026-12-01 (UTC)."


@pytest.mark.parametrize("zone,moment,said", [
    ("America/Los_Angeles", dt.datetime(2026, 12, 1, 1, 43, tzinfo=dt.timezone.utc),
     "Today is Monday, 2026-11-30, on this business's own clock (America/Los_Angeles). It is about 5:43 PM there."),
    ("Pacific/Auckland", dt.datetime(2026, 11, 30, 19, 5, tzinfo=dt.timezone.utc),
     "Today is Tuesday, 2026-12-01, on this business's own clock (Pacific/Auckland). It is about 8:05 AM there."),
    ("America/Detroit", dt.datetime(2026, 7, 4, 16, 0, tzinfo=dt.timezone.utc),
     "Today is Saturday, 2026-07-04, on this business's own clock (America/Detroit). It is about 12:00 PM there."),
])
def test_the_day_and_the_hour_follow_the_business(world, monkeypatch, zone, moment, said):
    world["zone"] = ZoneInfo(zone)
    assert said in _block(monkeypatch, moment)


def test_the_hints_follow_the_business_clock_too(world, monkeypatch):
    world["zone"] = ZoneInfo("Pacific/Auckland")
    block = _block(monkeypatch, dt.datetime(2026, 11, 30, 19, 5, tzinfo=dt.timezone.utc))    # 8:05 AM Tuesday there
    assert "It's early morning" in block and "It's Monday" not in block and "late in the day" not in block


def test_a_clock_that_cannot_be_read_is_said_as_utc_never_guessed(world, monkeypatch):
    world["zone"] = None
    block = _block(monkeypatch, CALL_8)
    assert "Today is Tuesday, 2026-12-01 (UTC; this business's own clock could not be read)." in block
    assert "on this business's own clock (" not in block
    assert BIZ["id"] not in chief._CLOCK_SEEN, "a failed read is not kept"


def test_the_clock_is_read_once_in_ten_minutes(world, monkeypatch):
    for _ in range(4):
        _block(monkeypatch, CALL_8)
    assert world["reads"] == 1 and chief._CLOCK_SECONDS == 600


def test_the_iso_date_the_manual_points_to_is_still_there(world, monkeypatch):
    """Tasks and due dates count "from today's date in TIME CONTEXT" (chief_prompt): still a YYYY-MM-DD."""
    assert "2026-11-30" in _block(monkeypatch, CALL_8)


def test_the_turn_hands_the_block_the_business_it_already_read():
    import inspect
    assert "_get_time_context(client, biz_id, biz)" in inspect.getsource(chief)


# ─── A run_at is written on the business's own clock, and the server places it ───────────────────────────
# Measured on the real prompt at 9 PM Monday in Michigan: told the date in UTC, "remind me tomorrow morning
# at 9" was scheduled for Wednesday 2 of 3 times; told the date on the church's clock and left to convert,
# it said "9 AM on your clock is 14:00 UTC" out loud 3 of 3 times. So Chief no longer converts anything.

import chief_hold_words  # noqa: E402
import chief_strategy_actions as csa  # noqa: E402

UTC = dt.timezone.utc


@pytest.fixture
def detroit(monkeypatch):
    import group_gatherings
    state = {"zone": ZoneInfo("America/Detroit")}
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: state["zone"])
    return state


@pytest.mark.parametrize("raw,moment", [
    ("2026-12-01T09:00:00", dt.datetime(2026, 12, 1, 14, 0, tzinfo=UTC)),          # winter: five hours behind
    ("2026-07-04T09:00:00", dt.datetime(2026, 7, 4, 13, 0, tzinfo=UTC)),           # summer: four
    ("2026-12-01T09:00", dt.datetime(2026, 12, 1, 14, 0, tzinfo=UTC)),
    ("2026-12-01T14:00:00Z", dt.datetime(2026, 12, 1, 14, 0, tzinfo=UTC)),         # a Z is exactly that moment
    ("2026-12-01T09:00:00-05:00", dt.datetime(2026, 12, 1, 14, 0, tzinfo=UTC)),    # so is an offset
])
def test_a_plain_time_is_on_the_business_clock_and_a_marked_one_is_exact(detroit, raw, moment):
    assert csa.run_at_moment({"id": "b"}, raw) == moment


def test_the_same_plain_time_lands_at_another_hour_for_another_business(detroit):
    detroit["zone"] = ZoneInfo("America/Los_Angeles")
    assert csa.run_at_moment({"id": "b"}, "2026-12-01T09:00:00") == dt.datetime(2026, 12, 1, 17, 0, tzinfo=UTC)


def test_a_plain_time_is_never_placed_on_a_guessed_clock(detroit):
    detroit["zone"] = None
    with pytest.raises(LookupError):
        csa.run_at_moment({"id": "b"}, "2026-12-01T09:00:00")
    assert csa.run_at_moment({"id": "b"}, "2026-12-01T14:00:00Z") == dt.datetime(2026, 12, 1, 14, 0, tzinfo=UTC)
    with pytest.raises(ValueError):
        csa.run_at_moment({"id": "b"}, "next Tuesday")


def _schedule(monkeypatch, run_at):
    import sb_clients
    saved = []
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body: saved.append(body) or [dict(body, id="s1")])
    res = asyncio.run(csa.handle_schedule_action(None, {"id": "b", "owner_id": "o"}, {
        "run_at": run_at, "label": "Remind: call the plumber",
        "action": {"type": "notify_practitioner", "title": "Call the plumber"}}))
    return res, saved


def test_tomorrow_at_nine_is_scheduled_for_nine_where_the_church_is(detroit, monkeypatch):
    res, saved = _schedule(monkeypatch, "2099-12-01T09:00:00")
    assert not res.get("failed"), res
    assert saved[0]["run_at"].startswith("2099-12-01T14:00:00"), "stored as the moment, as before"
    assert "December 1 at 9:00 AM" in res["say"] and "UTC" not in res["say"] + res["label"] + res["result"]


def test_a_clock_that_cannot_be_read_schedules_nothing_and_says_so(detroit, monkeypatch):
    detroit["zone"] = None
    res, saved = _schedule(monkeypatch, "2099-12-01T09:00:00")
    assert res["failed"] and "couldn't read this business's clock" in res["result"] and saved == []


def test_the_hold_reads_a_plain_time_the_same_way(detroit):
    said = chief_hold_words.says({"id": "b"}, {
        "type": "schedule_action", "run_at": "2099-12-01T09:00:00", "label": "x",
        "action": {"type": "notify_practitioner", "title": "Call the plumber"}})
    assert said == "schedule a reminder to your phone and the app for Tuesday, December 1 at 9:00 AM (“Call the plumber”)"


def test_the_manual_tells_chief_to_write_the_time_as_it_is_said():
    import inspect

    import chief_prompt
    src = inspect.getsource(chief_prompt)
    assert "run_at is the day and time ON THEIR OWN CLOCK, written plainly with no Z and no offset" in src
    assert "as UTC ISO" not in src
    assert '"run_at":"2026-07-11T09:00:00"' in src
