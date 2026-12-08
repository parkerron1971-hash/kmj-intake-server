"""The overnight notes (the nightly brain pass's digest, business_brain) reach only the business's owner.

The digest sums up the owner's own conversations, so it is the owner's alone: it sits in the turn's per-login tail
for a login confirmed as the owner (vertical_context.overnight_notes_block), never in the part of the prompt every
login of the business shares (vertical_context.build_vertical_context_block). On chat and on a call, at a church and
at any other business. An admin, a manager, a limited login or a viewer never gets it, and neither does anyone when
the owner can't be confirmed. Made-up ids, names and notes only."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

import business_brain
import chief_areas as ca
import vertical_context as vc
from __tests__.test_chief_preparation_overlap import prep  # noqa: F401 — the whole-turn fixture

NOTE = "Needs attention: a made-up follow-up for a made-up family."
CHURCH = {"id": "biz", "owner_id": "owner", "name": "Made-up Church", "type": "ministry",
          "created_at": "2026-01-01", "settings": {}}
STUDIO = {**CHURCH, "name": "Made-up Studio", "type": "coaching"}

# The logins that aren't the owner: an admin and a manager with every area, and a login kept to one lane.
ADMIN = {"role": "admin", "name": "Ada Example", "first_name": "Ada"}
MANAGER = {"role": "manager", "name": "Max Example", "first_name": "Max"}
LIMITED = {"role": "manager", "name": "Lee Example", "first_name": "Lee"}
LANE = {"areas": ["people_care", "kids_youth", "groups_classes"], "role": "manager", "lane": "people_care"}
WHO = {"admin": ADMIN, "manager": MANAGER, "limited": LIMITED}


@pytest.fixture
def note(monkeypatch):
    monkeypatch.setattr(business_brain, "digest_for", lambda bid: NOTE if bid == "biz" else "")


# ─── The pieces ───────────────────────────────────────────────────────

@pytest.mark.parametrize("biz", [CHURCH, STUDIO])
def test_the_part_every_login_shares_never_holds_the_note(note, biz):
    assert NOTE not in vc.build_vertical_context_block(biz)


@pytest.mark.parametrize("biz", [CHURCH, STUDIO])
def test_only_the_owner_gets_the_note(note, biz):
    got = vc.overnight_notes_block(biz, "owner")
    assert got.startswith("OVERNIGHT NOTES") and NOTE in got and "Only the owner sees these notes" in got
    for other in ("admin", "manager", "limited", "viewer", "", None):
        assert vc.overnight_notes_block(biz, other) == "", other


def test_a_failed_owner_read_means_no_note(note, monkeypatch):
    import sb_clients
    row = {k: v for k, v in CHURCH.items() if k != "owner_id"}           # the turn's row didn't carry its owner
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: None)        # the read failed
    assert vc.overnight_notes_block(row, "owner") == ""
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [])          # no row
    assert vc.overnight_notes_block(row, "owner") == ""
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [{"owner_id": None}])
    assert vc.overnight_notes_block(row, "owner") == ""
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [{"owner_id": "owner"}])
    assert NOTE in vc.overnight_notes_block(row, "owner")                # read as the server: confirmed
    assert vc.overnight_notes_block(row, "admin") == ""


def test_no_note_and_a_failing_read_say_nothing(monkeypatch):
    monkeypatch.setattr(business_brain, "digest_for", lambda bid: "")
    assert vc.overnight_notes_block(CHURCH, "owner") == ""

    def boom(bid):
        raise RuntimeError("unreadable")
    monkeypatch.setattr(business_brain, "digest_for", boom)
    assert vc.overnight_notes_block(CHURCH, "owner") == ""


def test_the_cached_segments_never_hold_it(note):
    import chief_of_staff as cos

    class Ctx(dict):
        def __missing__(self, key):
            return []
    text = cos._build_system_prompt(Ctx(business=dict(CHURCH)), True, time_of_day="morning")
    assert "[[CHIEF_CACHE_SPLIT]]" in text and NOTE not in text and "OVERNIGHT NOTES" not in text


# ─── A whole turn, on chat and on a call ──────────────────────────────

PLAYBOOK = "STANDING PLAYBOOK: RIGHT NOW: a made-up decision about a made-up role."


def _seen(prep, monkeypatch, biz, uid, surface="", extra=None):
    """Run one chat turn up to the prompt and return what reached it: the context and the prompt's inputs."""
    import chief_of_staff as chief
    prep.context.return_value = {"business": dict(biz), "contacts_total": 3, "sessions": [], "open_invoices": [],
                                 "open_invoices_complete": True, "events": [], "playbook_block": PLAYBOOK,
                                 **(extra or {})}
    monkeypatch.setattr(chief, "_sb", AsyncMock(return_value=[dict(biz)]))
    monkeypatch.setattr(ca, "scope_for", lambda b, u, owner_id=None: LANE if u == "limited" else None)
    monkeypatch.setattr(ca, "who_for", lambda b, u, owner_id=None: WHO.get(u))
    monkeypatch.setattr(ca, "_jobs", lambda b, u: None)
    import chief_office
    monkeypatch.setattr(chief_office, "card_for", lambda b, u, scope=None: "")
    monkeypatch.setattr(chief, "_format_setup_block", lambda _: "")
    sources = {"voice_examples": "", "session_context": "", "mentor_active": False, "forecast": None,
               "relationship_insights": [], "time_block": "", "habit_block": "", "bookkeeping_block": ""}

    def context_sources(client, b):
        async def value(v):
            return v
        return {k: (lambda v=v: value(v), v) for k, v in sources.items()}
    monkeypatch.setattr(chief, "_context_sources", context_sources)
    seen = {}

    def build(ctx, *a, **k):
        seen.update(kw=k, ctx=ctx)
        raise HTTPException(491, "the prompt was reached")
    monkeypatch.setattr(chief, "_build_system_prompt", build)

    async def go():
        token = chief._STREAM_SINK.set(lambda _: None)
        try:
            await chief.chief_chat(chief.ChatRequest(business_id="biz", message="How is this week looking?",
                                                     client_surface=surface),
                                   SimpleNamespace(token="jwt-" + uid, user=SimpleNamespace(id=uid)))
        finally:
            chief._STREAM_SINK.reset(token)

    with pytest.raises(HTTPException) as e:
        asyncio.run(go())
    assert e.value.status_code == 491
    return seen


