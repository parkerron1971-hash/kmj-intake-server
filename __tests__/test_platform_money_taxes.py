"""Mission Control → Money → Taxes: the sales-tax check (Stripe Tax read
live, GETs only) and the quarterly estimated-tax reminders with a suggested
amount. No network; every number made up.

Promises: each tax date covers the right months (Jan 15 is last year's
September to December); the suggestion is the TAX share of profit, nothing
on a loss, rounded up to the dollar; a month not over yet is projected; a
Stripe read that fails leaves the amount unsaid, never $0; nothing here
writes to Stripe.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import date, datetime, timezone
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import platform_money as pm
import platform_money_taxes as pt
import platform_stripe_landed as psl
from auth_supabase import require_user
from lead_admin import PLATFORM_OWNER_EMAIL

NOW = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)
TODAY = date(2026, 11, 30)


@pytest.mark.parametrize("due, start, end, words", [
    (date(2027, 1, 15), date(2026, 9, 1), date(2027, 1, 1), "September to December"),
    (date(2027, 4, 15), date(2027, 1, 1), date(2027, 4, 1), "January to March"),
    (date(2027, 6, 15), date(2027, 4, 1), date(2027, 6, 1), "April to May"),
    (date(2027, 9, 15), date(2027, 6, 1), date(2027, 9, 1), "June to August"),
])
def test_each_date_covers_its_months(due, start, end, words):
    assert pt.quarter_for(due) == (start, end)
    assert pt.covers_words(start, end) == words


def test_upcoming_and_last():
    assert pt.upcoming_dates(TODAY) == [date(2027, 1, 15), date(2027, 4, 15), date(2027, 6, 15), date(2027, 9, 15)]
    assert pt.last_date(TODAY) == date(2026, 9, 15)
    assert pt.upcoming_dates(date(2027, 1, 15))[0] == date(2027, 1, 15)   # due today is still upcoming


def test_months_between_counts_parts():
    assert pt.months_between(date(2026, 9, 1), date(2027, 1, 1)) == pytest.approx(4.0)
    assert pt.months_between(date(2026, 11, 16), date(2026, 12, 1)) == pytest.approx(0.5)


def test_suggest_is_the_tax_share_of_profit():
    assert pt.suggest(100_000, 40_000, 30) == (60_000, 18_000)
    assert pt.suggest(100_001, 40_000, 30) == (60_001, 18_100)      # up to the dollar
    assert pt.suggest(30_000, 40_000, 30) == (-10_000, 0)           # a loss owes nothing here


def test_quarter_in_progress_adds_the_rest_projected():
    q = pt.quarter_out(date(2027, 1, 15), TODAY, "ok", 90_000, landed_month=30_000, bills_month=20_000, tax_pct=30)
    # Sep 1 → Nov 30 read (90,000), one month and a day left at 30,000 a month.
    ahead = pt.months_between(TODAY, date(2027, 1, 1))
    assert q["landed_cents"] == 90_000 + round(30_000 * ahead)
    assert q["bills_cents"] == round(20_000 * 4)
    assert q["projected"] is True and q["closed"] is False
    assert q["suggested_cents"] == pt.suggest(q["landed_cents"], q["bills_cents"], 30)[1]


def test_quarter_not_begun_is_all_projected():
    q = pt.quarter_out(date(2027, 6, 15), TODAY, "projected", None, 30_000, 20_000, 30)
    assert q["read"] == "projected" and q["landed_cents"] == 60_000 and q["bills_cents"] == 40_000 and q["suggested_cents"] == 6_000


def test_unread_stripe_leaves_the_amount_unsaid():
    q = pt.quarter_out(date(2027, 1, 15), TODAY, "failed", None, 30_000, 20_000, 30)
    assert q["landed_cents"] is None and q["suggested_cents"] is None


# ─── The route ──────────────────────────────────────────────────────────

class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def fake_stripe(monkeypatch, fail=False):
    calls = []

    class Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None, auth=None):
            calls.append(url)
            if fail:
                return FakeResp(500, {})
            path = url.replace(psl.STRIPE_API, "")
            if path == "/tax/settings":
                return FakeResp(200, {"status": "active", "head_office": {"address": {"country": "US", "state": "MI"}}})
            if path == "/tax/registrations":
                return FakeResp(200, {"data": []})
            if path == "/subscriptions":
                return FakeResp(200, {"data": [{"id": "sub_0", "automatic_tax": {"enabled": False}},
                                               {"id": "sub_1", "automatic_tax": {"enabled": False}}], "has_more": False})
            if path == "/payouts":
                return FakeResp(200, {"data": [{"id": "po_0", "amount": 50_000, "status": "paid", "currency": "usd"}],
                                      "has_more": False})
            raise AssertionError(path)

        def request(self, *a, **kw):
            raise AssertionError("no writes")

        post = request

    monkeypatch.setattr(psl.httpx, "Client", Client)
    monkeypatch.setattr(pt.httpx, "Client", Client)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_made_up")
    return calls


@pytest.fixture
def route(monkeypatch):
    async def summary(refresh=False):
        return {"income": {"paying": 2, "mrr_cents": 30_000, "founding": 1},
                "totals": {"on_pace_cents": 50_000}, "split": {"tax_pct": 30}}

    async def income(refresh=False):
        return {}

    monkeypatch.setattr(pm, "summary", summary)
    monkeypatch.setattr(pm, "income", income)
    monkeypatch.setattr(pm, "_now", lambda: NOW)
    pt.forget()
    yield
    pt.forget()


def _client(email=PLATFORM_OWNER_EMAIL):
    app = FastAPI()
    app.include_router(pt.router)
    if email is not None:
        app.dependency_overrides[require_user] = lambda: SimpleNamespace(id="u-1", email=email, role="authenticated")
    return TestClient(app)


def test_owner_only(route):
    assert _client(None).get("/platform/money/taxes").status_code in (401, 403)
    assert _client("tenant@example.com").get("/platform/money/taxes").status_code == 403


def test_route_reads_stripe_tax_and_four_dates(route, monkeypatch):
    calls = fake_stripe(monkeypatch)
    body = _client().get("/platform/money/taxes").json()
    st = body["stripe_tax"]
    assert st["read"] == "ok" and st["status"] == "active" and st["head_office_state"] == "MI"
    assert st["registrations"] == [] and (st["subs_total"], st["subs_auto_tax"]) == (2, 0)
    assert [q["due"] for q in body["upcoming"]] == ["2027-01-15", "2027-04-15", "2027-06-15", "2027-09-15"]
    assert body["last"]["due"] == "2026-09-15" and body["last"]["closed"] is True
    # Losing money today (bills over what lands): nothing suggested.
    assert all(q["suggested_cents"] == 0 for q in body["upcoming"])
    assert body["sales_tax"]["answer"] and "sub_" not in str(body) and "po_" not in str(body)
    assert all("/v1/" in c for c in calls)


def test_route_stripe_down(route, monkeypatch):
    fake_stripe(monkeypatch, fail=True)
    body = _client().get("/platform/money/taxes").json()
    assert body["stripe_tax"]["read"] == "failed"
    assert body["upcoming"][0]["suggested_cents"] is None          # the started quarter can't be said
    assert body["upcoming"][1]["read"] == "projected" and body["upcoming"][1]["suggested_cents"] == 0


# ─── M-12 review: the answer follows the read ───────────────────────────

def test_answer_clear_only_when_stripe_says_so():
    out = pt.sales_tax_answer("ok", {"status": "active", "registrations": [], "subs_total": 2, "subs_auto_tax": 0})
    assert out["verdict"] == "clear" and "no sales tax is charged" in out["answer"][0]


@pytest.mark.parametrize("read", ["failed", "unset"])
def test_answer_unread_says_couldnt_check(read):
    out = pt.sales_tax_answer(read, None)
    assert out["verdict"] == "unknown" and out["answer"][0].startswith("Couldn't check Stripe")
    assert not any("no sales tax is charged" in line for line in out["answer"])


def test_answer_names_a_registration():
    out = pt.sales_tax_answer("ok", {"registrations": [{"country": "US", "state": "TX", "status": "active"},
                                                       {"country": "US", "state": "NY", "status": "active"}],
                                     "subs_total": 9, "subs_auto_tax": 9})
    assert out["verdict"] == "registered" and "registered in TX and NY" in out["answer"][0]


def test_answer_automatic_tax_without_a_registration():
    out = pt.sales_tax_answer("ok", {"registrations": [], "subs_total": 4, "subs_auto_tax": 1})
    assert out["verdict"] == "collecting" and "1 of 4" in out["answer"][0]


def test_route_stripe_down_never_says_all_clear(route, monkeypatch):
    fake_stripe(monkeypatch, fail=True)
    sales = _client().get("/platform/money/taxes").json()["sales_tax"]
    assert sales["verdict"] == "unknown" and sales["answer"][0].startswith("Couldn't check Stripe")


def test_unread_income_leaves_projections_unsaid():
    q = pt.quarter_out(date(2027, 6, 15), TODAY, "projected", None, 0, 20_000, 30, income_read=False)
    assert q["landed_cents"] is None and q["suggested_cents"] is None
    closed = pt.quarter_out(date(2026, 9, 15), TODAY, "ok", 50_000, 0, 10_000, 30, income_read=False)
    assert closed["suggested_cents"] is not None              # a past period is all read: it still answers
