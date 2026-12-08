"""Phase I.3 PR3 — accountant collaborators: accept + active-accountant check."""
from __future__ import annotations

import sys
import pathlib
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import pytest

import business_collaborators_router as bc


class _U:
    id = "acct-user"


TOK = "7d1f0c2e-4b3a-4c5d-9e8f-0a1b2c3d4e5f"    # made up, shaped like the table's uuid


def _future():
    return (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()


def _past():
    return (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()


class _Row:
    """One business_collaborators row: a read returns it as it is now; a
    write lands only where the path's status=eq.pending still holds, and
    (like FakeSB) answers with nothing, so the route reads it back."""
    def __init__(self, monkeypatch, row, before_write=None, write_fails=False):
        import sb_clients
        self.row, self.patches, self.before_write, self.write_fails = dict(row), [], before_write, write_fails
        monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [dict(self.row)])
        monkeypatch.setattr(sb_clients, "sb_patch_as_service", self.patch)

    def patch(self, path, body):
        self.patches.append((path, body))
        if self.before_write:
            self.before_write(self.row)
        if self.write_fails:
            return None
        if "status=eq.pending" not in path or self.row.get("status") == "pending":
            self.row.update(body)
        return []


def _waiting(**over):
    row = {"id": "c1", "business_id": "biz1", "status": "pending", "role": "accountant",
           "expiration_at": _future(), "token": TOK}
    row.update(over)
    return row


def test_accept_activates_and_links_user(monkeypatch):
    t = _Row(monkeypatch, _waiting())
    out = bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert out["business_id"] == "biz1" and out["role"] == "accountant"
    path, body = t.patches[0]
    assert body["status"] == "active" and body["user_id"] == "acct-user" and body["accepted_at"]
    assert "id=eq.c1" in path and "status=eq.pending" in path, "only a link still waiting is taken"
    assert t.row["user_id"] == "acct-user"


def test_accept_rejects_revoked(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "revoked", "expiration_at": _future(), "token": TOK}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 409


def test_accept_rejects_expired(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "pending", "expiration_at": _past(), "token": TOK}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: None)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 409


# ── A link works once (2026-12-07): a used link changes nothing ─────────

class _Other:
    id = "someone-else"


def _used(**over):
    row = {"id": "c1", "business_id": "biz1", "status": "active", "role": "accountant", "user_id": "acct-user",
           "accepted_at": _past(), "expiration_at": _future(), "token": TOK}
    row.update(over)
    return row


def test_a_used_link_is_refused_to_anyone_else(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used()])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert patches == [], "the accountant's record is left as it is"


def test_the_person_who_used_it_is_told_they_are_in(monkeypatch):
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used()])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    out = bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert out == {"ok": True, "already": True, "business_id": "biz1", "role": "accountant"}
    assert patches == []


def test_an_old_used_link_never_expires_the_accountant(monkeypatch):
    """Past its 7 days, a used link once set the active accountant's record
    to expired, for anyone who opened it."""
    from fastapi import HTTPException
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used(expiration_at=_past())])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert patches == []
    assert bc.accept(bc.AcceptBody(token=TOK), user=_U())["already"] is True
    assert patches == []


@pytest.mark.parametrize("row", [
    {"status": "active", "user_id": None, "accepted_at": None},      # active, no login kept
    {"status": "pending", "user_id": "acct-user", "accepted_at": None},  # a login already on it
    {"status": "pending", "user_id": None, "accepted_at": _past()},  # accepted once before
])
def test_any_sign_of_use_counts_as_used(monkeypatch, row):
    from fastapi import HTTPException
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used(**row)])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_Other())
    assert e.value.status_code == 409 and patches == []


def test_two_people_at_once_only_one_gets_it(monkeypatch):
    """Both read it waiting; the accountant's write lands first. The second
    write names status pending, so it changes nothing, and the read-back
    shows whose it is: the second person is refused, the accountant kept."""
    from fastapi import HTTPException

    def accountant_got_there_first(row):
        row.update({"status": "active", "user_id": "acct-user", "accepted_at": _past()})

    t = _Row(monkeypatch, _waiting(), before_write=accountant_got_there_first)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert t.row["user_id"] == "acct-user", "the accountant's record is untouched"


