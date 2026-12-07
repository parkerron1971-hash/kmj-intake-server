"""The old-copies file looks for exactly what the code wrote (supabase/APPLY-2026-12-07-owner-suggestion-old-copies.sql).

The file rewords old copies of the owner's own rule suggestions, and can't be undone, so it may only look at the kinds of
rows that held copies, and find a suggestion by the same text the nightly pass files it with. These hold the file to the
code: the spec line, the subject's curly quotes, the notification types and dedup keys, the activity kinds, and the 120
characters a title or label was cut at. Its behaviour on rows is __tests__/owner_suggestion_old_copies_db.mjs.
"""
from __future__ import annotations

import inspect
import os
import re

import action_proposals as ap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL = open(os.path.join(ROOT, "supabase", "APPLY-2026-12-07-owner-suggestion-old-copies.sql"), encoding="utf-8").read()
CODE = "\n".join(line for line in SQL.splitlines() if not line.lstrip().startswith("--"))


def test_it_finds_a_suggestion_by_the_text_the_nightly_pass_files():
    import chief_brain_pass
    body = ap.spec_to_body({"action": {"type": "adopt_business_rule", "statement": "A made-up rule.", "polarity": "do"},
                            "actor": chief_brain_pass.ACTOR, "surface": "reflection"})
    [pattern] = set(re.findall(r"body like '%(.+?)%'", CODE))
    assert pattern in body and f"'{ap.CHANNEL}'" in CODE and f"'{ap.ACTION_TYPE}'" in CODE
    assert re.search(r'action_proposals\.file\(bid, action, actor=ACTOR, surface="reflection"',
                     inspect.getsource(chief_brain_pass))
    # The rule's own words sit after the subject's opening curly quote.
    subject = ap.describe({"type": "adopt_business_rule", "statement": "A made-up rule.", "polarity": "do"})
    assert subject.endswith("“A made-up rule.”") and "substring(subj from '“(.*)$'), '”'" in CODE


def test_it_looks_only_at_the_kinds_of_rows_that_held_copies():
    import notification_engine
    import proposal_life
    briefs = {"morning_brief", "midday_ping", "evening_summary"}
    src = inspect.getsource(notification_engine)
    assert all(f'"type": "{t}"' in src for t in briefs)
    life = inspect.getsource(proposal_life)
    assert 'f"needs_hand:{bid}"' in life and 'f"proposal_expired:{qid}"' in life
    assert "n.type in ('morning_brief', 'midday_ping', 'evening_summary')" in CODE
    assert "like 'needs\\_hand:%'" in CODE and "like 'proposal\\_expired:%'" in CODE
    assert ("a.action_type in ('proposal_expired', 'approve_draft', 'dismiss_draft', 'edit_draft', 'save_draft', "
            "'rewrite_draft')") in CODE
    assert "i.evidence->>'kind' = 'weekly_briefing'" in CODE
    # Only those three tables change; History never.
    assert set(re.findall(r"update\s+public\.(\w+)", CODE, re.I)) == {"chief_notifications", "chief_activity", "insights"}
    assert "audit_log" not in CODE


def test_cut_off_means_exactly_the_120_characters_the_code_cut_at():
    life = inspect.getsource(proposal_life_module())
    assert '"label": f"Let go unapproved: {subject}"[:120]' in life and '"title": f"I let this go: {subject}"[:120]' in life
    assert "str(label)[:120]" in inspect.getsource(__import__("chief_of_staff")._log_chief_activity)
    assert CODE.count("length(t) = cut_at") == 2
    assert CODE.count("pg_temp.owner_suggestion_reworded(a.label, s.subjects, 120)") == 2
    assert CODE.count("case when k.kind = 'expiry' then 120 end") == 2


def test_it_cannot_change_anything_by_accident():
    assert "CAN'T BE UNDONE" in SQL
    assert "set local statement_timeout = '30s'" in CODE and "set local lock_timeout = '5s'" in CODE
    for n in ("expected_notifications", "expected_activity", "expected_briefings"):
        assert re.search(rf"{n}\s+int := null;", CODE)
    assert "status is distinct from 'approved'" in CODE        # an approved rule is every login's already
    assert "q.created_at <= n.created_at" in CODE              # only suggestions made before the row
    assert "from pg_trigger" in SQL.split("═══ Part 1")[0]      # the triggers are listed first


def proposal_life_module():
    import proposal_life
    return proposal_life
