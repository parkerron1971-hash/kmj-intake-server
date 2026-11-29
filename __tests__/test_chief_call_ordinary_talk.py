"""On a call, ordinary talk is said at once, and a cut never leaves half an answer.

Kevin's third test call at Love City, 2026-11-29 10:10-10:14 UTC (four turns, on the code with #2153-#2156):

  * "What can you do with roles and leaders?" was drafted at 1,168 characters and he heard 215: "Quite a bit,
    and it splits into reading, changing, and asking. Or I can stage it so it waits for your yes first. Would
    you like me to pull up the leaders map ...?" The clean-up cut every sentence the reviewer doubted and sent
    what was left: a lead-in with nothing after it and an "Or" whose other half was gone.
  * "can you also delete positions?" came back with "For a person's seat, If you'd like to see a change before
    it happens, ..." (a claim quoted across a sentence break, cut as its bare words) and "Here is what's
    actually open." followed by nothing.
  * The first sentences "Quite a bit, ..." and "Partly, yes." were held by the early check as names no record
    holds ("Quite", "Partly"), so nothing was said for 12.2 s and 21.4 s.

Pins:
  * the words of ordinary talk that open a sentence are not names in the early check; number words, how-many
    words and real names still are
  * a doubted claim is cut as whole sentences, also when the reviewer quoted it across a sentence break
  * what a cut leaves pointing at nothing goes with it: the lead-in, the list under a cut heading, the "Or";
    an "And"/"But" loses only that word; a sentence that says work was done is never dropped this way
  * the reply on file never repeats a sentence that was already said
  * the call's delivery block under CHIEF_FLOW ends with the length check; off, the block is today's
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_conversation_cues as cues  # noqa: E402
import chief_models  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_truth as truth  # noqa: E402

CAN = {"kind": "capability", "complete": True, "text": "open_leaders_map: open the leaders map"}
SOURCES = {"turn:execution": {"kind": "record", "text": "No action ran in this request.", "complete": True},
           "system:chief_actions": CAN}


def _prover():
    return truth._SentenceProver({}, None)


# ── ordinary talk is not a name ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence", [
    "Quite a bit, and it splits into reading, changing, and asking.",
    "Partly, yes.",
    "Maybe, it depends on the role.",
    "Exactly.",
    "Well, that depends on the role.",
])
def test_ordinary_talk_is_said_at_once(sentence):
    assert truth._stream_names(sentence) == []
    assert truth.streamable_sentence(_prover(), sentence) is True


@pytest.mark.parametrize("sentence", [
    "Eleven of your twelve departments have no leader.",   # a count: the reviewer's
    "Most of them lead a group.",                          # how many: the reviewer's
    "Everyone has said yes.",
    "We've got six leaders.",
    "Monica prefers mornings.",                            # a real name with nothing to prove it
    "Minnie leads prayer.",
])
def test_a_claim_is_still_held_for_the_reviewer(sentence):
    assert truth.streamable_sentence(_prover(), sentence) is False


def test_the_early_check_does_not_ask_the_record_for_quite():
    # Call 3, turn 2: the reviewer backed the sentence, and "Quite" not being in the record held it.
    sentence = "Quite a bit, and it splits into reading, changing, and asking."
    assert truth._names_in_quoted_item(sentence, "open the leaders map", CAN) is True
    # A name is still asked for: Monica is not in the item the quote came from.
    row = {"kind": "record", "text": json.dumps([{"name": "Demetrio Hall", "invoice": "INV-2026-013"}])}
    assert truth._names_in_quoted_item("Monica's invoice is INV-2026-013.", "INV-2026-013", row) is False


def test_the_review_skip_lane_still_reads_an_unknown_first_word_as_a_name():
    # Only what is said early skips the openers; the whole-reply fast lane keeps today's bar.
    assert truth._fast_lane_names("Quite a bit, yes.") == ["Quite"]
    assert truth._SentenceProver({}, None).prove("Quite a bit of it is from Sunday, and more is coming in.")[0] is False


# ── a cut takes whole sentences ──────────────────────────────────────────────────────────────────────

SEAT = ("For a person's seat, I can move them to another seat. That takes effect right away. "
        "If you'd like to see a change before it happens, I can stage it so it waits for your yes.")


def test_a_claim_quoted_across_a_sentence_break_takes_both_sentences():
    parts = truth._sentences_covering(SEAT, "I can move them to another seat. That takes effect right away.")
    assert parts == ["For a person's seat, I can move them to another seat.", "That takes effect right away."]


def test_a_claim_inside_one_sentence_takes_that_sentence():
    assert truth._sentences_covering(SEAT, "that takes effect  right away") == ["That takes effect right away."]
    assert truth._sentences_covering(SEAT, "I can rename it") == []
    assert truth._sentences_covering(SEAT, "") == []


def _review(gaps, keep):
    return json.dumps({"verdict": "unsupported", "claims": (
        [{"text": g, "kind": "fact", "source_id": "", "quote": ""} for g in gaps]
        + [{"text": k, "kind": "fact", "source_id": "system:chief_actions",
            "quote": "open_leaders_map: open the leaders map"} for k in keep])})


def _cleaned(reply, gaps, keep):
    raw = _review(gaps, keep)
    verdict, _, reason = truth.assess_review(raw, reply, SOURCES)
    assert verdict == "unsupported"
    return truth._clean_review_gaps(raw, reply, SOURCES, truth.unconfirmed_claims(raw, reason), [])


def test_the_clean_up_never_leaves_half_a_sentence():
    reply = SEAT + " Would you like me to pull up the leaders map?"
    clean, meta = _cleaned(reply, ["I can move them to another seat. That takes effect right away."],
                           ["Would you like me to pull up the leaders map?"])
    assert meta["status"] == "trimmed"
    assert "For a person's seat" not in clean and "That takes effect" not in clean
    assert clean == ("If you'd like to see a change before it happens, I can stage it so it waits for your yes. "
                     "Would you like me to pull up the leaders map?")


# ── what a cut leaves pointing at nothing goes with it ───────────────────────────────────────────────

TURN_2 = ("Quite a bit, and it splits into reading, changing, and asking. I can rename any role in a minute. "
          "I can move a leader between any two groups. I can end a role and tell the person. "
          "I can merge two departments into one. Or I can stage it so it waits for your yes first. "
          "Would you like me to pull up the leaders map?")
TURN_2_GAPS = ["I can rename any role in a minute.", "I can move a leader between any two groups.",
               "I can end a role and tell the person.", "I can merge two departments into one."]


def test_call_3_turn_2_is_the_offer_not_a_lead_in_and_an_or(caplog):
    with caplog.at_level("INFO", logger="chief.truth"):
        clean, meta = _cleaned(TURN_2, TURN_2_GAPS, ["Would you like me to pull up the leaders map?"])
    assert meta["status"] == "trimmed"
    assert clean == "Would you like me to pull up the leaders map?"
    # No "couldn't confirm" line is added, and the log says how much went out.
    assert "confirm" not in clean.lower()
    assert any("reply review kept 45 of %d characters" % len(TURN_2) in r.getMessage() for r in caplog.records)


def test_a_lead_in_stays_when_what_it_announced_stays():
    reply = ("It splits into two parts. I can open the leaders map. I can rename any role in a minute. "
             "Would you like me to pull up the leaders map?")
    clean, _ = _cleaned(reply, ["I can rename any role in a minute."],
                        ["Would you like me to pull up the leaders map?"])
    assert clean.startswith("It splits into two parts. I can open the leaders map.")


def test_here_is_what_is_open_goes_when_its_list_went():
    original = "One correction to my last message. Here is what's actually open.\n- Kids\n- Youth\nOnly Prayer has a leader."
    left = "One correction to my last message. Here is what's actually open.\n\nOnly Prayer has a leader."
    assert truth._mend_after_cuts(original, left) == "One correction to my last message.\n\nOnly Prayer has a leader."


def test_a_list_goes_with_its_heading_and_a_heading_only_with_its_whole_list():
    original = "Four have no leader:\n- Kids\n- Youth\nThree more have an overseer."
    assert truth._mend_after_cuts(original, "- Kids\n- Youth\nThree more have an overseer.") \
        == "Three more have an overseer."
    one_item_cut = "Four have no leader:\n- Kids\nThree more have an overseer."
    assert truth._mend_after_cuts(original, one_item_cut) == one_item_cut
    assert truth._mend_after_cuts(original, "Four have no leader:\nThree more have an overseer.") \
        == "Three more have an overseer."


def test_and_or_but_after_a_cut():
    original = "I can rename it. But the map stays as it is. And nobody is emailed. Or I can stage it."
    assert truth._mend_after_cuts(original, "But the map stays as it is. And nobody is emailed. Or I can stage it.") \
        == "The map stays as it is. And nobody is emailed. Or I can stage it."
    original = "The map stays as it is. I can rename it. Or I can stage it. Want that?"
    assert truth._mend_after_cuts(original, "The map stays as it is. Or I can stage it. Want that?") \
        == "The map stays as it is. Want that?"


def test_a_sentence_that_says_work_was_done_is_never_dropped_as_a_lead_in():
    original = "I've added the three tasks, and here is what changed:\n- one\n- two"
    left = "I've added the three tasks, and here is what changed:"
    assert truth.has_completion_claim(left)
    assert truth._mend_after_cuts(original, left) == left


def test_a_trim_then_the_clean_up_and_a_lead_in_that_announced_a_lead_in():
    original = ("I can rename it. But the map stays as it is. Here is what is open. It splits into two parts. "
                "I can merge them. Want that?")
    after_trim = truth._mend_after_cuts(
        original, "But the map stays as it is. Here is what is open. It splits into two parts. I can merge them. Want that?")
    assert after_trim.startswith("The map stays as it is. Here is what is open.")
    # The clean-up then cuts "I can merge them." and mends against the first draft, not the trimmed one.
    assert truth._mend_after_cuts(original, after_trim.replace("I can merge them. ", "")) == "The map stays as it is. Want that?"


def test_nothing_cut_nothing_mended():
    assert truth._mend_after_cuts(TURN_2, TURN_2) == TURN_2
    assert truth._mend_after_cuts(TURN_2, "") == ""


def test_the_trim_mends_too_and_still_keeps_its_floor(monkeypatch):
    # The trim's own cut (a capability the list of actions can't back) leaves the same loose ends.
    reply = ("It comes down to one thing. I can merge two departments into one. Or I can stage it. "
             "The leaders map is the place to start, and it shows every group with who leads it today. "
             "Would you like me to pull up the leaders map?")
    bad = {"text": "I can merge two departments into one.", "kind": "fact",
           "source_id": "system:chief_actions", "quote": "open_leaders_map: open the leaders map"}
    keep = {"text": "Would you like me to pull up the leaders map?", "kind": "fact",
            "source_id": "system:chief_actions", "quote": "open_leaders_map: open the leaders map"}
    raw = json.dumps({"verdict": "unsupported", "claims": [bad, keep]})
    reason = "a capability supports only what Chief can do :: I can merge two departments into one."
    out = truth._trim_unsupported(raw, reply, SOURCES, reason)
    assert out is not None
    draft, verdict, _, _, cuts = out
    assert cuts == 1 and verdict == "supported"
    assert draft == ("The leaders map is the place to start, and it shows every group with who leads it today. "
                     "Would you like me to pull up the leaders map?")
    # Too little left is still the trim's "no" (the clean-up or the withheld line decides, as before).
    short = "It comes down to one thing. I can merge two departments into one. Or I can stage it. Okay?"
    raw = json.dumps({"verdict": "unsupported", "claims": [bad]})
    assert truth._trim_unsupported(raw, short, SOURCES, reason) is None


# ── said once ────────────────────────────────────────────────────────────────────────────────────────

def test_a_sentence_already_said_is_not_repeated_when_the_check_cut_before_it():
    said = "Quite a bit, and it splits into reading, changing, and asking. I can open the leaders map."
    final = "I can open the leaders map. Would you like me to pull it up?"
    assert chief._stitch_after_stream(said, final) == said + "\n\nWould you like me to pull it up?"


def test_nothing_new_after_what_was_said_adds_nothing():
    said = "Quite a bit. I can open the leaders map."
    assert chief._stitch_after_stream(said, "I can open the leaders map.") == said


def test_a_reply_that_continues_what_was_said_is_untouched():
    said = "Partly, yes."
    final = "Partly, yes. I can archive a department."
    assert chief._stitch_after_stream(said, final) == final
    assert chief._stitch_after_stream(said, "A different answer altogether.") \
        == "Partly, yes.\n\nA different answer altogether."


# ── the call's length check ──────────────────────────────────────────────────────────────────────────

def test_the_flow_block_ends_with_the_length_check_and_today_s_block_is_untouched():
    flow = cues.VOICE_DELIVERY_BLOCK_FLOW
    assert flow.endswith(cues._LAST_CHECK) and flow.count(cues._LAST_CHECK) == 1
    assert "more than four sentences" in cues._LAST_CHECK and "Want the rest?" in cues._LAST_CHECK
    # Discretion, not a cap (M-9 step 2): a walkthrough they asked for still runs.
    assert "walkthrough they asked for" in cues._LAST_CHECK
    assert cues._LAST_CHECK not in chief_models.VOICE_DELIVERY_BLOCK
    assert "Keep it under ~110 words" in chief_models.VOICE_DELIVERY_BLOCK
