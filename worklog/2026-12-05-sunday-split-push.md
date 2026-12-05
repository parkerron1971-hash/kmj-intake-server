---
title: Push for every church, Sunday plans and Church Savvy runs (SUNDAY_SPLIT, M-16)
date: 2026-12-05
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s word: Kevin pressed "Push for every church" on SUNDAY_SPLIT in Mission Control, and the Claude Code Action that should have opened the push PR failed (run 47520746217). Make the push PR by hand, merge it on green, confirm the deploy, and say why the Action failed'
status: shipped
prs: [kmj-intake-server#PRNUM]
migrations: []
left_undone:
  - "The Claude Code Action (claude.yml) is not fixed: its build step stopped before any model call. Re-run it once with show_full_output: true to read the refusal; if the CLAUDE_CODE_OAUTH_TOKEN secret (set 2026-07-12) is refused, Kevin re-makes it with claude setup-token and replaces the secret"
  - "Check one church that isn't Love City after the deploy: /worship/status says sunday_split: true there"
decisions:
  - "Straight from off to on: SUNDAY_SPLIT was never set on Railway (checked both services), so it never ran at owner. The M-16 plan was one launch for every church, built dark, and Kevin decided to push"
  - "The review's three must-fixes landed first: one copy of the plan (FE #1798, BE #2269), the held change at the true next item (FE #1799), office buttons never reload a running booth (FE #1800); should-fixes 5-7 (FE #1801) and decision 8 (FE #1802) too"
  - "SUNDAY_HUB, the one thing it needs, is on by code default and on both Railway services"
  - "feature_switches.json needs no change: intent is already every_church, and owner_since stays empty because it never went to Love City only"
  - "The app has no copy of the default (it draws the split only when /worship/status says sunday_split: true), and its What's New entry (FE #1796) already waits on needs: 'sunday_split', so no front-end PR"
  - "The Sunday chapter now says the Sunday tab plans and Church Savvy runs; it is live-media's chapter, kept to that paragraph and the covers line"
---
# Push for every church: Sunday plans, Church Savvy runs (M-16)

**Kevin asked (through KAI):** he pressed "Push for every church" on SUNDAY_SPLIT. The GitHub Action that turns
that issue (#2277) into the push PR failed, so this PR is the push, made by hand the way pushes look in this repo.

**Built:**
- `sunday_split.DEFAULT` `off` → `on`, and its comment says Railway (`owner` or `off`, both services) is the rollback.
- `conftest.py` keeps the suite at `off`, as it was written; `test_sunday_split.test_the_switch` pins that unset is
  now on.
- `.env.example`: a SUNDAY_SPLIT entry (on when unset, owner or off rolls it back, needs SUNDAY_HUB).
- `guidebook/church/sunday.md`: what the Sunday tab plans and what Church Savvy runs, in the What's New entry's words;
  `checked:` moved to 2026-12-05 (the 12-04 entry pointing at it had made it stale).

**Why the Action failed:** the build step ran Claude Code for 468 ms, made no model call (no tokens, $0) and
reported `is_error: true`. The workflow hides the output, so the message isn't in the log. A stop before any call is
most likely a refused sign-in: the OAuth token secret (set 2026-07-12) wasn't accepted, or the plan's usage limit
was reached at that moment. This was the first of the workflow's 87 runs (since 2026-07-13) that wasn't skipped by
its `@claude` filter, so the Action had never completed a build in this form.
