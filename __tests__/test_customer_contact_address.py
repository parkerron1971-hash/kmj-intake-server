"""Customers see info@mysolutionist.app, never the owner's own mailbox (Kevin, 2026-11-28).

"Replace kmjcreativesolution@gmail.com with info@mysolutionist.app everywhere
a CUSTOMER sees it." The site and the legal pages already printed
platform_addresses.public_contact_email(); the SMS HELP replies and the
platform's outreach email (its Reply-To) still carried the Gmail. Identity
checks (PLATFORM_OWNER_EMAIL: who the platform owner is) are not addresses
and are untouched: changing them would lock the owner out.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sms_routing  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GMAIL = "kmjcreativesolution@gmail.com"


def test_a_help_reply_prints_info(monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    monkeypatch.delenv("PUBLIC_CONTACT_EMAIL", raising=False)
    monkeypatch.setenv("INBOUND_EMAIL_DOMAIN", "mysolutionist.app")
    assert sms_routing._support_email() == "info@mysolutionist.app"
    monkeypatch.delenv("INBOUND_EMAIL_DOMAIN", raising=False)
    assert sms_routing._support_email() == "info@mysolutionist.app"       # never the Gmail
    monkeypatch.setenv("SUPPORT_EMAIL", "help@church.example")
    assert sms_routing._support_email() == "help@church.example"          # an explicit override still wins


def test_no_customer_facing_module_carries_the_owner_mailbox():
    for name in ("sms_routing.py", "platform_chief_actions.py", "marketing_pages.py", "legal_content.py"):
        assert GMAIL not in open(os.path.join(ROOT, name), encoding="utf-8").read(), name


def test_the_outreach_email_replies_to_the_public_address():
    src = open(os.path.join(ROOT, "platform_chief_actions.py"), encoding="utf-8").read()
    assert "reply_to=platform_addresses.public_contact_email()," in src
    assert 'reply_to=os.environ.get("PLATFORM_OWNER_EMAIL"' not in src


def test_identity_checks_still_name_the_owner_login():
    # Who the platform owner IS stays the owner's login (lead_admin and the rest).
    import lead_admin
    assert lead_admin.PLATFORM_OWNER_EMAIL == (os.environ.get("PLATFORM_OWNER_EMAIL") or GMAIL).lower()
