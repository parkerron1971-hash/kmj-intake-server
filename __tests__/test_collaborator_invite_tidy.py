"""An accountant's invitation link, after #2310: what the /accept-invite page
reads before anyone accepts (GET /collaborators/validate), the owner opening
the link to check it, one working link per person, and a cancel that only
says ok once it's saved. Made-up business and logins throughout."""
from __future__ import annotations

import asyncio
import logging
import pathlib
import sys
import types
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import pytest
from fastapi import HTTPException

import business_collaborators_router as bc

TOK = "7d1f0c2e-4b3a-4c5d-9e8f-0a1b2c3d4e5f"
NEW = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
BIZ = {"id": "biz1", "name": "Made-up Bakery", "owner_id": "owner-1"}


class _Login:
    def __init__(self, uid):
        self.id = uid


ACCOUNTANT, OWNER, ADMIN, STRANGER = (_Login("acct-user"), _Login("owner-1"),
                                      _Login("admin-2"), _Login("someone-else"))


def _future():
    return (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()


def _past():
    return (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


def _waiting(**over):
    row = {"id": "c1", "business_id": "biz1", "status": "pending", "role": "accountant",
           "invited_email": "books@example.com", "invited_by": "admin-2",
           "expiration_at": _future(), "token": TOK}
    row.update(over)
    return row


@pytest.fixture
def db(monkeypatch):
    from test_i2_gl_sync import FakeSB, _parse
    import sb_clients
    fb = FakeSB()
    fb.writes = []

    def patch(path, body):
        """Answers with the rows it changed, as PostgREST's return=representation does."""
        fb.writes.append((path, body))
        table, cons = _parse(path)
        hit = fb._match(table, cons)
        for r in hit:
            r.update(body)
        return [dict(r) for r in hit]

    monkeypatch.setattr(sb_clients, "sb_get_as_service", fb.get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body, **k: fb.post(path, body))
    fb.rows("businesses").append(dict(BIZ))
    return fb


def _row(db, i=0):
    return db.rows("business_collaborators")[i]


# ── The owner, or whoever sent it, opening the link to check it ──────────

@pytest.mark.parametrize("who", [OWNER, ADMIN], ids=["owner", "sent-it"])
def test_opening_your_own_invitation_leaves_it_waiting(db, who):
    db.rows("business_collaborators").append(_waiting())
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=who)
    assert e.value.status_code == 409 and e.value.detail == bc._FOR_THEM
    assert _row(db)["status"] == "pending" and not _row(db).get("user_id") and db.writes == []
    out = bc.accept(bc.AcceptBody(token=TOK), user=ACCOUNTANT)
    assert out["ok"] is True and _row(db)["user_id"] == "acct-user", "the person invited still gets in"


def test_a_failed_read_of_the_business_takes_nothing(monkeypatch):
    import sb_clients
    writes = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: None if path.startswith("/businesses") else [_waiting()])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: writes.append((p, b)) or [])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=ACCOUNTANT)
    assert e.value.status_code == 503 and writes == []


# ── One working link per person ──────────────────────────────────────────

def _invite(monkeypatch, email="books@example.com", user=OWNER):
    import billing_limits
    import ledger_unlock

    async def sent(**k):
        return None

    monkeypatch.setattr(ledger_unlock, "require_unlock", lambda *a, **k: None)
    monkeypatch.setattr(billing_limits, "require_feature", lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "email_sender", types.SimpleNamespace(send_via_resend=sent))
    return asyncio.run(bc.invite("biz1", bc.InviteBody(email=email), None, user=user))


def test_a_new_invitation_stops_the_one_still_waiting(db, monkeypatch):
    db.rows("business_collaborators").append(_waiting())
    out = _invite(monkeypatch, email="  Books@Example.com ")
    assert out["ok"] is True and out["replaced"] == 1
    old, new = _row(db, 0), _row(db, 1)
    assert old["status"] == "revoked" and old.get("revoked_at")
    assert new["status"] == "pending" and new["invited_email"] == "books@example.com"
    new.update({"token": NEW, "expiration_at": _future()})
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=ACCOUNTANT)
    assert e.value.status_code == 409 and "revoked" in e.value.detail
    assert bc.accept(bc.AcceptBody(token=NEW), user=ACCOUNTANT)["ok"] is True


