"""A deleted church or business stops paying first (billing_on_delete.py).

Deleting a business, or the account that owns it, left its Stripe
subscription running, so a church that had left could be charged again.
Now every delete stops the subscription(s) before a single row goes, and
refuses the whole delete when Stripe can't confirm it. Ids and names are
made up."""
from __future__ import annotations

import asyncio
import inspect
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import account_lifecycle as al
import billing_on_delete as bod

BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
OTHER = "0b0b0b0b-0000-4000-8000-00000000000b"
PLATFORM = "0c0c0c0c-0000-4000-8000-00000000000c"


class FakeStripe:
    """Answers the calls billing_on_delete makes, and remembers them."""

    def __init__(self, subs=None, *, fail=None, retrieve=None):
        self.subs = subs or []
        self.fail = fail or set()
        self.retrieve = retrieve or {}
        self.calls = []

    async def __call__(self, method, path, *, params=None, form=None, idem=None):
        self.calls.append((method, path, dict(params or []), form, idem))
        if (method, path.split("/")[1]) in self.fail or method in self.fail:
            return _resp(500, {"error": {"message": "Stripe is down"}})
        if method == "GET" and path == "/subscriptions":
            return _resp(200, {"data": self.subs, "has_more": False})
        if method == "GET":
            sid = path.rsplit("/", 1)[-1]
            return _resp(200, self.retrieve[sid]) if sid in self.retrieve else _resp(404, {})
        return _resp(200, {"id": path.rsplit("/", 1)[-1]})


def _resp(code, body):
    return SimpleNamespace(status_code=code, json=lambda: body, text=json.dumps(body))


