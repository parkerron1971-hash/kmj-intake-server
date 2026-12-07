"""Changing the roll (church_roll_edit.py). Kevin, 2026-11-20: "the ability
to edited names and enter new people is off", "build and push to churches
as well", and: a number with no name stays in its own list until it has a
profile, and members are recognized as members and not lost. Pins:
  · a person's page edits in place: name as first / last / goes by (the
    roll files them by the new last name at once), status in church words
    (Member is confirmed by the office; Inactive keeps its reason), every
    About line, a child's grade and allergies, and their family;
  · naming a number makes them a guest, never a member;
  · adding one person or a whole family, children in it with their care
    notes, and "use that record" for someone already there;
  · merging keeps everything: their texts, notes and Sundays move, the
    number becomes the kept record's mobile, and the other record is kept,
    hidden, never deleted;
  · Tidy up finds numbers with no name, names in small letters, records
    holding two people, people on twice and members with no reason on file,
    and each fix does what it says;
  · the gate is the roll's, and CHURCH_ROLL_EDIT off makes the page
    read-only."""
from __future__ import annotations

import os
import sys
import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.dirname(os.path.abspath(__file__))):
    if p not in sys.path:
        sys.path.insert(0, p)

import business_access as ba  # noqa: E402
import church_keys  # noqa: E402
import church_roll as cr  # noqa: E402
import church_roll_edit as cre  # noqa: E402
import sb_clients  # noqa: E402
from test_church_roll import (  # noqa: E402,F401
    BIZ, CALVIN, DANA, OWNER, OWNER_EMAIL, VIC, _every_sunday, _p, _roll, clock, db)

NUMBER = "33333333-0000-0000-0000-000000000001"
SHOUT = "33333333-0000-0000-0000-000000000002"
TWO = "33333333-0000-0000-0000-000000000003"
TWICE = "33333333-0000-0000-0000-000000000004"
LOOSE = "33333333-0000-0000-0000-000000000005"
SAME = "33333333-0000-0000-0000-000000000006"
Q = {"business_id": BIZ}


def _add(db, cid, name, *, status="active", phone="", email="", meta=None, source=""):
    db.t["contacts"].append({"id": cid, "business_id": BIZ, "name": name, "status": status, "phone": phone,
                             "email": email, "birthdate": None, "tags": [], "metadata": meta or {}, "source": source,
                             "created_at": "2026-10-01T12:00:00+00:00"})


def _c(db, cid):
    return next(c for c in db.t["contacts"] if c["id"] == cid)


@pytest.fixture
def church(db, monkeypatch):
    monkeypatch.setenv("CHURCH_ROLL_EDIT", "on")
    monkeypatch.setattr(church_keys, "is_open", lambda b, u, area: True)
    import business_collaborators_router as bcr
    monkeypatch.setattr(bcr, "is_active_accountant", lambda b, u: False)
    for t in ("child_care_notes", "agent_queue", "serve_assignments", "church_pledges"):
        db.t.setdefault(t, [])
    _add(db, NUMBER, "+15550142290", status="active", phone="+15550142290")
    db.t["sms_messages"] += [
        {"id": "s1", "business_id": BIZ, "contact_id": NUMBER, "direction": "inbound", "message": "DAILY",
         "status": "received", "created_at": "2026-10-20T12:00:00+00:00"},
        {"id": "s2", "business_id": BIZ, "contact_id": NUMBER, "direction": "inbound", "message": "Thanks! - Renee",
         "status": "received", "created_at": "2026-10-21T12:00:00+00:00"}]
    _add(db, SHOUT, "keisha o'neal mcallister", meta={"imported_from": "Subsplash"})
    _add(db, TWO, "Liyah And Meyah Tornes", status="lead")
    _add(db, LOOSE, "Ruth Loose", status="active")                       # a member with no reason on file
    _every_sunday(db, lambda d: [CALVIN])
    return db


def _client(monkeypatch, role="manager", email=OWNER_EMAIL):
    app = FastAPI()
    app.include_router(cr.router)
    app.include_router(cre.router)
    monkeypatch.setattr(ba, "_resolve_role", lambda b, u: role)
    monkeypatch.setattr(ba.billing_context, "set_current", lambda b: None)
    user = SimpleNamespace(user=SimpleNamespace(id=OWNER, user_metadata={}, email=email))
    app.dependency_overrides[sb_clients.authed_request] = lambda: user
    return TestClient(app)


# ─── names ────────────────────────────────────────────────────────────

