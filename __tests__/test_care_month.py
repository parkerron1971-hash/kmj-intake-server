"""A month on us, for a church in a hard season (care_month.py).

Kevin, 2026-11-30: 12 or more paid months, in good standing, no care month
in the last twelve: automatic, one tap, a one-time 100%-off coupon on the
next bill with everything working. 6 to 11 months: a person on the team
decides. Under 6: the note goes to the team. Every care month is logged.
Names, ids and amounts are made up."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

import care_month as cm
import stripe_billing as sb
from auth_supabase import AuthedUser
from support_staff import SupportUser

ROOT = Path(__file__).resolve().parent.parent
BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
OWNER = AuthedUser(id="owner-1", email="pastor@example.org", role="authenticated")
OTHER = AuthedUser(id="someone-else", email="other@example.org", role="authenticated")
STAFF = SupportUser(id="staff-1", email="team@example.org", role="staff", person={"id": "p1"})
NOW = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)
BILL = datetime(2026, 12, 15, 17, 0, tzinfo=timezone.utc)            # the next bill, a Tuesday
FIRST = datetime(2025, 3, 15, 17, 0, tzinfo=timezone.utc)


def _invoices(n, first=FIRST):
    """n paid monthly plan bills, plus the things that don't count."""
    out = [{"id": f"in_{i}", "amount_paid": 12300, "created": int((first + timedelta(days=30 * i)).timestamp()),
            "billing_reason": "subscription_create" if i == 0 else "subscription_cycle"} for i in range(n)]
    out.append({"id": "in_upgrade", "amount_paid": 4000, "created": int(NOW.timestamp()),
                "billing_reason": "subscription_update"})
    out.append({"id": "in_free", "amount_paid": 0, "created": int(NOW.timestamp()),
                "billing_reason": "subscription_cycle"})
    return out


def _sub(price="price_growing", **k):
    interval = "year" if price.endswith("_year") else "month"
    return {"id": "sub_1", "status": "active", "customer": "cus_1", "pause_collection": None,
            "cancel_at_period_end": False, "discounts": [], "metadata": {},
            "items": {"data": [{"id": "si_1", "quantity": 1, "current_period_end": int(BILL.timestamp()),
                                "price": {"id": price, "unit_amount": 19900,
                                          "recurring": {"interval": interval, "interval_count": 1}}}]},
            **k}


def _biz(**k):
    return {"id": BIZ, "name": "First Light Church", "type": "church", "owner_id": "owner-1",
            "is_sample": False, "subscription_status": "active", "stripe_subscription_id": "sub_1",
            "stripe_customer_id": "cus_1", "cancel_at_period_end": False, **k}


