"""When the money rows don't open for a login, Chief says so and never reads the empty rows as zero
(chief_areas.money_view, MONEY_HIDDEN; M-23 step 3).

- money_view asks the database's own guard (rpc ministry_finance_guard), as the login, only where it matters:
  a login that isn't the owner, at a business the money wall stands in front of, in a turn with the login's
  token. Kept a minute; a read that failed is UNKNOWN and isn't kept.
- Hidden: the money verbs are refused (a scheduled one too), the context and the turn's sources lose their
  money, and the prompt says money is hidden from this login, not zero. Whatever the login's areas: an area
  never opens money.
- Not hidden: everything answers as before, for a login with no scope and for a lane.
- The Python list of walled types is the SQL's (ministry_finance_walled), so the two never disagree on which
  businesses are asked.
Made-up ids only."""
from __future__ import annotations

import pathlib
import re

import pytest

import chief_areas as ca

REAL_READ = ca._read_money_view          # conftest pins it to "not hidden" for every other test
ROOT = pathlib.Path(__file__).resolve().parent.parent
CHURCH, SHOP = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
OWNER, MANAGER = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000004"


@pytest.fixture()
def wire(monkeypatch):
    """The two reads money_view makes: the business row (as the server) and the guard (as the login)."""
    import sb_clients
    state = {"jwt": "the-login-token", "biz": {CHURCH: {"owner_id": OWNER, "type": "Church"},
                                              SHOP: {"owner_id": OWNER, "type": "barber"}},
             "guard": False, "calls": [], "biz_fail": False}
    monkeypatch.setattr(ca, "_read_money_view", REAL_READ)
    monkeypatch.setattr(sb_clients, "get_current_user_jwt", lambda: state["jwt"])

    def get(path, redact=False):
        state["calls"].append(("get", path))
        if state["biz_fail"]:
            return None
        bid = re.search(r"id=eq\.([^&]+)", path).group(1)
        row = state["biz"].get(bid)
        return [dict(row)] if row else []

    def post(path, body, jwt, prefer=None):
        state["calls"].append(("rpc", path, body, jwt))
        g = state["guard"]
        if isinstance(g, Exception):
            raise g
        return g

    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    monkeypatch.setattr(sb_clients, "sb_post_as_user", post)
    ca._MONEY_CACHE.clear()
    yield state
    ca._MONEY_CACHE.clear()


@pytest.fixture()
def hidden():
    tok = ca.MONEY_HIDDEN.set(ca.HIDDEN)
    yield
    ca.MONEY_HIDDEN.reset(tok)


# ─── The list ─────────────────────────────────────────────────────────

def test_the_walled_types_are_the_databases():
    sql = (ROOT / "supabase" / "APPLY-2026-11-18-church-money-holders.sql").read_text(encoding="utf-8")
    body = sql[sql.index("create or replace function public.ministry_finance_walled"):]
    body = body[:body.index("$$;")]
    listed = re.search(r"\bin\s*\(([^)]*)\)\s*\)\s*;", body).group(1)
    assert frozenset(re.findall(r"'([a-z_]+)'", listed)) == ca.WALLED_TYPES
    # The same normalization as the SQL's: trimmed, lower case, every run of hyphens and spaces one underscore.
    for t in ("Church", " faith-based ", "Faith  Based", "NOT-FOR-PROFIT", "Religious Org"):
        assert ca.walled_type(t), t
    for t in ("", None, "barber", "nonprofit consultant", "churchy"):
        assert not ca.walled_type(t), t


# ─── Asking the database ──────────────────────────────────────────────

def test_a_login_the_wall_keeps_out_is_hidden_asked_as_itself(wire):
    assert ca.money_view(CHURCH, MANAGER) == ca.HIDDEN
    rpc = [c for c in wire["calls"] if c[0] == "rpc"]
    assert rpc == [("rpc", "/rpc/ministry_finance_guard", {"b_id": CHURCH}, "the-login-token")]


