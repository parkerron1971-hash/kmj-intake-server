"""An ability, an offer or a dated account of the system is not work done.

Kevin's fifth call (2026-11-30, Love City): four first sentences were held and one whole answer was withheld
because words that only look like a past tense were read as "Chief did this":

    "I can put people into leadership."                      ("put" is its own past tense)
    "If you tell me who should lead it, I can set them ..."  (the same, and it withheld the greeters answer)
    "Here's what I did get."                                  ("did" as emphasis)
    "Until they do, I'll say they were asked, ..."           (what Chief WILL say)
    "On November 28th, the This Sunday page got rebuilt ..." (a dated change to the system, from What's New)

Every sentence that does say work was done must still be read that way.
"""
import json

import pytest

import chief_truth as truth

NOT_WORK = [
    "I can put people into leadership.",
    "If you tell me who should lead it, I can set them as the lead and they'll get a note.",
    "I can set a group's lead through the leaders page.",
    "You can set up a team under People.",
    "I'll put her on the schedule once you say yes.",
    "I could let them know if you want.",
    "I always set the overseer first.",
    "Here's what I did get.",
    "That's what I did see in the records.",
    "Until they do, I'll say they were asked, never that they lead it.",
    "I'll only say it was sent when it was.",
    "On November 28th, the This Sunday page got rebuilt to read top to bottom in six steps, "
    "which is the page you're on now.",
    "Last week, a new view was added to Leaders and roles.",
    "A few days ago the Updates list was moved behind the bell.",
]

STILL_WORK = [
    "I set them as the lead.",
    "I just put her on the schedule.",
    "I already let them know.",
    "I did send it.",
    "Yes, I did.",
    "I've asked Minnie to lead prayer.",
    "They were asked this morning.",
    "Anthony has been asked.",
    "The page got rebuilt.",
    "I set up the team for you.",
    "It's all set.",
    "Done.",
    "I can set that up, and I already put Minnie on it.",
    "I'll say it plainly: I texted the team.",
    "On November 28th, I updated the page.",
    "Last week I changed the leaders map.",
    "I told them it was changed.",
]


@pytest.mark.parametrize("sentence", NOT_WORK)
def test_these_are_not_work_done(sentence):
    assert not truth._says_done(sentence)


@pytest.mark.parametrize("sentence", STILL_WORK)
def test_these_are_still_work_done(sentence):
    assert truth._says_done(sentence)


def test_a_modal_only_covers_the_verb_right_after_it():
    assert truth._work_text("I can set it") == "I can arrange it"
    assert "set" in truth._work_text("I can name her and I set the overseer")
    assert truth._says_done("I can name her, and I set the overseer already.")


def test_a_date_only_makes_history_of_a_sentence_with_no_first_person():
    assert truth._dated_history("On November 28th, the page got rebuilt.")
    assert not truth._dated_history("On November 28th, I rebuilt the page.")
    assert not truth._dated_history("The page got rebuilt.")
    # Today and "just now" are not history.
    assert not truth._dated_history("Just now the invoice was sent.")
    assert truth._says_done("Just now the invoice was marked paid.")


def test_the_early_check_guard_lets_the_five_through():
    """The guard reads everything said so far; none of the five trips it, alone or after the others."""
    prefix = " ".join(NOT_WORK[:3] + ["Here's what I did get."])
    assert not truth._says_done(prefix)
    assert truth._says_done(prefix + " I set them as the lead.")


def _review(claims):
    return json.dumps({"verdict": "supported", "claims": claims})


def _sources(**extra):
    base = {
        "system:chief_actions": {"kind": "capability", "complete": True,
                                 "text": "set_group_lead: Name who leads a group or team. They get a note."},
        "turn:execution": {"kind": "record", "complete": True, "text": "No action ran in this request."},
    }
    base.update(extra)
    return base


def test_an_offer_filed_as_an_action_is_held_to_the_list_of_actions_not_a_receipt():
    reply = "Welcome has no leader yet. If you tell me who should lead it, I can set them as the lead."
    offer = "If you tell me who should lead it, I can set them as the lead."
    review = _review([{"text": offer, "kind": "action", "source_id": "system:chief_actions",
                       "quote": "Name who leads a group or team."}])
    verdict, cited, reason = truth.assess_review(review, reply, _sources())
    assert not reason.startswith(truth.ACTION_WITHOUT_RECEIPT), reason
    assert verdict == "supported" and "system:chief_actions" in cited
    # Filed as a fact, it passed before too only once "I can set" stopped reading as work done.
    as_fact = _review([{"text": offer, "kind": "fact", "source_id": "system:chief_actions",
                        "quote": "Name who leads a group or team."}])
    assert truth.assess_review(as_fact, reply, _sources())[0] == "supported"


def test_a_real_claim_of_work_filed_as_an_action_still_needs_one():
    for done in ("I set them as the lead.", "If you say so: I already put Minnie on it.",
                 "I can do that, and I set Ana as the lead."):
        for sid, quote in (("", ""), ("system:chief_actions", "Name who leads a group or team.")):
            review = _review([{"text": done, "kind": "action", "source_id": sid, "quote": quote}])
            verdict, _cited, reason = truth.assess_review(review, done, _sources())
            assert verdict == "unsupported" and reason.startswith(truth.ACTION_WITHOUT_RECEIPT), (done, reason)


def test_an_offer_the_reviewer_gave_no_source_for_keeps_the_action_rule():
    """"Now I can actually see it" and "Which invoice should I text?" are held this way on purpose."""
    for text in ("Now I can actually see it", "Which invoice should I text?"):
        review = _review([{"text": text, "kind": "action", "source_id": "", "quote": "", "gap": "none"}])
        assert truth.assess_review(review, text, _sources())[2].startswith(truth.ACTION_WITHOUT_RECEIPT)


def test_the_instant_lane_no_longer_stops_on_them():
    prover = truth.stream_prover({})
    # Nothing here says work was done, so the sentence reaches the rest of the lane's rules.
    for sentence in ("Here's what I did get.",):
        assert truth.streamable_sentence(prover, sentence)
    for sentence in ("I set them as the lead.", "I just put her on the schedule."):
        assert not truth.streamable_sentence(prover, sentence)
