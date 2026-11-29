"""A new ticket is heard, and every reply-time promise comes from one table.

Guarded here:
  - the promise table: business hours, the blocker clock, waking hours, the
    Sunday-morning rule, and that every plan a business can be on has a row;
  - the "We got this" sentence passes the practitioner guard;
  - money and account topics, and urgent ones, reach the owner's phone;
  - a ticket is heard exactly once: a lost claim sends nothing;
  - the pass never greets an answered, closed or already-heard ticket;
  - the Talk to us confirmation no longer says "within 24 hours".
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import support_heard as sh
import support_promise as sp
import support_router as sr
import support_thread as st

ET = ZoneInfo("America/New_York")
TICKET = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BIZ = "cccccccc-cccc-cccc-cccc-cccccccccccc"


def et(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=ET)


# 2026-12-01 is a Tuesday; 12-04 Friday; 12-05 Saturday; 12-06 Sunday.

@pytest.mark.parametrize("plan,church,blocker,at,words", [
    ("church_large", True, False, et(2026, 12, 1, 10), "2 PM today (Eastern time)"),
    ("church_established", True, False, et(2026, 12, 1, 15), "11 AM tomorrow (Eastern time)"),
    ("church_small", True, False, et(2026, 12, 4, 16), "4 PM Monday (Eastern time)"),
    ("church_growing", True, False, et(2026, 12, 5, 11), "5 PM Monday (Eastern time)"),
    ("church_small", True, True, et(2026, 12, 5, 15), "5 PM today (Eastern time)"),
    ("church_small", True, True, et(2026, 12, 1, 2), "10 AM today (Eastern time)"),
    ("church_small", True, True, et(2026, 12, 1, 20), "9 AM tomorrow (Eastern time)"),
    ("starter", False, False, et(2026, 12, 1, 10), "10 AM Thursday (Eastern time)"),
    (None, False, False, et(2026, 12, 1, 10, 10), "10:30 AM Thursday (Eastern time)"),
    ("lead", False, False, et(2026, 12, 1, 10), "10 AM tomorrow (Eastern time)"),
])
def test_the_promise(plan, church, blocker, at, words):
    due, said = sp.promise_for(plan, church=church, blocker=blocker, at=at)
    assert said == words
    assert due.tzinfo is not None and due >= at


def test_sunday_morning_says_monday_morning_for_a_church(monkeypatch):
    monkeypatch.delenv("SUPPORT_SUNDAY_MORNING", raising=False)
    due, said = sp.promise_for("church_large", church=True, blocker=False,
                               at=et(2026, 12, 6, 9))
    assert said == "Monday morning"
    assert due.astimezone(ET) == et(2026, 12, 7, 12)
    assert sp.sentence(said) == "We got this. You'll hear from us by Monday morning."
    # A blocker is never told Monday morning (Kevin, 2026-11-28): urgent
    # problems reach a person any time, Sundays included.
    _, said = sp.promise_for("church_small", church=True, blocker=True, at=et(2026, 12, 6, 9))
    assert said == "11 AM today (Eastern time)"
    # A practitioner on a Sunday morning keeps its own clock.
    _, said = sp.promise_for("practice", church=False, blocker=True, at=et(2026, 12, 6, 9))
    assert said == "1 PM today (Eastern time)"
    # Sunday afternoon is not Sunday morning.
    _, said = sp.promise_for("church_large", church=True, blocker=True, at=et(2026, 12, 6, 14))
    assert said == "4 PM today (Eastern time)"


def test_sunday_morning_can_be_set_to_the_plan(monkeypatch):
    monkeypatch.setenv("SUPPORT_SUNDAY_MORNING", "plan")
    _, said = sp.promise_for("church_large", church=True, blocker=True, at=et(2026, 12, 6, 9))
    assert said == "11 AM today (Eastern time)"


def test_every_plan_has_a_promise():
    """A new plan must not quietly fall to the no-plan row: add it to the
    table on purpose."""
    import feature_gates
    missing = [p for p in feature_gates.ALL_PLANS if p not in sp.REPLY_TIMES]
    assert not missing, f"add these plans to support_promise.REPLY_TIMES: {missing}"


def test_bigger_churches_hear_first():
    assert sp.reply_times("church_large")[0] < sp.reply_times("church_small")[0]
    assert sp.reply_times("church_established")[0] <= sp.reply_times("church_growing")[0]


def test_the_sentence_is_safe_to_show_them():
    for words in ("Monday morning", "2 PM today (Eastern time)"):
        ok, hits = st.practitioner_safe(sp.sentence(words))
        assert ok, hits


def test_the_table_reads_plainly():
    rows = {r["plan"]: r for r in sp.table_for_display()}
    assert rows["church_large"]["first_reply"] == "4 business hours"
    assert rows["church_small"]["first_reply"] == "1 business day"
    assert rows[None]["first_reply"] == "2 business days"
    assert rows["lead"]["blocker"] is None


@pytest.mark.parametrize("ticket,topic", [
    ({"category": "billing", "subject": "x", "message": "y"}, "money"),
    ({"category": "question", "subject": "Giving payout", "message": "when"}, "money"),
    ({"category": "question", "subject": "Help", "message": "I can't sign in"}, "account"),
    ({"category": "question", "subject": "Cancel", "message": "how do we cancel our subscription"}, "account"),
    ({"category": "question", "subject": "Where is the calendar", "message": "?"}, None),
    ({"category": "question", "subject": "Card", "message": "our card was declined"}, "money"),
    ({"category": "question", "subject": "Giving", "message": "giving is down this morning"}, "money"),
    ({"category": "question", "subject": "Login", "message": "I can’t log in"}, "account"),
    # Church words that are not money or the account (M-11 review).
    ({"category": "question", "subject": "Guest card", "message": "where do guests fill in the connect card"}, None),
    ({"category": "question", "subject": "Sunday card", "message": "the Sunday card on Home is blank"}, None),
    ({"category": "question", "subject": "Groups", "message": "can the group owner add people"}, None),
    ({"category": "question", "subject": "Events", "message": "how do I cancel the event on Friday"}, None),
    ({"category": "question", "subject": "Giving page", "message": "how do I set up a giving page"}, None),
    ({"category": "question", "subject": "Thanks", "message": "giving is working great now"}, None),
    ({"category": "question", "subject": "Giving", "message": "online giving isn't working"}, "money"),
])
def test_topic(ticket, topic):
    assert sh.topic_of(ticket) == topic


def test_who_reaches_the_phone():
    assert sh.wants_phone("blocker", None)
    assert sh.wants_phone("high", None)
    assert sh.wants_phone("normal", "money")
    assert sh.wants_phone("low", "account")
    assert not sh.wants_phone("normal", None)


def test_the_team_email_names_the_church_its_plan_and_the_promise():
    mail = sh.team_email(
        {"business_name": "Grace Street", "subject": "Giving", "category": "billing",
         "message": "a <p> tag in their words"},
        {"business_kind": "church", "business_type": "Church", "plan_label": "Large Church"},
        severity="high", topic="money", words="2 PM today (Eastern time)")
    assert "Grace Street" in mail["subject"] and "Large Church" in mail["subject"]
    assert mail["subject"].startswith("Urgent: ")
    assert "Church · Large Church" in mail["body"]
    assert "you'll hear from us by 2 PM today" in mail["body"]
    assert "<p" not in mail["body"]          # stays plain text
    # M-11 re-check D5: the first line sends them to Mission Control.
    assert mail["body"].splitlines()[0].startswith(
        "Reply from Mission Control so it comes from info@ and stays on the ticket")
    assert "writes to them directly" not in mail["body"]


@pytest.mark.anyio
async def test_the_team_alert_replies_to_info_not_the_church(monkeypatch):
    """A reply typed into the alert must not leave from a personal mailbox
    for the church: Reply-To is info@, whoever wrote in."""
    import email_sender
    from platform_addresses import public_contact_email
    sent = []

    async def fake_send(**kw):
        sent.append(kw)
        return {"id": "x"}

    async def fake_emails(c):
        return ["kevin@example.com", "dana@example.com"]

    monkeypatch.setattr(email_sender, "send_via_resend", fake_send)
    monkeypatch.setattr(sh, "_team_emails", fake_emails)
    n = await sh._email_team(None, TICKET, {"subject": "s", "body": "b"})
    assert n == 2
    assert {m["reply_to"] for m in sent} == {public_contact_email()}


def _ticket(**kw):
    return {"id": TICKET, "business_id": BIZ, "business_name": "Grace Street",
            "category": "billing", "subject": "Charged twice", "message": "we were double charged",
            "created_at": "2026-12-01T15:00:00Z", "status": "open", **kw}


@pytest.mark.anyio
async def test_a_new_ticket_is_heard_once(monkeypatch):
    said, mails, pushes = [], [], []

    async def fake_claim(c, ticket, patch):
        assert patch["acknowledged_at"] and patch["promised_by"]
        return {"ticket_id": ticket["id"], **patch}

    async def fake_append(c, ticket, author, body, *, kind=None, stage=None, email=False):
        said.append((author, body, kind, email))
        return {}

    async def fake_team(c, ticket_id, mail):
        mails.append(mail)
        return 2

    async def fake_push(c, ticket, facts, severity, topic, *, now=None):
        pushes.append((severity, topic))
        return "pushed"

    async def fake_filer(c, ticket):
        return "pastor@church.org"

    monkeypatch.setattr(sr, "_recipient_email", fake_filer)
    monkeypatch.setattr(sh, "_claim", fake_claim)
    monkeypatch.setattr(sr, "_append_message", fake_append)
    monkeypatch.setattr(sh, "_email_team", fake_team)
    monkeypatch.setattr(sh, "_push_owner", fake_push)

    out = await sh.hear(None, _ticket(), {"id": BIZ, "name": "Grace Street",
                                          "type": "ministry", "comp_tier": "church_large"})
    assert said == [("system", f"We got this. You'll hear from us by {out['words']}.",
                     "received", True)]
    assert out["team_emails"] == 2 and len(mails) == 1
    # Replying to the alert reaches the church, not info@ (Kevin, 2026-11-28).
    assert mails[0]["body"].startswith("Reply from Mission Control")
    assert pushes == [("blocker", "money")]      # "double charged" is a blocker phrase

    async def lost(c, ticket, patch):
        return None

    monkeypatch.setattr(sh, "_claim", lost)
    said.clear(); mails.clear(); pushes.clear()
    out = await sh.hear(None, _ticket(), None)
    assert out["skipped"] == "already heard"
    assert not said and not mails and not pushes


@pytest.mark.anyio
async def test_the_pass_greets_only_new_unanswered_tickets(monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    tickets = [
        _ticket(id="t-new", created_at=now),
        _ticket(id="t-heard", created_at=now),
        _ticket(id="t-answered", created_at=now, replied_at=now),
        _ticket(id="t-closed", created_at=now),
    ]
    triage = {"t-heard": {"acknowledged_at": now, "fix_state": "new"},
              "t-closed": {"fix_state": "answered"}}
    heard = []

    async def fake_get(c, path, params):
        if path == "support_tickets":
            assert params["created_at"].startswith("gt.")      # never the old ones
            return tickets
        if path == "businesses":
            return [{"id": BIZ, "name": "Grace Street", "type": "ministry"}]
        return []

    async def fake_triage(c, ids):
        return triage

    async def fake_hear(c, t, biz, now=None):
        heard.append(t["id"])
        return {"ticket_id": t["id"]}

    monkeypatch.setattr(sr, "_sb_get", fake_get)
    monkeypatch.setattr(sr, "_triage_for", fake_triage)
    monkeypatch.setattr(sh, "hear", fake_hear)
    await sh.heard_tick()
    assert heard == ["t-new"]


@pytest.mark.anyio
async def test_off_means_off(monkeypatch):
    monkeypatch.setenv("SUPPORT_HEARD", "off")
    assert (await sh.heard_tick()) == {"skipped": True}


def test_the_talk_to_us_email_uses_the_table():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "marketing_pages.py"), encoding="utf-8").read()
    body = src[src.index("async def handle_lead_intake"):]
    assert "within 24 hours" not in body
    assert "support_promise.promise_for(" in body
    assert "will reply by {_html.escape(reply_by)}" in body


def test_support_is_an_owner_alert_source():
    import dev_alerts
    assert dev_alerts.SOURCES.get("support") == "push"
    assert "studio:platform-support" in dev_alerts.OTHER_NAV


@pytest.mark.anyio
async def test_a_sample_church_is_never_greeted(monkeypatch):
    """The sample church is a showroom: nothing in it mails anyone. (The
    shared sample-church sweep can't reach this pass, because the service
    settings are read at import, so it is proven here.)"""
    import sample_church
    now = datetime.now(timezone.utc).isoformat()
    heard = []

    async def fake_get(c, path, params):
        if path == "support_tickets":
            return [_ticket(id="t-sample", business_id="sample-biz", created_at=now),
                    _ticket(id="t-real", created_at=now)]
        return []

    async def fake_triage(c, ids):
        return {}

    async def fake_is_sample(bid):
        return bid == "sample-biz"

    async def fake_hear(c, t, biz, now=None):
        heard.append(t["id"])
        return {}

    monkeypatch.setattr(sr, "_sb_get", fake_get)
    monkeypatch.setattr(sr, "_triage_for", fake_triage)
    monkeypatch.setattr(sample_church, "is_sample_async", fake_is_sample)
    monkeypatch.setattr(sh, "hear", fake_hear)
    await sh.heard_tick()
    assert heard == ["t-real"]


TUE_NOON = datetime(2026, 12, 1, 12, 0, tzinfo=ET)     # normal hours
TUE_NIGHT = datetime(2026, 12, 1, 23, 30, tzinfo=ET)   # night
SUN_MORNING = datetime(2026, 11, 29, 9, 0, tzinfo=ET)  # Sunday


@pytest.mark.anyio
@pytest.mark.parametrize("severity,topic,at,level,rings,staff_paged", [
    # Only a blocker pages at night and on Sundays: both phones, through quiet hours.
    ("blocker", None, TUE_NIGHT, "urgent", True, True),
    ("blocker", None, SUN_MORNING, "urgent", True, True),
    ("blocker", None, TUE_NOON, "urgent", True, True),
    # High (billing included) pages both phones in normal hours; Kevin's quiet hours stand.
    ("high", "money", TUE_NOON, "warn", True, True),
    ("high", None, TUE_NIGHT, "warn", False, False),
    ("high", "money", SUN_MORNING, "warn", False, False),
    # A money question that isn't high: Kevin only, normal hours only.
    ("normal", "money", TUE_NOON, "warn", True, False),
    ("normal", "account", TUE_NIGHT, "warn", False, False),
])
async def test_only_a_blocker_pages_at_night_and_on_sundays(monkeypatch, severity, topic, at,
                                                             level, rings, staff_paged):
    """Kevin (2026-11-29): page both phones at night and on Sundays only for
    a blocker. High, billing included, pages during normal hours only and
    respects quiet hours (level warn: dev_alerts holds it in quiet hours)."""
    import dev_alerts
    seen, staff = {}, []

    async def fake_raise(c, **kw):
        seen.update(kw)
        return "pushed"

    async def fake_staff(c, title, body, tag):
        staff.append(tag)
        return 1

    monkeypatch.setattr(dev_alerts, "raise_alert", fake_raise)
    monkeypatch.setattr(sh, "_push_staff", fake_staff)
    out = await sh._push_owner(None, _ticket(), {"plan_label": "Large Church"}, severity, topic,
                               now=at.astimezone(timezone.utc))
    assert seen["level"] == level
    assert seen["away"] is rings          # away=False: inbox only, no push
    assert bool(staff) is staff_paged
    if staff_paged:
        assert "staff phones: 1" in out
    if not rings:
        assert "waits for normal hours" in out


def test_pages_now_is_normal_hours_only():
    assert sp.pages_now(TUE_NOON)
    assert not sp.pages_now(TUE_NIGHT)
    assert not sp.pages_now(SUN_MORNING)
    assert not sp.pages_now(datetime(2026, 12, 5, 12, 0, tzinfo=ET))   # Saturday
    assert sh.urgent("blocker") and not sh.urgent("high")


@pytest.mark.anyio
async def test_staff_phones_leave_the_owner_out(monkeypatch):
    from lead_admin import PLATFORM_OWNER_EMAIL

    async def fake_get(c, path, params):
        return [{"email": PLATFORM_OWNER_EMAIL}, {"email": "Dana@Example.com"},
                {"email": "lee@example.com"}]

    class R:
        status_code = 200

        def json(self):
            ok = "2026-11-01T00:00:00Z"
            return {"users": [{"id": "u-owner", "email": PLATFORM_OWNER_EMAIL, "email_confirmed_at": ok},
                              {"id": "u-dana", "email": "dana@example.com", "email_confirmed_at": ok},
                              # on the team, but the address was never confirmed
                              {"id": "u-lee", "email": "lee@example.com", "email_confirmed_at": None},
                              {"id": "u-x", "email": "someone@church.org", "email_confirmed_at": ok}]}

    class C:
        async def get(self, url, headers=None, params=None):
            return R()

    monkeypatch.setattr(sr, "_sb_get", fake_get)
    monkeypatch.setattr(sr, "_service_headers", lambda: {})
    assert await sh._staff_user_ids(C()) == ["u-dana"]
