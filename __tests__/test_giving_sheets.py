# __tests__/test_giving_sheets.py
#
# Giving by service, step 4: the printable count sheet, and a photo of a
# filled-in sheet kept for good and read into a DRAFT (never gifts): names
# matched to the church's people only when they're one person, a line with
# cash and a check split in two, the sheet's written totals checked against
# the rows, and a photo that can't be read still kept with what went wrong.

import asyncio
import io
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import giving_services as gs
import giving_sheets as sh
import giving_ways
from __tests__.test_giving_services import BIZ, FakeDB, USER

COUNT = "c0000000-0000-4000-8000-000000000009"
PEOPLE = [{"id": "p1", "name": "Grace Holloway"}, {"id": "p2", "name": "Marcus T. Reed"},
          {"id": "p3", "name": "Ann Lee"}, {"id": "p4", "name": "Ann Lee"}]
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(businesses=[{"id": BIZ, "type": "church", "name": "Love City Church",
                               "settings": {"timezone": "America/New_York",
                                            "giving": {"funds": ["Tithes", "Building", "Missions"]}}}],
                  giving_counts=[{"id": COUNT, "business_id": BIZ, "name": "Sunday Worship", "service_date": "2026-11-01",
                                  "status": "open", "starts_at": "2026-11-01T16:00:00+00:00", "collects_online": True}],
                  giving_count_photos=[], contacts=[{**p, "business_id": BIZ} for p in PEOPLE], invoices=[])
    for mod in (gs, sh):
        monkeypatch.setattr(mod, "sb_clients", fake)
    monkeypatch.setattr(giving_ways, "switched_on", lambda b: True)
    import giving_records, church_keys
    monkeypatch.setattr(giving_records, "require_finance", lambda b, u, need="see": "owner")
    monkeypatch.setattr(gs.church_keys, "wall", lambda *a, **k: None)
    monkeypatch.setattr(sh, "_store", lambda path, raw, mt: True)
    return fake


# ─── The sheet ─────────────────────────────────────────────────────────

def test_the_sheet_names_the_service_its_funds_and_two_counters(db):
    resp = sh.count_sheet(BIZ, COUNT, USER)
    page = resp.body.decode()
    assert "Love City Church" in page and "Sunday Worship" in page and "Sunday, November 1, 2026" in page
    assert "Tithes · Building · Missions" in page
    assert page.count("Counted by (print and sign)") == 2
    assert page.count('<td class="n">') == sh.SHEET_LINES + sh.APP_LINES
    assert "Given by app (not in the plate)" in page and page.count("&#9744; Cash App") == sh.APP_LINES
    assert resp.headers["cache-control"] == "no-store"


def test_the_sheet_escapes_what_the_church_typed(db):
    db.t["giving_counts"][0]["name"] = "<script>x</script>"
    page = sh.count_sheet(BIZ, COUNT, USER).body.decode()
    assert "<script>x" not in page and "&lt;script&gt;" in page


# ─── Reading a sheet into a draft (pure) ───────────────────────────────

