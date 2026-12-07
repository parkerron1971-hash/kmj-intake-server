"""Leaving is asked why, offered a pause first, and never silent (plan_cancel.py).

A church cancelling from Billing is asked why (a short list plus a note,
both optional), offered a pause or a smaller plan, then set to end at the
period end. The reason is recorded for Mission Control and Kevin is told
on every cancel, whichever door it came through. Names, ids and amounts
are made up."""
from __future__ import annotations

import asyncio
import inspect
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

import plan_cancel as pc
import stripe_billing as sb
from auth_supabase import AuthedUser

ROOT = Path(__file__).resolve().parent.parent
BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
OWNER = AuthedUser(id="owner-1", email="pastor@example.org", role="authenticated")
OTHER = AuthedUser(id="someone-else", email="other@example.org", role="authenticated")
NOW = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
END = datetime(2026, 12, 15, 17, 0, tzinfo=timezone.utc)            # a Tuesday
PLANS = {"price_small": "church_small", "price_growing": "church_growing",
         "price_growing_year": "church_growing", "price_pro": "professional"}
TERMS = {"price_small": ("month", 1), "price_growing": ("month", 1),
         "price_growing_year": ("year", 1), "price_pro": ("month", 1)}


def _sub(price="price_growing", **k):
    interval, count = TERMS[price]
    return {"id": "sub_1", "status": "active", "cancel_at_period_end": False, "cancel_at": None,
            "pause_collection": None, "metadata": {}, "cancellation_details": {},
            "items": {"data": [{"id": "si_1", "quantity": 1, "current_period_end": int(END.timestamp()),
                                "price": {"id": price, "unit_amount": 12300,
                                          "recurring": {"interval": interval, "interval_count": count}}}]},
            **k}


def _biz(**k):
    return {"id": BIZ, "name": "First Light Church", "type": "church", "owner_id": "owner-1",
            "is_sample": False, "subscription_status": "active", "stripe_subscription_id": "sub_1", **k}