def test_a_login_the_wall_lets_in_reads_as_before(wire):
    wire["guard"] = True
    assert ca.money_view(CHURCH, MANAGER) is None


def test_nobody_is_asked_where_it_cant_matter(wire):
    assert ca.money_view(CHURCH, OWNER) is None                  # the owner
    assert ca.money_view(SHOP, MANAGER) is None                  # a business the wall isn't in front of
    assert ca.money_view("33333333-3333-4333-8333-333333333333", MANAGER) is None    # no such business
    assert ca.money_view(None, MANAGER) is None and ca.money_view(CHURCH, None) is None
    assert not [c for c in wire["calls"] if c[0] == "rpc"]
    wire["jwt"] = None                                           # the server's own reads (no login token)
    ca._MONEY_CACHE.clear()
    wire["calls"].clear()
    assert ca.money_view(CHURCH, MANAGER) is None
    assert wire["calls"] == []


def test_kept_a_minute_and_a_failure_is_unknown_and_not_kept(wire, monkeypatch):
    assert ca.money_view(CHURCH, MANAGER) == ca.HIDDEN
    n = len(wire["calls"])
    assert ca.money_view(CHURCH, MANAGER) == ca.HIDDEN
    assert len(wire["calls"]) == n
    ca.forget(CHURCH)
    for broken in (None, RuntimeError("down"), [{"x": 1}]):
        wire["guard"] = broken
        assert ca.money_view(CHURCH, MANAGER) == ca.UNKNOWN, broken
        assert (CHURCH, MANAGER) not in ca._MONEY_CACHE
    wire["guard"], wire["biz_fail"] = False, True
    assert ca.money_view(CHURCH, MANAGER) == ca.UNKNOWN


# ─── What Chief does with it ──────────────────────────────────────────

LANE = {"areas": ["people_care", "office"], "role": "member", "lane": None}
MONEY_LANE = {"areas": ["giving_money", "office"], "role": "manager", "lane": None}


def test_hidden_refuses_the_money_verbs_and_a_scheduled_one_whatever_the_areas(hidden):
    for scope in (None, MONEY_LANE):
        why = ca.refusal("giving_summary", {}, scope)
        assert why == ca.MONEY_HIDDEN_REFUSAL
        assert ca.refusal("schedule_action", {"action": {"type": "create_invoice"}}, scope) == ca.MONEY_HIDDEN_REFUSAL
        assert ca.refusal("show_view", {"view": "invoices"}, scope) == ca.MONEY_HIDDEN_REFUSAL
        assert ca.refusal("create_task", {}, scope) is None              # not money: as before
    assert ca.refusal("create_task", {}, None) is None
    assert ca.refusal("schedule_action", {"action": {"type": "create_task"}}, None) is None


def test_not_hidden_answers_as_before():
    assert ca.MONEY_HIDDEN.get() is None
    assert ca.refusal("giving_summary", {}, None) is None
    assert ca.refusal("giving_summary", {}, MONEY_LANE) is None
    assert ca.refusal("giving_summary", {}, LANE) is not None and ca.refusal("giving_summary", {}, LANE) != \
        ca.MONEY_HIDDEN_REFUSAL
    ctx = {"open_invoices": [{"id": "i"}], "memories": ["m"], "queue": [{"type": "invoice_reminder"}]}
    assert ca.trim_context(ctx, None) is ctx
    vals = {"bookkeeping_block": "BOOKS", "forecast": {"x": 1}}
    assert ca.trim_sources(vals, None) is vals
    assert "hidden from this login" not in ca.block(None, None, None)


