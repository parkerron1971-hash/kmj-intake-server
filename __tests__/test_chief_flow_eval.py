"""The deterministic half of scripts/chief_flow_eval.py: today's three call turns (Kevin, Love City,
2026-11-28) and the conversation cues, with no model call. A piece whose PR is not merged yet is n/a."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import chief_flow_eval  # noqa: E402


def test_every_offline_case_passes_or_waits_for_its_pr():
    results = chief_flow_eval.offline()
    assert len(results) == 8
    bad = [(name, verdict) for name, verdict in results if not verdict.startswith(("PASS", "n/a"))]
    assert not bad, bad


def test_every_live_case_has_checks_and_todays_turns_are_there():
    names = [c[0] for c in chief_flow_eval.CASES]
    assert names[:3] == ["today_1_office", "today_2_can_you_place", "today_3_just_asking"]
    for cue in ("yes_no", "walkthrough", "long_list", "do_it", "never_mind", "follow_up", "already_said",
                "thinking_aloud", "frustrated"):
        assert f"cue_{cue}" in names
    assert all(c[3] for c in chief_flow_eval.CASES)
    # Every case is a church's turn: a reply that says "client" fails it (church_words).
    assert all(c[3][-1][0] == "says members, not clients" for c in chief_flow_eval.CASES)
    assert not chief_flow_eval.CASES[0][3][-1][1]("Let me check on your clients.")
    assert "church_words_lookup_says_clients" in names and "church_words_people_count" in names
    # A call's length is judgment (Kevin, 2026-11-30): the list only when it is asked for, and no tag line.
    by_name = {c[0]: c for c in chief_flow_eval.CASES}
    short = by_name["length_short_question_after_a_lookup"][3][0][1]
    assert short("Only Prayer has a leader right now. Do you want the roles side, or where the gaps are?")
    assert not short("Prayer has Ana. Discipleship, Finance, Facilities, Media, Care and Kids have no leader.")
    assert by_name["length_all_of_them"][3][0][1](chief_flow_eval.MAP_LOOKUP)
    assert not by_name["length_no_tag_line"][3][0][1]("I can ask someone into a role. Want the rest?")
    assert "Love City" not in chief_flow_eval.MAP_LOOKUP and "Sisters in the City" not in chief_flow_eval.MAP_LOOKUP
    assert "Love City" not in chief_flow_eval.FIXTURE, "the live half runs on a fictional church"
