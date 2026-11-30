"""Mission Control → Money → The split: five accounts, the move checklist on
the 10th and the 25th from what Stripe really paid out, and how many more
churches until Kevin's $6,000-a-month pay goal.

No network: Stripe is faked at the HTTP client, the database at sb_clients.
Every number below is made up. The promises under test are the ones Kevin
moves money by: the five shares always make 100% and the moves add up to
what landed, to the cent; BILLS is never left short; a Stripe read that
fails says so and never reads as $0 landed; the move windows run 25th → 10th
→ 25th on Kevin's calendar; the owner's own church paying its plan counts
for the split but stays off This month's income.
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
import platform_money_accounts as pa
import platform_stripe_landed as psl
import pricing_config
import sb_clients
from auth_supabase import require_user
from lead_admin import PLATFORM_OWNER_EMAIL

NOW = datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc)   # Dec 1, noon Eastern


# ─── Pure: shares ───────────────────────────────────────────────────────

def test_every_stage_makes_100_percent():
    for stage in pa.STAGES:
        assert sum(stage["pct"].values()) == 100
        assert set(stage["pct"]) == set(pa.ACCOUNT_KEYS)


def test_stage_follows_the_church_count():
    assert [pa.stage_index(n) for n in (0, 2, 3, 17, 18, 37, 38, 120)] == [0, 0, 1, 1, 2, 2, 3, 3]
    out = pa.stages_out()
    assert out[0]["to"] == 2 and out[1]["from"] == 3 and out[-1]["to"] is None


def test_shares_keep_the_stage_when_bills_are_covered():
    pct, raised = pa.shares(pa.STAGES[1]["pct"], landed_month=200_000, bills_month=60_000)
    assert pct == pa.STAGES[1]["pct"] and raised is False


def test_bills_takes_what_it_needs_and_the_rest_keeps_its_proportions():
    # 35% of $1,500 is $525, short of $700 of bills: BILLS needs 46.7% → 50%.
    pct, raised = pa.shares(pa.STAGES[1]["pct"], landed_month=150_000, bills_month=70_000)
    assert raised is True
    assert pct["bills"] == 50
    assert sum(pct.values()) == 100
    assert pct["tax"] >= pct["reserve"] > pct["growth"]          # 20 : 10 : 5 kept
    assert pct["bills"] * 150_000 / 100 >= 70_000


def test_nothing_landed_is_all_bills():
    pct, _ = pa.shares(pa.STAGES[2]["pct"], landed_month=0, bills_month=50_000)
    assert pct == {"bills": 100, "tax": 0, "pay": 0, "reserve": 0, "growth": 0}


def test_bills_can_take_everything_but_never_more():
    pct, raised = pa.shares(pa.STAGES[1]["pct"], landed_month=30_000, bills_month=90_000)
    assert pct["bills"] == 100 and sum(pct.values()) == 100 and raised


def test_moves_add_up_to_what_landed_to_the_cent():
    for amount in (0, 1, 99, 12_345, 1_000_003):
        moves = pa.split_cents(amount, {"bills": 35, "tax": 20, "pay": 30, "reserve": 10, "growth": 5})
        assert sum(moves.values()) == amount
        assert all(v >= 0 for v in moves.values())


# ─── Pure: move days ────────────────────────────────────────────────────

@pytest.mark.parametrize("today, move, prev", [
    (date(2026, 12, 1), date(2026, 12, 10), date(2026, 11, 25)),
    (date(2026, 12, 10), date(2026, 12, 10), date(2026, 11, 25)),   # the move is today
    (date(2026, 12, 11), date(2026, 12, 25), date(2026, 12, 10)),
    (date(2026, 12, 26), date(2027, 1, 10), date(2026, 12, 25)),    # over the year
    (date(2027, 1, 3), date(2027, 1, 10), date(2026, 12, 25)),
])
def test_move_windows(today, move, prev):
    assert pa.next_move(today) == move
    assert pa.previous_move(move) == prev


# ─── Pure: the pay goal ─────────────────────────────────────────────────

BASE = {"churches": 2, "mrr_cents": 27_800, "costs_cents": 60_000, "founding_open": 9,
        "founding_avg": 22_400, "regular_avg": 28_350}


def test_today_pays_nothing_and_the_goal_is_some_churches_away():
    goal = pa.goal_for(BASE)
    assert goal["pay_now_cents"] == 0
    assert goal["churches_needed"] is not None and goal["churches_needed"] > 2
    assert goal["more"] == goal["churches_needed"] - 2
    assert goal["reached"] is False
    # The first count that reaches it, and not the one before.
    n = goal["churches_needed"]
    assert pa.project(n, BASE)["pay_cents"] >= pa.PAY_GOAL_CENTS
    assert pa.project(n - 1, BASE)["pay_cents"] < pa.PAY_GOAL_CENTS
    assert [p["churches"] for p in goal["path"]] == sorted({10, 25, 50, n})


def test_projection_counts_founding_places_first_then_regular():
    one = pa.project(3, BASE)
    assert one["revenue_cents"] == 27_800 + 22_400
    past = pa.project(2 + 9 + 1, BASE)
    assert past["revenue_cents"] == 27_800 + 9 * 22_400 + 28_350


def test_landed_takes_the_card_fee_billing_and_30_cents():
    assert pa.landed_of(100_000, 4) == 100_000 - 3_600 - 120


def test_goal_already_reached():
    rich = dict(BASE, churches=80, mrr_cents=2_400_000, costs_cents=200_000)
    goal = pa.goal_for(rich)
    assert goal["reached"] is True and goal["more"] == 0


def test_mix_price_is_the_m10_average():
    assert pa.mix_price(pricing_config.church_founding_price_cents()) == 22_400
    assert pa.mix_price(pricing_config.church_price_cents()) == 28_350


# ─── Stripe: what landed ────────────────────────────────────────────────

class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def fake_stripe(monkeypatch, pages, fail=False):
    """pages: path → list of pages (each a list of rows)."""
    calls = []

    class Client:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None, auth=None):
            calls.append((url, dict(params or {})))
            if fail:
                return FakeResp(500, {})
            path = url.replace(psl.STRIPE_API, "")
            book = pages[path]
            i = 0
            if params.get("starting_after"):
                i = int(params["starting_after"].split("_")[-1]) + 1
            return FakeResp(200, {"data": book[i], "has_more": i + 1 < len(book)})

    monkeypatch.setattr(psl.httpx, "Client", Client)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_made_up")
    return calls


PAYOUTS = {"/payouts": [
    [{"id": "po_0", "amount": 25_000, "status": "paid", "currency": "usd"},
     {"id": "po_0", "amount": 7_000, "status": "in_transit", "currency": "usd"}],
    [{"id": "po_1", "amount": 1_500, "status": "paid", "currency": "usd"},
     {"id": "po_1", "amount": 9_999, "status": "failed", "currency": "usd"},
     {"id": "po_1", "amount": 5_000, "status": "paid", "currency": "eur"}],
]}
BALANCE = {"/balance_transactions": [[
    {"id": "tx_0", "type": "charge", "amount": 19_900, "fee": 607, "currency": "usd"},
    {"id": "tx_0", "type": "payment", "amount": 7_900, "fee": 259, "currency": "usd"},
    {"id": "tx_0", "type": "stripe_fee", "amount": -194, "fee": 0, "currency": "usd"},
    {"id": "tx_0", "type": "refund", "amount": -1_000, "fee": 0, "currency": "usd"},
    {"id": "tx_0", "type": "payout", "amount": -25_000, "fee": 0, "currency": "usd"},
]]}


def test_payouts_landed_and_on_the_way_over_every_page(monkeypatch):
    calls = fake_stripe(monkeypatch, PAYOUTS)
    out = psl.payouts_between(datetime(2026, 11, 25, 5, tzinfo=timezone.utc),
                              datetime(2026, 12, 10, 5, tzinfo=timezone.utc))
    assert out == {"landed_cents": 26_500, "on_the_way_cents": 7_000, "payouts": 2}
    assert len(calls) == 2 and calls[1][1]["starting_after"] == "po_0"
    assert calls[0][1]["arrival_date[gte]"] == str(int(datetime(2026, 11, 25, 5, tzinfo=timezone.utc).timestamp()))


def test_kept_counts_card_fees_billing_and_refunds(monkeypatch):
    fake_stripe(monkeypatch, BALANCE)
    out = psl.kept_between(datetime(2026, 11, 25, tzinfo=timezone.utc), datetime(2026, 12, 10, tzinfo=timezone.utc))
    assert out == {"billed_cents": 27_800, "refunded_cents": 1_000, "card_fee_cents": 866, "billing_fee_cents": 194}


def test_no_key_is_nothing_to_read(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    assert psl.payouts_between(NOW, NOW) is None and psl.kept_between(NOW, NOW) is None


def test_a_stripe_error_raises_never_zero(monkeypatch):
    fake_stripe(monkeypatch, {}, fail=True)
    with pytest.raises(psl.ReadFailed):
        psl.payouts_between(NOW, NOW)


# ─── Income: the owner's own church ─────────────────────────────────────

def test_owners_own_church_counts_apart_and_stays_off_income(monkeypatch):
    monkeypatch.setenv("STRIPE_PRICE_ID_CHURCH_GROWING", "price_grow")
    monkeypatch.setenv("STRIPE_PRICE_ID_SOLO", "price_solo")
    rows = [
        {"id": "b1", "owner_id": "someone", "subscription_status": "active", "subscription_plan": "price_grow"},
        {"id": "b2", "owner_id": "kevin", "subscription_status": "active", "subscription_plan": "price_grow"},
        {"id": "b3", "owner_id": "kevin", "subscription_status": "active", "subscription_plan": "price_solo"},
        {"id": "b4", "owner_id": "kevin", "subscription_status": "past_due", "subscription_plan": "price_grow"},
    ]
    out = pm.income_from_rows(rows, lambda owner: owner == "kevin")
    grow = pricing_config.church_price_cents()["church_growing"]
    assert out["paying"] == 1 and out["mrr_cents"] == grow
    assert out["own_paying"] == 1 and out["own_cents"] == grow   # a test business on a practitioner plan isn't


# ─── The route ──────────────────────────────────────────────────────────

def _summary(paying=2, mrr=27_800, bills=60_000, founding=1, live_error=False, coaches=0):
    by_plan = [{"plan": "church_growing", "count": paying, "cents": mrr}]
    if coaches:
        by_plan.append({"plan": "solo", "count": coaches, "cents": 4900 * coaches})
    return {"income": {"paying": paying + coaches, "mrr_cents": mrr, "founding": founding, "live_error": live_error,
                       "by_plan": by_plan},
            "totals": {"on_pace_cents": bills}}


@pytest.fixture
def route(monkeypatch):
    state = {"summary": _summary(), "income": {"own_paying": 0, "own_cents": 0}}

    async def summary(refresh=False):
        return state["summary"]

    async def income(refresh=False):
        return state["income"]

    monkeypatch.setattr(pm, "summary", summary)
    monkeypatch.setattr(pm, "income", income)
    monkeypatch.setattr(pm, "_now", lambda: NOW)
    monkeypatch.setattr(church_founding, "spots", lambda: 10)
    pa.forget()
    yield state
    pa.forget()


def _client(email=PLATFORM_OWNER_EMAIL):
    app = FastAPI()
    app.include_router(pa.router)
    if email is not None:
        app.dependency_overrides[require_user] = lambda: SimpleNamespace(id="u-1", email=email, role="authenticated")
    return TestClient(app)


def test_route_is_owner_only(route):
    assert _client(None).get("/platform/money/accounts").status_code in (401, 403)
    assert _client("tenant@example.com").get("/platform/money/accounts").status_code == 403


def test_route_today_two_churches_all_to_bills(route, monkeypatch):
    fake_stripe(monkeypatch, {**PAYOUTS, **BALANCE})
    body = _client().get("/platform/money/accounts").json()
    assert body["churches"] == 2 and body["stage"]["index"] == 0
    assert {a["key"]: a["pct"] for a in body["accounts"]}["bills"] == 100
    nxt = body["next_move"]
    assert (nxt["from"], nxt["date"], nxt["closed"]) == ("2026-11-25", "2026-12-10", False)
    assert nxt["read"] == "ok" and nxt["landed_cents"] == 26_500
    assert {m["key"]: m["cents"] for m in nxt["moves"]}["bills"] == 26_500
    assert body["last_move"]["date"] == "2026-11-25" and body["last_move"]["closed"] is True
    assert body["month"]["bills_short_cents"] > 0            # $268 can't cover $600
    assert body["goal"]["pay_now_cents"] == 0 and body["goal"]["more"] > 0


def test_route_own_church_paying_starts_the_plan(route, monkeypatch):
    fake_stripe(monkeypatch, {**PAYOUTS, **BALANCE})
    route["summary"] = _summary(paying=2, mrr=27_800 + 40_000, bills=40_000)
    route["income"] = {"own_paying": 1, "own_cents": 19_900}
    body = _client().get("/platform/money/accounts").json()
    assert body["churches"] == 3 and body["own_paying"] == 1 and body["stage"]["index"] == 1
    pct = {a["key"]: a["pct"] for a in body["accounts"]}
    assert sum(pct.values()) == 100
    moves = {m["key"]: m["cents"] for m in body["next_move"]["moves"]}
    assert sum(moves.values()) == 26_500


def test_route_stripe_down_says_so_never_zero(route, monkeypatch):
    fake_stripe(monkeypatch, {}, fail=True)
    body = _client().get("/platform/money/accounts").json()
    assert body["next_move"]["read"] == "failed"
    assert body["next_move"]["landed_cents"] is None and body["next_move"]["moves"] == []
    assert body["goal"]["churches_needed"]                    # the rest of the page still answers


def test_route_without_a_stripe_key(route, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    body = _client().get("/platform/money/accounts").json()
    assert body["next_move"]["read"] == "unset" and body["next_move"]["landed_cents"] is None


def test_route_leaks_no_ids(route, monkeypatch):
    fake_stripe(monkeypatch, {**PAYOUTS, **BALANCE})
    text = _client().get("/platform/money/accounts").text
    assert "po_" not in text and "tx_" not in text and "sk_test" not in text


# ─── M-12 review ────────────────────────────────────────────────────────

def test_unread_income_shows_no_goal_or_stage(route, monkeypatch):
    fake_stripe(monkeypatch, {**PAYOUTS, **BALANCE})
    route["summary"] = _summary(live_error=True)
    body = _client().get("/platform/money/accounts").json()
    assert body["income_read"] is False
    assert body["goal"] is None and body["stage"] is None and body["month"] is None and body["churches"] is None
    assert body["next_move"]["landed_cents"] == 26_500 and body["next_move"]["moves"] == []
    assert all(a["pct"] is None for a in body["accounts"])


def test_stages_count_churches_not_coaches(route, monkeypatch):
    fake_stripe(monkeypatch, {**PAYOUTS, **BALANCE})
    route["summary"] = _summary(paying=2, coaches=5)
    body = _client().get("/platform/money/accounts").json()
    assert body["churches"] == 2 and body["customers"] == 7 and body["stage"]["index"] == 0
