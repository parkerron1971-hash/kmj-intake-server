"""The owner's own rule suggestions are the owner's alone in the approval queue (2026-12-07).

The nightly pass (chief_brain_pass) reads the owner's own conversations and may suggest a standing rule. That row
waits in the queue for the owner. It is marked (action_proposals.owner_only: the agent_queue.owner_only column, or
the spec line the code writes, so it works before the SQL is applied), and only the owner's login sees, approves or
dismisses it. Every other queue row is untouched. Made-up rows only.
"""
from __future__ import annotations

import asyncio
import inspect
import os
import re

import pytest
from fastapi import HTTPException

import action_proposals as ap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL = os.path.join(ROOT, "supabase", "APPLY-2026-12-07-owner-only-suggestions.sql")
OWNER, ADMIN = "login-owner", "login-admin"
BIZ = {"id": "biz-one", "owner_id": OWNER, "name": "Made-up Church"}


def _rule(actor="chief:nightly", surface="reflection", **row):
    spec = {"action": {"type": "adopt_business_rule", "statement": "A made-up rule.", "polarity": "do"},
            "actor": actor, "surface": surface}
    return {"id": "q-rule", "business_id": BIZ["id"], "agent": "chief", "channel": ap.CHANNEL,
            "action_type": ap.ACTION_TYPE, "subject": ap.describe(spec["action"]), "body": ap.spec_to_body(spec),
            "status": "draft", **row}


ORDINARY = [
    {"id": "q-email", "agent": "email", "channel": "email", "action_type": "email", "subject": "A reply",
     "body": "Hello.", "status": "draft"},
    {"id": "q-null", "agent": "payment", "channel": None, "action_type": None, "subject": "No body", "body": None,
     "status": "draft"},
]


# ─── What is marked ───────────────────────────────────────────────────

def test_a_nightly_rule_suggestion_is_marked_and_nothing_else_is():
    assert ap.owner_only(_rule())
    # One filed mid-turn, or by an agent, is not the nightly pass's: unmarked.
    assert not ap.owner_only(_rule(actor="chief:turn", surface="chat"))
    assert not ap.owner_only(_rule(actor="agent:helper", surface="mcp"))
    for row in ORDINARY:
        assert not ap.owner_only(row)
    assert not ap.owner_only(None) and not ap.owner_only("a string")
    # The column, once the SQL is applied, says so on its own.
    assert ap.owner_only({**ORDINARY[0], "owner_only": True})


def test_the_nightly_pass_files_what_the_mark_and_the_sql_look_for():
    import chief_brain_pass
    assert chief_brain_pass.ACTOR == "chief:nightly"
    src = inspect.getsource(chief_brain_pass)
    assert re.search(r"action_proposals\.file\(bid, action, actor=ACTOR, surface=\"reflection\"", src)
    sql = open(SQL, encoding="utf-8").read()
    assert ap.OWNER_ONLY_MARK in sql
    assert ap.OWNER_ONLY_MARK in _rule()["body"]
    # The SQL marks by the channel and type the code files under, too.
    assert f"'{ap.CHANNEL}'" in sql and f"'{ap.ACTION_TYPE}'" in sql


def test_for_login_keeps_every_row_for_the_owner_and_the_ordinary_ones_for_everyone():
    rows = [_rule(), *ORDINARY]
    assert [r["id"] for r in ap.for_login(rows, True)] == ["q-rule", "q-email", "q-null"]
    assert [r["id"] for r in ap.for_login(rows, False)] == ["q-email", "q-null"]
    assert ap.for_login(None, False) == [] and ap.for_login({"id": "x"}, True) == []


# ─── The SQL ──────────────────────────────────────────────────────────

