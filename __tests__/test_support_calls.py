"""Book a call with the Solutionist support team.

Guarded here:
  - each person's hours: validation, and whether a call fits inside them;
  - the times offered are only ones a support person is free for, and a
    failed read offers nothing (never "everyone is free");
  - a booking goes to a free person, and nobody free is a 409;
  - every other business is untouched by all three seams;
  - /book-a-call never dead-ends: booking not ready sends to Talk to us;
  - the owner endpoints are the owner's.
"""
from __future__ import annotations

import os
import sys
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import support_calls as sc

ET = ZoneInfo("America/New_York")
PLATFORM = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
KEVIN = {"id": "p1", "name": "Kevin", "email": "k@example.com",
         "hours": {"timezone": "America/New_York",
                   "weekly": {"tue": [{"start": "09:00", "end": "12:00"}]}}}
DANA = {"id": "p2", "name": "Dana", "email": "d@example.com",
        "hours": {"timezone": "America/New_York",
                  "weekly": {"tue": [{"start": "10:00", "end": "17:00"}]}}}


def et(h, m=0, d=1):
    return datetime(2026, 12, d, h, m, tzinfo=ET)          # Dec 1 2026 is a Tuesday


@pytest.fixture
def platform(monkeypatch):
    monkeypatch.delenv("SUPPORT_CALLS", raising=False)
    monkeypatch.setattr(sc, "platform_business_id", lambda: PLATFORM)
    monkeypatch.setattr(sc, "team_with_hours", lambda: [KEVIN, DANA])
    calls = {}
    monkeypatch.setattr(sc, "person_calls", lambda b, lo, hi: calls)
    return calls


def test_hours_are_checked():
    ok = sc.clean_hours({"weekly": {"mon": [{"start": "13:00", "end": "17:00"},
                                            {"start": "09:00", "end": "12:00"}]}})
    assert ok["timezone"] == "America/New_York"
    assert [s["start"] for s in ok["weekly"]["mon"]] == ["09:00", "13:00"]
    for bad in ({"weekly": {"mon": [{"start": "12:00", "end": "09:00"}]}},
                {"weekly": {"mon": [{"start": "09:00", "end": "12:00"},
                                    {"start": "11:00", "end": "13:00"}]}},
                {"weekly": {"funday": []}},
                {"timezone": "Mars/Base", "weekly": {}},
                {"weekly": {"mon": [{"start": "9am", "end": "5pm"}]}}):
        with pytest.raises(ValueError):
            sc.clean_hours(bad)


def test_a_call_must_fit_inside_the_hours():
    assert sc.covers(KEVIN["hours"], et(9), 45)
    assert sc.covers(KEVIN["hours"], et(11, 15), 45)          # ends exactly at noon
    assert not sc.covers(KEVIN["hours"], et(11, 30), 45)      # runs past noon
    assert not sc.covers(KEVIN["hours"], et(9, d=2), 30)      # Wednesday: no hours
    assert not sc.covers(None, et(9), 30)


def _slot(t):
    return {"start_utc": t.astimezone(timezone.utc).isoformat(), "duration_min": 30}


def test_only_times_someone_is_free(platform):
    slots = [_slot(et(h)) for h in (8, 9, 11, 13, 17)]
    kept = sc.free_slots({"id": PLATFORM}, slots, 30, date(2026, 12, 1), date(2026, 12, 2))
    assert [s["start_utc"] for s in kept] == [_slot(et(h))["start_utc"] for h in (9, 11, 13)]


def test_a_busy_person_is_not_offered_twice(platform):
    platform["p1"] = [(et(9), et(9, 30))]
    platform["p2"] = [(et(10), et(10, 30))]
    kept = sc.free_slots({"id": PLATFORM}, [_slot(et(9)), _slot(et(10))], 30,
                         date(2026, 12, 1), date(2026, 12, 2))
    # 9:00: Kevin is booked and Dana starts at 10. 10:00: Dana is booked
    # but Kevin is free.
    assert [s["start_utc"] for s in kept] == [_slot(et(10))["start_utc"]]


