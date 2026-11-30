"""At a church, Chief says members and guests, never clients (church_words).

Kevin, 2026-11-30: "Chief keeps calling church MEMBERS 'clients'." The model's own replies did not (0 of 354
saved church replies in 60 days: the rule in the manual works). The word came from what never read that rule:
lines the server writes ("New client form", "... in my answers to clients", the step line "List client
forms"), what a lookup hands the model, and the call's first line and quick lane, told only "a small-business
owner's app".

Pins:
  * say(): client/customer become member, in the screens' own church dictionary, keeping case; never inside
    quotation marks, a link, an email address or an id
  * a church's step lines, action labels and results, and lookup results say no "client"; mail and notes keep
    their own words; any other business is untouched; CHURCH_WORDS=off is today
  * a card's title and column headings too, without changing the list every business shares
  * no second rule in the prompt: measured live, the call's first line said the word 0 of 48 times without
    one and 0 of 48 with it
  * slips(): a church reply that calls its people clients fails; saying the rule, quoting, or answering in the
    person's own word does not
"""
from __future__ import annotations

import asyncio
import inspect
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_conversation  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_tool_loop  # noqa: E402
import church_words as words  # noqa: E402
import vertical_terminology  # noqa: E402

CHURCH = {"id": "c1", "type": "church", "name": "Grace Fellowship"}
SHOP = {"id": "b1", "type": "barber", "name": "Fade Lab"}
WORD = re.compile(r"\b(?:clients?|customers?)\b", re.I)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("CHURCH_WORDS", raising=False)


# ── the words ────────────────────────────────────────────────────────────────────────────────────────

def test_the_words_come_from_the_church_dictionary_the_screens_use():
    assert vertical_terminology.get_term("ministry", "client") == "Member"
    assert vertical_terminology.get_term("ministry", "customers") == "Members"
    assert words._terms() == {"client": "member", "clients": "members", "customer": "member", "customers": "members"}


@pytest.mark.parametrize("before,after", [
    ("Client forms — none yet", "Member forms — none yet"),
    ("New client form — Visitor card", "New member form — Visitor card"),
    ("3 client forms", "3 member forms"),
    ("CLIENTS (3): Ana, Ben, Cara", "MEMBERS (3): Ana, Ben, Cara"),
    ("The customer's balance, and 2 Customers", "The member's balance, and 2 Members"),
    ("a client-facing email", "a member-facing email"),
    ("live on the website FAQ and in my answers to clients.", "live on the website FAQ and in my answers to members."),
])
def test_a_server_written_line_in_a_church_s_words(before, after):
    assert words.say(before) == after
    assert words.say(after) == after     # safe to run twice


@pytest.mark.parametrize("kept", [
    'FAQ added: "What should our clients wear?"',                  # someone's own words
    "Open https://x.app/f/client-intake",                          # a link
    "Sent to pat@clientcare.org and client_id 12",                 # an address, an id
    "Members and guests",
    "",
])
def test_what_is_never_reworded(kept):
    assert words.say(kept) == kept
    assert words.say(None) is None and words.say(12) == 12


def test_quoted_words_stay_and_the_line_around_them_changes():
    assert words.say('FAQ added: "Do clients park free?" — in my answers to clients.') \
        == 'FAQ added: "Do clients park free?" — in my answers to members.'


# ── who is a church ──────────────────────────────────────────────────────────────────────────────────

def test_only_a_church_and_only_with_the_switch_on(monkeypatch):
    assert words.is_church(CHURCH) and not words.is_church(SHOP) and not words.is_church(None)
    assert words.say_if_church("3 client forms", CHURCH) == "3 member forms"
    assert words.say_if_church("3 client forms", SHOP) == "3 client forms"
    assert words.say_if_church("3 client forms") == "3 client forms"       # no church turn in flight
    monkeypatch.setenv("CHURCH_WORDS", "off")
    assert words.say_if_church("3 client forms", CHURCH) == "3 client forms"


# ── what an action and a lookup say ──────────────────────────────────────────────────────────────────

def test_action_results_at_a_church():
    results = [{"type": "list_client_forms", "label": "2 client forms", "result": "Client forms: Visitor card, Baptism."},
               {"type": "church_email", "label": "3 emails from clients", "result": "Dear client, your invoice is ready."},
               {"type": "show_view", "label": "Clients", "result": "ok", "rows": [{"client": "Ana Diaz"}]},
               None, "text"]
    words.say_results(CHURCH, results)
    assert results[0] == {"type": "list_client_forms", "label": "2 member forms",
                          "result": "Member forms: Visitor card, Baptism."}
    # Someone else's writing keeps its words; only the label is ours.
    assert results[1]["label"] == "3 emails from members" and results[1]["result"].startswith("Dear client")
    # Data is never touched: only the two sentences.
    assert results[2]["label"] == "Members" and results[2]["rows"] == [{"client": "Ana Diaz"}]
    shop = [{"type": "list_client_forms", "label": "2 client forms", "result": "Client forms: A."}]
    words.say_results(SHOP, shop)
    assert shop[0]["label"] == "2 client forms"