def test_capitals_and_two_in_one_and_a_guess_from_the_texts():
    assert cre.cased("keisha o'neal mcallister") == "Keisha O'Neal McAllister"
    assert cre.cased("maria de la cruz") == "Maria de la Cruz"
    assert cre.cased("House of Mercy") == "House of Mercy" and not cre.needs_case("House of Mercy")
    assert cre.cased("house of mercy") == "House of Mercy"
    assert cre.cased("ana the") == "Ana The"                   # the last word is a surname, however short
    assert cre.cased("Diane clayta- trigge") == "Diane Clayta- Trigge"
    assert cre.cased("JOHN SMITH JR") == "John Smith Jr"
    assert cre.cased("DeShawn LaToya Price") == "DeShawn LaToya Price"     # already capitalised: as typed
    assert not cre.needs_case("+15550142290") and not cre.needs_case("Ruth Loose")
    assert cre.split_two("Liyah And Meyah Tornes") == ("Liyah Tornes", "Meyah Tornes")
    assert cre.split_two("Mia & Leo Santos") == ("Mia Santos", "Leo Santos")
    assert cre.split_two("Elevation of Grace") is None
    assert cre.guess_name(["DAILY", "Thanks! - Renee"]) == "Renee"
    assert cre.guess_name(["hi this is marcus from the 9am"]) == "Marcus"
    assert cre.guess_name(["I'm coming sunday"]) == ""
    assert cr.is_number("+1 (555) 014-2290") and not cr.is_number("Room 12")


# ─── the person's page ────────────────────────────────────────────────

def test_the_page_says_what_it_edits_and_the_switch_makes_it_read_only(church, monkeypatch):
    t = _client(monkeypatch)
    page = t.get(f"/church/roll/person/{CALVIN}", params=Q).json()
    assert page["can_edit"] is True
    e = page["edit"]
    assert (e["first"], e["last"], e["status"], e["noname"]) == ("Calvin", "Carter", "member", False)
    assert e["address"].startswith("2948 Mason Blvd") and e["confirmed"] is True   # came over in an import
    monkeypatch.setenv("CHURCH_ROLL_EDIT", "off")
    page = t.get(f"/church/roll/person/{CALVIN}", params=Q).json()
    assert page["can_edit"] is False and "edit" not in page
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"first": "Cal"}).status_code == 404
    assert "tidy" not in t.get("/church/roll", params=Q).json()


def test_a_name_saves_as_first_last_and_goes_by_and_the_roll_files_it_at_once(church, monkeypatch):
    t = _client(monkeypatch)
    r = t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"first": "Cal", "last": "Whitfield", "goes_by": "CJ"})
    assert r.status_code == 200 and r.json()["saved"] == ["name", "goes_by"]
    c = _c(church, CALVIN)
    assert c["name"] == "Cal Whitfield" and c["metadata"]["last_name"] == "Whitfield" and c["metadata"]["goes_by"] == "CJ"
    roll = t.get("/church/roll", params=Q).json()
    assert _p(roll, CALVIN)["last"] == "Whitfield"
    page = t.get(f"/church/roll/person/{CALVIN}", params={**Q, "fresh": 1}).json()
    assert page["name"] == "Cal Whitfield" and page["edit"]["goes_by"] == "CJ"
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"first": "  "}).status_code == 400
    assert any(e["event_type"] == "contact_edited" and e["contact_id"] == CALVIN for e in church.t["events"])


def test_naming_a_number_makes_a_guest_never_a_member(church, monkeypatch):
    t = _client(monkeypatch)
    page = t.get(f"/church/roll/person/{NUMBER}", params=Q).json()
    assert page["edit"]["noname"] is True and page["edit"]["guess"] == "Renee"
    assert page["edit"]["said"]["t"] == "DAILY"
    assert "nobody has put a name to it" in page["chief"]["text"]
    assert t.patch(f"/church/roll/person/{NUMBER}", params=Q, json={"first": "Renee", "last": "Jackson"}).status_code == 200
    c = _c(church, NUMBER)
    assert c["name"] == "Renee Jackson" and c["status"] == "lead"