def test_the_sql_is_one_safe_file():
    sql = open(SQL, encoding="utf-8").read()
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    # Safe to run twice.
    assert "add column if not exists owner_only boolean not null default false" in body
    assert "create or replace function public.agent_queue_mark_owner_only()" in body
    assert "drop trigger if exists agent_queue_mark_owner_only on public.agent_queue" in body
    assert "drop policy if exists tenant_member_read on public.agent_queue" in body
    assert "drop policy if exists tenant_member_read on public.chief_playbooks" in body
    # Marks existing rows without reading them out: one UPDATE, and no SELECT of a row's words anywhere.
    assert re.search(r"update public\.agent_queue\s+set owner_only = true", body)
    assert not re.search(r"select\s+[^;]*\bbody\b[^;]*from public\.agent_queue", body, re.I)
    # The owner keeps every row; a seat keeps every unmarked one; the helper functions, never an inline EXISTS.
    assert "(public.is_business_member(business_id) and not owner_only)" in body
    assert "or public.is_business_owner(business_id)" in body
    assert "exists (" not in body.lower()
    # chief_playbooks gets no new read rule.
    assert not re.search(r"create policy[^;]*on public\.chief_playbooks", body)


# ─── The app's approve and dismiss (manager and up) ───────────────────

@pytest.fixture
def queue(monkeypatch):
    import approvals_router as ar
    import sb_clients
    rows = {"q-rule": _rule(), "q-email": dict(ORDINARY[0])}

    def get(path, **k):
        if path.startswith("/businesses"):
            return [dict(BIZ)]
        qid = re.search(r"id=eq\.([^&]+)", path).group(1)
        return [dict(rows[qid])] if qid in rows else []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    return ar


def test_only_the_owner_can_open_their_suggestion(queue):
    assert queue._load_draft(BIZ["id"], "q-rule", True)["id"] == "q-rule"
    with pytest.raises(HTTPException) as e:
        queue._load_draft(BIZ["id"], "q-rule", False)
    assert e.value.status_code == 404 and e.value.detail == "draft not found"   # the same as a missing one
    assert queue._load_draft(BIZ["id"], "q-email", False)["id"] == "q-email"


def test_both_routes_ask_whether_the_login_is_the_owner():
    import approvals_router as ar
    for fn in (ar.approve_draft_endpoint, ar.dismiss_draft_endpoint):
        src = inspect.getsource(fn)
        assert 'item = _load_draft(business_id, queue_id, str(biz.get("owner_id") or "") == str(user.id))' in src


# ─── Chief's queue verbs ──────────────────────────────────────────────

@pytest.mark.parametrize("uid, want", [(OWNER, ["q-rule", "q-email"]), ("", ["q-rule", "q-email"]),
                                       (ADMIN, ["q-email"])])
def test_chiefs_queue_verbs_read_the_owners_suggestions_only_for_the_owner(monkeypatch, uid, want):
    import chief_of_staff as chief

    patched = []

    async def sb(client, method, path, body=None):
        if method == "PATCH":
            patched.append(re.search(r"id=eq\.([^&]+)", path).group(1))
            return [{"id": patched[-1]}]
        return [_rule(), dict(ORDINARY[0])]
    monkeypatch.setattr(chief, "_sb", sb)

    async def reviewed(qid):
        return None
    monkeypatch.setattr(chief, "_mark_draft_reviewed", reviewed)

    async def go():
        token = chief._TURN_USER_ID.set(uid)
        try:
            one = await chief._queue_rows(None, dict(BIZ), "/agent_queue?id=eq.q-rule")
            bulk = await chief.handle_bulk_dismiss(None, dict(BIZ), {"filter": "all"})
            return one, bulk
        finally:
            chief._TURN_USER_ID.reset(token)
    one, bulk = asyncio.run(go())
    assert [r["id"] for r in one] == want
    assert patched == want and bulk["result"] == f"dismissed {len(want)} of {len(want)}"


def test_approve_and_dismiss_by_id_go_through_the_owner_aware_read():
    import chief_of_staff as chief
    src = inspect.getsource(chief)
    # Every read of one queue row by id in a queue verb uses _queue_rows, or _approvable_rows where it approves
    # (approve, its "latest", and edit): the owner signed in, never a run with nobody.
    assert not re.search(r'_sb\(client, "GET",\s*f"/agent_queue\?id=eq\.\{qid\}', src)
    assert 'latest = await _approvable_rows(client, biz,' in src


