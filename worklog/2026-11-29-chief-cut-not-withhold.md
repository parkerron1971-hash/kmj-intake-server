---
title: The answer check cuts the one sentence the list of actions can't back, never the whole answer
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, after Kevin''s second test call ("the first question was wrong"): fix 1 of kai/reviews/chief-test-call-2.md, "Cut, don''t withhold."'
status: PR open; merge when green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["fix 2 (a negation isn't work done), fix 3 (the opener knows the flow on the first turn) and fix 6 (log the refused sentence) are their own PRs", "the call answer's length (fix 4) waits for a cross-review"]
decisions: ["'a capability supports only what Chief can do' joins _TRIMMABLE: its sentence is cut and the rest re-checked against the same review, no new model call", "a sentence after Chief's own 'I can' that names nobody and states no record, figure (digits or words), absence, past or done work is backed by the list of actions (_follows_an_offer); a capitalised plain opener ('Anything', 'Money') isn't a name", "a done-claim on a turn that wrote nothing is still withheld, never cut into a pass"]
related: [2026-11-28-chief-flow-short-opener.md, 2026-11-28-chief-early-check-knows-what-chief-can-do.md, 2026-11-27-answer-check-knows-what-chief-can-do.md]
---
Kevin asked "What can you do with roles and leaders?" twice on 11-29 (02:53 UTC). Both answers were
withheld after about 20 s over one true sentence each: "They get an email explaining the role and say yes on
their member page." and "Anything involving money levels or the board's yes stays with you alone." Both are
in the list of actions. `chief_truth._follows_an_offer` backs such a sentence, and `_TRIMMABLE` cuts what the
rule still can't back. Checks: `__tests__/test_chief_capability_follow_on.py` (17) plus the answer-check suites
(447 passed).
