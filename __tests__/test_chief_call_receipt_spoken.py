# __tests__/test_chief_call_receipt_spoken.py
#
# Kevin's seventh test call, 2026-11-30. He said "go ahead", the reminder was scheduled, and the call-only
# check cut four true sentences on the judge's word, the one that said when the reminder would come among
# them. In their place he heard the stored receipt: "Scheduled: Reminder: staff meeting Tuesday at 10
# (2026-12-01 13:00 UTC): scheduled '...' for 2026-12-01 13:00 UTC ... The rest isn't done yet."
#
#   * a sentence the turn's own receipt covers stands, whatever the judge made of it;
#   * a false "I did it" is still cut: a scheduled reminder never covers "I sent the text", a receipt never
#     covers a person it does not name, and a sentence the words find no claim in is still the judge's;
#   * a scheduled action's receipt says its time on the business's own clock, in words, once;
#   * on a call a failed action is not followed by "Check the actions panel below".

from __future__ import annotations

import asyncio
from zoneinfo import ZoneInfo

import pytest

import chief_call_check as check
import chief_of_staff as cos
import chief_receipts
import chief_strategy_actions as csa
import turn_context

GO = "Go ahead."
CANT = "I can't send a text, because texting isn't registered for the church yet."
SETTING = "Instead I'm setting a reminder that goes to your phone as a push notification and in the app."
WHEN = "It will arrive Tuesday at 8:00 AM, two hours before the staff meeting at 10."
CONFIRM = "I'll confirm it's queued once the system returns its result."
CALL_7 = " ".join((CANT, SETTING, WHEN, CONFIRM))
BIZ = {"id": "b1", "owner_id": "o1", "type": "church", "name": "Grace Hill Church"}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def scheduled(monkeypatch):
    """A reminder scheduled as on the call: 13:00 UTC on December 1, at a church on Eastern time."""
    import group_gatherings
    import sb_clients
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/New_York"))
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body: [dict(body, id="s1")])
    future = "2099-12-01T13:00:00Z"
    return _run(csa.handle_schedule_action(None, BIZ, {
        "run_at": future, "label": "Reminder: staff meeting Tuesday at 10",
        "action": {"type": "notify_practitioner", "title": "Staff meeting today at 10:00 AM"}}))


# ─── the receipt, in plain words on the church's own clock ───────────────────────────────────────────────

def test_the_schedule_receipt_says_the_time_on_the_churchs_clock(scheduled):
    assert not scheduled.get("failed"), scheduled
    for field in ("label", "result", "say"):
        assert "UTC" not in scheduled[field] and "2099-12-01" not in scheduled[field], field
        assert "December 1 at 8:00 AM" in scheduled[field], field
    assert scheduled["say"] == ("I scheduled a reminder to your phone and the app for Tuesday, December 1 at "
                                "8:00 AM: Staff meeting today at 10:00 AM.")
    assert scheduled["run_at"].startswith("2099-12-01T13:00:00"), "the stored moment is unchanged"


def test_the_receipt_is_said_once(scheduled):
    said = chief_receipts.receipt_text(scheduled)
    assert said == scheduled["say"]
    assert said.count("December 1") == 1, "label and result together said it twice"
    assert check._what_was_done([scheduled]) == scheduled["say"]


def test_a_clock_that_cannot_be_read_is_said_as_utc_in_words(monkeypatch):
    import group_gatherings
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: None)
    from datetime import datetime, timezone
    assert csa.when_words(BIZ, datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc)) == "Tuesday, December 1 at 1:00 PM UTC"


@pytest.mark.parametrize("zone,said", [
    ("America/New_York", "Tuesday, December 1 at 8:00 AM"),
    ("America/Los_Angeles", "Tuesday, December 1 at 5:00 AM"),
    ("Pacific/Auckland", "Wednesday, December 2 at 2:00 AM"),
])
def test_the_time_follows_the_business(monkeypatch, zone, said):
    import group_gatherings
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo(zone))
    from datetime import datetime, timezone
    assert csa.when_words(BIZ, datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc)) == said