@pytest.fixture
def world(monkeypatch):
    w = {"sub": _sub(), "biz": _biz(), "invoices": _invoices(14), "log": [], "posts": [], "tickets": [],
         "alerts": [], "sent": {}, "later": [], "coupon": False, "table": True, "preview": {"amount_due": 21400},
         "stripe_refuses": False}

    async def stripe_get(path, params):
        if path == "/subscriptions/sub_1":
            return w["sub"]
        if path == "/invoices":
            assert ("customer", "cus_1") in params and ("status", "paid") in params
            return {"data": w["invoices"]}
        if path.startswith("/coupons/"):
            if not w["coupon"]:
                raise HTTPException(404, "no such coupon")
            return {"id": path.rsplit("/", 1)[1]}
        raise AssertionError(path)

    async def stripe_post(path, form):
        if path == "/invoices/create_preview":
            if w["preview"] is None:
                raise HTTPException(500, "Stripe error")
            return w["preview"]
        if w["stripe_refuses"]:
            raise HTTPException(500, "Stripe error")
        w["posts"].append((path, form))
        if path == "/coupons":
            w["coupon"] = True
        return {"id": "ok"}

    async def load(business_id):
        return w["biz"]

    def get(path, **k):
        if not w["table"]:
            return None
        if path.startswith("/care_months"):
            rows = sorted(w["log"], key=lambda r: r["granted_at"], reverse=True)
            if "business_id=eq." in path:
                rows = [r for r in rows if r["business_id"] in path]
            m = re.search(r"granted_at=gte\.([^&]+)", path)
            if m:
                rows = [r for r in rows if r["granted_at"] >= m.group(1).replace("%3A", ":")]
            return [dict(r) for r in rows]
        if path.startswith("/businesses"):
            return [w["biz"]] if w["biz"] else []
        raise AssertionError(path)

    def post(path, body, prefer=None, **k):
        if path.startswith("/support_tickets"):
            w["tickets"].append(dict(body))
            return [body]
        if not w["table"]:
            return None
        assert path == "/care_months?on_conflict=business_id,bill_date"
        assert prefer == "resolution=ignore-duplicates,return=representation"
        if any(r["business_id"] == body["business_id"] and r["bill_date"] == body["bill_date"] for r in w["log"]):
            return []
        w["log"].append(dict(body))
        return [body]

    def delete(path):
        w["log"][:] = [r for r in w["log"] if not (r["business_id"] in path and r["bill_date"] in path)]
        return True

    async def raise_alert(c, **k):
        w["alerts"].append(k)
        return "pushed"

    async def owner_email(owner_id):
        return "pastor@example.org"

    async def send_once(key, payload):
        w["sent"][key] = payload
        return {"id": "em"}

    import dev_alerts
    import feature_gates
    import lifecycle_delivery
    import lifecycle_emails
    import member_asks
    import sb_clients
    import support_staff
    monkeypatch.setattr(sb, "_stripe_get", stripe_get)
    monkeypatch.setattr(sb, "_stripe_post", stripe_post)
    monkeypatch.setattr(sb, "_load_business", load)
    monkeypatch.setattr(feature_gates, "price_to_plan",
                        lambda: {"price_growing": "church_growing", "price_growing_year": "church_growing"})
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", post)
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", delete)
    monkeypatch.setattr(dev_alerts, "raise_alert", raise_alert)
    monkeypatch.setattr(lifecycle_emails, "_owner_email", owner_email)
    monkeypatch.setattr(lifecycle_emails, "_is_church", lambda b: b.get("type") == "church")
    monkeypatch.setattr(lifecycle_delivery, "send_once", send_once)
    monkeypatch.setattr(member_asks, "platform_church", lambda business_id: False)
    monkeypatch.setattr(support_staff, "role_of", lambda who: getattr(who, "role", None))
    monkeypatch.setattr(cm, "_later", lambda coro: w["later"].append(coro))
    monkeypatch.setattr(cm, "_now", lambda: NOW)
    monkeypatch.setenv("CARE_MONTH", "on")
    for env in ("CARE_MONTH_COUPON_ID", "LIFECYCLE_EMAILS"):
        monkeypatch.delenv(env, raising=False)
    return w


def _go(world, coro):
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


def _accept(world, user=OWNER):
    return _go(world, cm.care_accept(cm.CareBody(business_id=BIZ), user))


# ─── The rule ────────────────────────────────────────────────────────

def test_the_whole_rule_in_one_place():
    ok = dict(monthly=True, good_standing=True, used_recently=False)
    assert cm.tier_for(months=12, **ok) == "auto" and cm.tier_for(months=40, **ok) == "auto"
    assert cm.tier_for(months=11, **ok) == "ask" and cm.tier_for(months=6, **ok) == "ask"
    assert cm.tier_for(months=5, **ok) == "tell" and cm.tier_for(months=0, **ok) == "tell"
    assert cm.tier_for(months=30, monthly=True, good_standing=True, used_recently=True) == "used"
    # A yearly plan or one not in good standing writes to the team instead.
    assert cm.tier_for(months=30, monthly=False, good_standing=True, used_recently=False) == "tell"
    assert cm.tier_for(months=30, monthly=True, good_standing=False, used_recently=False) == "tell"


def test_only_plan_bills_with_money_on_them_count_as_paid_months():
    got = cm.paid_months(_invoices(14))
    assert got["months"] == 14 and got["since"] == FIRST, "an upgrade and a $0 bill don't count"
    assert cm.paid_months([]) == {"months": 0, "since": None}


# ─── 12 or more paid months: automatic ───────────────────────────────

def test_a_church_of_twelve_months_is_told_its_next_month_is_on_us(world):
    out = _go(world, cm.care_options(BIZ, OWNER))
    assert out["tier"] == "auto" and out["paid_months"] == 14
    assert out["message"] == ("You've been with us since March 2025. Your next month is on us, with "
                              "everything working. No forms, no catch.")
    assert out["bill_date"] == "2026-12-15T17:00:00Z"
    assert world["posts"] == [] and world["log"] == [], "reading changes nothing"


