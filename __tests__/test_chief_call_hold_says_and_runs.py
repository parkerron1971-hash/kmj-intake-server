# __tests__/test_chief_call_hold_says_and_runs.py
#
# Kevin's seventh test call, 2026-11-30. "Text me a reminder that the staff meeting is Tuesday at 10."
#   * He heard "Before I schedule action I need your spoken go-ahead — nothing has run yet." It did not say
#     what, for whom, or when.
#   * He said "Go ahead." The model wrote the action again with another hour (held: 14:00 UTC; ran: 13:00).
#     What ran had never been read back to him.
#
#   * the hold says what it is about to do, in a person's words, on the church's own clock;
#   * a go-ahead runs the held action AS IT WAS HELD, whatever this turn's copy says;
#   * when the two differed, what he hears is the receipt of what ran, not the model's words about its copy;
#   * a go-ahead never runs an action of the held kind that was not the one read back;
#   * the go-ahead turn tells the model exactly what waits.

from __future__ import annotations

import asyncio
from zoneinfo import ZoneInfo

import pytest

import chief_hold_words as words
import chief_holds
import chief_of_staff as cos
import chief_truth
from chief_code import turn_scope

BIZ = {"id": "biz-1", "name": "Grace Hill Church", "type": "church", "owner_id": "user-1", "settings": {}}
HELD = {"type": "schedule_action", "run_at": "2099-12-01T14:00:00Z", "label": "Remind: staff meeting at 10",
        "action": {"type": "notify_practitioner", "title": "Staff meeting at 10 this morning"}}
AGAIN = {"type": "schedule_action", "run_at": "2099-12-01T13:00:00Z", "label": "Reminder: staff meeting Tuesday at 10",
         "action": {"type": "notify_practitioner", "title": "Staff meeting today at 10:00 AM"}}
ASK = "Text me a reminder that the staff meeting is Tuesday at 10."


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    import group_gatherings
    import inbound_hold
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/New_York"))
    monkeypatch.setattr(inbound_hold, "flagged_recipient", lambda biz, action: None)
    chief_holds.clear()
    cos._UNTRUSTED_TAINT.set(0)
    yield
    chief_holds.clear()


def _gate(action, *, message, voice=True, user="user-1"):
    """One action through the gate on one turn. Returns (verdict, result, the action as the gate left it)."""
    tokens = [
        (cos._TURN_IS_VOICE, cos._TURN_IS_VOICE.set(voice)),
        (cos._TURN_CONFIRMED, cos._TURN_CONFIRMED.set(voice and cos._is_voice_confirmation(message))),
        (cos._TURN_GO_AHEAD, cos._TURN_GO_AHEAD.set(cos._is_voice_confirmation(message))),
        (turn_scope, turn_scope.set({"user_id": user, "words": message})),
    ]
    mine = dict(action)
    try:
        verdict, res = asyncio.run(cos._gate_class_c(None, BIZ, mine["type"], mine, 0))
        return verdict, res, mine
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


# ─── the hold says what it is about to do ────────────────────────────────────────────────────────────────

def test_the_hold_says_what_when_and_for_whom():
    verdict, held, _ = _gate(HELD, message=ASK)
    assert verdict == "handled" and held["needs_confirmation"]
    # It ends on a yes-or-no question (Kevin, 2026-12-01), which a plain yes answers (chief_spoken_yes).
    assert held["label"] == ("I'm ready to schedule a reminder to your phone and the app for Tuesday, December 1 at "
                             "9:00 AM (“Staff meeting at 10 this morning”). Nothing has run yet. Want me to set it?")
    assert "schedule action" not in held["label"] and "UTC" not in held["label"]
    assert cos._deterministic_fallback_reply([held]) == held["label"], "that is the line he hears"