def test_status_in_church_words_member_is_confirmed_and_inactive_keeps_why(church, monkeypatch):
    t = _client(monkeypatch)
    assert t.patch(f"/church/roll/person/{VIC}", params=Q, json={"status": "member"}).status_code == 200
    v = _c(church, VIC)
    assert v["status"] == "active" and v["metadata"]["member_confirmed"]["by"] == OWNER
    assert t.patch(f"/church/roll/person/{VIC}", params=Q, json={"status": "inactive", "inactive_reason": "Moved away"}).status_code == 200
    v = _c(church, VIC)
    assert v["status"] == "inactive" and v["metadata"]["inactive_reason"] == "Moved away"
    assert any(e["event_type"] == "contact_status_changed" and e["data"].get("reason") == "Moved away" for e in church.t["events"])
    assert t.patch(f"/church/roll/person/{VIC}", params=Q, json={"status": "lead"}).status_code == 400


def test_every_about_line_saves_and_bad_input_is_refused(church, monkeypatch):
    t = _client(monkeypatch)
    body = {"mobile": "(555) 201-4478", "email": "cal@example.com", "birthday": "1984-04-14", "address": "1418 Willow Bend Dr",
            "gender": "man", "marital": "married", "anniversary": "2007-06-09", "emergency": "Dana · (555) 201-4479"}
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json=body).status_code == 200
    c = _c(church, CALVIN)
    assert c["phone"] == "(555) 201-4478" and c["email"] == "cal@example.com" and c["birthdate"] == "1984-04-14"
    assert c["metadata"]["address"] == "1418 Willow Bend Dr" and c["metadata"]["marital_status"] == "married"
    e = t.get(f"/church/roll/person/{CALVIN}", params={**Q, "fresh": 1}).json()["edit"]
    assert (e["gender"], e["anniversary"], e["emergency"]) == ("man", "2007-06-09", "Dana · (555) 201-4479")
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"email": "nope"}).status_code == 400
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"birthday": "14/04/1984"}).status_code == 400
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"mobile": "12"}).status_code == 400
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"birthday": ""}).status_code == 200
    assert _c(church, CALVIN)["birthdate"] is None


def test_a_family_from_the_page_start_join_and_leave(church, monkeypatch):
    t = _client(monkeypatch)
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "The Carter family"}}).status_code == 200
    hid = next(a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == CALVIN)
    assert next(h for h in church.t["households"] if h["id"] == hid)["name"] == "The Carter family"
    assert t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"join": hid}}).status_code == 200
    assert {a["contact_id"] for a in church.t["household_adults"] if a["household_id"] == hid} == {CALVIN, DANA}
    assert t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"leave": True}}).status_code == 200
    assert not any(a["contact_id"] == DANA for a in church.t["household_adults"])
    assert t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"join": str(uuid.uuid4())}}).status_code == 404


# ─── adding people ────────────────────────────────────────────────────

def test_adding_a_whole_family_with_a_child_and_her_allergies(church, monkeypatch):
    t = _client(monkeypatch)
    r = t.post("/church/roll/people", params=Q, json={
        "people": [{"first": "Jordan", "last": "Price", "kind": "adult", "mobile": "(555) 018-3321"},
                   {"first": "Jayla", "last": "Price", "kind": "adult", "email": "jayla@example.com"},
                   {"first": "Kai", "last": "Price", "kind": "child", "birthday": "2017-05-12", "allergies": "Peanuts"}],
        "family": {"name": "Price", "address": "22 Marlow Ct"}, "status": "first_time", "first_sunday": "2026-11-15",
        "found": "friend"})
    assert r.status_code == 200, r.text
    ids, hid = r.json()["ids"], r.json()["household_id"]
    assert len(ids) == 3 and hid
    assert next(h for h in church.t["households"] if h["id"] == hid)["name"] == "The Price family"
    jordan, kai = _c(church, ids[0]), _c(church, ids[2])
    assert jordan["status"] == "lead" and jordan["metadata"]["found_us"] == "Friend or family"
    assert jordan["metadata"]["address"] == "22 Marlow Ct" and jordan["metadata"]["first_sunday"] == "2026-11-15"
    child = next(k for k in church.t["children"] if k.get("contact_id") == ids[2])
    assert child["household_id"] == hid and kai["birthdate"] == "2017-05-12"
    assert next(n for n in church.t["child_care_notes"] if n["child_id"] == child["id"])["allergies"] == "Peanuts"
    roll = t.get("/church/roll", params=Q).json()
    assert _p(roll, ids[0])["family"]["id"] == hid