@pytest.fixture
def world(monkeypatch):
    """Stripe, the business row, the record table, the alert and the
    email, all fake. Stripe applies each change to the one subscription,
    the way it does."""
    w = {"sub": _sub(), "biz": _biz(), "posts": [], "rows": [], "patches": [], "alerts": [],
         "sent": {}, "applied": [], "later": [], "switched": [], "table": True, "stripe_ok": True,
         "post_status": None, "pause_row": None, "ended": [], "order": [],
         "timeout": None, "gets": 0, "get_fails_after": None}

    async def stripe_get(path, params):
        assert path == "/subscriptions/sub_1"
        w["gets"] += 1
        if not w["stripe_ok"] or (w["get_fails_after"] is not None and w["gets"] > w["get_fails_after"]):
            raise HTTPException(500, "Stripe error")
        return w["sub"]

    async def stripe_post(path, form):
        assert path == "/subscriptions/sub_1"
        if not w["stripe_ok"]:
            raise HTTPException(500, "Stripe error")
        if w["post_status"]:
            raise HTTPException(w["post_status"], "Stripe error")
        if w["timeout"] == "before":
            raise TimeoutError("timed out before Stripe did anything")
        w["order"].append("stripe")
        w["posts"].append(form)
        s = w["sub"]
        if "cancel_at_period_end" in form:
            s["cancel_at_period_end"] = form["cancel_at_period_end"]
            s["cancel_at"] = int(END.timestamp()) if form["cancel_at_period_end"] else None
        if "pause_collection" in form:
            s["pause_collection"] = form["pause_collection"] or None
        for key, value in (form.get("metadata") or {}).items():
            if value == "":
                s["metadata"].pop(key, None)
            else:
                s["metadata"][key] = value
        if "cancellation_details" in form:
            s["cancellation_details"] = dict(form["cancellation_details"])
        if form.get("billing_cycle_anchor") == "now":
            s["billing_cycle_anchor"] = int(NOW.timestamp())
        if w["timeout"] == "after":
            raise TimeoutError("Stripe did it, and the answer never came back")
        return s

    async def load(business_id):
        return w["biz"]

    async def applied(event_type, sub, business_id):
        w["applied"].append((business_id, sub.get("cancel_at_period_end"), bool(sub.get("pause_collection"))))

    async def current(sub_id):
        return w["sub"]

    async def checkout(body, user):
        w["switched"].append(body.plan)
        w["sub"]["items"]["data"][0]["price"]["id"] = "price_small"
        return {"switched": True, "changed": True, "plan": "church_small"}

    def post(path, body, prefer=None, **k):
        if not w["table"]:
            return None
        w["rows"].append((path, dict(body), prefer))
        return []

    def patch(path, body, **k):
        w["patches"].append((path, dict(body)))
        return []

    async def raise_alert(c, **k):
        w["alerts"].append(k)
        return "pushed"

    async def owner_email(owner_id):
        return "pastor@example.org"

    async def send_once(key, payload):
        if key in w["sent"]:
            return {"id": "em", "already_sent": True}
        w["sent"][key] = payload
        return {"id": "em"}

    import dev_alerts
    import feature_gates
    import lifecycle_delivery
    import lifecycle_emails
    import member_asks
    import sb_clients
    monkeypatch.setattr(sb, "_stripe_get", stripe_get)
    monkeypatch.setattr(sb, "_stripe_post", stripe_post)
    monkeypatch.setattr(sb, "_load_business", load)
    monkeypatch.setattr(sb, "_apply_subscription_state", applied)
    monkeypatch.setattr(sb, "_current_subscription", current)
    monkeypatch.setattr(sb, "create_checkout", checkout)
    monkeypatch.setattr(feature_gates, "price_to_plan", lambda: dict(PLANS))
    monkeypatch.setattr(sb_clients, "sb_post_as_service", post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    monkeypatch.setattr(dev_alerts, "raise_alert", raise_alert)
    monkeypatch.setattr(lifecycle_emails, "_owner_email", owner_email)
    monkeypatch.setattr(lifecycle_emails, "_is_church", lambda b: b.get("type") == "church")
    monkeypatch.setattr(lifecycle_delivery, "send_once", send_once)
    monkeypatch.setattr(member_asks, "platform_church", lambda business_id: False)
    monkeypatch.setattr(pc, "_later", lambda coro: w["later"].append(coro))
    monkeypatch.setattr(pc, "_now", lambda: NOW)

    # The read-only window (plan_pause.py), faked as the one row it keeps.
    import plan_pause

    def pause_start(business_id, **k):
        if not w["table"]:
            return False
        w["order"].append("pause_row")
        w["pause_row"] = {"business_id": business_id, "starts_at": k["starts_at"].isoformat(),
                          "until": k["until"].isoformat(), "months": k["months"], "by": k["by"]}
        return True

    def pause_end(business_id, why):
        w["ended"].append(why)
        w["pause_row"] = None
        return True
    monkeypatch.setattr(plan_pause, "start", pause_start)
    monkeypatch.setattr(plan_pause, "end", pause_end)
    monkeypatch.setattr(plan_pause, "window", lambda business_id: w["pause_row"])
    monkeypatch.setattr(plan_pause, "_now", lambda: NOW)
    monkeypatch.setenv("CANCEL_FLOW", "on")
    monkeypatch.setenv("STRIPE_PRICE_ID_CHURCH_SMALL", "price_small")
    for env in ("PLAN_CANCEL_NOTICE", "PLAN_PAUSE_MAX_MONTHS", "LIFECYCLE_EMAILS"):
        monkeypatch.delenv(env, raising=False)
    return w


def _go(world, coro):
    """Run a route, then the background work it scheduled."""
    async def run():
        out = await coro
        while world["later"]:
            await world["later"].pop(0)
        return out
    return asyncio.run(run())


def _refused(world, coro):
    with pytest.raises(HTTPException) as caught:
        _go(world, coro)
    return caught.value


# ─── The screen's one read ───────────────────────────────────────────

def test_the_screen_gets_the_day_the_reasons_the_pause_and_the_plan_below(world):
    out = _go(world, pc.cancel_options(BIZ, OWNER))
    assert out["open"] is True and out["state"] == "active"
    assert out["plan"] == {"key": "church_growing", "name": "Growing Church", "term": "monthly"}
    assert out["ends_on"] == "2026-12-15T17:00:00Z"
    assert [r["key"] for r in out["reasons"]] == [k for k, _ in pc.REASONS]
    assert out["reasons"][0]["label"] == "It costs more than we can do right now"
    assert out["smaller"] == {"plan": "church_small", "name": "Small Church"}
    pause = out["pause"]
    assert pause["offered"] is True and [m["months"] for m in pause["months"]] == [1, 2, 3]
    # The pause begins when the paid period ends, never before.
    assert pause["starts_at"] == "2026-12-15T17:00:00Z" and out["pause_now"] is None
    two = pause["months"][1]
    # Two months: the Dec 15 and Jan 15 bills are skipped, Feb 15 is charged.
    assert two["skips"] == ["2026-12-15T17:00:00Z", "2027-01-15T17:00:00Z"]
    assert two["next_bill"] == "2027-02-15T17:00:00Z"
    assert two["resumes_at"] == "2027-01-16T17:00:00Z"
    assert world["posts"] == [], "reading changes nothing"


def test_only_the_owner_and_only_where_it_is_switched_on(world, monkeypatch):
    for call in (pc.cancel_options(BIZ, OTHER), pc.cancel_plan(pc.CancelBody(business_id=BIZ), OTHER),
                 pc.pause_plan(pc.PauseBody(business_id=BIZ), OTHER),
                 pc.smaller_instead(pc.CancelBody(business_id=BIZ), OTHER),
                 pc.keep_plan(pc.KeepBody(business_id=BIZ), OTHER)):
        assert _refused(world, call).status_code == 403
    monkeypatch.setenv("CANCEL_FLOW", "off")
    assert _go(world, pc.cancel_options(BIZ, OWNER)) == {"ok": True, "open": False}
    for call in (pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER),
                 pc.pause_plan(pc.PauseBody(business_id=BIZ), OWNER),
                 pc.smaller_instead(pc.CancelBody(business_id=BIZ), OWNER)):
        assert _refused(world, call).status_code == 409
    assert world["posts"] == [] and world["alerts"] == []


def test_the_switch_defaults_to_the_platform_owners_own_church(world, monkeypatch):
    import member_asks
    monkeypatch.delenv("CANCEL_FLOW")
    assert pc.mode() == "owner" and pc.open_for(BIZ) is False
    monkeypatch.setattr(member_asks, "platform_church", lambda business_id: True)
    assert pc.open_for(BIZ) is True
    monkeypatch.setenv("CANCEL_FLOW", "sideways")
    assert pc.open_for(BIZ) is False