@pytest.mark.parametrize("action,said", [
    ({"type": "send_sms", "to": "me", "message": "Staff meeting is Tuesday at 10."},
     "text you “Staff meeting is Tuesday at 10.”"),
    ({"type": "send_sms", "contact_name": "Dana Whitfield", "message": "See you Sunday."},
     "text Dana Whitfield “See you Sunday.”"),
    ({"type": "send_sms", "to": "+15555550142", "message": "Hi"}, "text the number ending 0142 “Hi”"),
    ({"type": "schedule_action", "run_at": "2099-12-01T14:00:00Z", "recurrence": "weekly", "label": "x",
      "action": {"type": "send_sms", "to": "me", "message": "Staff meeting at 10."}},
     "schedule a text to you for Tuesday, December 1 at 9:00 AM, repeating weekly (“Staff meeting at 10.”)"),
    ({"type": "schedule_action", "run_at": "2099-12-01T14:00:00Z", "label": "Monday pulse",
      "action": {"type": "send_report"}}, "schedule “Monday pulse” for Tuesday, December 1 at 9:00 AM"),
])
def test_plain_words_for_the_verbs_that_have_them(action, said):
    assert words.says(BIZ, action) == said


@pytest.mark.parametrize("action", [
    {"type": "void_invoice", "invoice_id": "i-12"},
    {"type": "schedule_action", "label": "no time", "action": {"type": "notify_practitioner", "title": "x"}},
    {"type": "schedule_action", "run_at": "not a time", "action": {"type": "notify_practitioner", "title": "x"}},
    {},
])
def test_a_verb_with_no_plain_words_reads_as_it_did(action):
    assert words.says(BIZ, action) == ""


def test_an_invoice_hold_still_names_its_invoice():
    verdict, held, _ = _gate({"type": "void_invoice", "invoice_id": "i-12", "invoice_number": "INV-2026-012"},
                             message="void that invoice")
    assert verdict == "handled" and held["label"].startswith("I'm ready to void invoice (")
    assert "INV-2026-012" in held["label"] and held["label"].endswith("). Nothing has run yet. Should I go ahead?")


def test_a_long_message_is_cut_with_its_end_marked():
    said = words.says(BIZ, {"type": "send_sms", "to": "me", "message": "word " * 80})
    assert said.endswith("…”") and len(said) < 170


# ─── a go-ahead runs what was read back ──────────────────────────────────────────────────────────────────

def test_call_seven_the_held_reminder_runs_not_the_rewritten_one():
    _gate(HELD, message=ASK)
    verdict, _, ran = _gate(AGAIN, message="Go ahead.")
    assert verdict == "execute"
    assert ran["run_at"] == HELD["run_at"] and ran["action"] == HELD["action"] and ran["label"] == HELD["label"]
    assert ran["_written_differently"] == ["action", "label", "run_at"]


def test_an_identical_second_copy_runs_and_is_not_marked():
    _gate(HELD, message=ASK)
    verdict, _, ran = _gate(HELD, message="Go ahead.")
    assert verdict == "execute" and "_written_differently" not in ran and ran == HELD


def test_one_go_ahead_releases_one_hold_once():
    _gate(HELD, message=ASK)
    assert _gate(AGAIN, message="Go ahead.")[0] == "execute"
    assert chief_holds.waiting("user-1", "biz-1") == []
    # Nothing waits now, so a second copy on the same confirmed turn is the turn's own (as before).
    verdict, _, ran = _gate(AGAIN, message="Go ahead.")
    assert verdict == "execute" and ran["run_at"] == AGAIN["run_at"]


def test_two_held_reminders_run_in_the_order_they_were_read_back():
    second = {**HELD, "run_at": "2099-12-02T14:00:00Z", "label": "Remind: elders at 6"}
    _gate(HELD, message="remind me of both")
    _gate(second, message="remind me of both")
    first_ran = _gate(AGAIN, message="Go ahead.")[2]
    then_ran = _gate(AGAIN, message="Go ahead.")[2]
    assert (first_ran["run_at"], then_ran["run_at"]) == (HELD["run_at"], second["run_at"])


def test_a_text_held_by_name_runs_with_the_words_that_were_read_back():
    held = {"type": "send_sms", "contact_name": "Dana Whitfield", "message": "See you Sunday at 9."}
    _gate(held, message="text Dana")
    verdict, _, ran = _gate({**held, "message": "See you Sunday at 10!"}, message="send it")
    assert verdict == "execute" and ran["message"] == "See you Sunday at 9."


