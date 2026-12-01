---
title: No rewrite is asked of the model after a held or failed action
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "Drop the wasted second model call after a held or failed action."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "On the two reminder turns of call 7 the model took about 5 s to begin writing. Not looked into here; this PR removes only the call whose words were thrown away."
  - "A turn whose actions were all work orders also has its rewrite replaced by the jobs' own sentences. That rewrite is still asked for; not touched."
decisions:
  - "The skip is inside _compose_post_action_reply, after the invoice and plan readouts and the substitution check, so everything those do first still happens. Only the model call is gone."
  - "It applies to typed chat as well as calls: the receipts' report replaced the rewrite on every surface, so the call was wasted on every surface."
  - "Two existing tests pinned that the model was asked (test_chief_reply_truth, test_chief_internal_guidance). They now pin what goes out, and that the model is not asked."
related: [2026-11-30-chief-call-hold-says-and-runs.md, 2026-11-30-chief-call-receipt-spoken.md]
---
Kevin's seventh test call (2026-11-30). On the two turns where an action was held for his spoken yes and on
the turn where the ask to serve failed, the turn asked the model to rewrite its reply, waited for it, and
then said the receipts' own report instead. `chief_truth._finalize_reply` always does that when any action
failed or was held ("a deterministic failure report always wins"), so the rewrite was never said.

## What changed

`chief_of_staff._compose_post_action_reply` returns the receipts' report straight away when any action
failed or was held. The model is not called.

## Proof

Call 7's server log, the model call marked `auxiliary` on each of those turns:

| Turn | What happened | The wasted call | Its words |
|---|---|---|---|
| 2 | reminder held for a yes | 1.6 s | not used |
| 4 | ask to serve held for a yes | 1.2 s | not used |
| 5 | ask to serve failed | 2.1 s | not used |

With this change, the same held and failed receipts through the composer and the finalizer: 0 model calls
(was 1), and what goes out is word for word what went out before (`__tests__/test_chief_no_wasted_rewrite.py`
checks both).

Tests: `__tests__/test_chief_no_wasted_rewrite.py` (6). The 24 test files around the rewrite and the
receipts' report pass (520 tests).

Rollback: revert this PR. No migration, no switch.
