"""Parts of your church and the combined church menu (church_parts; Kevin, 2026-12-11).

What has to hold: off only hides, so nothing but the app's menu, Chief's words and the page itself ever asks
whether a part is on; a church that was here before keeps everything on; a new church starts with Care &
shepherding; only the owner or an Admin changes a part, one part at a time; a read that failed is never told
as a no. Made-up people and made-up churches only.
"""
from __future__ import annotations

import asyncio
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import business_access
import business_settings
import chief_church_parts as ccp
import church_parts as cp
import member_asks
import reach_social
import sb_clients
from auth_supabase import AuthedUser, UserSession, require_user

OWNER_EMAIL = "owner@platform.test"
GRACE_GROVE = "6f1c2a9e-3b4d-4e5f-8a7b-1c2d3e4f5a6b"     # a church the platform owner owns
HOPE_CHAPEL = "2b3c4d5e-6f70-4182-9a3b-4c5d6e7f8091"     # a church someone else owns
CORNER_CUTS = "4d5e6f70-8192-43a4-9b5c-6d7e8f901234"     # not a church
KAYLA = AuthedUser(id="00000000-0000-4000-8000-000000000101", email="kayla@gracegrove.test", role="authenticated")
PLATFORM = AuthedUser(id="00000000-0000-4000-8000-000000000001", email=OWNER_EMAIL, role="authenticated")


class World:
    def __init__(self):
        self.settings = {GRACE_GROVE: {}, HOPE_CHAPEL: {}, CORNER_CUTS: {}}
        self.roles = {}                      # (business, login) -> role
        self.read_fails = False


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", OWNER_EMAIL)
    monkeypatch.delenv("CHURCH_PARTS", raising=False)
    monkeypatch.delenv("CHURCH_MENU", raising=False)
    monkeypatch.setattr(reach_social, "church_answer", lambda b: str(b) in (GRACE_GROVE, HOPE_CHAPEL))
    monkeypatch.setattr(reach_social, "owner_answer", lambda b: str(b) == GRACE_GROVE)
    monkeypatch.setattr(member_asks, "platform_church", lambda b: str(b) == GRACE_GROVE)
    monkeypatch.setattr(business_access, "_resolve_role", lambda b, u: w.roles.get((b, u)))
    import business_users_router
    monkeypatch.setattr(business_users_router, "role_of", lambda b, u: w.roles.get((b, u)))

    def read(path):
        if w.read_fails and "select=settings" in path:
            return None
        bid = next((b for b in w.settings if b in path), None)
        return [{"id": bid, "type": "ministry", "settings": dict(w.settings[bid])}] if bid else []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", read)

    def merge(bid, set=None, drop=(), under=()):
        w.settings[bid] = business_settings.merge_at(w.settings[bid], list(under), dict(set or {}), list(drop))
        return w.settings[bid]
    monkeypatch.setattr(business_settings, "merge", merge)
    return w


def _client(user):
    app = FastAPI()
    app.include_router(cp.router)
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[sb_clients.authed_request] = lambda: UserSession(user=user, token="t")
    return TestClient(app)


def _at_owner(monkeypatch):
    """The rollback short of off: only the platform owner's own churches, and their login anywhere."""
    monkeypatch.setenv("CHURCH_PARTS", "owner")
    monkeypatch.setenv("CHURCH_MENU", "owner")


# ─── The switches ────────────────────────────────────────────────────

def test_both_are_on_for_every_church_when_unset(world):
    """Kevin, 2026-12-12: "turn the new menu on for every church"."""
    assert cp.parts_mode() == "on" and cp.menu_mode() == "on"
    assert cp.menu_open(KAYLA, HOPE_CHAPEL) and cp.parts_open(HOPE_CHAPEL)
    assert not cp.menu_open(KAYLA, CORNER_CUTS) and not cp.parts_open(CORNER_CUTS)     # never a barbershop


