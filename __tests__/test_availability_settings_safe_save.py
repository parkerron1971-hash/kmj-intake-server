"""Booking hours and the time zone never wipe a business's other settings (review of the own-events launch,
2026-12-08).

The save wrote the business's whole settings back after reading them, and a read that failed was taken for empty
settings, so a failed read and a working write wiped every other setting. The load did the same with the hours, so
saving one day after a failed load wiped the rest. Pins: a failed read, an empty read or settings that aren't an
object write nothing and say so; a write that doesn't answer with the changed row is never "updated"; a normal save
keeps every other setting; list_availability never calls a failed read "open by default".
"""
import asyncio
import copy

import pytest

import chief_offering_actions as coa

BIZ = {"id": "biz-1"}
SETTINGS = {
    "brand_kit": {"colors": {"primary": "#123456"}},
    "news": [{"title": "Kept"}],
    "member_app": {"on": True},
    "availability": {
        "timezone": "America/Chicago",
        "weekly": {"mon": [{"start": "09:00", "end": "17:00"}]},
        "blocks": [{"start": "2026-12-01", "end": "2026-12-02", "reason": None}],
        "slot_granularity_min": 30,
    },
}

VERBS = [
    ("set_availability_day", {"day": "tue", "hours": [{"start": "10:00", "end": "14:00"}]}),
    ("set_availability_override", {"date": "2026-12-24", "hours": []}),
    ("add_block_range", {"start": "2026-12-24", "end": "2026-12-26", "reason": "Christmas"}),
    ("remove_block_range", {"start": "2026-12-01"}),
    ("set_slot_granularity", {"minutes": 15}),
    ("set_lead_time", {"minutes": 60}),
    ("set_business_timezone", {"timezone": "America/New_York"}),
]


class _Db:
    """The business row. `reads` scripts what each read answers in turn (then the row itself); `write` scripts
    what the write answers (None: the row as changed)."""

    def __init__(self, settings):
        self.settings = copy.deepcopy(settings)
        self.reads = []
        self.write = None
        self.writes = []

    def get(self, path, **_):
        assert path.startswith("/businesses?id=eq.biz-1&select=settings")
        if self.reads:
            return self.reads.pop(0)
        return [{"settings": copy.deepcopy(self.settings)}]

    def patch(self, path, body, **_):
        assert path == "/businesses?id=eq.biz-1"
        self.writes.append(copy.deepcopy(body))
        if self.write is not None:
            return self.write
        self.settings = copy.deepcopy(body["settings"])
        return [{"id": "biz-1", "settings": copy.deepcopy(self.settings)}]


@pytest.fixture
def db(monkeypatch):
    d = _Db(SETTINGS)
    monkeypatch.setattr(coa.sb_clients, "sb_get_as_service", d.get)
    monkeypatch.setattr(coa.sb_clients, "sb_patch_as_service", d.patch)
    return d


def _run(verb, action):
    return asyncio.run(getattr(coa, f"handle_{verb}")(None, BIZ, dict(action)))


# ─── a normal save keeps every other setting ───────────────────────

@pytest.mark.parametrize("verb,action", VERBS)
def test_a_normal_save_keeps_every_other_setting(db, verb, action):
    out = _run(verb, action)
    assert not out.get("failed"), out
    assert len(db.writes) == 1
    for key in ("brand_kit", "news", "member_app"):
        assert db.settings[key] == SETTINGS[key]


def test_saving_one_day_keeps_the_other_days_and_the_time_zone(db):
    out = _run("set_availability_day", {"day": "tue", "hours": [{"start": "10:00", "end": "14:00"}]})
    assert out["result"] == "updated"
    av = db.settings["availability"]
    assert av["weekly"]["mon"] == [{"start": "09:00", "end": "17:00"}]
    assert av["weekly"]["tue"] == [{"start": "10:00", "end": "14:00"}]
    assert av["timezone"] == "America/Chicago" and av["blocks"] == SETTINGS["availability"]["blocks"]


def test_a_business_with_no_settings_yet_saves(db):
    db.settings = None
    db.reads = [[{"settings": None}], [{"settings": None}]]
    out = _run("set_business_timezone", {"timezone": "America/New_York"})
    assert out["result"] == "updated"
    assert db.writes == [{"settings": {"availability": {"timezone": "America/New_York"}}}]


# ─── a read that failed writes nothing ─────────────────────────────

@pytest.mark.parametrize("answer", [None, [], [{"settings": "not an object"}], {"message": "error"}],
                         ids=["failed", "no row", "settings not an object", "not a list"])
@pytest.mark.parametrize("verb,action", VERBS)
def test_a_failed_or_empty_read_writes_nothing_and_says_so(db, verb, action, answer):
    db.reads = [answer]
    out = _run(verb, action)
    assert out["failed"] and out["result"] == coa._NOT_READ
    assert "updated" not in out["result"]
    assert db.writes == [] and db.settings == SETTINGS


@pytest.mark.parametrize("answer", [None, []], ids=["failed", "no row"])
@pytest.mark.parametrize("verb,action", VERBS)
def test_when_the_saves_own_read_fails_nothing_is_written(db, verb, action, answer):
    # The load worked; the save's read of the whole settings didn't. The old code wrote {"availability": ...} over
    # everything else here.
    db.reads = [[{"settings": copy.deepcopy(SETTINGS)}], answer]
    out = _run(verb, action)
    assert out["failed"] and out["result"] == coa._NOT_READ
    assert db.writes == [] and db.settings == SETTINGS


# ─── a write that failed is never "updated" ────────────────────────

@pytest.mark.parametrize("answer", [[], {"message": "error"}], ids=["no row changed", "not a list"])
@pytest.mark.parametrize("verb,action", VERBS)
def test_a_write_that_didnt_land_is_never_updated(db, verb, action, answer):
    db.write = answer
    out = _run(verb, action)
    assert out["failed"] and out["result"] == coa._NOT_SAVED
    assert out.get("result") not in ("updated", "added", "removed")
    assert db.settings == SETTINGS


def test_a_failed_write_says_it_may_not_have_saved(db, monkeypatch):
    # The helper answers None on an error; a write that went through before the error is possible, so the words are
    # "couldn't confirm", and the settings are left for them to look at.
    monkeypatch.setattr(coa.sb_clients, "sb_patch_as_service", lambda *a, **k: None)
    out = _run("set_business_timezone", {"timezone": "America/New_York"})
    assert out["failed"] and out["result"] == coa._NOT_SAVED
    assert "couldn't confirm" in out["result"] and "booking hours" in out["result"]


# ─── reading the hours ─────────────────────────────────────────────

@pytest.mark.parametrize("answer", [None, [], [{"settings": "not an object"}]])
def test_list_availability_never_calls_a_failed_read_open_by_default(db, answer):
    db.reads = [answer]
    out = _run("list_availability", {})
    assert out["failed"] and "couldn't read your booking hours" in out["result"]
    assert "open by default" not in str(out)


def test_list_availability_with_nothing_saved_is_still_open_by_default(db):
    db.reads = [[{"settings": {"brand_kit": {}}}]]
    out = _run("list_availability", {})
    assert not out.get("failed") and "open by default" in out["label"]


def test_the_load_tells_a_failed_read_from_nothing_saved(db):
    db.reads = [None, [], [{"settings": {}}], [{"settings": None}], [{"settings": {"availability": None}}]]
    got = [coa._load_availability_settings("biz-1") for _ in range(5)]
    assert got == [None, None, {}, {}, {}]
    assert coa._load_availability_settings("biz-1") == SETTINGS["availability"]
