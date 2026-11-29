"""The support team: who answers tickets, who has which one, and what the
queue now says about the business that filed it.

Guarded here:
  - the team endpoints are the platform owner's, and nobody else's;
  - a ticket can only be handed to someone on the team (an unknown id would
    otherwise reach the foreign key and 502), and "" lets go of it;
  - the queue names the plan and church/practitioner of every ticket, and a
    failed business read never blanks the queue;
  - the table is service-role only (RLS on, no policies).
"""
from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import support_router as sr

TICKET = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BIZ = "cccccccc-cccc-cccc-cccc-cccccccccccc"
KEVIN = "11111111-1111-1111-1111-111111111111"
AWAY = "22222222-2222-2222-2222-222222222222"

MIGRATION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "supabase", "APPLY-2026-11-28-support-team.sql")


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(sr.router)
    return app


@pytest.mark.parametrize("method,path", [
    ("get", "/platform/support/team"),
    ("post", "/platform/support/team"),
    ("patch", f"/platform/support/team/{KEVIN}"),
    ("delete", f"/platform/support/team/{KEVIN}"),
])
def test_the_team_is_shut_without_the_owner(method, path):
    r = TestClient(_app()).request(method, path, json={"name": "x", "email": "a@b.co"})
    assert r.status_code in (401, 403), r.text


def test_the_table_is_server_only():
    sql = open(MIGRATION, encoding="utf-8").read().lower()
    assert "alter table public.support_team enable row level security" in sql
    assert "revoke all on public.support_team from anon, authenticated" in sql
    assert "create policy" not in sql
    # The assignment is ours to know: it lives on the operator-only table.
    assert re.search(r"alter table public\.support_triage\s+add column if not exists assigned_to", sql)
    assert "support_tickets" not in sql.split("-- idempotent")[1]


@pytest.mark.parametrize("name,email", [
    ("", "a@b.co"), ("Kevin", "not-an-email"), ("Kevin", "two@@b.co"),
    ("Kevin", "a b@c.co"), ("x" * 81, "a@b.co"),
])
def test_a_bad_person_is_refused(name, email):
    with pytest.raises(HTTPException) as e:
        sr._clean_member(sr.TeamMemberBody(name=name, email=email), creating=True)
    assert e.value.status_code == 422


def test_email_is_kept_lowercase():
    row = sr._clean_member(sr.TeamMemberBody(name=" Kevin ", email=" Kevin@X.co "),
                           creating=True)
    assert row == {"name": "Kevin", "email": "kevin@x.co"}


def _team(monkeypatch, people):
    async def fake_team(c, active_only=False):
        return [p for p in people if p.get("active", True) or not active_only]
    monkeypatch.setattr(sr, "support_team", fake_team)


@pytest.mark.anyio
async def test_a_ticket_goes_only_to_an_active_team_member(monkeypatch):
    _team(monkeypatch, [{"id": KEVIN, "name": "Kevin", "active": True},
                        {"id": AWAY, "name": "Away", "active": False}])
    patched = {}

    async def fake_ticket(c, tid):
        return {"id": tid, "status": "open"}

    async def fake_upsert(c, ticket, patch):
        patched.update(patch)
        return patch

    monkeypatch.setattr(sr, "_get_ticket", fake_ticket)
    monkeypatch.setattr(sr, "_upsert_triage", fake_upsert)

    class Owner:
        email = "owner@x.co"

    for bad in (AWAY, "33333333-3333-3333-3333-333333333333"):
        with pytest.raises(HTTPException) as e:
            await sr.triage_ticket(TICKET, sr.TriageBody(assigned_to=bad), owner=Owner())
        assert e.value.status_code == 422

    await sr.triage_ticket(TICKET, sr.TriageBody(assigned_to=KEVIN), owner=Owner())
    assert patched["assigned_to"] == KEVIN and patched["assigned_at"]

    patched.clear()
    await sr.triage_ticket(TICKET, sr.TriageBody(assigned_to=""), owner=Owner())
    assert patched["assigned_to"] is None and patched["assigned_at"] is None


@pytest.mark.parametrize("row,kind,label", [
    ({"type": "ministry", "comp_tier": "church_large"}, "church", "Large Church (comped)"),
    ({"type": "church", "subscription_status": "past_due"}, "church", "Payment problem"),
    ({"type": "barber", "subscription_status": "canceled"}, "practitioner", "Cancelled"),
    ({"type": "coach"}, "practitioner", "No plan yet"),
    (None, None, "Unknown"),
])
def test_business_facts(row, kind, label):
    f = sr.business_facts(row)
    assert f["business_kind"] == kind
    assert f["plan_label"] == label


def test_a_paying_church_shows_its_plan(monkeypatch):
    import feature_gates
    monkeypatch.setattr(feature_gates, "price_to_plan", lambda: {"price_e": "church_established"})
    f = sr.business_facts({"type": "ministry", "subscription_status": "trialing",
                           "subscription_plan": "price_e"})
    assert f["plan"] == "church_established"
    assert f["plan_label"] == "Established Church (trial)"
    assert f["business_type"] == "Church"


@pytest.mark.anyio
async def test_the_queue_names_plan_kind_and_who_has_it(monkeypatch):
    _team(monkeypatch, [{"id": KEVIN, "name": "Kevin", "active": True}])
    ticket = {"id": TICKET, "business_id": BIZ, "business_name": "old name",
              "category": "question", "subject": "How do I", "message": "where is it",
              "created_at": "2026-11-28T12:00:00Z", "status": "open"}

    async def fake_get(c, path, params):
        if path == "support_tickets":
            return [dict(ticket)]
        if path == "support_triage":
            return [{"ticket_id": TICKET, "severity": "normal", "fix_state": "new",
                     "assigned_to": KEVIN}]
        if path == "businesses":
            return [{"id": BIZ, "name": "Grace Street", "type": "ministry",
                     "comp_tier": "church_small"}]
        return []

    monkeypatch.setattr(sr, "_sb_get", fake_get)
    out = await sr._load_queue(None)
    item = out["lanes"]["triage"][0]
    assert item["business"] == "Grace Street"
    assert item["business_kind"] == "church"
    assert item["plan_label"] == "Small Church (comped)"
    assert item["assignee"] == "Kevin"
    assert out["team"] == [{"id": KEVIN, "name": "Kevin"}]


@pytest.mark.anyio
async def test_a_failed_business_read_keeps_the_queue(monkeypatch):
    _team(monkeypatch, [])

    async def fake_get(c, path, params):
        if path == "support_tickets":
            return [{"id": TICKET, "business_id": BIZ, "business_name": "Kept",
                     "created_at": "2026-11-28T12:00:00Z", "status": "open"}]
        if path == "support_triage":
            return [{"ticket_id": TICKET, "fix_state": "new"}]
        if path == "businesses":
            raise HTTPException(502, "boom")
        return []

    monkeypatch.setattr(sr, "_sb_get", fake_get)
    out = await sr._load_queue(None)
    item = out["lanes"]["triage"][0]
    assert item["business"] == "Kept"
    assert item["plan_label"] == "Unknown"
