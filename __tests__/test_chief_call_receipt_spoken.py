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
    res = _run(csa.handle_schedule_action(None, BIZ, {
        "run_at": "2099-12-01T13:00:00Z", "label": "Text Marcus his slot",
        "action": {"type": "send_sms", "contact_name": "Marcus", "message": "Your session is at 4."}}))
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
    said, grounding = check.finish(CALL_7, [scheduled], GO, [SETTING])
    assert grounding["cuts"] == 3 and WHEN not in said and said.endswith(check.REST_NOT_DONE)


@pytest.mark.parametrize("false_claim", [
    "I sent the reminder text to your phone.",          # scheduled is not sent
    "Your text went out a moment ago.",                 # no claim the words can pin to the receipt
    "I texted Minnie about Sunday too.",                # nobody called Minnie is in any receipt
    "I refunded the Smith family.",                     # money, with no money receipt
    "The worship team knows.",                          # the judge's kind of sentence: still the judge's
])
def test_a_false_i_did_it_beside_a_real_receipt_is_still_cut(scheduled, false_claim):
    reply = f"Okay. {false_claim} Anything else?"
    said, grounding = check.finish(reply, [scheduled], GO, [false_claim])
    assert false_claim not in said and grounding["cuts"] >= 1
    assert scheduled["say"] in said and said.endswith(check.REST_NOT_DONE), "what really ran is said, in plain words"
    assert "UTC" not in said


def test_a_sent_text_covers_the_person_it_went_to_and_nobody_else():
    sms = {"type": "send_sms", "result": "sent", "label": "💬 Text sent to Dana Whitfield"}
    assert check.covered("I texted Dana the reminder.", [sms], GO)
    assert not check.covered("I texted Minnie the reminder.", [sms], GO)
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
    said, grounding = check.finish(CALL_8, [TEXTED], GO, [WENT])
    assert said == "Sent. Text sent to Dana Whitfield. The rest isn't done yet." and grounding["cuts"] == 4


@pytest.mark.parametrize("false_claim,receipt,rest", [
    ("Your text went out a moment ago.", A_TEXT_FOR_LATER, True),                 # scheduled is not sent
    ("Dana has the text now, and the team's been told.", TO_DANA, True),          # its second part is new
    ("I texted Dana and told the team.", TO_DANA, True),
    ("The worship team knows.", TO_DANA, True),
    ("Refund issued.", TO_DANA, True),
    ("Minnie has it too.", TO_DANA, True),
    ("I texted Minnie the reminder.", TO_DANA, True),
])
def test_a_false_claim_beside_a_real_receipt_is_still_cut(false_claim, receipt, rest):
    said, grounding = check.finish(f"Okay. {false_claim} Anything else?", [receipt], GO, [false_claim])
    assert false_claim not in said and grounding["cuts"] >= 1
    assert said.endswith(check.REST_NOT_DONE) is rest, said
    assert (receipt.get("say") or "Text sent to Dana Whitfield") in said, "what really ran is said"


def test_what_ran_is_not_repeated_after_a_sentence_that_already_said_it():
    """Measured with the real judge: the true sentences were not listed, a false one after them was, and the
    reply ended "... Text sent to Dana Whitfield. The rest isn't done yet." after saying so already."""
    false_claim = "I also texted the whole staff the same reminder."
    said, grounding = check.finish(CALL_8 + " " + false_claim, [TEXTED], GO, [false_claim])
    assert said == CALL_8 + " " + check.REST_NOT_DONE and grounding["cuts"] == 1


def test_what_ran_is_still_said_when_nothing_before_the_cut_said_it():
    said, _ = check.finish("Okay. The deacons have it too.", [TO_DANA], GO, ["The deacons have it too."])
    assert said == "Okay. Text sent to Dana Whitfield. " + check.REST_NOT_DONE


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
    assert said == CALL_8 + " " + check.REST_NOT_DONE, "no second 'Text sent to ...' after the sentence that stood"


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
