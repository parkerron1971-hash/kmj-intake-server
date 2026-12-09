"""Who may set an action for later, and who hears how it went (M-23, step 1).

Only the owner sets the verbs in chief_strategy_actions.OWNER_ONLY_LATER for later, or a mission holding any of
them; only the owner or an Admin the ones in OWNER_OR_ADMIN_LATER. The login that asked, and its seat, are kept on
the stored action. The rules are read when the schedule is made and again when it runs, and a run for anyone but
the owner goes ahead only under the same seat, as that login with its areas. The outcome, or a reminder set for
later, goes to that login and not to the shared notifications.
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
LOOKER = "00000000-0000-4000-8000-0000000000d4"
ADMIN = "00000000-0000-4000-8000-0000000000e5"
MEMBER_SEAT = {"role": "member", "areas": None, "money": None}
BIZ = {"id": "b1", "name": "Northside Studio", "type": "coach", "settings": {}, "owner_id": OWNER}
MISSION = str(uuid.UUID("00000000-0000-4000-8000-0000000000c3"))


class _Db:
    def __init__(self, steps=None, mission_read="ok"):
        self.posts, self.patches, self.pushes = [], [], []
        self.steps = steps or []
        self.mission_read = mission_read
        self.seats = {STAFF: "member", LOOKER: "viewer", ADMIN: "admin"}
        self.seat_read = "ok"
        self.scope = None
        self.turns, self.policy = [], []

    def get(self, path):
        if path.startswith("/businesses"):
            return [dict(BIZ)]
        if path.startswith("/business_users"):
            if self.seat_read == "fail":
                return None
            uid = path.split("user_id=eq.")[1].split("&")[0]
            return [{"role": self.seats[uid]}] if uid in self.seats else []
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
    import chief_areas
    monkeypatch.setattr(chief_areas, "scope_for", lambda bid, uid, owner=None: d.scope)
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
                            "_asked_by": OWNER, "_seat": {"role": "owner"}, "_unattended": True})
    assert not res.get("failed"), res
    (row,) = _stored(db)
    assert row["action"]["_asked_by"] == STAFF and row["action"]["_seat"] == MEMBER_SEAT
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
        import chief_areas
        seen.append((dict(act), chief_scheduler.run_for()))
        db.turns.append((cos._TURN_USER_ID.get(), chief_areas.TURN.get()))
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
    seen = _run(monkeypatch, db, {"type": "approve_draft", "queue_id": "latest", "_asked_by": STAFF,
                                  "_seat": MEMBER_SEAT})
    assert seen == []
    assert _closed(db)["status"] == "failed" and "Only the owner" in _closed(db)["last_error"]


def test_a_mission_changed_after_it_was_set_is_read_again_when_it_runs(monkeypatch, db):
    db.steps = [{"title": "Delete", "action": {"type": "delete_contact", "contact_id": "c1"}}]
    seen = _run(monkeypatch, db, {"type": "start_mission", "mission_id": MISSION, "_asked_by": STAFF,
                                  "_seat": MEMBER_SEAT})
    assert seen == [] and _closed(db)["status"] == "failed"


def test_a_row_without_an_asker_is_the_owners_as_before(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "approve_draft", "queue_id": "latest"})
    assert len(seen) == 1 and seen[0][1] == OWNER
    assert _closed(db)["status"] == "done"


def test_the_verb_gets_no_asker_key_and_always_runs_unattended(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF,
                                  "_seat": MEMBER_SEAT, "_unattended": False})
    ((act, run_for),) = seen
    assert "_asked_by" not in act and "_seat" not in act
    assert act["_unattended"] is True and run_for == STAFF
    assert chief_scheduler.run_for() == ""


def test_a_check_that_cant_be_made_refuses(monkeypatch, db):
    def broken(*a, **k):
        raise RuntimeError("down")
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF,
                                  "_seat": MEMBER_SEAT}, refusal=broken)
    assert seen == [] and _closed(db)["status"] == "failed"


# ─── Who hears how it went ────────────────────────────────────────────

def test_the_outcome_goes_to_the_asker_and_not_the_shared_notifications(monkeypatch, db):
    _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF,
                           "_seat": MEMBER_SEAT})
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
                                  "_asked_by": STAFF, "_seat": MEMBER_SEAT})
    assert seen == [] and "can't be undone" in _closed(db)["last_error"]
    assert db.policy[0]["owner_authority"] is None and db.policy[0]["user_id"] == STAFF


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
    monkeypatch.setattr(csa, "run_refusal", lambda *a, **k: (None, None))
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: True)
    monkeypatch.delenv("POLICY_UNATTENDED_C", raising=False)
    for asked_by, runs in ((STAFF, False), (OWNER, True)):
        ran.clear()
        db.patches.clear()
        row = {"id": "r1", "business_id": "b1", "label": "Link",
               "action": {"type": "generate_payment_link", "amount": 20, "_asked_by": asked_by,
                          "_seat": MEMBER_SEAT},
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


# ─── The seat kept with it (part 2) ───────────────────────────────────

def test_recall_is_no_longer_owner_only_a_run_later_searches_the_askers_own_chats(db):
    assert "recall_conversation" not in csa.OWNER_ONLY_LATER
    res = _schedule(STAFF, {"type": "recall_conversation", "query": "budget"})
    assert not res.get("failed"), res


@pytest.mark.parametrize("verb", ["remember", "save_draft", "rewrite_draft"])
def test_chiefs_notes_and_the_suggestions_are_the_owners_to_set_for_later(db, verb):
    res = _schedule(ADMIN, {"type": verb})
    assert res.get("failed") is True and _stored(db) == []


def test_a_login_that_only_looks_sets_only_reads_for_later(db):
    res = _schedule(LOOKER, {"type": "notify_practitioner", "title": "Hi"})
    assert res.get("failed") is True and "looks but doesn't change" in res["result"]
    res = _schedule(LOOKER, {"type": "show_view", "view": "contacts"})
    assert not res.get("failed"), res
    assert _stored(db)[0]["action"]["_seat"]["role"] == "viewer"


@pytest.mark.parametrize("verb", sorted(csa.OWNER_OR_ADMIN_LATER))
def test_settings_and_plans_are_the_owners_or_an_admins_to_set_for_later(db, verb):
    res = _schedule(STAFF, {"type": verb})
    assert res.get("failed") is True and "owner or an admin" in res["result"], res
    db.posts.clear()
    res = _schedule(ADMIN, {"type": verb})
    assert not res.get("failed"), res


def test_a_church_login_chief_cant_place_yet_sets_only_reads(db, monkeypatch):
    import church_areas
    import church_follow_up
    monkeypatch.setattr(church_areas, "mode", lambda: "on")
    monkeypatch.setattr(church_follow_up, "is_church", lambda b: True)
    res = _schedule(STAFF, {"type": "notify_practitioner", "title": "Hi"})
    assert res.get("failed") is True and "which areas" in res["result"]
    db.scope = {"areas": ["people"], "role": "member", "lane": "x"}
    res = _schedule(STAFF, {"type": "notify_practitioner", "title": "Hi"})
    assert not res.get("failed"), res
    assert _stored(db)[0]["action"]["_seat"] == {"role": "member", "areas": ["people"], "money": None}


@pytest.mark.parametrize("read, words", [("fail", "couldn't check"), ("gone", "no seat")])
def test_no_seat_or_no_answer_schedules_nothing(db, read, words):
    if read == "fail":
        db.seat_read = "fail"
    else:
        db.seats.pop(STAFF)
    res = _schedule(STAFF, {"type": "notify_practitioner", "title": "Hi"})
    assert res.get("failed") is True and words in res["result"] and _stored(db) == []


def test_a_run_for_someone_else_is_theirs_login_and_areas_with_no_owner_authority(monkeypatch, db):
    db.scope = None
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF,
                                  "_seat": MEMBER_SEAT})
    assert len(seen) == 1
    assert db.turns == [(STAFF, None)]
    assert db.policy[0]["user_id"] == STAFF and db.policy[0]["owner_authority"] is None
    assert cos._TURN_USER_ID.get() == ""


def test_the_owners_own_run_keeps_no_login_as_before(monkeypatch, db):
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": OWNER})
    assert len(seen) == 1 and db.turns == [("", None)]
    assert db.policy[0]["owner_authority"] == "owner_scheduled" and db.policy[0]["user_id"] is None


@pytest.mark.parametrize("change, words", [
    ("viewer", "has changed"), ("gone", "no longer has a seat"), ("unread", "could not be made"),
    ("no_seat_kept", "before Chief kept the seat"), ("areas", "has changed"),
])
def test_a_run_for_someone_else_stops_when_their_seat_isnt_the_same(monkeypatch, db, change, words):
    action = {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF, "_seat": MEMBER_SEAT}
    if change == "viewer":
        db.seats[STAFF] = "viewer"
    elif change == "gone":
        db.seats.pop(STAFF)
    elif change == "unread":
        db.seat_read = "fail"
    elif change == "no_seat_kept":
        action.pop("_seat")
    elif change == "areas":
        db.scope = {"areas": ["people"], "role": "member", "lane": "x"}
    seen = _run(monkeypatch, db, action)
    assert seen == [] and _closed(db)["status"] == "failed" and words in _closed(db)["last_error"], _closed(db)


def test_a_run_for_someone_else_keeps_to_their_areas(monkeypatch, db):
    import chief_areas
    db.scope = {"areas": ["people"], "role": "member", "lane": "x"}
    seat = {"role": "member", "areas": ["people"], "money": None}
    monkeypatch.setattr(chief_areas, "refusal",
                        lambda verb, action, scope: "Not this login's area." if scope else None)
    seen = _run(monkeypatch, db, {"type": "notify_practitioner", "title": "Hi", "_asked_by": STAFF, "_seat": seat})
    assert seen == [] and "Not this login's area." in _closed(db)["last_error"]


def test_a_seat_sent_with_the_action_is_not_kept(db):
    res = _schedule(STAFF, {"type": "notify_practitioner", "title": "Hi", "_seat": {"role": "owner"}})
    assert not res.get("failed")
    assert _stored(db)[0]["action"]["_seat"] == MEMBER_SEAT


# ─── What can't be undone stays the owner's, an Admin's seat or not ───

@pytest.mark.parametrize("verb", ["setup_store", "complete_strategy_track"])
def test_an_admin_doesnt_set_for_later_what_cant_be_undone(db, verb):
    res = _schedule(ADMIN, {"type": verb})
    assert res.get("failed") is True and "can't be undone" in res["result"], res
    assert _stored(db) == []


def test_the_owner_or_admin_list_never_holds_what_cant_be_undone():
    import action_registry
    assert not [v for v in csa.OWNER_OR_ADMIN_LATER if action_registry.reversibility(v) == "C"]