@pytest.mark.parametrize("raw,want", [("on", "on"), (" OWNER ", "owner"), ("off", "off"), ("yes", "off"), ("", "on")])
def test_a_typo_is_off(world, monkeypatch, raw, want):
    monkeypatch.setenv("CHURCH_PARTS", raw)
    monkeypatch.setenv("CHURCH_MENU", raw)
    assert (cp.parts_mode(), cp.menu_mode()) == (want, want)


@pytest.mark.parametrize("menu,parts,want", [("off", "on", "off"), ("owner", "on", "owner"), ("on", "owner", "owner"), ("on", "off", "off")])
def test_parts_is_never_open_wider_than_the_menu_it_hides_rows_of(world, monkeypatch, menu, parts, want):
    """CHURCH_MENU back at off is the rollback: no church is left with a part "off" that its menu still shows."""
    monkeypatch.setenv("CHURCH_MENU", menu)
    monkeypatch.setenv("CHURCH_PARTS", parts)
    assert cp.parts_mode() == want


def test_owner_is_the_platform_owners_church_and_login_and_never_a_business(world, monkeypatch):
    _at_owner(monkeypatch)
    assert cp.parts_open(GRACE_GROVE) and cp.menu_open(KAYLA, GRACE_GROVE)
    assert not cp.parts_open(HOPE_CHAPEL) and not cp.menu_open(KAYLA, HOPE_CHAPEL)
    assert cp.menu_open(PLATFORM, HOPE_CHAPEL)
    assert not cp.menu_open(PLATFORM, CORNER_CUTS)
    monkeypatch.setenv("CHURCH_PARTS", "on")
    monkeypatch.setenv("CHURCH_MENU", "on")
    assert cp.parts_open(HOPE_CHAPEL) and cp.menu_open(KAYLA, HOPE_CHAPEL)
    assert not cp.parts_open(CORNER_CUTS) and not cp.menu_open(KAYLA, CORNER_CUTS)


# ─── What's on ───────────────────────────────────────────────────────

def test_a_church_that_was_here_before_keeps_everything():
    assert cp.off_parts({}) == [] == cp.off_parts(None) == cp.off_parts({"settings": {"church_parts": "kids"}})
    assert cp.off_parts({"settings": {"church_parts": {"kids": None, "web": "no", "app": True}}}) == []
    assert cp.off_parts({"settings": {"church_parts": {"app": False, "kids": False, "nursery": False}}}) == ["kids", "app"]


def test_a_new_church_starts_with_care_only(world):
    born = cp.at_birth({"tagline": "Hi", "church_parts": {"care": False}}, "ministry", "pastor@hope.test")
    assert born["tagline"] == "Hi"
    assert cp.off_parts({"settings": born}) == [k for k in cp.PARTS if k != "care"]
    assert cp.at_birth({"a": 1, "church_parts": {"kids": False}}, "barber", "x@y.test") == {"a": 1}


def test_at_owner_only_the_platform_owners_new_church_starts_small(world, monkeypatch):
    _at_owner(monkeypatch)
    assert cp.at_birth({}, "ministry", "pastor@hope.test") == {}
    assert cp.off_parts({"settings": cp.at_birth({}, "ministry", OWNER_EMAIL)})
    monkeypatch.setenv("CHURCH_PARTS", "off")
    assert cp.at_birth({}, "ministry", OWNER_EMAIL) == {}


def test_signup_uses_it_and_an_import_keeps_its_menu():
    src = (ROOT / "launch_access.py").read_text(encoding="utf-8")
    create = src[src.index("def create_business("):]
    assert create.index("birth_settings(") < create.index("church_parts.at_birth(") < create.index('"/businesses"')
    assert "at_birth" not in (ROOT / "account_lifecycle.py").read_text(encoding="utf-8")