def test_one_tap_puts_a_one_time_full_coupon_on_the_next_bill(world):
    out = _accept(world)
    assert out["applied"] is True and out["already"] is False
    assert out["message"] == ("Your next month is on us. Nothing is charged on Tuesday, December 15, "
                              "and everything keeps working.")
    made, applied = world["posts"]
    assert made == ("/coupons", {"id": "care-month", "percent_off": 100, "duration": "once",
                                 "name": "Care month"})
    path, form = applied
    assert path == "/subscriptions/sub_1" and form["discounts"] == [{"coupon": "care-month"}]
    assert form["proration_behavior"] == "none" and form["cancel_at_period_end"] is False
    assert "pause_collection" not in form and "items" not in form, "full access, and the price is untouched"


def test_every_care_month_is_logged_with_who_when_cost_and_how(world):
    _accept(world)
    (row,) = world["log"]
    assert row["business_id"] == BIZ and row["business_name"] == "First Light Church"
    assert row["bill_date"] == "2026-12-15" and row["granted_at"] == "2026-12-01T15:00:00Z"
    assert row["granted_by"] == "auto" and row["granted_by_user"] == "owner-1"
    assert row["cost_cents"] == 21400, "what that bill would have been, from Stripe's preview"
    assert row["plan"] == "church_growing" and row["paid_months"] == 14


def test_kevin_is_told_and_the_owner_gets_one_plain_email(world):
    _accept(world)
    (alert,) = world["alerts"]
    assert alert["source"] == "customers" and alert["kind"] == "care_month" and alert["level"] == "info"
    assert alert["title"] == "Care month: First Light Church"
    assert "14 paid months" in alert["body"] and "$214" in alert["body"] and "automatic" in alert["body"]
    (key, mail), = world["sent"].items()
    assert key == f"business/{BIZ}/care_month/2026-12-15"
    assert mail["subject"] == "First Light Church's next month is on us"
    assert "Nothing is charged on Tuesday, December 15" in mail["body"]
    assert "nothing is paused and nothing is switched off" in mail["body"]
    assert "carries on at its usual price" in mail["body"]


def test_a_second_tap_a_retry_or_a_second_replica_changes_nothing(world):
    _accept(world)
    posts = len(world["posts"])
    for _ in range(3):
        out = _accept(world)
        assert out["applied"] is True and out["already"] is True
    assert len(world["posts"]) == posts and len(world["log"]) == 1
    assert len(world["alerts"]) == 1 and len(world["sent"]) == 1
    # Two requests that both read "eligible" before either wrote: one claim wins.
    world["log"].clear()
    st = asyncio.run(cm.standing(world["biz"], world["sub"], NOW))
    first = _go(world, cm.grant(world["biz"], world["sub"], st, by="auto", by_user="owner-1"))
    second = _go(world, cm.grant(world["biz"], world["sub"], st, by="auto", by_user="owner-1"))
    assert (first["already"], second["already"]) == (False, True) and len(world["log"]) == 1


def test_one_care_month_in_any_twelve_months(world):
    world["log"].append({"business_id": BIZ, "bill_date": "2026-03-15",
                         "granted_at": "2026-03-01T15:00:00Z", "granted_by": "auto"})
    out = _go(world, cm.care_options(BIZ, OWNER))
    assert out["tier"] == "used" and "Your care month was March 2026" in out["message"]
    assert "A pause may help now" in out["message"]
    err = _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER))
    assert err.status_code == 409 and err.detail["tier"] == "used"
    assert world["posts"] == []
    # Thirteen months on, it is there again.
    world["log"][0]["granted_at"] = "2025-11-01T15:00:00Z"
    assert _go(world, cm.care_options(BIZ, OWNER))["tier"] == "auto"


def test_a_discount_the_plan_already_has_is_kept_beside_it(world):
    world["sub"] = _sub(discounts=["di_ministry", {"id": "di_other"}])
    world["coupon"] = True
    _accept(world)
    (path, form), = world["posts"]
    assert form["discounts"] == [{"discount": "di_ministry"}, {"discount": "di_other"},
                                 {"coupon": "care-month"}]


def test_stripe_refusing_takes_the_claim_back_so_they_can_try_again(world):
    world["stripe_refuses"] = True
    err = _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER))
    assert err.status_code == 502 and "nothing has changed" in err.detail
    assert world["log"] == [] and world["alerts"] == [] and world["sent"] == {}
    world["stripe_refuses"] = False
    assert _accept(world)["already"] is False


def test_the_cost_falls_back_to_the_plans_own_prices(world):
    world["preview"] = None
    _accept(world)
    assert world["log"][0]["cost_cents"] == 19900


# ─── Eligibility is the server's, never the screen's ─────────────────

