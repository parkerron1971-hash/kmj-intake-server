"""A failed card is never silent again (card_failed.py).

When the card on a church's plan was declined nobody heard, and the plan
ended when Stripe's retries ran out. Now the owner gets one plain email
with the way to fix it and the day the plan pauses, Kevin gets one alert,
and one reminder goes out before the pause. Once per invoice, however many
times the events arrive. Names, ids and amounts are made up."""
from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone

import pytest

import card_failed as cf
import stripe_billing as sb

BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
T0 = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def _inv(**k):
    return {"id": "in_made_up", "subscription": "sub_1", "amount_due": 12300, "status": "open",
            "status_transitions": {"finalized_at": int(T0.timestamp())}, **k}


def _biz(**k):
    return {"id": BIZ, "name": "First Light Church", "type": "church", "owner_id": "owner-1",
            "is_sample": False, "subscription_status": "past_due", "stripe_subscription_id": "sub_1", **k}


@pytest.fixture
def world(monkeypatch):
    """Stripe, the business row, the owner's email, the durable sender and
    the owner alert, all fake; every send and alert remembered."""
    w = {"sub": {"id": "sub_1", "status": "past_due", "latest_invoice": "in_made_up"},
         "inv": _inv(), "biz": _biz(), "sent": {}, "alerts": []}

    async def current(sub_id):
        return w["sub"]

    async def biz(business_id):
        return w["biz"]

    async def invoice(inv_id):
        return w["inv"]

    async def owner_email(owner_id):
        return "pastor@example.org"

    async def send_once(key, payload):
        if key in w["sent"]:
            return {"id": "em", "already_sent": True}
        w["sent"][key] = payload
        return {"id": "em"}

    async def raise_alert(c, **k):
        w["alerts"].append(k)
        return "pushed"

    import dev_alerts
    import lifecycle_delivery
    import lifecycle_emails
    monkeypatch.setattr(sb, "_current_subscription", current)
    monkeypatch.setattr(cf, "_business", biz)
    monkeypatch.setattr(cf, "_invoice", invoice)
    monkeypatch.setattr(lifecycle_emails, "_owner_email", owner_email)
    monkeypatch.setattr(lifecycle_emails, "_is_church", lambda b: b.get("type") == "church")
    monkeypatch.setattr(lifecycle_delivery, "send_once", send_once)
    monkeypatch.setattr(dev_alerts, "raise_alert", raise_alert)
    monkeypatch.delenv("CARD_FAILED_NOTICE", raising=False)
    monkeypatch.delenv("LIFECYCLE_EMAILS", raising=False)
    monkeypatch.delenv("CARD_RETRY_DAYS", raising=False)
    return w


def test_the_church_hears_in_plain_words_with_the_fix_and_the_pause_day(world):
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "sent"
    (key, mail), = world["sent"].items()
    assert key == f"business/{BIZ}/card_failed/in_made_up"
    assert mail["to_email"] == "pastor@example.org"
    assert mail["subject"] == "The card for First Light Church's plan didn't go through"
    body = mail["body"]
    assert "$123" in body and "declined" in body
    assert "?settings=billing" in body and "Fix payment" in body and "Stripe's secure" in body
    # 14 days after the first try (Stripe's default retry window), Eastern.
    assert "Tuesday, December 15" in body and "your church team" in body
    assert "Nothing is deleted" in body


def test_kevin_is_alerted_once_on_the_owner_channel(world):
    asyncio.run(cf.on_failed_invoice(world["inv"], BIZ))
    (alert,) = world["alerts"]
    assert alert["source"] == "customers" and alert["kind"] == "card_failed"
    assert alert["key"] == "card_failed:in_made_up" and alert["level"] == "warn"
    assert "First Light Church" in alert["title"] and alert["nav"] == "studio:platform-subscriptions"


def test_once_per_invoice_whichever_event_comes_first(world):
    asyncio.run(cf.on_failed_invoice(world["inv"], BIZ))
    assert asyncio.run(cf.on_past_due_subscription(world["sub"], BIZ)) == "already_sent"
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "already_sent"
    assert len(world["sent"]) == 1
    assert len(world["alerts"]) == 1, "Kevin hears once, not once an event"
    # A new failed invoice next month is a new notice, and a new alert.
    asyncio.run(cf.on_failed_invoice(_inv(id="in_next"), BIZ))
    assert len(world["sent"]) == 2 and len(world["alerts"]) == 2


def test_every_stripe_retry_alerts_kevin_no_more(world):
    """M-11 review: each retry is a new invoice.payment_failed with a new
    event id; the alert's own dedupe lasts only 30 minutes."""
    for attempt in range(1, 9):                                   # Smart Retries: up to 8
        asyncio.run(cf.on_failed_invoice(_inv(attempt_count=attempt), BIZ))
        asyncio.run(cf.on_past_due_subscription(world["sub"], BIZ))
    assert len(world["sent"]) == 1 and len(world["alerts"]) == 1


def test_with_no_email_possible_kevin_still_hears_once(world, monkeypatch):
    import lifecycle_emails

    async def nobody(owner_id):
        return None
    monkeypatch.setattr(lifecycle_emails, "_owner_email", nobody)
    for attempt in range(1, 9):
        assert asyncio.run(cf.on_failed_invoice(_inv(attempt_count=attempt), BIZ)) == "no_email"
    assert len(world["alerts"]) == 1, "the first failed attempt only"
    # The hourly tick never alerts when it couldn't send either.
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [world["biz"]])
    world["inv"] = _inv(attempt_count=3)
    for h in range(5):
        asyncio.run(cf.reminder_tick(T0 + timedelta(days=12, hours=h)))
    assert len(world["alerts"]) == 1