def test_other_addresses_and_other_businesses_are_left_alone(db, monkeypatch):
    db.rows("business_collaborators").extend([
        _waiting(id="c1", invited_email="someone@example.com"),
        _waiting(id="c2", business_id="biz2", token=NEW)])
    out = _invite(monkeypatch)
    assert out["replaced"] == 0
    assert [r["status"] for r in db.rows("business_collaborators")] == ["pending", "pending", "pending"]


def test_someone_who_already_has_access_is_not_sent_another(db, monkeypatch):
    db.rows("business_collaborators").append(
        _waiting(status="active", user_id="acct-user", accepted_at=_past()))
    with pytest.raises(HTTPException) as e:
        _invite(monkeypatch)
    assert e.value.status_code == 409 and "already has access" in e.value.detail
    assert len(db.rows("business_collaborators")) == 1 and db.writes == []


def test_a_failed_read_sends_nothing(db, monkeypatch):
    import sb_clients
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: None if path.startswith("/business_collaborators") else real(path))
    with pytest.raises(HTTPException) as e:
        _invite(monkeypatch)
    assert e.value.status_code == 503 and db.rows("business_collaborators") == []


def test_it_counts_the_links_it_really_cancelled(db, monkeypatch):
    """Two waiting; the owner cancels one by hand at the same moment. The
    count is what the write cancelled, and the new link still goes."""
    import sb_clients
    db.rows("business_collaborators").extend([_waiting(id="c1"), _waiting(id="c2", token=NEW)])
    real = sb_clients.sb_patch_as_service

    def cancelled_by_hand_first(path, body):
        if body.get("status") == "revoked" and "id=in." in path:
            _row(db, 1).update({"status": "revoked"})
        return real(path, body)

    monkeypatch.setattr(sb_clients, "sb_patch_as_service", cancelled_by_hand_first)
    out = _invite(monkeypatch)
    assert out["replaced"] == 1 and len(db.rows("business_collaborators")) == 3


def test_accepting_while_a_new_link_is_made_sends_no_second(db, monkeypatch):
    """The person accepts the waiting link between the read and the cancel:
    they have access now, so no second link is made."""
    import sb_clients
    db.rows("business_collaborators").append(_waiting())
    real = sb_clients.sb_patch_as_service

    def accepted_first(path, body):
        if body.get("status") == "revoked":
            _row(db).update({"status": "active", "user_id": "acct-user", "accepted_at": _past()})
        return real(path, body)

    monkeypatch.setattr(sb_clients, "sb_patch_as_service", accepted_first)
    with pytest.raises(HTTPException) as e:
        _invite(monkeypatch)
    assert e.value.status_code == 409 and "already has access" in e.value.detail
    assert len(db.rows("business_collaborators")) == 1 and _row(db)["status"] == "active"


def test_a_cancel_that_didnt_save_sends_nothing(db, monkeypatch):
    import sb_clients
    db.rows("business_collaborators").append(_waiting())
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: None)
    with pytest.raises(HTTPException) as e:
        _invite(monkeypatch)
    assert e.value.status_code == 503 and len(db.rows("business_collaborators")) == 1


# ── Cancelling says ok only once it's saved ──────────────────────────────

def test_cancelling_says_ok_once_saved(db):
    db.rows("business_collaborators").append(_waiting(status="active", user_id="acct-user"))
    assert bc.revoke("c1", "biz1", user=OWNER) == {"ok": True}
    assert _row(db)["status"] == "revoked"


def test_a_cancel_that_didnt_save_is_not_ok(db, monkeypatch):
    import sb_clients
    db.rows("business_collaborators").append(_waiting(status="active", user_id="acct-user"))
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: None)
    with pytest.raises(HTTPException) as e:
        bc.revoke("c1", "biz1", user=OWNER)
    assert e.value.status_code == 503 and _row(db)["status"] == "active"


# ── What the page reads before anyone accepts ────────────────────────────

