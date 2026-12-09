"""A church's announcement picks who gets it (Kevin, 2026-12-09): "create a
way for mass group messages can be sent to just members, guest, etc... buy a
toggle this was for text blast."

Everyone, Members, Guests or Leaders, by the roll's own words for
contacts.status (active = member, lead = guest, vip = leader; church_roll.
STATUS). Members includes leaders. Inactive people never get one, Everyone
included. With a group, only that group's people of that kind. Still only
the numbers that said yes. Any other business keeps today's list and can't
pick one.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import sms_alerts  # noqa: E402
import sms_routing  # noqa: E402

CHURCH = "7c0de000-0000-4000-8000-0000000000a1"
SHOP = "7c0de000-0000-4000-8000-0000000000b2"
GROUP = "22222222-2222-4222-8222-222222222222"
USER = SimpleNamespace(id="admin-1")

# The roll: one of each kind, every one with a number that said yes.
PEOPLE = [
    {"id": "c-ana", "name": "Ana", "phone": "+15550000001", "status": "active"},      # member
    {"id": "c-ben", "name": "Ben", "phone": "+15550000002", "status": "vip"},         # leader
    {"id": "c-cy", "name": "Cy", "phone": "+15550000003", "status": "lead"},          # guest
    {"id": "c-dot", "name": "Dot", "phone": "+15550000004", "status": "inactive"},    # inactive
    {"id": "c-eve", "name": "Eve", "phone": "+15550000005", "status": "churned"},     # inactive
    {"id": "c-fay", "name": "Fay", "phone": "+15550000006", "status": None},          # no status on file
    {"id": "c-gus", "name": "Gus", "phone": "+15550000007", "status": " Active "},    # written loosely
]
IN_GROUP = {"c-ana", "c-cy", "c-dot", "c-ben"}


@pytest.fixture
def db(monkeypatch):
    """A fake database for one church (CHURCH) and one shop (SHOP) with the
    same people, and the texting edges kept in memory."""
    state = SimpleNamespace(sent=[], events=[], posted=[], reads=[], fail=set())

    async def sb_get(client, path):
        state.reads.append(path)
        table = path.split("?")[0].strip("/")
        if table in state.fail:
            return None
        if table == "businesses":
            if f"id=eq.{CHURCH}" in path:
                return [{"id": CHURCH, "type": "church", "name": "Love City Church"}]
            if f"id=eq.{SHOP}" in path:
                return [{"id": SHOP, "type": "salon", "name": "The Shop"}]
            return []
        if table == "groups":
            one = path.split("?")[1].startswith("id=eq.")
            return [{"id": GROUP, "name": "Tuesday Night"}] if CHURCH in path and (not one or GROUP in path) else []
        if table == "group_members":
            return [{"group_id": GROUP, "contact_id": i} for i in sorted(IN_GROUP)]
        if table == "contacts":
            rows = [dict(p) for p in PEOPLE]
            if "id=in.(" in path:
                ids = path.split("id=in.(")[1].split(")")[0].split(",")
                rows = [r for r in rows if r["id"] in ids]
            elif "&id=gt." in path:
                return []
            return rows
        if table == "chief_scheduled_actions":
            return [{"id": "s-1", "run_at": "2026-12-12T14:00:00+00:00",
                     "action": {"type": "sms_announcement", "message": "Hi", "group_id": None, "audience": "guests"}},
                    {"id": "s-2", "run_at": "2026-12-13T14:00:00+00:00",
                     "action": {"type": "sms_announcement", "message": "Hey", "group_id": None}}]
        return []

    async def said_yes(client, business_id, phones):
        return {sms_routing.normalize_phone(p) for p in phones if p}

    async def biz_name(client, business_id):
        return "Love City Church"

    async def opted_out(client, phone, business_id=None):
        return False

    async def send(phone, body, *, business_id, client=None):
        state.sent.append(phone)
        return "SM1"

    async def store(client, **kw):
        return "row-1"

    async def log_event(client, business_id, contact_id, kind, data):
        state.events.append((kind, data))

    async def sb_post(client, path, body):
        state.posted.append((path, body))
        return [{"id": "sched-1", "run_at": body["run_at"]}]

    async def after(business_id, n):
        return None

    import billing_limits
    import business_access
    monkeypatch.setattr(business_access, "assert_access", lambda b, u, r: "admin")
    monkeypatch.setattr(billing_limits, "require_card", lambda b, k: None)
    monkeypatch.setattr(sms_routing, "_sb_get", sb_get)
    monkeypatch.setattr(sms_routing, "_sb_post", sb_post)
    monkeypatch.setattr(sms_alerts, "said_yes_to_texts", said_yes)
    monkeypatch.setattr(sms_routing, "_biz_name", biz_name)
    monkeypatch.setattr(sms_routing, "is_opted_out", opted_out)
    monkeypatch.setattr(sms_routing, "_send_platform_sms", send)
    monkeypatch.setattr(sms_routing, "_store_sms", store)
    monkeypatch.setattr(sms_routing, "_log_event", log_event)
    monkeypatch.setattr(sms_routing, "_after_texts", after)
    return state


def _phone(cid):
    return next(p["phone"] for p in PEOPLE if p["id"] == cid)


def _reach(biz, **kw):
    return asyncio.run(sms_routing.broadcast_reach(biz, user=USER, **kw))


def _send(biz, **kw):
    body = sms_routing.BroadcastBody(business_id=biz, message="Fall Fest is Saturday!", **kw)
    return asyncio.run(sms_routing.broadcast(body, user=USER))


# ─── the rule ────────────────────────────────────────────────────────

@pytest.mark.parametrize("audience,who", [
    ("everyone", {"c-ana", "c-ben", "c-cy", "c-fay", "c-gus"}),         # never inactive, Everyone included
    ("members", {"c-ana", "c-ben", "c-gus"}),                           # members includes leaders
    ("guests", {"c-cy"}),
    ("leaders", {"c-ben"}),
])
def test_who_each_choice_reaches_at_a_church(db, audience, who):
    out = _send(CHURCH, audience=audience)
    assert set(db.sent) == {_phone(c) for c in who}
    assert out["sent"] == len(who) and out["audience"] == audience
    assert db.events[-1][1]["audience"] == audience


@pytest.mark.parametrize("audience,who", [
    ("everyone", {"c-ana", "c-ben", "c-cy"}), ("members", {"c-ana", "c-ben"}), ("guests", {"c-cy"}),
    ("leaders", {"c-ben"}),
])
def test_a_group_and_a_choice_together(db, audience, who):
    _send(CHURCH, audience=audience, group_id=GROUP)
    assert set(db.sent) == {_phone(c) for c in who}                  # Dot is in the group, and inactive


def test_the_count_matches_who_it_would_reach(db):
    assert _reach(CHURCH) == {"with_phone": 5, "said_yes": 5, "texts": None, "audience": "everyone", "church": True}
    assert _reach(CHURCH, audience="members")["said_yes"] == 3
    assert _reach(CHURCH, audience="guests", group_id=GROUP)["said_yes"] == 1
    assert db.sent == []                                             # counting never texts


def test_a_choice_written_loosely_is_read_and_a_wrong_one_refused(db):
    assert _reach(CHURCH, audience=" Leaders ")["said_yes"] == 1
    for out in (_reach(CHURCH, audience="staff"), _send(CHURCH, audience="staff")):
        assert out.status_code == 400
    assert db.sent == []


# ─── any other business: today's list, no choice ─────────────────────

def test_another_business_keeps_everyone_as_today(db):
    _send(SHOP)
    assert len(db.sent) == len(PEOPLE)                               # inactive too, as before
    assert _reach(SHOP)["church"] is False


def test_another_business_cant_pick_members_guests_or_leaders(db):
    for out in (_reach(SHOP, audience="members"), _send(SHOP, audience="guests")):
        assert out.status_code == 400
    assert db.sent == []


def test_when_it_cant_tell_a_church_from_a_shop_nothing_goes(db):
    db.fail.add("businesses")
    assert _reach(CHURCH).status_code == 503
    assert _send(CHURCH, audience="members").status_code == 503
    assert db.sent == [] and db.events == []


# ─── later ───────────────────────────────────────────────────────────

def _later():
    return (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0).isoformat()


def test_a_later_one_keeps_its_choice_and_goes_to_it(db, monkeypatch):
    out = _send(CHURCH, audience="guests", send_at=_later())
    assert out["scheduled"] is True and db.sent == []
    [(_, row)] = db.posted
    assert row["action"]["audience"] == "guests"
    _send(CHURCH, send_at=_later())
    assert "audience" not in db.posted[-1][1]["action"]                # Everyone: as rows always were
    import business_access
    monkeypatch.setattr(business_access, "_resolve_role", lambda b, u: "admin")
    ok, detail = asyncio.run(sms_routing.run_scheduled_announcement({"id": CHURCH}, row["action"]))
    assert ok and db.sent == [_phone("c-cy")]


def test_a_shop_cant_save_one_for_members_later(db):
    assert _send(SHOP, audience="members", send_at=_later()).status_code == 400
    assert db.posted == []


def test_whats_waiting_says_who_it_goes_to(db):
    out = asyncio.run(sms_routing.scheduled_announcements(CHURCH, user=USER))
    assert [w["audience"] for w in out["scheduled"]] == ["guests", "everyone"]


# ─── the groups' counts ──────────────────────────────────────────────

def test_a_groups_count_leaves_out_inactive_people(db):
    out = asyncio.run(sms_routing.announcement_groups(CHURCH, user=USER))
    assert out["groups"] == [{"id": GROUP, "name": "Tuesday Night", "with_phone": 3, "said_yes": 3}]
