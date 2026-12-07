"""
test_chief_sole_login.py: has only one login ever used this church?

The app gives a church's owner back every old device copy of Chief's chats
(kept by church only, before 2026-12-07) when this says yes. A wrong yes
would show one person's old chats to another, so these pin every kind of
evidence that makes it no, a failed read that makes it "can't say" (503),
and the owner-only door.
"""
import inspect
import pathlib

import pytest
from fastapi import HTTPException

import chief_sole_login as csl

BIZ = "11111111-1111-1111-1111-111111111111"
OWNER = "22222222-2222-2222-2222-222222222222"
OTHER = "33333333-3333-3333-3333-333333333333"


class Reads:
    """sb_get_as_service, by table: rows to hand back, or None for a failed read."""

    def __init__(self, **rows):
        self.rows = rows
        self.paths = []

    def __call__(self, path, *, redact=False):
        assert redact, "the reads carry ids: keep them out of the failure log"
        self.paths.append(path)
        table = path.split("?", 1)[0].strip("/")
        return self.rows.get(table, [])


def test_a_church_nobody_else_has_used_is_sole():
    assert csl.sole_login(BIZ, OWNER, Reads()) is True


def test_the_owners_own_seat_is_not_a_second_login():
    reads = Reads(business_users=[{"user_id": OWNER, "joined_at": "2026-01-01T00:00:00Z"}])
    assert csl.sole_login(BIZ, OWNER, reads) is True


def test_an_invitation_nobody_took_is_not_a_login():
    reads = Reads(business_users=[{"user_id": None, "joined_at": None}],
                  business_collaborators=[{"user_id": None, "accepted_at": None}])
    assert csl.sole_login(BIZ, OWNER, reads) is True


@pytest.mark.parametrize("table,row", [
    ("business_users", {"user_id": OTHER, "joined_at": None}),
    ("business_users", {"user_id": None, "joined_at": "2026-02-01T00:00:00Z"}),
    ("business_collaborators", {"user_id": OTHER, "accepted_at": None}),
    ("business_collaborators", {"user_id": None, "accepted_at": "2026-02-01T00:00:00Z"}),
    ("chief_conversations", {"user_id": OTHER}),
    ("api_usage", {"user_id": OTHER}),
])
def test_any_sign_of_another_login_makes_it_not_sole(table, row):
    assert csl.sole_login(BIZ, OWNER, Reads(**{table: [row]})) is False


def test_a_row_it_cannot_read_vouches_for_nothing():
    assert csl.sole_login(BIZ, OWNER, Reads(chief_conversations=["?"])) is False


@pytest.mark.parametrize("table", ["business_users", "business_collaborators",
                                   "chief_conversations", "api_usage"])
def test_a_failed_read_cannot_say(table):
    assert csl.sole_login(BIZ, OWNER, Reads(**{table: None})) is None
    assert csl.sole_login(BIZ, OWNER, Reads(**{table: {"message": "boom"}})) is None


def test_no_owner_cannot_say():
    assert csl.sole_login(BIZ, "", Reads()) is None


def test_every_kind_of_evidence_is_read_with_the_right_filter():
    reads = Reads()
    csl.sole_login(BIZ, OWNER, reads)
    by_table = {p.split("?", 1)[0].strip("/"): p for p in reads.paths}
    assert set(by_table) == {"business_users", "business_collaborators",
                             "chief_conversations", "api_usage"}
    for table, path in by_table.items():
        assert f"business_id=eq.{BIZ}" in path, table
    assert f"or=(user_id.neq.{OWNER},joined_at.not.is.null)" in by_table["business_users"]
    assert f"or=(user_id.neq.{OWNER},accepted_at.not.is.null)" in by_table["business_collaborators"]
    assert f"user_id=neq.{OWNER}" in by_table["chief_conversations"]
    assert f"user_id=neq.{OWNER}" in by_table["api_usage"]


def test_the_route_is_a_get_behind_the_owner_door():
    routes = {r.path: set(r.methods) for r in csl.router.routes}
    assert routes.get("/chief-device/sole-login") == {"GET"}
    assert 'business_access("owner")' in inspect.getsource(csl.chief_sole_login)


class _User:
    def __init__(self, uid):
        self.id = uid


class _Session:
    def __init__(self, uid):
        self.user = _User(uid)


def test_a_seat_with_the_owner_role_is_not_the_churchs_owner(monkeypatch):
    monkeypatch.setattr(csl, "sole_login", lambda *a, **k: True)
    assert csl.chief_sole_login(BIZ, {"owner_id": OWNER}, _Session(OTHER)) == {"sole": False}
    assert csl.chief_sole_login(BIZ, {"owner_id": None}, _Session(OTHER)) == {"sole": False}
    assert csl.chief_sole_login(BIZ, {"owner_id": OWNER}, _Session(OWNER)) == {"sole": True}


def test_a_failed_read_answers_503(monkeypatch):
    monkeypatch.setattr(csl, "sole_login", lambda *a, **k: None)
    with pytest.raises(HTTPException) as e:
        csl.chief_sole_login(BIZ, {"owner_id": OWNER}, _Session(OWNER))
    assert e.value.status_code == 503


def test_the_server_serves_it():
    src = (pathlib.Path(__file__).resolve().parent.parent / "kmj_intake_automation.py").read_text(encoding="utf-8")
    assert "from chief_sole_login import router as chief_sole_login_router" in src
    assert "app.include_router(chief_sole_login_router)" in src
