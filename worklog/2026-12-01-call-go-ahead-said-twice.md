---
title: "On a call, \"Go ahead. Go ahead.\" is a go-ahead: Elevation of Grace's text was held four times"
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI: "Elevation of Grace doesn''t seem to work right with sending texts out." Then: the problem is texting THROUGH CHIEF there.'
status: PR open, merge on green with Kevin's confirm
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A long spoken turn with a question in it (\"That sounds great. Go ahead and send it out. ... Isn't it going already?\") still does not count as a go-ahead. That is on purpose: a question never confirms, and over 40 characters is a fresh request."
  - "Background speech reached Chief as turns on the call (a line in Chinese, \"Nobody uses this computer but me, honey\"). Each was answered with the same hold. Not looked into here; chief_call_turns is the place."
decisions:
  - "Not a texting fault. The church's own number is active, its registration was sent and is with the phone companies, and both texts sent today were delivered."
  - "Not the #2199 fact-sheet fault either: Chief never said the church can't text. It wrote the right text and held it for a spoken yes, which is the rule on a call."
  - "The fix is the go-ahead grammar only: every go-ahead phrase is taken out (whole words), and what is left must still be only fillers. No new yes-words except \"send it out\" / \"send that out\" / \"send them out\"."
related: [2026-11-30-chief-text-me.md, 2026-12-01-texting-form-plain-errors.md]
---
## What happened (2026-12-01, UTC; the church is on Eastern time)

Elevation of Grace (business ed756afb…). Read from `sms_numbers`, `texting_registrations`, `sms_messages`,
`chief_conversations` and `model_route_log`, read-only.

- 19:00 a text typed in the Text room ("hello") went out and was **delivered** (from the shared line: the
  church's own number came eight minutes later).
- 19:08 the church got its own number (active, on the messaging service). 19:10 its registration was sent
  (`brand_pending`).
- 19:28 and 19:35, typed: "Help me write a text to" a member, by name. Chief drafted.
- 19:40 to 19:45, **on a call**: "I want it to go out right now", then "That sounds great. Go ahead and send
  it out ... Isn't it going already?", then **"Go ahead. Go ahead."** Chief answered each with "Before I text
  that contact ..., I need your spoken go-ahead — nothing has run yet." The router had marked the 19:42:44
  turn `kind=confirm`; the hold's own check said no.
- 19:48, typed on the desktop: "can you send that text out". Sent and **delivered**.

## Why

`chief_of_staff._is_voice_confirmation` took ONE phrase out of the message and asked whether the rest was
fillers. In "go ahead go ahead" the rest is "go ahead", so it was not a go-ahead. "Yes, go ahead, send it"
failed the same way. A typed turn needs no spoken yes, which is why the desktop turn sent.

## What changed

- `chief_of_staff.py`: every go-ahead phrase is taken out, longest first and whole words only; there must be
  at least one, and what is left must be only fillers. The phrases are put in the same shape as the words,
  so "That's approved." now matches too. Added "send it out", "send that out", "send them out".
- `__tests__/test_voice_confirmation.py`: the repeats and pairs count; a repeated bare yes, "don't send it",
  "go ahead and cancel it", "send it out tomorrow", "redo it" and a question still do not.

Tests run: `test_voice_confirmation.py`, `test_chief_builds.py`, `test_chief_call_hold_says_and_runs.py`,
`test_chief_go_ahead_releases_a_hold.py`, `test_chief_said_again.py`, `test_lane_wallet.py`,
`test_chief_context_keep.py` (201 passed).

Rollback: revert this PR. No migration, no switch.