def test_hidden_with_no_lane_takes_out_only_the_money(hidden, monkeypatch):
    import chief_of_staff
    monkeypatch.setattr(chief_of_staff, "_is_owner_standing_instruction", lambda m: False)
    ctx = {"open_invoices": [{"id": "i"}], "open_invoices_complete": True, "products": [{"id": "p"}],
           "offerings": [{"id": "o"}], "events": [{"event_type": "giving_received"}, {"event_type": "contact_created"}],
           "projects": [{"name": "Roof", "value": 9000}], "strategy_track": {"x": 1}, "business_track": {"y": 2},
           "memories": ["the owner's note"], "notifications": [{"n": 1}],
           "queue": [{"type": "invoice_reminder", "subject": "Invoice due"}, {"type": "follow_up", "subject": "Hi"}],
           "queue_total": 2}
    out = ca.trim_context(ctx, None)
    assert out["open_invoices"] == [] and out["open_invoices_complete"] is False
    assert out["products"] == [] and out["offerings"] == []
    assert out["events"] == [{"event_type": "contact_created"}]
    assert out["projects"] == [{"name": "Roof", "value": 0}]
    assert out["strategy_track"] is None and out["business_track"] is None
    assert [q["subject"] for q in out["queue"]] == ["Hi"] and out["queue_total"] == 1
    # Nothing else a login with no lane reads is touched.
    assert out["memories"] == ["the owner's note"] and out["notifications"] == [{"n": 1}]
    assert "chief_area_scope" not in out
    assert ca.trim_sources({"bookkeeping_block": "BOOKS", "forecast": {"x": 1}, "habit_block": "H"}, None) == \
        {"bookkeeping_block": "", "forecast": None, "habit_block": "H"}
    assert ca.trim_view({"invoices": [{"id": 1}], "notes": "n"}, None) == {"invoices": [], "notes": "n"}


def test_hidden_with_a_money_area_still_takes_out_the_money(hidden, monkeypatch):
    import chief_of_staff
    monkeypatch.setattr(chief_of_staff, "_is_owner_standing_instruction", lambda m: False)
    out = ca.trim_context({"open_invoices": [{"id": "i"}], "queue": []}, MONEY_LANE)
    assert out["open_invoices"] == [] and out["chief_area_scope"] == MONEY_LANE
    assert ca.trim_sources({"bookkeeping_block": "BOOKS", "forecast": 1}, MONEY_LANE)["bookkeeping_block"] == ""
    assert ca.trim_result("contact_deep_dive", {"timeline": [], "summary": {}, "events": [
        {"event_type": "giving_received"}], "queue_history": []}, MONEY_LANE)["events"] == []


def test_the_prompt_says_hidden_not_zero(hidden):
    text = ca.block(None, None, None)
    assert text.strip() == ca.MONEY_HIDDEN_LINE
    assert "not zero" in text and "$0" in text
    assert ca.MONEY_HIDDEN_LINE in ca.block(MONEY_LANE, None, None)
    # A lane without Giving already has its own money line: it isn't said twice.
    lane = ca.block(LANE, None, None)
    assert ca.MONEY_HIDDEN_LINE not in lane and "Money isn't this login's" in lane


def test_couldnt_tell_says_so():
    tok = ca.MONEY_HIDDEN.set(ca.UNKNOWN)
    try:
        assert ca.block(None, None, None).strip() == ca.MONEY_UNKNOWN_LINE
        assert ca.refusal("giving_summary", {}, None) is None           # not refused on a failed read
        ctx = {"open_invoices": [1]}
        assert ca.trim_context(ctx, None) is ctx
    finally:
        ca.MONEY_HIDDEN.reset(tok)


def test_the_chat_turn_sets_it_beside_the_lane_and_resets_it():
    src = (ROOT / "chief_of_staff.py").read_text(encoding="utf-8")
    at = src.index("_area_token = chief_areas.TURN.set(_area_scope)")
    sets = src.index("_money_hidden_token = chief_areas.MONEY_HIDDEN.set(")
    assert 0 < sets - at < 600
    assert "chief_areas.money_view, req.business_id, str(user_session.user.id)" in src[sets:sets + 300]
    assert src.index("chief_areas.MONEY_HIDDEN.reset(_money_hidden_token)") > src.index(
        "chief_areas.TURN.reset(_area_token)")
    # The texts and replies (chief_areas.inbox_closed) trim on the same line.
    assert "if chief_areas.TURN.get() is not None or chief_areas.money_hidden() or chief_areas.inbox_closed():" \
        in src