def test_a_draft_matches_names_splits_cash_and_check_and_checks_totals():
    got = {"readable": True, "lines": [
        {"line": 1, "name": "grace holloway", "fund": "tithes", "cash": 0, "check": 150, "check_number": "#3107"},
        {"line": 2, "name": "Marcus Reed", "fund": "", "cash": 20, "check": 50, "check_number": "88"},
        {"line": 3, "name": "Ann Lee", "fund": "Bldg", "cash": 10, "check": 0, "unsure": True},
        {"line": 4, "name": "Loose offering", "cash": 83.5, "check": 0},
        {"line": 5, "name": "Someone New", "cash": 5, "check": 0}],
        "written_cash_total": 118.5, "written_checks_total": 200, "written_total": 300,
        "counters": ["Ann Lee", " Bo Price "]}
    d = sh.draft_from(got, PEOPLE, ["Tithes", "Building", "Missions"])
    rows = d["rows"]
    assert [(r["line"], r["method"], r["amount_cents"]) for r in rows] == [
        (1, "check", 15000), (2, "cash", 2000), (2, "check", 5000), (3, "cash", 1000), (4, "cash", 8350), (5, "cash", 500)]
    assert rows[0]["contact_id"] == "p1" and rows[0]["fund"] == "Tithes" and rows[0]["check_number"] == "3107"
    assert rows[1]["contact_id"] == "p2" and rows[1]["name_match"] == "one"       # first and last name
    assert rows[1]["fund"] == "Tithes"                                            # no fund: the first one
    assert rows[3]["contact_id"] is None and rows[3]["name_match"] == "several"   # two Ann Lees
    assert rows[3]["fund_known"] is False and rows[3]["unsure"] is True
    assert rows[4]["loose"] is True and rows[4]["contact_id"] is None
    assert rows[5]["name_match"] == "none"
    assert d["cash_cents"] == 11850 and d["checks_cents"] == 20000
    assert {c["what"]: c["agrees"] for c in d["checks"]} == {"cash": True, "checks": True, "plate total": False}
    assert d["agrees"] is False and d["counters"] == ["Ann Lee", "Bo Price"]
    assert d["unsure"] == 2      # Ann Lee's line (unsure, two people, unknown fund), Someone New


def test_a_bad_amount_is_never_money():
    d = sh.draft_from({"lines": [{"name": "X", "cash": "abc", "check": float("nan")},
                                 {"name": "Y", "cash": -5, "check": 99999999},
                                 {"name": "Z", "cash": float("inf"), "check": 0}]}, [], ["General"])
    assert [r["amount_cents"] for r in d["rows"]] == [9_999_999_900]      # kept as read; saving refuses it


# ─── The photo ─────────────────────────────────────────────────────────

def _upload(raw=JPEG):
    return SimpleNamespace(read=lambda n=None: _aw(raw))


async def _aw(v):
    return v


def test_a_photo_is_kept_then_read_into_a_draft_never_gifts(db, monkeypatch):
    stored = []
    monkeypatch.setattr(sh, "_store", lambda path, raw, mt: stored.append((path, mt)) or True)

    async def read(biz, raw, mt):
        return {"readable": True, "lines": [{"name": "Grace Holloway", "cash": 0, "check": 150}]}
    monkeypatch.setattr(sh, "read_photo", read)
    out = asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert out["ok"] and out["draft"]["rows"][0]["contact_id"] == "p1"
    assert stored and stored[0][0].startswith(f"{BIZ}/{COUNT}/") and stored[0][1] == "image/jpeg"
    row = db.t["giving_count_photos"][0]
    assert row["status"] == "read" and row["draft"]["rows"]
    assert db.t["invoices"] == []                                # a draft, never gifts


def test_a_photo_that_cant_be_read_is_still_kept(db, monkeypatch):
    async def read(biz, raw, mt):
        return {"readable": False, "lines": []}
    monkeypatch.setattr(sh, "read_photo", read)
    with pytest.raises(HTTPException) as e:
        asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert e.value.status_code == 422
    row = db.t["giving_count_photos"][0]
    assert row["status"] == "unread" and "count sheet" in row["error"]


@pytest.mark.parametrize("kind,code", [("gif", 415), ("too_big", 413)])
def test_only_a_photo_within_the_limit_is_taken(db, kind, code):
    raw = b"GIF89a" + b"0" * 64 if kind == "gif" else JPEG + b"0" * (8 * 1024 * 1024)
    with pytest.raises(HTTPException) as e:
        asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(raw), USER))
    assert e.value.status_code == code
    assert db.t["giving_count_photos"] == []


def test_a_used_photo_points_only_at_this_counts_gifts(db):
    pid = str(uuid.uuid4())
    mine, theirs = str(uuid.uuid4()), str(uuid.uuid4())
    db.t["giving_count_photos"] = [{"id": pid, "business_id": BIZ, "count_id": COUNT, "status": "read"}]
    db.t["invoices"] = [{"id": mine, "business_id": BIZ, "giving_count_id": COUNT},
                        {"id": theirs, "business_id": BIZ, "giving_count_id": "another-count"}]
    out = sh.photo_used(BIZ, COUNT, pid, {"gift_ids": [mine, theirs, "not-a-uuid"]}, USER)
    assert out["gift_ids"] == [mine] and db.t["giving_count_photos"][0]["status"] == "used"