def test_only_a_plan_past_due_now_is_told(world):
    for status in ("active", "canceled", "incomplete"):          # paid since, ended, a first checkout
        world["sub"]["status"] = status
        assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "not_past_due"
    world["sub"]["status"] = "past_due"
    assert asyncio.run(cf.on_failed_invoice(_inv(amount_due=0), BIZ)) == "not_a_plan_bill"
    assert asyncio.run(cf.on_failed_invoice(_inv(subscription=None), BIZ)) == "not_a_plan_bill"
    assert asyncio.run(cf.on_failed_invoice(world["inv"], None)) == "no_business"
    world["biz"] = _biz(is_sample=True)
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "no_business"
    assert world["sent"] == {} and world["alerts"] == []


def test_the_switch_and_the_lifecycle_switch(world, monkeypatch):
    monkeypatch.setenv("CARD_FAILED_NOTICE", "off")
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "off"
    monkeypatch.setenv("CARD_FAILED_NOTICE", "on")
    monkeypatch.setenv("LIFECYCLE_EMAILS", "off")
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "skipped"
    assert world["sent"] == {} and len(world["alerts"]) == 1, "Kevin still hears"


def test_a_suppressed_address_is_not_mailed(world, monkeypatch):
    import lifecycle_delivery

    async def refused(key, payload):
        raise RuntimeError("Not sent: suppressed")
    monkeypatch.setattr(lifecycle_delivery, "send_once", refused)
    assert asyncio.run(cf.on_failed_invoice(world["inv"], BIZ)) == "not_sent"
    assert len(world["alerts"]) == 1


def test_a_business_is_told_in_its_own_words(world):
    world["biz"] = _biz(type="coaching", name="Bright Path Coaching")
    asyncio.run(cf.on_failed_invoice(world["inv"], BIZ))
    body = next(iter(world["sent"].values()))["body"]
    assert "your team" in body and "church" not in body


def test_the_words_keep_the_house_voice():
    import brand_voice
    for reminder in (False, True):
        for pause in ("Tuesday, December 15", None):
            subject, body = cf.notice_words(name="First Light Church", church=True, amount="$99",
                                            pause_day=pause, reminder=reminder)
            for text in (subject, body):
                assert not [p for p, _ in brand_voice.AVOID
                            if __import__("re").search(p, text, __import__("re").I)]


# ─── The one reminder ────────────────────────────────────────────────

def test_the_reminder_is_due_in_the_last_three_days_only():
    inv = _inv()
    pause = T0 + timedelta(days=14)
    assert not cf.reminder_due(inv, pause - timedelta(days=4))
    assert cf.reminder_due(inv, pause - timedelta(days=3))
    assert cf.reminder_due(inv, pause - timedelta(hours=1))
    assert not cf.reminder_due(inv, pause)
    assert not cf.reminder_due(_inv(status="paid"), pause - timedelta(days=1))


def _tick(world, monkeypatch, now):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [world["biz"]])
    return asyncio.run(cf.reminder_tick(now))


def test_the_tick_sends_one_reminder_after_the_first_email(world, monkeypatch):
    late = T0 + timedelta(days=12)
    # A webhook that never arrived: the tick sends the first email, and
    # not the reminder the same hour.
    out = _tick(world, monkeypatch, late)
    assert out["first"] == 1 and out["reminded"] == 0
    assert len(world["alerts"]) == 1, "the tick caught a missed webhook: Kevin hears"
    out = _tick(world, monkeypatch, late + timedelta(hours=1))
    assert out["reminded"] == 1
    reminder = world["sent"][f"business/{BIZ}/card_reminder/in_made_up"]
    assert reminder["subject"] == "Reminder: First Light Church's plan pauses on Tuesday, December 15"
    assert "last reminder" in reminder["body"] and "?settings=billing" in reminder["body"]
    for h in range(2, 30):
        _tick(world, monkeypatch, late + timedelta(hours=h))
    assert len(world["sent"]) == 2, "one email and one reminder, never repeated"
    assert len(world["alerts"]) == 1, "the hourly tick never alerts Kevin again"


def test_the_tick_leaves_paid_ended_and_sample_plans_alone(world, monkeypatch):
    late = T0 + timedelta(days=12)
    world["sub"]["status"] = "active"
    assert _tick(world, monkeypatch, late)["first"] == 0
    world["sub"]["status"] = "past_due"
    world["inv"] = _inv(status="paid")
    assert _tick(world, monkeypatch, late)["first"] == 0
    world["inv"] = _inv()
    world["biz"] = _biz(is_sample=True)
    assert _tick(world, monkeypatch, late)["first"] == 0
    assert world["sent"] == {}


# ─── The webhook ─────────────────────────────────────────────────────

def test_the_webhook_hands_both_events_to_the_notice_and_skips_redeliveries():
    src = inspect.getsource(sb.stripe_webhook)
    failed = src[src.index('elif event_type == "invoice.payment_failed"'):]
    assert "card_failed.on_failed_invoice" in failed[:900]
    assert "_event_recorded" in failed[:900]
    sub = src[:src.index('elif event_type == "invoice.payment_failed"')]
    assert "card_failed.on_past_due_subscription" in sub and "_event_recorded" in sub
