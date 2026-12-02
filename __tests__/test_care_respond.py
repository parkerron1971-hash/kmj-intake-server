"""
test_care_respond.py — the pastor and the office answer a prayer request.

Kevin, 2026-12-02: "Is there a specific place where the pastor or the prayer
team can RESPOND to a prayer request that's been sent? I looked and didn't
see one." Pinned here (care_respond.py):
  * "Send a note" emails the person one of three kind notes from the church,
    signed by whoever sent it; it never repeats the request; it keeps when,
    who and which;
  * no email: a plain reason, nothing sent; not a prayer: no note;
  * a request that needs a pastor can't be answered by a login it wasn't
    handed to (it reads as not there), and nobody else's request either;
  * "Mark answered" keeps who and when and finishes the request; taking it
    off leaves the rest;
  * marking it prayed keeps who did it;
  * before the columns are there the list loads as before, and the two new
    actions say they're waiting, sending and changing nothing.

People, churches and requests here are made up.
"""
from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("AUDITOR_LINK_SECRET", "test-secret-for-care-respond")

import care_respond as R  # noqa: E402
import church_areas  # noqa: E402
import church_keys  # noqa: E402
import private_care as P  # noqa: E402
import sb_clients  # noqa: E402
from fastapi import HTTPException  # noqa: E402

BIZ = "11111111-1111-1111-1111-111111111111"
OWNER = "44444444-4444-4444-4444-444444444444"
CARE = "66666666-6666-6666-6666-666666666666"        # People & Care login
OFFICE = "77777777-7777-7777-7777-777777777777"      # an office login, nothing handed to it

SHARED = "22222222-2222-2222-2222-000000000001"
CRISIS = "22222222-2222-2222-2222-000000000002"
NOMAIL = "22222222-2222-2222-2222-000000000003"
HELP = "22222222-2222-2222-2222-000000000004"
HANDED = "22222222-2222-2222-2222-000000000005"

SEATS = [
    {"user_id": CARE, "role": "manager", "invited_email": "jess@church.test", "name": "Jessica Reed",
     "contact_id": None, "lane": "people_care"},
    {"user_id": OFFICE, "role": "manager", "invited_email": "omar@church.test", "name": "Omar Field",
     "contact_id": None, "lane": "office_leadership"},
]
RESPONSE_COLS = ("prayed_by", "noted_at", "noted_by", "noted_kind", "answered_at", "answered_by")


def _row(rid, **kw):
    base = {"id": rid, "status": "new", "prayed_at": None, "status_changed_at": None, "assigned_to": None,
            "contact_id": None, "prayer_team": False, "needs_pastor": False, "leader_contact_id": None,
            "leader_prayed_at": None, "created_at": "2026-12-01T15:00:00Z",
            "submission": {"name": "Ada Example", "email": "ada@example.test",
                           "prayer_request": "For my sister's surgery"}}
    base.update({k: None for k in RESPONSE_COLS})
    base.update(kw)
    return base