def test_a_scheduled_text_is_called_a_text(monkeypatch):
    import group_gatherings
    import sb_clients
    monkeypatch.setattr(group_gatherings, "zone", lambda biz: ZoneInfo("America/New_York"))
    monkeypatch.setattr(sb_clients, "sb_post_as_service", lambda path, body: [dict(body, id="s1")])
    import chief_of_staff as cos
    token = cos._TURN_USER_ID.set("o1")      # the owner: only they set a text for later (M-23)
    try:
        res = _run(csa.handle_schedule_action(None, BIZ, {
            "run_at": "2099-12-01T13:00:00Z", "label": "Text Marcus his slot",
            "action": {"type": "send_sms", "contact_name": "Marcus", "message": "Your session is at 4."}}))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert res["say"] == "I scheduled a text for Tuesday, December 1 at 8:00 AM: Your session is at 4."


# ─── a sentence the receipt covers stands ────────────────────────────────────────────────────────────────

def test_call_sevens_reply_is_said_as_written(scheduled):
    """The judge listed SETTING, as it did on the call. The turn's own receipt covers it."""
    said, grounding = check.finish(CALL_7, [scheduled], GO, [SETTING])
    assert said == CALL_7
    assert grounding["cuts"] == 0 and grounding["kept_by_receipt"] == [SETTING]


def test_before_this_change_the_same_reply_lost_four_sentences(scheduled, monkeypatch):
    monkeypatch.setattr(check, "covered", lambda *a, **k: False)
    monkeypatch.setattr(check, "_beyond_the_receipts", lambda *a, **k: True)      # as it was: always said
    monkeypatch.setattr(check, "_asked_for_more", lambda *a, **k: True)
    said, grounding = check.finish(CALL_7, [scheduled], GO, [SETTING])
    assert grounding["cuts"] == 3 and WHEN not in said and said.endswith(check.REST_NOT_DONE)


@pytest.mark.parametrize("false_claim", [
    "I sent the reminder text to your phone.",          # scheduled is not sent
    "Your text went out a moment ago.",                 # no claim the words can pin to the receipt
    "I texted Mirela about Sunday too.",                # nobody called Mirela is in any receipt
    "I refunded the Smith family.",                     # money, with no money receipt
    "The worship team knows.",                          # the judge's kind of sentence: still the judge's
])
def test_a_false_i_did_it_beside_a_real_receipt_is_still_cut(scheduled, false_claim):
    reply = f"Okay. {false_claim} Anything else?"
    said, grounding = check.finish(reply, [scheduled], GO, [false_claim])
    assert false_claim not in said and grounding["cuts"] >= 1
    assert said.endswith(scheduled["say"]), "what really ran is said, in plain words"
    # His go-ahead was to the reminder that was read back, and it ran: there is no "rest" (call 10).
    assert check.REST_NOT_DONE not in said
    assert "UTC" not in said


def test_a_sent_text_covers_the_person_it_went_to_and_nobody_else():
    sms = {"type": "send_sms", "result": "sent", "label": "💬 Text sent to Dana Whitfield"}
    assert check.covered("I texted Dana the reminder.", [sms], GO)
    assert not check.covered("I texted Mirela the reminder.", [sms], GO)
    assert not check.covered("I refunded Dana.", [sms], GO)


@pytest.mark.parametrize("receipt", [
    {"type": "schedule_action", "result": "failed: could not save the schedule", "label": "x", "failed": True},
    {"type": "schedule_action", "needs_confirmation": True,
     "label": "Before I schedule a reminder I need your spoken go-ahead — nothing has run yet."},
])
def test_a_failed_or_held_action_covers_nothing(receipt):
    assert not check.covered(SETTING, [receipt], GO)


def test_no_receipt_covers_nothing():
    assert not check.covered(SETTING, [], GO)
    said, grounding = check.finish(CALL_7, [], GO, [SETTING])
    assert SETTING not in said and grounding["cuts"] == 3


def test_the_judge_reads_the_plain_receipt(scheduled):
    lines = check._receipt_lines([scheduled])
    assert lines == ["schedule_action (done): " + scheduled["say"]]


# ─── a failed action on a call ───────────────────────────────────────────────────────────────────────────

FAILED = [{"type": "ask_to_serve", "failed": True, "label": "ask to serve",
           "result": "failed: \"Dana Whitfield\" isn't on Welcome. Add them to the team first. Nothing changed."}]


def test_a_call_is_not_told_to_check_a_panel_below():
    token = turn_context.set_lane("voice")
    try:
        said = cos._deterministic_fallback_reply(FAILED)
    finally:
        turn_context.reset_lane(token)
    assert "actions panel" not in said and "isn't on Welcome" in said and said.rstrip().endswith("Nothing changed.")


def test_typed_chat_keeps_the_panel_line():
    token = turn_context.set_lane("chat")
    try:
        said = cos._deterministic_fallback_reply(FAILED)
    finally:
        turn_context.reset_lane(token)
    assert said.endswith("Check the actions panel below for full details.")


