"""Every office login has areas its church picked (church_pick_areas, M-23 step 2).

Chief asks the owner or an Admin, at most once a week each, to pick areas for the office logins with none and to
confirm or change the ones with only Chief's guess, in the app's words (#1837). An office login invited at a church
carries a lane or areas, unless it's an Admin. Both only where PICK_AREAS is open for the church: every church by
default since 2026-12-09 (the suite keeps owner, conftest).
"""
from __future__ import annotations

import asyncio
import pathlib
import sys

_here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_here.parent))
sys.path.insert(0, str(_here))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import church_pick_areas as cpa  # noqa: E402

CHURCH = {"id": "b1", "name": "Grace Hill Church", "type": "church", "owner_id": "owner1", "settings": {}}
SHOP = {"id": "b2", "name": "Bloom Studio", "type": "salon", "owner_id": "owner1", "settings": {}}


# ─── The words ────────────────────────────────────────────────────────

def test_no_areas_is_said_in_the_apps_words():
    assert cpa.none_line(["Jordan Ellis", "Maria Santos"]) == (
        "Two office logins still see the whole church because no areas are picked for them: Jordan Ellis and "
        "Maria Santos. Want to pick their areas? It's one step on Logins & areas, under Office logins, and nothing "
        "else about their logins changes.")


def test_one_login_and_many():
    assert cpa.none_line(["Jordan Ellis"]).startswith(
        "One office login still sees the whole church because no areas are picked for them: Jordan Ellis. ")
    assert "Ann, Bo, Cy and 2 more." in cpa.none_line(["Ann", "Bo", "Cy", "Di", "Ed"])
    assert cpa.none_line([f"P{i}" for i in range(12)]).startswith("12 office logins still see")


def test_a_guess_is_confirm_or_change():
    assert cpa.guess_line(["Jordan Ellis", "Maria Santos"]) == (
        "Two office logins see only the areas Chief guessed for them: Jordan Ellis and Maria Santos. Want to "
        "confirm or change them? It's their sheet on Logins & areas, under Office logins, and nothing else about "
        "their logins changes.")


# ─── Chief asks, once a week ──────────────────────────────────────────

LOGINS = [
    {"name": "Jordan Ellis", "email": "j@x.org", "role": "manager", "by": "none"},
    {"name": "", "email": "maria@x.org", "role": "member", "by": "none"},
    {"name": "Ruth Ade", "email": "r@x.org", "role": "manager", "by": "guess"},
    {"name": "Sam Lee", "email": "s@x.org", "role": "manager", "by": "picked"},
    {"name": "Tia Fox", "email": "t@x.org", "role": "admin", "by": "all"},
]


@pytest.fixture
def ask(monkeypatch):
    import church_areas
    import church_follow_up
    import rate_limit
    state = {"builds": 0, "taken": [], "logins": list(LOGINS), "fail": False}

    def build(business):
        state["builds"] += 1
        if state["fail"]:
            raise HTTPException(503, "The areas couldn't be read just now. Try again.")
        return {"logins": state["logins"]}

    def take(bucket, key, **kw):
        state["taken"].append((bucket, key))
        return state["taken"].count((bucket, key)) == 1

    monkeypatch.setenv("PICK_AREAS", "owner")
    monkeypatch.setattr(cpa, "open_for", lambda bid: bid == "b1")
    monkeypatch.setattr(church_areas, "mode", lambda: "on")
    monkeypatch.setattr(church_areas, "build", build)
    monkeypatch.setattr(church_follow_up, "is_church", lambda b: (b or {}).get("type") == "church")
    monkeypatch.setattr(rate_limit, "allow_strict", take)
    cpa._SAID.clear()
    cpa._MAP.clear()
    yield state
    cpa._SAID.clear()
    cpa._MAP.clear()