def test_a_failed_read_offers_nothing(platform, monkeypatch):
    monkeypatch.setattr(sc, "person_calls", lambda b, lo, hi: None)
    assert sc.free_slots({"id": PLATFORM}, [_slot(et(9))], 30,
                         date(2026, 12, 1), date(2026, 12, 2)) == []


def test_the_call_goes_to_a_free_person(platform):
    data = sc.assign({"id": PLATFORM}, {"customer_name": "Pastor Sam"},
                     et(9).isoformat(), 30)
    assert data["support_person_id"] == "p1" and data["support_person_name"] == "Kevin"
    platform["p1"] = [(et(10), et(11))]
    data = sc.assign({"id": PLATFORM}, {}, et(10, 30).isoformat(), 30)
    assert data["support_person_id"] == "p2"
    platform["p2"] = [(et(10), et(11))]
    with pytest.raises(HTTPException) as e:
        sc.assign({"id": PLATFORM}, {}, et(10, 30).isoformat(), 30)
    assert e.value.status_code == 409


def test_every_other_business_is_untouched(platform):
    slots = [_slot(et(3))]
    assert sc.free_slots({"id": OTHER}, slots, 30, date(2026, 12, 1), date(2026, 12, 2)) is slots
    assert sc.assign({"id": OTHER}, {"x": 1}, et(3).isoformat(), 30) == {"x": 1}


def test_off_means_off(platform, monkeypatch):
    monkeypatch.setenv("SUPPORT_CALLS", "off")
    slots = [_slot(et(3))]
    assert sc.free_slots({"id": PLATFORM}, slots, 30, date(2026, 12, 1), date(2026, 12, 2)) is slots


def test_before_anyone_has_hours_the_page_works_as_before(platform, monkeypatch):
    monkeypatch.setattr(sc, "team_with_hours", lambda: [{"id": "p1", "name": "Kevin", "hours": None}])
    slots = [_slot(et(3))]
    assert sc.free_slots({"id": PLATFORM}, slots, 30, date(2026, 12, 1), date(2026, 12, 2)) is slots
    assert "support_person_id" not in sc.assign({"id": PLATFORM}, {}, et(3).isoformat(), 30)


def test_the_team_email_says_who_when_and_with_whom():
    subject, body = sc.call_email({"customer_name": "Pastor Sam", "customer_email": "sam@example.org",
                                   "service_name_at_booking": "Moving your church over",
                                   "appointment_at": et(10).astimezone(timezone.utc).isoformat(),
                                   "support_person_name": "Dana", "notes": "<b>hi</b>"})
    assert subject == "Call booked: Moving your church over with Pastor Sam, Tue Dec 1, 10:00 AM Eastern"
    assert "With: Dana" in body and "sam@example.org" in body
    assert "<b>" not in body


def test_book_a_call_never_dead_ends(monkeypatch):
    monkeypatch.setattr(sc, "platform_business_id", lambda: None)
    assert sc.redirect_target("move") is None                      # the soon page, not /get-started
    monkeypatch.setattr(sc, "platform_business_id", lambda: PLATFORM)
    monkeypatch.setattr(sc, "booking_module", lambda b: GOOD_MODULE)
    import business_sites_helpers
    import sb_clients
    monkeypatch.setattr(business_sites_helpers, "booking_url_for_business",
                        lambda b: "https://solutionist.mysolutionist.app/book")
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda p, **k: [{"settings": {"booking_page": {"published": False}}}])
    assert sc.redirect_target("move") is None                      # not published yet
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda p, **k: [{"settings": {"booking_page": {"published": True}}}])
    monkeypatch.setattr(sc, "call_type_ids", lambda b: {"move": "off-1"})
    assert sc.redirect_target("move") == "https://solutionist.mysolutionist.app/book?service=off-1"
    assert sc.redirect_target("nope") == "https://solutionist.mysolutionist.app/book"
    monkeypatch.setattr(sc, "call_type_ids", lambda b: {"demo": "off-2"})
    assert sc.redirect_target("before") == "https://solutionist.mysolutionist.app/book?service=off-2"
    # Published, but the module can't list the calls: the soon page.
    monkeypatch.setattr(sc, "booking_module", lambda b: OLD_DEMOS)
    assert sc.redirect_target("demo") is None