class Fake:
    def __init__(self, columns=True):
        self.columns = columns
        self.requests = [
            _row(SHARED, prayer_team=True),
            _row(CRISIS, needs_pastor=True, submission={"name": "Ben Example", "email": "ben@example.test",
                                                        "prayer_request": "Someone is hurting me"}),
            _row(NOMAIL, submission={"name": "Cara Example", "phone": "555-0100", "prayer_request": "Work"}),
            _row(HELP, submission={"name": "Dee Example", "email": "dee@example.test", "kind": "help",
                                   "need": "Groceries"}),
            _row(HANDED, assigned_to=OFFICE),
        ]
        self.calls = []

    def _cols_ok(self, query):
        return self.columns or not any(c in query for c in RESPONSE_COLS)

    def get(self, path):
        self.calls.append(("GET", path, None))
        table, _, query = path.partition("?")
        table = table.strip("/")
        if table == "businesses":
            if "owner_name" in query:
                return [{"owner_name": "Andre Mitchell"}]
            if "is_sample" in query:
                return [{"is_sample": False}]
            return [{"id": BIZ, "owner_id": OWNER, "name": "Grace Hill Church"}]
        if table == "business_users":
            if "user_id=eq." in query:
                uid = query.split("user_id=eq.", 1)[1].split("&", 1)[0]
                seat = next((s for s in SEATS if s["user_id"] == uid), None)
                return [{"role": seat["role"]}] if seat else []
            return [dict(s) for s in SEATS]
        if table == "ministry_care_settings":
            return [{"lock_minutes": 10, "require_password": False}]
        if table == "ministry_care_requests":
            if not self._cols_ok(query):
                return None
            rows = list(self.requests)
            if query.startswith("id=eq."):
                rid = query.split("id=eq.", 1)[1].split("&", 1)[0]
                rows = [r for r in rows if r["id"] == rid]
            elif "id=in.(" in query:
                ids = query.split("id=in.(", 1)[1].split(")", 1)[0].split(",")
                rows = [r for r in rows if r["id"] in ids]
            elif "or=(" in query:
                uid = query.split("assigned_to.eq.", 1)[1].split(",", 1)[0]
                rows = [r for r in rows if r["assigned_to"] == uid
                        or (r["prayer_team"] is True and r["needs_pastor"] is False)]
            elif "assigned_to=eq." in query:
                uid = query.split("assigned_to=eq.", 1)[1].split("&", 1)[0]
                rows = [r for r in rows if r["assigned_to"] == uid]
            return [dict(r) for r in rows]
        return []

    def patch(self, path, body):
        self.calls.append(("PATCH", path, body))
        if not self.columns and any(c in body for c in RESPONSE_COLS):
            return None
        rid = path.split("id=eq.", 1)[1].split("&", 1)[0]
        row = next(r for r in self.requests if r["id"] == rid)
        row.update(body)
        return [dict(row)]

    def post(self, path, body, **kw):
        self.calls.append(("POST", path, body))
        return [dict(body, id="n1", created_at="now")]

    def row(self, rid):
        return next(r for r in self.requests if r["id"] == rid)


@pytest.fixture
def fake(monkeypatch):
    sent = []

    async def email(biz, to, name, subject, body, key):
        sent.append({"to": to, "name": name, "subject": subject, "body": body, "key": key})
        return True

    def install(**kw):
        f = Fake(**kw)
        f.sent = sent
        monkeypatch.setattr(sb_clients, "sb_get_as_service", f.get)
        monkeypatch.setattr(sb_clients, "sb_patch_as_service", f.patch)
        monkeypatch.setattr(sb_clients, "sb_post_as_service", f.post)
        return f
    import church_follow_up as cfu
    import church_prayer
    import member_push
    monkeypatch.setattr(cfu, "_email", email)
    monkeypatch.setattr(cfu, "_contacts", lambda biz, ids: {})
    monkeypatch.setattr(church_keys, "opened", lambda biz, user, area: None)
    monkeypatch.setattr(church_areas, "my_areas",
                        lambda biz, uid, role: {"areas": ["people_care"] if uid == CARE else ["office"], "by": "picked"})
    monkeypatch.setattr(church_prayer, "office_fields", lambda rows, biz: rows)
    monkeypatch.setattr(church_prayer, "office_people", lambda biz: [])
    monkeypatch.setattr(member_push, "tell_prayed", lambda *a, **k: None)
    return install


def _send(rid, kind="prayed", line=None, who=OWNER, owner=True, shared=False):
    return asyncio.run(R.send_note(BIZ, rid, kind, line, P.CareCaller(who, owner, shared=shared)))


# ─── Send a note ──────────────────────────────────────────────────────