def test_revoked_while_accepting_is_refused(monkeypatch):
    from fastapi import HTTPException
    _Row(monkeypatch, _waiting(), before_write=lambda row: row.update({"status": "revoked"}))
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 409 and "revoked" in e.value.detail


def test_a_failed_write_is_not_a_yes(monkeypatch):
    from fastapi import HTTPException
    t = _Row(monkeypatch, _waiting(), write_fails=True)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 503 and t.row["status"] == "pending"


def test_their_own_expired_record_is_not_a_yes(monkeypatch):
    """The old route set an accountant's own record to expired and kept their
    login on it. Opening the link again must not tell them they're in."""
    from fastapi import HTTPException
    t = _Row(monkeypatch, _used(status="expired", expiration_at=_past()))
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 409 and t.patches == []
    assert "ask for a new one" in e.value.detail


def test_a_failed_read_back_is_not_a_yes(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    reads = []

    def get(path):
        if path.startswith("/businesses"):    # who owns it (the owner can't take it): read fine
            return [{"name": "Made-up Bakery", "owner_id": "owner-1"}]
        reads.append(path)
        return [_waiting()] if len(reads) == 1 else None

    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: [])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 503 and "id=eq.c1" in reads[1]


def test_the_same_person_twice_at_once_is_in_both_times(monkeypatch):
    first = lambda row: row.update({"status": "active", "user_id": "acct-user", "accepted_at": _past()})
    _Row(monkeypatch, _waiting(), before_write=first)
    assert bc.accept(bc.AcceptBody(token=TOK), user=_U())["ok"] is True


def test_a_write_that_saved_but_lost_its_reply_is_a_yes(monkeypatch):
    import sb_clients
    t = _Row(monkeypatch, _waiting())
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: (t.patch(p, b), None)[1])
    assert bc.accept(bc.AcceptBody(token=TOK), user=_U())["ok"] is True


OLD, NEW = "0f3c1a2b-5d6e-4f70-8a91-b2c3d4e5f607", "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"


@pytest.mark.parametrize("old", [
    {"status": "active", "user_id": "first-login", "accepted_at": _past()},
    {"status": "expired", "expiration_at": _past()},
    {"status": "revoked"},
])
def test_a_new_link_works_and_the_old_one_stays_refused(monkeypatch, old):
    from fastapi import HTTPException
    from test_i2_gl_sync import FakeSB
    import sb_clients
    fb = FakeSB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", fb.get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", fb.patch)
    fb.rows("business_collaborators").extend([
        _waiting(id="c1", token=OLD, **old), _waiting(id="c2", token=NEW)])
    before = dict(fb.rows("business_collaborators")[0])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=OLD), user=_U())
    assert e.value.status_code == 409
    assert bc.accept(bc.AcceptBody(token=NEW), user=_U())["ok"] is True
    assert fb.rows("business_collaborators")[0] == before


def test_opening_the_address_without_signing_in_accepts_nothing(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    t = _Row(monkeypatch, _waiting())
    app = FastAPI()
    app.include_router(bc.router)
    c = TestClient(app)
    assert c.get(f"/collaborators/accept?token={TOK}").status_code == 405
    assert c.post("/collaborators/accept", json={"token": TOK}).status_code == 401
    assert t.patches == []


@pytest.mark.parametrize("token", ["tok", "", f"{TOK}&status=eq.active", TOK[:-1]])
def test_a_token_that_isnt_one_is_not_found_without_a_read(monkeypatch, token):
    from fastapi import HTTPException
    import sb_clients
    reads = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: reads.append(path) or [_waiting()])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=token), user=_U())
    assert e.value.status_code == 404 and reads == []


def test_a_failed_first_read_is_not_not_found(monkeypatch):
    """A read that failed isn't "invitation not found": the right person
    would think their link was wrong. It's a 503, and nothing is written."""
    from fastapi import HTTPException
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: None)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token=TOK), user=_U())
    assert e.value.status_code == 503 and patches == []


def test_is_active_accountant(monkeypatch):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: [{"id": "c1"}] if "status=eq.active" in path else [])
    assert bc.is_active_accountant("biz1", "acct-user") is True