# The early "Demos" module Solutionist's booking page ran on (2026-11-29):
# no service field, no booking settings, so the page listed nothing.
OLD_DEMOS = {"id": "m-1", "name": "Demos", "archetype_params": {}, "schema": {"fields": [
    {"name": "contact_id", "type": "contact_link", "label": "Prospect"},
    {"name": "company", "type": "text", "label": "Company"},
    {"name": "scheduled_at", "type": "date", "label": "Scheduled"},
    {"name": "outcome", "type": "select", "label": "Outcome", "options": ["held", "won"]},
]}}
GOOD_MODULE = {"id": "m-2", "archetype_params": dict(sc.BOOKING_PARAMS),
               "schema": {"fields": [dict(f) for f in sc.BOOKING_FIELDS]}}


def test_a_module_without_a_service_field_cannot_list_the_calls():
    assert not sc.lists_calls(None)
    assert not sc.lists_calls(OLD_DEMOS)
    assert sc.lists_calls(GOOD_MODULE)


def test_make_bookable_adds_what_is_missing_and_keeps_the_rest(monkeypatch):
    import sb_clients
    writes = []
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b, **k: writes.append((p, b)))
    assert sc.make_bookable(OLD_DEMOS) is True
    path, body = writes[0]
    assert path == "/custom_modules?id=eq.m-1"
    names = [f["name"] for f in body["schema"]["fields"]]
    # Every field it had is kept, in place, first.
    assert names[:4] == ["contact_id", "company", "scheduled_at", "outcome"]
    assert {"appointment_at", "service", "duration_min", "status", "customer_notes"} <= set(names)
    assert names.count("contact_id") == 1
    assert body["archetype_params"] == sc.BOOKING_PARAMS
    assert sc.lists_calls({"schema": body["schema"], "archetype_params": body["archetype_params"]})
    # A module that already lists the calls is left alone.
    writes.clear()
    assert sc.make_bookable(GOOD_MODULE) is False and writes == []


def test_make_bookable_keeps_settings_already_there(monkeypatch):
    import sb_clients
    writes = []
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b, **k: writes.append(b))
    mod = {**OLD_DEMOS, "archetype_params": {"color_field": "outcome"}}
    sc.make_bookable(mod)
    assert writes[0]["archetype_params"]["color_field"] == "outcome"
    assert writes[0]["archetype_params"]["primary_date_field"] == "appointment_at"


def test_setup_fixes_the_module(monkeypatch):
    import sb_clients
    import business_settings
    monkeypatch.setattr(sc, "platform_business_id", lambda: PLATFORM)
    monkeypatch.setattr(sc, "_offerings", lambda b: [{"name": n} for n, _m, _w in sc.CALL_TYPES.values()])
    monkeypatch.setattr(sc, "booking_module", lambda b: OLD_DEMOS)
    fixed = []
    monkeypatch.setattr(sc, "make_bookable", lambda m: fixed.append(m["id"]) or True)
    monkeypatch.setattr(sc, "team_with_hours", lambda: [])
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: [{"settings": {}}])
    monkeypatch.setattr(business_settings, "merge", lambda *a, **k: None)
    monkeypatch.setattr(sc, "status", lambda: {"ok": True})
    import asyncio
    out = asyncio.run(sc.setup_calls(None))
    assert fixed == ["m-1"] and out["fixed_module"] is True


def test_the_soon_page_is_church_safe():
    import re
    import brand_voice
    from datetime import datetime
    page = sc.soon_page("demo", at=datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc))
    assert re.search(r"start free|free trial|7-day|free week|days free|\btrial\b", page, re.I) is None
    assert "Starter" not in page and "Professional" not in page
    assert "mailto:" in page and "subject=Book%20a%20demo" in page
    assert "A person writes back by" in page
    assert brand_voice.offenses(page) == []