# ─── Cancel ──────────────────────────────────────────────────────────

def test_a_cancel_ends_at_the_period_end_with_the_reason_recorded_and_kevin_told(world):
    out = _go(world, pc.cancel_plan(
        pc.CancelBody(business_id=BIZ, reason="too_expensive", note="  The budget was\n cut in half.  "), OWNER))
    assert out == {"ok": True, "state": "ending", "ends_on": "2026-12-15T17:00:00Z"}
    first, second = world["posts"]
    assert first["cancel_at_period_end"] is True
    assert first["metadata"] == {"cancel_via": f"app:{int(END.timestamp())}", "cancel_reason": "too_expensive"}
    # Stripe's own record of why, which the win-back note reads.
    assert second == {"cancellation_details": {"feedback": "too_expensive",
                                               "comment": "The budget was cut in half."}}
    assert world["applied"] == [(BIZ, True, False)], "the row shows it at once"
    (path, row, prefer), = world["rows"]
    assert path == "/plan_cancellations?on_conflict=subscription_id,outcome,ends_at"
    assert prefer == "resolution=merge-duplicates,return=representation"
    assert row["outcome"] == "cancel" and row["source"] == "app" and row["by_user"] == "owner-1"
    assert row["reason"] == "too_expensive" and row["note"] == "The budget was cut in half."
    assert row["business_name"] == "First Light Church" and row["plan"] == "church_growing"
    assert row["term"] == "monthly" and row["ends_at"] == "2026-12-15T17:00:00Z"
    (alert,) = world["alerts"]
    assert alert["source"] == "customers" and alert["kind"] == "plan_cancel" and alert["level"] == "warn"
    assert alert["key"] == "plan_cancel:sub_1:2026-12-15"
    assert alert["title"] == "First Light Church is cancelling"
    assert "Growing Church plan, monthly" in alert["body"] and "ends Dec 15" in alert["body"]
    assert "Why: It costs more than we can do right now. “The budget was cut in half.”" in alert["body"]
    assert len(alert["body"]) <= 220


def test_the_owner_gets_one_email_saying_what_was_set_and_how_to_take_it_back(world):
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER))
    (key, mail), = world["sent"].items()
    assert key == f"business/{BIZ}/plan_cancel/2026-12-15"
    assert mail["subject"] == "First Light Church's plan is set to end on Tuesday, December 15"
    body = mail["body"]
    assert "You won't be charged again" in body and "nothing is deleted" in body
    assert "Your Data" in body and "?settings=billing" in body and "If this wasn't you" in body


def test_the_reason_is_optional_and_only_a_known_one_is_kept(world):
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="<script>", note="   "), OWNER))
    assert len(world["posts"]) == 1, "no reason: nothing written to Stripe's details"
    row = world["rows"][0][1]
    assert row["reason"] is None and row["note"] is None
    assert "No reason given." in world["alerts"][0]["body"]


def test_cancelling_twice_changes_stripe_once_and_keeps_the_newer_reason(world):
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER))
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="unused"), OWNER))
    assert [("cancel_at_period_end" in p) for p in world["posts"]] == [True, False]
    assert world["rows"][-1][1]["reason"] == "unused"
    assert len(world["sent"]) == 1, "one email per cancel"


def test_stripe_refusing_changes_nothing_and_says_so(world):
    world["stripe_ok"] = False
    err = _refused(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="unused"), OWNER))
    assert err.status_code == 502 and "nothing has changed" in err.detail
    assert world["rows"] == [] and world["alerts"] == [] and world["sent"] == {}


def test_no_plan_an_ended_plan_and_a_sample_church(world):
    world["biz"] = _biz(stripe_subscription_id=None)
    assert _refused(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER)).status_code == 409
    world["biz"] = _biz()
    world["sub"] = _sub(status="canceled")
    assert "already ended" in _refused(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER)).detail
    world["sub"] = _sub()
    world["biz"] = _biz(is_sample=True)
    assert _refused(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ), OWNER)).status_code == 409
    assert world["posts"] == []


def test_the_table_not_applied_yet_still_cancels_and_still_tells_kevin(world):
    world["table"] = False
    out = _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="unused"), OWNER))
    assert out["state"] == "ending" and len(world["alerts"]) == 1 and len(world["sent"]) == 1


# ─── Pause ───────────────────────────────────────────────────────────