def test_photos_follow_the_gate(db, monkeypatch):
    monkeypatch.setattr(giving_ways, "switched_on", lambda b: False)
    with pytest.raises(HTTPException) as e:
        sh.count_sheet(BIZ, COUNT, USER)
    assert e.value.status_code == 404


def test_a_read_that_times_out_keeps_the_photo_and_says_so(db, monkeypatch):
    async def read(biz, raw, mt):
        raise TimeoutError("read timed out")
    monkeypatch.setattr(sh, "read_photo", read)
    with pytest.raises(HTTPException) as e:
        asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert e.value.status_code == 502 and "photo is kept" in e.value.detail
    row = db.t["giving_count_photos"][0]
    assert row["status"] == "unread" and row["error"]


def test_deleting_a_church_takes_its_sheet_photos_too():
    import account_lifecycle
    assert "giving-sheets" in account_lifecycle.STORAGE_BUCKETS
    assert "giving_count_photos" in account_lifecycle.BUSINESS_CHILD_TABLES


def test_the_sheet_offers_the_churchs_own_apps(db):
    db.t["businesses"][0]["settings"]["giving"]["ways"] = [
        {"app": "zelle", "handle": "give@lovecity.org"}, {"app": "subsplash"},
        {"app": "other", "label": "Givelify"}]
    page = sh.count_sheet(BIZ, COUNT, USER).body.decode()
    assert "&#9744; Zelle" in page and "&#9744; Givelify" in page
    assert "Subsplash" not in page and "&#9744; Cash App" not in page


def test_app_lines_become_rows_on_the_churchs_apps():
    apps = [{"id": "cashapp", "label": "Cash App"}, {"id": "zelle", "label": "Zelle"},
            {"id": "other:Givelify", "label": "Givelify"}]
    got = {"lines": [{"name": "Ann Lee", "cash": 20, "check": 0}],
           "app_lines": [{"line": "A1", "name": "Grace Holloway", "app": "cashapp", "fund": "Building",
                          "amount": 50, "note": "...4821"},
                         {"line": "A2", "name": "Marcus Reed", "app": "Zelle", "amount": 25},
                         {"line": "A3", "name": "Grace Holloway", "app": "givelify", "amount": 10},
                         {"line": "A4", "name": "Grace Holloway", "app": "Venmo", "amount": 5, "unsure": True}],
           "written_apps_total": 90, "written_total": 20}
    d = sh.draft_from(got, PEOPLE, ["Tithes", "Building", "Missions"], apps)
    app_rows = [r for r in d["rows"] if r["method"] not in ("cash", "check")]
    assert [(r["line"], r["method"], r["amount_cents"]) for r in app_rows] == [
        ("A1", "cashapp", 5000), ("A2", "zelle", 2500), ("A3", "other:Givelify", 1000), ("A4", "other:Venmo", 500)]
    assert app_rows[0]["contact_id"] == "p1" and app_rows[0]["fund"] == "Building" and app_rows[0]["note"] == "...4821"
    assert app_rows[3]["app_known"] is False and app_rows[3]["app"] == "Venmo"      # not one of the church's apps
    assert d["cash_cents"] == 2000 and d["apps_cents"] == 9000                     # apps never in the plate
    assert {c["what"]: c["agrees"] for c in d["checks"]} == {"plate total": True, "apps": True}


def test_many_long_app_names_stay_on_one_line_of_boxes(db):
    db.t["businesses"][0]["settings"]["giving"]["ways"] = [
        {"app": "cashapp"}, {"app": "zelle"}, {"app": "venmo"}, {"app": "paypal"},
        {"app": "other", "label": "A Very Long Giving App Name Here"},
        {"app": "other", "label": "Another Long Giving Platform Name"}, {"app": "other", "label": "Third App"}]
    page = sh.count_sheet(BIZ, COUNT, USER).body.decode()
    first_line = page.split('<td class="n">A1</td>', 1)[1].split("</tr>", 1)[0]
    assert first_line.count("&#9744;") == sh.APP_BOXES + 1 and "Other ______" in first_line
    assert "A Very Long Giving App N" in first_line and "Third App" not in first_line
    assert "td.apps { font-size: 10px; line-height: 1.25; }" in page        # the cell wraps


