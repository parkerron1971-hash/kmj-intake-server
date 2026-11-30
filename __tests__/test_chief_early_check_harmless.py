"""The early sentence check stops holding harmless first sentences.

Kevin's fourth test call, 2026-11-30 12:21-12:25 UTC (deploy facbe3f4). Answers started about 14 s in on four
of five turns, with or without a lookup, because the FIRST sentence was held and the whole answer then waited
for the full review. Eight first sentences were held; four of them said nothing about the records:

    "It's more accurate than what I said earlier, which got muddled."       read as work done ("got muddled")
    "I looked at the Greeter spot for Sunday, December 6."                  read as work done ("I looked")
    "Here's how it works, and the key thing is that I ask people, I don't assign them."   too much to check
    "Glad that helps, Pastor Kevin."                                        too much to check

and five of the eight were held for size alone, at 27,400 to 34,500 characters against a 24,000 limit. A
sixth sentence, "give me a department and the person you have in mind, and we'll start there", was filed as
an action with no receipt and withheld a whole answer.

Pins:
  * how an earlier answer came out ("got muddled") is not work done; "got moved" still is
  * a described read ("I looked at ...") passes the early guard on a turn that read, never with a write word
  * the person's own name said to them is an address, not a claim; a sentence ABOUT them is still a claim
  * talk about Chief's own earlier words is said at once; anything about the business in it is not
  * how Chief works, in the present tense, stands on the list of actions, early and in the full review
  * an invitation is not an action
  * the size limit is 36,000
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

import chief_truth as truth  # noqa: E402

OWNER = {"context:practitioner_block": {"kind": "context", "complete": True, "text": (
    "## Practitioner (the human running these businesses)\n  Full legal name: Kevin McCloud Jr.\n"
    "  Preferred title: Founder/Owner\n")}}
CAN = {"kind": "capability", "complete": True, "text": (
    "- ask_into_role: asks one of a church's people into one of its roles: they get an email and say yes on "
    "their member page")}
MAP = {"kind": "record", "complete": True, "text": "Sunday December 6: Greeter open, Usher open."}


def _instant(sentence, sources=None):
    return truth.streamable_sentence(truth._SentenceProver(sources if sources is not None else OWNER, None), sentence)


def _early(monkeypatch, prefix, sources, answer):
    asked = []

    async def reviewer(client, system, messages, **kw):
        asked.append(json.loads(messages[0]["content"]))
        return json.dumps(answer)

    monkeypatch.setattr(truth, "review_reply", reviewer)
    reasons = []
    real = truth._prefix_review_diagnostic
    monkeypatch.setattr(truth, "_prefix_review_diagnostic", lambda reason, **kw: (reasons.append(reason), real(reason, **kw))[1])
    ok = asyncio.run(truth._review_stream_prefix(None, prefix, sources=sources, message="What can you do?",
                                                 business_id=None))
    return ok, reasons, asked


# ── not work done ────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence,done", [
    ("It's more accurate than what I said earlier, which got muddled.", False),
    ("My last answer came out a bit garbled.", False),
    ("The count got moved to Tuesday.", True),
    ("Your invoice was updated.", True),
    ("It got muddled, so I changed the map.", True),
])
def test_how_an_answer_came_out_is_not_work_done(sentence, done):
    assert truth._says_done(sentence) is done


def test_a_described_read_passes_the_guard_only_on_a_turn_that_read(monkeypatch):
    sentence = "I looked at the Greeter spot for Sunday, December 6."
    yes = {"supported": True, "source_id": "tool:serving_week", "quote": "Sunday December 6: Greeter open"}
    ok, reasons, asked = _early(monkeypatch, sentence, {"tool:serving_week": MAP}, yes)
    assert reasons[0] == "dispatch" and asked, "it reaches the check instead of the work-done guard"
    # No read this turn: saying "I looked" is unproven, and it is held as before.
    ok, reasons, asked = _early(monkeypatch, sentence, {"conversation:current": {
        "kind": "conversation", "role": "user", "text": "OK.", "complete": True}}, yes)
    assert not ok and reasons == ["action_guard"] and not asked
    # A write word in it keeps the guard, read or not.
    ok, reasons, asked = _early(monkeypatch, "I looked at the Greeter spot and sent the asks.",
                                {"tool:serving_week": MAP}, yes)
    assert not ok and reasons == ["action_guard"]


# ── the person's own name ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence", [
    "Glad that helps, Pastor Kevin.",
    "Kevin, here's the short version.",
    "Thanks, Kevin!",
    "Sure, Pastor Kevin, here's the short version.",
])
def test_their_own_name_said_to_them_is_an_address(sentence):
    assert _instant(sentence) is True


@pytest.mark.parametrize("sentence", [
    "Pastor Kevin leads Sunday worship.",            # about him, not to him
    "Glad that helps, Pastor Andre.",                # someone else's name
    "Kevin, your giving is up this month.",          # a claim follows the address
    "Minnie leads prayer, Kevin.",                   # a claim precedes it
])
def test_a_claim_is_still_a_claim_with_a_name_in_it(sentence):
    assert _instant(sentence) is False


def test_no_known_name_changes_nothing():
    assert _instant("Glad that helps, Pastor Kevin.", {}) is False
    assert truth._without_addressee("Glad that helps, Pastor Kevin.", set()) == "Glad that helps, Pastor Kevin."
    own = truth._addressee_words(OWNER)
    assert {"kevin", "mccloud"} <= own and "jr" not in own
    assert truth._without_addressee("Glad that helps, Pastor Kevin.", own) == "Glad that helps."
    assert truth._without_addressee("Glad that helps, Pastor.", own) == "Glad that helps, Pastor.", "a title alone names no one"


# ── talk about the talk ──────────────────────────────────────────────────────────────────────────────

def test_chief_speaking_of_its_own_earlier_words_is_said_at_once():
    assert _instant("It's more accurate than what I said earlier, which got muddled.") is True
    # Anything about the business in the same sentence keeps it for the check.
    assert _instant("What I said earlier about your giving was wrong.") is False
    assert _instant("My last answer missed that nobody leads Kids.") is False
    # The whole-reply fast lane keeps its own bar.
    assert truth._SentenceProver(OWNER, None).prove("It's more accurate than what I said earlier, which got muddled.")[0] is False


# ── how Chief works ──────────────────────────────────────────────────────────────────────────────────

HOW = "Here's how it works, and the key thing is that I ask people, I don't assign them."


def test_how_chief_works_stands_on_the_list_of_actions_early(monkeypatch):
    assert truth._offer_only(HOW) and truth._offer_only("I send them an ask.")
    for not_it in ("I asked Minnie to lead prayer.", "I ask Minnie first.", "I sent them an ask.",
                   "I ask people, and three have said yes."):
        assert not truth._offer_only(not_it), not_it
    monkeypatch.setattr(truth, "_early_capability", lambda s, b=None: CAN if truth._offer_only(s) else None)
    yes = {"supported": True, "source_id": "system:chief_actions",
           "quote": "asks one of a church's people into one of its roles"}
    ok, reasons, asked = _early(monkeypatch, HOW, {}, yes)
    assert ok and reasons == ["dispatch", "accepted"]
    assert "the way Chief does it" in truth.STREAM_PREFIX_REVIEW_SYSTEM


def test_how_chief_works_stands_in_the_full_review_and_work_done_still_does_not():
    sources = {"system:chief_actions": CAN}

    def verdict(claim, draft=None):
        raw = json.dumps({"verdict": "supported", "claims": [{
            "text": claim, "kind": "fact", "source_id": "system:chief_actions",
            "quote": "asks one of a church's people into one of its roles"}]})
        return truth.assess_review(raw, draft or claim, sources)[0]

    assert verdict("I ask people, I don't assign them.") == "supported"
    assert verdict("the key thing is that I ask people, I don't assign them", HOW) == "supported"
    assert verdict("I asked the people on the list.") == "unsupported"
    assert verdict("Three people lead groups.") == "unsupported"


# ── an invitation ────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,yes", [
    ("give me a department and the person you have in mind, and we'll start there", True),
    ("When you're ready, tell me which department to start with.", True),
    ("Just let me know which one.", True),
    ("Give me a second, I sent the invoice.", False),
    ("Tell Minnie she leads prayer now.", False),
    ("I gave you the list.", False),
])
def test_asking_the_person_for_something_is_an_invitation(text, yes):
    assert truth.is_invitation(text) is yes


def test_an_invitation_filed_as_an_action_no_longer_withholds_the_answer():
    draft = "Glad that helps. Give me a department and the person you have in mind, and we'll start there."
    raw = json.dumps({"verdict": "unsupported", "claims": [{
        "text": "Give me a department and the person you have in mind, and we'll start there",
        "kind": "action", "source_id": "", "quote": ""}]})
    sources = {"turn:execution": {"kind": "record", "text": "No action ran in this request.", "complete": True}}
    verdict, _, reason = truth.assess_review(raw, draft, sources)
    assert verdict == "supported", reason
    # A real action claim with no receipt is still held.
    raw = json.dumps({"verdict": "unsupported", "claims": [{
        "text": "I sent the asks", "kind": "action", "source_id": "", "quote": ""}]})
    verdict, _, reason = truth.assess_review(raw, "I sent the asks.", sources)
    assert verdict == "unsupported" and reason.startswith(truth.ACTION_WITHOUT_RECEIPT)


# ── the size limit ───────────────────────────────────────────────────────────────────────────────────

def test_the_size_limit_fits_what_the_call_matched():
    assert truth.STREAM_REVIEW_EVIDENCE_CHARS == 36000
    # The five sizes held on the call (logged as selected_chars) all fit now.
    for size in (27446, 28290, 34531, 27979, 29775):
        assert size <= truth.STREAM_REVIEW_EVIDENCE_CHARS
    big = {"context:notes": {"kind": "context", "complete": True, "text": "serving spots open " * 1800},   # 34,200
           "context:other": {"kind": "context", "complete": True, "text": "unrelated words here " * 300}}
    selected, omitted = truth._stream_review_sources(big, "The serving spots are open.", "", "who is serving")
    assert selected is not None and "context:notes" in selected
    too_big = {"context:notes": {"kind": "context", "complete": True, "text": "serving spots open " * 2000}}
    assert truth._stream_review_sources(too_big, "The serving spots are open.", "", "who is serving")[0] is None
