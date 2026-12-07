"""Church documents in the members app (member_portal_documents.py, M-17 PR 2).

Pins:
  * a member sees only what's written for them: Everyone at church, a team's document when they serve on one of
    its teams, a board's when they sit on it; never the office's papers, a draft, a retired document or a version
    still to start (only the version in effect, never an older or newer one)
  * Waiting on you: a team's or board's document asked of them and not yet read, a must-read one first
  * "I've read this" keeps their name, the version and the time (how tick), once; a version they didn't see
    (a newer one in effect since) isn't ticked; a document that asks nothing has no tick
  * a document to sign: the tick is the signature (K4), "I agree to this", and the office counts it
  * a team's leader sees who on their team has read it, and nothing else; a member who doesn't lead sees no names
  * search finds only in what the member may see
  * one person who is a login and on the roll (the same email) is counted once on an Everyone document (N8)
  * Connect's More and Me show the way in only when there's something; the switch off, Kids or a failed read
    hide it; a preview never saves
"""
from __future__ import annotations

import os
import sys

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import church_documents as cd  # noqa: E402
import member_portal as mp  # noqa: E402
import member_portal_documents as mpd  # noqa: E402
from test_church_documents import (ANA, BEN, BIZ, CARA, DEACONS, GREETERS, ID, KIDS, _detail, _live, _new,  # noqa: E402,F401
                                   _file, _patch, _pdf, _typed, client, db, ok)

HOST = "love-city.mysolutionist.app"


@pytest.fixture(autouse=True)
def fresh():
    mpd._ENTRY.clear()
    yield
    mpd._ENTRY.clear()


def _biz(db):
    biz = next(b for b in db.t["businesses"] if b["id"] == BIZ)
    biz.setdefault("settings", {}).setdefault("member_portal", {"enabled": True})   # the members app is on
    return biz


def _me(db, cid):
    row = dict(next(c for c in db.t["contacts"] if c["id"] == cid))
    return {**row, "email": row.get("email") or ""}


def _app(db, monkeypatch, cid, *, preview=False, space=""):
    """The church's members app with this person signed in (the owner's preview when `preview`)."""
    monkeypatch.setenv("CUSTOMER_TOKEN_SECRET", "test-root-secret")
    monkeypatch.setattr(mp, "_church_for_request", lambda req: {"business": _biz(db), "site": {}})
    import rate_limit
    monkeypatch.setattr(rate_limit, "allow_strict", lambda b, k, **kw: True)

    def session(request, church):
        row = _me(db, cid)
        return {"claims": {}, "people": [row], "me": row, **({"preview": True} if preview else {})}
    monkeypatch.setattr(mp, "_session_for", session)
    import member_spaces as msp

    async def resolve(b, me, wanted=""):
        return msp._placed(me, space, {}, space == "kids")
    monkeypatch.setattr(msp, "resolve_async", resolve)

    async def leads(*a, **kw):
        return False
    monkeypatch.setattr(mp, "_leads", leads)
    app = FastAPI()
    app.include_router(mpd.router)

    @app.get("/my/{rest:path}")
    async def page(request: Request, rest: str):
        return await mp.serve(request, "/my/" + rest)
    return TestClient(app, base_url=f"https://{HOST}")


def _shelf(db):
    """Everyone's bylaws; Children's Church's policy (must read) and agreement (to sign); a Greeters note; the
    office's handbook; the Deacons' minutes; a draft; one in effect only next year."""
    docs = {
        "bylaws": _live(title="Bylaws", kind="governing", audience="everyone", ask="read",
                        words="# Membership\nA member has finished the class.\n# Meetings\nThe members meet every January."),
        "safety": _live(title="Child Safety Policy", audience="teams", audience_teams=[KIDS], ask="read",
                        must_read=True),
        "agree": _live(title="Volunteer Agreement", kind="agreement", audience="teams", audience_teams=[KIDS],
                       ask="sign", words="# What you agree to\nTwo adults, always."),
        "greet": _live(title="Greeters Notes", audience="teams", audience_teams=[GREETERS], ask="read"),
        "staff": _live(title="Staff Handbook", audience="staff", ask="read", words="# Pay\nPayday is the 15th."),
        "minutes": _live(title="Deacons Minutes", kind="board", audience="board", audience_board=DEACONS, ask="read"),
    }
    draft = ok(_new(title="Draft Covenant", audience="everyone", ask="read"))["id"]
    ok(_typed(draft, "# Words\nNot yet."))
    docs["draft"] = draft
    later = ok(_new(title="Safe Sanctuary Policy", audience="everyone", ask="read"))["id"]
    ok(_typed(later, "# Doors\nWho watches the doors."))
    ok(_patch(later, status="in_effect", effective_on="2027-03-01"))
    docs["later"] = later
    return docs