# ─── The sheet for a service that hasn't come yet (Kevin, 2026-11-16) ──
# A count is made when its day comes, so a church that has just added its
# services had no sheet to print before Sunday morning.

SUNDAY = "5e000000-0000-4000-8000-000000000001"


def _church_now():
    from datetime import datetime
    return datetime.now(gs.zone_of({"settings": {"timezone": "America/New_York"}})).date()


def _next(weekday: int, after: int = 1):
    """The next day with this weekday (Monday is 0), at least `after` days from today."""
    from datetime import timedelta
    day = _church_now() + timedelta(days=after)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day


@pytest.fixture
def coming(db):
    db.t["giving_services"] = [{"id": SUNDAY, "business_id": BIZ, "name": "Sunday Worship", "kind": "weekly",
                                "weekday": 6, "on_date": None, "start_time": "11:00", "collects_online": True,
                                "created_at": "2026-11-16T15:00:00+00:00", "updated_at": "2026-11-16T15:00:00+00:00",
                                "archived_at": None}]
    return db


def test_a_coming_service_prints_its_sheet_before_its_day(coming):
    day = _next(6)
    before = [dict(c) for c in coming.t["giving_counts"]]
    resp = sh.coming_sheet(BIZ, SUNDAY, day.isoformat(), USER)
    page = resp.body.decode()
    assert "Love City Church" in page and "Sunday Worship" in page and sh.dayLabel_long(day.isoformat()) in page
    assert f"No. {day.strftime('%y%m%d')}-5E00-1" in page                # its own number, top right
    assert page.count('<td class="n">') == sh.SHEET_LINES + sh.APP_LINES and "Tithes · Building · Missions" in page
    assert resp.headers["cache-control"] == "no-store"
    # It is paper only: no count is made and nothing is recorded.
    assert coming.t["giving_counts"] == before


def test_a_sheet_printed_ahead_carries_the_same_number_as_its_count(coming):
    # A count is one service on one day: the paper printed a week ahead and
    # the paper printed from the count on the day are the same sheet.
    day = _next(6)
    coming.t["giving_counts"][0].update(service_id=SUNDAY, service_date=day.isoformat())
    ahead = sh.coming_sheet(BIZ, SUNDAY, day.isoformat(), USER, sheets=2).body.decode()
    on_the_day = sh.count_sheet(BIZ, COUNT, USER, sheets=2).body.decode()
    for n in (1, 2):
        number = f"No. {day.strftime('%y%m%d')}-5E00-{n}"
        assert number in ahead and number in on_the_day


@pytest.mark.parametrize("which", ["another weekday", "past the days listed", "yesterday"])
def test_only_a_day_the_service_is_coming_up_on(coming, which):
    from datetime import timedelta
    day = {"another weekday": _next(2), "past the days listed": _next(6, after=gs.COMING_DAYS + 1),
           "yesterday": _church_now() - timedelta(days=1)}[which]
    with pytest.raises(HTTPException) as e:
        sh.coming_sheet(BIZ, SUNDAY, day.isoformat(), USER)
    assert e.value.status_code == 404 and "isn't coming up" in e.value.detail


def test_a_day_that_does_not_read_and_a_service_that_is_not_theirs(coming):
    with pytest.raises(HTTPException) as e:
        sh.coming_sheet(BIZ, SUNDAY, "next sunday", USER)
    assert e.value.status_code == 422
    for other in ("5e000000-0000-4000-8000-0000000000ff", "not-an-id"):
        with pytest.raises(HTTPException) as e:
            sh.coming_sheet(BIZ, other, _next(6).isoformat(), USER)
        assert e.value.status_code == 404


