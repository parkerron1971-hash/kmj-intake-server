"""Chief's turns are saved under the login that asked, and each login recalls its own
(chief_of_staff._archive_turn, _recall_whose; chief_brain_pass._owners_own;
supabase/APPLY-2026-11-24-chief-conversations-by-login.sql).

Kevin, 2026-11-23: "check out a conversation Jenessa was having with Chief". Her
words could not be read: the table let only the owner save, and a turn was saved
as the person who asked.

Pins:
  * once a row keeps its login, the server saves every turn itself, with the
    login it verified; before that, a turn is saved exactly as it always was
  * a recall keeps to whoever is asking: an office login its own, the owner the
    owner's own and the rows from before a login was kept; a surface with no
    login in it acts for the owner, never for the team
  * an office login may recall (it reads only its own)
  * what Chief learns nightly comes from the owner's conversations only
  * "couldn't tell whether a login is kept" is never read as "none is kept":
    the recall still sends its filter, and the nightly pass fails its run
  * CHIEF_TURNS_BY_LOGIN=off stops the server's save, and nothing else
  * the SQL: who asked, an index, the two row rules, no rule that lets one login
    read another's (the rules themselves run on a real Postgres in
    __tests__/chief_conversations_by_login_db.mjs)
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from unittest.mock import AsyncMock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_areas as ca  # noqa: E402
import chief_brain_pass as cbp  # noqa: E402
import chief_of_staff as cos  # noqa: E402
import chief_turns_by_login as ctl  # noqa: E402
import sb_clients  # noqa: E402

OWNER = "00000000-0000-4000-8000-0000000000aa"
JENESSA = "00000000-0000-4000-8000-0000000000bb"
BIZ = {"id": "11111111-1111-4111-8111-111111111111", "owner_id": OWNER, "name": "Love City Church",
       "type": "ministry"}
SQL = os.path.join(ROOT, "supabase", "APPLY-2026-11-24-chief-conversations-by-login.sql")


@pytest.fixture
def column(monkeypatch):
    """Whether chief_conversations keeps who asked (the file applied) is set by the test:
    True, False, or None for "couldn't tell"."""
    state = {"there": True}
    monkeypatch.setattr(ctl, "keeps_login", lambda: state["there"])
    monkeypatch.delenv("CHIEF_TURNS_BY_LOGIN", raising=False)
    return state


def as_login(uid):
    return cos._TURN_USER_ID.set(uid)


def archive(monkeypatch, uid):
    """Run one turn's save; returns (rows the server wrote, rows written as the person)."""
    served, as_person = [], []
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body, **k: served.append((path, body)) or [body])

    async def sb(client, method, path, body=None, *a, **k):
        as_person.append((method, path, body))
        return [body]
    monkeypatch.setattr(cos, "_sb", sb)
    token = as_login(uid)
    try:
        asyncio.run(cos._archive_turn(None, BIZ, "Give Shoshanna the December announcements",
                                      "I haven't done this yet.", [{"type": "give_assignment", "label": "x",
                                                                    "result": "Failed: HELD"}]))
    finally:
        cos._TURN_USER_ID.reset(token)
    return served, as_person


# ─── Saving ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("uid", [JENESSA, OWNER])
def test_once_a_row_keeps_its_login_the_server_saves_the_turn_under_it(monkeypatch, column, uid):
    served, as_person = archive(monkeypatch, uid)
    assert not as_person, "never as the person: the table would refuse an office login without a word"
    (path, row), = served
    assert path == "/chief_conversations" and row["user_id"] == uid and row["business_id"] == BIZ["id"]
    assert row["messages"][0] == {"role": "user", "content": "Give Shoshanna the December announcements"}
    assert row["actions_taken"][0]["type"] == "give_assignment"


def test_before_the_column_a_turn_is_saved_exactly_as_it_always_was(monkeypatch, column):
    column["there"] = False
    served, as_person = archive(monkeypatch, JENESSA)
    assert not served
    (method, path, row), = as_person
    assert (method, path) == ("POST", "/chief_conversations") and "user_id" not in row


@pytest.mark.parametrize("unsure", [None])
def test_a_turn_is_never_saved_under_a_login_on_a_guess(monkeypatch, column, unsure):
    column["there"] = unsure
    served, as_person = archive(monkeypatch, JENESSA)
    assert not served and len(as_person) == 1


