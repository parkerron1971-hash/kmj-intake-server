"""REACH_SOCIAL: the Reach redesign's one switch (M-18 step 3).

Built dark: off by default, so every business sees today's Reach until
Kevin's word changes the default. At `owner` it opens for the platform
owner's login and for every login at a business he owns (so a volunteer
there can try Send for a yes). The app asks GET /reach/status; a login
with no seat at the business hears no, never a refusal it must tell apart.
Made-up people and a made-up church only.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.routing import Match

import reach_social
from auth_supabase import AuthedUser, require_user

OWNER_EMAIL = "owner@platform.test"
GRACE_GROVE = "6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b"
KAYLA = AuthedUser(id="00000000-0000-4000-8000-000000000101", email="kayla@gracegrove.test", role="authenticated")
PLATFORM_OWNER = AuthedUser(id="00000000-0000-4000-8000-000000000001", email=OWNER_EMAIL, role="authenticated")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("REACH_SOCIAL", raising=False)
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", OWNER_EMAIL)


def _owned_by_platform(monkeypatch, yes: bool):
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda biz_id: yes and str(biz_id) == GRACE_GROVE)


# ─── The switch ──────────────────────────────────────────────────────

def test_it_is_built_dark():
    assert reach_social.DEFAULT == "off"
    assert reach_social.mode() == "off"


@pytest.mark.parametrize("raw,want", [("on", "on"), (" OWNER ", "owner"), ("off", "off"),
                                       ("yes", "off"), ("preview", "off"), ("", "off")])
def test_a_value_it_does_not_know_reads_as_off(monkeypatch, raw, want):
    monkeypatch.setenv("REACH_SOCIAL", raw)
    assert reach_social.mode() == want


def test_off_is_nobody(monkeypatch):
    _owned_by_platform(monkeypatch, True)
    assert not reach_social.open_for(PLATFORM_OWNER, GRACE_GROVE)
    assert not reach_social.open_for(KAYLA, GRACE_GROVE)


def test_owner_is_the_platform_owner_and_everyone_at_his_businesses(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "owner")
    _owned_by_platform(monkeypatch, True)
    assert reach_social.open_to(PLATFORM_OWNER)
    assert not reach_social.open_to(KAYLA)
    # Kayla volunteers at a business the platform owner owns: she sees it there...
    assert reach_social.open_for(KAYLA, GRACE_GROVE)
    # ...and nowhere else.
    assert not reach_social.open_for(KAYLA, "11111111-2222-4333-8444-555555555555")


def test_on_is_everyone(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "on")
    _owned_by_platform(monkeypatch, False)
    assert reach_social.open_for(KAYLA, "11111111-2222-4333-8444-555555555555")


# ─── What the app asks ───────────────────────────────────────────────

def _client(monkeypatch, user, seat: bool) -> TestClient:
    import business_access

    def access(biz_id, who, min_role="viewer"):
        if not seat:
            raise HTTPException(404, "not found")
        return "member"
    monkeypatch.setattr(business_access, "assert_access", access)
    app = FastAPI()
    app.include_router(reach_social.router)
    app.dependency_overrides[require_user] = lambda: user
    return TestClient(app)


@pytest.mark.parametrize("mode,seat,want", [
    ("off", True, False),
    ("owner", True, True),     # a business the platform owner owns
    ("on", True, True),
    ("on", False, False),      # no seat there: no, not a 404
])
def test_status_says_it_for_this_login_at_this_business(monkeypatch, mode, seat, want):
    monkeypatch.setenv("REACH_SOCIAL", mode)
    _owned_by_platform(monkeypatch, True)
    r = _client(monkeypatch, KAYLA, seat).get("/reach/status", params={"business_id": GRACE_GROVE})
    assert r.status_code == 200
    assert r.json() == {"on": want}


def test_status_checks_the_seat_before_it_answers(monkeypatch):
    """At `on` the answer would be yes for anyone; a stranger still hears no."""
    monkeypatch.setenv("REACH_SOCIAL", "on")
    r = _client(monkeypatch, KAYLA, False).get("/reach/status", params={"business_id": GRACE_GROVE})
    assert r.json() == {"on": False}


def test_the_live_app_routes_the_status_here():
    import kmj_intake_automation as kia
    scope = {"type": "http", "method": "GET", "path": "/reach/status", "root_path": "",
             "query_string": b"", "headers": []}
    route = next((r for r in kia.app.router.routes if r.matches(scope)[0] == Match.FULL), None)
    assert route is not None and route.endpoint.__module__ == "reach_social"


def test_the_switch_list_has_its_row():
    import json
    rows = json.loads((pathlib.Path(__file__).resolve().parent.parent / "feature_switches.json")
                      .read_text(encoding="utf-8"))["switches"]
    row = next(r for r in rows if r["name"] == "REACH_SOCIAL")
    assert row["modules"] == ["reach_social.py"]
    assert row["owner_since"] is None and row["test"]


def test_whats_new_can_wait_on_the_switch(monkeypatch):
    """The app's What's New entry for Social media says needs 'reach_social':
    a key the server doesn't know counts as off, so the news (and Chief's
    word of it) would never show, even at launch (M-18 review)."""
    import platform_updates
    assert platform_updates.SWITCHES["reach_social"] == "reach_social"
    for raw, want in (("on", "on"), ("owner", "owner"), ("off", "off"), ("maybe", "off")):
        monkeypatch.setenv("REACH_SOCIAL", raw)
        assert platform_updates.switch_mode("reach_social") == want