def test_the_coming_sheet_is_behind_the_same_gate(coming, monkeypatch):
    monkeypatch.setattr(giving_ways, "switched_on", lambda b: False)
    with pytest.raises(HTTPException) as e:
        sh.coming_sheet(BIZ, SUNDAY, _next(6).isoformat(), USER)
    assert e.value.status_code == 404


# ─── More than one sheet, a month at once, and a photo of something else ──
# (Kevin, 2026-12-09: "allow for two plus sheets for one sunday ... allow for
# printing of multiple sheets. like people to print all the entire month of
# sheets out at once" and, after a church's own hand-made list was read as if
# it were the sheet, "keep the photo with a warning".)

def test_two_sheets_number_their_pages_and_carry_the_lines_on(db):
    page = sh.count_sheet(BIZ, COUNT, USER, sheets=2).body.decode()
    assert page.count('<section class="page">') == 2 and page.count('class="print"') == 1
    assert "Sheet 1 of 2" in page and "Sheet 2 of 2" in page
    assert page.count('<td class="n">') == 2 * (sh.SHEET_LINES + sh.APP_LINES)
    for label in ("1", "15", "16", "30", "A1", "A6", "A7", "A12"):
        assert f'<td class="n">{label}</td>' in page
    assert '<td class="n">31</td>' not in page and '<td class="n">A13</td>' not in page
    # The cash is counted once, for the whole plate, on the last sheet.
    assert page.count("Cash counted (the whole plate, every sheet)") == 1
    assert page.count("goes on sheet 2") == 1
    assert page.index("goes on sheet 2") < page.index("Cash counted (the whole plate")
    assert page.count("This sheet's totals") == 2


def test_one_sheet_is_sheet_1_of_1_with_its_cash_counted(db):
    page = sh.count_sheet(BIZ, COUNT, USER).body.decode()
    assert "Sheet 1 of 1" in page and "Sheet 2 of" not in page and page.count('<section class="page">') == 1
    assert ">Cash counted<" in page and "every sheet" not in page


@pytest.mark.parametrize("n", [0, sh.MAX_SHEETS + 1, "two"])
def test_only_one_to_six_sheets_for_a_service(db, n):
    with pytest.raises(HTTPException) as e:
        sh.count_sheet(BIZ, COUNT, USER, sheets=n)
    assert e.value.status_code == 422


def test_a_coming_service_prints_several_sheets(coming):
    page = sh.coming_sheet(BIZ, SUNDAY, _next(6).isoformat(), USER, sheets=3).body.decode()
    assert "Sheet 3 of 3" in page and '<td class="n">45</td>' in page
    assert all(f"-5E00-{n}</strong>" in page for n in (1, 2, 3))


def test_a_month_of_sheets_prints_at_once_and_records_nothing(coming):
    from datetime import timedelta
    today = _church_now()
    end = today + timedelta(days=27)
    before = [dict(c) for c in coming.t["giving_counts"]]
    resp = sh.sheets_for_days(BIZ, today.isoformat(), end.isoformat(), USER, sheets=2)
    page = resp.body.decode()
    sundays = [today + timedelta(days=i) for i in range(28) if (today + timedelta(days=i)).weekday() == 6]
    assert page.count('<section class="page">') == 2 * len(sundays)
    for d in sundays:
        assert page.count(sh.dayLabel_long(d.isoformat())) >= 2        # its two sheets
    assert page.count("Sheet 2 of 2") == len(sundays) and page.count('class="print"') == 1
    assert resp.headers["cache-control"] == "no-store"
    assert coming.t["giving_counts"] == before                          # paper only


def test_the_month_can_be_one_service(coming):
    from datetime import timedelta
    other = "5e000000-0000-4000-8000-000000000002"
    coming.t["giving_services"].append({**coming.t["giving_services"][0], "id": other, "name": "Wednesday Bible Study",
                                        "weekday": 2})
    today = _church_now()
    end = (today + timedelta(days=13)).isoformat()
    both = sh.sheets_for_days(BIZ, today.isoformat(), end, USER).body.decode()
    assert "Wednesday Bible Study" in both and "Sunday Worship" in both
    one = sh.sheets_for_days(BIZ, today.isoformat(), end, USER, service=other).body.decode()
    assert "Wednesday Bible Study" in one and "Sunday Worship" not in one