def test_the_owner_is_asked_once_with_both_lines(ask):
    got = cpa.turn_line(CHURCH, "owner1")
    assert got.startswith("OFFICE LOGINS TO PLACE")
    assert "Two office logins still see the whole church because no areas are picked for them: Jordan Ellis and " \
           "maria@x.org." in got
    assert "One office login sees only the areas Chief guessed for them: Ruth Ade." in got
    assert "Sam Lee" not in got and "Tia Fox" not in got
    assert ask["taken"] == [("pick_areas_ask", "b1:owner1")]
    assert cpa.turn_line(CHURCH, "owner1") == ""


def test_not_again_this_week_on_another_replica_either(ask):
    assert cpa.turn_line(CHURCH, "owner1")
    cpa._SAID.clear()                        # another replica: the shared week says no
    cpa._MAP.clear()
    assert cpa.turn_line(CHURCH, "owner1") == ""


def test_an_admin_is_asked_and_a_manager_is_not_by_the_turns_own_role(ask, monkeypatch):
    import business_users_router
    monkeypatch.setattr(business_users_router, "role_of", lambda *a: 1 / 0)    # the turn's role is never read again
    assert cpa.turn_line(CHURCH, "admin1", {"role": "admin", "name": "Tia"})
    builds = ask["builds"]
    assert cpa.turn_line(CHURCH, "mgr1", {"role": "manager"}) == ""
    assert cpa.turn_line(CHURCH, "admin2") == "", "no role known for the turn: no ask"
    assert ask["builds"] == builds


def test_nothing_to_place_says_nothing_and_keeps_the_week(ask):
    ask["logins"] = [l for l in LOGINS if l["by"] in ("picked", "all")]
    assert cpa.turn_line(CHURCH, "owner1") == "" and ask["taken"] == []


def test_a_map_that_cant_be_read_says_nothing(ask):
    ask["fail"] = True
    assert cpa.turn_line(CHURCH, "owner1") == "" and ask["taken"] == []


def test_the_map_is_read_once_an_hour_for_a_church(ask):
    assert cpa.turn_line(CHURCH, "owner1")
    assert cpa.turn_line(CHURCH, "admin1", {"role": "admin"})
    assert ask["builds"] == 1


def test_closed_off_or_not_a_church_says_nothing(ask, monkeypatch):
    assert cpa.turn_line(SHOP, "owner1") == ""
    monkeypatch.setattr(cpa, "open_for", lambda bid: False)
    assert cpa.turn_line(CHURCH, "owner1") == ""
    import church_areas
    monkeypatch.setattr(cpa, "open_for", lambda bid: True)
    monkeypatch.setattr(church_areas, "mode", lambda: "owner")
    assert cpa.turn_line(CHURCH, "owner1") == ""
    assert ask["builds"] == 0


def test_a_turn_line_never_raises(ask, monkeypatch):
    monkeypatch.setattr(cpa, "_turn_line", lambda b, u, w: 1 / 0)
    assert cpa.turn_line(CHURCH, "owner1") == ""


def test_the_switch():
    import os
    old = os.environ.pop("PICK_AREAS", None)
    try:
        assert cpa.mode() == "on", "every church since 2026-12-09"
        for v, want in (("owner", "owner"), (" OFF ", "off"), ("maybe", "off")):
            os.environ["PICK_AREAS"] = v
            assert cpa.mode() == want
        os.environ["PICK_AREAS"] = "off"
        assert cpa.open_for("b1") is False
    finally:
        os.environ.pop("PICK_AREAS", None)
        if old is not None:
            os.environ["PICK_AREAS"] = old


# ─── The invite ───────────────────────────────────────────────────────

@pytest.fixture
def open_church(monkeypatch):
    import church_areas
    import church_follow_up
    monkeypatch.setattr(cpa, "open_for", lambda bid: True)
    monkeypatch.setattr(church_areas, "mode", lambda: "on")
    monkeypatch.setattr(church_follow_up, "is_church", lambda b: (b or {}).get("type") == "church")


