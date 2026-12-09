"""When a church's texts or email replies don't open for a login, Chief says so and never reads the empty list as
"nobody texted" (chief_areas.inbox_view, INBOX; M-23 step 3, group 2).

- inbox_view asks the server's own check (church_texts_reach, which reads what the database's rule reads), only
  where it matters: a login that isn't the owner, in a turn with the login's token. Kept a minute; a read that
  failed is UNKNOWN and isn't kept.
- Hidden: the texts (or the replies) come out of the context, the texts block says hidden, not none, the prompt
  says so, and the mark-read verb is refused in words (a scheduled one too).
- A lane: the texts are People & care's and the Office's. Messages & safety keeps the replies, not the texts.
- mark_sms_read writes through the server after the texts' own check (it only ever worked for the owner as the
  login), pinned to the business.
Made-up ids only."""
from __future__ import annotations

import asyncio
import pathlib

import pytest
from fastapi import HTTPException

import chief_areas as ca
import church_texts_reach as ctr

REAL_READ = ca._read_inbox_view          # conftest pins it to "they open" for every other test
ROOT = pathlib.Path(__file__).resolve().parent.parent
CHURCH = "11111111-1111-4111-8111-111111111111"
OWNER, CARE, SAFETY, MEDIA = (f"00000000-0000-4000-8000-{n:012d}" for n in (1, 2, 3, 4))
SMS = "aaaaaaaa-0000-4000-8000-000000000001"


def seat(*areas, **kw):
    return {"admin": False, "open": False, "areas": set(areas), "duties": set(), "seated": True, **kw}


def lane(*areas):
    return {"areas": list(areas), "role": "manager", "lane": None}


@pytest.fixture()
def wire(monkeypatch):
    import sb_clients
    state = {"jwt": "the-login-token", "calls": [], "fail": False,
             "standing": {OWNER: None, CARE: seat("people_care"), SAFETY: seat("messages_safety"),
                          MEDIA: seat("worship_media")}}
    monkeypatch.setattr(ca, "_read_inbox_view", REAL_READ)
    monkeypatch.setattr(sb_clients, "get_current_user_jwt", lambda: state["jwt"])

    def standing(business_id, user_id):
        state["calls"].append(user_id)
        if state["fail"]:
            raise HTTPException(503, "busy")
        return state["standing"][user_id]

    monkeypatch.setattr(ctr, "standing", standing)
    ca._INBOX_CACHE.clear()
    yield state
    ca._INBOX_CACHE.clear()


@pytest.fixture()
def inbox():
    def put(view):
        return ca.INBOX.set(view)
    tokens = []
    yield lambda view: tokens.append(put(view))
    for t in reversed(tokens):
        ca.INBOX.reset(t)


# ─── asking ───────────────────────────────────────────────────────────

def test_a_login_the_rule_keeps_out_is_hidden(wire):
    assert ca.inbox_view(CHURCH, MEDIA) == {"texts": ca.HIDDEN, "replies": ca.HIDDEN}
    assert ca.inbox_view(CHURCH, SAFETY) == {"texts": ca.HIDDEN, "replies": None}


def test_a_login_the_rule_lets_in_and_the_owner_read_as_before(wire):
    assert ca.inbox_view(CHURCH, CARE) is None
    assert ca.inbox_view(CHURCH, OWNER) is None


def test_nobody_is_asked_without_the_logins_token(wire):
    wire["jwt"] = None
    assert ca.inbox_view(CHURCH, MEDIA) is None
    assert ca.inbox_view(CHURCH, None) is None
    assert wire["calls"] == []


def test_kept_a_minute_and_a_failure_is_unknown_and_not_kept(wire):
    ca.inbox_view(CHURCH, MEDIA)
    ca.inbox_view(CHURCH, MEDIA)
    assert wire["calls"] == [MEDIA]
    wire["fail"] = True
    assert ca.inbox_view(CHURCH, SAFETY) == {"texts": ca.UNKNOWN, "replies": ca.UNKNOWN}
    assert ca.inbox_view(CHURCH, SAFETY) == {"texts": ca.UNKNOWN, "replies": ca.UNKNOWN}
    assert wire["calls"].count(SAFETY) == 2


# ─── the context and the prompt ──────────────────────────────────────

CTX = {"sms_messages": [{"id": "t"}], "email_replies": [{"id": "r"}], "email_replies_withheld": 2,
       "memories": [{"id": "m"}], "queue": [{"id": "q"}]}


def test_nothing_hidden_and_no_lane_leaves_the_context_as_it_is():
    assert ca.trim_context(CTX, None) is CTX
    assert "aren't open to this login" not in ca.block(None, None, None)


def test_hidden_with_no_lane_takes_out_only_the_texts(inbox):
    inbox({"texts": ca.HIDDEN, "replies": None})
    out = ca.trim_context(dict(CTX), None)
    assert out["sms_messages"] == [] and out["sms_hidden"] is True
    assert out["email_replies"] == [{"id": "r"}] and out["memories"] == [{"id": "m"}] and out["queue"]
    assert "The church's texts aren't open to this login" in ca.block(None, None, None)


def test_hidden_replies_come_out_too(inbox):
    inbox({"texts": ca.HIDDEN, "replies": ca.HIDDEN})
    out = ca.trim_context(dict(CTX), None)
    assert out["email_replies"] == [] and out["email_replies_withheld"] == 0
    assert "The church's texts and email replies aren't open" in ca.block(None, None, None)


def test_messages_and_safety_keeps_the_replies_not_the_texts():
    out = ca.trim_context(dict(CTX), lane("messages_safety"))
    assert out["sms_messages"] == [] and out["sms_hidden"] is True
    assert out["email_replies"] == [{"id": "r"}]
    assert "The church's texts aren't open" in ca.block(lane("messages_safety"), None, None)