def test_a_pause_is_recorded_first_then_stripe_stops_the_bills(world):
    out = _go(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=2, reason="too_expensive"), OWNER))
    resumes = datetime(2027, 1, 16, 17, 0, tzinfo=timezone.utc)
    # Paid to Dec 15, so everything works until then: the pause is "scheduled".
    assert out == {"ok": True, "state": "scheduled", "starts_at": "2026-12-15T17:00:00Z",
                   "paused_until": "2027-02-15T17:00:00Z", "next_bill": "2027-02-15T17:00:00Z",
                   "skips": ["2026-12-15T17:00:00Z", "2027-01-15T17:00:00Z"]}
    assert world["order"] == ["pause_row", "stripe"], "a pause nobody recorded would be free months"
    # The read-only window is exactly the two unpaid months.
    assert world["pause_row"] == {"business_id": BIZ, "starts_at": "2026-12-15T17:00:00+00:00",
                                  "until": "2027-02-15T17:00:00+00:00", "months": 2, "by": "owner"}
    (form,) = world["posts"]
    assert form["pause_collection"] == {"behavior": "void", "resumes_at": int(resumes.timestamp())}
    assert form["cancel_at_period_end"] is False
    assert form["metadata"]["last_pause_at"] == str(int(NOW.timestamp()))
    row = world["rows"][0][1]
    assert row["outcome"] == "pause" and row["months"] == 2 and row["ends_at"] == "2027-02-15T17:00:00Z"
    (alert,) = world["alerts"]
    assert alert["title"] == "First Light Church paused for 2 months"
    assert "Read-only until billing starts again Feb 15; giving stays on." in alert["body"]
    assert alert["level"] == "info"
    mail = world["sent"][f"business/{BIZ}/plan_pause/2027-02-15"]
    assert mail["subject"] == "First Light Church's plan is paused until Monday, February 15"
    body = mail["body"]
    assert "paused for 2 months from Tuesday, December 15" in body
    assert "starts again by itself on Monday, February 15" in body
    # What still works, and what waits, said plainly.
    assert "giving keeps working" in body and "your website stays up" in body
    assert "your church team can still look at everything and download it" in body
    assert "Chief, texts and emails, adding or changing anything, kids check-in" in body
    assert "Resume any time" in body and "?settings=billing" in body


def test_a_pause_that_cannot_be_recorded_is_not_started(world):
    world["table"] = False
    err = _refused(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=1), OWNER))
    assert err.status_code == 503 and "being switched on" in err.detail
    assert world["posts"] == [] and world["alerts"] == [], "Stripe was never asked"


def test_stripe_refusing_the_pause_takes_the_record_back(world):
    world["post_status"] = 500
    err = _refused(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=1), OWNER))
    assert err.status_code == 502 and "nothing has changed" in err.detail
    assert world["pause_row"] is None and world["ended"] == ["not_started"]
    assert world["alerts"] == [] and world["sent"] == {}


def test_a_pause_is_only_for_a_paid_up_monthly_plan_once_a_year(world, monkeypatch):
    def offer(sub):
        return pc.pause_offer(sub, NOW)
    assert offer(_sub("price_growing_year")) == {"offered": False, "why_not": "not_monthly",
                                                 "starts_at": None, "months": []}
    assert offer(_sub(status="past_due"))["why_not"] == "not_paid_up"
    assert offer(_sub(pause_collection={"behavior": "void"}))["why_not"] == "already_paused"
    recent = str(int((NOW - timedelta(days=200)).timestamp()))
    assert offer(_sub(metadata={"last_pause_at": recent}))["why_not"] == "paused_this_year"
    long_ago = str(int((NOW - timedelta(days=366)).timestamp()))
    assert offer(_sub(metadata={"last_pause_at": long_ago}))["offered"] is True
    monkeypatch.setenv("PLAN_PAUSE_MAX_MONTHS", "1")
    assert [m["months"] for m in offer(_sub())["months"]] == [1]
    monkeypatch.setenv("PLAN_PAUSE_MAX_MONTHS", "0")
    assert offer(_sub())["why_not"] == "not_offered"
    monkeypatch.setenv("PLAN_PAUSE_MAX_MONTHS", "12")
    assert len(offer(_sub())["months"]) == 3, "never longer than three months"
    # The route refuses in the same words the offer gave.
    monkeypatch.delenv("PLAN_PAUSE_MAX_MONTHS")
    world["sub"] = _sub("price_growing_year")
    err = _refused(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=1), OWNER))
    assert err.status_code == 409 and "paid monthly" in err.detail and world["posts"] == []


def test_the_month_end_is_held_when_a_month_is_shorter():
    jan31 = datetime(2027, 1, 31, 12, 0, tzinfo=timezone.utc)
    assert pc.add_months(jan31, 1) == datetime(2027, 2, 28, 12, 0, tzinfo=timezone.utc)
    assert pc.add_months(jan31, 12) == datetime(2028, 1, 31, 12, 0, tzinfo=timezone.utc)
    assert pc.add_months(datetime(2026, 12, 15, tzinfo=timezone.utc), 2).month == 2


# ─── A smaller plan ──────────────────────────────────────────────────

def test_a_smaller_plan_goes_through_the_billing_pages_own_switch(world):
    out = _go(world, pc.smaller_instead(pc.CancelBody(business_id=BIZ, reason="too_expensive"), OWNER))
    assert out == {"ok": True, "state": "active", "plan": "church_small", "plan_name": "Small Church"}
    assert world["switched"] == ["church_small"]
    row = world["rows"][0][1]
    assert row["outcome"] == "smaller" and row["plan"] == "church_small" and row["reason"] == "too_expensive"
    (alert,) = world["alerts"]
    assert alert["title"] == "First Light Church moved to a smaller plan"
    assert "Small Church plan" in alert["body"] and world["sent"] == {}


