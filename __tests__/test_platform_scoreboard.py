"""Mission Control → Money → Scoreboard. No network; every row made up.

Promises: gained and lost count customers once each, churches and
businesses apart, never the owner's own or a sample; a cancel's reason is
said in words (a failed card as such) and carries no name; first wins are
measured from signup, leave out empty placeholder Sundays, sign-in texts
and imported gifts; the automatic "we got this" never counts as a reply;
one section failing never takes the board.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import church_founding
import platform_money as pm
import platform_scoreboard as ps
import sb_clients
from auth_supabase import require_user
from lead_admin import PLATFORM_OWNER_EMAIL

NOW = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)

BIZ = {
    "c1": {"id": "c1", "type": "church", "owner_id": "o1", "created_at": "2026-11-02T15:00:00Z"},
    "c2": {"id": "c2", "type": "church", "owner_id": "o2", "created_at": "2026-10-20T15:00:00Z"},
    "c3": {"id": "c3", "type": "ministry", "owner_id": "o3", "created_at": "2026-09-15T15:00:00Z"},
    "b1": {"id": "b1", "type": "coach", "owner_id": "o4", "created_at": "2026-11-10T15:00:00Z"},
    "own": {"id": "own", "type": "church", "owner_id": "kevin", "created_at": "2026-11-05T15:00:00Z"},
    "smp": {"id": "smp", "type": "church", "owner_id": "o5", "is_sample": True, "created_at": "2026-11-05T15:00:00Z"},
}

EVENTS = [
    {"id": "e1", "type": "customer.subscription.created", "business_id": "c1", "received_at": "2026-11-03T00:00:00Z", "status": "active"},
    {"id": "e2", "type": "customer.subscription.created", "business_id": "c1", "received_at": "2026-11-04T00:00:00Z", "status": "active"},
    {"id": "e3", "type": "customer.subscription.created", "business_id": "b1", "received_at": "2026-11-11T00:00:00Z", "status": "active"},
    {"id": "e4", "type": "customer.subscription.created", "business_id": "c2", "received_at": "2026-11-12T00:00:00Z", "status": "incomplete"},
    {"id": "e5", "type": "customer.subscription.created", "business_id": "own", "received_at": "2026-11-06T00:00:00Z", "status": "active"},
    {"id": "e6", "type": "customer.subscription.deleted", "business_id": "c3", "received_at": "2026-11-20T00:00:00Z",
     "reason": "cancellation_requested", "feedback": "too_expensive", "comment": "  Our budget was cut this year.  "},
    {"id": "e7", "type": "customer.subscription.deleted", "business_id": "c2", "received_at": "2026-11-21T00:00:00Z",
     "reason": "payment_failed", "feedback": None, "comment": None},
    {"id": "e8", "type": "customer.subscription.deleted", "business_id": "smp", "received_at": "2026-11-21T00:00:00Z",
     "reason": "cancellation_requested", "feedback": "unused"},
]


class DB:
    def __init__(self):
        self.fail = set()
        self.paths = []

    def get_all(self, path, *, key="id", strict=False, redact=False):
        self.paths.append(path)
        table = path.split("?", 1)[0].strip("/")
        if table in self.fail:
            raise sb_clients.PartialRead("a page failed")
        if table == "stripe_webhook_events":
            assert "received_at=gte.2026-11-01T04:00:00Z" in path       # Kevin's month, Eastern midnight
            return EVENTS
        if table == "businesses":
            if "cancel_at_period_end" in path:
                return [dict(BIZ["c1"]), dict(BIZ["own"])]
            if "id=in." in path:
                ids = path.split("id=in.(", 1)[1].split(")", 1)[0].split(",")
                return [BIZ[i] for i in ids if i in BIZ]
            return [b for b in BIZ.values() if not b.get("is_sample")]
        if table == "worship_services":
            assert "is_template=is.false" in path and "items=neq.%5B%5D" in path
            return [{"id": 1, "business_id": "c1", "created_at": "2026-11-09T15:00:00Z"},
                    {"id": 2, "business_id": "c1", "created_at": "2026-11-05T15:00:00Z"},
                    {"id": 3, "business_id": "c2", "created_at": "2026-10-30T15:00:00Z"}]
        if table == "api_usage":
            assert "task_type=neq.sms_signin_code" in path
            return [{"id": 9, "business_id": "c3", "created_at": "2026-09-16T15:00:00Z"}]
        if table == "invoices":
            return [{"id": 1, "business_id": "c1", "paid_at": "2026-11-20T15:00:00Z", "invoice_number": "GIVE-pi_x"},
                    {"id": 2, "business_id": "c2", "paid_at": "2025-01-01T00:00:00Z", "invoice_number": "GIVE-subsplash-1"},
                    {"id": 3, "business_id": "c3", "paid_at": "2025-01-01T00:00:00Z", "invoice_number": "GIVE-manual-1"}]
        if table == "support_tickets":
            if "status=in." in path:
                return [{"id": "t1", "created_at": "2026-11-28T17:00:00Z"}, {"id": "t2", "created_at": "2026-11-29T17:00:00Z"}]
            return [{"id": "t1", "created_at": "2026-11-28T17:00:00Z", "replied_at": None},
                    {"id": "t2", "created_at": "2026-11-29T17:00:00Z", "replied_at": None},
                    {"id": "t3", "created_at": "2026-11-20T10:00:00Z", "replied_at": "2026-11-20T14:00:00Z"}]
        if table == "support_triage":
            return [{"ticket_id": "t1", "first_response_at": "2026-11-28T19:00:00Z"},
                    {"ticket_id": "t2", "first_response_at": None}]
        raise AssertionError(path)


@pytest.fixture
def db(monkeypatch):
    d = DB()
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", d.get_all)
    monkeypatch.setattr(church_founding, "_owner_is_platform", lambda owner: owner == "kevin")
    monkeypatch.setattr(pm, "_now", lambda: NOW)

    async def income(refresh=False):
        return {"mrr_cents": 27_800, "paying": 2, "founding": 1, "comped": 4, "by_plan": [], "unchecked": 0}
    monkeypatch.setattr(pm, "income", income)
    ps.forget()
    yield d
    ps.forget()


def _client(email=PLATFORM_OWNER_EMAIL):
    app = FastAPI()
    app.include_router(ps.router)
    if email is not None:
        app.dependency_overrides[require_user] = lambda: SimpleNamespace(id="u-1", email=email, role="authenticated")
    return TestClient(app)


def test_owner_only(db):
    assert _client(None).get("/platform/money/scoreboard").status_code in (401, 403)
    assert _client("tenant@example.com").get("/platform/money/scoreboard").status_code == 403


def test_gained_lost_leaving(db):
    c = _client().get("/platform/money/scoreboard").json()["churches"]
    assert c["ok"] is True
    assert c["gained"] == {"church": 1, "business": 1}       # c1 once; c2 never paid; own and sample left out
    assert c["lost"] == {"church": 2, "business": 0}         # c3 and c2; the sample left out
    assert c["leaving"] == {"church": 1, "business": 0}      # the owner's own left out


def test_reasons_in_words_without_names(db):
    c = _client().get("/platform/money/scoreboard").json()["churches"]
    by = {r["why"]: r for r in c["reasons"]}
    assert by["Too expensive"]["comment"] == "Our budget was cut this year." and by["Too expensive"]["chose"] is True
    assert by["The card failed and payment never came"]["chose"] is False
    assert all(set(r) == {"kind", "when", "why", "feedback", "chose", "comment"} for r in c["reasons"])
    assert {x["why"] for x in c["reason_counts"]} == set(by)


def test_first_wins(db):
    w = _client().get("/platform/money/scoreboard").json()["wins"]
    assert w["churches"] == 3                                # c1, c2, c3; not the owner's, not a business
    wins = {x["key"]: x for x in w["wins"]}
    assert wins["sunday"]["reached"] == 2
    # c1: signed up Nov 2, first real Sunday Nov 5 (3 days); c2: Oct 20 → Oct 30 (10 days)
    assert wins["sunday"]["median_days"] == 6.5
    assert wins["text"]["reached"] == 1 and wins["text"]["median_days"] == 1.0
    assert wins["gift"]["reached"] == 1 and wins["gift"]["median_days"] == 18.0   # imported gifts left out


def test_support(db):
    s = _client().get("/platform/money/scoreboard").json()["support"]
    assert s["open"] == 2 and s["oldest_open_days"] == 2.0
    assert s["tickets"] == 3 and s["answered"] == 2 and s["waiting"] == 1
    assert s["median_first_reply_hours"] == 3.0              # 2h and 4h


def test_revenue(db):
    r = _client().get("/platform/money/scoreboard").json()["revenue"]
    assert r["ok"] and r["mrr_cents"] == 27_800 and r["paying"] == 2 and r["own_paying"] == 0


def test_one_section_down_never_takes_the_board(db):
    db.fail.add("support_tickets")
    body = _client().get("/platform/money/scoreboard").json()
    assert body["support"] == {"ok": False}
    assert body["churches"]["ok"] and body["wins"]["ok"] and body["revenue"]["ok"]


def test_no_ids_leak(db):
    text = _client().get("/platform/money/scoreboard").text
    for leak in ('"c1"', '"own"', "kevin", '"e6"', "pi_x"):
        assert leak not in text


# ─── M-12 review ────────────────────────────────────────────────────────

def test_a_trial_that_turns_into_a_plan_is_gained(db, monkeypatch):
    extra = [{"id": "e9", "type": "customer.subscription.updated", "business_id": "b1", "received_at": "2026-11-25T00:00:00Z",
              "status": "active", "was": "trialing"},
             {"id": "e10", "type": "customer.subscription.updated", "business_id": "c2", "received_at": "2026-11-13T00:00:00Z",
              "status": "active", "was": "incomplete"}]
    monkeypatch.setattr(sys.modules[__name__], "EVENTS", EVENTS + extra)
    c = _client().get("/platform/money/scoreboard").json()["churches"]
    assert c["gained"] == {"church": 2, "business": 1}
    assert any("livemode=is.true" in p and "previous_attributes" in p for p in db.paths)


def test_an_owner_that_cant_be_read_is_counted_apart(db, monkeypatch):
    monkeypatch.setattr(church_founding, "_owner_is_platform", lambda owner: None if owner == "o3" else owner == "kevin")
    c = _client().get("/platform/money/scoreboard").json()["churches"]
    assert c["unchecked"] == 1 and c["lost"]["church"] == 1     # c3 no longer counted as lost, nor dropped silently


def test_one_owner_lookup_per_owner():
    calls = []
    ask = ps.memo(lambda o: calls.append(o) or False)
    ask("a"); ask("a"); ask("b")
    assert calls == ["a", "b"]
