"""Phase I.3 PR3 — accountant collaborators: accept + active-accountant check."""
from __future__ import annotations

import sys
import pathlib
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest

import business_collaborators_router as bc


class _U:
    id = "acct-user"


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
           "expiration_at": _future(), "token": "tok"}
    row.update(over)
    return row


def test_accept_activates_and_links_user(monkeypatch):
    t = _Row(monkeypatch, _waiting())
    out = bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert out["business_id"] == "biz1" and out["role"] == "accountant"
    path, body = t.patches[0]
    assert body["status"] == "active" and body["user_id"] == "acct-user" and body["accepted_at"]
    assert "id=eq.c1" in path and "status=eq.pending" in path, "only a link still waiting is taken"
    assert t.row["user_id"] == "acct-user"


def test_accept_rejects_revoked(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "revoked", "expiration_at": _future(), "token": "tok"}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 409


def test_accept_rejects_expired(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "pending", "expiration_at": _past(), "token": "tok"}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: None)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 409


# ── A link works once (2026-12-07): a used link changes nothing ─────────

class _Other:
    id = "someone-else"


def _used(**over):
    row = {"id": "c1", "business_id": "biz1", "status": "active", "role": "accountant", "user_id": "acct-user",
           "accepted_at": _past(), "expiration_at": _future(), "token": "tok"}
    row.update(over)
    return row


def test_a_used_link_is_refused_to_anyone_else(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used()])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert patches == [], "the accountant's record is left as it is"


def test_the_person_who_used_it_is_told_they_are_in(monkeypatch):
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [_used()])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    out = bc.accept(bc.AcceptBody(token="tok"), user=_U())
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
        bc.accept(bc.AcceptBody(token="tok"), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert patches == []
    assert bc.accept(bc.AcceptBody(token="tok"), user=_U())["already"] is True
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
        bc.accept(bc.AcceptBody(token="tok"), user=_Other())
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
        bc.accept(bc.AcceptBody(token="tok"), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail
    assert t.row["user_id"] == "acct-user", "the accountant's record is untouched"


def test_revoked_while_accepting_is_refused(monkeypatch):
    from fastapi import HTTPException
    _Row(monkeypatch, _waiting(), before_write=lambda row: row.update({"status": "revoked"}))
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 409 and "revoked" in e.value.detail


def test_a_failed_write_is_not_a_yes(monkeypatch):
    from fastapi import HTTPException
    t = _Row(monkeypatch, _waiting(), write_fails=True)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 503 and t.row["status"] == "pending"


def test_a_failed_read_back_is_not_a_yes(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    reads = []

    def get(path):
        reads.append(path)
        return [_waiting()] if len(reads) == 1 else None

    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: [])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 503 and "id=eq.c1" in reads[1]


def test_is_active_accountant(monkeypatch):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: [{"id": "c1"}] if "status=eq.active" in path else [])
    assert bc.is_active_accountant("biz1", "acct-user") is True