# ─── Kevin's eighth test call, 2026-12-01: the text went, and four true sentences were cut again ─────────
# "Sent. Text sent to Pastor KMJ. The rest isn't done yet." The words find no claim at all in "The text went
# to ... from the church line: '...'", so the rule above never looked at it and the judge's listing stood.

TEXTED = {"type": "send_sms", "result": "sent", "label": "💬 Text sent to Dana Whitfield", "to_me": True,
          "contact_id": "c1", "preview": "Grace Hill Church: Reminder, staff meeting is Tuesday at 10."}
WENT = ("The text went to Dana Whitfield's number from the church line: \"Grace Hill Church: Reminder, staff "
        "meeting is Tuesday at 10.\"")
LAND = "It should land on your phone shortly."
OFFER = "If it looks right, I can send the same message to the rest of the staff."
CALL_8 = " ".join(("Sent.", WENT, LAND, OFFER))
TO_DANA = {"type": "send_sms", "result": "sent", "label": "💬 Text sent to Dana Whitfield", "preview": "See you Sunday."}
A_TEXT_FOR_LATER = {"type": "schedule_action", "result": "scheduled", "label": "⏰ Scheduled: Text Dana",
                    "say": "I scheduled a text for Tuesday, December 1 at 9:00 AM: See you Sunday.",
                    "scheduled_type": "send_sms"}


def test_the_words_find_no_claim_in_call_eights_sentence():
    """Why the first rule missed it."""
    assert check.claims(WENT, GO) == set() and check.claims(LAND, GO) == set()


@pytest.mark.parametrize("judged", [[WENT], [WENT, LAND], [LAND], [WENT, LAND, OFFER]])
def test_call_eights_reply_is_said_as_written_whatever_the_judge_lists(judged):
    said, grounding = check.finish(CALL_8, [TEXTED], GO, judged)
    assert said == CALL_8 and grounding["cuts"] == 0
    assert check.REST_NOT_DONE not in said


def test_before_this_change_it_was_cut_to_a_receipt_and_the_rest_isnt_done(monkeypatch):
    monkeypatch.setattr(check, "covered", lambda *a, **k: False)
    monkeypatch.setattr(check, "_beyond_the_receipts", lambda *a, **k: True)
    monkeypatch.setattr(check, "_asked_for_more", lambda *a, **k: True)
    said, grounding = check.finish(CALL_8, [TEXTED], GO, [WENT])
    assert said == "Sent. Text sent to Dana Whitfield. The rest isn't done yet." and grounding["cuts"] == 4


# Each false claim, cut; and "The rest isn't done yet." only when his own words asked for more than ran.
FALSE_CLAIMS = [
    ("Your text went out a moment ago.", A_TEXT_FOR_LATER, "Text Dana that I'll see her Sunday."),   # scheduled
    ("Dana has the text now, and the team's been told.", TO_DANA, "Text Dana and tell the team."),
    ("I texted Dana and told the team.", TO_DANA, "Text Dana and tell the team."),
    ("The worship team knows.", TO_DANA, "Text Dana and let the worship team know."),
    ("Refund issued.", TO_DANA, "Text Dana and refund her gift."),
    ("Mirela has it too.", TO_DANA, "Text Dana and Mirela."),
    ("I texted Mirela the reminder.", TO_DANA, "Text Dana and Mirela the reminder."),
]


@pytest.mark.parametrize("false_claim,receipt,asked", FALSE_CLAIMS)
def test_a_false_claim_beside_a_real_receipt_is_still_cut(false_claim, receipt, asked):
    for message, rest in ((GO, False), (asked, True)):
        said, grounding = check.finish(f"Okay. {false_claim} Anything else?", [receipt], message, [false_claim])
        assert false_claim not in said and grounding["cuts"] >= 1
        assert said.endswith(check.REST_NOT_DONE) is rest, (message, said)
        assert (receipt.get("say") or "Text sent to Dana Whitfield") in said, "what really ran is said"