def test_the_route_shows_the_soon_page_when_not_ready(monkeypatch):
    from fastapi.testclient import TestClient
    import public_site
    from fastapi import FastAPI
    monkeypatch.setattr(sc, "redirect_target", lambda kind: None)
    app = FastAPI()
    app.include_router(public_site.router)
    r = TestClient(app).get("/book-a-call?type=demo", headers={"host": "mysolutionist.app"},
                            follow_redirects=False)
    assert r.status_code == 200 and "Booking a call opens shortly" in r.text
    monkeypatch.setattr(sc, "redirect_target", lambda kind: "https://x.mysolutionist.app/book")
    r = TestClient(app).get("/book-a-call?type=demo", headers={"host": "mysolutionist.app"},
                            follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "https://x.mysolutionist.app/book"


def test_the_call_types():
    assert set(sc.CALL_TYPES) == {"onboarding", "move", "demo", "help"}
    assert sc.CALL_TYPES["demo"][0] == "Book a demo"
    assert sc.call_key("before") == "demo"            # a link from before the rename
    assert sc.CALL_TYPES["move"][0] == "Moving your church over"
    assert sc.public_link("move").endswith("/book-a-call?type=move")


@pytest.mark.parametrize("method,path", [
    ("get", "/platform/support/calls"),
    ("post", "/platform/support/calls/setup"),
    ("put", f"/platform/support/team/{PLATFORM}/hours"),
])
def test_the_owner_endpoints_are_shut(method, path):
    app = FastAPI()
    app.include_router(sc.router)
    r = TestClient(app).request(method, path, json={"weekly": {}})
    assert r.status_code in (401, 403), r.text


# ─── platform staff (Kevin, 2026-11-28) ─────────────────────────────

def _routes_using(dep):
    out = set()
    for r in sc.router.routes:
        deps = getattr(getattr(r, "dependant", None), "dependencies", [])
        if any(d.call is dep for d in deps):
            out |= {f"{m} {r.path}" for m in r.methods}
    return out


def test_staff_reach_bookings_status_and_hours_but_not_setup():
    import support_staff
    assert _routes_using(support_staff.require_support) == {
        "GET /platform/support/calls",
        "GET /platform/support/calls/bookings",
        "PUT /platform/support/team/{person_id}/hours",
    }
    assert "POST /platform/support/calls/setup" in _routes_using(sc.require_owner)


def _staff_client(monkeypatch):
    import auth_supabase
    import support_staff
    row = {"id": "33333333-3333-3333-3333-333333333333", "name": "Dana",
           "email": "helper@example.com", "active": True}
    monkeypatch.setattr(support_staff, "staff_row", lambda e: row if e == row["email"] else None)
    monkeypatch.setattr(support_staff, "confirmed_email", lambda uid: row["email"])
    app = FastAPI()
    app.include_router(sc.router)
    app.dependency_overrides[auth_supabase.require_user] = lambda: auth_supabase.AuthedUser(
        id="u-2", email="helper@example.com", role="authenticated")
    return TestClient(app), row


def test_staff_set_their_own_hours_only(monkeypatch):
    import sb_clients
    client, row = _staff_client(monkeypatch)
    writes = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: [{"id": row["id"]}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b, **k: writes.append((p, b)))
    hours = {"weekly": {"mon": [{"start": "09:00", "end": "12:00"}]}}
    assert client.put(f"/platform/support/team/{row['id']}/hours", json=hours).status_code == 200
    assert client.put(f"/platform/support/team/{PLATFORM}/hours", json=hours).status_code == 403
    assert len(writes) == 1 and row["id"] in writes[0][0]
    assert client.post("/platform/support/calls/setup").status_code == 403


def test_an_unconfirmed_team_address_opens_no_calls_page(monkeypatch):
    """M-11 re-check must-fix 1: on the list but the login's address not
    confirmed (or a different one confirmed) is not staff here either."""
    import support_staff
    client, row = _staff_client(monkeypatch)
    for confirmed in (None, "someone-else@example.com"):
        monkeypatch.setattr(support_staff, "confirmed_email", lambda uid, c=confirmed: c)
        assert client.get("/platform/support/calls").status_code == 403
        assert client.get("/platform/support/calls/bookings").status_code == 403
        assert client.put(f"/platform/support/team/{row['id']}/hours",
                          json={"weekly": {}}).status_code == 403


def test_the_bookings_list_shows_whats_coming(monkeypatch):
    import sb_clients
    client, _ = _staff_client(monkeypatch)
    monkeypatch.setattr(sc, "platform_business_id", lambda: PLATFORM)
    soon = datetime.now(timezone.utc).replace(microsecond=0)
    from datetime import timedelta as td
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: [
        {"id": "b2", "data": {"appointment_at": (soon + td(days=2)).isoformat(), "customer_name": "B",
                              "service_name_at_booking": "Book a demo", "support_person_name": "Kevin"}},
        {"id": "b1", "data": {"appointment_at": (soon + td(hours=3)).isoformat(), "customer_name": "A",
                              "service_name_at_booking": "Onboarding call"}},
        {"id": "old", "data": {"appointment_at": (soon - td(days=2)).isoformat()}},
    ])
    got = client.get("/platform/support/calls/bookings").json()["bookings"]
    assert [b["id"] for b in got] == ["b1", "b2"]
    assert got[1]["with"] == "Kevin" and got[1]["call"] == "Book a demo"


