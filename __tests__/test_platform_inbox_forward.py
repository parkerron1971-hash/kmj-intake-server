"""Mail to info@ reaches a person (platform_inbox_forward, 2026-11-28).

The M-11 review's must-fix 2: info@mysolutionist.app is the address every
customer sees, its mail landed in Mission Control's inbox, and nobody was
told (32 of 47 unread). Each message to info@/support@/billing@ from outside
is now copied once to the owner's own mailbox and the support team, with the
writer as Reply-To. These pin who gets it, who doesn't, that it can't loop,
that it sends once, and that the inbound webhook starts it.
"""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import email_sender  # noqa: E402
import platform_addresses  # noqa: E402
import platform_inbox_forward as fwd  # noqa: E402

PASTOR = "pastor@firstchurch.example"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("INBOUND_EMAIL_DOMAIN", "mysolutionist.app")
    monkeypatch.delenv("PLATFORM_INBOX_FORWARD", raising=False)
    monkeypatch.delenv("SUPPORT_FORWARD_TO", raising=False)


def _team(monkeypatch, rows):
    async def get(client, path):
        assert path.startswith("/support_team?active=eq.true")
        if isinstance(rows, Exception):
            raise rows
        return rows
    monkeypatch.setattr(email_sender, "_sb_get", get)


def _sends(monkeypatch, fail_for=()):
    sent = []

    async def send(**kw):
        if kw["to_email"] in fail_for:
            raise RuntimeError("resend 500")
        sent.append(kw)
        return {"id": "x"}
    monkeypatch.setattr(email_sender, "send_via_resend", send)
    return sent


# ─── what is forwarded ───────────────────────────────────────────────

@pytest.mark.parametrize("to", ["info@mysolutionist.app", "support@mysolutionist.app", "billing@mysolutionist.app"])
def test_customer_addresses_are_forwarded(to):
    assert fwd.should_forward(to, PASTOR, "Card question")


@pytest.mark.parametrize("to,sender,subject", [
    ("admin@mysolutionist.app", PASTOR, "x"),                     # internal notices, not a customer address
    ("kevin@mysolutionist.app", PASTOR, "x"),
    ("info@mysolutionist.app", "noreply@mysolutionist.app", "x"),  # our own mail
    ("info@mysolutionist.app", "kevin@mysolutionist.app", "x"),
    ("info@mysolutionist.app", "mailer-daemon@googlemail.com", "Undeliverable"),
    ("info@mysolutionist.app", "no-reply@stripe.com", "Receipt"),
    ("info@mysolutionist.app", PASTOR, "[info@] Card question"),   # a copy coming back
    ("info@mysolutionist.app", "", "x"),
])
def test_everything_else_is_not(to, sender, subject):
    assert not fwd.should_forward(to, sender, subject)


def test_the_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("PLATFORM_INBOX_FORWARD", "off")
    assert not fwd.should_forward("info@mysolutionist.app", PASTOR, "x")


# ─── who gets it ─────────────────────────────────────────────────────

def test_the_owner_and_the_team_get_it_once_each(monkeypatch):
    _team(monkeypatch, [{"email": "Helper@Gmail.com"}, {"email": platform_addresses.FOUNDER_FALLBACK_EMAIL},
                        {"email": "info@mysolutionist.app"}, {"email": "support@mysolutionist.app"}, {"email": ""}])
    people = asyncio.run(fwd.recipients(None))
    # the owner first, then the team; never a forwarded address of ours (a loop)
    assert people == [platform_addresses.FOUNDER_FALLBACK_EMAIL.lower(), "helper@gmail.com"]


def test_before_the_team_table_exists_the_owner_alone_hears(monkeypatch):
    _team(monkeypatch, RuntimeError("relation support_team does not exist"))
    assert asyncio.run(fwd.recipients(None)) == [platform_addresses.FOUNDER_FALLBACK_EMAIL.lower()]
    _team(monkeypatch, None)                         # a 4xx read comes back None
    assert asyncio.run(fwd.recipients(None)) == [platform_addresses.FOUNDER_FALLBACK_EMAIL.lower()]


def test_the_owner_mailbox_can_be_named(monkeypatch):
    monkeypatch.setenv("SUPPORT_FORWARD_TO", "a@x.example, b@y.example")
    _team(monkeypatch, [])
    assert asyncio.run(fwd.recipients(None)) == ["a@x.example", "b@y.example"]


# ─── the copy ────────────────────────────────────────────────────────

PARSED = {"from_email": PASTOR, "from_name": "Pastor Sam", "subject": "Why was my card charged?",
          "raw_text": "Hi, <b>my</b> card was charged twice.", "message_id": "msg-123"}


def test_each_person_gets_a_copy_that_says_answer_in_mission_control(monkeypatch):
    _team(monkeypatch, [{"email": "helper@gmail.com"}])
    sent = _sends(monkeypatch)
    n = asyncio.run(fwd.forward(PARSED, "info@mysolutionist.app", "row-1"))
    assert n == 2 and [m["to_email"] for m in sent] == [platform_addresses.FOUNDER_FALLBACK_EMAIL.lower(), "helper@gmail.com"]
    for m in sent:
        # M-11 re-check D5: Reply-To is info@, never the writer, so an emailed
        # reply can't show the replier's own mailbox; and the first line says
        # to answer in Mission Control, the same line as the team's alert
        assert m["reply_to"] == "info@mysolutionist.app"
        assert m["body"].index(fwd.REPLY_LINE) < m["body"].index("New mail to info@")
        assert f'href="{fwd.MISSION_CONTROL_URL}"' in m["body"]
        assert m["subject"] == "[info@] Why was my card charged?"
        assert m["idempotency_key"] == f"inbox-forward/msg-123/{m['to_email']}"      # a retried webhook sends nothing new
        assert "Pastor Sam" in m["body"] and "&lt;b&gt;my&lt;/b&gt;" in m["body"]       # the writer's text, escaped
        assert "Mission Control" in m["body"]
        assert m.get("business_id") is None                                             # the platform's own mail