def test_no_smaller_plan_at_the_bottom_or_without_its_price(world, monkeypatch):
    assert pc.smaller_plan("church_small") is None and pc.smaller_plan("starter") is None
    assert pc.smaller_plan("church_large") == "church_established"
    assert pc.smaller_plan("practice") == "professional" and pc.smaller_plan("cs_both") is None
    world["sub"] = _sub("price_small")
    assert _refused(world, pc.smaller_instead(pc.CancelBody(business_id=BIZ), OWNER)).status_code == 409
    # A plan with no price set would fall back to the default price.
    world["sub"] = _sub()
    monkeypatch.delenv("STRIPE_PRICE_ID_CHURCH_SMALL")
    err = _refused(world, pc.smaller_instead(pc.CancelBody(business_id=BIZ), OWNER))
    assert err.status_code == 409 and world["switched"] == []


# ─── Taking it back ──────────────────────────────────────────────────

def test_keeping_the_plan_takes_a_cancel_or_a_pause_back(world, monkeypatch):
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="unused"), OWNER))
    world["alerts"].clear()
    # Staying is never refused, whatever the switch says.
    monkeypatch.setenv("CANCEL_FLOW", "off")
    out = _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert out == {"ok": True, "state": "active", "changed": True, "charged_today": False}
    form = world["posts"][-1]
    assert form["cancel_at_period_end"] is False and form["metadata"]["cancel_via"] == ""
    assert "billing_cycle_anchor" not in form, "a cancel taken back charges nothing"
    (path, body), = world["patches"]
    assert "outcome=in.(cancel,pause)" in path and "undone_at=is.null" in path and body["undone_at"]
    assert world["alerts"][0]["title"] == "First Light Church is staying"
    assert len(world["rows"]) == 1, "staying is not an outcome in the table"
    # Nothing to take back: nothing changes.
    posts = len(world["posts"])
    assert _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))["changed"] is False
    assert len(world["posts"]) == posts
    # A pause is cleared with an empty value, Stripe's way to unset it.
    world["sub"] = _sub(pause_collection={"behavior": "void", "resumes_at": 1})
    _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert world["posts"][-1]["pause_collection"] == ""
    flat = {}
    sb._flatten(flat, "pause_collection", "")
    assert flat == {"pause_collection": ""}


def _paused_row(starts, until, months=2, by="owner"):
    return {"business_id": BIZ, "starts_at": starts.isoformat(), "until": until.isoformat(),
            "months": months, "by": by}


def test_resume_now_inside_the_pause_bills_at_once_and_only_if_the_card_takes_it(world):
    world["sub"] = _sub(pause_collection={"behavior": "void", "resumes_at": 1})
    world["pause_row"] = _paused_row(NOW - timedelta(days=10), NOW + timedelta(days=50))
    # The card refuses: nothing changes, and the church is told why.
    world["post_status"] = 402
    err = _refused(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert err.status_code == 402 and "still paused" in err.detail
    assert world["pause_row"] is not None and world["ended"] == []
    # The card takes it: the pause comes off, billing restarts today.
    world["post_status"] = None
    out = _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert out == {"ok": True, "state": "active", "changed": True, "charged_today": True}
    form = world["posts"][-1]
    assert form["pause_collection"] == "" and form["billing_cycle_anchor"] == "now"
    assert form["proration_behavior"] == "none" and form["payment_behavior"] == "error_if_incomplete"
    assert world["pause_row"] is None and world["ended"] == ["resumed"]
    assert world["alerts"][-1]["title"] == "First Light Church is staying"


def test_the_window_still_holds_after_stripe_lifts_its_own_pause(world):
    """Stripe's pause ends a day after the last skipped bill; the church is
    read-only until the next bill is due. Resuming in between still bills."""
    world["sub"] = _sub()                                             # pause_collection already gone
    world["pause_row"] = _paused_row(NOW - timedelta(days=40), NOW + timedelta(days=5))
    out = _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert out["charged_today"] is True and world["posts"][-1]["billing_cycle_anchor"] == "now"


def test_a_pause_taken_back_before_it_starts_charges_nothing(world):
    _go(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=1), OWNER))
    out = _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert out == {"ok": True, "state": "active", "changed": True, "charged_today": False}
    form = world["posts"][-1]
    assert form["pause_collection"] == "" and "billing_cycle_anchor" not in form
    assert world["ended"] == ["taken_back"]


def test_the_screen_is_told_where_a_pause_stands(world):
    world["pause_row"] = _paused_row(NOW - timedelta(days=1), datetime(2027, 2, 15, 17, 0, tzinfo=timezone.utc))
    now = _go(world, pc.cancel_options(BIZ, OWNER))["pause_now"]
    assert now["state"] == "paused" and now["until"] == "2027-02-15T17:00:00Z"
    assert now["message"] == ("Your plan is paused until Monday, February 15. "
                              "Resume now to turn everything back on.")


# ─── Kevin's own pause and resume, in Mission Control ────────────────

