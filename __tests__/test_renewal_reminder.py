"""A yearly or three-monthly plan never renews by surprise (renewal_reminder.py).

Before the renewal the owner gets one plain email: the day, the amount,
what the church has used, and where to change or cancel. About 14 days
ahead for a yearly plan and 7 for a three-monthly one, once per renewal.
Names, ids and amounts are made up."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import renewal_reminder as rr
import stripe_billing as sb

ROOT = Path(__file__).resolve().parent.parent
BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
NOW = datetime(2026, 12, 1, 14, 40, tzinfo=timezone.utc)
RENEWS = datetime(2026, 12, 14, 17, 0, tzinfo=timezone.utc)      # a Monday, 13 days out
PLANS = {"price_year": "church_growing", "price_quarter": "church_small",
         "price_month": "church_small"}
TERMS = {"price_year": ("year", 1), "price_quarter": ("month", 3), "price_month": ("month", 1)}


def _sub(price="price_year", at=RENEWS, **k):
    interval, count = TERMS[price]
    return {"id": "sub_1", "status": "active", "cancel_at_period_end": False, "cancel_at": None,
            "pause_collection": None,
            "items": {"data": [{"id": "si_1", "quantity": 1,
                                "current_period_end": int(at.timestamp()),
                                "price": {"id": price, "unit_amount": 123400,
                                          "recurring": {"interval": interval,
                                                        "interval_count": count}}}]},
            **k}


def _row(**k):
    return {"id": BIZ, "name": "First Light Church", "type": "church", "owner_id": "owner-1",
            "is_sample": False, "subscription_status": "active", "stripe_subscription_id": "sub_1",
            "current_period_end": RENEWS.isoformat(), "cancel_at_period_end": False, **k}


@pytest.fixture
def world(monkeypatch):
    """Stripe, the businesses read, the owner's email, the durable sender
    and the usage counts, all fake; every send and Stripe call remembered."""
    w = {"sub": _sub(), "rows": [_row()], "sent": {}, "paths": [], "stripe": [],
         "preview": {"amount_due": 131900}, "credits": 412, "texts": {"used": 1180, "included": 2000}}

    async def current(sub_id):
        return w["sub"]

    async def owner_email(owner_id):
        return "pastor@example.org"

    async def send_once(key, payload):
        if key in w["sent"]:
            return {"id": "em", "already_sent": True}
        w["sent"][key] = payload
        return {"id": "em"}

    def get(path, **k):
        w["paths"].append(path)
        return w["rows"]

    async def stripe_post(path, form):
        w["stripe"].append(("POST", path, form))
        if w["preview"] is None:
            raise RuntimeError("stripe is down")
        return w["preview"]

    async def stripe_get(path, params):
        w["stripe"].append(("GET", path, params))
        raise RuntimeError("no such endpoint on this version")

    import church_texts
    import feature_gates
    import lifecycle_delivery
    import lifecycle_emails
    import sb_clients
    import usage_metering
    monkeypatch.setattr(sb, "_current_subscription", current)
    monkeypatch.setattr(sb, "_stripe_post", stripe_post)
    monkeypatch.setattr(sb, "_stripe_get", stripe_get)
    monkeypatch.setattr(feature_gates, "price_to_plan", lambda: dict(PLANS))
    monkeypatch.setattr(feature_gates, "monthly_credits", lambda row, plan=None: 3000)
    monkeypatch.setattr(usage_metering, "weighted_usage_this_month", lambda business_id: w["credits"])
    monkeypatch.setattr(church_texts, "summary", lambda business_id, plan, **k: w["texts"])
    monkeypatch.setattr(lifecycle_emails, "_owner_email", owner_email)
    monkeypatch.setattr(lifecycle_emails, "_is_church", lambda b: b.get("type") == "church")
    monkeypatch.setattr(lifecycle_delivery, "send_once", send_once)
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", get)
    for env in ("RENEWAL_REMINDER", "LIFECYCLE_EMAILS", "RENEWAL_REMIND_YEARLY_DAYS",
                "RENEWAL_REMIND_QUARTERLY_DAYS"):
        monkeypatch.delenv(env, raising=False)
    return w


def _run(now=NOW):
    return asyncio.run(rr.tick(now))


def test_a_yearly_church_hears_the_day_the_amount_its_use_and_where_to_change(world):
    out = _run()
    assert out["ok"] and out["due"] == 1 and out["sent"] == 1
    (key, mail), = world["sent"].items()
    assert key == f"business/{BIZ}/renewal/2026-12-14"
    assert mail["to_email"] == "pastor@example.org"
    assert mail["subject"] == "First Light Church's plan renews on Monday, December 14"
    body = mail["body"]
    # Stripe's own preview of the renewal, not the plan's list price.
    assert "charged $1,319 that day" in body and "another year" in body
    assert "(Growing Church, paid yearly)" in body
    assert "412 of its 3,000 Chief credits and 1,180 of its 2,000 texts" in body
    assert "?settings=billing" in body and "Manage Subscription" in body and "cancel" in body
    assert "Your church team keeps the plan until that day, and nothing is deleted." in body
    assert "there's nothing to do" in body


def test_the_amount_is_read_from_stripe_and_nothing_is_made(world):
    _run()
    (method, path, form), = world["stripe"]
    assert (method, path, form) == ("POST", "/invoices/create_preview", {"subscription": "sub_1"})


def test_once_per_renewal_and_again_next_year(world):
    for day in range(0, 13):
        _run(NOW + timedelta(days=day))
    assert len(world["sent"]) == 1, "one email, however many daily runs"
    # Next year's renewal is a new email.
    next_year = RENEWS + timedelta(days=365)
    world["sub"] = _sub(at=next_year)
    _run(next_year - timedelta(days=10))
    assert sorted(world["sent"]) == [f"business/{BIZ}/renewal/2026-12-14",
                                     f"business/{BIZ}/renewal/2027-12-14"]


def test_fourteen_days_for_yearly_seven_for_three_monthly_none_for_monthly(world):
    assert rr.renews_at(_sub(), RENEWS - timedelta(days=15)) is None
    assert rr.renews_at(_sub(), RENEWS - timedelta(days=14))["term"] == ("year", 1)
    assert rr.renews_at(_sub(), RENEWS - timedelta(minutes=1)) is not None
    assert rr.renews_at(_sub(), RENEWS) is None, "the day has come: Stripe's receipt speaks now"
    quarter = _sub("price_quarter")
    assert rr.renews_at(quarter, RENEWS - timedelta(days=8)) is None
    assert rr.renews_at(quarter, RENEWS - timedelta(days=7))["plan"] == "church_small"
    for day in range(0, 32):
        assert rr.renews_at(_sub("price_month"), RENEWS - timedelta(days=day)) is None


def test_a_three_monthly_plan_is_told_in_its_own_term(world):
    world["sub"] = _sub("price_quarter")
    world["preview"] = {"amount_due": 29700}
    _run(RENEWS - timedelta(days=6))
    body = next(iter(world["sent"].values()))["body"]
    assert "(Small Church, paid every 3 months)" in body
    assert "charged $297 that day" in body and "another three months" in body


def test_the_days_ahead_are_dials(world, monkeypatch):
    monkeypatch.setenv("RENEWAL_REMIND_YEARLY_DAYS", "30")
    assert rr.renews_at(_sub(), RENEWS - timedelta(days=29)) is not None
    monkeypatch.setenv("RENEWAL_REMIND_YEARLY_DAYS", "not a number")
    assert rr.renews_at(_sub(), RENEWS - timedelta(days=29)) is None
    # The database read reaches as far as the longest dial.
    monkeypatch.setenv("RENEWAL_REMIND_YEARLY_DAYS", "30")
    _run()
    assert "current_period_end.lte.2027-01-01T14:40:00Z" in world["paths"][-1]


def test_a_plan_that_will_not_renew_is_left_alone(world):
    for change in ({"cancel_at_period_end": True},                   # already set to end
                   {"cancel_at": int(RENEWS.timestamp())},
                   {"pause_collection": {"behavior": "void"}},       # payments paused
                   {"status": "trialing"}, {"status": "past_due"}, {"status": "canceled"}):
        world["sub"] = _sub(**change)
        assert _run()["due"] == 0, change
    world["sub"] = None                                              # Stripe unreadable
    assert _run()["due"] == 0
    assert world["sent"] == {}


def test_only_renewing_homes_are_read_and_a_sample_is_never_told(world):
    _run()
    path = world["paths"][-1]
    assert "subscription_status=eq.active" in path and "is_sample=not.is.true" in path
    assert "cancel_at_period_end=not.is.true" in path
    # A row whose period end was never written is still checked with Stripe.
    assert "current_period_end.is.null" in path
    assert "current_period_end.gte.2026-12-01T14:40:00Z" in path
    world["sent"].clear()
    world["rows"] = [_row(is_sample=True)]
    assert _run()["due"] == 0 and world["sent"] == {}


def test_with_no_preview_the_plans_own_prices_are_added_up(world):
    world["preview"] = None
    world["sub"]["items"]["data"].append(
        {"id": "si_2", "quantity": 2, "price": {"id": "price_login", "unit_amount": 1500,
                                                "recurring": {"interval": "year"}}})
    _run()
    assert "charged $1,264 that day" in next(iter(world["sent"].values()))["body"]
    assert [c[1] for c in world["stripe"]] == ["/invoices/create_preview", "/invoices/upcoming"]


def test_with_no_amount_at_all_the_email_goes_without_a_guess(world):
    world["preview"] = None
    world["sub"]["items"]["data"][0]["price"]["unit_amount"] = None
    _run()
    body = next(iter(world["sent"].values()))["body"]
    assert "$" not in body and "The amount is on your Billing page." in body


def test_a_count_that_cannot_be_read_is_left_out_never_told_as_zero(world, monkeypatch):
    import usage_metering

    def boom(business_id):
        raise RuntimeError("read failed")
    monkeypatch.setattr(usage_metering, "weighted_usage_this_month", boom)
    world["texts"] = {"used": None, "included": 2000}
    _run()
    body = next(iter(world["sent"].values()))["body"]
    assert "So far this month" not in body and "Chief credits" not in body
    world["sent"].clear()
    monkeypatch.setattr(usage_metering, "weighted_usage_this_month", lambda b: 0)
    world["texts"] = {"used": 40, "included": 2000}
    _run()
    assert "has used 40 of its 2,000 texts." in next(iter(world["sent"].values()))["body"]


def test_a_business_is_told_in_its_own_words(world, monkeypatch):
    import feature_gates
    monkeypatch.setattr(feature_gates, "price_to_plan", lambda: {"price_year": "professional"})
    world["rows"] = [_row(type="coaching", name="Bright Path Coaching")]
    world["texts"] = None
    _run()
    body = next(iter(world["sent"].values()))["body"]
    assert "(Professional, paid yearly)" in body
    assert "Your team keeps the plan" in body and "church" not in body.lower()


def test_an_owner_with_no_address_is_not_mailed(world, monkeypatch):
    import lifecycle_emails

    async def nobody(owner_id):
        return None
    monkeypatch.setattr(lifecycle_emails, "_owner_email", nobody)
    out = _run()
    assert out["due"] == 1 and out["sent"] == 0 and world["sent"] == {}


def test_the_switches(world, monkeypatch):
    monkeypatch.setenv("RENEWAL_REMINDER", "off")
    assert _run() == {"ok": False, "scanned": 0, "due": 0, "sent": 0, "reason": "off"}
    monkeypatch.setenv("RENEWAL_REMINDER", "on")
    monkeypatch.setenv("LIFECYCLE_EMAILS", "off")
    assert _run()["reason"] == "off"
    assert world["sent"] == {} and world["paths"] == []


def test_a_suppressed_address_is_not_mailed_and_a_failed_read_says_so(world, monkeypatch):
    import lifecycle_delivery
    import sb_clients

    async def refused(key, payload):
        raise RuntimeError("Not sent: suppressed")
    monkeypatch.setattr(lifecycle_delivery, "send_once", refused)
    out = _run()
    assert out["due"] == 1 and out["sent"] == 0
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", lambda path, **k: None)
    assert _run() == {"ok": False, "scanned": 0, "due": 0, "sent": 0, "reason": "read_failed"}

    def partial(path, **k):
        raise sb_clients.PartialRead("a later page failed")
    monkeypatch.setattr(sb_clients, "sb_get_all_as_service", partial)
    assert _run()["reason"].startswith("read_failed"), "a short read is never 'nobody renews'"


def test_the_words_keep_the_house_voice():
    import brand_voice
    for term in (("year", 1), ("month", 3)):
        for amount in ("$1,319", ""):
            for church in (True, False):
                subject, body = rr.words(name="First Light Church", church=church,
                                         plan_label="Growing Church", term=term,
                                         day="Monday, December 14", amount=amount,
                                         used=["412 of its 3,000 Chief credits"])
                for text in (subject, body):
                    assert not [p for p, _ in brand_voice.AVOID if re.search(p, text, re.I)]
                assert "—" not in body, "no long dashes in what a church reads"


def test_the_job_runs_once_a_day():
    src = (ROOT / "kmj_intake_automation.py").read_text(encoding="utf-8")
    at = src.index('g("renewal_reminders", _renewal.tick)')
    assert '"cron", hour=14, minute=40, id="renewal_reminders"' in src[at:at + 200]


def test_a_renewal_that_comes_to_nothing_never_says_the_card_is_charged(world):
    """M-12 review: a 100%-off or fully credited renewal."""
    world["preview"] = {"amount_due": 0}
    _run()
    body = next(iter(world["sent"].values()))["body"]
    assert "Nothing will be charged that day" in body and "another year" in body
    assert "will be charged $" not in body and "card on file" not in body
    assert "the card isn't charged" not in body and "the plan ends that day" in body


def test_every_page_is_read_strictly(world):
    _run()
    assert "limit=" not in world["paths"][-1] and "order=" not in world["paths"][-1]
    import inspect
    assert 'key="id", strict=True' in inspect.getsource(rr.tick)