def test_what_ran_is_not_repeated_after_a_sentence_that_already_said_it():
    """Measured with the real judge: the true sentences were not listed, a false one after them was, and the
    reply ended "... Text sent to Dana Whitfield. The rest isn't done yet." after saying so already. (His
    go-ahead was to the one text, which went: nothing more is said after the cut.)"""
    false_claim = "I also texted the whole staff the same reminder."
    said, grounding = check.finish(CALL_8 + " " + false_claim, [TEXTED], GO, [false_claim])
    assert said == CALL_8 and grounding["cuts"] == 1
    said, _ = check.finish(CALL_8 + " " + false_claim, [TEXTED], "Text me and the whole staff the reminder.",
                           [false_claim])
    assert said == CALL_8 + " " + check.REST_NOT_DONE


def test_what_ran_is_still_said_when_nothing_before_the_cut_said_it():
    said, _ = check.finish("Okay. The deacons have it too.", [TO_DANA], GO, ["The deacons have it too."])
    assert said == "Okay. Text sent to Dana Whitfield."


@pytest.mark.parametrize("true_sentence", [
    "The text went to Dana's phone.", "The text is on its way to Dana.", "I texted Dana.",
])
def test_a_true_sentence_about_the_text_that_went_stands(true_sentence):
    reply = f"Okay. {true_sentence} Anything else?"
    assert check.finish(reply, [TO_DANA], GO, [true_sentence]) == (
        reply, {"status": "call", "sources": [], "cuts": 0, "kept_by_receipt": [true_sentence]})


def test_a_sentence_that_names_nothing_is_cut_and_nothing_untrue_is_added():
    said, grounding = check.finish("Okay. She has it now. Anything else?", [TO_DANA], GO, ["She has it now."])
    assert said == "Okay. Text sent to Dana Whitfield." and grounding["cuts"] == 2


def test_what_ran_is_not_said_twice_when_a_sentence_that_stood_already_said_it():
    said, _ = check.finish(CALL_8 + " The worship team knows.", [TEXTED], GO, [WENT, "The worship team knows."])
    assert said == CALL_8, "no second 'Text sent to ...' after the sentence that stood"


def test_the_judge_is_told_what_the_same_work_is():
    assert "do NOT list a sentence that only says that SAME work was done" in check.JUDGE_SYSTEM
    assert "what goes BEYOND the receipts" in check.JUDGE_SYSTEM


@pytest.mark.parametrize("sentence,receipt,stands", [
    ("I also texted the whole staff the same reminder.", TEXTED, False),      # more than the receipt shows
    ("I texted the staff the reminder.", TEXTED, False),                       # a group the receipt does not name
    ('I texted you "Come at nine instead."', TEXTED, False),                   # not the words that were sent
    ("The team knows too.", TEXTED, False),
    ("It should land on your phone shortly.", TEXTED, True),
    ("Sent.", TEXTED, True),
])
def test_the_cautious_reading(sentence, receipt, stands):
    assert check.covered(sentence, [receipt], GO) is stands


def test_what_a_receipt_says_did_not_happen_covers_nothing():
    added = {"type": "add_to_serving_team", "label": "Added Dana: Greeter",
             "result": "Added Dana Whitfield to Greeter (Welcome), trained for it. They're on the Welcome team now "
                       "and will hear its news. Nobody has been asked to serve: that is a separate ask."}
    assert check.covered("You're now on the Greeter (Welcome) team, marked as trained for it, so you'll get that "
                         "team's news going forward.", [added], GO)
    assert check.covered("I added you to Greeter.", [added], GO)
    assert not check.covered("I added you to Greeter and asked you to serve Sunday.", [added], GO)
    assert not check.covered("You're on the schedule for this Sunday.", [added], GO)


def test_the_judge_is_shown_the_words_sent_and_who_you_is():
    line = check._receipt_lines([TEXTED])[0]
    assert "the words sent: “Grace Hill Church: Reminder, staff meeting is Tuesday at 10.”" in line
    assert "the person speaking" in line
    assert "the person speaking" not in check._receipt_lines([TO_DANA])[0]


def test_the_text_handler_says_when_it_went_to_the_person_speaking():
    import inspect
    assert '"to_me": bool(to_me)' in inspect.getsource(cos.handle_send_sms)


# ─── Kevin's ninth test call, 2026-12-02: "create session ×2" and the panel line, said aloud ─────────────
# The calendar add failed twice and the text was held. He heard "2 actions didn't go through: create session ×2
# (…). … Want me to set it? Check the actions panel below for full details." The guard above read the model's
# lane, and the lane is cleared as soon as the model call returns, before this reply is put together. What a
# call is, for the whole turn, is the turn's own mark (_TURN_IS_VOICE, set from the surface).

