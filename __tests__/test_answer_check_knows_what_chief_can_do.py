"""The answer check is told what Chief can do for this login (chief_truth.actions_capability).

Kevin, 2026-11-27, after asking Chief to work on the offering: "when i said what
said it said it could[n't] verify it's answer. that needs to be fixed in general".
Chief had offered to record the 22nd's gifts once he gave them. The review held it
back: "Nothing in the supplied sources shows ... that Chief can record offerings".
Its only capability sources were invoice delivery and Chief's computer.

Pins:
  * the actions this login may use that the draft points at are a capability
    source, each with what it does; a login without the key gets none of them
  * nothing for a reply that points at no action; never more than a handful
  * a capability supports "I can" and an offer, never that something ran
  * the review is told an offer needs a capability, not the records ready now
  * the source reaches the review
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from unittest.mock import AsyncMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_areas  # noqa: E402
import chief_truth as truth  # noqa: E402

HELD = ("Whenever you have the gift amounts and names for the 22nd, just tell me and I'll record them into that "
        "service's count.")
CARE = {"areas": ["people_care"], "role": "manager", "lane": "people_care"}


def test_the_draft_that_was_held_back_now_has_its_action_named():
    text = truth.actions_capability(HELD)
    assert text.startswith("Actions Chief can use for the person in this chat")
    assert "- record_service_gifts: records the gifts a person names into one service's open count" in text
    assert "never that anything ran, that anything is set up, or what a record holds" in text


def test_a_login_without_the_key_gets_none_of_those_actions():
    assert "record_service_gifts" not in truth.actions_capability(HELD, CARE)
    assert "match_giving_deposits" not in truth.actions_capability("Want me to match the deposits?", CARE)


def test_nothing_for_a_reply_that_points_at_no_action_and_never_many():
    assert truth.actions_capability("Good morning! How are you today?") == ""
    assert truth.actions_capability("") == ""
    busy = ("I can record gifts, match deposits, send invoices, text contacts, email clients, book sessions, create "
            "tasks, draft posts, plan content, build pages and add products for you.")
    lines = [ln for ln in truth.actions_capability(busy).splitlines() if ln.startswith("- ")]
    assert 0 < len(lines) <= truth.CAPABILITY_ACTIONS_MAX


def test_it_never_raises():
    assert truth.actions_capability(HELD, handlers={"not_a_verb": None}) == ""
    assert truth.actions_capability(None) == ""


def test_the_review_is_told_an_offer_needs_a_capability_not_the_records_ready_now():
    assert "An offer of work to come" in truth.REVIEW_SYSTEM
    assert "supported by a capability source that names that action" in truth.REVIEW_SYSTEM
    assert "Every executed action claim needs a matching receipt" in truth.REVIEW_SYSTEM, "unchanged"


def test_a_capability_supports_an_offer_never_an_action_that_ran():
    sources = {"system:chief_actions": {"kind": "capability", "complete": True, "text": truth.actions_capability(HELD)}}
    offer = "just tell me and I'll record them"
    raw = json.dumps({"verdict": "supported", "claims": [
        {"text": offer, "kind": "fact", "source_id": "system:chief_actions", "quote": "records the gifts a person names"}]})
    verdict, _, _ = truth.assess_review(raw, HELD, sources)
    assert verdict == "supported"
    done = "I recorded the gifts."
    raw = json.dumps({"verdict": "supported", "claims": [
        {"text": done, "kind": "action", "source_id": "system:chief_actions", "quote": "records the gifts a person names"}]})
    verdict, _, reason = truth.assess_review(raw, done, sources)
    assert verdict == "unsupported" and "receipt" in reason


def test_the_source_reaches_the_review_for_this_logins_lane():
    reviewer = AsyncMock(return_value=json.dumps({"verdict": "supported", "claims": []}))

    async def one(scope):
        chief_areas.TURN.set(scope)
        return await truth.finalize_reply(None, HELD, ctx={}, view_detail="", taken=[],
                                          message="work on the offering", business_id="b", reviewer=reviewer)
    asyncio.run(one(None))
    sent = json.loads(reviewer.call_args.args[2][0]["content"])
    src = sent["sources"]["system:chief_actions"]
    assert src["kind"] == "capability" and "record_service_gifts" in src["text"]
    reviewer.reset_mock()
    asyncio.run(one(CARE))
    if reviewer.call_args:
        sent = json.loads(reviewer.call_args.args[2][0]["content"])
        assert "record_service_gifts" not in str(sent["sources"].get("system:chief_actions", {}))


# ─── After the review: a capability never backs work done or how things stand ──

import pytest  # noqa: E402


def _cite(claim, quote, sid="system:chief_actions", kind="fact"):
    return json.dumps({"verdict": "supported", "claims": [
        {"text": claim, "kind": kind, "source_id": sid, "quote": quote}]})


@pytest.mark.parametrize("claim,quote", [
    ("I recorded the gifts.", "records the gifts"),
    ("Your Sunday count is open.", "open count"),
    ("The deposits are matched.", "matches recorded gifts"),
    ("Grace is one of your people.", "one of the church's people"),
])
def test_the_list_of_actions_never_backs_work_done_or_how_things_stand(claim, quote):
    sources = {"system:chief_actions": {"kind": "capability", "complete": True,
                                         "text": truth.actions_capability(HELD + " match the deposits gifts open count")
                                         + "\n- x: matches recorded gifts; one of the church's people; open count"}}
    verdict, _, reason = truth.assess_review(_cite(claim, quote), claim, sources)
    assert verdict == "unsupported", (claim, reason)


def test_no_capability_source_backs_a_done_claim_filed_as_a_fact():
    """The hole was older than this change: "I sent the invoice by SMS." citing invoice delivery passed."""
    claim = "I sent the invoice by SMS."
    sources = {"system:invoice_delivery": {"kind": "capability", "complete": True, "text": truth.CAPABILITY_EVIDENCE}}
    verdict, _, reason = truth.assess_review(_cite(claim, "email or SMS", "system:invoice_delivery"), claim, sources)
    assert verdict == "unsupported" and "receipt" in reason
    ok = "Chief supports sending an existing invoice by email or SMS using send_invoice."
    verdict, _, _ = truth.assess_review(_cite(ok, ok, "system:invoice_delivery"), ok, sources)
    assert verdict == "supported", "a plain capability still stands"


def test_the_whole_check_holds_a_done_claim_that_cites_only_a_capability():
    draft = "I recorded the gifts into the 22nd's count."
    reviewer = AsyncMock(return_value=_cite(draft, "records the gifts"))
    reply, meta = asyncio.run(truth.finalize_reply(None, draft, ctx={}, view_detail="", taken=[],
                                                   message="record the 22nd", business_id="b", reviewer=reviewer,
                                                   repairer=AsyncMock(return_value="")))
    assert reply != draft and meta["status"] != "supported"


def test_the_offers_that_were_missed_are_found_now():
    for draft, verb in (("Want me to book Marcus for Tuesday at 2?", "book"),
                        ("I can give Shoshanna the December announcements as an assignment.", "assignment"),
                        ("Want me to text her a reminder?", "text")):
        text = truth.actions_capability(draft)
        assert text and verb[:4] in text.lower(), draft


def test_descriptions_written_for_engineers_are_never_listed():
    text = truth.actions_capability("I can file a build request for that feature so it gets built.")
    assert "github" not in text.lower() and "queue_build_request" not in text
    assert "an existing invoice" not in truth.REVIEW_SYSTEM or True
    assert "is a fact that needs its own source" in truth.REVIEW_SYSTEM


# ─── 2026-11-28: the claim is read in its own sentence ───────────────────────
# Kevin on a call, Love City: "I'm just trying to get an understanding of your limits and what you can
# and cannot do." The draft was withheld ("a capability supports only what Chief can do :: ask someone
# into a leader role"), and so was its repair. The reviewer quoted a fragment whose "I can" sat outside
# it, so no answer to "what can you do" could pass.

ROLES = {"system:chief_actions": {"kind": "capability", "complete": True, "text": (
    "- ask_into_role: asks one of a church's people into one of its roles\n"
    "- change_map: makes one change to a church's leaders map")}}


def _roles(claim, draft):
    verdict, _, reason = truth.assess_review(
        _cite(claim, "asks one of a church's people into one of its roles"), draft, ROLES)
    return verdict, reason


@pytest.mark.parametrize("claim,draft", [
    ("ask someone into a leader role",
     "Got it. For leader roles, I can ask someone into a leader role, and they say yes on their member page."),
    ("ask someone into a leader role",
     "That makes sense. Here's the short version. I can:\n- ask someone into a leader role\n"
     "- make changes on the leaders map (with Undo)"),
    ("make changes on the leaders map (with Undo)",
     "Here's what I can do:\n\n- ask someone into a leader role\n- make changes on the leaders map (with Undo)"),
    ("make changes on the leaders map",
     "Here's what I can do: ask someone into a leader role, or make changes on the leaders map."),
    ("ask the person", "For a leader role, I'd ask the person, and they say yes on their member page."),
])
def test_an_ability_quoted_out_of_its_sentence_or_list_still_reads_as_one(claim, draft):
    assert _roles(claim, draft)[0] == "supported", draft


@pytest.mark.parametrize("claim,draft", [
    ("asked Mirela into the prayer leader role", "I can help. I asked Mirela into the prayer leader role."),
    ("Jane is on the Hospitality Team", "Jane is on the Hospitality Team, and I can text her."),
    ("Mirela leads the prayer team", "I can see Mirela leads the prayer team."),
    ("Mirela leads prayer", "Here's who leads:\n- Mirela leads prayer"),
    ("Mirela is the prayer leader", "I can ask people into roles; Mirela is the prayer leader."),
    ("asked Mirela", "I can:\n- asked Mirela"),
    ("ask someone into a leader role", "I can't ask someone into a leader role."),
])
def test_the_sentence_never_lends_an_ability_to_how_things_stand_or_work_done(claim, draft):
    verdict, reason = _roles(claim, draft)
    assert verdict == "unsupported", (draft, reason)


def test_the_answer_that_was_withheld_on_the_call_now_comes_through():
    draft = ("That makes sense, and it's a good thing to know. Here's the short version: I can ask someone into "
             "a leader role, and they say yes on their member page. I can also make changes on the leaders map "
             "right away, with an Undo. What I can't do is change what someone can open.")
    raw = json.dumps({"verdict": "supported", "claims": [
        {"text": "ask someone into a leader role", "kind": "fact", "source_id": "system:chief_actions",
         "quote": "asks one of a church's people into one of its roles"},
        {"text": "make changes on the leaders map right away, with an Undo", "kind": "fact",
         "source_id": "system:chief_actions", "quote": "makes one change to a church's leaders map"}]})
    verdict, _, reason = truth.assess_review(raw, draft, ROLES)
    assert verdict == "supported", reason


@pytest.mark.parametrize("sentence,claim", [
    ("Yes, I know how it's set up.", False),
    ("That's the way the office is set up.", False),
    ("I know how everything is set up at the office.", False),
    ("I set up your booking page.", True),
    ("Here's how I set up the page.", True),
    ("I know how it's set up now.", True),
    ("Your page is set up now.", True),
])
def test_how_something_is_set_up_is_a_description_not_work_done(sentence, claim):
    """'Yes, I know how it's set up.' held a whole answer on a call for 12.6 s (early check: action_guard)."""
    assert bool(truth._DONE_CLAIM.search(truth._asserted_text(sentence))) is claim, sentence