def _turn(prep, monkeypatch, biz, uid, surface=""):
    """The turn's tail (the per-login part) that reached the prompt."""
    return _seen(prep, monkeypatch, biz, uid, surface)["kw"]["growth_turn_block"]


@pytest.mark.parametrize("surface", ["", "voice"])
@pytest.mark.parametrize("biz", [CHURCH, STUDIO])
def test_the_owner_gets_it_on_chat_and_on_a_call(prep, monkeypatch, note, surface, biz):
    tail = _turn(prep, monkeypatch, biz, "owner", surface)
    assert "OVERNIGHT NOTES" in tail and NOTE in tail


@pytest.mark.parametrize("surface", ["", "voice"])
@pytest.mark.parametrize("biz", [CHURCH, STUDIO])
@pytest.mark.parametrize("uid", ["admin", "manager", "limited"])
def test_an_admin_a_manager_and_a_limited_login_dont(prep, monkeypatch, note, surface, uid, biz):
    tail = _turn(prep, monkeypatch, biz, uid, surface)
    assert "OVERNIGHT NOTES" not in tail and NOTE not in tail
    if uid == "limited" and biz is CHURCH:
        assert "THIS LOGIN" in tail                                     # the harness reached the lane's own block


def test_a_failed_owner_read_on_a_whole_turn_means_no_note(prep, monkeypatch, note):
    import sb_clients
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: None)
    row = {k: v for k, v in CHURCH.items() if k != "owner_id"}
    assert NOTE not in _turn(prep, monkeypatch, row, "owner")


# ─── The standing playbook (W3's review of #2304) ─────────────────────
# Written by the review and not run there; as written.

@pytest.mark.parametrize("surface", ["", "voice"])
@pytest.mark.parametrize("biz", [CHURCH, STUDIO])
@pytest.mark.parametrize("uid", ["owner", "admin", "manager", "limited"])
def test_the_playbook_is_the_owners_alone(prep, monkeypatch, note, uid, biz, surface):
    ctx = _seen(prep, monkeypatch, biz, uid, surface)["ctx"]
    assert (ctx.get("playbook_block") == PLAYBOOK) is (uid == "owner")


def test_no_owner_on_the_row_means_no_playbook(prep, monkeypatch, note):
    row = {k: v for k, v in CHURCH.items() if k != "owner_id"}
    assert not _seen(prep, monkeypatch, row, "owner")["ctx"].get("playbook_block")


# The owner's own rule suggestions in the approval queue (action_proposals.owner_only), the same way: the snapshot's
# queue keeps them for the owner's login only. An ordinary draft is everyone's, as before.
def _suggestion():
    import action_proposals as ap
    spec = {"action": {"type": "adopt_business_rule", "statement": "A made-up rule.", "polarity": "do"},
            "actor": "chief:nightly", "surface": "reflection"}
    return {"id": "q-rule", "agent": "chief", "action_type": ap.ACTION_TYPE, "subject": "New rule: a made-up rule",
            "priority": "medium", "body": ap.spec_to_body(spec), "status": "draft"}


ORDINARY = {"id": "q-email", "agent": "email", "action_type": "email", "subject": "A made-up reply",
            "priority": "medium", "body": "Hello.", "status": "draft"}


@pytest.mark.parametrize("surface", ["", "voice"])
@pytest.mark.parametrize("uid", ["owner", "admin", "manager", "limited"])
def test_the_owners_own_suggestions_reach_only_the_owners_turn(prep, monkeypatch, note, uid, surface):
    rows = [_suggestion(), dict(ORDINARY)]
    ctx = _seen(prep, monkeypatch, CHURCH, uid, surface,
                extra={"queue": rows, "recent_queue_24h": rows, "queue_total": 2})["ctx"]
    seen = [[q["id"] for q in ctx.get(k) or []] for k in ("queue", "recent_queue_24h")]
    assert not any("body" in q for q in ctx.get("queue") or [])    # read only to tell; no login's Chief gets it
    if uid == "owner":
        assert seen == [["q-rule", "q-email"]] * 2 and ctx["queue_total"] == 2
    else:
        assert all("q-rule" not in ids for ids in seen)
    if uid in ("admin", "manager"):        # a lane-kept login's lists are trimmed further (chief_areas)
        assert seen == [["q-email"]] * 2 and ctx["queue_total"] == 1

