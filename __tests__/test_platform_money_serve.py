"""Mission Control → Money → Cost to serve, and yearly bills on the calendar.

No network: the database is faked at sb_clients. Every number and name is
made up. The promises: paying customers, the owner's own church and his
tests are never mixed; texts and AI are told apart; a paying line shows
what reaches the bank of its plan and what it keeps; a short read of the
ledger is said so, never shown as the cost. And on the bills: a yearly bill
counts a twelfth a month, shows its whole amount on its renewal day, and a
monthly bill still saves before the yearly migration is applied; the four
estimated-tax dates sit on the calendar.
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

import church_founding
import platform_money as pm
import platform_money_serve as ps
import pricing_config
import sb_clients
from auth_supabase import require_user
from lead_admin import PLATFORM_OWNER_EMAIL

NOW = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)

BIZ = {
    "c1": {"id": "c1", "name": "Grace Chapel", "type": "church", "owner_id": "o1",
           "subscription_status": "active", "subscription_plan": "price_grow_f"},
    "c2": {"id": "c2", "name": "Hope House", "type": "church", "owner_id": "o2",
           "subscription_status": "active", "subscription_plan": "price_small"},
    "lc": {"id": "lc", "name": "Owner Church", "type": "church", "owner_id": "kevin",
           "subscription_status": None, "subscription_plan": None, "comp_tier": "church_large"},
    "t1": {"id": "t1", "name": "Owner Test Studio", "type": "coach", "owner_id": "kevin",
           "subscription_status": "active", "subscription_plan": "price_small"},
    "f1": {"id": "f1", "name": "Free Ministry", "type": "church", "owner_id": "o3",
           "comp_tier": "professional"},
    "s1": {"id": "s1", "name": "Sample", "type": "church", "owner_id": "o4", "is_sample": True,
           "subscription_status": "active", "subscription_plan": "price_grow_f"},
}

USAGE = [
    {"id": 1, "business_id": "c1", "endpoint": "/chief", "cost_cents": 500.4, "input_tokens": 900},
    {"id": 2, "business_id": "c1", "endpoint": "sms", "cost_cents": 38.2, "input_tokens": 30},
    {"id": 3, "business_id": "c2", "endpoint": "/chief", "cost_cents": 40, "input_tokens": 10},
    {"id": 4, "business_id": "lc", "endpoint": "/chief", "cost_cents": 6000, "input_tokens": 10},
    {"id": 5, "business_id": "lc", "endpoint": "sms", "cost_cents": 1300, "input_tokens": 1000},
    {"id": 6, "business_id": "t1", "endpoint": "/chief", "cost_cents": 900, "input_tokens": 10},
    {"id": 7, "business_id": "f1", "endpoint": "/chief", "cost_cents": 250, "input_tokens": 10},
    {"id": 8, "business_id": None, "endpoint": "/keepwarm", "cost_cents": 200, "input_tokens": 0},
    {"id": 9, "business_id": "gone", "endpoint": "/chief", "cost_cents": 70, "input_tokens": 0},
    {"id": 10, "business_id": "s1", "endpoint": "/chief", "cost_cents": 5, "input_tokens": 0},
]


@pytest.fixture
def env(monkeypatch):
    import os
    for name in list(os.environ):
        if name.startswith("STRIPE_PRICE_ID") or name in ("STRIPE_PRICE_IDS_KEPT", "FOUNDING_CHURCH_SPOTS"):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("STRIPE_PRICE_ID_CHURCH_GROWING_FOUNDING", "price_grow_f")
    monkeypatch.setenv("STRIPE_PRICE_ID_CHURCH_SMALL", "price_small")
    state = {"usage": list(USAGE), "fail": False, "paths": []}

    def get_all(path, *, key="id", strict=False, redact=False):
        state["paths"].append(path)
        if path.startswith("/api_usage"):
            if state["fail"]:
                raise sb_clients.PartialRead("a page failed")
            return state["usage"]
        if path.startswith("/businesses"):
            ids = path.split("id=in.(", 1)[1].split(")", 1)[0].split(",")
            return [BIZ[i] for i in ids if i in BIZ]
        raise AssertionError(path)

    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", get_all)
    monkeypatch.setattr(church_founding, "_owner_is_platform", lambda owner: owner == "kevin")
    monkeypatch.setattr(pm, "_now", lambda: NOW)
    ps.forget()
    yield state
    ps.forget()


def _client(email=PLATFORM_OWNER_EMAIL):
    app = FastAPI()
    app.include_router(ps.router)
    if email is not None:
        app.dependency_overrides[require_user] = lambda: SimpleNamespace(id="u-1", email=email, role="authenticated")
    return TestClient(app)


def _groups(body):
    return {g["key"]: g for g in body["groups"]}


def test_owner_only(env):
    assert _client(None).get("/platform/money/serve").status_code in (401, 403)
    assert _client("tenant@example.com").get("/platform/money/serve").status_code == 403


def test_groups_keep_paying_own_church_tests_and_free_apart(env):
    body = _client().get("/platform/money/serve").json()
    assert body["ok"] is True
    g = _groups(body)
    assert [line["name"] for line in g["paying"]["lines"]] == ["Grace Chapel", "Hope House"]
    assert [line["name"] for line in g["own_church"]["lines"]] == ["Owner Church"]
    assert [line["name"] for line in g["own_tests"]["lines"]] == ["Owner Test Studio"]   # pays, but it's his
    free = [line["name"] for line in g["free"]["lines"]]
    assert free == ["Free Ministry", "Businesses no longer here (1)", "Sample"]
    assert g["platform"]["totals"]["cost_cents"] == 200


def test_a_line_splits_ai_and_texts_and_shows_what_it_keeps(env):
    g = _groups(_client().get("/platform/money/serve").json())
    grace = g["paying"]["lines"][0]
    assert (grace["ai_cents"], grace["texts_cents"], grace["segments"], grace["cost_cents"]) == (500, 38, 30, 538)
    price = pricing_config.church_founding_price_cents()["church_growing"]
    landed = price - round(price * 3.6 / 100) - 30
    assert grace["pays_cents"] == landed
    assert grace["keeps_cents"] == landed - 538
    assert grace["keeps_pct"] == round(100 * (landed - 538) / landed)
    lc = g["own_church"]["lines"][0]
    assert lc["pays_cents"] is None and lc["keeps_cents"] is None and lc["status"] == "comped"


def test_totals_and_the_owners_share(env):
    body = _client().get("/platform/money/serve").json()
    assert body["totals"]["cost_cents"] == sum(_groups(body)[k]["totals"]["cost_cents"] for k in _groups(body))
    own = 6000 + 1300 + 900
    assert body["own_share_pct"] == round(100 * own / body["totals"]["cost_cents"])
    plans = {p["plan"]: p for p in body["by_plan"]}
    assert plans["church_growing"]["count"] == 1 and plans["church_small"]["avg_cost_cents"] == 40


def test_a_short_read_is_said_never_zero(env):
    env["fail"] = True
    body = _client().get("/platform/money/serve").json()
    assert body["ok"] is False and "groups" not in body


def test_leaks_no_ids_or_owners(env):
    text = _client().get("/platform/money/serve").text
    for leak in ('"c1"', '"lc"', "kevin", '"o1"', "price_grow_f"):
        assert leak not in text


# ─── Yearly bills and the tax dates ─────────────────────────────────────

def test_next_yearly_holds_to_the_month_and_rolls_over():
    assert pm.next_yearly(2, 30, date(2026, 11, 30)) == date(2027, 2, 28)
    assert pm.next_yearly(12, 5, date(2026, 11, 30)) == date(2026, 12, 5)
    assert pm.next_yearly(11, 1, date(2026, 11, 30)) == date(2027, 11, 1)
    assert pm.next_yearly(None, 5, date(2026, 11, 30)) is None
    assert pm.next_yearly(3, None, date(2026, 11, 30)) == date(2027, 3, 1)


def test_tax_dates_in_a_window():
    out = pm.tax_dates(date(2026, 11, 30), date(2027, 11, 30))
    assert [t["date"] for t in out] == ["2027-01-15", "2027-04-15", "2027-06-15", "2027-09-15"]
    assert all(t["amount_cents"] is None and t["source"] == "tax" for t in out)
    assert pm.tax_dates(date(2026, 11, 30), date(2027, 1, 4)) == []


def test_a_yearly_bill_counts_a_twelfth_and_shows_whole_on_its_day():
    bills = [{"key": "apple", "vendor": "Apple", "what": "Dev", "kind": "flat", "amount_cents": 9900,
              "billing_day": 12, "every": "year", "due_month": 12, "active": True},
             {"key": "domains", "vendor": "Domains", "what": None, "kind": "flat", "amount_cents": 2400,
              "billing_day": None, "every": "year", "due_month": None, "active": True},
             {"key": "vercel", "vendor": "Vercel", "what": None, "kind": "flat", "amount_cents": 2000,
              "billing_day": 7, "active": True}]
    out = pm.assemble([pm._bill_out(b) for b in bills], dict(pm.DEFAULT_CONFIG), {}, None, NOW)
    costs = {c["key"]: c for c in out["costs"]}
    assert costs["apple"]["on_pace_cents"] == 825 and costs["apple"]["amount_cents"] == 9900
    assert costs["vercel"]["on_pace_cents"] == 2000
    assert out["totals"]["on_pace_cents"] == 825 + 200 + 2000
    due = {d["key"]: d for d in out["due_next"]}
    assert due["apple"]["date"] == "2026-12-12" and due["apple"]["amount_cents"] == 9900
    assert "domains" not in due                                   # no month yet: not on a day
    ahead = [d["key"] for d in out["year_ahead"]]
    assert ahead[0] == "apple" and ahead[-1] == "domains"
    assert sum(1 for k in ahead if k.startswith("tax-")) == 4


class _Rows:
    def __init__(self, has_columns):
        self.has_columns = has_columns
        self.bills = [dict(b, active=True) for b in pm.DEFAULT_BILLS]
        self.err = None

    def get(self, path, *, redact=False):
        self.err = None
        if path.startswith("/platform_money_config"):
            return [dict(pm.DEFAULT_CONFIG)]
        return list(self.bills)

    def post(self, path, body, prefer="return=representation", *, redact=False):
        if ("every" in body or "due_month" in body) and not self.has_columns:
            self.err = {"status": 400, "code": "PGRST204", "message": ""}
            return None
        self.err = None
        self.bills.append(dict(body))
        return [dict(body)]

    def patch(self, path, body):
        if ("every" in body or "due_month" in body) and not self.has_columns:
            self.err = {"status": 400, "code": "PGRST204", "message": ""}
            return None
        key = path.split("key=eq.", 1)[1]
        hit = [b for b in self.bills if b["key"] == key]
        for b in hit:
            b.update(body)
        return [dict(b) for b in hit]

    def last_error(self):
        return self.err


def _bills_client(monkeypatch, has_columns):
    rows = _Rows(has_columns)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", rows.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", rows.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", rows.patch)
    monkeypatch.setattr(sb_clients, "last_error", rows.last_error)
    app = FastAPI()
    app.include_router(pm.router)
    app.dependency_overrides[require_user] = lambda: SimpleNamespace(id="u", email=PLATFORM_OWNER_EMAIL, role="authenticated")
    return TestClient(app), rows


def test_monthly_bill_saves_before_the_yearly_migration(monkeypatch):
    client, rows = _bills_client(monkeypatch, has_columns=False)
    r = client.post("/platform/money/bills", json={"vendor": "Plaid", "amount_cents": 500, "billing_day": 3})
    assert r.status_code == 200 and "every" not in rows.bills[-1]
    r = client.post("/platform/money/bills", json={"vendor": "Apple", "amount_cents": 9900, "every": "year", "due_month": 6})
    assert r.status_code == 503 and "APPLY-2026-11-30-platform-money-yearly.sql" in r.json()["detail"]


def test_yearly_bill_saves_after_it(monkeypatch):
    client, rows = _bills_client(monkeypatch, has_columns=True)
    r = client.post("/platform/money/bills", json={"vendor": "Apple", "amount_cents": 9900, "every": "year", "due_month": 6})
    assert r.status_code == 200 and r.json()["bill"]["every"] == "year" and r.json()["bill"]["due_month"] == 6
    assert client.post("/platform/money/bills", json={"vendor": "X", "kind": "usage", "every": "year"}).status_code == 422
    assert client.post("/platform/money/bills", json={"vendor": "Y", "due_month": 3}).status_code == 422
    r = client.patch("/platform/money/bills/apple", json={"every": "month"})
    assert r.status_code == 200 and r.json()["bill"]["due_month"] is None


# ─── M-12 review ────────────────────────────────────────────────────────

def test_an_owner_that_cant_be_read_is_unchecked_never_free(env, monkeypatch):
    monkeypatch.setattr(church_founding, "_owner_is_platform",
                        lambda owner: None if owner == "kevin" else False)
    g = _groups(_client().get("/platform/money/serve").json())
    assert sorted(line["name"] for line in g["unchecked"]["lines"]) == ["Owner Church", "Owner Test Studio"]
    assert "Owner Church" not in [line["name"] for line in g["free"]["lines"]]


def test_one_owner_lookup_per_owner():
    calls = []
    ask = ps.memo(lambda owner: calls.append(owner) or owner == "kevin")
    assert [ask("kevin"), ask("kevin"), ask("o1"), ask("o1")] == [True, True, False, False]
    assert calls == ["kevin", "o1"]


def test_yearly_migration_reloads_the_schema_and_is_in_the_ledger():
    root = pathlib.Path(__file__).resolve().parent.parent
    sql = (root / "supabase" / "APPLY-2026-11-30-platform-money-yearly.sql").read_text(encoding="utf-8")
    assert "NOTIFY pgrst, 'reload schema';" in sql
    assert sql.index("NOTIFY pgrst, 'reload schema';") > sql.index("COMMIT;")
    assert "APPLY-2026-11-30-platform-money-yearly.sql" in (root / "docs" / "MIGRATIONS.md").read_text(encoding="utf-8")