def test_one_member_added_is_confirmed_and_use_that_record_fills_it_in(church, monkeypatch):
    t = _client(monkeypatch)
    r = t.post("/church/roll/people", params=Q, json={"people": [{"first": "Grace", "last": "Kim"}], "family": None,
                                                      "status": "member"})
    gid = r.json()["ids"][0]
    assert r.json()["household_id"] is None and _c(church, gid)["metadata"]["member_confirmed"]
    _c(church, VIC)["phone"] = ""
    r = t.post("/church/roll/people", params=Q, json={"people": [{"use_id": VIC, "first": "Vic", "mobile": "(555) 300-1111"}],
                                                      "family": None, "status": "first_time"})
    had = _c(church, VIC)["phone"]
    assert r.json()["ids"] == [VIC]
    assert _c(church, VIC)["phone"] == (had or "(555) 300-1111")          # fills a gap, never overwrites
    assert t.post("/church/roll/people", params=Q, json={"people": [{"first": ""}], "status": "first_time"}).status_code == 400
    assert t.post("/church/roll/people", params=Q, json={"people": [{"first": "A"}], "status": "vip"}).status_code == 400


# ─── merging ──────────────────────────────────────────────────────────

def test_this_number_is_her_its_texts_move_and_the_record_is_kept_hidden(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", status="active", meta={"imported_from": "Subsplash"})     # no phone on file
    r = t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": NUMBER, "use_number": True})
    assert r.status_code == 200, r.text
    keep, drop = _c(church, TWICE), _c(church, NUMBER)
    assert keep["phone"] == "+15550142290" and keep["status"] == "active"
    assert drop["status"] == "inactive" and drop["metadata"]["merged_into"] == TWICE
    assert {m["contact_id"] for m in church.t["sms_messages"] if m["id"] in ("s1", "s2")} == {TWICE}
    roll = t.get("/church/roll", params=Q).json()
    assert not any(p["id"] == NUMBER for p in roll["people"])
    assert t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": NUMBER}).status_code == 409
    assert t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": TWICE}).status_code == 400
    assert any(e["event_type"] == "contact_merged" for e in church.t["events"])


def _once(church, monkeypatch, *tables):
    """The database's own rule, as production has it: a write that would put
    one person in the same service, group or campaign twice is refused whole."""
    real = sb_clients.sb_patch_as_service

    def patch(path, body, **kw):
        table = path.split("?")[0].strip("/")
        on = cre.ONCE.get(table)
        if table in tables and "contact_id" in body:
            f = dict(x.split("=", 1) for x in path.split("?", 1)[1].split("&"))
            drop = f["contact_id"][3:]
            only = set(f[on][4:-1].split(",")) if on in f else None
            rows = church.t[table]
            have = {r[on] for r in rows if r["contact_id"] == body["contact_id"]}
            if any(r["contact_id"] == drop and (only is None or r[on] in only) and r[on] in have for r in rows):
                return None
        return real(path, body, **kw)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)


def test_two_records_at_one_service_still_bring_the_other_sundays_over(church, monkeypatch):
    """Love City, 2026-12-06: both records checked in that morning, so the
    database refused the move and every earlier Sunday stayed behind."""
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", status="lead")
    _add(church, SAME, "Ruth Abner", status="active")
    church.t["attendance"] += [
        {"id": f"m{i}", "business_id": BIZ, "entry_id": e, "contact_id": who, "name": "Ruth Abner", "method": "self",
         "first_time": False, "checked_in_at": "2026-10-18T14:00:00+00:00"}
        for i, (e, who) in enumerate([("svc-a", SAME), ("svc-b", SAME), ("svc-c", SAME), ("svc-c", TWICE)])]
    _once(church, monkeypatch, "attendance")
    r = t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": SAME})
    assert r.status_code == 200, r.text
    assert r.json()["left"] == []                        # the shared service is on the kept record already
    at = {r["id"]: r["contact_id"] for r in church.t["attendance"] if r["id"] in ("m0", "m1", "m2", "m3")}
    assert at == {"m0": TWICE, "m1": TWICE, "m2": SAME, "m3": TWICE}
    ev = next(e for e in church.t["events"] if e["event_type"] == "contact_merged")
    assert "attendance" in ev["data"]["moved"]