def test_the_snapshot_drops_them_for_other_logins_and_fixes_the_total():
    import chief_of_staff as chief
    rows = [_rule(), dict(ORDINARY[0])]
    out = chief._queue_for_login({"queue": rows, "recent_queue_24h": rows, "queue_total": 7})
    assert [r["id"] for r in out["queue"]] == ["q-email"]
    assert "body" not in out["queue"][0]          # read only to tell; the lane trim sees the row as before
    assert [r["id"] for r in out["recent_queue_24h"]] == ["q-email"]
    assert out["queue_total"] == 6
    # Nothing marked: the total is left as it was.
    same = chief._queue_for_login({"queue": [dict(ORDINARY[0])], "queue_total": None})
    assert "queue_total" not in same


def test_approving_the_owners_suggestion_by_id_from_another_login_finds_nothing(monkeypatch):
    import chief_of_staff as chief

    async def sb(client, method, path, body=None):
        assert method == "GET", "nothing may be written"
        return [_rule()]
    monkeypatch.setattr(chief, "_sb", sb)

    async def go(uid, action):
        token = chief._TURN_USER_ID.set(uid)
        try:
            return await chief.handle_approve_draft(None, dict(BIZ), action)
        finally:
            chief._TURN_USER_ID.reset(token)
    out = asyncio.run(go(ADMIN, {"queue_id": "q-rule"}))
    assert out.get("failed") and "couldn't find" in out["result"] and out.get("label")   # as a missing draft
    # "Approve the latest" looks past a run of the owner's own (up to 50), never only the newest few.
    src = inspect.getsource(chief.handle_approve_draft)
    assert "limit=50&select=id,channel,action_type,body" in src


@pytest.mark.parametrize("marked, want", [(3, 22), (0, 25), (None, None)])
def test_a_non_owners_total_past_the_page_leaves_out_every_one_of_the_owners(monkeypatch, marked, want):
    import chief_of_staff as chief
    import sb_clients
    asked = []

    async def count(client, path, **k):
        asked.append(path)
        return marked
    monkeypatch.setattr(sb_clients, "sb_count_as_current_context", count)
    page = [_rule(), *[dict(ORDINARY[0], id=f"q-{i}") for i in range(9)]]
    out = asyncio.run(chief._queue_total_for_login(None, dict(BIZ), {"queue": page, "queue_total": 25}))
    assert out == {"queue_total": want}
    assert "status=eq.draft" in asked[0] and "body=like.*" in asked[0] and "chief%3Anightly" in asked[0]
    # Every draft on the page: no read, the page's own total stands.
    asked.clear()
    assert asyncio.run(chief._queue_total_for_login(None, dict(BIZ), {"queue": page, "queue_total": 10})) == {}
    assert not asked


def test_the_sql_waits_at_most_five_seconds_for_the_table():
    body = open(SQL, encoding="utf-8").read()
    assert body.index("set local lock_timeout = '5s'") < body.index("alter table public.agent_queue")


# ─── Never quoted where other logins read (W3's review of 0fa0c8f4) ───────────────────────────────

import json

WORDS = "A made-up rule."
UBIZ = {**BIZ, "id": "11111111-1111-4111-8111-111111111111"}


def _db(monkeypatch, *rows):
    """Queue reads give only the selected columns. Returns everything posted."""
    import push_notifications
    import sample_church
    import sb_clients
    posted = []

    def get(path, **k):
        if path.startswith("/businesses"):
            return [dict(UBIZ)]
        if not path.startswith("/agent_queue"):
            return []
        cols = re.search(r"select=([^&]+)", path).group(1)
        return [dict(r) if cols == "*" else {c: r.get(c) for c in cols.split(",")} for r in rows]
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda *a, **k: [{"id": "q"}])
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, row, **k: posted.append((path, row)) or [row])
    monkeypatch.setattr(sample_church, "exclude", lambda *a, **k: "")
    monkeypatch.setattr(sample_church, "drop_samples", lambda rows, *a, **k: rows)
    monkeypatch.setattr(push_notifications, "send_to_user", lambda *a, **k: 1)
    return posted