def _titles(items):
    return [i["title"] for i in items]


# ─── who sees what ────────────────────────────────────────────────────

def test_a_member_sees_only_whats_written_for_them(db):
    docs = _shelf(db)
    lib = mpd.library(_biz(db), _me(db, BEN))            # Ben serves in Children's Church
    assert _titles(lib["waiting"]) == ["Child Safety Policy", "Volunteer Agreement"]   # must-read first
    assert lib["waiting"][0]["where"] == "Children's Church"
    assert _titles(lib["everyone"]) == ["Bylaws"]
    assert lib["groups"] == []                            # both of the team's are waiting on him
    seen = {i["id"] for i in lib["waiting"] + lib["everyone"]}
    for k in ("greet", "staff", "minutes", "draft", "later"):
        assert docs[k] not in seen, k
        assert mpd.reader(_biz(db), _me(db, BEN), docs[k]) in (None,) or k == "later", k
    # Cara serves on both teams: the Greeters' note is hers too.
    cara = mpd.library(_biz(db), _me(db, CARA))
    assert "Greeters Notes" in _titles(cara["waiting"])


def test_a_document_in_effect_only_later_has_nothing_to_read_yet(db, monkeypatch):
    docs = _shelf(db)
    got = mpd.reader(_biz(db), _me(db, BEN), docs["later"])
    assert got["current"] is None and got["until"] == "March 1, 2027"
    page = _app(db, monkeypatch, BEN).get(f"/my/documents/{docs['later']}").text
    assert "Nothing to read yet: it takes effect March 1, 2027." in page and "Who watches the doors" not in page


def test_only_the_version_in_effect_is_read(db):
    docs = _shelf(db)
    ok(_typed(docs["bylaws"], "# Membership\nA new rule nobody has put in effect."))   # a draft version 2
    got = mpd.reader(_biz(db), _me(db, BEN), docs["bylaws"])
    assert int(got["current"]["n"]) == 1 and "finished the class" in got["body"]
    assert "new rule" not in got["body"]


