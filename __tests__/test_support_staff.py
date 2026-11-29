"""The platform staff role: support-level Mission Control, server-checked.

Kevin (2026-11-28): people on the support team list get the tickets queue,
assigning, replying to churches, bookings, and read-only church accounts.
Not money, pricing and Stripe, platform settings, deploys or coupons.
PLATFORM_OWNER_EMAIL stays the one owner.

Guarded here:
  - who is staff: an ACTIVE support_team row whose email is the login's,
    and the address Supabase CONFIRMED for that login (M-11 re-check);
    off, removed, a different email, unconfirmed, or a failed read is not;
  - the owner is never read from the table;
  - the exact list of routes staff can reach (a new one is a decision);
  - owner-only routes stay owner-only for staff (403), tested by calling;
  - staff see names, not the team's emails; accounts carry no money.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import auth_supabase
import support_router as sr
import support_staff as ss
from lead_admin import PLATFORM_OWNER_EMAIL

STAFF_EMAIL = "helper@example.com"
STAFF_ROW = {"id": "p2", "name": "Dana", "email": STAFF_EMAIL, "active": True}
TICKET = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BIZ = "cccccccc-cccc-cccc-cccc-cccccccccccc"


def _user(email):
    return auth_supabase.AuthedUser(id="u-1", email=email, role="authenticated")


# ─── who counts ──────────────────────────────────────────────────────

_REAL_CONFIRMED = ss.confirmed_email


@pytest.fixture(autouse=True)
def _confirmed(monkeypatch):
    """By default the login's address is confirmed; the tests below that
    are about confirmation set their own answer."""
    monkeypatch.setattr(ss, "confirmed_email", lambda uid: STAFF_EMAIL)


def test_the_owner_is_never_read_from_the_table(monkeypatch):
    def boom(*a):
        raise AssertionError("the owner must not depend on support_team")
    monkeypatch.setattr(ss, "staff_row", boom)
    monkeypatch.setattr(ss, "confirmed_email", boom)
    assert ss.role_of(_user(PLATFORM_OWNER_EMAIL.upper())) == "owner"
    assert ss.require_support(_user(PLATFORM_OWNER_EMAIL)).is_owner


def test_staff_needs_an_active_row_with_the_same_email(monkeypatch):
    import sb_clients
    answers = {}

    def fake_get(path, redact=False):
        assert redact and "active=eq.true" in path
        return answers.get("rows")

    monkeypatch.setattr(sb_clients, "sb_get_as_service", fake_get)

    answers["rows"] = [STAFF_ROW]
    assert ss.require_support(_user("Helper@Example.com")).role == "staff"

    for rows in ([], None,                                     # not on the list / read failed
                 [{**STAFF_ROW, "active": False}],             # turned off
                 [{**STAFF_ROW, "email": "other@example.com"}]):   # a row that isn't theirs
        answers["rows"] = rows
        with pytest.raises(Exception) as e:
            ss.require_support(_user(STAFF_EMAIL))
        assert getattr(e.value, "status_code", None) == 403


@pytest.mark.parametrize("confirmed", [None, "someone-else@example.com"])
def test_staff_needs_the_address_confirmed(monkeypatch, confirmed):
    """M-11 re-check must-fix 1: with email confirmation off in the
    dashboard, whoever signed up first with a team address that had no
    login yet must not be staff. Unconfirmed (None) or a different
    confirmed address opens nothing."""
    monkeypatch.setattr(ss, "staff_row", lambda e: STAFF_ROW if e == STAFF_EMAIL else None)
    monkeypatch.setattr(ss, "confirmed_email", lambda uid: confirmed)
    assert ss.role_of(_user(STAFF_EMAIL)) is None
    with pytest.raises(Exception) as e:
        ss.require_support(_user(STAFF_EMAIL))
    assert getattr(e.value, "status_code", None) == 403


def test_the_confirmed_check_is_the_office_logins_own(monkeypatch):
    """Reused, not rewritten: business_users_router._confirmed_email."""
    import business_users_router as bur
    real = _REAL_CONFIRMED               # the function itself, not the stand-in
    asked = []

    def fake(uid):
        asked.append(uid)
        return STAFF_EMAIL
    monkeypatch.setattr(bur, "_confirmed_email", fake)
    assert real("u-1") == STAFF_EMAIL
    assert asked == ["u-1"]

    def broken(uid):
        raise RuntimeError("auth down")
    monkeypatch.setattr(bur, "_confirmed_email", broken)
    assert real("u-1") is None          # fails closed


def test_a_failed_read_is_not_staff(monkeypatch):
    import sb_clients

    def broken(path, redact=False):
        raise RuntimeError("network")
    monkeypatch.setattr(sb_clients, "sb_get_as_service", broken)
    assert ss.staff_row(STAFF_EMAIL) is None


@pytest.mark.parametrize("email", ["", "not-an-email", "a@b.co,c@d.co", "x@y.co)or(1"])
def test_odd_emails_are_never_looked_up(monkeypatch, email):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda p, redact=False: (_ for _ in ()).throw(AssertionError("no lookup")))
    assert ss.staff_row(email) is None


# ─── which routes open to staff ──────────────────────────────────────

def _routes_using(dep):
    out = set()
    for r in sr.router.routes:
        deps = getattr(getattr(r, "dependant", None), "dependencies", [])
        if any(d.call is dep for d in deps):
            for m in r.methods:
                out.add(f"{m} {r.path}")
    return out


STAFF_ROUTES = {
    "GET /platform/support/queue",
    "POST /platform/support/tickets/{ticket_id}/triage",
    "POST /platform/support/tickets/{ticket_id}/reply",
    "GET /platform/support/team",
    "GET /platform/support/me",
    "GET /platform/support/accounts",
    "GET /platform/support/accounts/{business_id}",
}


def test_the_staff_routes_are_exactly_these():
    assert _routes_using(ss.require_support) == STAFF_ROUTES


def test_these_stay_the_owners():
    owner = _routes_using(sr.require_owner)
    for route in ("POST /platform/support/tickets/{ticket_id}/dispatch",
                  "POST /platform/support/team",
                  "PATCH /platform/support/team/{person_id}",
                  "DELETE /platform/support/team/{person_id}"):
        assert route in owner, route


# ─── calling them as staff ───────────────────────────────────────────

def _app_as(email, monkeypatch):
    monkeypatch.setattr(ss, "staff_row", lambda e: STAFF_ROW if e == STAFF_EMAIL else None)
    monkeypatch.setattr(ss, "confirmed_email", lambda uid: email)
    app = FastAPI()
    app.include_router(sr.router)
    app.dependency_overrides[auth_supabase.require_user] = lambda: _user(email)
    return TestClient(app)


def test_staff_open_the_queue_but_not_the_owners_doors(monkeypatch):
    async def fake_queue(c):
        return {"ok": True, "lanes": {}}
    monkeypatch.setattr(sr, "_load_queue", fake_queue)
    client = _app_as(STAFF_EMAIL, monkeypatch)
    assert client.get("/platform/support/queue").status_code == 200
    assert client.get("/platform/support/me").json()["role"] == "staff"
    assert client.post(f"/platform/support/tickets/{TICKET}/dispatch", json={}).status_code == 403
    assert client.post("/platform/support/team", json={"name": "x", "email": "x@y.co"}).status_code == 403
    assert client.delete("/platform/support/team/p2").status_code == 403


def test_a_stranger_gets_nothing(monkeypatch):
    client = _app_as("someone@church.org", monkeypatch)
    for method, path in (("get", "/platform/support/queue"), ("get", "/platform/support/me"),
                         ("get", "/platform/support/accounts"),
                         ("post", f"/platform/support/tickets/{TICKET}/reply")):
        assert client.request(method, path, json={"text": "hi"}).status_code == 403, path


def test_staff_see_names_not_emails(monkeypatch):
    async def fake_team(c, active_only=False):
        return [{"id": "p1", "name": "Kevin", "email": "k@example.com", "active": True}]
    monkeypatch.setattr(sr, "support_team", fake_team)
    body = _app_as(STAFF_EMAIL, monkeypatch).get("/platform/support/team").json()
    assert body["team"] == [{"id": "p1", "name": "Kevin", "active": True}]
    assert body["can_manage"] is False and body["owner_email"] is None


def test_a_staff_reply_reaches_the_church_and_names_who_sent_it(monkeypatch):
    sent, patched = {}, {}

    async def fake_ticket(c, tid):
        return {"id": tid, "status": "open", "subject": "Help", "business_id": BIZ}

    async def fake_email(c, ticket, text):
        sent["text"] = text
        return True, None

    async def noop(*a, **k):
        return [{}]

    async def fake_upsert(c, ticket, patch):
        patched.update(patch)
        return patch

    monkeypatch.setattr(sr, "_get_ticket", fake_ticket)
    monkeypatch.setattr(sr, "_email_practitioner", fake_email)
    monkeypatch.setattr(sr, "_sb_patch", noop)
    monkeypatch.setattr(sr, "_sb_get", noop)
    monkeypatch.setattr(sr, "_append_message", noop)
    monkeypatch.setattr(sr, "_upsert_triage", fake_upsert)
    r = _app_as(STAFF_EMAIL, monkeypatch).post(
        f"/platform/support/tickets/{TICKET}/reply", json={"text": "We fixed it."})
    assert r.status_code == 200 and r.json()["emailed"] is True
    assert sent["text"] == "We fixed it."
    assert patched["triaged_by"] == STAFF_EMAIL


def test_accounts_carry_no_money(monkeypatch):
    async def fake_get(c, path, params):
        return [{"id": BIZ, "name": "Grace", "type": "ministry", "comp_tier": "church_small",
                 "subscription_status": "active", "subscription_plan": "price_123",
                 "created_at": "2026-11-01", "owner_id": None}]
    monkeypatch.setattr(sr, "_sb_get", fake_get)
    card = _app_as(STAFF_EMAIL, monkeypatch).get("/platform/support/accounts?q=Gr(a*ce").json()["accounts"][0]
    assert card["plan_label"] == "Small Church (comped)"
    for money in ("subscription_plan", "comp_tier", "stripe_customer_id", "owner_id"):
        assert money not in card