def test_people_and_care_and_the_office_keep_both():
    for areas in (("people_care",), ("office",)):
        out = ca.trim_context(dict(CTX), lane(*areas))
        assert out["sms_messages"] == [{"id": "t"}] and "sms_hidden" not in out
        assert out["email_replies"] == [{"id": "r"}]
        assert "aren't open to this login, so they don't show" not in ca.block(lane(*areas), None, None)


def test_worship_and_media_hear_where_their_volunteers_texts_are():
    text = ca.block(lane("worship_media"), None, None)
    assert "The church's texts and email replies aren't open" in text
    assert "volunteers' conversations" in text


def test_couldnt_tell_says_so(inbox):
    inbox({"texts": ca.UNKNOWN, "replies": ca.UNKNOWN})
    assert ca.INBOX_UNKNOWN_LINE in ca.block(None, None, None)
    assert ca.trim_context(CTX, None) is CTX


def test_the_texts_block_says_hidden_not_none():
    import chief_of_staff
    hidden = chief_of_staff._format_sms_block({"sms_messages": [], "sms_hidden": True})
    assert "not open to this login" in hidden and "none yet" not in hidden
    assert "none yet" in chief_of_staff._format_sms_block({"sms_messages": []})


# ─── the verbs ───────────────────────────────────────────────────────

def test_hidden_refuses_the_mark_read_verbs_and_a_scheduled_one(inbox):
    inbox({"texts": ca.HIDDEN, "replies": ca.HIDDEN})
    assert ca.refusal("mark_sms_read", {}, None) == ca.INBOX_REFUSAL["texts"]
    assert ca.refusal("mark_reply_read", {}, None) == ca.INBOX_REFUSAL["replies"]
    assert ca.refusal("schedule_action", {"action": {"type": "mark_sms_read"}}, None) == ca.INBOX_REFUSAL["texts"]
    assert ca.refusal("create_task", {}, None) is None


def test_the_texts_verb_is_people_and_cares_and_the_offices():
    assert ca.VERBS["mark_sms_read"] == ca.TEXTS == ctr.TEXTS_AREAS
    assert ca.refusal("mark_sms_read", {}, lane("messages_safety"))
    assert ca.refusal("mark_reply_read", {}, lane("messages_safety")) is None
    assert ca.refusal("mark_sms_read", {}, lane("office")) is None


@pytest.fixture()
def marked(monkeypatch):
    import chief_of_staff
    import sb_clients
    state = {"writes": [], "view": "all", "save": True}

    def patch(path, body, redact=False):
        state["writes"].append((path, body))
        return [{}] if state["save"] else None

    def view(business_id, user, min_role="viewer"):
        state["asked"] = (business_id, user.id, min_role)
        if isinstance(state["view"], Exception):
            raise state["view"]
        return state["view"]

    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    monkeypatch.setattr(ctr, "view", view)

    def run(action, user_id=CARE):
        tok = chief_of_staff._TURN_USER_ID.set(user_id)
        try:
            return asyncio.run(chief_of_staff.handle_mark_sms_read(None, {"id": CHURCH}, action))
        finally:
            chief_of_staff._TURN_USER_ID.reset(tok)
    state["run"] = run
    return state


def test_marking_texts_read_writes_through_the_server_pinned_to_the_church(marked):
    out = marked["run"]({"sms_id": SMS})
    assert out["result"] == "marked_read"
    assert marked["asked"] == (CHURCH, CARE, "member")
    assert marked["writes"] == [(f"/sms_messages?id=eq.{SMS}&business_id=eq.{CHURCH}", {"read": True})]
    marked["writes"].clear()
    assert marked["run"]({})["result"] == "marked_read"
    assert marked["writes"] == [(f"/sms_messages?business_id=eq.{CHURCH}&direction=eq.inbound&read=eq.false",
                                 {"read": True})]


def test_a_login_without_the_churchs_texts_is_told_and_nothing_changes(marked):
    marked["view"] = "volunteers"
    assert "Texts page" in marked["run"]({}, MEDIA)["result"]
    marked["view"] = HTTPException(403, ctr.NOT_YOURS)
    assert marked["run"]({}, SAFETY)["result"] == ctr.NOT_YOURS
    marked["view"] = HTTPException(404, "business not found")
    assert "Member seat" in marked["run"]({}, SAFETY)["result"]
    assert marked["writes"] == []


def test_a_bad_id_or_a_failed_write_says_so(marked):
    assert marked["run"]({"sms_id": "x&business_id=eq.y"})["result"] != "marked_read"
    assert marked["writes"] == []
    marked["save"] = False
    assert "couldn't be marked" in marked["run"]({"sms_id": SMS})["result"]


def test_the_servers_own_work_isnt_asked(marked):
    marked["view"] = HTTPException(403, "not asked")
    assert marked["run"]({}, "")["result"] == "marked_read"


def test_the_chat_turn_sets_it_beside_the_money_and_resets_it():
    src = (ROOT / "chief_of_staff.py").read_text(encoding="utf-8")
    money = src.index("_money_hidden_token = chief_areas.MONEY_HIDDEN.set(")
    sets = src.index("_inbox_token = chief_areas.INBOX.set(")
    assert 0 < sets - money < 600
    assert "chief_areas.inbox_view, req.business_id, str(user_session.user.id)" in src[sets:sets + 300]
    assert src.index("chief_areas.INBOX.reset(_inbox_token)") > src.index("chief_areas.TURN.reset(_area_token)")