def test_a_lookup_mid_turn_names_its_verb():
    note = [{"label": "1 note about clients", "result": "Call the client back Tuesday."}]
    words.say_results(CHURCH, note, verb="recall_notes")
    assert note[0] == {"label": "1 note about members", "result": "Call the client back Tuesday."}
    row = [{"label": "Clients", "result": "Clients (2): Ana Diaz, Ben Cole"}]
    words.say_results(CHURCH, row, verb="list_contacts")
    assert row[0]["result"] == "Members (2): Ana Diaz, Ben Cole"


def test_the_door_and_the_tool_loop_both_say_it():
    door = inspect.getsource(chief._execute_actions)
    assert door.count("church_words.say_results(biz,") == 2          # each step as it ends, and the whole turn
    assert "church_words.say_results(biz, results)\n    return results" in door
    assert "church_words.say_results(biz, [result], verb=name)" in inspect.getsource(chief_tool_loop.execute_tool_use)
    assert "_church_words.TURN.set(_church_words.on() and _church_words.is_church(biz))" in inspect.getsource(chief.chief_chat)


def test_no_step_line_at_a_church_says_client():
    token = words.TURN.set(True)
    try:
        lines = {verb: chief._step_phrase(verb) for verb in chief.ACTION_HANDLERS}
    finally:
        words.TURN.reset(token)
    assert not {v: l for v, l in lines.items() if WORD.search(l)}
    assert lines["list_client_forms"] == "List member forms"
    # Any other business reads its step lines as before.
    assert chief._step_phrase("list_client_forms") == "List client forms"


def test_a_finished_step_shows_the_church_s_label():
    sent = []
    sink_token = chief._STREAM_SINK.set(sent.append)
    turn_token = words.TURN.set(True)
    try:
        step = chief._turn_step_start("list_client_forms")
        chief._turn_step_end(step, {"result": "ok", "label": "2 client forms"})
    finally:
        words.TURN.reset(turn_token)
        chief._STREAM_SINK.reset(sink_token)
    assert len(sent) == 2 and not any(WORD.search(piece) for piece in sent[:1])
    assert '"label": "List member forms"' in sent[0] and '"label": "2 member forms"' in sent[1]


# ── a card ───────────────────────────────────────────────────────────────────────────────────────────

def test_a_card_s_headings_at_a_church_and_the_shared_list_is_left_alone():
    shared = [{"key": "number", "label": "Invoice", "kind": "text"}, {"key": "client", "label": "Client", "kind": "text"}]
    card = {"type": "show_view", "label": "📋 Open invoices — 2 shown", "title": "Client invoices", "result": "2 open.",
            "speak": "Two clients owe.", "columns": shared, "rows": [{"number": "INV-1", "client": "Ana Diaz"}]}
    words.say_results(CHURCH, [card])
    assert [c["label"] for c in card["columns"]] == ["Invoice", "Member"]
    assert card["columns"][1]["key"] == "client", "the key the screen reads the row by is not a word said"
    assert shared[1]["label"] == "Client", "every business shares this list: a church gets a copy"
    assert card["title"] == "Member invoices" and card["speak"] == "Two members owe."
    assert card["rows"] == [{"number": "INV-1", "client": "Ana Diaz"}]
    untouched = {"type": "show_view", "label": "x", "columns": shared}
    words.say_results(SHOP, [untouched])
    assert untouched["columns"] is shared


def test_the_real_invoice_and_booking_cards_have_no_client_heading_at_a_church():
    specs = [v for v in vars(chief).values() if isinstance(v, dict) and v and all(
        isinstance(x, dict) and isinstance(x.get("columns"), list) for x in v.values())]
    assert specs, "the card specs moved: point this test at them"
    seen = 0
    for spec in specs:
        for view in spec.values():
            card = {"type": "show_view", "label": "x", "columns": view["columns"]}
            before = [dict(c) for c in view["columns"]]
            words.say_results(CHURCH, [card])
            assert not [c for c in card["columns"] if WORD.search(str(c.get("label") or ""))]
            assert view["columns"] == before
            seen += sum(1 for c in before if WORD.search(str(c.get("label") or "")))
    assert seen >= 1, "no card says Client any more: this test can go"


def test_no_second_rule_in_the_prompt():
    assert chief_conversation.conversation_style(CHURCH) == chief_conversation.conversation_style({})
    assert not hasattr(words, "RULE")


# ── a church reply that says client fails ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("reply", [
    "I can check on your clients.",
    "Three new Clients came Sunday, and one customer asked about baptism.",
    "Your client's family is on the list.",
])
def test_a_reply_that_calls_a_church_s_people_clients_fails(reply):
    assert words.slips(reply)


@pytest.mark.parametrize("reply,heard", [
    ("Three new members came Sunday, and two guests.", ""),
    ("Your people are members and guests, not clients.", ""),
    ("At a church I never call them customers.", ""),
    ("I shouldn't have called them clients or said they're new this month.", ""),   # Chief correcting itself
    ('The form is titled "New client intake".', ""),
    ("Your client list is on the People page.", "where is my client list"),
    ("", ""),
])
def test_what_is_not_a_slip(reply, heard):
    assert words.slips(reply, heard) == []


def test_the_turn_counts_a_slip_without_keeping_the_words():
    src = inspect.getsource(chief.chief_chat)
    assert "_cw.slips(response_text, req.message)" in src
    assert '"[chief church words] %s"' in src and '"slips": len(_slips)' in src