def test_kevin_can_pause_and_resume_a_church_from_mission_control(world, monkeypatch):
    monkeypatch.setenv("CANCEL_FLOW", "off")                          # his door isn't the church's switch
    recent = str(int((NOW - timedelta(days=30)).timestamp()))
    world["sub"] = _sub(metadata={"last_pause_at": recent})           # nor the once-a-year limit
    out = _go(world, pc.platform_pause(pc.PlatformPauseBody(business_id=BIZ, months=3), owner=OWNER))
    assert out["state"] == "scheduled" and out["paused_until"] == "2027-03-15T17:00:00Z"
    assert world["pause_row"]["by"] == "platform" and world["pause_row"]["months"] == 3
    assert world["rows"][0][1]["source"] == "platform", "Kevin's act, not the church's"
    out = _go(world, pc.platform_resume(pc.KeepBody(business_id=BIZ), owner=OWNER))
    assert out["changed"] is True and world["pause_row"] is None
    # A yearly plan still can't be paused: one voided bill would be a whole year.
    world["sub"] = _sub("price_growing_year")
    err = _refused(world, pc.platform_pause(pc.PlatformPauseBody(business_id=BIZ), owner=OWNER))
    assert err.status_code == 409 and "paid monthly" in err.detail
    from lead_admin import require_owner
    assert any(d.dependency is require_owner for d in pc.platform_router.dependencies)


# ─── Every other door: the webhook ───────────────────────────────────

def _event(etype="customer.subscription.updated", prev=None, **obj):
    return {"id": "evt_1", "type": etype,
            "data": {"object": {"id": "sub_1", **obj}, "previous_attributes": prev or {}}}


def _hook(world, event):
    return asyncio.run(pc.on_subscription_event(event, world["sub"], BIZ))


def test_a_cancel_made_in_the_portal_is_recorded_and_kevin_told(world):
    world["sub"] = _sub(cancel_at_period_end=True, cancel_at=int(END.timestamp()),
                        cancellation_details={"feedback": "switched_service", "comment": None})
    out = _hook(world, _event(prev={"cancel_at_period_end": False}, cancel_at_period_end=True))
    assert out == "cancel"
    (path, row, prefer), = world["rows"]
    assert row["source"] == "portal" and row["reason"] == "switched_service"
    assert prefer == "resolution=ignore-duplicates,return=representation", "never over the app's own row"
    assert world["alerts"][0]["key"] == "plan_cancel:sub_1:2026-12-15"
    assert "Why: We're going with something else." in world["alerts"][0]["body"]
    assert f"business/{BIZ}/plan_cancel/2026-12-15" in world["sent"]


def test_a_cancel_made_in_the_app_is_not_told_twice_by_its_own_webhook(world):
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="unused"), OWNER))
    out = _hook(world, _event(prev={"cancel_at_period_end": False}, cancel_at_period_end=True))
    assert out == "made_here" and len(world["alerts"]) == 1 and len(world["rows"]) == 1


def test_a_reason_the_portal_sends_a_moment_later_is_a_second_short_alert(world):
    world["sub"] = _sub(cancel_at_period_end=True, cancel_at=int(END.timestamp()))
    _hook(world, _event(prev={"cancel_at_period_end": False}, cancel_at_period_end=True))
    assert "No reason given." in world["alerts"][0]["body"]
    world["sub"]["cancellation_details"] = {"feedback": "too_complex", "comment": "Too many screens."}
    out = _hook(world, _event(prev={"cancellation_details": {"feedback": None, "comment": None}},
                              cancel_at_period_end=True))
    assert out == "reason"
    (path, body), = world["patches"]
    assert "reason=is.null" in path and body == {"reason": "too_complex", "note": "Too many screens."}
    second = world["alerts"][1]
    assert second["key"] == "plan_reason:sub_1:2026-12-15" and second["kind"] == "plan_reason"
    assert second["title"] == "Why First Light Church is cancelling"
    assert second["body"] == "It was hard to learn or set up. “Too many screens.”."


def test_a_cancel_taken_back_in_the_portal_is_marked_and_told(world):
    world["sub"] = _sub()
    out = _hook(world, _event(prev={"cancel_at_period_end": True}, cancel_at_period_end=False))
    assert out == "keep" and world["patches"] and world["alerts"][0]["title"] == "First Light Church is staying"
    assert world["rows"] == []


def test_the_plan_ending_tells_kevin_why_it_ended(world):
    ended = int((END + timedelta(seconds=5)).timestamp())
    world["sub"] = _sub(status="canceled", ended_at=ended,
                        cancellation_details={"reason": "payment_failed", "feedback": None, "comment": None})
    assert _hook(world, _event("customer.subscription.deleted", status="canceled")) == "ended"
    row = world["rows"][0][1]
    assert row["outcome"] == "ended" and row["source"] == "stripe"
    (alert,) = world["alerts"]
    assert alert["title"] == "First Light Church's plan ended" and alert["key"] == "plan_ended:sub_1"
    assert "The card kept failing and Stripe ended it." in alert["body"]
    assert world["sent"] == {}, "no email here: the failed-card and win-back notes own those"
    assert world["ended"] == ["plan_ended"], "a plan that ends closes its pause"


def test_ordinary_subscription_events_a_sample_and_the_switch_do_nothing(world, monkeypatch):
    assert _hook(world, _event(prev={"items": {}}, status="active")) == "nothing"       # a plan change
    assert _hook(world, _event("customer.subscription.created")) == "nothing"
    world["biz"] = _biz(is_sample=True)
    world["sub"] = _sub(cancel_at_period_end=True)
    assert _hook(world, _event(prev={"cancel_at_period_end": False}, cancel_at_period_end=True)) == "sample"
    world["biz"] = _biz()
    monkeypatch.setenv("PLAN_CANCEL_NOTICE", "off")
    assert _hook(world, _event(prev={"cancel_at_period_end": False}, cancel_at_period_end=True)) == "off"
    assert world["alerts"] == [] and world["rows"] == []


