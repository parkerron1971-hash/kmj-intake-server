"""Kevin hears before a prepaid balance runs dry (prepaid_watch.py).

Twilio's balance and this month's Anthropic spend against a budget are
checked every three hours. Under the line, Kevin gets one alert on his
phone and one email, not one every three hours. The thresholds are
Railway variables. Every figure here is made up."""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import prepaid_watch as pw

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 10, 15, 35, tzinfo=timezone.utc)      # day 10 of a 31-day month
DIALS = ("PREPAID_WATCH", "TWILIO_LOW_BALANCE_USD", "TWILIO_URGENT_BALANCE_USD",
         "AI_MONTHLY_BUDGET_USD", "AI_BUDGET_ALERT_PCTS")


@pytest.fixture
def world(monkeypatch):
    """The two readings, the alert inbox and the email, all fake. The inbox
    remembers what it was told, the way dev_alerts rows do."""
    w = {"balance": 61.25, "pace": 110.0, "spent": 4200.0, "inbox": {}, "emails": [],
         "alert_outcome": "pushed", "email_ok": True}

    def balance():
        if isinstance(w["balance"], Exception):
            raise w["balance"]
        return w["balance"]

    def spend(now):
        if isinstance(w["spent"], Exception):
            raise w["spent"]
        return w["spent"]

    async def get(c, table, params):
        assert table == "dev_alerts" and params["source"] == "eq.money"
        key = params["key"][3:]
        return [{"id": "a1"}] if key in w["inbox"] else []

    async def raise_alert(c, **k):
        if w["alert_outcome"] not in ("off",):
            w["inbox"][pw._hashed(k["key"])] = k
        return w["alert_outcome"]

    async def send(**k):
        if not w["email_ok"]:
            raise RuntimeError("resend is down")
        w["emails"].append(k)
        return {"id": "em"}

    import dev_alerts
    import dev_relay
    import email_sender
    monkeypatch.setattr(pw, "read_twilio_balance", balance)
    monkeypatch.setattr(pw, "twilio_cents_a_day", lambda now: w["pace"])
    monkeypatch.setattr(pw, "read_ai_spend_cents", spend)
    monkeypatch.setattr(dev_relay, "get", get)
    monkeypatch.setattr(dev_alerts, "raise_alert", raise_alert)
    monkeypatch.setattr(email_sender, "send_via_resend", send)
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", "owner@example.org")
    for env in DIALS:
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(pw, "_fails", {"twilio": 0, "ai": 0})
    monkeypatch.setattr(pw, "_credit_told_at", 0.0)
    return w


def _run(now=NOW):
    return asyncio.run(pw.tick(now))


def _alerts(world):
    return list(world["inbox"].values())


# ─── Nothing wrong ───────────────────────────────────────────────────

def test_healthy_balances_tell_nobody(world):
    out = _run()
    assert out == {"ok": True, "twilio_usd": 61.25, "ai_spent_usd": 42.0, "told": []}
    assert world["inbox"] == {} and world["emails"] == []


# ─── Twilio ──────────────────────────────────────────────────────────

def test_a_low_twilio_balance_reaches_his_phone_and_his_email(world):
    world["balance"] = 18.4
    assert _run()["told"] == ["prepaid:twilio:low:2026-12-10"]
    (alert,) = _alerts(world)
    assert alert["source"] == "money" and alert["kind"] == "twilio_low" and alert["level"] == "warn"
    assert alert["nav"] == "studio:platform-money-month"
    assert alert["title"] == "Twilio balance is low: $18.40 left"
    assert "under your $20 line" in alert["body"]
    assert "about 16 days of texts at this month's pace" in alert["body"]        # $18.40 at $1.10 a day
    assert len(alert["title"]) <= 90 and len(alert["body"]) <= 220
    (mail,) = world["emails"]
    assert mail["to_email"] == "owner@example.org" and mail["subject"] == alert["title"]
    assert "Add funds" in mail["body"] and "Auto-recharge" in mail["body"]
    assert "TWILIO_LOW_BALANCE_USD" in mail["body"]