def _as(uid, make):
    import chief_of_staff as chief

    async def go():
        token = chief._TURN_USER_ID.set(uid)
        try:
            return await make()
        finally:
            chief._TURN_USER_ID.reset(token)
    return asyncio.run(go())


def test_the_shared_words_stand_in_for_the_owners_suggestion_only():
    assert ap.shared_subject(_rule()) == ap.OWNER_ONLY_WORDS == "A suggested rule for you to look at"
    assert ap.shared_subject(ORDINARY[0]) == "A reply" and ap.shared_subject(None, "draft") == "draft"
    rows = ap.shared_rows([{**_rule(), "ai_reasoning": "Because of a made-up chat."}, dict(ORDINARY[0])])
    assert rows[0] == {k: v for k, v in rows[0].items() if k not in ("body", "ai_reasoning")}
    assert rows[0]["subject"] == ap.OWNER_ONLY_WORDS and rows[1]["subject"] == "A reply"
    assert all("body" not in r for r in rows) and WORDS not in json.dumps(rows)


@pytest.mark.parametrize("job", ["remind_due", "expire_due"])
def test_the_reminder_and_the_expiry_never_quote_the_owners_suggestion(monkeypatch, job):
    import proposal_life
    posted = _db(monkeypatch, _rule(business_id=UBIZ["id"]))
    getattr(proposal_life, job)()
    assert WORDS not in json.dumps(posted)
    # Not even a notification every login reads: the owner's phone has it.
    assert not [p for p, _ in posted if p == "/chief_notifications"]
    # An ordinary proposal still says what it is.
    posted = _db(monkeypatch, _rule(actor="agent:helper", surface="mcp", business_id=UBIZ["id"]))
    getattr(proposal_life, job)()
    assert WORDS in json.dumps(posted)


def test_the_reminder_counts_only_what_every_login_may_see(monkeypatch):
    import proposal_life
    pushed = []
    posted = _db(monkeypatch, _rule(business_id=UBIZ["id"]), {**ORDINARY[0], "business_id": UBIZ["id"]})
    import push_notifications
    monkeypatch.setattr(push_notifications, "send_to_user", lambda uid, **k: pushed.append((uid, k)) or 1)
    proposal_life.remind_due()
    [(path, row)] = posted
    assert row["title"] == "One thing needs your hand" and row["body"].startswith("A reply")
    assert pushed and pushed[0][0] == OWNER and pushed[0][1]["title"] == "2 things need your hand"


@pytest.mark.parametrize("gather", ["_gather_morning_data", "_gather_midday_data", "_gather_evening_data"])
def test_the_daily_briefs_are_never_given_the_owners_suggestion(monkeypatch, gather):
    import notification_engine as ne

    async def sb(client, method, path, body=None):
        if not path.startswith("/agent_queue"):
            return []
        cols = re.search(r"select=([^&]+)", path).group(1).split(",")
        return [{c: _rule(status="approved").get(c) for c in cols}]

    async def none_held(biz_id):
        return set(), ""
    monkeypatch.setattr(ne, "_sb", sb)
    monkeypatch.setattr(ne, "_needs_a_look", none_held)
    data = asyncio.run(getattr(ne, gather)(None, UBIZ["id"]))
    assert WORDS not in json.dumps(data) and WORDS not in ne._format_data_for_prompt(data)
    assert ap.OWNER_ONLY_WORDS in json.dumps(data)


def test_the_weekly_briefing_is_never_given_the_owners_suggestion():
    import growth_engine
    src = inspect.getsource(growth_engine)
    assert "pending = action_proposals.shared_rows(onboarding_welcome.without_welcome(" in src
    assert "{onboarding_welcome.SELECT_COLUMNS},channel,body" in src