def test_off_only_hides():
    """No route and no runner asks whether a part is on: turning Kids off must never stop a check-in."""
    allowed = {"church_parts.py", "chief_church_parts.py", "chief_prompt.py", "chief_of_staff.py", "launch_access.py",
               "kmj_intake_automation.py", "church_findway.py"}
    users = {p.name for p in ROOT.glob("*.py")
             if re.search(r"^\s*(import church_parts|from church_parts)\b", p.read_text(encoding="utf-8", errors="ignore"), re.M)}
    assert users <= allowed, f"{sorted(users - allowed)}: an off part only leaves the menu; nothing else may follow it"


# ─── The routes ──────────────────────────────────────────────────────

def test_the_app_hears_what_this_login_has(world):
    world.roles[(GRACE_GROVE, KAYLA.id)] = "manager"
    world.settings[GRACE_GROVE] = {"church_parts": {"kids": False}}
    got = _client(KAYLA).get(f"/church/parts?business_id={GRACE_GROVE}")
    assert got.json() == {"menu": True, "parts": True, "off": ["kids"], "can_edit": False}
    world.roles[(GRACE_GROVE, KAYLA.id)] = "admin"
    assert _client(KAYLA).get(f"/church/parts?business_id={GRACE_GROVE}").json()["can_edit"] is True


def test_every_church_hears_yes_and_one_that_was_here_before_has_nothing_off(world):
    world.roles[(HOPE_CHAPEL, KAYLA.id)] = "manager"
    assert _client(KAYLA).get(f"/church/parts?business_id={HOPE_CHAPEL}").json() == {
        "menu": True, "parts": True, "off": [], "can_edit": False}


def test_a_stranger_hears_no_and_a_failed_read_is_never_a_no(world):
    no = {"menu": False, "parts": False, "off": [], "can_edit": False}
    assert _client(KAYLA).get(f"/church/parts?business_id={GRACE_GROVE}").json() == no
    world.roles[(GRACE_GROVE, KAYLA.id)] = "owner"
    world.read_fails = True
    assert _client(KAYLA).get(f"/church/parts?business_id={GRACE_GROVE}").status_code == 503


def test_cant_tell_is_a_503(world, monkeypatch):
    _at_owner(monkeypatch)
    world.roles[(HOPE_CHAPEL, KAYLA.id)] = "owner"
    assert _client(KAYLA).get(f"/church/parts?business_id={HOPE_CHAPEL}").json()["parts"] is False
    monkeypatch.setattr(reach_social, "owner_answer", lambda b: None)
    assert _client(KAYLA).get(f"/church/parts?business_id={HOPE_CHAPEL}").status_code == 503
    monkeypatch.setattr(reach_social, "church_answer", lambda b: None)
    assert _client(KAYLA).get(f"/church/parts?business_id={HOPE_CHAPEL}").status_code == 503


def test_only_the_owner_or_an_admin_changes_a_part_and_only_that_one(world):
    world.settings[GRACE_GROVE] = {"tagline": "Hi", "church_parts": {"web": False}}
    put = lambda body: _client(KAYLA).put(f"/church/parts?business_id={GRACE_GROVE}", json=body)  # noqa: E731
    for role in (None, "viewer", "member", "manager"):
        world.roles[(GRACE_GROVE, KAYLA.id)] = role
        assert put({"part": "kids", "on": False}).status_code == 404
    assert world.settings[GRACE_GROVE] == {"tagline": "Hi", "church_parts": {"web": False}}
    world.roles[(GRACE_GROVE, KAYLA.id)] = "admin"
    assert put({"part": "kids", "on": False}).json()["off"] == ["kids", "web"]
    assert put({"part": "web", "on": True}).json()["off"] == ["kids"]
    assert world.settings[GRACE_GROVE] == {"tagline": "Hi", "church_parts": {"web": True, "kids": False}}
    for bad in ({}, {"part": "nursery", "on": True}, {"part": "kids"}, {"part": "kids", "on": "no"}):
        assert put(bad).status_code == 400


