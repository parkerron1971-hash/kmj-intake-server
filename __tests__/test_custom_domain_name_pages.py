"""The pages a site serves in its business's own name answer on its own domain too (2026-12-05).

/new and /new/<code> (a church's New here card), /texts (the texts sign-up page) and /texting-terms,
/texting-privacy were only routed on the subdomain (_serve_site_by_slug). New here's links and the texting
registration's terms links are built on the church's own domain first, so on lovecityc.com every guest's card
link, and the terms page the phone companies' reviewers open, was the site's 404. Both entry points now ask
one helper (_serve_name_pages), so they can't drift apart again.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import new_here  # noqa: E402
import no_card_trial  # noqa: E402
import public_site  # noqa: E402
import texting_registration  # noqa: E402

SITE = {"html_content": "<html><body>home</body></html>", "slug": "grace", "business_id": "b1",
        "site_config": {"custom_domain": "grace.example"}}


@pytest.fixture()
def site(monkeypatch):
    async def fake_sb(client, path):
        if "custom_domain=eq.grace.example" in path or "slug=eq.grace&" in path:
            return [dict(SITE)]
        return []

    async def shown(client, business_id):
        return False

    monkeypatch.setattr(public_site, "_sb", fake_sb)
    monkeypatch.setattr(no_card_trial, "site_hidden", shown)
    seen = []

    async def card(business_id, path, query=""):
        seen.append((business_id, path, query))
        return ("<h1>Welcome</h1>", 404 if path.endswith("NOPE2345") else 200)

    async def texting(business_id, kind, *, note=None):
        seen.append((business_id, kind, note))
        return f"<h1>{kind}</h1>"

    monkeypatch.setattr(new_here, "page_for", card)
    monkeypatch.setattr(texting_registration, "page_for", texting)
    return seen


def _domain(path: str, query: str = ""):
    return asyncio.run(public_site._serve_site_by_custom_domain("grace.example", path, query=query))


def _slug(path: str, query: str = ""):
    return asyncio.run(public_site._serve_site_by_slug("grace", path, query=query))


def test_the_new_here_card_answers_on_the_churchs_own_domain(site):
    got = _domain("/new/ABCD2345", "note=name")
    assert got.status_code == 200 and b"Welcome" in got.body
    assert site == [("b1", "/new/ABCD2345", "note=name")]
    assert "no-store" in got.headers.get("cache-control", "")


def test_a_code_new_here_does_not_know_keeps_its_own_status(site):
    assert _domain("/new/NOPE2345").status_code == 404


def test_the_bare_card_address_answers_too(site):
    got = _domain("/new/")
    assert got.status_code == 200 and site[0][1] == "/new"


def test_texting_terms_privacy_and_signup_answer_on_the_churchs_own_domain(site):
    assert b"terms" in _domain("/texting-terms").body
    assert b"privacy" in _domain("/texting-privacy").body
    assert b"signup" in _domain("/texts", "note=sent").body
    assert ("b1", "signup", "sent") in site


def test_a_texting_page_that_is_not_there_is_still_a_404(site, monkeypatch):
    async def none(business_id, kind, *, note=None):
        return None

    monkeypatch.setattr(texting_registration, "page_for", none)
    with pytest.raises(HTTPException) as e:
        _domain("/texting-terms")
    assert e.value.status_code == 404


def test_not_a_new_here_church_serves_the_address_as_before(site, monkeypatch):
    async def none(business_id, path, query=""):
        return None

    monkeypatch.setattr(new_here, "page_for", none)
    got = _domain("/new")
    assert got is None or b"Welcome" not in getattr(got, "body", b"")


def test_the_subdomain_still_serves_the_same_pages(site):
    assert _slug("/new/ABCD2345").status_code == 200
    assert b"terms" in _slug("/texting-terms").body
    assert b"signup" in _slug("/texts").body


def test_paths_that_only_start_with_new_are_not_the_card():
    assert new_here.is_card_path("/new") and new_here.is_card_path("/new/ABCD2345")
    assert not new_here.is_card_path("/news") and not new_here.is_card_path("/newsletter")
