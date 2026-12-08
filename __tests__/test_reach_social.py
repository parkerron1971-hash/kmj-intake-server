"""REACH_SOCIAL: the Reach redesign's one switch (M-18 step 3).

Built dark (off), launched for every church on Kevin's yes (2026-12-08): on
by default, and on means every login at a church plus everything `owner`
opens; any other business keeps today's Reach. At `owner` it opens for the
platform owner's login and for every login at a business he owns (so a
volunteer there can try Send for a yes). The app asks GET /reach/status; a login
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
HOPE_CHAPEL = "2b3c4d5e-6f70-4182-9a3b-4c5d6e7f8091"    # a church the platform owner doesn't own
OWNERS_SHOP = "3c4d5e6f-7081-4293-8a4b-5c6d7e8f9012"    # a business he owns that isn't a church
CORNER_CUTS = "4d5e6f70-8192-43a4-9b5c-6d7e8f901234"    # someone else's business that isn't a church
ODD_KIND = "5e6f7081-92a3-44b5-8c6d-7e8f90123456"       # a type the server can't place
KAYLA = AuthedUser(id="00000000-0000-4000-8000-000000000101", email="kayla@gracegrove.test", role="authenticated")
PLATFORM_OWNER = AuthedUser(id="00000000-0000-4000-8000-000000000001", email=OWNER_EMAIL, role="authenticated")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("REACH_SOCIAL", raising=False)
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", OWNER_EMAIL)
    monkeypatch.setattr(reach_social, "_CHURCH", {})


def _owned_by_platform(monkeypatch, yes: bool):
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda biz_id: yes and str(biz_id) == GRACE_GROVE)


# ─── The switch ──────────────────────────────────────────────────────

def test_it_is_on_by_default():
    assert reach_social.DEFAULT == "on"
    assert reach_social.mode() == "on"


@pytest.mark.parametrize("raw,want", [("on", "on"), (" OWNER ", "owner"), ("off", "off"),
                                       ("yes", "off"), ("preview", "off"), ("", "on")])
def test_a_value_it_does_not_know_reads_as_off(monkeypatch, raw, want):
    monkeypatch.setenv("REACH_SOCIAL", raw)
    assert reach_social.mode() == want


def test_off_is_nobody(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "off")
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


# ─── On: every church, and what owner opens ──────────────────────────

TYPES = {GRACE_GROVE: "church", HOPE_CHAPEL: "church", OWNERS_SHOP: "barbershop", CORNER_CUTS: "barbershop",
         ODD_KIND: "made-up-kind"}


def _businesses(monkeypatch, types=None, owned=(GRACE_GROVE, OWNERS_SHOP)):
    """Each business's type as the server would read it, and the ones the platform owner owns. Returns the
    reads made, so a test can see what was kept."""
    import member_asks
    import sb_clients
    types = TYPES if types is None else types
    reads = []

    def get(path, *a, **k):
        reads.append(path)
        bid = path.split("id=eq.", 1)[1].split("&", 1)[0]
        got = types.get(bid)
        if isinstance(got, Exception):
            raise got
        if got is None or got == []:
            return got                          # the read failed (None), or no such business ([])
        return [{"type": got}]
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(member_asks, "platform_church", lambda biz_id: str(biz_id) in owned)
    return reads


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("REACH_SOCIAL", "on")


def test_on_opens_every_login_at_a_church(monkeypatch, on):
    _businesses(monkeypatch)
    assert reach_social.church_here(HOPE_CHAPEL)
    assert reach_social.open_for(KAYLA, HOPE_CHAPEL)          # a church the platform owner doesn't own
    assert reach_social.open_for(KAYLA, GRACE_GROVE)          # and one he does


def test_on_opens_the_platform_owners_own_business_that_isnt_a_church(monkeypatch, on):
    _businesses(monkeypatch)
    assert not reach_social.church_here(OWNERS_SHOP)
    assert reach_social.open_for(KAYLA, OWNERS_SHOP)          # what owner opened, on keeps
    assert reach_social.open_for(PLATFORM_OWNER, CORNER_CUTS)  # the platform owner's own login, as at owner


def test_on_leaves_someone_elses_business_that_isnt_a_church_as_today(monkeypatch, on):
    _businesses(monkeypatch)
    assert not reach_social.open_for(KAYLA, CORNER_CUTS)
    assert not reach_social.open_to(KAYLA)


def test_on_a_type_it_cannot_place_is_today(monkeypatch, on):
    _businesses(monkeypatch)
    assert not reach_social.open_for(KAYLA, ODD_KIND)


@pytest.mark.parametrize("read", [None, RuntimeError("the read failed")])
def test_on_a_failed_read_is_a_no_for_this_turn_and_is_asked_again(monkeypatch, on, read):
    """Chief's turn and What's New: a read that failed is a no for now, never kept."""
    _businesses(monkeypatch, types={HOPE_CHAPEL: read}, owned=())
    assert reach_social.church_answer(HOPE_CHAPEL) is None
    assert not reach_social.open_for(KAYLA, HOPE_CHAPEL)
    assert HOPE_CHAPEL not in reach_social._CHURCH            # a failed read isn't kept
    _businesses(monkeypatch, types={HOPE_CHAPEL: "church"}, owned=())
    assert reach_social.open_for(KAYLA, HOPE_CHAPEL)          # the next ask reads again


def test_on_no_such_business_is_a_no(monkeypatch, on):
    _businesses(monkeypatch, types={HOPE_CHAPEL: []}, owned=())
    assert reach_social.church_answer(HOPE_CHAPEL) is False
    assert not reach_social.open_for(KAYLA, HOPE_CHAPEL)


def test_on_an_id_that_isnt_one_is_no_and_reads_nothing(monkeypatch, on):
    reads = _businesses(monkeypatch, owned=())
    for bid in (None, "", "not-an-id", "x' or 1"):
        assert not reach_social.open_for(KAYLA, bid)
    assert reads == []


def test_on_the_answer_is_kept_for_ten_minutes(monkeypatch, on):
    reads = _businesses(monkeypatch)
    for _ in range(3):
        assert reach_social.church_here(HOPE_CHAPEL) and not reach_social.church_here(CORNER_CUTS)
    assert len(reads) == 2
    reach_social._CHURCH[HOPE_CHAPEL] = (reach_social._CHURCH[HOPE_CHAPEL][0] - 601, True)
    reach_social.church_here(HOPE_CHAPEL)
    assert len(reads) == 3


def test_church_here_uses_the_servers_own_rule(monkeypatch, on):
    import church_follow_up
    seen = []
    monkeypatch.setattr(church_follow_up, "is_church", lambda row: seen.append(row) or True)
    _businesses(monkeypatch, owned=())
    assert reach_social.open_for(KAYLA, CORNER_CUTS)
    assert seen == [{"type": "barbershop"}]


def test_owner_and_off_never_read_the_type(monkeypatch):
    reads = _businesses(monkeypatch, owned=(GRACE_GROVE,))
    monkeypatch.setenv("REACH_SOCIAL", "owner")
    assert not reach_social.open_for(KAYLA, HOPE_CHAPEL)      # owner is still only the platform owner's
    assert reach_social.open_for(KAYLA, GRACE_GROVE)
    monkeypatch.setenv("REACH_SOCIAL", "off")
    assert not reach_social.open_for(PLATFORM_OWNER, GRACE_GROVE)
    assert reads == []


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


@pytest.mark.parametrize("mode,biz,seat,want", [
    ("off", GRACE_GROVE, True, False),
    ("owner", GRACE_GROVE, True, True),     # a business the platform owner owns
    ("owner", HOPE_CHAPEL, True, False),    # another church, at owner: not yet
    ("on", HOPE_CHAPEL, True, True),        # every church
    ("on", OWNERS_SHOP, True, True),        # the platform owner's own, not a church
    ("on", CORNER_CUTS, True, False),       # someone else's, not a church: today's Reach
    ("on", HOPE_CHAPEL, False, False),      # no seat there: no, not a 404
])
def test_status_says_it_for_this_login_at_this_business(monkeypatch, mode, biz, seat, want):
    monkeypatch.setenv("REACH_SOCIAL", mode)
    _businesses(monkeypatch)
    r = _client(monkeypatch, KAYLA, seat).get("/reach/status", params={"business_id": biz})
    assert r.status_code == 200
    assert r.json() == {"on": want}


@pytest.mark.parametrize("read", [None, RuntimeError("the read failed")])
def test_status_says_it_cant_tell_when_the_read_fails_never_no(monkeypatch, on, read):
    """The app keeps an OK {"on": false} for the whole visit, so a failed read would hide the page from a church
    until a reload. It answers 503 instead: the app reads any answer that isn't OK as a no for now, not kept,
    and asks again (reachSocial.ts askReachSocialOn)."""
    _businesses(monkeypatch, types={HOPE_CHAPEL: read}, owned=())
    client = _client(monkeypatch, KAYLA, True)
    r = client.get("/reach/status", params={"business_id": HOPE_CHAPEL})
    assert r.status_code == 503
    _businesses(monkeypatch, types={HOPE_CHAPEL: "church"}, owned=())
    r = client.get("/reach/status", params={"business_id": HOPE_CHAPEL})
    assert r.status_code == 200 and r.json() == {"on": True}


def test_status_a_failed_type_read_still_opens_what_owner_opens(monkeypatch, on):
    _businesses(monkeypatch, types={OWNERS_SHOP: None})
    r = _client(monkeypatch, KAYLA, True).get("/reach/status", params={"business_id": OWNERS_SHOP})
    assert r.status_code == 200 and r.json() == {"on": True}
    r = _client(monkeypatch, PLATFORM_OWNER, True).get("/reach/status", params={"business_id": CORNER_CUTS})
    assert r.status_code == 200 and r.json() == {"on": True}


@pytest.mark.parametrize("mode", ["owner", "off"])
def test_status_never_says_cant_tell_where_it_reads_no_type(monkeypatch, mode):
    monkeypatch.setenv("REACH_SOCIAL", mode)
    _businesses(monkeypatch, types={HOPE_CHAPEL: None}, owned=())
    r = _client(monkeypatch, KAYLA, True).get("/reach/status", params={"business_id": HOPE_CHAPEL})
    assert r.status_code == 200 and r.json() == {"on": False}


def test_status_a_bad_id_is_no_not_cant_tell(monkeypatch, on):
    _businesses(monkeypatch, owned=())
    r = _client(monkeypatch, KAYLA, True).get("/reach/status", params={"business_id": "not-an-id"})
    assert r.status_code == 200 and r.json() == {"on": False}


def test_status_checks_the_seat_before_it_answers(monkeypatch):
    """At `on` the answer would be yes at a church; a stranger still hears no."""
    monkeypatch.setenv("REACH_SOCIAL", "on")
    _businesses(monkeypatch)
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


@pytest.mark.parametrize("mode,biz,want", [
    ("on", HOPE_CHAPEL, True), ("on", OWNERS_SHOP, True), ("on", CORNER_CUTS, False), ("on", ODD_KIND, False),
    ("owner", GRACE_GROVE, True), ("owner", HOPE_CHAPEL, False), ("off", GRACE_GROVE, False), ("on", "", False),
])
def test_whats_new_shows_the_news_only_where_the_page_changed(monkeypatch, mode, biz, want):
    """The news ("Social media is one place") shows where the new page is: every church and the platform
    owner's own businesses, never someone else's business that kept today's Reach."""
    import platform_updates
    monkeypatch.setenv("REACH_SOCIAL", mode)
    _businesses(monkeypatch)
    assert platform_updates.switch_on("reach_social", biz) is want


def test_whats_new_reads_a_failed_check_as_off(monkeypatch, on):
    import platform_updates
    _businesses(monkeypatch, types={HOPE_CHAPEL: None}, owned=())
    assert platform_updates.switch_on("reach_social", HOPE_CHAPEL) is False   # a failed read: no, this time
    monkeypatch.setattr(reach_social, "business_open", lambda biz_id: 1 / 0)
    assert platform_updates.switch_on("reach_social", HOPE_CHAPEL) is False


def test_whats_new_other_switches_are_as_before(monkeypatch):
    """A feature without its own business_open still reads on as every business, owner as the platform owner's."""
    import platform_updates
    _businesses(monkeypatch)
    monkeypatch.setattr(platform_updates, "switch_mode", lambda key: "on")
    assert platform_updates.switch_on("funds", CORNER_CUTS) is True
    monkeypatch.setattr(platform_updates, "switch_mode", lambda key: "owner")
    assert platform_updates.switch_on("funds", CORNER_CUTS) is False
    assert platform_updates.switch_on("funds", OWNERS_SHOP) is True