def test_the_pastor_sends_a_kind_note_that_never_repeats_the_request(fake):
    f = fake()
    out = _send(SHARED, "prayed", line="Call me any time this week.")
    assert out["ok"] and out["sent_to"] == "ada@example.test" and out["recorded"]
    [mail] = f.sent
    assert mail["subject"] == "We prayed for you today" and mail["to"] == "ada@example.test"
    assert "Hi Ada," in mail["body"] and "Grace Hill Church is with you." in mail["body"]
    assert "Call me any time this week." in mail["body"]
    assert "— Andre Mitchell, for Grace Hill Church" in mail["body"]
    assert "surgery" not in mail["body"] and "surgery" not in mail["subject"]
    row = f.row(SHARED)
    assert row["noted_by"] == OWNER and row["noted_kind"] == "prayed" and row["noted_at"]
    assert out["request"]["noted_by_name"] == "Andre Mitchell"


def test_each_note_says_its_own_thing(fake):
    f = fake()
    _send(SHARED, "praying")
    _send(SHARED, "answered")
    assert [m["subject"] for m in f.sent] == ["We’re still praying for you", "We’re rejoicing with you"]
    assert "rejoicing with you" in f.sent[1]["body"]
    assert f.row(SHARED)["noted_kind"] == "answered"


def test_a_login_signs_with_their_own_name(fake):
    f = fake()
    _send(SHARED, who=CARE, owner=False, shared=True)
    assert "— Jessica Reed, for Grace Hill Church" in f.sent[0]["body"]
    assert f.row(SHARED)["noted_by"] == CARE


def test_the_senders_line_is_escaped(fake):
    f = fake()
    _send(SHARED, line="<script>x</script>")
    assert "<script>" not in f.sent[0]["body"] and "&lt;script&gt;" in f.sent[0]["body"]


def test_no_email_means_a_plain_reason_and_nothing_sent(fake):
    f = fake()
    with pytest.raises(HTTPException) as e:
        _send(NOMAIL)
    assert e.value.status_code == 400 and "phone number, not an email" in e.value.detail
    assert f.sent == [] and not any(m == "PATCH" for m, _, _ in f.calls)


def test_a_help_request_gets_no_prayer_note(fake):
    f = fake()
    with pytest.raises(HTTPException) as e:
        _send(HELP)
    assert e.value.status_code == 400 and f.sent == []


def test_an_unknown_note_and_a_long_line_are_refused(fake):
    f = fake()
    for kind, line in (("hello", None), ("prayed", "x" * (R.LINE_MAX + 1))):
        with pytest.raises(HTTPException) as e:
            _send(SHARED, kind, line)
        assert e.value.status_code == 400
    assert f.sent == []


def test_a_request_that_needs_a_pastor_stays_with_the_pastors(fake):
    """The People & care login sees shared prayers, never one that needs a
    pastor; an office login sees only what was handed to it."""
    f = fake()
    for who, shared in ((CARE, True), (OFFICE, False)):
        with pytest.raises(HTTPException) as e:
            _send(CRISIS, who=who, owner=False, shared=shared)
        assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        _send(SHARED, who=OFFICE, owner=False)
    assert e.value.status_code == 404
    assert f.sent == []
    # The pastor can; so can the login it was handed to.
    _send(CRISIS)
    _send(HANDED, who=OFFICE, owner=False)
    assert len(f.sent) == 2


def test_a_note_that_didnt_send_records_nothing(fake, monkeypatch):
    f = fake()
    import church_follow_up as cfu

    async def fails(*a, **k):
        return False
    monkeypatch.setattr(cfu, "_email", fails)
    with pytest.raises(HTTPException) as e:
        _send(SHARED)
    assert e.value.status_code == 503 and f.row(SHARED)["noted_at"] is None


# ─── Mark answered, and who prayed ────────────────────────────────────