def test_a_group_or_pledge_both_records_hold_is_said_and_the_rest_moves(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", status="active")
    _add(church, SAME, "Ruth Abner", status="active")
    church.t["group_members"] += [{"business_id": BIZ, "group_id": g, "contact_id": who, "role": role}
                                  for g, who, role in (("g-x", SAME, "leader"), ("g-x", TWICE, "member"), ("g-y", SAME, "member"))]
    _once(church, monkeypatch, "group_members")
    r = t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": SAME})
    assert r.json()["left"] == ["group_members"]         # who leads g-x differs: the office is told
    held = {(m["group_id"], m["contact_id"]) for m in church.t["group_members"] if m["group_id"] in ("g-x", "g-y")}
    assert held == {("g-x", SAME), ("g-x", TWICE), ("g-y", TWICE)}


def test_check_ins_that_cant_be_read_are_left_and_said(church, monkeypatch):
    _client(monkeypatch)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda path, body, **kw: None)
    monkeypatch.setattr(cr, "_soft_all", lambda path, order="id.asc": None)
    assert cre._move(BIZ, "attendance", "contact_id", TWICE, LOOSE) is False
    assert cre._move(BIZ, "invoices", "contact_id", TWICE, LOOSE) is False


# ─── Tidy up ──────────────────────────────────────────────────────────

def test_tidy_up_lists_what_needs_it_and_the_roll_counts_it(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Calvin Carter Sr", phone=_c(church, CALVIN).get("phone") or "+15557778888")
    _c(church, CALVIN)["phone"] = _c(church, TWICE)["phone"]
    tidy = t.get("/church/roll/tidy", params=Q).json()
    assert [n["id"] for n in tidy["numbers"]] == [NUMBER] and tidy["numbers"][0]["guess"] == "Renee"
    assert tidy["numbers"][0]["said"] == "DAILY"
    assert {c["id"]: c["fixed"] for c in tidy["caps"]}[SHOUT] == "Keisha O'Neal McAllister"
    assert tidy["two"] == [{"id": TWO, "name": "Liyah And Meyah Tornes", "a": "Liyah Tornes", "b": "Meyah Tornes"}]
    pair = next(s for s in tidy["same"] if {s["a"]["id"], s["b"]["id"]} == {CALVIN, TWICE})
    assert pair["why"] == "same mobile" and pair["a"]["id"] == CALVIN          # the one with Sundays is kept
    assert {c["id"] for c in tidy["confirm"]} == {LOOSE, TWICE}              # everyone else came over in the import
    roll = t.get("/church/roll", params=Q).json()
    assert roll["tidy"]["numbers"] == 1 and roll["tidy"]["two"] == 1
    assert _p(roll, NUMBER)["noname"] is True and _p(roll, LOOSE)["confirmed"] is False
    assert _p(roll, CALVIN)["confirmed"] is True


def test_each_tidy_fix_does_what_it_says(church, monkeypatch):
    t = _client(monkeypatch)
    assert t.post("/church/roll/tidy/caps", params=Q, json={"ids": [SHOUT]}).json() == {"fixed": 1}
    assert _c(church, SHOUT)["name"] == "Keisha O'Neal McAllister"
    ids = t.post("/church/roll/tidy/split", params=Q, json={"id": TWO}).json()["ids"]
    assert _c(church, ids[0])["name"] == "Liyah Tornes" and _c(church, ids[1])["name"] == "Meyah Tornes"
    homes = {a["household_id"] for a in church.t["household_adults"] if a["contact_id"] in ids}
    assert len(homes) == 1
    assert t.post("/church/roll/tidy/numbers-guests", params=Q, json={}).json() == {"filed": 1}
    assert _c(church, NUMBER)["status"] == "lead"
    assert t.post("/church/roll/tidy/confirm", params=Q, json={"id": LOOSE, "keep": True}).status_code == 200
    assert _c(church, LOOSE)["metadata"]["member_confirmed"]
    assert LOOSE not in [c["id"] for c in t.get("/church/roll/tidy", params=Q).json()["confirm"]]
    _add(church, TWICE, "Dana Two", phone="+15559990000")
    _add(church, "33333333-0000-0000-0000-000000000006", "Dana Three", phone="+15559990000")
    _add(church, "33333333-0000-0000-0000-000000000007", "Jordan Price", phone="+15558880000")
    _add(church, "33333333-0000-0000-0000-000000000008", "Jayla Price", phone="+15558880000")
    same = t.get("/church/roll/tidy", params=Q).json()["same"]
    assert any(s["why"] == "same mobile" and TWICE in (s["a"]["id"], s["b"]["id"]) for s in same)
    # A family shares a phone: Jordan and Jayla are two people.
    assert not any("33333333-0000-0000-0000-000000000007" in (s["a"]["id"], s["b"]["id"]) for s in same)
    t.post("/church/roll/tidy/not-same", params=Q, json={"a": TWICE, "b": "33333333-0000-0000-0000-000000000006"})
    assert not any(TWICE in (s["a"]["id"], s["b"]["id"]) for s in t.get("/church/roll/tidy", params=Q).json()["same"])
    assert t.post("/church/roll/tidy/confirm", params=Q, json={"id": LOOSE, "keep": False}).status_code == 200
    assert _c(church, LOOSE)["status"] == "lead"


def test_history_tabs_notes_texts_emails(church, monkeypatch):
    t = _client(monkeypatch)
    church.t["events"] += [{"id": "e1", "business_id": BIZ, "contact_id": NUMBER, "event_type": "contact_note",
                            "data": {"note": "Asked about Wednesday."}, "created_at": "2026-10-22T12:00:00+00:00"},
                           {"id": "e2", "business_id": BIZ, "contact_id": NUMBER, "event_type": "email_sent",
                            "data": {"subject": "Welcome to church"}, "created_at": "2026-10-23T12:00:00+00:00"}]
    notes = t.get(f"/church/roll/person/{NUMBER}/history", params={**Q, "kind": "notes"}).json()["items"]
    assert notes[0]["t"] == "Asked about Wednesday."
    texts = t.get(f"/church/roll/person/{NUMBER}/history", params={**Q, "kind": "texts"}).json()["items"]
    assert [x["t"].split(": ", 1)[1] for x in texts] == ["Thanks! - Renee", "DAILY"]
    emails = t.get(f"/church/roll/person/{NUMBER}/history", params={**Q, "kind": "emails"}).json()["items"]
    assert emails[0]["t"] == "Welcome to church"
    assert t.get(f"/church/roll/person/{NUMBER}/history", params={**Q, "kind": "files"}).status_code == 400


def test_a_number_never_counts_in_this_week(church, monkeypatch):
    v = _roll(church)
    assert _p(v, NUMBER)["noname"] is True
    assert all(n != "+15550142290" for n in v["week"]["new_guests"]["names"])


def test_a_seat_below_staff_cannot_change_the_roll(church, monkeypatch):
    # business_access refuses a seat below manager before the roll's gate runs.
    t = _client(monkeypatch, role="member")
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"first": "X"}).status_code == 404
    assert t.post("/church/roll/people", params=Q, json={"people": [{"first": "X"}], "status": "first_time"}).status_code == 404


