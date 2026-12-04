"""scripts/move_life_event_room.py (Kevin, 2026-12-04): a life event that
needed the building, filed before #2259, moves its room out of Prayer & care
and into Rooms & spaces. Pins:

  1. without --apply it reads and writes nothing
  2. the room is filed the way a member's own ask files it (requested, kind
     use, theirs), the office is told once, and every record says what moved
  3. run again, nothing new is written or sent
  4. a duplicate that isn't the same ask, or a taken room, stops it first
  5. the booking's note never carries what the member wrote
"""
import importlib.util
import pathlib
from datetime import datetime, timedelta, timezone

import pytest

from __tests__.test_member_asks import ANA, BEN, BIZ, HALL, NY, fake  # noqa: F401 (fixture)
import member_asks as ma
import member_push

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("move_life_event_room", ROOT / "scripts" / "move_life_event_room.py")
mv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mv)

KEEP, DUP = "aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002"
WORDS = "Wedding for my brother, the whole family coming"


def _day(days=40):
    return (datetime.now(NY).date() + timedelta(days=days)).isoformat()


def _ask(fake, rid, *, ago, contact=ANA, day=None, pick="A wedding", words=WORDS):
    return fake.add("ministry_care_requests", id=rid, business_id=BIZ, contact_id=contact, status="new",
                    created_at=(datetime.now(timezone.utc) - timedelta(days=ago)).isoformat(),
                    submission={"name": "Ana Rivers", "email": "ana@example.com", "phone": "555 010 2030",
                                "request": words, "kind": "life_event", "life_event": pick,
                                "date": day or _day(), "confidential": "yes", "source": "Member app, Ask the church"})


@pytest.fixture
def setup(fake, monkeypatch):
    fake.t["ministry_care_notes"] = []
    fake.sent = []
    monkeypatch.setattr(member_push, "send", lambda biz, kind, **kw: fake.sent.append((kind, kw)) or 1)
    _ask(fake, KEEP, ago=2)
    _ask(fake, DUP, ago=0, words="Trying to book your church for a wedding")
    return fake


def _run(apply=True, dups=(DUP,), space=HALL):
    return mv.move(BIZ, KEEP, list(dups), space, "14:00", "16:00", "Kevin", apply=apply)


def test_without_apply_it_only_reads(setup):
    plan = _run(apply=False)
    assert plan["room"] == "Fellowship Hall" and plan["member"] == "Ana" and plan["taken"] is False
    assert plan["keep"] == KEEP and plan["duplicates"] == [DUP] and "2:00 PM" in plan["when"]
    assert not setup.writes and not setup.told and not setup.sent


def test_the_room_is_filed_as_a_members_ask_and_every_record_says_so(setup):
    later = ma._later
    out = _run()
    assert ma._later is later          # the office notice ran here; the module is as it was
    [b] = setup.t["church_space_bookings"]
    assert (b["status"], b["kind"], b["contact_id"], b["space_id"], b["title"]) == \
        ("requested", "use", ANA, HALL, "A wedding")
    assert out["booking"] == b["id"] and out["closed"] == [DUP]
    assert mv.MARK in b["notes"] and "Plan a life event (A wedding)" in b["notes"] and "as Kevin asked" in b["notes"]
    # The office hears once, as for any member's room ask.
    [(biz, area, title, body, *_)] = setup.told
    assert (area, title) == ("office", "A room request") and "Ana asked for Fellowship Hall" in body
    keep = next(r for r in setup.t["ministry_care_requests"] if r["id"] == KEEP)
    dup = next(r for r in setup.t["ministry_care_requests"] if r["id"] == DUP)
    assert keep["status"] == "new" and keep["submission"]["room"] == "Fellowship Hall"
    assert "2:00 PM" in keep["submission"]["room_time"] and keep["submission"]["request"] == WORDS
    assert dup["status"] == "closed" and dup["status_changed_at"]
    notes = {n["request_id"]: n for n in setup.t["ministry_care_notes"]}
    assert notes[KEEP]["body"].startswith(mv.MARK) and "closed as a duplicate" in notes[KEEP]["body"]
    assert notes[DUP]["body"].startswith(mv.CLOSED) and "Rooms & spaces" in notes[DUP]["body"]
    assert {n["author_id"] for n in notes.values()} == {"owner"}
    # The member hears once, in the church's conversation with them.
    [(kind, kw)] = setup.sent
    assert kind == "announcements" and kw["contact_ids"] == [ANA] and kw["ref_id"] == f"room-moved:{b['id']}"
    assert "Fellowship Hall" in kw["body"] and "say yes" in kw["body"]


def test_run_again_changes_nothing(setup):
    _run()
    before = (len(setup.t["church_space_bookings"]), len(setup.t["ministry_care_notes"]), len(setup.told))
    notes = setup.t["church_space_bookings"][0]["notes"]
    _run()
    assert (len(setup.t["church_space_bookings"]), len(setup.t["ministry_care_notes"]), len(setup.told)) == before
    assert setup.t["church_space_bookings"][0]["notes"] == notes
    # A second send carries the same ref_id: member_push sends it once.
    assert len({kw["ref_id"] for _, kw in setup.sent}) == 1


@pytest.mark.parametrize("other", [{"contact": BEN}, {"day": _day(41)}, {"pick": "A funeral"}])
def test_a_duplicate_that_isnt_the_same_ask_stops_it_first(setup, other):
    odd = "aaaaaaaa-0000-4000-8000-000000000003"
    _ask(setup, odd, ago=1, **other)
    setup.writes.clear()
    with pytest.raises(SystemExit, match="isn't the same ask"):
        _run(dups=(odd,))
    assert not setup.writes and not setup.told and not setup.sent


def test_a_taken_room_stops_it_first(setup):
    day = datetime.fromisoformat(_day()).date()
    setup.add("church_space_bookings", business_id=BIZ, space_id=HALL, status="booked", title="Choir",
              start_at=datetime(day.year, day.month, day.day, 13, 0, tzinfo=NY).isoformat(),
              end_at=datetime(day.year, day.month, day.day, 15, 0, tzinfo=NY).isoformat())
    assert _run(apply=False)["taken"] is True
    setup.writes.clear()
    with pytest.raises(SystemExit, match="taken"):
        _run()
    assert not setup.writes and not setup.told and not setup.sent


def test_the_booking_never_carries_the_members_words(setup):
    _run()
    b = setup.t["church_space_bookings"][0]
    assert "brother" not in (b["notes"] + b["title"]) and "family" not in b["notes"]