def test_the_staff_check_is_the_same_file_as_the_support_team_change():
    """support_staff.py ships in two PRs (support team, and this one) so
    neither depends on the other's code. They must stay byte-identical, or
    the second merge conflicts; this pins the shape both rely on."""
    import support_staff
    assert hasattr(support_staff, "require_support") and hasattr(support_staff, "SupportUser")
    assert hasattr(support_staff, "confirmed_email") and hasattr(support_staff, "staff_for")


# ─── the platform business inside an async handler (2026-11-29) ──────
# The booking widget runs these seams on the event loop, where
# platform_suite's lookup answers "unknown" instead of reading. The page
# then offered every hour of every day. PLATFORM_BUSINESS_ID is read first.

def _unknown_lookup(monkeypatch):
    import platform_suite
    monkeypatch.setattr(platform_suite, "books_business",
                        lambda *a, **k: (platform_suite.UNKNOWN, None))


def test_the_setting_names_the_platform_business_without_a_lookup(monkeypatch):
    _unknown_lookup(monkeypatch)
    monkeypatch.setenv("PLATFORM_BUSINESS_ID", PLATFORM)
    assert sc.platform_business_id() == PLATFORM
    assert sc.applies({"id": PLATFORM})
    assert not sc.applies({"id": "22222222-2222-2222-2222-222222222222"})
    monkeypatch.setenv("PLATFORM_BUSINESS_ID", "not-an-id")
    assert sc.platform_business_id() is None          # falls back to the lookup (unknown here)


def test_free_slots_keeps_only_the_team_hours_when_the_lookup_cannot_read(monkeypatch):
    _unknown_lookup(monkeypatch)
    monkeypatch.setenv("PLATFORM_BUSINESS_ID", PLATFORM)
    hours = {"timezone": "America/New_York",
             "weekly": {d: [{"start": "10:00", "end": "16:00"}] for d in ("mon", "tue", "wed", "thu", "fri")}}
    monkeypatch.setattr(sc, "team_with_hours", lambda: [{"id": "k", "name": "Kevin", "hours": hours}])
    monkeypatch.setattr(sc, "person_calls", lambda *a, **k: {})
    et = ZoneInfo("America/New_York")
    def slot(y, mo, d, h):
        return {"start_utc": datetime(y, mo, d, h, 0, tzinfo=et).astimezone(timezone.utc).isoformat(),
                "duration_min": 30}
    slots = [slot(2026, 11, 29, 3),    # Sunday 3 AM
             slot(2026, 12, 1, 11),    # Tuesday 11 AM
             slot(2026, 12, 1, 18)]    # Tuesday 6 PM
    kept = sc.free_slots({"id": PLATFORM}, slots, 30, date(2026, 11, 29), date(2026, 12, 13))
    assert kept == [slots[1]]