def test_mark_answered_keeps_who_and_finishes_the_request(fake):
    f = fake()
    out = R.mark_answered(BIZ, SHARED, True, P.CareCaller(OWNER, True))
    row = f.row(SHARED)
    assert row["answered_by"] == OWNER and row["answered_at"]
    assert row["status"] == "closed" and row["prayed_at"] and row["prayed_by"] == OWNER
    assert out["request"]["answered_by_name"] == "Andre Mitchell"
    assert P.lane_of(row, P.CareCaller(OWNER, True)) == "done"
    R.mark_answered(BIZ, SHARED, False, P.CareCaller(OWNER, True))
    assert f.row(SHARED)["answered_at"] is None and f.row(SHARED)["answered_by"] is None
    assert f.row(SHARED)["status"] == "closed"          # the rest stays


def test_marking_it_prayed_keeps_who_did_it(fake):
    f = fake()
    P.update_request(BIZ, HANDED, prayed=True, caller=P.CareCaller(OFFICE, False))
    assert f.row(HANDED)["prayed_by"] == OFFICE
    P.update_request(BIZ, HANDED, prayed=False, caller=P.CareCaller(OFFICE, False))
    assert f.row(HANDED)["prayed_by"] is None


def test_the_list_names_who_answered(fake):
    f = fake()
    f.row(SHARED).update(noted_at="2026-12-02T10:00:00Z", noted_by=CARE, noted_kind="praying",
                         prayed_by=OWNER, prayed_at="2026-12-02T09:00:00Z")
    out = P.list_requests(BIZ, P.CareCaller(OWNER, True))
    assert out["responds"] is True
    r = next(x for x in out["requests"] if x["id"] == SHARED)
    assert r["noted_by_name"] == "Jessica Reed" and r["noted_kind"] == "praying"
    assert r["prayed_by_name"] == "Andre Mitchell"


# ─── Before the columns are there ─────────────────────────────────────

def test_before_the_columns_the_list_loads_and_the_new_actions_wait(fake):
    f = fake(columns=False)
    out = P.list_requests(BIZ, P.CareCaller(OWNER, True))
    assert out["responds"] is False and len(out["requests"]) == 5
    with pytest.raises(HTTPException) as e:
        _send(SHARED)
    assert e.value.status_code == 503 and "one more update" in e.value.detail
    with pytest.raises(HTTPException) as e:
        R.mark_answered(BIZ, SHARED, True, P.CareCaller(OWNER, True))
    assert e.value.status_code == 503
    assert f.sent == [] and f.row(SHARED)["status"] == "new"
    # Marking it prayed still works.
    P.update_request(BIZ, SHARED, prayed=True, caller=P.CareCaller(OWNER, True))
    assert f.row(SHARED)["prayed_at"]


# ─── The routes ───────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import intake_endpoint
    from auth_supabase import require_user
    app = FastAPI()
    app.include_router(intake_endpoint.router)
    who = {"id": OWNER}
    app.dependency_overrides[require_user] = lambda: SimpleNamespace(id=who["id"], email="x@church.test")
    return TestClient(app), who


def test_the_routes_send_a_note_and_mark_answered(client, fake):
    c, who = client
    f = fake()
    r = c.post(f"/intake/private-care/{BIZ}/{SHARED}/reply", json={"kind": "praying"})
    assert r.status_code == 200, r.text
    assert r.json()["request"]["noted_kind"] == "praying" and len(f.sent) == 1
    r = c.patch(f"/intake/private-care/{BIZ}/{SHARED}", json={"answered": True})
    assert r.status_code == 200, r.text
    assert r.json()["request"]["answered_at"] and f.row(SHARED)["status"] == "closed"
    # "Open it again" takes the answer off with the rest.
    r = c.patch(f"/intake/private-care/{BIZ}/{SHARED}", json={"prayed": False, "status": "new", "answered": False})
    assert r.status_code == 200, r.text
    row = f.row(SHARED)
    assert row["answered_at"] is None and row["prayed_at"] is None and row["status"] == "new"


def test_someone_off_the_team_cant_send_a_note(client, fake):
    c, who = client
    f = fake()
    who["id"] = "99999999-9999-9999-9999-999999999999"
    r = c.post(f"/intake/private-care/{BIZ}/{SHARED}/reply", json={"kind": "prayed"})
    assert r.status_code == 403 and f.sent == []