def test_the_webhook_hands_subscription_events_over_once(world):
    src = inspect.getsource(sb.stripe_webhook)
    branch = src[:src.index('elif event_type == "invoice.payment_failed"')]
    assert "plan_cancel.schedule(event, current or obj, business_id)" in branch
    assert "_event_recorded" in branch, "a redelivered event is skipped"


# ─── The win-back note still goes ────────────────────────────────────

def test_a_plan_cancelled_here_still_gets_its_win_back_note_without_the_question(world):
    import church_win_back as wb
    _go(world, pc.cancel_plan(pc.CancelBody(business_id=BIZ, reason="too_expensive"), OWNER))
    ended = END + timedelta(seconds=5)
    # At the period end Stripe ends it as cancellation_requested, with the details we wrote.
    sub = {**world["sub"], "status": "canceled", "ended_at": int(ended.timestamp()),
           "cancellation_details": {**world["sub"]["cancellation_details"], "reason": "cancellation_requested"}}
    assert wb.due(sub, ended + timedelta(days=30, hours=1)) is not None
    assert sub["cancellation_details"]["feedback"] == "too_expensive", "so the note doesn't ask again"


# ─── Mission Control ─────────────────────────────────────────────────

def test_mission_control_reads_the_reasons(world, monkeypatch):
    import sb_clients
    rows = [{"id": "1", "outcome": "cancel", "reason": "too_expensive", "plan": "church_growing", "undone_at": None},
            {"id": "2", "outcome": "pause", "reason": "too_expensive", "plan": "church_small", "undone_at": None},
            {"id": "3", "outcome": "cancel", "reason": None, "plan": "professional", "undone_at": None},
            {"id": "4", "outcome": "cancel", "reason": "unused", "plan": None, "undone_at": "2026-12-02T00:00:00Z"},
            {"id": "5", "outcome": "ended", "reason": "unused", "plan": None, "undone_at": None}]
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [dict(r) for r in rows])
    out = asyncio.run(pc.cancellations())
    assert out["applied"] is True and len(out["rows"]) == 5
    assert out["rows"][0]["plan_name"] == "Growing Church"
    assert out["rows"][0]["reason_label"] == "It costs more than we can do right now"
    # A cancel taken back and a plan's final end aren't counted twice.
    assert out["reasons"] == [
        {"key": "too_expensive", "label": "It costs more than we can do right now", "count": 2},
        {"key": "none", "label": "No reason given", "count": 1}]
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: None)
    out = asyncio.run(pc.cancellations())
    assert out["applied"] is False and out["rows"] == [] and out["migration"] == pc.MIGRATION


def test_the_list_is_the_platform_owners_only_and_the_table_is_server_only():
    from lead_admin import require_owner
    assert any(d.dependency is require_owner for d in pc.platform_router.dependencies)
    sql = (ROOT / pc.MIGRATION).read_text(encoding="utf-8").lower()
    assert "enable row level security" in sql and "create policy" not in sql
    assert "revoke all on public.plan_cancellations from public, anon, authenticated" in sql
    statements = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    reasons_table = statements[statements.index("public.plan_cancellations ("):statements.index("plan_cancellations_once")]
    assert "references" not in reasons_table, "the reason outlives the church's row"
    assert "plan_cancellations (subscription_id, outcome, ends_at)" in sql
    for outcome in ("cancel", "pause", "smaller", "ended"):
        assert f"'{outcome}'" in sql


# ─── The words ───────────────────────────────────────────────────────

def test_every_word_a_church_reads_keeps_the_house_voice():
    import brand_voice
    texts = [label for _, label in pc.REASONS]
    for kind in ("cancel", "pause"):
        for church in (True, False):
            texts += list(pc.owner_words(kind, name="First Light Church", church=church, when=END, months=2))
    for text in texts:
        assert not [p for p, _ in brand_voice.AVOID if re.search(p, text, re.I)], text
        assert "—" not in text
    business = pc.owner_words("cancel", name="Bright Path Coaching", church=False, when=END)[1]
    assert "your team" in business and "church" not in business.lower()


def test_the_routes_are_mounted():
    src = (ROOT / "kmj_intake_automation.py").read_text(encoding="utf-8")
    assert "app.include_router(plan_cancel_router)" in src
    assert "app.include_router(plan_cancel_platform_router)" in src
    paths = {r.path for r in pc.router.routes}
    assert paths == {"/billing/cancel/options", "/billing/cancel", "/billing/cancel/pause",
                     "/billing/cancel/smaller", "/billing/cancel/keep"}
    assert {r.path for r in pc.platform_router.routes} == {
        "/platform/billing/cancellations", "/platform/billing/pause", "/platform/billing/resume"}


def test_a_write_that_lands_is_a_yes_and_an_empty_answer_is_a_no(world):
    """sb_clients answers None for an empty body, and None is how it says a
    write failed: so the record asks for its row back, never return=minimal."""
    kw = dict(business_id=BIZ, business_name="First Light Church", sub=_sub(), effective=END)
    assert pc.record("cancel", **kw) is True
    assert pc.record("cancel", source="portal", **kw) is True, "[] (already there) is still a yes"
    assert all("return=representation" in prefer for _, _, prefer in world["rows"])
    world["table"] = False
    assert pc.record("cancel", **kw) is False


