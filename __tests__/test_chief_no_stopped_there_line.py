"""The "I couldn't confirm the rest of that from your records, so I stopped there." line is gone.

Kevin's fifth call (2026-11-30): the greeters answer ended on it. Of such lines he had already said it
"sounds bad, seems like Chief is broken". When the rest of an answer is withheld after its start was said,
the reply ends on what was said. One case keeps a line, because silence there would read as done: the person
asked for work and no action ran.
"""
import pathlib

import pytest

import chief_of_staff as chief
import chief_truth as truth

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAID = "I couldn't confirm who leads the greeters. The leaders lookup came back cut off before it reached that part. "


@pytest.mark.parametrize("final", ["", "  ", truth.NO_ACTION_REPLY, truth.UNVERIFIED_REPLY,
                                   truth.QUESTION_WITHHELD_REPLY, "I could not verify the explanation. Please "
                                   "check the results shown."])
def test_a_withheld_rest_ends_on_what_was_said(final):
    out = chief._stitch_after_stream(SAID, final)
    assert out == SAID.rstrip()
    assert "stopped there" not in out and "couldn't confirm the rest" not in out


def test_the_greeters_answer_from_the_call_now_ends_where_it_was_said():
    # What the fifth call's turn 6 would put on file: the two said sentences, and nothing after them.
    out = chief._stitch_after_stream(SAID, truth.QUESTION_WITHHELD_REPLY)
    assert out.endswith("before it reached that part.")


def test_asked_for_work_and_nothing_ran_is_said_plainly():
    out = chief._stitch_after_stream("Sure. ", truth.NO_ACTION_REPLY, asked_for_work=True)
    assert out == "Sure.\n\n" + chief.NOT_DONE_YET
    assert "couldn't" not in out and "try again" not in out


def test_the_plain_line_is_only_for_work_that_did_not_run():
    # A question turn: nothing to say about work.
    assert chief._stitch_after_stream("Sure. ", truth.NO_ACTION_REPLY) == "Sure."
    # Asked for work, but the withheld line is not the "no action ran" one: nothing is claimed either way.
    for final in ("", truth.UNVERIFIED_REPLY, truth.QUESTION_WITHHELD_REPLY):
        assert chief._stitch_after_stream("Sure. ", final, asked_for_work=True) == "Sure."


def test_the_headline_join_passes_it_through():
    head = "Maria Lopez still owes $400 on INV-2026-031. "
    assert chief._stitch_after_headline(head, head, truth.NO_ACTION_REPLY) == head.strip()
    assert chief._stitch_after_headline(head, head, truth.NO_ACTION_REPLY, asked_for_work=True) == (
        head.strip() + "\n\n" + chief.NOT_DONE_YET)
    streamed = head + "It is 5 days past due. "
    out = chief._stitch_after_headline(head, streamed, truth.NO_ACTION_REPLY, asked_for_work=True)
    assert out.endswith(chief.NOT_DONE_YET) and out.count("It is 5 days past due.") == 1


def test_a_real_continuation_is_untouched():
    assert chief._stitch_after_stream("Here's the arc. ", "Here's the arc. Step two is pricing.") == (
        "Here's the arc. Step two is pricing.")
    assert chief._stitch_after_stream("Here's the arc. ", "Here's the arc. Step two is pricing.",
                                      asked_for_work=True) == "Here's the arc. Step two is pricing."


def test_the_line_is_in_no_server_file():
    """Everywhere: no module can say it. Tests and work logs may still quote it."""
    hits = []
    for path in ROOT.glob("*.py"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "so I stopped there" in text or "couldn't confirm the rest of that" in text:
            hits.append(path.name)
    assert not hits, hits