@pytest.mark.parametrize("which,code", [("backwards", 422), ("yesterday", 422), ("too far", 422),
                                        ("not a day", 422), ("no service meets", 404), ("not theirs", 404),
                                        ("too many pages", 422)])
def test_the_month_print_says_what_it_cant_do(coming, monkeypatch, which, code):
    from datetime import timedelta
    today = _church_now()
    start, end, kw = today, today + timedelta(days=27), {}
    if which == "backwards":
        start, end = end, today
    elif which == "yesterday":
        start = today - timedelta(days=1)
    elif which == "too far":
        end = today + timedelta(days=sh.PRINT_AHEAD_DAYS + 1)
    elif which == "no service meets":
        start = _next(0)
        end = start + timedelta(days=4)                                   # Monday to Friday
    elif which == "not theirs":
        kw["service"] = "5e000000-0000-4000-8000-0000000000ff"
    elif which == "too many pages":
        monkeypatch.setattr(sh, "MAX_PAGES", 3)
        kw["sheets"] = 2
    s, e_ = (start.isoformat(), end.isoformat()) if which != "not a day" else ("this month", "next")
    with pytest.raises(HTTPException) as e:
        sh.sheets_for_days(BIZ, s, e_, USER, **kw)
    assert e.value.status_code == code
    if which == "too many pages":
        assert "fewer" in e.value.detail


def test_the_month_print_is_behind_the_same_gate(coming, monkeypatch):
    from datetime import timedelta
    monkeypatch.setattr(giving_ways, "switched_on", lambda b: False)
    today = _church_now()
    with pytest.raises(HTTPException) as e:
        sh.sheets_for_days(BIZ, today.isoformat(), (today + timedelta(days=7)).isoformat(), USER)
    assert e.value.status_code == 404


def _plate(n):
    return [{"name": f"Giver {i}", "cash": 10, "check": 0} for i in range(1, n + 1)]


def test_a_photo_of_something_else_keeps_its_rows_with_a_warning():
    d = sh.draft_from({"readable": True, "printed_sheet": False, "lines": _plate(3)}, PEOPLE, ["General"])
    assert d["warning"] == sh.NOT_THE_SHEET and d["printed_sheet"] is False
    assert len(d["rows"]) == 3 and d["cash_cents"] == 3000              # still read, for checking


@pytest.mark.parametrize("got", [{"lines": _plate(sh.SHEET_LINES + 4)},
                                 {"lines": _plate(2), "app_lines": [{"name": "X", "app": "Zelle", "amount": 5}] * (sh.APP_LINES + 1)},
                                 {"lines": _plate(2), "sheets_in_photo": 2}])
def test_more_than_one_sheet_holds_is_said(got):
    d = sh.draft_from({"readable": True, "printed_sheet": True, **got}, PEOPLE, ["General"])
    assert d["warning"] == sh.TOO_MANY_LINES


@pytest.mark.parametrize("printed", [True, None])
def test_the_printed_sheet_has_no_warning(printed):
    got = {"readable": True, "lines": _plate(sh.SHEET_LINES)}
    if printed is not None:
        got["printed_sheet"] = printed
    d = sh.draft_from(got, PEOPLE, ["General"])
    assert d["warning"] is None and d["printed_sheet"] is True


def test_sheet_two_carries_its_line_numbers_and_leaves_the_whole_plate_cash_alone():
    got = {"readable": True, "printed_sheet": True, "sheet_number": 2, "sheet_of": 2,
           "lines": [{"name": "Ann Lee", "cash": 10, "check": 0}, {"name": "Bo Price", "cash": 5, "check": 0}],
           "app_lines": [{"name": "Grace Holloway", "app": "Zelle", "amount": 20}],
           "written_cash_total": 15, "counted_cash_total": 340}
    d = sh.draft_from(got, PEOPLE, ["General"])
    assert [r["line"] for r in d["rows"]] == [16, 17, "A7"]
    assert d["sheet"] == 2 and d["sheet_of"] == 2
    assert [c["what"] for c in d["checks"]] == ["cash"] and d["agrees"] is True
    assert d["counted_cash_all_sheets_cents"] == 34000