def test_another_churchs_document_or_a_made_up_id_goes_back_to_the_list(db, monkeypatch):
    _shelf(db)
    c = _app(db, monkeypatch, BEN)
    for bad in ("not-an-id", "eeeeeeee-0000-4000-8000-000000000009"):
        r = c.get(f"/my/documents/{bad}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/my/documents"


# ─── the pages ────────────────────────────────────────────────────────

def test_the_list_on_a_phone(db, monkeypatch):
    _shelf(db)
    page = _app(db, monkeypatch, BEN).get("/my/documents").text
    assert "Church documents" in page and 'type="search"' in page and 'name="viewport"' in page
    assert page.index("Waiting on you") < page.index("For everyone")
    assert "Child Safety Policy" in page and "Staff Handbook" not in page and "Deacons Minutes" not in page
    assert "Draft Covenant" not in page and "Safe Sanctuary" not in page
    assert "ask a question" not in page.lower()           # no Chief for members: search only, said plainly


def test_the_reader_shows_in_short_the_parts_and_the_tick(db, monkeypatch):
    docs = _shelf(db)
    ok(_patch(docs["bylaws"], short="Members finished the class.\nThe members meet in January."))
    page = _app(db, monkeypatch, BEN).get(f"/my/documents/{docs['bylaws']}").text
    assert "In short" in page and "<li>The members meet in January.</li>" in page
    assert 'href="#p-membership"' in page and 'id="p-membership"' in page and 'id="p-meetings"' in page
    assert "Version 1 · in effect" in page
    assert f'action="/my/documents/{docs["bylaws"]}/read"' in page and 'name="n" value="1"' in page
    assert "I&#x27;ve read the Bylaws, version 1, and I&#x27;ll follow it." in page


def test_a_pdf_reads_in_parts_and_paragraphs_on_the_phone(db, monkeypatch):
    """A PDF's printed lines were each their own paragraph here (Kevin, 2026-12-06: "mashed together"). The reader
    takes the words shaped (cd.reflow): a wrapped sentence is one paragraph, a part an h2, a sub-head an h3, a
    numbered item hangs its number, and the jumps are the parts."""
    doc = ok(_new(title="Bylaws", kind="governing", audience="everyone", ask="read"))["id"]
    lines = ["BYLAWS", "I. Membership",
             "A member is a person who has professed faith, been baptized, and completed the membership",
             "class the elders offer each season, and who keeps the covenant of this church.",
             "A. Voting:", "1. Every member aged eighteen or over may vote at a meeting of the members.",
             "II. Meetings", "The members meet every January, and at any other time the elders call them together."]
    ok(_file(doc, "bylaws.pdf", _pdf(lines)))
    ok(_patch(doc, status="in_effect"))
    page = _app(db, monkeypatch, BEN).get(f"/my/documents/{doc}").text
    assert "<p>A member is a person who has professed faith, been baptized, and completed the membership class " \
           "the elders offer each season, and who keeps the covenant of this church.</p>" in page
    assert '<h2 id="p-i-membership">I. Membership</h2>' in page and '<h3 id="p-a-voting">A. Voting:</h3>' in page
    assert '<p class="cdm-item">1. Every member aged eighteen' in page
    nav = page.split('class="cdm-jump"')[1].split("</nav>")[0]
    assert 'href="#p-i-membership"' in nav and 'href="#p-ii-meetings"' in nav and "p-a-voting" not in nav


def test_names_and_words_are_escaped(db, monkeypatch):
    doc = _live(title="<script>x</script> Policy", audience="everyone", ask="read",
                words="# <b>Part</b>\n<img src=x onerror=alert(1)>")
    page = _app(db, monkeypatch, BEN).get(f"/my/documents/{doc}").text
    assert "<script>x</script>" not in page and "<img src=x" not in page
    assert "&lt;script&gt;x&lt;/script&gt; Policy" in page


def test_a_member_searches_only_what_they_may_see(db, monkeypatch):
    docs = _shelf(db)
    assert mpd.find(_biz(db), _me(db, BEN), "payday") == []           # the office's handbook
    hits = mpd.find(_biz(db), _me(db, BEN), "january")
    assert [h["doc_id"] for h in hits] == [docs["bylaws"]] and hits[0]["section"] == "Meetings"
    page = _app(db, monkeypatch, BEN).get("/my/documents", params={"q": "january"}).text
    assert f'href="/my/documents/{docs["bylaws"]}#p-meetings"' in page
    none = _app(db, monkeypatch, BEN).get("/my/documents", params={"q": "payday"}).text
    assert "Nothing in your church" in none and "Staff Handbook" not in none


# ─── the tick ─────────────────────────────────────────────────────────

def test_ive_read_this_is_kept_once_and_the_office_sees_it(db, monkeypatch):
    docs = _shelf(db)
    c = _app(db, monkeypatch, BEN)
    r = c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/my/documents/{docs['safety']}?done=read"
    c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    reads = [x for x in db.t["church_document_reads"] if x["document_id"] == docs["safety"]]
    assert len(reads) == 1 and reads[0]["contact_id"] == BEN and reads[0]["how"] == "tick"
    assert reads[0]["name"] == "Ben Okafor" and reads[0]["version_n"] == 1
    office = ok(_detail(docs["safety"]))
    assert office["reads"]["read"] == 1 and office["reads"]["of"] == 3
    page = c.get(f"/my/documents/{docs['safety']}").text
    assert "You read version 1 on" in page and 'name="agree"' not in page
    assert "Child Safety Policy" not in c.get("/my/documents").text.split("For everyone")[0].split("Waiting on you")[-1]


def test_the_tick_needs_the_box_and_the_version_they_saw(db, monkeypatch):
    docs = _shelf(db)
    c = _app(db, monkeypatch, BEN)
    r = c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1"}, follow_redirects=False)
    assert r.headers["location"].endswith("err=tick")
    ok(_typed(docs["safety"], "# Purpose\nVersion two."))
    ok(client("owner").patch(f"/church/documents/{docs['safety']}/versions/2",
                             json={"business_id": BIZ, "put_in_effect": True}))
    r = c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("err=newer")
    assert not [x for x in db.t["church_document_reads"] if x["document_id"] == docs["safety"]]


def test_no_tick_where_nothing_is_asked_or_it_isnt_theirs(db, monkeypatch):
    docs = _shelf(db)
    have = _live(title="Insurance Certificate", audience="everyone", ask="have")
    c = _app(db, monkeypatch, BEN)
    assert 'name="agree"' not in c.get(f"/my/documents/{have}").text
    for doc in (have, docs["staff"], docs["greet"], docs["draft"]):
        r = c.post(f"/my/documents/{doc}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
        assert r.headers["location"] == "/my/documents", doc
    assert not db.t["church_document_reads"]


def test_a_preview_never_saves(db, monkeypatch):
    docs = _shelf(db)
    c = _app(db, monkeypatch, BEN, preview=True)
    assert 'name="agree"' not in c.get(f"/my/documents/{docs['safety']}").text
    r = c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("err=preview") and not db.t["church_document_reads"]


def test_a_document_to_sign_is_agreed_with_the_tick(db, monkeypatch):
    docs = _shelf(db)
    c = _app(db, monkeypatch, CARA)
    page = c.get(f"/my/documents/{docs['agree']}").text
    assert "I agree to this" in page and "We keep your name, the version and the time." in page
    assert "I agree to the Volunteer Agreement, version 1." in page
    r = c.post(f"/my/documents/{docs['agree']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("done=agreed")
    assert "You agreed to version 1 on" in c.get(f"/my/documents/{docs['agree']}").text
    office = ok(_detail(docs["agree"]))
    assert office["reads"]["read"] == 1 and office["document"]["ask"] == "sign"


# ─── a team's leader ──────────────────────────────────────────────────

def test_a_leader_sees_who_on_their_team_has_read_it_and_nothing_else(db, monkeypatch):
    docs = _shelf(db)
    _app(db, monkeypatch, BEN).post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"},
                                    follow_redirects=False)
    got = mpd.reader(_biz(db), _me(db, ANA), docs["safety"])   # Ana leads Children's Church
    people = {p["name"]: bool(p["at"]) for p in got["team"]["people"]}
    assert people == {"Ana Rivera": False, "Ben Okafor": True, "Cara Diaz": False}
    assert got["team"]["read"] == 1 and got["team"]["names"] == ["Children's Church"]
    page = _app(db, monkeypatch, ANA).get(f"/my/documents/{docs['safety']}").text
    assert "Your team · Children&#x27;s Church" in page and "1 of 3 have read version 1" in page
    assert "Not yet" in page
    # Ben doesn't lead: no names. Everyone's bylaws: no team list for anyone.
    assert mpd.reader(_biz(db), _me(db, BEN), docs["safety"])["team"] is None
    assert mpd.reader(_biz(db), _me(db, ANA), docs["bylaws"])["team"] is None


# ─── one person, two ways in (N8) ─────────────────────────────────────

def test_a_login_on_the_roll_is_counted_once_on_an_everyone_document(db, monkeypatch):
    docs = _shelf(db)
    olivia = "cccccccc-0000-4000-8000-000000000009"
    db.t["contacts"].append({"id": olivia, "business_id": BIZ, "name": "Olivia Office", "email": "Office@LoveCity.org"})
    c = _app(db, monkeypatch, olivia)
    c.post(f"/my/documents/{docs['bylaws']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    office = ok(_detail(docs["bylaws"], "office"))                 # the same person, signed in to the office
    assert office["me"]["read_at"]                                   # already read, in the members app
    ok(client("office").post(f"/church/documents/{docs['bylaws']}/read", json={"business_id": BIZ}))
    assert len([x for x in db.t["church_document_reads"] if x["document_id"] == docs["bylaws"]]) == 1
    assert ok(_detail(docs["bylaws"]))["reads"]["read"] == 1
    # The other way round: read in the office first, the members app says so and doesn't count again.
    ben_login_doc = _live(title="Prayer Guide", audience="everyone", ask="read")
    ok(client("office").post(f"/church/documents/{ben_login_doc}/read", json={"business_id": BIZ}))
    assert "You read version 1 on" in c.get(f"/my/documents/{ben_login_doc}").text
    c.post(f"/my/documents/{ben_login_doc}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert len([x for x in db.t["church_document_reads"] if x["document_id"] == ben_login_doc]) == 1


def test_a_board_member_who_agreed_in_the_office_isnt_waited_on_in_the_members_app(db):
    docs = _shelf(db)
    darnell = "cccccccc-0000-4000-8000-000000000011"
    db.t["contacts"].append({"id": darnell, "business_id": BIZ, "name": "Darnell Deacon", "email": "deacon@lovecity.org"})
    db.t["church_board_members"][0]["contact_id"] = darnell              # one seat: his record and his login
    assert _titles(mpd.library(_biz(db), _me(db, darnell))["waiting"]) == ["Deacons Minutes"]
    ok(client("deacon").post(f"/church/documents/{docs['minutes']}/read", json={"business_id": BIZ}))
    assert mpd.library(_biz(db), _me(db, darnell))["waiting"] == []                 # the review's N1
    assert mpd.reader(_biz(db), _me(db, darnell), docs["minutes"])["mine"]["user_id"] == ID["deacon"]


def _site_row(db):
    """The church as the members app reads it (member_portal's site row): no owner_id."""
    biz = _biz(db)
    return {"id": biz["id"], "name": biz["name"], "type": biz["type"], "settings": biz["settings"],
            "stripe_account_id": None, "is_sample": False}


def _reads(db, doc_id):
    return len([x for x in db.t["church_document_reads"] if x["document_id"] == doc_id])


def test_the_pastor_who_read_it_in_the_office_isnt_asked_again_in_the_members_app(db, monkeypatch):
    import church_board
    monkeypatch.setattr(church_board, "owner_email", lambda uid: "pastor@lovecity.org" if uid == ID["owner"] else "")
    docs = _shelf(db)
    pastor = "cccccccc-0000-4000-8000-000000000010"
    db.t["contacts"].append({"id": pastor, "business_id": BIZ, "name": "Pastor Made-Up", "email": "Pastor@LoveCity.org"})
    ok(client("owner").post(f"/church/documents/{docs['bylaws']}/read", json={"business_id": BIZ}))
    assert mpd.reader(_site_row(db), _me(db, pastor), docs["bylaws"])["mine"]      # the owner looked up
    c = _app(db, monkeypatch, pastor)
    monkeypatch.setattr(mp, "_church_for_request", lambda req: {"business": _site_row(db), "site": {}})
    assert "You read version 1 on" in c.get(f"/my/documents/{docs['bylaws']}").text
    c.post(f"/my/documents/{docs['bylaws']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert _reads(db, docs["bylaws"]) == 1 and ok(_detail(docs["bylaws"]))["reads"]["read"] == 1


def test_a_login_who_read_the_building_rules_in_the_office_isnt_asked_again_with_a_room_request(db):
    import member_asks
    docs = _shelf(db)
    ok(_patch(docs["bylaws"], places=["room_requests"]))
    olivia = "cccccccc-0000-4000-8000-000000000009"
    db.t["contacts"].append({"id": olivia, "business_id": BIZ, "name": "Olivia Office", "email": "Office@LoveCity.org"})
    ok(client("office").post(f"/church/documents/{docs['bylaws']}/read", json={"business_id": BIZ}))
    got = member_asks.room_documents(_site_row(db), _me(db, olivia))
    assert [d["title"] for d in got] == ["Bylaws"] and got[0]["read_at"]            # "You've read it"
    assert not member_asks.documents_missing(got, {})                               # no tick asked for
    member_asks.file_agreed(_site_row(db), _me(db, olivia), got, {f"agree_{docs['bylaws']}": "yes"})
    assert _reads(db, docs["bylaws"]) == 1 and ok(_detail(docs["bylaws"]))["reads"]["read"] == 1
    # Someone who isn't a login is still asked, and their tick is kept.
    got = member_asks.room_documents(_site_row(db), _me(db, BEN))
    assert not got[0]["read_at"] and member_asks.documents_missing(got, {})


# ─── a role's course ──────────────────────────────────────────────────

def test_a_roles_course_reads_the_documents_for_its_team(db):
    import church_role_courses as crc
    docs = _shelf(db)
    for k in ("bylaws", "safety", "agree", "greet", "staff"):
        ok(_patch(docs[k], places=["role_course"]))
    ok(_patch(docs["safety"], short="Two screened adults, always."))
    got = crc.document_lessons(BIZ, [KIDS])
    assert [l["title"] for l in got] == ["Read: Bylaws", "Read: Child Safety Policy", "Read: Volunteer Agreement"]
    safety = got[1]
    assert safety["resource_url"] == f"/my/documents/{docs['safety']}"
    assert safety["content"].startswith("Two screened adults, always.") and "tick I've read this" in safety["content"]
    assert "tap I agree to this" in got[2]["content"]
    assert safety["learning_design"]["document"] == {"id": docs["safety"], "n": 1}
    assert [l["title"] for l in crc.document_lessons(BIZ, [])] == ["Read: Bylaws"]     # a church role: everyone's
    db.missing = True
    assert crc.document_lessons(BIZ, [KIDS]) == []                                   # never holds up a course


# ─── the way in ───────────────────────────────────────────────────────

def test_connect_and_me_show_the_way_in_only_with_something_there(db, monkeypatch):
    import member_lumen_connect as lc
    _shelf(db)
    got = mpd.entry(_biz(db), _me(db, BEN))
    assert got == {"total": 3, "waiting": 2}
    row = lc.more_rows(_biz(db), pastor=None, week_events=None, directory=False, documents=got)
    assert 'href="/my/documents"' in row and "2 waiting on you" in row
    assert lc.more_rows(_biz(db), pastor=None, week_events=None, directory=False, documents=None) == ""
    stranger = "cccccccc-0000-4000-8000-000000000008"
    db.t["contacts"].append({"id": stranger, "business_id": BIZ, "name": "New Person"})
    assert mpd.entry(_biz(db), _me(db, stranger)) == {"total": 1, "waiting": 0}     # the bylaws
    me = mp.render_me(_biz(db), {}, me=_me(db, BEN), people=[_me(db, BEN)], year=2026, gifts=[], give_url="",
                      this_year=2026, documents=got)
    assert 'href="/my/documents"' in me and "Church documents" in me


def test_a_church_with_nothing_in_effect_reads_no_teams_or_boards(db, monkeypatch):
    ok(_new(title="Draft Covenant", audience="everyone", ask="read"))         # a draft only
    looked = []
    monkeypatch.setattr(cd, "person_teams", lambda *a: looked.append("teams") or ([], []))
    monkeypatch.setattr(cd, "person_boards", lambda *a: looked.append("boards") or [])
    assert mpd.entry(_biz(db), _me(db, BEN)) is None and looked == []
    _live(title="Bylaws", kind="governing", audience="everyone", ask="read")
    mpd._ENTRY.clear()
    assert mpd.entry(_biz(db), _me(db, BEN)) == {"total": 1, "waiting": 0} and looked == ["teams", "boards"]


def test_connect_reads_the_documents_beside_its_other_reads():
    import inspect
    import member_portal_lumen as lumen
    src = inspect.getsource(lumen.connect_data)
    gather = src[src.index("await asyncio.gather("):]
    gather = gather[:gather.index("per: Dict[str, int]")]
    assert "asyncio.to_thread(mpd.entry, biz, me)" in gather                  # inside the gather (S5)
    assert src.count("mpd.entry") == 1


# ─── under 18 (Kevin, K2) ─────────────────────────────────────────────

def _born(db, cid, birthdate):
    next(c for c in db.t["contacts"] if c["id"] == cid)["birthdate"] = birthdate


def _in_youth_space(monkeypatch):
    import member_spaces as msp

    async def resolve(b, me, wanted=""):
        return {"space": "youth", "youth": True, "leader": {}, "kids_parent": False, "options": []}
    monkeypatch.setattr(msp, "resolve_async", resolve)


def test_under_18_by_birthday_reads_a_document_to_sign_but_never_agrees(db, monkeypatch):
    docs = _shelf(db)
    _born(db, BEN, "2012-03-01")                          # 14
    lib = mpd.library(_biz(db), _me(db, BEN))
    assert _titles(lib["waiting"]) == ["Child Safety Policy"]                       # reading still asked
    assert "Volunteer Agreement" in [d["title"] for g in lib["groups"] for d in g["docs"]]
    c = _app(db, monkeypatch, BEN)
    page = c.get(f"/my/documents/{docs['agree']}").text
    assert mp._e(mpd.YOUNG) in page and "I agree to this" not in page and 'name="agree"' not in page
    r = c.post(f"/my/documents/{docs['agree']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("err=young") and not _reads(db, docs["agree"])
    r = c.post(f"/my/documents/{docs['safety']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("done=read") and _reads(db, docs["safety"]) == 1   # "I've read this" is fine


def test_no_birthday_in_the_youth_space_counts_as_under_18_and_an_adult_leader_still_agrees(db, monkeypatch):
    docs = _shelf(db)
    _in_youth_space(monkeypatch)
    c = _app(db, monkeypatch, BEN)                         # no birthday on record
    _in_youth_space(monkeypatch)
    assert mp._e(mpd.YOUNG) in c.get(f"/my/documents/{docs['agree']}").text
    r = c.post(f"/my/documents/{docs['agree']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("err=young") and not _reads(db, docs["agree"])
    _born(db, BEN, "1990-03-01")                           # 18 or over by birthday: a leader in the youth space
    r = c.post(f"/my/documents/{docs['agree']}/read", data={"n": "1", "agree": "yes"}, follow_redirects=False)
    assert r.headers["location"].endswith("done=agreed") and _reads(db, docs["agree"]) == 1
    assert mpd.can_agree({"ask": "sign"}, {"birthdate": None}, youth_space=False)   # no birthday, the church space


def test_the_office_never_sends_someone_under_18_a_request_to_sign(db, monkeypatch):
    import church_documents_sign as cds
    from test_church_documents_sign import FakeDocuSeal, _agreement, _me as office_me, _run
    import docuseal_router as dr
    FakeDocuSeal.sent, FakeDocuSeal.fail = [], False
    monkeypatch.setattr(cds.httpx, "AsyncClient", FakeDocuSeal)
    monkeypatch.setattr(dr, "_api_key", lambda: "test-key")
    monkeypatch.setattr(dr, "_auth_headers", lambda: {"X-Auth-Token": "test-key"})
    db.t["esign_documents"] = []
    for cid, em in ((ANA, "ana@example.org"), (BEN, "ben@example.org")):
        next(c for c in db.t["contacts"] if c["id"] == cid)["email"] = em
    _born(db, BEN, "2011-06-01")
    out = _run(cds.send(office_me("office"), _agreement()))
    assert out["sent"] == ["Ana Rivera"] and "Ben Okafor" not in [s["name"] for s in out["skipped"]]
    assert len(FakeDocuSeal.sent) == 1                     # he isn't on the list to send to at all


def test_someone_under_18_is_off_every_still_to_sign_list_and_count_on_a_document_to_sign(db, monkeypatch):
    docs = _shelf(db)
    _born(db, BEN, "2011-06-01")                           # 15: Kevin, off the list by the send's birthday rule
    _born(db, CARA, "1988-02-01")
    agree = ok(_detail(docs["agree"], "owner"))["reads"]
    assert agree["of"] == 2 and sorted(p["name"] for p in agree["waiting"]) == ["Ana Rivera", "Cara Diaz"]
    need = next(n for n in ok(client("owner").get("/church/documents", params={"business_id": BIZ}))["needs"]
                if n["kind"] == "read" and n["doc_id"] == docs["agree"])
    assert need["count"] == 2 and "Ben" not in need["line"]
    lead = mpd.reader(_biz(db), _me(db, ANA), docs["agree"])["team"]                 # Ana leads Children's Church
    assert sorted(p["name"] for p in lead["people"]) == ["Ana Rivera", "Cara Diaz"]
    # A document to read still asks him: reading isn't signing.
    safety = ok(_detail(docs["safety"], "owner"))["reads"]
    assert safety["of"] == 3 and "Ben Okafor" in [p["name"] for p in safety["waiting"]]
    assert "Ben Okafor" in [p["name"] for p in mpd.reader(_biz(db), _me(db, ANA), docs["safety"])["team"]["people"]]
    # No birthday on record isn't under 18 in the office: he's asked to sign again.
    _born(db, BEN, None)
    assert ok(_detail(docs["agree"], "owner"))["reads"]["of"] == 3


def test_off_kids_or_a_failed_read_hides_it(db, monkeypatch):
    docs = _shelf(db)
    monkeypatch.setenv("CHURCH_DOCUMENTS", "off")
    assert mpd.entry(_biz(db), _me(db, BEN)) is None
    r = _app(db, monkeypatch, BEN).get("/my/documents", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my"
    monkeypatch.setenv("CHURCH_DOCUMENTS", "on")
    mpd._ENTRY.clear()
    r = _app(db, monkeypatch, BEN, space="kids").get(f"/my/documents/{docs['bylaws']}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my"
    db.missing = True                                     # the tables before their migration
    assert mpd.entry(_biz(db), _me(db, BEN)) is None


def test_at_owner_only_the_platform_owners_churches(db, monkeypatch):
    import member_asks
    _shelf(db)
    monkeypatch.setenv("CHURCH_DOCUMENTS", "owner")
    assert mpd.church_open(_biz(db)) is False
    monkeypatch.setattr(member_asks, "platform_church", lambda b: str(b) == BIZ)
    assert mpd.church_open(_biz(db)) is True


def test_wired():
    import inspect
    import kmj_intake_automation
    paths = {r.path for r in kmj_intake_automation.app.routes}
    assert "/my/documents/{doc_id}/read" in paths
    assert 'sub == "/my/documents"' in inspect.getsource(mp._serve_page)
    import member_lumen_ui as lm
    assert lm.TAB_OF["documents"] == "connect"


# ─── Chief ────────────────────────────────────────────────────────────

def _chief(db, monkeypatch, who, q):
    import asyncio
    import chief_church_assignments as cca
    import chief_church_documents as ccd
    monkeypatch.setattr(cca, "_turn_user", lambda: ID[who])
    return asyncio.new_event_loop().run_until_complete(ccd.handle(None, {"id": BIZ}, {"q": q}))


def test_chief_quotes_the_line_and_names_the_version_only_from_what_the_asker_sees(db, monkeypatch):
    docs = _shelf(db)
    got = _chief(db, monkeypatch, "care", "january")
    assert not got.get("failed") and got["found"] == 1
    assert "- Bylaws, version 1, in effect since" in got["result"] and "under “Meetings”" in got["result"]
    assert "The members meet every January." in got["result"] and "Quote the line" in got["result"]
    # The office's own handbook: an Office login reads it, the deacon (Member level) reads it as staff too,
    # the Deacons' minutes only the deacon and whoever sees every board; a draft never.
    assert _chief(db, monkeypatch, "office", "payday")["found"] == 1
    ok(_typed(docs["draft"], "# Words\nThe secret quorum rule."))
    assert _chief(db, monkeypatch, "care", "secret quorum")["found"] == 0
    ok(_patch(docs["bylaws"], chief_answers=False))                 # the office said Chief doesn't answer from it
    none = _chief(db, monkeypatch, "care", "january")
    assert none["found"] == 0 and "don't answer from general knowledge" in none["result"]


def test_chief_refuses_plainly_where_its_off_or_unattended(db, monkeypatch):
    import asyncio
    import chief_church_documents as ccd
    _shelf(db)
    unattended = asyncio.new_event_loop().run_until_complete(
        ccd.handle(None, {"id": BIZ}, {"q": "january", "_unattended": True}))
    assert unattended["failed"]
    monkeypatch.setenv("CHURCH_DOCUMENTS", "off")
    off = _chief(db, monkeypatch, "owner", "january")
    assert off["failed"] and ccd.NOT_ON in off["result"] and ccd.open_here(BIZ) is False
    monkeypatch.setenv("CHURCH_DOCUMENTS", "on")
    assert ccd.open_here(BIZ) is True


def test_a_business_that_isnt_a_church_never_hears_about_church_documents(db, monkeypatch):
    _shelf(db)
    next(b for b in db.t["businesses"] if b["id"] == BIZ)["type"] = "salon"
    for switch in ("on", "off"):
        monkeypatch.setenv("CHURCH_DOCUMENTS", switch)
        got = _chief(db, monkeypatch, "owner", "january")
        assert got["failed"] and "church" not in got["result"].lower()             # the review's N8


def test_chief_wired():
    import action_registry
    import chief_areas
    import chief_of_staff
    import church_room_lookups
    assert "church_documents" in chief_of_staff.ACTION_HANDLERS
    assert action_registry.REGISTRY["church_documents"]["chief_only"] is True
    assert church_room_lookups.LOOKUPS["operate:documents"] == ("church_documents",)
    import inspect
    assert '"church_documents"' in inspect.getsource(chief_areas)