def test_the_switch_stops_the_servers_save_and_only_that(monkeypatch, column):
    monkeypatch.setenv("CHIEF_TURNS_BY_LOGIN", "off")
    served, as_person = archive(monkeypatch, JENESSA)
    assert not served and len(as_person) == 1 and "user_id" not in as_person[0][2]
    # A read still keeps to whose it is.
    assert f"&user_id=eq.{JENESSA}&" in recall_path(monkeypatch, JENESSA)


def test_with_nobody_in_the_turn_nothing_is_saved_as_the_server(monkeypatch, column):
    served, as_person = archive(monkeypatch, "")
    assert not served and len(as_person) == 1 and "user_id" not in as_person[0][2]


def test_a_save_that_does_not_land_never_costs_the_turn(monkeypatch, column, capsys):
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body, **k: None)
    monkeypatch.setattr(cos, "_sb", AsyncMock(side_effect=AssertionError("not as the person")))
    token = as_login(JENESSA)
    try:
        asyncio.run(cos._archive_turn(None, BIZ, "hello", "hi", []))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert "a turn wasn't saved" in capsys.readouterr().out


# ─── Recalling ────────────────────────────────────────────────────────

def recall_path(monkeypatch, uid, biz=BIZ):
    seen = []

    async def sb(client, method, path, *a, **k):
        seen.append(path)
        return []
    monkeypatch.setattr(cos, "_sb", sb)
    token = as_login(uid)
    try:
        out = asyncio.run(cos.handle_recall_conversation(None, biz, {"query": "announcements"}))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert out["result"] and out["label"]
    return seen[0]


def test_an_office_login_recalls_only_its_own(monkeypatch, column):
    path = recall_path(monkeypatch, JENESSA)
    assert f"&user_id=eq.{JENESSA}&" in path and "or=(" not in path
    assert f"business_id=eq.{BIZ['id']}" in path


def test_the_owner_recalls_the_owners_own_and_what_was_saved_before(monkeypatch, column):
    path = recall_path(monkeypatch, OWNER)
    assert f"&or=(user_id.is.null,user_id.eq.{OWNER})&" in path


def test_a_surface_with_no_login_acts_for_the_owner_never_for_the_team(monkeypatch, column):
    """An outside agent's recall (the connector) has no person in it."""
    path = recall_path(monkeypatch, "")
    assert f"&or=(user_id.is.null,user_id.eq.{OWNER})&" in path and JENESSA not in path
    assert "&user_id=is.null&" in recall_path(monkeypatch, "", {"id": BIZ["id"]})


def test_before_the_column_the_recall_reads_as_it_always_did(monkeypatch, column):
    column["there"] = False
    path = recall_path(monkeypatch, JENESSA)
    assert "user_id" not in path


def test_when_it_cant_be_told_the_recall_still_keeps_to_whose_it_is(monkeypatch, column):
    """A read made as the server has no row rule behind it: no filter would hand over the team's."""
    column["there"] = None
    assert f"&user_id=eq.{JENESSA}&" in recall_path(monkeypatch, JENESSA)
    assert f"&or=(user_id.is.null,user_id.eq.{OWNER})&" in recall_path(monkeypatch, "")


def test_an_office_login_may_recall_and_is_told_its_conversations_are_its_own():
    lane = {"areas": ["people_care"], "role": "manager", "lane": "people_care"}
    assert ca.refusal("recall_conversation", {}, lane) is None
    assert "recall_conversation" not in ca.OWNERS and ca.VERBS["recall_conversation"] == (ca.ALL,)
    said = ca.block(lane, {"role": "manager", "name": "Jenessa McCloud", "first_name": "Jenessa"}, BIZ)
    assert "The owner's own memories and past conversations aren't shown to this login" in said
    assert "This login's own earlier conversations with you are theirs: recall_conversation finds them." in said


# ─── What Chief learns from ───────────────────────────────────────────

def test_the_nightly_pass_learns_from_the_owners_conversations_only(monkeypatch, column):
    reads = {"/businesses": [{"owner_id": OWNER}]}
    monkeypatch.setattr(cbp.sb_clients, "sb_get_as_service", lambda path: reads.get(path.split("?")[0]))
    # The owner's login only: a row with no login is the app's second copy of a chat the server saved, and it
    # carries no private mark.
    assert cbp._owners_own(BIZ["id"]) == f"&user_id=eq.{OWNER}"
    # With CHIEF_TURNS_BY_LOGIN off, the owner's turns are saved with no login again: those count too, as before.
    monkeypatch.setenv("CHIEF_TURNS_BY_LOGIN", "off")
    assert cbp._owners_own(BIZ["id"]) == f"&or=(user_id.is.null,user_id.eq.{OWNER})"
    monkeypatch.delenv("CHIEF_TURNS_BY_LOGIN")
    # A business with no owner on its row: only the rows with no login.
    reads["/businesses"] = [{}]
    assert cbp._owners_own(BIZ["id"]) == "&user_id=is.null"
    # The owner can't be read, or whether a login is kept can't be told: the run fails (its window
    # is reviewed again), never a read of everybody's words.
    reads["/businesses"] = None
    with pytest.raises(cbp.ReadFailed):
        cbp._owners_own(BIZ["id"])
    reads["/businesses"] = [{"owner_id": OWNER}]
    column["there"] = None
    with pytest.raises(cbp.ReadFailed):
        cbp._owners_own(BIZ["id"])
    column["there"] = False
    assert cbp._owners_own(BIZ["id"]) == ""
    import inspect
    assert "{_owners_own(bid)}" in inspect.getsource(cbp.gather)


