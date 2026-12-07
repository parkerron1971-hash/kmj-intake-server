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
    # Every read of one queue row by id in a queue verb, and approve "latest", use _queue_rows.
    assert not re.search(r'_sb\(client, "GET",\s*f"/agent_queue\?id=eq\.\{qid\}', src)
    assert 'latest = await _queue_rows(client, biz,' in src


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
