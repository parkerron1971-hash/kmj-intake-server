"""The early sentence check gets the list of actions, for a sentence that only says what Chief can do.

Kevin's call at Love City, 2026-11-28 (request fc8e176a): "For a leader role, I can ask the person." was
not_supported early, because the list of actions (system:chief_actions) was only ever given to the full
review. The rest of the spoken answer waited about 4-5 s for it. The early check reviews a WHOLE sentence
as one claim, so the list may back it only when nothing in it is about the records: a name, a figure, how
things stand, or work done would be said before anything could take it back.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import chief_truth as truth  # noqa: E402

MESSAGE = "Are you able to, if I was to request, put someone in position based on my request?"


def _early(monkeypatch, sentence, sources=None):
    """Run the early check with a reviewer that cites the list of actions whenever it is offered one."""
    seen = []

    async def reviewer(client, system, messages, **kwargs):
        payload = json.loads(messages[0]["content"])
        seen.append(payload)
        cap = payload["sources"].get("system:chief_actions")
        if not cap:
            return json.dumps({"supported": False, "source_id": "", "quote": ""})
        line = next(ln for ln in cap["text"].splitlines() if ln.startswith("- "))
        return json.dumps({"supported": True, "source_id": "system:chief_actions",
                           "quote": line.split(": ", 1)[1][:40]})

    monkeypatch.setattr(truth, "review_reply", reviewer)
    ok = asyncio.run(truth.review_stream_prefix(None, sentence, sources=sources or {}, message=MESSAGE,
                                                business_id=None))
    offered = bool(seen) and "system:chief_actions" in seen[0]["sources"]
    return ok, offered


@pytest.mark.parametrize("sentence", [
    "Yes, with a couple of limits on what put in position means. For a leader role, I can ask the person.",
    "I can ask someone into a leader role, and they say yes on their member page.",
    "Want me to ask someone into the prayer leader role?",
])
def test_a_sentence_that_only_says_what_chief_can_do_streams_early(monkeypatch, sentence):
    ok, offered = _early(monkeypatch, sentence)
    assert offered and ok, sentence


@pytest.mark.parametrize("sentence", [
    "Minnie leads the prayer team, and I can ask her to lead Sunday too.",
    "Your Sunday count is open, so I can record the gifts.",
    "The prayer team has no leader, and I can ask someone.",
    "You have 3 open spots, and I can fill them.",
])
def test_the_list_is_never_offered_for_a_sentence_about_the_records(monkeypatch, sentence):
    ok, offered = _early(monkeypatch, sentence)
    assert not offered and not ok, sentence


def test_work_done_never_reaches_the_reviewer(monkeypatch):
    ok, offered = _early(monkeypatch, "I asked Minnie into the role.")
    assert not ok and not offered


def test_a_list_already_in_the_sources_still_backs_only_an_offer(monkeypatch):
    """Whoever supplies it, the code decides: the reviewer's citation cannot lend "I can" to a fact."""
    cap = {"kind": "capability", "complete": True,
           "text": "- ask_into_role: asks one of a church's people into one of its roles"}
    sentence = "Minnie leads the prayer team, and I can ask her to lead Sunday too."
    ok, _ = _early(monkeypatch, sentence, sources={"system:chief_actions": cap})
    assert not ok
    assert not truth._offer_only(sentence)
    assert truth._offer_only("For a leader role, I can ask the person.")


def test_the_early_reviewer_is_told_what_the_list_can_back():
    assert "A capability source (system:chief_actions) supports only a sentence about what Chief can" \
        in truth.STREAM_PREFIX_REVIEW_SYSTEM
    assert "Completed actions" in truth.STREAM_PREFIX_REVIEW_SYSTEM, "unchanged"