def test_not_automatic_is_refused_whatever_the_screen_sent(world):
    for change, tier in (({"invoices": _invoices(8)}, "ask"), ({"invoices": _invoices(3)}, "tell"),
                         ({"sub": _sub("price_growing_year")}, "tell"),
                         ({"sub": _sub(status="past_due")}, "tell"),
                         ({"sub": _sub(pause_collection={"behavior": "void"})}, "tell")):
        saved = {k: world[k] for k in change}
        world.update(change)
        err = _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER))
        assert err.status_code == 409 and err.detail["tier"] == tier, change
        assert err.detail["message"].startswith("Tell us what's happening")
        world.update(saved)
    assert world["posts"] == [] and world["log"] == []


def test_only_the_owner_and_only_where_it_is_switched_on(world, monkeypatch):
    for call in (cm.care_options(BIZ, OTHER), cm.care_accept(cm.CareBody(business_id=BIZ), OTHER),
                 cm.care_tell(cm.TellBody(business_id=BIZ, note="Hard month"), OTHER)):
        assert _refused(world, call).status_code == 403
    monkeypatch.setenv("CARE_MONTH", "off")
    assert _go(world, cm.care_options(BIZ, OWNER)) == {"ok": True, "open": False}
    assert _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER)).status_code == 409
    monkeypatch.delenv("CARE_MONTH")
    assert cm.mode() == "owner" and cm.open_for(BIZ) is False
    assert world["posts"] == []


def test_a_log_that_cannot_be_read_grants_nothing(world):
    world["table"] = False
    out = _go(world, cm.care_options(BIZ, OWNER))
    assert out["tier"] == "tell", "can't tell whether one was given: nothing is automatic"
    assert _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER)).status_code == 503
    assert world["posts"] == []


def test_a_sample_church_has_no_care_month(world):
    world["biz"] = _biz(is_sample=True)
    assert _go(world, cm.care_options(BIZ, OWNER)) == {"ok": True, "open": False}
    assert _refused(world, cm.care_accept(cm.CareBody(business_id=BIZ), OWNER)).status_code == 409


# ─── Tell us what's happening ────────────────────────────────────────

def test_six_to_eleven_months_is_asked_and_the_note_reaches_the_team(world):
    world["invoices"] = _invoices(8)
    out = _go(world, cm.care_options(BIZ, OWNER))
    assert out["tier"] == "ask" and out["message"] == "Tell us what's happening, and a person on our team will write back."
    assert out["bill_date"] is None
    told = _go(world, cm.care_tell(cm.TellBody(business_id=BIZ, note="  Our roof failed and\n giving is down. "), OWNER))
    assert told == {"ok": True, "sent": True, "message": "We got it. A person on our team will write back."}
    (ticket,) = world["tickets"]
    assert ticket["business_id"] == BIZ and ticket["category"] == "billing"
    assert ticket["subject"] == "CARE: First Light Church says money is tight"
    assert "Our roof failed and giving is down." in ticket["message"] and "Paid months: 8." in ticket["message"]
    assert "A care month can be granted from Mission Control" in ticket["message"]
    assert ticket["context"] == {"kind": "care_month", "tier": "ask", "paid_months": 8,
                                 "can_grant": True, "by_user": "owner-1"}


def test_under_six_months_the_note_still_reaches_the_team_with_no_grant(world):
    world["invoices"] = _invoices(3)
    _go(world, cm.care_tell(cm.TellBody(business_id=BIZ, note="A hard month."), OWNER))
    (ticket,) = world["tickets"]
    assert ticket["context"]["can_grant"] is False and ticket["context"]["tier"] == "tell"
    assert "a pause can still be offered" in ticket["message"]


def test_a_note_reaches_a_person_even_when_stripe_cannot_be_read(world, monkeypatch):
    async def down(path, params):
        raise HTTPException(500, "Stripe error")
    monkeypatch.setattr(sb, "_stripe_get", down)
    assert _go(world, cm.care_tell(cm.TellBody(business_id=BIZ, note="A hard month."), OWNER))["sent"] is True
    assert world["tickets"][0]["context"]["paid_months"] is None


# ─── Kevin or the team grants one ────────────────────────────────────

def test_a_person_grants_the_same_care_month_with_a_note(world):
    world["invoices"] = _invoices(8)
    out = _go(world, cm.care_grant(cm.GrantBody(business_id=BIZ, note="Roof repair; a faithful church."), who=STAFF))
    assert out["applied"] is True and out["already"] is False
    (row,) = world["log"]
    assert row["granted_by"] == "person" and row["granted_by_user"] == "staff-1"
    assert row["note"] == "Roof repair; a faithful church." and row["paid_months"] == 8
    assert world["posts"][-1][1]["discounts"] == [{"coupon": "care-month"}]
    assert "granted by a person" in world["alerts"][0]["body"]
    # Once: a second click changes nothing more.
    again = _refused(world, cm.care_grant(cm.GrantBody(business_id=BIZ), who=STAFF))
    assert again.status_code == 409 and "last twelve months" in again.detail