def test_once_a_day_not_every_three_hours(world):
    world["balance"] = 18.4
    for hours in range(0, 24, 3):
        # 15:35 UTC is 10:35 Eastern; the Eastern day turns over at 05:00 UTC.
        _run(NOW + timedelta(hours=hours))
    assert len(world["emails"]) == 2, "one on the 10th, one after the Eastern day turned"
    assert sorted(a["key"] for a in _alerts(world)) == ["prepaid:twilio:low:2026-12-10",
                                                        "prepaid:twilio:low:2026-12-11"]


def test_under_the_urgent_line_he_is_told_again_as_urgent(world):
    world["balance"] = 18.4
    _run()
    world["balance"] = 3.1
    world["pace"] = 400.0
    _run(NOW + timedelta(hours=3))
    low, urgent = _alerts(world)
    assert urgent["level"] == "urgent" and urgent["key"] == "prepaid:twilio:urgent:2026-12-10"
    assert urgent["title"] == "Twilio is almost out: $3.10 left"
    assert "stop at $0" in urgent["body"] and "less than a day" in urgent["body"]
    assert len(world["emails"]) == 2


def test_the_twilio_lines_are_dials(world, monkeypatch):
    world["balance"] = 42.0
    assert _run()["told"] == []
    monkeypatch.setenv("TWILIO_LOW_BALANCE_USD", "50")
    assert _run()["told"] == ["prepaid:twilio:low:2026-12-10"]
    assert "under your $50 line" in _alerts(world)[0]["body"]
    # A typo never turns the watch off, and urgent is never above low.
    monkeypatch.setenv("TWILIO_LOW_BALANCE_USD", "twenty")
    assert pw.twilio_low_usd() == 20.0
    monkeypatch.setenv("TWILIO_LOW_BALANCE_USD", "$15")
    monkeypatch.setenv("TWILIO_URGENT_BALANCE_USD", "90")
    assert pw.twilio_low_usd() == 15.0 and pw.twilio_urgent_usd() == 15.0


def test_without_a_pace_the_alert_goes_without_the_guess(world):
    world["balance"], world["pace"] = 12.0, None
    _run()
    assert "pace" not in _alerts(world)[0]["body"]


def test_the_balance_is_read_from_twilios_balance_resource(monkeypatch):
    import platform_money as pm
    calls = []

    def http(method, url, **k):
        calls.append((method, url, k.get("auth")))
        return {"account_sid": "ACmadeup", "balance": "33.15", "currency": "USD"}
    monkeypatch.setattr(pm, "_http_json", http)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "ACmadeup")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "made-up-token")
    assert pw.read_twilio_balance() == 33.15
    assert calls == [("GET", "https://api.twilio.com/2010-04-01/Accounts/ACmadeup/Balance.json",
                      ("ACmadeup", "made-up-token"))]
    monkeypatch.setattr(pm, "_http_json", lambda *a, **k: {"message": "nope"})
    with pytest.raises(pm.ReadFailed):
        pw.read_twilio_balance()
    # Not set up here: nothing to read, nobody told.
    monkeypatch.delenv("TWILIO_ACCOUNT_SID")
    assert pw.read_twilio_balance() is None


# ─── AI spend against the budget ─────────────────────────────────────

def test_ai_spend_past_a_share_of_the_budget_is_told_once_that_month(world):
    world["spent"] = 12300.0                                       # $123 of $150 = 82%
    for hours in range(0, 72, 3):
        _run(NOW + timedelta(hours=hours))
    (alert,) = _alerts(world)
    assert alert["key"] == "prepaid:ai:2026-12:80" and alert["kind"] == "ai_budget"
    assert alert["title"] == "AI spend is at 82% of this month's budget"
    assert "$123.00 of $150 spent on Anthropic so far, with 21 days of December left" in alert["body"]
    assert len(alert["body"]) <= 220
    assert len(world["emails"]) == 1
    assert "AI_MONTHLY_BUDGET_USD" in world["emails"][0]["body"] and "80%, 100%" in world["emails"][0]["body"]