# ─── M-12 review: a timeout never leaves the row and the bills disagreeing ───

def test_a_timeout_before_stripe_paused_leaves_no_pause_row(world):
    """Billed AND locked is the case to prevent: the row must not outlive a
    pause Stripe never made."""
    world["timeout"] = "before"
    err = _refused(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=2), OWNER))
    assert err.status_code == 502 and "nothing has changed" in err.detail
    assert world["pause_row"] is None and world["ended"] == ["not_started"]
    assert world["sub"]["pause_collection"] is None and world["alerts"] == []


def test_a_timeout_after_stripe_paused_keeps_the_pause(world):
    world["timeout"] = "after"
    out = _go(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=2), OWNER))
    assert out["state"] == "scheduled" and world["pause_row"] is not None and world["ended"] == []
    assert world["sub"]["pause_collection"]["behavior"] == "void"
    assert world["alerts"][0]["title"] == "First Light Church paused for 2 months"


def test_when_stripe_answers_nothing_at_all_the_church_is_left_unlocked_and_kevin_looks(world):
    world["timeout"] = "after"
    world["get_fails_after"] = 1                       # the first read works; the re-read doesn't
    err = _refused(world, pc.pause_plan(pc.PauseBody(business_id=BIZ, months=1), OWNER))
    assert err.status_code == 502
    assert world["pause_row"] is None and world["ended"] == ["not_started"]
    while world["later"]:                              # the alert runs in the background
        asyncio.run(world["later"].pop(0))
    (alert,) = world["alerts"]
    assert alert["kind"] == "plan_pause_unconfirmed" and alert["title"].startswith("Check Stripe: First Light Church")


def test_resume_that_charged_but_timed_out_still_unlocks_the_church(world):
    """Paid but still locked is the reverse case."""
    world["sub"] = _sub(pause_collection={"behavior": "void", "resumes_at": 1})
    world["pause_row"] = _paused_row(NOW - timedelta(days=10), NOW + timedelta(days=50))
    world["timeout"] = "after"
    out = _go(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert out["charged_today"] is True and world["pause_row"] is None and world["ended"] == ["resumed"]


def test_resume_that_timed_out_before_stripe_acted_changes_nothing(world):
    world["sub"] = _sub(pause_collection={"behavior": "void", "resumes_at": 1})
    world["pause_row"] = _paused_row(NOW - timedelta(days=10), NOW + timedelta(days=50))
    world["timeout"] = "before"
    err = _refused(world, pc.keep_plan(pc.KeepBody(business_id=BIZ), OWNER))
    assert err.status_code == 502 and world["pause_row"] is not None and world["ended"] == []


# ─── M-12 review: short months, a pause lifted in Stripe, a cancel taken back by pausing ───

def test_a_plan_billed_on_the_31st_skips_the_bills_stripe_will_really_send(world):
    feb28 = datetime(2027, 2, 28, 17, 0, tzinfo=timezone.utc)
    sub = _sub(billing_cycle_anchor=int(datetime(2027, 1, 31, 17, 0, tzinfo=timezone.utc).timestamp()))
    sub["items"]["data"][0]["current_period_end"] = int(feb28.timestamp())
    two = pc.pause_offer(sub, NOW)["months"][1]
    assert two["skips"] == ["2027-02-28T17:00:00Z", "2027-03-31T17:00:00Z"], "Mar 31, not Mar 28"
    assert two["next_bill"] == "2027-04-30T17:00:00Z" and two["resumes_at"] == "2027-04-01T17:00:00Z"
    assert pc.add_months(feb28, 1) == datetime(2027, 3, 28, 17, 0, tzinfo=timezone.utc)
    assert pc.add_months(feb28, 1, 31) == datetime(2027, 3, 31, 17, 0, tzinfo=timezone.utc)


def test_a_pause_lifted_early_in_stripe_unlocks_the_church(world):
    world["sub"] = _sub()                                             # pause_collection gone
    world["pause_row"] = _paused_row(NOW + timedelta(days=14), NOW + timedelta(days=75))
    out = _hook(world, _event(prev={"pause_collection": {"behavior": "void"}}, pause_collection=None))
    assert out == "pause_lifted" and world["pause_row"] is None and world["ended"] == ["lifted_in_stripe"]
    assert world["alerts"][0]["title"] == "First Light Church is staying"


def test_stripes_own_end_of_pause_leaves_the_church_read_only_until_its_next_bill(world):
    world["sub"] = _sub()
    # Two months from 40 days ago: Stripe lifts its pause a day after the
    # second skipped bill, and the church is read-only until the third.
    world["pause_row"] = _paused_row(NOW - timedelta(days=40), NOW + timedelta(days=20))
    out = _hook(world, _event(prev={"pause_collection": {"behavior": "void"}}, pause_collection=None))
    assert out == "nothing" and world["pause_row"] is not None and world["ended"] == []


def test_a_cancel_taken_back_by_pausing_is_not_called_staying(world):
    world["sub"] = _sub(pause_collection={"behavior": "void", "resumes_at": 1})
    out = _hook(world, _event(prev={"cancel_at_period_end": True}, cancel_at_period_end=False))
    assert out == "paused_instead" and world["alerts"] == []
    (path, body), = world["patches"]
    assert "outcome=in.(cancel)" in path, "the new pause row is never marked undone"
