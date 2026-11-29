"""A true sentence after Chief's "I can" stands, and one the list of actions can't back is cut, never the answer.

Kevin's second test call, 2026-11-29, Love City (kai/reviews/chief-test-call-2.md): he asked "What can you
do with roles and leaders?" twice, and both answers were withheld after about 20 s. Each over ONE true sentence
that follows Chief's "I can" without being one:

    "They get an email explaining the role and say yes on their member page."
    "Anything involving money levels or the board's yes stays with you alone."

Both are in the list of actions word for word (ask_into_role, change_map). The rule from 11-27/11-28 lets the
list back only Chief's own "I can", and that failure was not cuttable, so he heard "Sorry, I couldn't confirm
that answer" both times.

Pins:
  * what happens next and where the limit is, after an "I can", are supported
  * still never: a name, a record, a figure, something absent, something done, or no "I can" before it
  * a sentence the list can't back is cut and the rest delivered, not the whole answer withheld
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from unittest.mock import AsyncMock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_truth as truth  # noqa: E402

ACTIONS = {"system:chief_actions": {"kind": "capability", "complete": True, "text": (
    "- ask_into_role: asks one of a church's people into one of its roles (the Leaders & roles page's Ask): "
    "they get an email and say yes on their member page; no recall of the email\n"
    "- change_map: makes one change to a church's leaders map (owner or admin; a money level or the board's yes "
    "the owner's); undo_map_change puts it back")}}
ASK = "asks one of a church's people into one of its roles"
EMAIL = "they get an email and say yes on their member page"
MONEY = "a money level or the board's yes the owner's"

# The shape of the call's answer: an "I can", what happens next, another "I can", the limit.
CALL = ("Here's the short version. I can ask someone into a leader role, like a team's leader.\n"
        "They get an email explaining the role and say yes on their member page. "
        "I can also make changes on the leaders map, with an Undo.\n\n"
        "Anything involving money levels or the board's yes stays with you alone.")


def _review(*claims):
    return json.dumps({"verdict": "supported", "claims": [
        {"text": text, "kind": "fact", "source_id": "system:chief_actions", "quote": quote}
        for text, quote in claims]})


def test_the_answer_withheld_twice_on_the_call_now_comes_through():
    raw = _review(("ask someone into a leader role", ASK),
                  ("They get an email explaining the role and say yes on their member page.", EMAIL),
                  ("make changes on the leaders map, with an Undo", "makes one change to a church's leaders map"),
                  ("Anything involving money levels or the board's yes stays with you alone.", MONEY))
    verdict, _, reason = truth.assess_review(raw, CALL, ACTIONS)
    assert verdict == "supported", reason


@pytest.mark.parametrize("sentence", [
    "They get an email explaining the role and say yes on their member page.",
    "Anything involving money levels or the board's yes stays with you alone.",
    "Money levels and the board's yes are the owner's to approve.",
])
def test_what_happens_next_and_where_the_limit_is_follow_an_offer(sentence):
    draft = "I can ask someone into a leader role. " + sentence
    verdict, _, reason = truth.assess_review(_review((sentence, EMAIL if "email" in sentence else MONEY)),
                                             draft, ACTIONS)
    assert verdict == "supported", (sentence, reason)


@pytest.mark.parametrize("draft,sentence", [
    # no "I can" before it: nothing for it to follow
    ("They get an email explaining the role and say yes on their member page. I can ask someone.",
     "They get an email explaining the role and say yes on their member page."),
    ("They get an email explaining the role and say yes on their member page.",
     "They get an email explaining the role and say yes on their member page."),
    # a name, a record, a figure, something absent, something done
    ("I can ask someone into a role. Minnie leads prayer.", "Minnie leads prayer."),
    ("I can ask someone into a role. Tasha said yes on her member page.", "Tasha said yes on her member page."),
    ("I can ask someone into a role. They got an email yesterday.", "They got an email yesterday."),
    ("I can ask someone into a role. Your Hospitality Team has no leader.", "Your Hospitality Team has no leader."),
    ("I can ask someone into a role. Three people get an email.", "Three people get an email."),
    ("I can ask someone into a role. The email was sent.", "The email was sent."),
    ("I can ask someone into a role. Deacon Brown oversees Youth.", "Deacon Brown oversees Youth."),
    # "I can't" is not an offer to follow
    ("I can't ask someone into a role. They get an email and say yes on their member page.",
     "They get an email and say yes on their member page."),
])
def test_a_follow_on_never_lends_an_offer_to_a_name_a_record_or_work_done(draft, sentence):
    verdict, _, reason = truth.assess_review(_review((sentence, EMAIL)), draft, ACTIONS)
    assert verdict == "unsupported" and ("only what Chief can do" in reason or "receipt" in reason), (draft, reason)


def test_a_sentence_the_list_cant_back_is_cut_and_the_rest_delivered():
    """The safety net: whatever the follow-on rule misses costs one sentence, never the answer."""
    draft = ("I can ask someone into a leader role, and they say yes on their member page. "
             "Minnie leads prayer. I can also make changes on the leaders map, with an Undo.")
    raw = _review(("ask someone into a leader role", ASK), ("Minnie leads prayer.", ASK),
                  ("make changes on the leaders map, with an Undo", "makes one change to a church's leaders map"))
    verdict, _, reason = truth.assess_review(raw, draft, ACTIONS)
    assert verdict == "unsupported" and reason.startswith("a capability supports only what Chief can do")
    trimmed = truth._trim_unsupported(raw, draft, ACTIONS, reason)
    assert trimmed is not None, "cuttable now"
    t_reply, t_verdict, _, _, cuts = trimmed
    assert t_verdict == "supported" and cuts == 1
    assert "Minnie leads prayer" not in t_reply and "I can ask someone into a leader role" in t_reply
    assert "leaders map" in t_reply


def test_the_whole_check_delivers_the_rest_instead_of_the_withheld_line():
    draft = ("I can ask someone into a leader role, and they say yes on their member page. "
             "Minnie leads prayer. I can also make changes on the leaders map, with an Undo.")
    caps = truth.actions_capability(draft)
    ask = next(ln for ln in caps.splitlines() if ln.startswith("- ask_into_role:"))
    quote = ask.split(": ", 1)[1][:40]
    raw = _review(("ask someone into a leader role", quote), ("Minnie leads prayer.", quote))
    reviewer = AsyncMock(return_value=raw)
    reply, meta = asyncio.run(truth.finalize_reply(None, draft, ctx={}, view_detail="", taken=[],
                                                   message="What can you do with roles and leaders?",
                                                   business_id="b", reviewer=reviewer,
                                                   repairer=AsyncMock(return_value="")))
    assert meta["status"] == "trimmed", (reply, meta)
    assert "Minnie leads prayer" not in reply and reply.startswith("I can ask someone into a leader role")
    assert "couldn't confirm" not in reply


def test_a_done_claim_is_still_never_cut_into_a_pass():
    """Cutting is for a sentence the list can't back; a claim of work on a turn that wrote nothing still holds."""
    draft = "I asked Minnie into the prayer leader role. I can also make changes on the leaders map."
    raw = _review(("I asked Minnie into the prayer leader role.", ASK),
                  ("make changes on the leaders map", "makes one change to a church's leaders map"))
    verdict, _, reason = truth.assess_review(raw, draft, ACTIONS)
    assert verdict == "unsupported" and reason.startswith(truth.ACTION_WITHOUT_RECEIPT)
    assert truth._trim_unsupported(raw, draft, ACTIONS, reason) is None
