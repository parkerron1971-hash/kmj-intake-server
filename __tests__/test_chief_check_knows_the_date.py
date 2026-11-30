"""The answer check knows today's date and the Sundays ahead.

Kevin's fifth call (2026-11-30, a Monday): "When is the Sunday after this one?" was asked twice. Chief wrote
"December 13" both times, and both checks cut it both times: no record says "December 13". The check now has
a calendar (`system:calendar`), and a day named with its date is held to that calendar by code, never by
finding its number somewhere: a calendar holds every number from 1 to 31.
"""
import json
from datetime import date

import pytest

import chief_truth as truth

MONDAY = date(2026, 11, 30)
FIRST = "The Sunday after this one is December 13."
SECOND = ("Today is Monday, November 30, so this Sunday is December 6, and the Sunday after that is "
          "December 13.")


def _sources(today=MONDAY, **extra):
    base = {truth.CALENDAR_SOURCE: {"kind": "record", "complete": True,
                                    "text": truth.calendar_facts({}, today=today)},
            "turn:execution": {"kind": "record", "complete": True, "text": "No action ran in this request."}}
    base.update(extra)
    return base


def test_the_calendar_says_the_days_kevin_asked_about():
    text = truth.calendar_facts({}, today=MONDAY)
    assert text.startswith("Today is Monday, November 30, 2026.")
    assert "This Sunday, the coming Sunday, is Sunday, December 6, 2026." in text
    assert "The Sunday after this one, the following Sunday, is Sunday, December 13, 2026." in text
    assert "Last Sunday, the most recent Sunday, was Sunday, November 29, 2026." in text
    assert truth.calendar_today(_sources()) == MONDAY


def test_on_a_sunday_this_sunday_is_today():
    text = truth.calendar_facts({}, today=date(2026, 12, 6))
    assert "this Sunday is today, Sunday, December 6, 2026." in text
    assert "The Sunday after this one, the following Sunday, is Sunday, December 13, 2026." in text
    assert truth.date_verdict("This Sunday is today, December 6.", date(2026, 12, 6)) is True


def test_the_calendar_rides_in_the_checks_evidence_and_the_budget_keeps_it():
    assert truth.CALENDAR_SOURCE not in truth.evidence_for_review({}, "", [])    # no business, no clock
    sources = truth.evidence_for_review({"business": {"id": "b1", "settings": {}}}, "", [])
    assert truth.CALENDAR_SOURCE in sources and sources[truth.CALENDAR_SOURCE]["complete"]
    assert list(sources)[0] == truth.CALENDAR_SOURCE      # kept first by the budget: it was filled last
    assert truth.calendar_today(sources) is not None


RIGHT = [FIRST, SECOND, "This Sunday is December 6.", "Tomorrow is Tuesday, December 1.",
         "The Sunday after this one is the 13th.", "December 13 is the Sunday after this one.",
         "Last Sunday was November 29.", "Yesterday was Sunday, November 29.",
         "The following Sunday is December 13, and the one after that is December 20."]
WRONG = ["The Sunday after this one is December 14.", "This Sunday is December 13.",
         "Tomorrow is Wednesday, December 1.", "Today is December 1.",
         "December 6 is the Sunday after this one.",
         "The following Sunday is December 13, and the one after that is December 27."]
NOTHING_TO_HOLD = ["That's Sunday, December 13th.", "That's Sunday, December 14th.",
                   "Your next appointment is Wednesday, September 24 at 3pm with Tasha Brown.",
                   "I haven't looked at who is serving on the 13th.",
                   "This Sunday's service moved from December 6 to December 13.",
                   "This lookup defaulted to the week of December 6 to 12, so it's the Sunday after this one.",
                   "You have 13 invoices due this Sunday.", "Nobody is serving yet this Sunday."]


@pytest.mark.parametrize("sentence", RIGHT)
def test_a_right_date_agrees_with_the_calendar(sentence):
    assert truth.date_verdict(sentence, MONDAY) is True


@pytest.mark.parametrize("sentence", WRONG)
def test_a_wrong_date_does_not(sentence):
    assert truth.date_verdict(sentence, MONDAY) is False


@pytest.mark.parametrize("sentence", NOTHING_TO_HOLD)
def test_anything_else_is_left_to_the_ordinary_check(sentence):
    assert truth.date_verdict(sentence, MONDAY) is None


def test_no_calendar_no_verdict():
    assert truth.date_verdict(FIRST, None) is None
    assert truth.calendar_today({}) is None