def test_history_never_quotes_the_owners_dismissed_suggestion(monkeypatch):
    from types import SimpleNamespace
    import approvals_router as ar
    import turn_linkage
    _db(monkeypatch, _rule(business_id=UBIZ["id"]))
    kept = []
    monkeypatch.setattr(ar, "_require_manager", lambda *a: "owner")
    monkeypatch.setattr(turn_linkage, "mark_reviewed", lambda *a: None)
    monkeypatch.setattr(ar.audit_log, "record", lambda *a, **k: kept.append(k) or True)
    out = asyncio.run(ar.dismiss_draft_endpoint(UBIZ["id"], "q-rule", None, SimpleNamespace(id=OWNER)))
    assert kept and WORDS not in json.dumps(kept) and WORDS not in json.dumps(out)


def test_history_of_an_approval_leaves_out_what_running_it_said():
    import approvals_router as ar
    src = inspect.getsource(ar.approve_draft_endpoint)
    assert "result=None if mine else delivery" in src and "_unquoted(delivery or {}) if mine" in src
    assert '"subject": shared or None' in src and 'summary=label if ok else f"Approve failed: {shared or queue_id}"' in src
    assert ar._unquoted({"reason": "action_ran", "action_label": WORDS, "message": WORDS}) == {"reason": "action_ran"}


@pytest.mark.parametrize("uid", [OWNER, ADMIN])
def test_what_needs_me_lists_the_suggestion_for_the_owner_only(monkeypatch, uid):
    import chief_responsibilities as cr
    _db(monkeypatch, _rule(), ORDINARY[0])
    out = json.dumps(_as(uid, lambda: cr.handle_responsibility_status(None, dict(UBIZ), {"source": "approvals"})))
    assert (WORDS in out) is (uid == OWNER)
    assert "A reply" in out


@pytest.mark.parametrize("uid, runs", [(OWNER, 1), ("", 0), (ADMIN, 0)])
def test_only_the_owner_signed_in_approves_their_suggestion(monkeypatch, uid, runs):
    import chief_of_staff as chief
    approved = []

    async def sb(client, method, path, body=None):
        return [_rule()]

    async def approve(client, biz, item, **k):
        approved.append(item["id"])
        return {"ok": True, "sent": False, "reason": "action_ran", "action_label": f"Rule saved: {WORDS}"}

    async def reviewed(qid):
        return None
    monkeypatch.setattr(chief, "_sb", sb)
    monkeypatch.setattr(chief, "_do_approve_one", approve)
    monkeypatch.setattr(chief, "_mark_draft_reviewed", reviewed)
    out = _as(uid, lambda: chief.handle_approve_draft(None, dict(BIZ), {"queue_id": "latest"}))
    assert len(approved) == runs
    # The receipt goes to History and the activity list: never the words, even for the owner.
    assert WORDS not in json.dumps(out) and out.get("result") and out.get("label")
    # Edit approves too: nobody else finds it, and the owner is asked for the rule in their own words instead.
    edited = _as(uid, lambda: chief.handle_edit_draft(None, dict(BIZ), {"queue_id": "q-rule", "new_body": "x"}))
    assert edited.get("failed") and (edited["result"] == chief.NO_EDIT_SUGGESTION) is (uid == OWNER)
    bulk = inspect.getsource(chief.handle_bulk_approve)
    assert "_owner_signed_in(biz))" in bulk


def test_receipts_for_dismiss_save_and_rewrite_never_quote_it(monkeypatch):
    import chief_of_staff as chief

    async def sb(client, method, path, body=None):
        return [_rule()] if method == "GET" else [{"id": "q-rule"}]

    async def reviewed(qid):
        return None

    async def keep(qid, item):
        return None
    monkeypatch.setattr(chief, "_sb", sb)
    monkeypatch.setattr(chief, "_mark_draft_reviewed", reviewed)
    monkeypatch.setattr(chief, "_keep_draft_original", keep)
    out = _as(OWNER, lambda: chief.handle_dismiss_draft(None, dict(BIZ), {"queue_id": "q-rule"}))
    assert out["label"] == f"Dismissed: {ap.OWNER_ONLY_WORDS}"
    for verb in (chief.handle_save_draft, chief.handle_rewrite_draft):     # an ordinary draft's receipts
        assert "{_receipt_subject(item)}" in inspect.getsource(verb)