def test_a_go_ahead_does_not_run_a_text_to_someone_else():
    """A text to one record was read back. On the go-ahead the model writes a text to another record: that
    one was never read back, so it is read back now and nothing is sent."""
    held = {"type": "send_sms", "contact_id": "c-dana", "message": "See you Sunday."}
    _gate(held, message="text Dana")
    verdict, res, ran = _gate({"type": "send_sms", "contact_id": "c-mirela", "message": "See you Sunday."},
                              message="Go ahead.")
    assert verdict == "handled" and res["needs_confirmation"] and ran["contact_id"] == "c-mirela"


def test_a_go_ahead_does_not_run_another_kind_of_action():
    """Measured on the call's own prompt, 4 of 4: a reminder was held, he said "go ahead", and the model
    wrote a text to him instead. A text was never read back, so it is read back now."""
    _gate(HELD, message=ASK)
    verdict, res, _ = _gate({"type": "send_sms", "to": "me", "message": "Staff meeting is Tuesday at 10."},
                            message="Go ahead.")
    assert verdict == "handled" and res["needs_confirmation"]
    assert res["label"].startswith("I'm ready to text you “Staff meeting is Tuesday at 10.” Nothing has run yet.")
    # ... and his next go-ahead is a yes to that text.
    verdict, _, ran = _gate({"type": "send_sms", "to": "me", "message": "Staff meeting, Tuesday at 10!"},
                            message="Go ahead.")
    assert verdict == "execute" and ran["message"] == "Staff meeting is Tuesday at 10."


def test_another_persons_go_ahead_releases_nothing_of_mine():
    _gate(HELD, message=ASK, user="user-1")
    verdict, _, ran = _gate(AGAIN, message="Go ahead.", user="user-2")
    assert ran["run_at"] == AGAIN["run_at"], "user-2 has nothing waiting; this is their own turn's action"
    assert chief_holds.waiting("user-1", "biz-1"), "and mine still waits"


def test_a_hold_that_has_expired_is_not_run():
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=0)
    assert chief_holds.held_to_run("user-1", "biz-1", "schedule_action", AGAIN, now=chief_holds.TTL_S + 1) is None


def test_a_bare_yes_releases_nothing():
    _gate(HELD, message=ASK)
    verdict, res, _ = _gate(AGAIN, message="Yes.")
    assert verdict == "handled" and res["needs_confirmation"]


def test_the_older_release_rule_is_unchanged():
    inv = {"type": "void_invoice", "invoice_id": "i-12"}
    chief_holds.remember("user-1", "biz-1", "void_invoice", inv)
    assert chief_holds.held_to_run("user-1", "biz-1", "void_invoice", {"type": "void_invoice", "invoice_id": "i-13"}) is None
    assert chief_holds.release("user-1", "biz-1", "void_invoice", inv)


# ─── what he hears when the two differed ─────────────────────────────────────────────────────────────────

def _finalize(reply, taken):
    return asyncio.run(chief_truth._finalize_reply(
        None, reply, ctx={}, view_detail=None, taken=taken, message="Go ahead.", business_id="biz-1",
        reviewer=None, call_check=True))


RAN = {"type": "schedule_action", "label": "⏰ Scheduled: Remind: staff meeting at 10 (Tuesday, December 1 at 9:00 AM)",
       "result": "scheduled 'Remind: staff meeting at 10' for Tuesday, December 1 at 9:00 AM",
       "say": "I scheduled a reminder to your phone and the app for Tuesday, December 1 at 9:00 AM: Staff meeting at 10 this morning."}


def test_when_the_copies_differed_he_hears_what_ran():
    said, grounding = _finalize("Done. It will arrive Tuesday at 8:00 AM, two hours before the meeting.",
                                [dict(RAN, ran_as_read_back=True)])
    assert said == RAN["say"] and "8:00 AM" not in said
    assert grounding["status"] == "receipts"