def test_the_team_cannot_grant_under_six_months_or_on_a_yearly_plan(world):
    world["invoices"] = _invoices(4)
    err = _refused(world, cm.care_grant(cm.GrantBody(business_id=BIZ), who=STAFF))
    assert err.status_code == 409 and "This one has 4" in err.detail and "A pause can still be offered" in err.detail
    world["invoices"] = _invoices(20)
    world["sub"] = _sub("price_growing_year")
    assert "isn't paid monthly" in _refused(world, cm.care_grant(cm.GrantBody(business_id=BIZ), who=STAFF)).detail
    assert world["log"] == []


def test_granting_is_solutionists_own_team_only(world, monkeypatch):
    import support_staff
    from support_staff import require_support
    grant = next(r for r in cm.platform_router.routes if r.path == "/platform/billing/care/grant")
    log = next(r for r in cm.platform_router.routes if r.path == "/platform/billing/care")
    for route in (grant, log):
        assert any(d.call is require_support for d in route.dependant.dependencies)
    monkeypatch.setattr(support_staff, "role_of", lambda who: None)
    assert _refused(world, cm.care_grant(cm.GrantBody(business_id=BIZ), who=STAFF)).status_code == 403


# ─── The log, and the scoreboard's count ─────────────────────────────

def test_the_log_says_whether_they_stayed_and_the_count_is_for_the_scoreboard(world):
    def row(day, by, cost, business=BIZ):
        return {"id": day, "business_id": business, "business_name": "x", "bill_date": day,
                "granted_at": f"{day}T15:00:00Z", "granted_by": by, "cost_cents": cost}
    gone = "0e0e0e0e-0000-4000-8000-00000000000e"
    world["log"] = [row("2026-11-20", "auto", 19900), row("2026-06-01", "person", 9900),
                    row("2026-04-01", "auto", 49900, business=gone), row("2025-09-01", "auto", 9900)]
    out = asyncio.run(cm.care_log(100, STAFF))
    assert out["applied"] is True and len(out["rows"]) == 4
    by_day = {r["bill_date"]: r["stayed"] for r in out["rows"]}
    assert by_day["2026-11-20"] is None, "too early to say"
    assert by_day["2026-06-01"] is True and by_day["2026-04-01"] is False, "the business is gone"
    assert out["summary"] == {"count": 3, "automatic": 2, "by_a_person": 1, "cost_cents": 79700,
                              "stayed": 1, "left": 1, "too_early": 1}
    assert cm.summary(NOW)["count"] == 3
    # A church set to end did not stay.
    world["biz"] = _biz(cancel_at_period_end=True)
    assert cm.summary(NOW)["stayed"] == 0
    # A failed read is never a zero.
    world["table"] = False
    assert cm.summary(NOW) is None
    assert asyncio.run(cm.care_log(100, STAFF)) == {"ok": True, "applied": False, "migration": cm.MIGRATION,
                                                    "rows": [], "summary": None}


def test_the_table_is_server_only_and_outlives_the_church():
    sql = (ROOT / cm.MIGRATION).read_text(encoding="utf-8").lower()
    statements = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "enable row level security" in statements and "create policy" not in statements
    assert "revoke all on public.care_months from public, anon, authenticated" in statements
    assert "references" not in statements
    assert "care_months (business_id, bill_date)" in statements
    import account_lifecycle
    assert "care_months" in account_lifecycle.EXPORT_EXCLUDED


def test_the_words_keep_the_house_voice_and_the_routes_are_mounted():
    import brand_voice
    texts = [cm.words_for(t, FIRST, FIRST) for t in ("auto", "ask", "tell", "used")]
    for church in (True, False):
        texts += list(cm.owner_words(name="First Light Church", church=church, bill_at=BILL))
    for text in texts:
        assert not [p for p, _ in brand_voice.AVOID if re.search(p, text, re.I)], text
        assert "—" not in text
    src = (ROOT / "kmj_intake_automation.py").read_text(encoding="utf-8")
    assert "app.include_router(care_month_router)" in src and "app.include_router(care_month_platform_router)" in src
    assert {r.path for r in cm.router.routes} == {"/billing/care/options", "/billing/care/accept", "/billing/care/tell"}
