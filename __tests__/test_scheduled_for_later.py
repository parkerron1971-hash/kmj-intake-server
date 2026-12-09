"""Who may set an action for later, and who hears how it went (M-23, step 1).

Only the owner sets the verbs in chief_strategy_actions.OWNER_ONLY_LATER for later, or a mission holding any of
them. The rule is read when the schedule is made and again when it runs. The login that asked is kept on the stored
action, and the outcome, or a reminder set for later, goes to that login and not to the shared notifications.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

import chief_of_staff as cos
import chief_scheduler
import chief_strategy_actions as csa
import policy_engine
import sb_clients

OWNER = "00000000-0000-4000-8000-0000000000a1"
STAFF = "00000000-0000-4000-8000-0000000000b2"
BIZ = {"id": "b1", "name": "Grace", "type": "church", "settings": {}, "owner_id": OWNER}
MISSION = str(uuid.UUID("00000000-0000-4000-8000-0000000000c3"))


class _Db:
    def __init__(self, steps=None, mission_read="ok"):
        self.posts, self.patches, self.pushes = [], [], []
        self.steps = steps or []
        self.mission_read = mission_read
        self.policy = []

    def get(self, path):
        if path.startswith("/businesses"):
            return [dict(BIZ)]
        if path.startswith("/chief_missions"):
            if self.mission_read == "fail":
                return None
            if self.mission_read == "none":
                return []
            assert f"id=eq.{MISSION}" in path and "business_id=eq.b1" in path
            return [{"steps": self.steps}]
        return []

    def post(self, path, body):
        self.posts.append((path, body))
        return [dict(body, id="r1")]


@pytest.fixture
def db(monkeypatch):
    d = _Db()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p: d.get(p))
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda p, b: d.post(p, b))
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda p, b: d.patches.append((p, b)) or [])
    monkeypatch.setattr(csa, "when_words", lambda biz, at: "in five minutes")
    import push_notifications
    monkeypatch.setattr(push_notifications, "send_to_user",
                        lambda uid, **kw: d.pushes.append((uid, kw.get("title"))) or True)
    return d


def _schedule(uid, inner):
    token = cos._TURN_USER_ID.set(uid)
    try:
        return asyncio.run(csa.handle_schedule_action(None, dict(BIZ), {"in_minutes": 5, "action": inner}))
    finally:
        cos._TURN_USER_ID.reset(token)


def _stored(db):
    return [b for p, b in db.posts if p == "/chief_scheduled_actions"]


# ─── When it's scheduled ──────────────────────────────────────────────

@pytest.mark.parametrize("verb", sorted(csa.OWNER_ONLY_LATER))
@pytest.mark.parametrize("uid", [STAFF, ""])
def test_only_the_owner_sets_these_for_later(db, verb, uid):
    res = _schedule(uid, {"type": verb})
    assert res.get("failed") is True and "nothing was scheduled" in res["result"], res
    assert _stored(db) == []


@pytest.mark.parametrize("verb", ["approve_draft", "mark_invoice_paid", "forget", "grant_standing_permission"])
def test_the_owner_still_sets_them_for_later(db, verb):
    res = _schedule(OWNER, {"type": verb})
    assert not res.get("failed"), res
    (row,) = _stored(db)
    assert row["action"]["type"] == verb and row["action"]["_asked_by"] == OWNER


def test_anyone_still_sets_a_reminder_for_later_and_it_is_kept_as_theirs(db):
    res = _schedule(STAFF, {"type": "notify_practitioner", "title": "Call the plumber",
                            "_asked_by": OWNER, "_unattended": True})
    assert not res.get("failed"), res
    (row,) = _stored(db)
    assert row["action"]["_asked_by"] == STAFF
    assert "_unattended" not in row["action"]


def test_a_schedule_made_with_nobody_signed_in_keeps_no_asker(db):
    res = _schedule("", {"type": "notify_practitioner", "title": "Weekly pulse", "_asked_by": STAFF})
    assert not res.get("failed"), res
    (row,) = _stored(db)
    assert "_asked_by" not in row["action"]


@pytest.mark.parametrize("verb", sorted(csa.MISSION_RUNS))
def test_a_mission_set_for_later_by_someone_else_has_to_be_named(db, verb):
    res = _schedule(STAFF, {"type": verb})
    assert res.get("failed") is True and "Name the mission" in res["result"], res
    res = _schedule(STAFF, {"type": verb, "mission_id": "latest"})
    assert res.get("failed") is True and _stored(db) == []


def test_a_mission_holding_an_owner_only_step_is_the_owners_to_set_for_later(db):
    db.steps = [{"title": "Look", "action": {"type": "show_view"}},
                {"title": "Approve it", "action": {"type": "approve_draft", "queue_id": "latest"}}]
    res = _schedule(STAFF, {"type": "start_mission", "mission_id": MISSION})
    assert res.get("failed") is True and "only the owner" in res["result"], res
    assert _stored(db) == []
    res = _schedule(OWNER, {"type": "start_mission", "mission_id": MISSION})
    assert not res.get("failed"), res


def test_a_mission_with_no_owner_only_step_is_still_the_owners_to_set_for_later(db):
    # A mission's run can't be undone (class C), so only the owner sets one for later, whatever its steps.
    db.steps = [{"title": "Remind", "action": {"type": "notify_practitioner", "title": "Done"}}]
    res = _schedule(STAFF, {"type": "advance_mission", "mission_id": MISSION})
    assert res.get("failed") is True and "can't be undone" in res["result"], res
    assert _stored(db) == []
    res = _schedule(OWNER, {"type": "advance_mission", "mission_id": MISSION})
    assert not res.get("failed"), res


@pytest.mark.parametrize("read", ["fail", "none"])
def test_a_mission_that_cant_be_read_is_not_set_for_later(db, read):
    db.mission_read = read
    res = _schedule(STAFF, {"type": "start_mission", "mission_id": MISSION})
    assert res.get("failed") is True and _stored(db) == []


# ─── When it runs ─────────────────────────────────────────────────────

def _run(monkeypatch, db, action, handler=None, refusal=None):
    """Run one stored row with the policy check passing; return the calls the stub verb got."""
    import audit_log
    seen = []

    async def stub(client, biz, act):
        seen.append((dict(act), chief_scheduler.run_for()))
        return {"result": "done", "label": "Stub ran"}

    verb = action["type"]
    monkeypatch.setitem(cos.ACTION_HANDLERS, verb, handler or stub)
    monkeypatch.setattr(policy_engine, "evaluate",
                        lambda *a, **k: db.policy.append(k) or policy_engine.Verdict(True, "owner_scheduled", "ok"))
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: db.posts.append(("audit", kw)) or True)
    if refusal is not None:
        monkeypatch.setattr(csa, "later_refusal", refusal)
    row = {"id": "r1", "business_id": "b1", "label": "Later", "action": dict(action),
           "recurrence": "", "run_at": "2026-12-10T09:00:00Z"}
    asyncio.run(chief_scheduler._execute_row(row))
    return seen


def _closed(db):
    return [b for p, b in db.patches if p.startswith("/chief_scheduled_actions")][-1]


def test_an_owner_only_verb_from_someone_else_does_not_run(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "approve_draft", "queue_id": "latest", "_asked_by": STAFF})
    assert seen == []
    assert _closed(db)["status"] == "failed" and "Only the owner" in _closed(db)["last_error"]


def test_a_mission_changed_after_it_was_set_is_read_again_when_it_runs(monkeypatch, db):
    db.steps = [{"title": "Delete", "action": {"type": "delete_contact", "contact_id": "c1"}}]
    seen = _run(monkeypatch, db, {"type": "start_mission", "mission_id": MISSION, "_asked_by": STAFF})
    assert seen == [] and _closed(db)["status"] == "failed"


def test_a_row_without_an_asker_is_the_owners_as_before(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "approve_draft", "queue_id": "latest"})
    assert len(seen) == 1 and seen[0][1] == OWNER
    assert _closed(db)["status"] == "done"


def test_the_verb_gets_no_asker_key_and_always_runs_unattended(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF,
                                  "_unattended": False})
    ((act, run_for),) = seen
    assert "_asked_by" not in act and act["_unattended"] is True and run_for == STAFF
    assert chief_scheduler.run_for() == ""


def test_a_check_that_cant_be_made_refuses(monkeypatch, db):
    def broken(*a, **k):
        raise RuntimeError("down")
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF},
                refusal=broken)
    assert seen == [] and _closed(db)["status"] == "failed"


# ─── Who hears how it went ────────────────────────────────────────────

def test_the_outcome_goes_to_the_asker_and_not_the_shared_notifications(monkeypatch, db):
    _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF})
    assert [uid for uid, _ in db.pushes] == [STAFF]
    activity = [b for p, b in db.posts if p == "/chief_activity"]
    assert [a["user_id"] for a in activity] == [STAFF]
    assert [p for p, _ in db.posts if p == "/chief_notifications"] == []
    audit = [kw for p, kw in db.posts if p == "audit"]
    assert audit and audit[0]["payload"]["asked_by"] == STAFF


def test_an_older_row_reports_to_the_owner(monkeypatch, db):
    _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi"})
    assert [uid for uid, _ in db.pushes] == [OWNER]


def _notify(monkeypatch, run_for):
    sent = []

    async def fake_sb(client, method, path, body=None):
        sent.append(path)
        return [body]
    monkeypatch.setattr(cos, "_sb", fake_sb)
    token = chief_scheduler._RUN_FOR.set(run_for)
    try:
        res = asyncio.run(csa.handle_notify_practitioner(None, dict(BIZ), {"title": "Call the plumber"}))
    finally:
        chief_scheduler._RUN_FOR.reset(token)
    return res, sent


def test_a_reminder_set_for_later_by_someone_else_goes_to_them_only(monkeypatch, db):
    res, sent = _notify(monkeypatch, STAFF)
    assert not res.get("failed")
    assert sent == [] and [uid for uid, _ in db.pushes] == [STAFF]


def test_the_owners_own_reminder_is_unchanged(monkeypatch, db):
    for who in (OWNER, ""):
        db.pushes.clear()
        res, sent = _notify(monkeypatch, who)
        assert sent == ["/chief_notifications"] and [uid for uid, _ in db.pushes] == [OWNER]


# ─── Something that can't be undone is the owner's to set for later ───

IRREVERSIBLE = ["send_sms", "generate_payment_link", "release_sms_number", "cancel_recurring_invoice", "approve_errand"]


@pytest.mark.parametrize("verb", IRREVERSIBLE)
def test_these_cant_be_undone(verb):
    import action_registry
    assert action_registry.reversibility(verb) == "C"


@pytest.mark.parametrize("verb", IRREVERSIBLE)
@pytest.mark.parametrize("uid", [STAFF, ""])
def test_only_the_owner_sets_something_that_cant_be_undone_for_later(db, verb, uid):
    res = _schedule(uid, {"type": verb, "contact_name": "Marcus", "message": "See you at 4."})
    assert res.get("failed") is True and "can't be undone" in res["result"], res
    assert _stored(db) == []


def test_the_owner_still_sets_a_text_for_later(db):
    res = _schedule(OWNER, {"type": "send_sms", "contact_name": "Marcus", "message": "See you at 4."})
    assert not res.get("failed"), res
    assert _stored(db)[0]["action"]["_asked_by"] == OWNER


def test_a_row_someone_else_asked_for_is_not_the_owners_when_it_runs(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "send_sms", "contact_name": "Marcus", "message": "Hi",
                                  "_asked_by": STAFF})
    assert seen == [] and "can't be undone" in _closed(db)["last_error"]
    assert db.policy[0]["owner_authority"] is None


@pytest.mark.parametrize("asked_by", [OWNER, None])
def test_the_owners_row_and_a_row_with_no_asker_run_as_the_owners(monkeypatch, db, asked_by):
    action = {"type": "send_sms", "contact_name": "Marcus", "message": "Hi"}
    if asked_by:
        action["_asked_by"] = asked_by
    seen = _run(monkeypatch, db, action)
    assert len(seen) == 1 and db.policy[0]["owner_authority"] == "owner_scheduled"


def test_the_safety_check_itself_refuses_someone_elses_irreversible_row(monkeypatch, db):
    """With the real policy check (and the owner-only list out of the way), a row someone else asked for names no
    owner authority, so an action that can't be undone doesn't run unattended."""
    import audit_log
    ran = []

    async def stub(client, biz, act):
        ran.append(act)
        return {"result": "done"}
    monkeypatch.setitem(cos.ACTION_HANDLERS, "generate_payment_link", stub)
    monkeypatch.setattr(csa, "later_refusal", lambda *a, **k: None)
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: True)
    monkeypatch.delenv("POLICY_UNATTENDED_C", raising=False)
    for asked_by, runs in ((STAFF, False), (OWNER, True)):
        ran.clear()
        db.patches.clear()
        row = {"id": "r1", "business_id": "b1", "label": "Link",
               "action": {"type": "generate_payment_link", "amount": 20, "_asked_by": asked_by},
               "recurrence": "", "run_at": "2026-12-10T09:00:00Z"}
        asyncio.run(chief_scheduler._execute_row(row))
        assert bool(ran) is runs, (asked_by, _closed(db))


# ─── The owner's own results stay in the bell ─────────────────────────

@pytest.mark.parametrize("ok", [True, False])
def test_the_owners_results_failures_included_reach_the_owners_bell(monkeypatch, db, ok):
    async def stub(client, biz, act):
        return {"result": "done" if ok else "Failed: no contact", "label": "Ran", "failed": not ok}
    _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": OWNER}, handler=stub)
    bell = [b for p, b in db.posts if p == "/chief_notifications"]
    assert len(bell) == 1 and bell[0]["title"].startswith("⏰" if ok else "⚠️")


def test_someone_elses_results_stay_out_of_the_shared_bell(monkeypatch, db):
    _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF})
    assert [p for p, _ in db.posts if p == "/chief_notifications"] == []