def test_full_autopilot_never_approves_the_owners_suggestion(monkeypatch):
    import chief_of_staff as chief
    approved = []

    async def full(*a, **k):
        return True, "full_auto"

    async def approve(client, biz, item, **k):
        approved.append(item["id"])
        raise RuntimeError("stop here")      # the sweep catches this, so nothing after it runs
    monkeypatch.setattr(chief, "_should_auto_approve", full)
    monkeypatch.setattr(chief, "_do_approve_one", approve)
    for row in (_rule(), dict(ORDINARY[0])):
        asyncio.run(chief._process_autopilot_for_draft(None, dict(BIZ), row))
    assert approved == ["q-email"]


def test_a_suggestion_is_never_a_document_or_a_contract(monkeypatch):
    import chief_contract_actions as cca
    import doc_guard
    _db(monkeypatch, _rule())
    with pytest.raises(HTTPException) as e:
        doc_guard.load_document("q-rule", BIZ["id"])
    assert e.value.status_code == 404
    assert cca._find_contract_draft(BIZ["id"], {"queue_id": "q-rule"}, None) == {"error": "I couldn't find that draft."}
    _db(monkeypatch, dict(ORDINARY[0]))
    assert doc_guard.load_document("q-email", BIZ["id"])["id"] == "q-email"


def test_a_non_owners_kinds_say_nothing_once_a_suggestion_is_taken_out():
    import chief_of_staff as chief
    page = chief._queue_marked([_rule(), dict(ORDINARY[0])])
    assert all("body" not in r for r in page) and page[0]["owner_only"] is True and "owner_only" not in page[1]
    out = chief._queue_for_login({"queue": page, "queue_total": 2, "queue_kinds": [["chief/chief_action", 1]]})
    assert [r["id"] for r in out["queue"]] == ["q-email"] and out["queue_kinds"] is None
    assert "queue_kinds" not in chief._queue_for_login({"queue": [dict(ORDINARY[0])], "queue_total": 1})


def test_the_sql_also_stops_after_thirty_seconds():
    body = open(SQL, encoding="utf-8").read()
    assert body.index("set local statement_timeout = '30s'") < body.index("alter table public.agent_queue")
    assert body.index("from pg_policies") < body.index("begin;")      # the list to run before it, too



@pytest.mark.parametrize("verb", ["handle_edit_draft", "handle_save_draft", "handle_rewrite_draft"])
def test_the_owners_suggestion_is_never_edited_in_place(monkeypatch, verb):
    import chief_of_staff as chief

    async def sb(client, method, path, body=None):
        assert method == "GET", "nothing may be written"
        return [_rule()]

    async def draft(*a, **k):
        return "Other words."

    async def keep(qid, item):
        return None
    monkeypatch.setattr(chief, "_sb", sb)
    monkeypatch.setattr(chief, "_draft_short", draft)
    monkeypatch.setattr(chief, "_keep_draft_original", keep)
    action = {"queue_id": "q-rule", "new_body": "Other words.", "instruction": "Say it shorter."}
    out = _as(OWNER, lambda: getattr(chief, verb)(None, dict(BIZ), action))
    assert out.get("failed") and out.get("label") and WORDS not in json.dumps(out)


def test_a_run_with_nobody_signed_in_never_reads_the_suggestion(monkeypatch):
    import chief_responsibilities as cr
    _db(monkeypatch, _rule(), ORDINARY[0])
    out = json.dumps(_as("", lambda: cr.handle_responsibility_status(None, dict(UBIZ), {"source": "approvals"})))
    assert WORDS not in out and "A reply" in out


def test_the_approve_route_knows_a_suggestion_from_the_row_as_loaded():
    import approvals_router as ar
    src = inspect.getsource(ar.approve_draft_endpoint)
    assert src.index("mine = action_proposals.owner_only(item)") < src.index("if payload.subject is not None")
    assert src.index("shared = action_proposals.shared_subject(item)") < src.index("if payload.subject is not None")
