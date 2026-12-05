"""A switched-off card takes nothing, and says what its office chose.

2026-12-05: Love City's "Oh Give Thanks: Meal Delivery" card was switched
off when deliveries were full. Its link showed the closed page, but POST
/intake/submit never read is_active, so a page opened from Facebook
before the switch still sent, and was taken. The closed page also could
only say "check back soon", which is wrong for a card that is full.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import form_page_renderer  # noqa: E402
import intake_endpoint  # noqa: E402

BIZ = "biz-1"
FULL = "Deliveries are full for today. You're still welcome to come by for a free takeout meal, 3 to 7 PM."


def _form(active, settings=None):
    return {"id": "f1", "business_id": BIZ, "name": "Meal Delivery", "form_type": "general",
            "is_active": active, "fields": [{"name": "name", "label": "Full Name"}],
            "settings": settings if settings is not None else {}}


class _Req:
    headers = {}
    client = None


def _submit(form, data, monkeypatch):
    calls = []

    async def fake_sb(client, method, path, body=None):
        calls.append((method, path))
        if path.startswith("/intake_forms"):
            return [form]
        return []

    monkeypatch.setattr(intake_endpoint, "supabase_request", fake_sb)
    monkeypatch.setattr(intake_endpoint, "_intake_rate_ok", lambda ip: True)
    monkeypatch.setattr(intake_endpoint, "get_supabase_url", lambda: "https://x.supabase.co")
    monkeypatch.setattr(intake_endpoint, "get_supabase_anon", lambda: "anon")
    monkeypatch.setattr(intake_endpoint.rate_limit, "trusted_client_ip", lambda request: "1.2.3.4")
    req = intake_endpoint.IntakeSubmission(form_id="f1", business_id=BIZ, data=data)
    return calls, (lambda: asyncio.run(intake_endpoint.submit_intake(req, _Req())))


def test_a_switched_off_card_refuses_a_send_with_its_own_words(monkeypatch):
    calls, run = _submit(_form(False, {"closed_message": FULL}), {"name": "Ada", "phone": "2315550100"},
                         monkeypatch)
    with pytest.raises(HTTPException) as got:
        run()
    assert got.value.status_code == 409
    assert got.value.detail == FULL
    assert all(method == "GET" for method, _ in calls), calls   # nothing written


def test_a_switched_off_card_without_words_says_the_default(monkeypatch):
    _, run = _submit(_form(False), {"name": "Ada"}, monkeypatch)
    with pytest.raises(HTTPException) as got:
        run()
    assert got.value.status_code == 409
    assert got.value.detail == form_page_renderer.CLOSED_DEFAULT


def test_a_card_that_is_on_goes_past_the_switch(monkeypatch):
    """The negative control: an open card reaches the honeypot (which
    drops this bot-filled send with a 200), so the gate didn't stop it."""
    for active in (True, None):
        form = _form(active)
        if active is None:
            form.pop("is_active")
        _, run = _submit(form, {"name": "Ada", "sol-hp": "bot"}, monkeypatch)
        assert run() == {"status": "ok", "contact_id": None, "queued": False}


def test_the_closed_page_says_the_cards_own_words():
    page = form_page_renderer.render_closed_page(
        {"id": BIZ, "name": "Love City Church", "settings": {}},
        _form(False, {"closed_message": "Full <b>today</b>.\n\n  Come   by!"}),
        canonical_url="https://lovecityc.com/public/widget/form/f1")
    assert "Full &lt;b&gt;today&lt;/b&gt;. Come by!" in page
    assert "<b>today</b>" not in page
    assert "check back soon" not in page


def test_the_closed_page_default_is_unchanged():
    page = form_page_renderer.render_closed_page(
        {"id": BIZ, "name": "Love City Church", "settings": {}}, _form(False),
        canonical_url="https://lovecityc.com/public/widget/form/f1")
    assert "This form isn’t taking answers right now. Please check back soon." in page


def test_closed_words_are_short_and_plain():
    assert form_page_renderer.closed_words({"settings": {"closed_message": "x" * 900}}) == "x" * 300
    assert form_page_renderer.closed_words({"settings": {"closed_message": "   "}}) == form_page_renderer.CLOSED_DEFAULT
    assert form_page_renderer.closed_words({"settings": None}) == form_page_renderer.CLOSED_DEFAULT