# --- said at once -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("sentence", [FIRST, SECOND, "This Sunday is December 6."])
def test_the_two_answers_from_the_call_are_said_at_once(sentence):
    assert truth.streamable_sentence(truth.stream_prover(_sources()), sentence)


@pytest.mark.parametrize("sentence", WRONG)
def test_a_wrong_date_is_never_said_early(sentence):
    assert not truth.streamable_sentence(truth.stream_prover(_sources()), sentence)


def test_a_calendar_number_proves_nothing_but_a_date():
    """Every number to 31 is in the calendar. None of these may lean on it."""
    prover = truth.stream_prover(_sources())
    for sentence in ("It takes 13 steps.", "You have 13 invoices.", "Thirteen people gave.",
                     "Nobody is serving this Sunday, December 6.", "The 13th has 6 open spots."):
        ok, sid = prover.prove(sentence, stream=True)
        assert sid != truth.CALENDAR_SOURCE and not (ok and "13" in sentence and "steps" in sentence), sentence
    assert not truth._fast_evidence(truth.CALENDAR_SOURCE, _sources()[truth.CALENDAR_SOURCE])


def test_a_typed_date_question_skips_the_model_check():
    assert truth.fast_lane(FIRST, _sources()) == [truth.CALENDAR_SOURCE]
    assert truth.fast_lane("The Sunday after this one is December 14.", _sources()) is None


# --- the full check ---------------------------------------------------------------------------------------

def _review(verdict, claims):
    return json.dumps({"verdict": verdict, "claims": claims})


def test_a_right_date_the_reviewer_could_not_find_is_supported_anyway():
    """What happened on the call: the reviewer listed the date with a gap."""
    review = _review("unsupported", [{"text": FIRST, "kind": "fact", "source_id": "", "quote": "",
                                      "gap": "no record gives December 13"}])
    verdict, cited, reason = truth.assess_review(review, FIRST, _sources())
    assert verdict == "supported" and cited == [truth.CALENDAR_SOURCE], reason


def test_the_second_answer_split_into_claims_is_supported():
    claims = [{"text": "Today is Monday, November 30", "kind": "fact", "source_id": "", "quote": "", "gap": "x"},
              {"text": "this Sunday is December 6", "kind": "fact", "source_id": truth.CALENDAR_SOURCE,
               "quote": "is Sunday, December 6, 2026."},
              {"text": "the Sunday after that is December 13", "kind": "fact", "source_id": "", "quote": "",
               "gap": "not in records"}]
    verdict, _cited, reason = truth.assess_review(_review("unsupported", claims), SECOND, _sources())
    assert verdict == "supported", reason


def test_a_wrong_date_fails_even_when_the_reviewer_quotes_a_real_calendar_line():
    wrong = "The Sunday after this one is December 14."
    review = _review("supported", [{"text": wrong, "kind": "fact", "source_id": truth.CALENDAR_SOURCE,
                                    "quote": "Monday, December 14, 2026."}])
    verdict, _cited, reason = truth.assess_review(review, wrong, _sources())
    assert verdict == "unsupported" and reason.startswith("date does not match the calendar"), reason
    assert truth._TRIMMABLE.match(reason)       # the one sentence is cut, the rest of the answer is kept


def test_the_calendar_does_not_carry_a_claim_about_the_records():
    """"Nobody is serving this Sunday, December 6": the date is right, and the rest still needs a record."""
    draft = "Nobody is serving this Sunday, December 6."
    review = _review("unsupported", [{"text": draft, "kind": "fact", "source_id": "", "quote": "",
                                      "gap": "no serving record"}])
    verdict, _cited, reason = truth.assess_review(review, draft, _sources())
    assert verdict == "unsupported" and "calendar" not in reason, reason
    assert not truth._only_a_date(draft) and truth._only_a_date(SECOND)


def test_a_claim_of_work_is_never_excused_by_a_date():
    draft = "This Sunday is December 6."
    review = _review("supported", [{"text": draft, "kind": "action", "source_id": "", "quote": ""}])
    assert truth.assess_review(review, draft, _sources())[2].startswith(truth.ACTION_WITHOUT_RECEIPT)


def test_without_a_calendar_the_check_is_as_it_was():
    sources = _sources()
    del sources[truth.CALENDAR_SOURCE]
    review = _review("unsupported", [{"text": FIRST, "kind": "fact", "source_id": "", "quote": "",
                                      "gap": "no record gives December 13"}])
    assert truth.assess_review(review, FIRST, sources)[0] == "unsupported"
