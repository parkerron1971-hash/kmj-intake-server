"""An event stays until midnight on the church's own clock
(events_rsvp_router.church_today).

The server runs on UTC, where 8:30 PM in New York is already tomorrow: a
Tuesday night event left Home, Connect, Events and the public page, and
refused "I'm coming", before it began. Kevin, 2026-12-08: "yes fix the early
cutoff next and push to every church".

Pins, at 8:30 PM on the event's day (New York, and Los Angeles):
  * it is still listed (the member app, the public page) and still takes an
    answer and a sign-up; one minute past the church's midnight it doesn't
  * the words say Today, not "in -1 days" and not yesterday's count
  * the church's zone: its own row when it's in hand (no read), else one read
    kept ten minutes; a failed read never hides an event, and isn't kept
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
from datetime import date, datetime, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import church_event_signups as ces  # noqa: E402
import events_rsvp_router as er  # noqa: E402
import member_cache  # noqa: E402
import member_lumen_watch as mlw  # noqa: E402
import member_portal_church as mpc  # noqa: E402
import member_portal_sermons as mps  # noqa: E402
import sb_clients  # noqa: E402

BIZ = "11111111-1111-4111-8111-111111111111"
MOD = "33333333-3333-4333-8333-333333333333"
ME = {"id": "c1", "name": "Ana Rivers", "email": "ana@example.com", "phone": ""}
DAY = "2026-12-08"
NY, LA = "America/New_York", "America/Los_Angeles"
# (the church's zone, 8:30 PM there on the 8th, 12:01 AM there on the 9th)
EVENINGS = [(NY, datetime(2026, 12, 9, 1, 30, tzinfo=timezone.utc), datetime(2026, 12, 9, 5, 1, tzinfo=timezone.utc)),
            (LA, datetime(2026, 12, 9, 4, 30, tzinfo=timezone.utc), datetime(2026, 12, 9, 8, 1, tzinfo=timezone.utc))]


class Church:
    """One church, one events room, one event on the 8th."""

    def __init__(self, zone):
        self.settings = {"availability": {"timezone": zone}, "events_public": {"enabled": True}}
        self.entry = {"id": "e1", "module_id": MOD, "business_id": BIZ, "updated_at": "r1", "status": "active",
                      "data": {"title": "Night of Prayer", "date": f"{DAY}T20:00", "signups": []}}
        self.zone_reads, self.down = 0, False

    def get(self, path, *a, **k):
        if path.startswith("/businesses"):
            self.zone_reads += 1
            return None if self.down else [{"id": BIZ, "name": "First Light", "type": "church", "settings": self.settings}]
        if path.startswith("/custom_modules"):
            return [{"id": MOD, "name": "Events", "archetype_params": {}}]
        if path.startswith("/module_entries"):
            return [dict(self.entry, data=dict(self.entry["data"]))]
        return []

    def patch(self, path, body, *a, **k):
        self.entry["data"] = body["data"]
        return [self.entry]


@pytest.fixture(params=EVENINGS, ids=["new_york", "los_angeles"])
def church(request, monkeypatch):
    zone, evening, after = request.param
    c = Church(zone)
    c.zone, c.evening, c.after = zone, evening, after
    monkeypatch.setattr(sb_clients, "sb_get_as_service", c.get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", c.patch)
    monkeypatch.setattr(er, "roster_modules_for", lambda b: c.get("/custom_modules"))
    monkeypatch.setattr(ces, "annotate", lambda b, occ, contact_id=None: occ)
    c.at = lambda when: monkeypatch.setattr(er, "_now", lambda: when)
    c.at(evening)
    member_cache.forget_all()
    return c


def test_the_member_app_lists_it_until_the_churchs_midnight(church):
    assert church.evening.date() > date.fromisoformat(DAY), "the server's own day is already the next one"
    assert [o["title"] for o in mpc.upcoming_for(BIZ, ME)] == ["Night of Prayer"]
    church.at(church.after)
    assert mpc.upcoming_for(BIZ, ME) == []


def test_im_coming_works_until_the_churchs_midnight(church):
    assert mpc.member_rsvp(BIZ, ME, "e1", "coming") == (True, "coming")
    church.at(church.after)
    assert mpc.member_rsvp(BIZ, ME, "e1", "cant") == (False, "past")


def test_the_public_events_page_lists_it_until_the_churchs_midnight(church, monkeypatch):
    import public_site

    async def service(client, path):
        return church.get(path)
    monkeypatch.setattr(public_site, "_sb_service", service)
    page = lambda: asyncio.run(public_site._serve_events_page(None, BIZ, "first-light")).body.decode()
    section = lambda: asyncio.run(public_site._events_section(None, BIZ, "first-light"))
    assert "Night of Prayer" in page() and "Night of Prayer" in section()
    church.at(church.after)
    assert "Night of Prayer" not in page() and "Night of Prayer" not in section()


def test_a_sign_up_is_past_only_after_the_churchs_midnight(church):
    setup = {"id": "s1", "open": True, "types": [{"id": "t1", "label": "Adult", "price_cents": 2500, "active": True}]}
    closed = lambda now: ces.public_view(setup, {}, now=now, event_day=DAY, today=er.church_today(BIZ))["closed"]
    assert closed(church.evening) is None
    church.at(church.after)
    assert closed(church.after) == "past"


def test_the_words_say_today_that_evening(church):
    biz = {"id": BIZ, "name": "First Light", "settings": church.settings}
    occ = mpc.upcoming_for(BIZ, ME)
    assert mlw._when_next(biz, occ[0]).startswith("Today")
    assert "Today" in mps.live_card(biz, None, occ[0])
    assert "Today" in mpc.next_card(occ, er.church_today(biz))
    tomorrow = [{**occ[0], "date": "2026-12-09"}]
    assert "Tomorrow" in mpc.next_card(tomorrow, er.church_today(biz)), "the server would call it today"


def test_the_zone_is_read_once_and_never_when_the_row_is_in_hand(church):
    want = date.fromisoformat(DAY)
    assert er.church_today({"id": BIZ, "settings": church.settings}) == want and church.zone_reads == 0
    assert er.church_today(BIZ) == er.church_today({"id": BIZ}) == er.church_today(BIZ) == want
    assert church.zone_reads == 1


def test_a_failed_zone_read_never_hides_tonights_event_and_isnt_kept(church):
    church.down = True
    assert er.church_today(BIZ) == church.evening.astimezone(er.ZoneInfo(NY)).date()
    church.down = False
    er.church_today(BIZ)
    er.church_today(BIZ)
    assert church.zone_reads == 2, "the failed answer was asked again; the good one was kept"


def test_no_saved_zone_or_a_bad_one_is_new_york(monkeypatch):
    monkeypatch.setattr(er, "_now", lambda: EVENINGS[0][1])
    for s in ({}, {"timezone": "Mars/Olympus"}, {"availability": None}):
        assert er.church_today({"settings": s}) == date.fromisoformat(DAY)
    assert er.church_today(None) == er.church_today("") == date.fromisoformat(DAY)


def test_lives_coming_up_keeps_tomorrows_event_that_evening(church):
    import member_portal_live as mpl
    biz = {"id": BIZ, "settings": church.settings}
    occ = mpc.upcoming_for(BIZ, ME)
    tomorrow = {**occ[0], "title": "Wednesday Bible Study", "date": "2026-12-09"}
    html = mpl._upcoming(biz, occ + [tomorrow])
    assert "Wednesday Bible Study" in html, "the server's day is already the 9th"
    assert "Night of Prayer" not in html, "the ones after today"
