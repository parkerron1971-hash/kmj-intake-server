"""One kind note, a month after a church leaves (church_win_back.py).

Kevin said yes (2026-11-28): one email 30 days after a church cancels, with
what's new, that its records are still there to download, a way back, and
the reason asked but optional. Once only, unsubscribes respected. Names and
ids are made up."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

import church_win_back as wb
import stripe_billing as sb

BIZ = "0a0a0a0a-0000-4000-8000-00000000000a"
NOW = datetime(2026, 12, 31, 15, 10, tzinfo=timezone.utc)
ENDED = NOW - timedelta(days=30, hours=2)


def _sub(**k):
    return {"id": "sub_1", "status": "canceled", "ended_at": int(ENDED.timestamp()),
            "cancellation_details": {"reason": "cancellation_requested", "feedback": None, "comment": None},
            **k}


def _row(**k):
    return {"id": BIZ, "name": "First Light Church", "type": "church", "owner_id": "owner-1",
            "stripe_subscription_id": "sub_1", **k}


@pytest.fixture
def world(monkeypatch):
    w = {"sub": _sub(), "rows": [_row()], "sent": {}, "paths": [],
         "news": [{"id": "2026-12-10-sunday", "date": "2026-12-10", "status": "published",
                   "title": "Sunday plans", "line": "Plan a Sunday", "church_title": "Plan your Sunday in one place",
                   "church_line": "Songs, readings and who serves, together."},
                  {"id": "2026-11-20-old", "date": "2026-11-20", "status": "published",
                   "title": "Before they left", "line": "x"}]}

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

    import lifecycle_delivery
    import lifecycle_emails
    import platform_updates
    import sb_clients
    monkeypatch.setattr(sb, "_current_subscription", current)
    monkeypatch.setattr(lifecycle_emails, "_owner_email", owner_email)
    monkeypatch.setattr(lifecycle_emails, "_is_church", lambda b: b.get("type") == "church")
    monkeypatch.setattr(lifecycle_delivery, "send_once", send_once)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(platform_updates, "published", lambda: w["news"])
    monkeypatch.setenv("WIN_BACK_EMAIL", "on")
    monkeypatch.delenv("LIFECYCLE_EMAILS", raising=False)
    return w


def _run(now=NOW):
    return asyncio.run(wb.tick(now))


def test_one_note_with_whats_new_the_records_a_way_back_and_an_optional_why(world):
    assert _run()["sent"] == 1
    (key, mail), = world["sent"].items()
    assert key == f"business/{BIZ}/win_back"
    assert mail["subject"] == "What's new at Solutionist since First Light Church left"
    body = mail["body"]
    assert "Plan your Sunday in one place: Songs, readings and who serves, together." in body
    assert "Before they left" not in body, "only what's new since the plan ended"
    assert "nothing has been deleted" in body and "Your Data" in body
    assert "?settings=billing" in body
    assert "it's optional: what made you leave?" in body
    assert "only note" in body


def test_an_update_whose_switch_is_off_at_this_church_is_not_in_the_note(world, monkeypatch):
    """What's New's needs (2026-11-29): a feature still off at this church is
    not news to it, in the note either."""
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: False)
    world["news"].append({"id": "2026-12-12-funds", "date": "2026-12-12", "status": "published", "needs": "funds",
                          "title": "Funds for the year", "line": "Place spending on a fund."})
    monkeypatch.setenv("FUNDS", "owner")
    assert [n["title"] for n in wb.news_since("2026-12-01", _row())] == ["Plan your Sunday in one place"]
    monkeypatch.setenv("FUNDS", "on")
    assert "Funds for the year" in [n["title"] for n in wb.news_since("2026-12-01", _row())]


def test_never_repeated(world):
    _run()
    for day in range(1, 20):
        _run(NOW + timedelta(days=day))
    assert len(world["sent"]) == 1


def test_only_from_day_thirty_and_a_missed_run_still_sends(world):
    assert _run(NOW - timedelta(days=1))["sent"] == 0
    assert _run(NOW + timedelta(days=10))["sent"] == 1
    world["sent"].clear()
    assert _run(NOW + timedelta(days=wb.WINDOW_DAYS + 1))["sent"] == 0, "too late to be a one-month note"


def test_only_a_church_that_chose_to_leave(world):
    for reason in ("payment_failed", "payment_disputed", None):
        world["sub"] = _sub(cancellation_details={"reason": reason})
        assert _run()["sent"] == 0
    world["sub"] = _sub(status="active")                       # it came back
    assert _run()["sent"] == 0
    world["sub"] = _sub()
    world["rows"] = [_row(type="coaching")]                    # not a church
    assert _run()["sent"] == 0
    assert world["sent"] == {}


def test_a_reason_given_in_the_portal_is_not_asked_again(world):
    world["sub"] = _sub(cancellation_details={"reason": "cancellation_requested", "feedback": "too_expensive"})
    _run()
    assert "what made you leave" not in next(iter(world["sent"].values()))["body"]


def test_no_news_leaves_the_list_out(world):
    world["news"] = []
    _run()
    body = next(iter(world["sent"].values()))["body"]
    assert "what's new since then" not in body and "Your Data" in body


def test_an_unsubscribed_address_is_not_mailed(world, monkeypatch):
    import lifecycle_delivery

    async def refused(key, payload):
        raise RuntimeError("Not sent: suppressed")
    monkeypatch.setattr(lifecycle_delivery, "send_once", refused)
    assert _run()["sent"] == 0


def test_off_by_default_and_by_the_lifecycle_switch(world, monkeypatch):
    monkeypatch.delenv("WIN_BACK_EMAIL")
    assert _run()["ok"] is False
    monkeypatch.setenv("WIN_BACK_EMAIL", "on")
    monkeypatch.setenv("LIFECYCLE_EMAILS", "off")
    assert _run()["ok"] is False
    assert world["sent"] == {} and world["paths"] == []


def test_the_read_narrows_in_the_database_and_never_reads_a_sample(world):
    _run()
    (path,) = world["paths"]
    assert "subscription_status=eq.canceled" in path and "is_sample=not.is.true" in path
    assert "current_period_end.gte." in path and "current_period_end.lte." in path


def test_the_words_keep_the_house_voice():
    import re
    import brand_voice
    subject, body = wb.words(name="First Light Church", news=[{"title": "A", "line": "B"}])
    for text in (subject, body):
        assert not [p for p, _ in brand_voice.AVOID if re.search(p, text, re.I)]