def test_one_failed_send_doesnt_stop_the_others_and_nothing_raises(monkeypatch):
    _team(monkeypatch, [{"email": "helper@gmail.com"}])
    sent = _sends(monkeypatch, fail_for=(platform_addresses.FOUNDER_FALLBACK_EMAIL.lower(),))
    assert asyncio.run(fwd.forward(PARSED, "info@mysolutionist.app", "row-1")) == 1
    assert [m["to_email"] for m in sent] == ["helper@gmail.com"]


def test_schedule_only_for_a_stored_message_that_should_go():
    assert fwd.schedule(PARSED, "info@mysolutionist.app", None) is False        # not stored
    assert fwd.schedule(PARSED, "admin@mysolutionist.app", "row-1") is False    # not a customer address
    assert fwd.schedule(PARSED, "info@mysolutionist.app", "row-1") is False     # no running loop: never raises


# ─── the inbound webhook starts it ───────────────────────────────────

class _Req:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()
        self.headers = {}

    async def body(self):
        return self._b


def test_the_inbound_webhook_forwards_mail_to_info(monkeypatch):
    import church_mail
    monkeypatch.setattr(email_sender, "_verify_resend_signature", lambda raw, headers: True)

    async def no_church(client, payload):
        return None
    monkeypatch.setattr(church_mail, "handle_inbound", no_church)

    async def body(client, mid):
        return {"text": "Hi, my card was charged twice.", "html": ""}
    monkeypatch.setattr(email_sender, "_fetch_inbound_body", body)

    async def store(client, parsed, to_address, catchall):
        return "row-9"
    monkeypatch.setattr(email_sender, "_store_platform_email", store)
    _team(monkeypatch, [{"email": "helper@gmail.com"}])
    sent = _sends(monkeypatch)
    payload = {"type": "email.received", "data": {
        "from": f"Pastor Sam <{PASTOR}>", "to": ["info@mysolutionist.app"],
        "subject": "Why was my card charged?", "email_id": "msg-9"}}

    async def run():
        out = await email_sender.inbound_email(_Req(payload))
        await asyncio.gather(*list(fwd._TASKS))
        return out
    out = asyncio.run(run())
    assert out["status"] == "platform_inbox" and out["id"] == "row-9"
    assert {m["to_email"] for m in sent} == {platform_addresses.FOUNDER_FALLBACK_EMAIL.lower(), "helper@gmail.com"}
    assert all(m["reply_to"] == "info@mysolutionist.app" for m in sent)


def test_nothing_the_writer_controls_becomes_markup_in_the_copy(monkeypatch):
    # The display name, address, subject and text are all the writer's: in a
    # copy sent from our own domain none of them may become a link or a tag
    # (M-11 re-check, must-fix 2: the footer line printed the name raw).
    _team(monkeypatch, [])
    sent = _sends(monkeypatch)
    evil = dict(PARSED, from_name='<a href="https://evil.example">Kevin</a>',
                subject='<img src=x onerror=alert(1)>', raw_text='<script>x()</script>')
    assert asyncio.run(fwd.forward(evil, "info@mysolutionist.app", "row-2")) == 1
    body = sent[0]["body"]
    assert 'href="https://evil.example"' not in body and "<img" not in body and "<script" not in body
    assert body.count("&lt;a href=&quot;https://evil.example&quot;&gt;Kevin&lt;/a&gt;") == 2   # header and footer, escaped
    assert "&lt;img src=x onerror=alert(1)&gt;" in body and "&lt;script&gt;x()&lt;/script&gt;" in body
    # the only links in the copy are ours: Mission Control and the writer's own mailto
    import re
    assert re.findall(r'href="([^"]+)"', body) == [fwd.MISSION_CONTROL_URL, f"mailto:{PASTOR}"]


@pytest.mark.parametrize("subject", ["Re: [info@] Why was my card charged?", "RE: [INFO@] x", "Fwd: [support@] x", "[billing@] x"])
def test_a_copy_coming_back_is_never_copied_again(subject):
    # A staff member answering a copy by email: it lands at info@ (the copy's
    # Reply-To) with the tag still in the subject.
    assert not fwd.should_forward("info@mysolutionist.app", "helper@gmail.com", subject)


def test_mail_from_one_of_the_people_we_copy_is_not_copied_back(monkeypatch):
    # A reply from Kevin's own mailbox or a team member's lands at info@ with
    # a fresh subject: it stays in the inbox and goes to nobody.
    _team(monkeypatch, [{"email": "helper@gmail.com"}])
    sent = _sends(monkeypatch)
    for sender in (platform_addresses.FOUNDER_FALLBACK_EMAIL, "Helper@Gmail.com"):
        reply = dict(PARSED, from_email=sender, subject="About your card", message_id=f"m-{sender}")
        assert asyncio.run(fwd.forward(reply, "info@mysolutionist.app", "row-3")) == 0
    assert sent == []