# ─── a write that fails says so (the fake answers as Supabase does) ───

def test_a_family_move_that_fails_never_leaves_them_in_no_family(church, monkeypatch):
    t = _client(monkeypatch)
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "The Carter family"}}).status_code == 200
    old = next(a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == CALVIN)
    import church_families
    monkeypatch.setattr(church_families, "make_family", lambda *a, **k: None)
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "Another"}}).status_code == 503
    assert [a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == CALVIN] == [old]
    monkeypatch.setattr(church_families, "join_family", lambda *a, **k: False)
    other = church.t["households"][0]["id"] if church.t["households"][0]["id"] != old else None
    hid = other or str(uuid.uuid4())
    if not other:
        church.t["households"].append({"id": hid, "business_id": BIZ, "name": "The Others"})
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"join": hid}}).status_code == 503
    assert [a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == CALVIN] == [old]
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", lambda path: False)
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"leave": True}}).status_code == 503


def test_a_family_move_writes_the_new_family_before_leaving_the_old(church, monkeypatch):
    t = _client(monkeypatch)
    t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "The Carter family"}})
    t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"start": "The Dana family"}})
    dana_home = next(a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == DANA)
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"join": dana_home}}).status_code == 200
    assert [a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == CALVIN] == [dana_home]


def test_a_grade_that_didnt_save_is_not_saved(church, monkeypatch):
    t = _client(monkeypatch)
    hid = str(uuid.uuid4())
    church.t["households"].append({"id": hid, "business_id": BIZ, "name": "The Carter family"})
    church.t["children"].append({"id": "kid-1", "business_id": BIZ, "household_id": hid, "contact_id": DANA,
                                 "grade": "", "birthdate": None, "active": True})
    real = sb_clients.sb_patch_as_service
    monkeypatch.setattr(sb_clients, "sb_patch_as_service",
                        lambda path, body, **k: None if path.startswith("/children") else real(path, body, **k))
    r = t.patch(f"/church/roll/person/{DANA}", params=Q, json={"grade": "4th"})
    assert r.status_code == 503 and "grade" in r.json()["detail"]