# ─── Whether a login is kept ──────────────────────────────────────────

def test_whether_a_login_is_kept_true_false_or_couldnt_tell(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    answers, asked = {}, []

    def get(path):
        asked.append(path)
        return answers.get("user_id" if "select=user_id" in path else "id")
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    ctl.forget()
    try:
        # Neither read answers: couldn't tell, and nothing is remembered.
        assert ctl.keeps_login() is None and ctl.keeps_login() is None and len(asked) == 4
        # The table answers and the column doesn't: not there yet (remembered a while).
        answers["id"] = []
        assert ctl.keeps_login() is False
        n = len(asked)
        assert ctl.keeps_login() is False and len(asked) == n
        # Asked again later, the column answers: there, for good, whatever fails afterwards.
        monkeypatch.setattr(ctl, "ABSENT_SECONDS", 0)
        answers["user_id"] = []
        assert ctl.keeps_login() is True
        answers.clear()
        n = len(asked)
        assert ctl.keeps_login() is True and len(asked) == n
    finally:
        ctl.forget()
    monkeypatch.delenv("SUPABASE_URL")
    assert ctl.keeps_login() is False, "no database configured: as it always was"


def test_the_switch_reads_off_only_when_it_says_off(monkeypatch):
    monkeypatch.delenv("CHIEF_TURNS_BY_LOGIN", raising=False)
    assert ctl.on()
    for said, want in (("off", False), (" OFF ", False), ("on", True), ("", True), ("no", True)):
        monkeypatch.setenv("CHIEF_TURNS_BY_LOGIN", said)
        assert ctl.on() is want


# ─── The SQL ──────────────────────────────────────────────────────────

def test_the_sql_keeps_who_asked_and_lets_no_login_read_anothers():
    sql = open(SQL, encoding="utf-8").read()
    live = "\n".join(ln for ln in sql.split("\n") if not ln.lstrip().startswith("--"))
    assert "add column if not exists user_id uuid" in live
    assert "create index if not exists chief_conversations_business_user" in live
    assert live.count("create policy") == 2 and "begin;" in live and "commit;" in live
    owner = live[live.index("create policy chief_conversations_business_owner"):live.index(
        "create policy chief_conversations_own_read")]
    assert owner.count("(user_id is null or user_id = auth.uid())") == 2, "read and write, both"
    assert "owner_id = auth.uid()" in owner
    own = live[live.index("create policy chief_conversations_own_read"):]
    assert "for select to authenticated" in own
    assert "user_id = auth.uid()" in own
    assert "(public.is_business_member(business_id) or public.is_business_collaborator(business_id))" in own
    # No rule opens the table wider than a login's own rows, and nothing here is destructive to rows.
    assert not re.search(r"using\s*\(\s*true\s*\)", live, re.I)
    assert not re.search(r"\b(delete from|truncate|drop table|drop column)\b", live, re.I)
    # The ledger lists it, and says it is waiting.
    ledger = open(os.path.join(ROOT, "docs", "MIGRATIONS.md"), encoding="utf-8").read()
    row = next(ln for ln in ledger.split("\n") if "APPLY-2026-11-24-chief-conversations-by-login.sql" in ln)
    assert "APPLIED" in row, "the ledger says where it stands"
    # The rollback names the switch first (the server keeps saving whatever the row rules say).
    assert sql.index("CHIEF_TURNS_BY_LOGIN=off") > sql.index("-- ROLLBACK")
    from __tests__.db_checks_ci import runs_in_ci
    assert runs_in_ci("__tests__/chief_conversations_by_login_db.mjs")
    assert "CHIEF_TURNS_BY_LOGIN=" in open(os.path.join(ROOT, ".env.example"), encoding="utf-8").read()