@pytest.fixture
def stripe(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_made_up")
    monkeypatch.setenv("PLATFORM_BUSINESS_ID", PLATFORM)
    rows = []
    monkeypatch.setattr("audit_log.record", lambda biz, **k: rows.append((biz, k)) or True)

    def use(fake):
        monkeypatch.setattr(bod, "_stripe", fake)
        return fake
    use.ledger = rows
    return use


def _biz(**k):
    return {"id": BIZ, "name": "First Light Church", "stripe_customer_id": "cus_made_up",
            "stripe_subscription_id": None, **k}


def test_a_business_never_billed_makes_no_stripe_call(stripe):
    fake = stripe(FakeStripe())
    assert asyncio.run(bod.stop_billing({"id": BIZ, "stripe_customer_id": None,
                                         "stripe_subscription_id": None})) == []
    assert fake.calls == [] and stripe.ledger == []


def test_a_paid_up_plan_runs_to_the_end_of_its_period_like_the_portal(stripe):
    fake = stripe(FakeStripe([{"id": "sub_1", "status": "active", "cancel_at_period_end": False}]))
    out = asyncio.run(bod.stop_billing(_biz(), "user-1"))
    assert out == [{"id": "sub_1", "status": "active", "done": "period_end"}]
    method, path, _, form, idem = fake.calls[-1]
    assert (method, path) == ("POST", "/subscriptions/sub_1")
    assert form["cancel_at_period_end"] == "true" and form["metadata[deleted_business_id]"] == BIZ
    assert idem and BIZ in idem and "sub_1" in idem


def test_one_behind_on_payment_ends_now_so_the_card_is_not_retried(stripe):
    for status in ("past_due", "unpaid", "incomplete", "paused"):
        fake = stripe(FakeStripe([{"id": "sub_2", "status": status}]))
        out = asyncio.run(bod.stop_billing(_biz()))
        assert out[0]["done"] == "now"
        assert fake.calls[-1][:2] == ("DELETE", "/subscriptions/sub_2")


def test_one_already_ended_or_already_ending_is_left_alone(stripe):
    fake = stripe(FakeStripe([
        {"id": "sub_a", "status": "canceled"},
        {"id": "sub_b", "status": "incomplete_expired"},
        {"id": "sub_c", "status": "active", "cancel_at_period_end": True},
        {"id": "sub_d", "status": "active", "cancel_at": 100,
         "items": {"data": [{"current_period_end": 200}]}},
    ]))
    assert asyncio.run(bod.stop_billing(_biz())) == []
    assert [c[0] for c in fake.calls] == ["GET"]
    assert stripe.ledger == [], "nothing changed, nothing to record"


def test_a_cancel_set_past_the_next_charge_is_still_stopped(stripe):
    fake = stripe(FakeStripe([{"id": "sub_e", "status": "active", "cancel_at": 300,
                               "items": {"data": [{"current_period_end": 200}]}}]))
    assert asyncio.run(bod.stop_billing(_biz()))[0]["done"] == "period_end"
    assert fake.calls[-1][0] == "POST"


def test_the_subscription_on_the_row_is_stopped_even_if_not_on_the_customer(stripe):
    fake = stripe(FakeStripe([], retrieve={"sub_row": {"id": "sub_row", "status": "trialing"}}))
    out = asyncio.run(bod.stop_billing(_biz(stripe_subscription_id="sub_row")))
    assert out == [{"id": "sub_row", "status": "trialing", "done": "period_end"}]
    # One Stripe has never heard of bills nobody: nothing to stop, no refusal.
    stripe(FakeStripe([]))
    assert asyncio.run(bod.stop_billing(_biz(stripe_subscription_id="sub_unknown"))) == []


def test_twice_is_the_same_as_once(stripe):
    subs = [{"id": "sub_1", "status": "active", "cancel_at_period_end": False}]
    fake = stripe(FakeStripe(subs))
    asyncio.run(bod.stop_billing(_biz()))
    subs[0]["cancel_at_period_end"] = True                       # what Stripe now says
    assert asyncio.run(bod.stop_billing(_biz())) == []
    assert [c[0] for c in fake.calls].count("POST") == 1


def test_stripe_down_refuses_and_says_so_in_the_ledger(stripe):
    stripe(FakeStripe([{"id": "sub_1", "status": "active"}], fail={"POST"}))
    with pytest.raises(bod.BillingNotStopped):
        asyncio.run(bod.stop_billing(_biz(), "user-1"))
    (where, row), = stripe.ledger
    assert where == PLATFORM and row["ok"] is False and row["verb"] == bod.VERB
    # A failed READ is a refusal too, never "has none".
    stripe(FakeStripe(fail={"GET"}))
    with pytest.raises(bod.BillingNotStopped):
        asyncio.run(bod.stop_billing(_biz()))


def test_no_stripe_key_with_a_billed_business_refuses(stripe, monkeypatch):
    fake = stripe(FakeStripe([{"id": "sub_1", "status": "active"}]))
    monkeypatch.delenv("STRIPE_SECRET_KEY")
    with pytest.raises(bod.BillingNotStopped):
        asyncio.run(bod.stop_billing(_biz()))
    assert fake.calls == []


def test_the_record_goes_to_the_platform_ledger_not_the_one_being_erased(stripe):
    stripe(FakeStripe([{"id": "sub_1", "status": "active"}]))
    asyncio.run(bod.stop_billing(_biz(), "user-1"))
    (where, row), = stripe.ledger
    assert where == PLATFORM and where != BIZ
    assert row["ok"] is True and row["actor_id"] == "user-1"
    assert row["payload"] == {"deleted_business_id": BIZ,
                              "subscriptions": [{"id": "sub_1", "status": "active", "done": "period_end"}]}
    import audit_log
    assert bod.VERB in audit_log.vocabulary()


def test_deleting_the_platform_business_itself_writes_no_row_to_it(stripe, monkeypatch):
    monkeypatch.setenv("PLATFORM_BUSINESS_ID", BIZ)
    stripe(FakeStripe([{"id": "sub_1", "status": "active"}]))
    asyncio.run(bod.stop_billing(_biz()))
    assert stripe.ledger == []


def test_a_business_passed_by_id_alone_is_read_for_its_ids(stripe, monkeypatch):
    stripe(FakeStripe([{"id": "sub_1", "status": "active"}]))
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: [_biz()] if "businesses?id=" in path else [])
    assert asyncio.run(bod.stop_billing({"id": BIZ}))[0]["id"] == "sub_1"
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: None)
    with pytest.raises(bod.BillingNotStopped):
        asyncio.run(bod.stop_billing({"id": BIZ}))


# ─── The delete routes ───────────────────────────────────────────────

def test_billing_stops_before_anything_is_deleted():
    src = inspect.getsource(al._delete_business)
    assert src.index("_stop_billing") < src.index("_release_sms_lines") \
        < src.index("for table in BUSINESS_CHILD_TABLES")