def test_a_church_without_the_switch_is_refused_and_a_write_that_didnt_land_says_so(world, monkeypatch):
    _at_owner(monkeypatch)
    world.roles[(HOPE_CHAPEL, KAYLA.id)] = "owner"
    assert _client(KAYLA).put(f"/church/parts?business_id={HOPE_CHAPEL}", json={"part": "kids", "on": False}).status_code == 403
    world.roles[(GRACE_GROVE, KAYLA.id)] = "owner"
    monkeypatch.setattr(business_settings, "merge", lambda *a, **k: None)
    assert _client(KAYLA).put(f"/church/parts?business_id={GRACE_GROVE}", json={"part": "kids", "on": False}).status_code == 503


# ─── Chief ───────────────────────────────────────────────────────────

def _run(monkeypatch, world, action, role="owner", tainted=False):
    import chief_duties
    import chief_of_staff
    import chief_said_again
    monkeypatch.setattr(chief_duties, "_turn_user", lambda: KAYLA.id)
    monkeypatch.setattr(chief_of_staff, "untrusted_taint", lambda: ["a pasted page"] if tainted else [])
    monkeypatch.setattr(chief_said_again, "gate",
                        lambda *a, tainted, **k: {"type": "set_church_part", "result": "HELD", "label": "held"} if tainted else None)
    world.roles[(GRACE_GROVE, KAYLA.id)] = role
    out = asyncio.run(ccp.handle_set_church_part(None, {"id": GRACE_GROVE}, {"type": "set_church_part", **action}))
    assert out["result"] and out["label"]
    return out


def test_chief_turns_one_on_for_the_owner_and_says_so(monkeypatch, world):
    world.settings[GRACE_GROVE] = {"church_parts": {"kids": False}}
    out = _run(monkeypatch, world, {"part": "Kids", "on": True})
    assert out["changed"] and "Kids is on" in out["result"] and world.settings[GRACE_GROVE]["church_parts"] == {"kids": True}
    again = _run(monkeypatch, world, {"part": "kids"})
    assert again["changed"] is False and "already on" in again["result"]
    off = _run(monkeypatch, world, {"part": "care & shepherding", "on": False}, role="admin")
    assert "Nothing was deleted" in off["result"]


def test_chief_refuses_everyone_else_an_unattended_run_and_a_part_there_isnt(monkeypatch, world):
    for role in ("manager", "member", "viewer", None):
        out = _run(monkeypatch, world, {"part": "kids", "on": False}, role=role)
        assert out["failed"] and cp.WHO in out["result"]
    assert _run(monkeypatch, world, {"part": "kids", "on": False, "_unattended": True})["failed"]
    assert "which part" in _run(monkeypatch, world, {"part": "nursery"})["result"]
    assert _run(monkeypatch, world, {"part": "kids", "on": False}, tainted=True)["result"] == "HELD"
    assert world.settings[GRACE_GROVE] == {}


def test_the_undo_is_the_other_press():
    import action_inverse
    build = action_inverse.INVERSES["set_church_part"].build
    assert build({}, {"part": "kids", "on": True, "changed": True}) == {"type": "set_church_part", "part": "kids", "on": False}
    assert build({}, {"part": "kids", "on": True, "changed": False}) is None


def test_chief_is_told_what_is_off_only_where_it_is_open(world, monkeypatch):
    assert "Kids" in cp.chief_block({"id": HOPE_CHAPEL, "settings": {"church_parts": {"kids": False}}})
    assert cp.chief_block({"id": CORNER_CUTS, "settings": {"church_parts": {"kids": False}}}) == ""
    _at_owner(monkeypatch)
    assert cp.chief_block({"id": HOPE_CHAPEL, "settings": {"church_parts": {"kids": False}}}) == ""
    assert "All ten are on" in cp.chief_block({"id": GRACE_GROVE, "settings": {}})
    said = cp.chief_block({"id": GRACE_GROVE, "settings": {"church_parts": cp.starting()}})
    assert "On: Care & shepherding." in said and "Kids (Kids check-in and its stations)" in said
    assert "never say turning one off deletes anything" in said