@pytest.mark.parametrize("row,state", [
    ({}, "waiting"),
    ({"expiration_at": _past()}, "expired"),
    ({"status": "expired", "expiration_at": _past()}, "expired"),
    ({"status": "revoked"}, "cancelled"),
    ({"status": "active", "user_id": "acct-user", "accepted_at": _past()}, "used"),
    ({"status": "pending", "user_id": None, "accepted_at": _past()}, "used"),
])
def test_the_page_is_told_what_became_of_the_link(db, row, state):
    db.rows("business_collaborators").append(_waiting(**row))
    out = bc.validate_invite(TOK, user=None)
    assert out["state"] == state and out["business_name"] == "Made-up Bakery" and out["role"] == "accountant"
    assert ("email" in out) == (state == "waiting"), "the address only while the link is waiting"
    assert "yours" not in out and "sent_by_you" not in out and "business_id" not in out
    assert db.writes == [], "reading it changes nothing"
    taken = True
    try:
        bc.accept(bc.AcceptBody(token=TOK), user=STRANGER)
    except HTTPException:
        taken = False
    assert taken == (state == "waiting"), "the page and the Accept agree"


@pytest.mark.parametrize("token", ["", "tok", f"{TOK}&status=eq.active", TOK[:-1]])
def test_a_token_that_isnt_one_is_not_found_without_a_read(monkeypatch, token):
    import sb_clients
    reads = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: reads.append(path) or [_waiting()])
    assert bc.validate_invite(token, user=None) == {"ok": True, "state": "not_found"} and reads == []


def test_an_unknown_link_is_not_found(db):
    assert bc.validate_invite(TOK, user=None) == {"ok": True, "state": "not_found"}


@pytest.mark.parametrize("broken", ["/business_collaborators", "/businesses"])
def test_a_failed_read_is_not_not_found(monkeypatch, broken):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: None if path.startswith(broken) else
                        ([dict(BIZ)] if path.startswith("/businesses") else [_waiting()]))
    with pytest.raises(HTTPException) as e:
        bc.validate_invite(TOK, user=None)
    assert e.value.status_code == 503


def test_signed_in_the_page_knows_whose_it_is(db):
    db.rows("business_collaborators").append(
        _waiting(status="active", user_id="acct-user", accepted_at=_past()))
    mine = bc.validate_invite(TOK, user=ACCOUNTANT)
    assert mine["yours"] is True and mine["business_id"] == "biz1" and mine["sent_by_you"] is False
    other = bc.validate_invite(TOK, user=STRANGER)
    assert other["yours"] is False and "business_id" not in other


@pytest.mark.parametrize("who", [OWNER, ADMIN], ids=["owner", "sent-it"])
def test_the_page_knows_who_sent_it(db, who):
    db.rows("business_collaborators").append(_waiting())
    out = bc.validate_invite(TOK, user=who)
    assert out["sent_by_you"] is True and out["yours"] is False and "business_id" not in out


def test_the_address_answers_without_a_sign_in_and_changes_nothing(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    db.rows("business_collaborators").append(_waiting())
    app = FastAPI()
    app.include_router(bc.router)
    r = TestClient(app).get(f"/collaborators/validate?token={TOK}")
    assert r.status_code == 200 and r.json()["state"] == "waiting" and db.writes == []


# ── The request log and error reports keep a link's secret out ──────────

@pytest.mark.parametrize("line,kept", [
    (f'1.2.3.4 - "GET /collaborators/validate?token={TOK} HTTP/1.1" 200',
     '"GET /collaborators/validate?token=<redacted> HTTP/1.1" 200'),
    (f"token={TOK}", "token=<redacted>"),
    (f"/business_collaborators?token=eq.{TOK}&select=*&limit=1",
     "/business_collaborators?token=eq.<redacted>&select=*&limit=1"),
    (f"/team/validate?token={TOK}&x=1", "/team/validate?token=<redacted>&x=1"),
])
def test_the_request_log_hides_an_invitation_link(line, kept):
    import access_log_redaction as alr
    out = alr.redact(line)
    assert TOK not in out and kept in out


def test_other_query_values_are_left_alone():
    import access_log_redaction as alr
    line = "/auth/v1/token?grant_type=refresh_token&x_token=1&tokens=2"
    assert alr.redact(line) == line


def test_the_access_log_line_and_an_error_report_hide_it():
    import access_log_redaction as alr
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4", "GET", f"/collaborators/validate?token={TOK}", "1.1", 503), None)
    alr.RedactCredentialPaths().filter(record)
    assert TOK not in record.getMessage()
    event = {"request": {"url": f"https://api.example.com/collaborators/validate?token={TOK}",
                         "query_string": f"token={TOK}"},
             "transaction": "/collaborators/validate"}
    assert TOK not in str(alr.scrub_sentry_event(event))