def test_passing_the_whole_budget_is_a_second_alert_and_next_month_starts_over(world):
    world["spent"] = 12300.0
    _run()
    world["spent"] = 15240.0
    _run(NOW + timedelta(days=9))
    assert [a["key"] for a in _alerts(world)] == ["prepaid:ai:2026-12:80", "prepaid:ai:2026-12:100"]
    assert _alerts(world)[1]["title"] == "AI spend passed this month's budget: $152 of $150"
    world["spent"] = 12500.0
    _run(datetime(2027, 1, 26, 15, 35, tzinfo=timezone.utc))
    assert _alerts(world)[2]["key"] == "prepaid:ai:2027-01:80"


def test_a_month_first_read_over_budget_sends_one_alert_not_two(world):
    world["spent"] = 15800.0
    _run()
    assert [a["key"] for a in _alerts(world)] == ["prepaid:ai:2026-12:100"]
    _run(NOW + timedelta(hours=3))
    assert len(world["emails"]) == 1


def test_the_budget_and_its_shares_are_dials(world, monkeypatch):
    world["spent"] = 12300.0
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "300")
    assert _run()["told"] == []                                    # 41%
    monkeypatch.setenv("AI_BUDGET_ALERT_PCTS", "40, 75%, nonsense, 0")
    assert pw.ai_alert_pcts() == [40, 75]
    assert _run()["told"] == ["prepaid:ai:2026-12:40"]
    monkeypatch.setenv("AI_BUDGET_ALERT_PCTS", "nonsense")
    assert pw.ai_alert_pcts() == [80, 100]
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "0")               # no budget: no AI alert
    assert pw.ai_finding(99999.0, NOW) is None


def test_the_spend_is_anthropics_for_the_calendar_month(monkeypatch):
    import platform_money as pm
    asked = []

    def by_provider(start, end):
        asked.append((start, end))
        return {"anthropic": 8714.0, "openai": 217.0}
    monkeypatch.setattr(pm, "_api_usage_by_provider", by_provider)
    assert pw.read_ai_spend_cents(NOW) == 8714.0
    assert asked == [(datetime(2026, 12, 1, tzinfo=timezone.utc), datetime(2027, 1, 1, tzinfo=timezone.utc))]


# ─── A reading that can't be taken ───────────────────────────────────

def test_a_failed_reading_alerts_nobody_and_the_other_still_runs(world):
    world["balance"] = RuntimeError("twilio is down")
    world["spent"] = 12300.0
    out = _run()
    assert out["twilio_usd"] is None and out["told"] == ["prepaid:ai:2026-12:80"]
    world["balance"], world["spent"] = 18.4, RuntimeError("a ledger page failed")
    out = _run(NOW + timedelta(hours=3))
    assert out["ai_spent_usd"] is None and out["told"] == ["prepaid:twilio:low:2026-12-10"]


def test_twilio_not_set_up_here_tells_nobody(world):
    world["balance"] = None
    assert _run()["told"] == [] and world["inbox"] == {}


# ─── Delivery ────────────────────────────────────────────────────────

def test_the_source_turned_off_quiets_the_email_too(world):
    world["balance"], world["alert_outcome"] = 18.4, "off"
    assert _run()["told"] == [] and world["emails"] == []


def test_a_failed_email_does_not_repeat_the_alert(world):
    world["balance"], world["email_ok"] = 18.4, False
    assert _run()["told"] == ["prepaid:twilio:low:2026-12-10"]
    world["email_ok"] = True
    _run(NOW + timedelta(hours=3))
    assert len(_alerts(world)) == 1 and world["emails"] == []


def test_an_alert_that_cannot_be_raised_never_raises(world, monkeypatch):
    import dev_relay

    async def boom(c, table, params):
        raise RuntimeError("database is down")
    monkeypatch.setattr(dev_relay, "get", boom)
    world["balance"] = 18.4
    assert _run()["told"] == [] and world["emails"] == []


def test_the_switch(world, monkeypatch):
    world["balance"] = 1.0
    monkeypatch.setenv("PREPAID_WATCH", "off")
    assert _run()["reason"] == "off" and world["inbox"] == {}


def test_the_alert_channel_knows_the_source_and_where_it_opens():
    import dev_alerts
    assert "money" in dev_alerts.SERVER_SOURCES and dev_alerts.SOURCES["money"] == "push"
    assert pw.NAV in dev_alerts.OTHER_NAV and dev_alerts._nav(pw.NAV) == pw.NAV
    # A saved settings row from before the source existed still routes it.
    assert dev_alerts.Settings.model_validate({"sources": {"customers": "inbox"}}).sources["money"] == "push"


