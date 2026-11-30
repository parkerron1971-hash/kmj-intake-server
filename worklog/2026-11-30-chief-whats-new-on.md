---
title: Chief's What's New list is on for everyone by default
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI: "turn CHIEF_WHATS_NEW on for every church"; KAI: make the default `on` in code and check Railway does not set it.'
status: PR open, merge on green (Kevin's yes, 2026-11-30)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The screens' list (FE whatsNew.ts) still accepts only the sunday_hub tag, and Mission Control's editor has no field for it: the next update for a feature that is still owner-only must be tagged in the table by hand until that is fixed."
  - "After the deploy, watch `[chief whats new] block not built`, the snapshot's cache writes on the hour, and `review evidence: dropped`."
decisions:
  - "The code default is on, as CHIEF_FLOW's is owner: no Railway step. Checked first, read-only: neither kmj-intake-server nor kmj-intake-worker sets CHIEF_WHATS_NEW."
  - "A value that is none of off, owner, on still reads as owner: a typo is never everyone."
  - "A Monday, not a Thursday: Kevin said yes to this one today."
related: [2026-11-28-chief-whats-new-feed.md, 2026-11-29-chief-whats-new-switches.md]
---
The truth item the M-9 review held this for is in (#2159: an update names the switch it waits on, and a
business hears only of what is on there; the five tagged rows were checked read-only on 11-29, and the
list was built for two churches with the switch treated as on). So `chief_whats_new.mode()` now reads on
when the variable is unset. Rollback: `CHIEF_WHATS_NEW=owner` (or `off`) on both services.

Checks: `__tests__/test_chief_whats_new.py` (18) and the 60 test files that build Chief's prompt or touch
the list (1,650 passed, two workers).

Chief impact: prompt updated for every business (the What's New block at the end of the state snapshot);
no new verb.