def test_a_childs_allergies_that_didnt_save_come_back_as_a_warning(church, monkeypatch):
    t = _client(monkeypatch)
    real = sb_clients.sb_post_as_service
    monkeypatch.setattr(sb_clients, "sb_post_as_service",
                        lambda path, body, prefer="return=representation", **k: None if path == "/child_care_notes"
                        else real(path, body, prefer, **k))
    r = t.post("/church/roll/people", params=Q, json={
        "people": [{"first": "Jordan", "last": "Price"}, {"first": "Kai", "last": "Price", "kind": "child", "allergies": "Peanuts"}],
        "family": {"name": "Price"}, "status": "first_time"})
    assert r.status_code == 200 and r.json()["household_id"]
    assert "Kai’s allergies didn’t save" in r.json()["warning"]


def test_a_merge_that_stops_halfway_is_finished_by_merging_again(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", status="active")
    real = sb_clients.sb_patch_as_service
    stuck = {"on": True}

    def patch(path, body, **k):
        if stuck["on"] and isinstance(body.get("metadata"), dict) and body["metadata"].get("merged_into"):
            return None                                  # the write that hides the other record
        return real(path, body, **k)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    ask = {"keep": TWICE, "drop": NUMBER, "use_number": True}
    r = t.post("/church/roll/merge", params=Q, json=ask)
    assert r.status_code == 503 and "Merge them again" in r.json()["detail"]
    assert "merged_into" not in _c(church, NUMBER)["metadata"]               # still on the roll, to merge again
    stuck["on"] = False
    r = t.post("/church/roll/merge", params=Q, json=ask)
    assert r.status_code == 200 and r.json()["left"] == []
    assert _c(church, NUMBER)["metadata"]["merged_into"] == TWICE
    assert _c(church, TWICE)["phone"] == "+15550142290" and not _c(church, TWICE)["metadata"].get("other_phones")
    assert {m["contact_id"] for m in church.t["sms_messages"]} == {TWICE}


def test_a_merge_tries_a_move_that_failed_once_more(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", status="active")
    real = sb_clients.sb_patch_as_service
    fails = {"/sms_messages": 1, "/invoices": 99}

    def patch(path, body, **k):
        table = path.split("?")[0]
        if fails.get(table, 0) > 0:
            fails[table] -= 1
            return None
        return real(path, body, **k)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    r = t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": NUMBER})
    assert r.status_code == 200 and r.json()["left"] == ["invoices"]         # one that keeps failing is said
    assert {m["contact_id"] for m in church.t["sms_messages"]} == {TWICE}


def _homes(church, cid):
    return [a["household_id"] for a in church.t["household_adults"] if a["contact_id"] == cid]


def _stuck_in_the_old_family(church, monkeypatch):
    """Taking someone out of a family fails; every other delete works, and a
    household takes its rows with it, as the database does."""
    stuck = {"on": True}

    def delete(path, **k):
        if path.startswith("/household_adults") and stuck["on"]:
            return False
        church.delete(path)
        if path.startswith("/households"):
            have = {h["id"] for h in church.t["households"]}
            church.t["household_adults"] = [a for a in church.t["household_adults"] if a["household_id"] in have]
        return True
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", delete)
    return stuck


def test_starting_a_family_that_fails_leaves_no_spare_families(church, monkeypatch):
    t = _client(monkeypatch)
    url = f"/church/roll/person/{CALVIN}"
    assert t.patch(url, params=Q, json={"family": {"start": "The Carter family"}}).status_code == 200
    old = _homes(church, CALVIN)
    stuck = _stuck_in_the_old_family(church, monkeypatch)
    for _ in range(3):
        r = t.patch(url, params=Q, json={"family": {"start": "Another"}})
        assert r.status_code == 503 and "Nothing changed" in r.json()["detail"]
    assert _homes(church, CALVIN) == old and [h["name"] for h in church.t["households"]] == ["The Carter family"]
    stuck["on"] = False
    assert t.patch(url, params=Q, json={"family": {"start": "Another"}}).status_code == 200
    assert len(_homes(church, CALVIN)) == 1 and _homes(church, CALVIN) != old


def test_a_join_that_stops_halfway_says_so_and_finishes_on_the_next_try(church, monkeypatch):
    t = _client(monkeypatch)
    t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "The Carter family"}})
    t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"start": "The Dana family"}})
    new = _homes(church, DANA)[0]
    stuck = _stuck_in_the_old_family(church, monkeypatch)
    ask = {"family": {"join": new}}
    for _ in range(2):
        r = t.patch(f"/church/roll/person/{CALVIN}", params=Q, json=ask)
        assert r.status_code == 503 and "still in their old one too" in r.json()["detail"]
        assert len(_homes(church, CALVIN)) == 2
    stuck["on"] = False
    assert t.patch(f"/church/roll/person/{CALVIN}", params=Q, json=ask).status_code == 200
    assert _homes(church, CALVIN) == [new]