def test_the_dispatcher_marks_a_result_that_ran_as_read_back(monkeypatch):
    import inspect
    src = inspect.getsource(cos._execute_actions)
    assert 'resolved.get("_written_differently")' in src and 'res["ran_as_read_back"] = True' in src


# ─── the go-ahead turn is told what waits ────────────────────────────────────────────────────────────────

def test_the_go_ahead_turn_is_shown_the_held_action_word_for_word():
    assert words.waiting_block("user-1", "biz-1") == ""
    _gate(HELD, message=ASK)
    block = words.waiting_block("user-1", "biz-1")
    assert "HELD AND WAITING FOR THIS GO-AHEAD" in block
    assert '"run_at": "2099-12-01T14:00:00Z"' in block and '"title": "Staff meeting at 10 this morning"' in block
    assert "Emit that same action again, unchanged" in block
    assert words.waiting_block("user-2", "biz-1") == "", "only the person it was read back to"


def test_the_turn_adds_that_block_only_on_a_go_ahead():
    import inspect
    src = inspect.getsource(cos)
    at = src.index("chief_hold_words.waiting_block(")
    assert "if _said_yes:" in src[at - 500:at]
    assert "_is_voice_confirmation(req.message" in src[at - 1400:at]


# ─── A go-ahead means the LAST read-back, never an older hold he walked away from ────────────────────────

SERVE = {"type": "ask_to_serve", "place": "Greeters", "person": "me"}


def test_an_older_hold_he_walked_away_from_is_not_what_go_ahead_means():
    """A reminder is read back; he says nothing to it and asks for something else, which is read back in its
    turn. His "go ahead" is a yes to the second. The first is not shown to the model as waiting and does
    not stand in for anything the model writes."""
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1000.0)
    chief_holds.remember("user-1", "biz-1", "ask_to_serve", SERVE, now=1060.0)
    assert [h["type"] for h in chief_holds.waiting("user-1", "biz-1", now=1075.0, last_read_back=True)] == ["ask_to_serve"]
    assert [h["type"] for h in chief_holds.waiting("user-1", "biz-1", now=1075.0)] == ["schedule_action", "ask_to_serve"]
    assert chief_holds.held_to_run("user-1", "biz-1", "schedule_action", AGAIN, now=1075.0) is None, \
        "a rewritten reminder does not release the old one"
    assert chief_holds.held_to_run("user-1", "biz-1", "ask_to_serve", {**SERVE, "day": "2099-12-06"}, now=1075.0) == SERVE


def test_once_the_last_read_back_has_run_the_older_one_does_not_come_back():
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1000.0)
    chief_holds.remember("user-1", "biz-1", "ask_to_serve", SERVE, now=1060.0)
    assert chief_holds.held_to_run("user-1", "biz-1", "ask_to_serve", SERVE, now=1075.0) == SERVE
    assert chief_holds.waiting("user-1", "biz-1", now=1090.0, last_read_back=True) == [], "nothing was just read back"
    assert chief_holds.held_to_run("user-1", "biz-1", "schedule_action", AGAIN, now=1090.0) is None


def test_actions_held_together_in_one_reply_are_one_read_back():
    second = {**HELD, "run_at": "2099-12-02T14:00:00Z", "label": "Remind: elders at 6"}
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1000.0)
    chief_holds.remember("user-1", "biz-1", "ask_to_serve", SERVE, now=1002.0)
    chief_holds.remember("user-1", "biz-1", "schedule_action", second, now=1004.0)
    assert len(chief_holds.waiting("user-1", "biz-1", now=1020.0, last_read_back=True)) == 3


def test_a_read_back_goes_stale_for_a_bare_go_ahead_but_still_matches_its_own_copy():
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1000.0)
    late = 1000.0 + chief_holds.FRESH_S + 1
    assert chief_holds.waiting("user-1", "biz-1", now=late, last_read_back=True) == []
    assert chief_holds.held_to_run("user-1", "biz-1", "schedule_action", HELD, now=late) == HELD, \
        "the very same action, written again within the hold's fifteen minutes, is still released"