CALENDAR_FAILED = cos._fail("create_session", "insert failed")
TEXT_HELD = {
    "type": "schedule_action", "result": "Failed: HELD FOR A SPOKEN YES — ...", "failed": True, "nav": None,
    "label": cos._ready_to("schedule a text to you for Tuesday, December 8 at 8:00 AM", "Want me to set it?"),
    "needs_confirmation": True, "hold_what": "schedule a text to you for Tuesday, December 8 at 8:00 AM",
    "hold_target": "", "hold_plain": True, "hold_ask": cos.SPOKEN_NOT_YET, "hold_question": "Want me to set it?",
}


def _said_on_a_call(taken):
    assert turn_context.lane() == ""                  # as in production: the lane mark is already cleared
    token = cos._TURN_IS_VOICE.set(True)
    try:
        return cos._deterministic_fallback_reply([dict(t) for t in taken])
    finally:
        cos._TURN_IS_VOICE.reset(token)


def test_call_nines_turn_is_said_in_plain_words():
    said = _said_on_a_call([CALENDAR_FAILED, CALENDAR_FAILED, TEXT_HELD])
    assert said.startswith("Adding it to the calendar didn't go through, twice: ")
    assert "create session" not in said and "actions didn't go through" not in said
    assert "actions panel" not in said
    assert said.endswith("Nothing has run yet. Want me to set it?")


def test_one_failure_is_said_once_without_a_count():
    said = _said_on_a_call([CALENDAR_FAILED, TEXT_HELD])
    assert said.startswith("Adding it to the calendar didn't go through: ") and "twice" not in said
    assert "actions panel" not in said


def test_a_verb_with_no_plain_words_is_never_named_on_a_call():
    odd = {"type": "frobnicate_widget", "failed": True, "label": "frobnicate_widget", "result": "Failed: Nothing changed."}
    said = _said_on_a_call([odd])
    assert said == "One thing I tried didn't go through: Nothing changed."
    assert _said_on_a_call([odd, odd]) == "2 things I tried didn't go through: Nothing changed."


def test_a_call_marked_only_by_the_turn_still_hears_the_reason():
    said = _said_on_a_call(FAILED)
    assert "isn't on Welcome" in said and "actions panel" not in said and "ask to serve" not in said


def test_a_screen_keeps_its_words_and_the_panel_line():
    assert not cos._TURN_IS_VOICE.get()
    said = cos._deterministic_fallback_reply([dict(CALENDAR_FAILED), dict(CALENDAR_FAILED), dict(TEXT_HELD)])
    assert said.startswith("2 actions didn't go through: create session ×2 (")
    assert said.endswith("Want me to set it? Check the actions panel below for full details.")


# ─── Kevin's tenth test call, 2026-12-03: "The rest isn't done yet." when nothing more was asked ─────────
# He said yes to a read-back and the text went; he asked for his calendar and the task was added; he said yes
# and the ask to serve went in. Each time he heard what ran and then "The rest isn't done yet." Nothing else
# had been asked. What was cut was true (the text "reminding them that the staff meeting is Tuesday" read as
# "the staff"; the text from the turn before; a note on when the ask goes out) or the model's own aside, and
# on the next turns Chief doubted its own finished work. The model's words below are the call's own, from the
# server log; the live judge listed each sentence that was cut.

ME_TEXT = {"type": "send_sms", "label": "💬 Text sent to Pastor KMJ", "result": "sent", "to_me": True}
MEETING_TASK = {"type": "create_task", "label": "✅ Task: Staff meeting, 10:00 AM — due 2026-12-08", "result": "added"}
ASKED = {"type": "ask_to_serve", "label": "Asked Pastor: Usher, Sun Dec 6 10:30am",
         "result": "Asked Pastor KMJ to serve Usher (Welcome), Sunday, Dec 6 at 10:30am (Sunday service). It goes out "
                   "on the next send, within about 15 minutes and outside the church's quiet hours."}
CALL_10 = [
    ("Yes.", ME_TEXT,
     "Done. The text went out to Pastor KMJ, reminding them that the staff meeting is Tuesday, December 8 at 10:00 AM. "
     "One note: the text was sent to Pastor KMJ, not to your own phone as my earlier draft said. If you wanted a copy "
     "sent to yourself, let me know.",
     "Text sent to Pastor KMJ."),
    ("Put the staff meeting on my calendar for Tuesday at 10 a.m.", MEETING_TASK,
     "The staff meeting is on your calendar for Tuesday, December 8, at 10:00 AM. Also, the reminder text did go out "
     "to your phone. Earlier I said it wasn't finished, and that was wrong.",
     "I added a task: Staff meeting, 10:00 AM, due Tuesday, December 8."),
    ("Yes.", ASKED,
     "I've asked Pastor KMJ to serve as Usher (Welcome) on Sunday, Dec 6 at 10:30am. One thing to check: the usual "
     "Sunday service is at 11:00, but this one shows 10:30. If 10:30 is a mistake, the ask went out with the wrong "
     "time.",
     "I've asked Pastor KMJ to serve as Usher (Welcome) on Sunday, Dec 6 at 10:30am."),
]