def test_a_child_is_never_filed_as_an_adult_because_a_read_failed(church, monkeypatch):
    t = _client(monkeypatch)
    t.patch(f"/church/roll/person/{CALVIN}", params=Q, json={"family": {"start": "The Carter family"}})
    home = _homes(church, CALVIN)[0]
    church.broken.add("children")
    assert t.patch(f"/church/roll/person/{DANA}", params=Q, json={"family": {"join": home}}).status_code == 503
    assert _homes(church, DANA) == []


def test_allergies_are_still_said_when_the_family_didnt_save(church, monkeypatch):
    t = _client(monkeypatch)
    import church_families
    monkeypatch.setattr(church_families, "make_family", lambda *a, **k: None)
    r = t.post("/church/roll/people", params=Q, json={
        "people": [{"first": "Jordan", "last": "Price"}, {"first": "Kai", "last": "Price", "kind": "child", "allergies": "Peanuts"},
                   {"first": "Mia", "last": "Price", "kind": "child", "allergies": "Eggs"}],
        "family": {"name": "Price"}, "status": "first_time"})
    assert r.status_code == 200 and not r.json()["household_id"]
    assert "the family didn’t save" in r.json()["warning"]
    assert "Kai and Mia’s allergies didn’t save. Add them on their pages before Sunday." in r.json()["warning"]


def test_two_in_one_says_when_they_arent_in_one_family(church, monkeypatch):
    t = _client(monkeypatch)
    import church_families
    monkeypatch.setattr(church_families, "make_family", lambda *a, **k: None)
    d = t.post("/church/roll/tidy/split", params=Q, json={"id": TWO}).json()
    assert len(d["ids"]) == 2 and "Meyah Tornes to a family" in d["warning"]


# ─── after a merge, nothing finds the hidden record ───────────────────

def test_the_hidden_record_gives_up_the_phone_and_email_the_kept_one_has(church, monkeypatch):
    """A text, a gift and a sign-up take the first record with that phone or
    email. The old record is often the first, and nobody sees it."""
    import text_room
    t = _client(monkeypatch)
    old = _c(church, NUMBER)                                              # older, and first in the table
    old.update(name="Ruth Abner", email="Ruth@Example.com", phone="+15550142290")
    _add(church, TWICE, "Ruth Abner", phone="(555) 014-2290", email="ruth@example.com")
    assert t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": NUMBER}).status_code == 200
    old = _c(church, NUMBER)
    assert old["phone"] is None and old["email"] is None
    assert old["metadata"]["merged_phone"] == "+15550142290" and old["metadata"]["merged_email"] == "Ruth@Example.com"
    assert old["name"] == "Ruth Abner"                                    # old rows still say who
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        c for c in church.t["contacts"] if "0142290" in "".join(ch for ch in str(c["phone"] or "") if ch.isdigit())])
    assert text_room._contact_by_phone(BIZ, "+15550142290")["id"] == TWICE


def test_a_number_that_moves_to_the_kept_record_comes_off_the_hidden_one(church, monkeypatch):
    t = _client(monkeypatch)
    _add(church, TWICE, "Ruth Abner", phone="(555) 300-9999")
    ask = {"keep": TWICE, "drop": NUMBER, "use_number": True}
    assert t.post("/church/roll/merge", params=Q, json=ask).status_code == 200
    assert _c(church, TWICE)["phone"] == "+15550142290" and _c(church, NUMBER)["phone"] is None


def test_a_phone_or_email_only_the_hidden_record_had_stays_on_it(church, monkeypatch):
    """Someone may sign in with it: taking it off would lock them out."""
    t = _client(monkeypatch)
    _c(church, NUMBER).update(name="Ruth Abner", email="old@example.com")
    _add(church, TWICE, "Ruth Abner", phone="(555) 300-9999", email="new@example.com")
    assert t.post("/church/roll/merge", params=Q, json={"keep": TWICE, "drop": NUMBER}).status_code == 200
    old = _c(church, NUMBER)
    assert old["phone"] == "+15550142290" and old["email"] == "old@example.com"
    assert _c(church, TWICE)["metadata"]["other_phones"] == ["+15550142290"]
