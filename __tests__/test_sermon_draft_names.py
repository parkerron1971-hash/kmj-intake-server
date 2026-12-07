"""A stream's sermon draft arrives named from Sunday's plan
(sermon_draft_names.py, stream_relay_router._sermon_draft; mission M-13).

Pins:
  * the names are the plan's own: the longest words item is the message,
    its `who` the speaker, the first Scripture item with a reference the
    passage; a template's placeholder ("Sermon") is not a title
  * the plan is the church's own service that day on its own clock, never
    a template, an archived one or another church's; with two services,
    the one starting nearest the stream
  * no plan, a failed read, or the switch off: the draft is named for the
    day, exactly as before, and a recording is never held up
  * the speaker, the passage and the current series go on only while the
    draft is unpublished and that field is still blank
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import sb_clients  # noqa: E402
import sermon_draft_names as sdn  # noqa: E402
import stream_relay_router as sr  # noqa: E402
from test_church_roles import FakeDB  # noqa: E402

BIZ = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
NY = ZoneInfo("America/New_York")
SUNDAY = datetime(2026, 11, 29, 10, 28, tzinfo=NY)            # the stream started
ITEMS = [
    {"id": "i1", "kind": "song", "title": "Great Is Thy Faithfulness", "minutes": 5},
    {"id": "i2", "kind": "text", "title": "Welcome", "minutes": 3, "who": "Min. Renee Ellis"},
    {"id": "i3", "kind": "scripture", "ref": "Romans 8:1–11", "minutes": 2},
    {"id": "i4", "kind": "text", "title": "  No   Condemnation ", "minutes": 35, "who": "Pastor Dana Reyes"},
    {"id": "i5", "kind": "scripture", "ref": "Psalm 23", "minutes": 1},
]
SERMON = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


def plan(pid, starts, items=ITEMS, biz=BIZ, **kw):
    return {"id": pid, "business_id": biz, "starts_at": starts, "items": items, "is_template": False,
            "archived_at": None, "kind": "service", **kw}


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(
        worship_services=[plan("p1", "2026-11-29T15:30:00+00:00")],   # 10:30 in New York
        sermons=[{"id": SERMON, "business_id": BIZ, "title": "No Condemnation", "published": False,
                  "speaker": "", "scripture": "", "series_id": None}],
        sermon_series=[{"id": "s-now", "business_id": BIZ, "title": "Grace Upon Grace", "is_current": True},
                       {"id": "s-old", "business_id": BIZ, "title": "Rooted", "is_current": False},
                       {"id": "s-theirs", "business_id": OTHER, "title": "Theirs", "is_current": True}],
    )
    for verb in ("get", "post", "patch", "delete"):
        monkeypatch.setattr(sb_clients, f"sb_{verb}_as_service", getattr(fake, verb))
    monkeypatch.setenv("SERMON_PICTURES", "on")
    monkeypatch.setattr("serve_dates.plans_only", lambda: "")
    return fake


def _draft(db):
    return db.t["sermons"][0]


# ─── what the plan says ──────────────────────────────────────────────


def test_the_names_are_the_plans_own():
    assert sdn.names_in(ITEMS) == {"title": "No Condemnation", "speaker": "Pastor Dana Reyes", "scripture": "Romans 8:1–11"}


@pytest.mark.parametrize("title", ["Sermon", "the message", "MESSAGE:", "Preaching", "Sermon notes", ""])
def test_a_templates_placeholder_is_not_a_title(title):
    got = sdn.names_in([{"kind": "text", "title": title, "minutes": 30, "who": "Pastor Dana Reyes"}])
    assert got["title"] == "" and got["speaker"] == "Pastor Dana Reyes"


@pytest.mark.parametrize("items", [None, [], "x", [1, None], [{"kind": "song", "title": "A song"}],
                                   [{"kind": "text", "title": "Word", "minutes": "soon"}]])
def test_a_plan_with_no_message_gives_no_title(items):
    assert sdn.names_in(items)["title"] == ""


def test_long_words_are_cut_to_what_the_table_takes():
    got = sdn.names_in([{"kind": "text", "title": "t" * 400, "who": "w" * 400, "minutes": 1},
                        {"kind": "scripture", "ref": "r" * 400}])
    assert (len(got["title"]), len(got["speaker"]), len(got["scripture"])) == (160, 100, 160)


# ─── which plan ──────────────────────────────────────────────────────


def test_that_days_plan_on_the_churchs_own_clock(db):
    assert sdn.from_plan(BIZ, SUNDAY)["title"] == "No Condemnation"
    # A Saturday-night plan (still Saturday in New York, already Sunday in UTC) is not Sunday's.
    db.t["worship_services"][:] = [plan("sat", "2026-11-29T03:00:00+00:00",
                                        [{"kind": "text", "title": "Saturday Night", "minutes": 30}])]
    assert sdn.from_plan(BIZ, SUNDAY) == {}
    assert sdn.from_plan(BIZ, datetime(2026, 11, 28, 22, 0, tzinfo=NY))["title"] == "Saturday Night"


def test_never_a_template_an_archived_plan_or_another_churchs(db):
    other = [{"kind": "text", "title": "Not This One", "minutes": 40}]
    db.t["worship_services"][:] = [
        plan("tpl", "2026-11-29T15:30:00+00:00", other, is_template=True),
        plan("old", "2026-11-29T15:30:00+00:00", other, archived_at="2026-11-20T00:00:00+00:00"),
        plan("theirs", "2026-11-29T15:30:00+00:00", other, biz=OTHER)]
    assert sdn.from_plan(BIZ, SUNDAY) == {}


def test_with_two_services_the_one_nearest_the_stream(db):
    db.t["worship_services"][:] = [
        plan("early", "2026-11-29T13:00:00+00:00", [{"kind": "text", "title": "The 8 o'clock", "minutes": 30}]),
        plan("late", "2026-11-29T16:00:00+00:00", [{"kind": "text", "title": "The 11 o'clock", "minutes": 30}])]
    assert sdn.from_plan(BIZ, SUNDAY)["title"] == "The 11 o'clock"
    assert sdn.from_plan(BIZ, datetime(2026, 11, 29, 7, 55, tzinfo=NY))["title"] == "The 8 o'clock"


def test_no_plan_a_failed_read_or_the_switch_off_is_nothing(db, monkeypatch):
    assert sdn.from_plan(BIZ, datetime(2026, 12, 6, 10, 30, tzinfo=NY)) == {}
    assert sdn.from_plan(BIZ, datetime(2026, 11, 29, 10, 30)) == {}, "a time with no clock names nothing"
    monkeypatch.setenv("SERMON_PICTURES", "off")
    assert sdn.from_plan(BIZ, SUNDAY) == {}
    monkeypatch.setenv("SERMON_PICTURES", "on")
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: None)
    assert sdn.from_plan(BIZ, SUNDAY) == {}


def test_owner_mode_is_the_platform_owners_own_churches(db, monkeypatch):
    monkeypatch.setenv("SERMON_PICTURES", "owner")
    monkeypatch.setattr("member_asks.platform_church", lambda b: str(b) == BIZ)
    assert sdn.from_plan(BIZ, SUNDAY)["title"] == "No Condemnation" and sdn.from_plan(OTHER, SUNDAY) == {}
    monkeypatch.delenv("SERMON_PICTURES")
    assert sdn.mode() == "on"                # every church since 2026-12-01


# ─── onto the draft ──────────────────────────────────────────────────


def test_the_speaker_the_passage_and_the_current_series_go_on_a_blank_draft(db):
    sdn.fill(BIZ, SERMON, sdn.from_plan(BIZ, SUNDAY))
    d = _draft(db)
    assert (d["speaker"], d["scripture"], d["series_id"]) == ("Pastor Dana Reyes", "Romans 8:1–11", "s-now")


def test_what_a_person_typed_is_never_overwritten(db):
    _draft(db).update(speaker="Rev. Marcus Tate", series_id="s-old")
    sdn.fill(BIZ, SERMON, sdn.from_plan(BIZ, SUNDAY))
    d = _draft(db)
    assert d["speaker"] == "Rev. Marcus Tate" and d["series_id"] == "s-old" and d["scripture"] == "Romans 8:1–11"


def test_a_published_sermon_is_left_alone(db):
    _draft(db)["published"] = True
    sdn.fill(BIZ, SERMON, sdn.from_plan(BIZ, SUNDAY))
    assert (_draft(db)["speaker"], _draft(db)["series_id"]) == ("", None)


def test_before_the_current_series_column_exists_nothing_is_written_for_it(db, monkeypatch):
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda p, **k: None if p.startswith("/sermon_series") else real(p, **k))
    sdn.fill(BIZ, SERMON, {"speaker": "Pastor Dana Reyes"})
    assert _draft(db)["speaker"] == "Pastor Dana Reyes" and _draft(db)["series_id"] is None


def test_fill_is_quiet_when_the_database_is_not(db, monkeypatch):
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda *a, **k: 1 / 0)
    sdn.fill(BIZ, SERMON, {"speaker": "x"})
    sdn.fill(BIZ, None, {"speaker": "x"})
    monkeypatch.setenv("SERMON_PICTURES", "off")
    sdn.fill(BIZ, SERMON, {"speaker": "x"})


# ─── in the stream relay ─────────────────────────────────────────────


def test_the_recordings_draft_takes_the_plans_title(db, monkeypatch):
    monkeypatch.setattr(sr, "_church_tz", lambda biz: NY)
    session = {"id": "99999999-9999-4999-8999-999999999999", "business_id": BIZ, "started_at": "2026-11-29T15:28:00+00:00"}
    draft = sr._sermon_draft(BIZ, session)
    assert draft["title"] == "No Condemnation" and draft["preached_on"] == "2026-11-29"
    assert draft["video_url"] == sr.watch_url(session["id"])
    sr._name_draft(BIZ, SERMON, session)
    assert _draft(db)["speaker"] == "Pastor Dana Reyes" and _draft(db)["series_id"] == "s-now"


@pytest.mark.parametrize("how", ["off", "no plan", "read fails", "names blow up"])
def test_without_a_plan_the_draft_is_named_for_the_day_as_before(db, monkeypatch, how):
    monkeypatch.setattr(sr, "_church_tz", lambda biz: NY)
    if how == "off":
        monkeypatch.setenv("SERMON_PICTURES", "off")
    elif how == "no plan":
        db.t["worship_services"].clear()
    elif how == "read fails":
        monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: None)
    else:
        monkeypatch.setattr(sdn, "from_plan", lambda *a: 1 / 0)
    session = {"id": "99999999-9999-4999-8999-999999999999", "business_id": BIZ, "started_at": "2026-11-29T15:28:00+00:00"}
    assert sr._sermon_draft(BIZ, session) == {"title": "Service, November 29, 2026", "preached_on": "2026-11-29",
                                              "video_url": sr.watch_url(session["id"])}
    sr._name_draft(BIZ, SERMON, session)     # never raises
    if how != "no plan":
        assert _draft(db)["speaker"] == ""