@pytest.mark.parametrize("role", ["manager", "member", "viewer"])
def test_an_office_login_needs_a_lane_or_areas(open_church, role):
    with pytest.raises(HTTPException) as e:
        cpa.invite_areas(CHURCH, role=role, lane=None, areas=None)
    assert e.value.status_code == 400 and "Pick at least one area" in e.value.detail


def test_areas_on_the_invite_are_kept_in_order_and_never_giving(open_church):
    assert cpa.invite_areas(CHURCH, role="manager", lane=None, areas=["office", "people_care"]) == \
        ["people_care", "office"]
    for bad in (["giving_money"], [], ["the_moon"], "people_care"):
        with pytest.raises(HTTPException) as e:
            cpa.invite_areas(CHURCH, role="manager", lane=None, areas=bad)
        assert e.value.status_code == 400


def test_a_lane_or_an_admin_needs_nothing_more(open_church):
    lane = {"key": "people_care", "role": "manager", "areas": ["people_care"]}
    assert cpa.invite_areas(CHURCH, role="manager", lane=lane, areas=None) is None
    assert cpa.invite_areas(CHURCH, role="manager", lane=lane, areas=["office"]) is None, "the lane wins"
    assert cpa.invite_areas(CHURCH, role="admin", lane=None, areas=None) is None
    with pytest.raises(HTTPException):
        cpa.invite_areas(CHURCH, role="admin", lane=None, areas=["office"])


def test_closed_or_not_a_church_invites_as_before(open_church, monkeypatch):
    assert cpa.invite_areas(SHOP, role="member", lane=None, areas=None) is None
    with pytest.raises(HTTPException):
        cpa.invite_areas(SHOP, role="member", lane=None, areas=["office"])
    monkeypatch.setattr(cpa, "open_for", lambda bid: False)
    assert cpa.invite_areas(CHURCH, role="manager", lane=None, areas=None) is None
    assert cpa.invite_areas(CHURCH, role="manager", lane=None, areas=["office"]) == ["office"], \
        "areas picked on an invite are kept whatever the switch says"


# ─── The invite route ─────────────────────────────────────────────────

@pytest.fixture
def route(monkeypatch, open_church):
    import os
    os.environ.setdefault("AUDITOR_LINK_SECRET", "test-secret-for-step-up")
    import business_users_router as bu
    import ledger_unlock
    import sb_clients
    from test_i2_gl_sync import FakeSB
    fb = FakeSB()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", fb.get)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda p, b, prefer="rep": fb.post(p, b, prefer))
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", fb.patch)
    fb.rows("businesses").append({"id": "b1", "owner_id": "owner1", "name": "Grace Hill Church", "type": "church",
                                  "settings": {}, "subscription_status": None, "subscription_plan": None})

    async def no_email(*a, **k):
        return {"email_sent": False, "accept_url": "", "church_email": None}
    monkeypatch.setattr(bu, "send_invite_email", no_email)

    def call(body):
        tok = ledger_unlock.mint("owner1", ledger_unlock.SCOPE_ACCESS, "b1")["token"]
        req = type("R", (), {"headers": {ledger_unlock.UNLOCK_HEADER: tok}})()
        return asyncio.run(bu.invite("b1", bu.InviteBody(**body), req, type("U", (), {"id": "owner1"})()))
    return fb, call


def test_the_invite_route_refuses_an_office_login_with_no_areas_and_keeps_picked_ones(route):
    fb, call = route
    with pytest.raises(HTTPException) as e:
        call({"email": "jordan@x.org", "role": "manager"})
    assert e.value.status_code == 400
    assert not any(r.get("invited_email") == "jordan@x.org" for r in fb.rows("business_users"))
    out = call({"email": "maria@x.org", "role": "manager", "areas": ["people_care", "kids_youth"]})
    assert out["member"]["areas"] == ["people_care", "kids_youth"] and out["lane"] is None
    admin = call({"email": "tia@x.org", "role": "admin"})
    assert admin["member"]["role"] == "admin" and "areas" not in admin["member"]