def test_a_sheet_number_past_its_count_is_ignored():
    d = sh.draft_from({"lines": _plate(1), "sheet_number": 3, "sheet_of": 2}, PEOPLE, ["General"])
    assert d["sheet"] is None and d["sheet_of"] is None and d["rows"][0]["line"] == 1


def test_a_photo_of_something_else_is_kept_and_read_with_its_warning(db, monkeypatch):
    async def read(biz, raw, mt):
        return {"readable": True, "printed_sheet": False, "lines": _plate(19)}
    monkeypatch.setattr(sh, "read_photo", read)
    out = asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert out["ok"] and out["draft"]["warning"] == sh.NOT_THE_SHEET
    row = db.t["giving_count_photos"][0]
    assert row["status"] == "read" and row["draft"]["warning"] == sh.NOT_THE_SHEET and len(row["draft"]["rows"]) == 19
    assert db.t["invoices"] == []


# ─── The sheet's own number, top right, like a check's (Kevin, 2026-12-09) ──

def test_the_sheet_number_is_the_day_the_service_and_the_sheet():
    assert sh.sheet_number({"service_date": "2026-12-13", "service_id": SUNDAY}, 2) == "261213-5E00-2"
    assert sh.sheet_number({"service_date": "2026-12-13", "id": COUNT}, 1) == "261213-C000-1"   # no service: the count


def test_every_page_of_a_month_has_its_own_number(coming):
    import re
    from datetime import timedelta
    today = _church_now()
    page = sh.sheets_for_days(BIZ, today.isoformat(), (today + timedelta(days=27)).isoformat(), USER,
                              sheets=2).body.decode()
    numbers = re.findall(r"No\. (\d{6}-[0-9A-F]{4}-\d+)", page)
    assert len(numbers) == page.count('<section class="page">') and len(set(numbers)) == len(numbers)


@pytest.mark.parametrize("raw,want", [("261213-5E00-2", "261213-5E00-2"), ("No. 261213-5e00-2", "261213-5E00-2"),
                                      (" 261213 - 5E00 - 2 ", "261213-5E00-2"), ("", None), ("1234", None),
                                      ("87C8D02B", None)])
def test_a_sheet_number_reads_only_in_its_own_shape(raw, want):
    assert sh._code(raw) == want


def test_a_sheet_for_another_day_is_said():
    count = {"service_date": "2026-12-13", "service_id": SUNDAY}
    ok = sh.draft_from({"lines": _plate(1), "sheet_code": "261213-5E00-1"}, PEOPLE, ["General"], count=count)
    assert ok["warning"] is None and ok["sheet_code"] == "261213-5E00-1" and ok["sheet"] == 1
    late = sh.draft_from({"lines": _plate(1), "sheet_code": "261206-5E00-1"}, PEOPLE, ["General"], count=count)
    assert late["warning"] == sh.other_day("261206-5E00-1")
    both = sh.draft_from({"lines": _plate(1), "printed_sheet": False, "sheet_code": "261206-5E00-2"}, PEOPLE,
                         ["General"], count=count)
    assert sh.NOT_THE_SHEET in both["warning"] and "261206-5E00-2" in both["warning"] and both["sheet"] == 2


def test_the_same_sheet_photographed_twice_is_said(db, monkeypatch):
    db.t["giving_counts"][0].update(service_id=SUNDAY)
    async def read(biz, raw, mt):
        return {"readable": True, "printed_sheet": True, "sheet_code": "261101-5E00-1", "lines": _plate(2)}
    monkeypatch.setattr(sh, "read_photo", read)
    first = asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert first["draft"]["warning"] is None
    second = asyncio.run(sh.upload_photo(BIZ, COUNT, _upload(), USER))
    assert second["draft"]["warning"] == sh.same_sheet("261101-5E00-1")
    assert db.t["giving_count_photos"][1]["draft"]["warning"] == sh.same_sheet("261101-5E00-1")