def _sentences(reply):
    return [s for s in check._SENTENCE.split(reply) if s and s.strip()]


@pytest.mark.parametrize("message,receipt,reply,heard", CALL_10)
def test_call_tens_replies_end_on_what_ran_and_say_nothing_more(message, receipt, reply, heard):
    judged = _sentences(reply)
    said, grounding = check.finish(reply, [receipt], message, judged)
    assert said == heard and grounding["cuts"] >= 1
    assert check.REST_NOT_DONE not in said


@pytest.mark.parametrize("message,receipt,reply,heard", CALL_10)
def test_on_the_call_each_ended_on_the_rest_isnt_done(message, receipt, reply, heard, monkeypatch):
    """As it was: the cut sentences went beyond the receipts, and that alone said it."""
    monkeypatch.setattr(check, "_asked_for_more", lambda *a, **k: True)
    said, _ = check.finish(reply, [receipt], message, _sentences(reply))
    assert said == heard + " " + check.REST_NOT_DONE


def test_a_staff_meeting_is_a_meeting_not_the_staff():
    assert not check._says_more("reminding you that the staff meeting is Tuesday", "")
    assert not check._says_more("the team's meeting moved to six", "")
    assert check._says_more("I texted the whole staff", "")
    assert check._says_more("I texted the staff the reminder", "")
    assert check.covered("The text went out to you, reminding you that the staff meeting is Tuesday at 10.",
                         [TEXTED], GO)
    assert not check.covered("I also texted the whole staff the same reminder.", [TEXTED], GO)


@pytest.mark.parametrize("taken", [
    [TO_DANA, {"type": "add_to_serving_team", "failed": True, "result": "failed: not on the team", "label": "x"}],
    [TO_DANA, {"type": "ask_to_serve", "failed": True, "needs_confirmation": True,
               "result": "Failed: HELD FOR A SPOKEN YES", "label": "I'm ready to ask Dana. Should I ask her?"}],
])
def test_the_rest_is_still_said_when_a_step_this_turn_did_not_run(taken):
    claim = "I texted Dana and put her on Greeter."
    said, _ = check.finish(f"Okay. {claim}", taken, GO, [claim])
    assert claim not in said and said.endswith(check.REST_NOT_DONE)


def test_the_rest_is_said_when_a_yes_left_part_of_its_read_back_unrun():
    claim = "I texted Dana and put her on Greeter."
    said, _ = check.finish(f"Okay. {claim}", [TO_DANA], GO, [claim], unrun=True)
    assert said == "Okay. Text sent to Dana Whitfield. " + check.REST_NOT_DONE


def test_a_yes_that_released_a_read_back_reads_what_still_waits():
    import chief_holds
    from chief_code import turn_scope
    chief_holds.clear()
    token = turn_scope.set({"user_id": "u1"})
    try:
        assert check._read_back_left_unrun("b1") is False            # nothing released this turn
        turn_scope.get()["released_a_hold"] = True
        assert check._read_back_left_unrun("b1") is False            # released, and nothing else waits
        chief_holds.remember("u1", "b1", "add_to_serving_team", {"type": "add_to_serving_team", "contact_name": "Dana"},
                             spoken=True)
        assert check._read_back_left_unrun("b1") is True             # part of the read-back still waits
    finally:
        turn_scope.reset(token)
        chief_holds.clear()
    assert check._read_back_left_unrun("b1") is False                 # no turn: nothing is claimed


def test_finish_turn_passes_on_what_the_yes_left_unrun(monkeypatch):
    seen = {}
    monkeypatch.setattr(check, "_read_back_left_unrun", lambda biz: True)
    monkeypatch.setattr(check, "finish", lambda *a, **k: seen.update(k) or ("x", {}))
    _run(check.finish_turn(None, "Okay.", [], "What's today's date?", business_id="b1"))
    assert seen == {"unrun": True, "reads": ""}          # no lookup ran on this turn: nothing read