def test_the_job_runs_every_three_hours_on_the_clock():
    src = (ROOT / "kmj_intake_automation.py").read_text(encoding="utf-8")
    at = src.index('g("prepaid_watch", _prepaid.tick)')
    assert re.search(r'"cron", hour="\*/3", minute=35, id="prepaid_watch"', src[at:at + 200])


# ─── M-12 review: a reading that keeps failing, and Anthropic's own "out of credit" ───

def test_a_reading_that_fails_twice_running_tells_kevin_once_a_day(world):
    """Broken credentials look exactly like a healthy balance."""
    world["balance"] = RuntimeError("401 from Twilio")
    assert _run()["told"] == [], "one failed read can be a blip"
    assert _run(NOW + timedelta(hours=3))["told"] == ["prepaid:unread:twilio:2026-12-10"]
    alert = _alerts(world)[0]
    assert alert["kind"] == "prepaid_unread" and alert["level"] == "warn"
    assert alert["title"] == "Can't read the Twilio balance"
    assert "a low balance would go unseen" in alert["body"] and "TWILIO_AUTH_TOKEN" in alert["body"]
    assert _run(NOW + timedelta(hours=6))["told"] == [], "once that day"
    # Read again, and the count starts over.
    world["balance"] = 61.25
    _run(NOW + timedelta(hours=9))
    world["balance"] = RuntimeError("again")
    assert _run(NOW + timedelta(days=2))["told"] == []


def test_the_ledger_failing_twice_is_told_too(world):
    world["spent"] = RuntimeError("a ledger page failed")
    _run()
    assert _run(NOW + timedelta(hours=3))["told"] == ["prepaid:unread:ai:2026-12-10"]
    assert _alerts(world)[0]["title"] == "Can't read this month's AI spend"


def test_anthropic_out_of_credit_is_urgent_and_told_at_once(world):
    """2026-10-07: the credit ran dry while spend was under any budget."""
    text = '{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}}'

    async def refused():
        assert pw.note_ai_refusal(400, text) is True
        await asyncio.sleep(0.05)                      # the alert runs on its own
    asyncio.run(refused())
    (alert,) = _alerts(world)
    assert alert["level"] == "urgent" and alert["kind"] == "anthropic_out"
    assert alert["key"].startswith("prepaid:anthropic:out:")
    assert alert["title"] == "Anthropic is out of credit: Chief has stopped"
    assert "Anthropic Console" in alert["body"] and len(alert["body"]) <= 220
    assert "auto-reload" in world["emails"][0]["body"]
    # Every refused call says it; Kevin hears once.
    asyncio.run(refused())
    assert len(_alerts(world)) == 1 and len(world["emails"]) == 1
    # Any other refusal is not this one.
    assert pw.note_ai_refusal(400, '{"error":{"message":"max_tokens too large"}}') is False
    assert pw.note_ai_refusal(200, text) is False and pw.note_ai_refusal(None, None) is False


def test_the_ai_seam_hands_every_refusal_over(monkeypatch):
    import llm_call
    seen = []
    monkeypatch.setattr(pw, "note_ai_refusal", lambda status, text: seen.append((status, text)) or True)

    class Refused:
        status_code = 400
        text = "Your credit balance is too low"
    llm_call._meter(Refused(), {"model": "claude-x"}, "some_module", 0.0)
    assert seen == [(400, "Your credit balance is too low")]

    class Fine:
        status_code = 200
        text = "{}"

        def json(self):
            return {}
    seen.clear()
    llm_call._meter(Fine(), {"model": "claude-x"}, "voice_stream", 0.0)
    assert seen == []


def test_a_twilio_line_of_zero_does_not_quietly_turn_the_check_off(world, monkeypatch):
    monkeypatch.setenv("TWILIO_LOW_BALANCE_USD", "0")
    assert pw.twilio_low_usd() == 20.0
    world["balance"] = 3.0
    assert len(_run()["told"]) == 1