def _refusing(monkeypatch, refuse_for):
    done = []

    async def stop(biz, actor_id=None):
        if biz["id"] in refuse_for:
            raise bod.BillingNotStopped("Stripe is down")
        done.append(("stopped", biz["id"]))
        return []

    async def anything(*a, **k):
        done.append(("deleted", a[1] if len(a) > 1 else a))
        return 0
    monkeypatch.setattr(bod, "stop_billing", stop)
    monkeypatch.setattr(al, "_release_sms_lines", anything)
    monkeypatch.setattr(al, "_delete_table_rows", anything)
    monkeypatch.setattr(al, "_delete_storage_objects", anything)
    return done


def test_a_refused_stop_deletes_nothing_and_says_why_plainly(monkeypatch):
    done = _refusing(monkeypatch, {BIZ})

    class Client:
        async def delete(self, *a, **k):
            done.append(("deleted", "businesses"))
            return SimpleNamespace(status_code=204)
    with pytest.raises(HTTPException) as e:
        asyncio.run(al._delete_business(Client(), _biz()))
    assert e.value.status_code == 502 and e.value.detail == bod.REFUSED
    assert "nothing was deleted" in e.value.detail and done == []


def test_an_account_delete_stops_every_business_first(monkeypatch):
    import ledger_unlock as L
    monkeypatch.setattr(L, "require_unlock", lambda *a, **k: None)

    async def mine(client, uid):
        return [_biz(), _biz(id=OTHER, name="First Light Books")]
    monkeypatch.setattr(al, "_owned_businesses", mine)

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(al.httpx, "AsyncClient", lambda *a, **k: Client())
    done = _refusing(monkeypatch, {OTHER})
    user = SimpleNamespace(id="user-1", email="owner@example.com")
    with pytest.raises(HTTPException) as e:
        asyncio.run(al.delete_account(request=None, user=user))
    assert e.value.status_code == 502 and e.value.detail == bod.REFUSED_ACCOUNT
    assert "nothing was deleted" in e.value.detail and "still end" in e.value.detail
    # The first business's billing was stopped (harmless, and safe to
    # repeat), but neither business lost a single row.
    assert done == [("stopped", BIZ)]


# ─── A customer Stripe has never heard of (M-11 review) ─────────────

class NoSuchCustomer(FakeStripe):
    def __init__(self, error, **k):
        super().__init__(**k)
        self.error = error

    async def __call__(self, method, path, **k):
        if method == "GET" and path == "/subscriptions":
            self.calls.append((method, path, dict(k.get("params") or []), None, None))
            return _resp(400, {"error": self.error})
        return await super().__call__(method, path, **k)


def test_a_customer_stripe_never_heard_of_bills_nobody_and_the_delete_goes_on(stripe):
    stripe(NoSuchCustomer({"code": "resource_missing", "param": "customer",
                           "message": "No such customer: 'cus_made_up'"}))
    out = asyncio.run(bod.stop_billing(_biz(), "user-1"))
    assert out == [{"id": "cus_made_up", "status": "no_such_customer", "done": "nothing_bills"}]
    (where, row), = stripe.ledger
    assert where == PLATFORM and row["ok"] is True
    assert row["payload"]["subscriptions"] == out, "logged in the ledger, with why"


def test_the_subscription_on_the_row_is_still_checked_when_the_customer_is_gone(stripe):
    fake = stripe(NoSuchCustomer({"code": "resource_missing", "param": "customer"},
                                 retrieve={"sub_row": {"id": "sub_row", "status": "active"}}))
    out = asyncio.run(bod.stop_billing(_biz(stripe_subscription_id="sub_row")))
    assert [o["done"] for o in out] == ["nothing_bills", "period_end"]
    assert fake.calls[-1][:2] == ("POST", "/subscriptions/sub_row")


def test_any_other_refusal_is_still_a_refusal(stripe):
    for error in ({"code": "resource_missing", "param": "price"},
                  {"code": "parameter_invalid_empty", "param": "customer"},
                  {"type": "invalid_request_error"}):
        stripe(NoSuchCustomer(error))
        with pytest.raises(bod.BillingNotStopped):
            asyncio.run(bod.stop_billing(_biz()))