def test_an_action_read_back_a_second_time_joins_the_new_read_back():
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1000.0)
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=1100.0)        # held again, read back again
    assert len(chief_holds.waiting("user-1", "biz-1", now=1110.0, last_read_back=True)) == 1
    assert chief_holds.held_to_run("user-1", "biz-1", "schedule_action", AGAIN, now=1110.0) == HELD


def test_a_go_ahead_with_only_an_old_hold_waiting_runs_the_turns_own_action():
    """He was asked "want me to text Dana?" (nothing held), and says "send it". An unrelated hold from ten
    minutes ago does not make this text be read back a second time, and is not run in its place."""
    import time as _time
    chief_holds.remember("user-1", "biz-1", "schedule_action", HELD, now=_time.time() - 600)
    text = {"type": "send_sms", "contact_name": "Dana Whitfield", "message": "See you Sunday."}
    verdict, _, ran = _gate(text, message="Send it.")
    assert verdict == "execute" and ran["message"] == "See you Sunday."
    assert words.waiting_block("user-1", "biz-1") == "", "and the model is not told the old one waits"


# ─── Kevin's eighth test call: added to the team, and "this Sunday" left for him to ask again ────────────
# Only the add was read back. On "go ahead" the reply now goes on to the ask he already made; that ask was
# never read back, so it is read back, not run, on the same turn that ran the add.

ADD = {"type": "add_to_serving_team", "place": "Usher", "person": "me"}
SUNDAY = {"type": "ask_to_serve", "day": "2099-12-06", "time": "10:30am", "place": "Usher", "person": "me"}


def _turn(actions, *, message, voice=True, user="user-1"):
    """Several actions through the gate on ONE turn, in order: [(verdict, result, the action as left)]."""
    tokens = [
        (cos._TURN_IS_VOICE, cos._TURN_IS_VOICE.set(voice)),
        (cos._TURN_CONFIRMED, cos._TURN_CONFIRMED.set(voice and cos._is_voice_confirmation(message))),
        (cos._TURN_GO_AHEAD, cos._TURN_GO_AHEAD.set(cos._is_voice_confirmation(message))),
        (turn_scope, turn_scope.set({"user_id": user, "words": message})),
    ]
    out = []
    try:
        for action in actions:
            mine = dict(action)
            verdict, res = asyncio.run(cos._gate_class_c(None, BIZ, mine["type"], mine, 0))
            out.append((verdict, res, mine))
        return out
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def test_the_go_ahead_runs_the_add_and_reads_back_the_ask_he_already_made():
    _gate(ADD, message="Can you put me on the usher team for this Sunday?")
    (ran, _, _), (held, res, _) = _turn([ADD, SUNDAY], message="Go ahead.")
    assert ran == "execute", "the add was read back and he said yes to it"
    assert held == "handled" and res["needs_confirmation"], "the ask was never read back: it is now"
    assert res["label"].startswith("I'm ready to ask you to serve on Usher, Sunday, December 6 at 10:30am.")
    # ... and his next go-ahead is the yes to that ask.
    assert _turn([SUNDAY], message="Go ahead.")[0][0] == "execute"


def test_both_read_back_together_run_on_one_yes():
    _turn([ADD, SUNDAY], message="Can you put me on the usher team for this Sunday?")
    assert [v for v, _, _ in _turn([ADD, SUNDAY], message="Go ahead.")] == ["execute", "execute"]


def test_a_go_ahead_that_released_nothing_runs_its_own_action_as_before():
    """He was asked "want me to ask you for Sunday?" (nothing held) and says "go ahead"."""
    assert _turn([SUNDAY], message="Go ahead.")[0][0] == "execute"


def test_the_go_ahead_turn_is_told_to_go_on_to_what_was_first_asked():
    _gate(ADD, message="Can you put me on the usher team for this Sunday?")
    block = words.waiting_block("user-1", "biz-1")
    assert words.NEXT_STEP in block
    assert "never ask them to say again what they already said" in block
    assert "It will be read back to them for its own yes" in block
