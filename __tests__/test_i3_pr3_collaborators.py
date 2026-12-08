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


def test_accept_activates_and_links_user(monkeypatch):
    import sb_clients
    patches = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "pending", "role": "accountant",
         "expiration_at": _future(), "token": "tok"}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: patches.append((p, b)) or [{"id": "c1"}])
    out = bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert out["business_id"] == "biz1" and out["role"] == "accountant"
    path, body = patches[0]
    assert body["status"] == "active" and body["user_id"] == "acct-user" and body["accepted_at"]
    assert "id=eq.c1" in path and "status=eq.pending" in path, "only a link still waiting is taken"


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
    """Both read it waiting; the write names status pending, so the second
    finds nothing left to change and is refused."""
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "pending", "role": "accountant",
         "expiration_at": _future(), "token": "tok"}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: [])
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_Other())
    assert e.value.status_code == 409 and "already been used" in e.value.detail


def test_a_failed_write_is_not_a_yes(monkeypatch):
    from fastapi import HTTPException
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: [
        {"id": "c1", "business_id": "biz1", "status": "pending", "role": "accountant",
         "expiration_at": _future(), "token": "tok"}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: None)
    with pytest.raises(HTTPException) as e:
        bc.accept(bc.AcceptBody(token="tok"), user=_U())
    assert e.value.status_code == 503


def test_is_active_accountant(monkeypatch):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path: [{"id": "c1"}] if "status=eq.active" in path else [])
    assert bc.is_active_accountant("biz1", "acct-user") is True
