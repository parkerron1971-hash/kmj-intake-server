---
title: A negation isn't work done ("nothing is being changed")
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, after Kevin''s second test call: fix 2 of kai/reviews/chief-test-call-2.md, "A negation isn''t work done."'
status: PR open; merge when green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["fixes 1, 3 and 6 are their own PRs"]
decisions: ["chief_truth._says_done reads each clause: one that says something did NOT happen (is_non_execution_claim) is not work done; any other clause with a done verb still is", "a negation cited against the list of actions on a turn that wrote nothing, with no figure or record in it, is the turn's own state (turn:execution), as for an action claim", "the early sentence check's action_guard reads the same way", "the negation list knows changed, moved, removed, added, asked, touched, set up, turned on/off"]
related: [2026-11-29-chief-cut-not-withhold.md, 2026-11-28-chief-early-check-knows-what-chief-can-do.md]
---
On Kevin's second call (11-29, b4470041), the repair of his withheld "What can you do with roles and
leaders?" was rejected: "action claim without a write receipt :: nothing is being changed". `_DONE_CLAIM`
read "changed" whatever came before it. Checks: `__tests__/test_chief_negation_not_done.py` (19) plus the
answer-check suites (456 passed).
