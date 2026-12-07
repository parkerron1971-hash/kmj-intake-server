---
title: Chief's today is the business's today, and a reminder's time is written on the business's own clock
date: 2026-12-01
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his eighth test call: go with the next fixes in order. The third: give the turn today''s date on the church''s own clock.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A repeating scheduled action still repeats at the same UTC hour, so it moves an hour when the clocks change. Not touched."
  - "Other verbs that take a time of their own (a post's `when`, a booking) were not looked at; only schedule_action's run_at changed."
  - "The time block now reads the business's time zone once every ten minutes a server (one small read, sometimes two). Not measured on a call; it runs beside the other reads."
decisions:
  - "The fault was wider than what he heard. Told the date in UTC, \"remind me tomorrow morning at 9\", asked on a Monday evening, was scheduled for Wednesday in 2 of 3 runs on the real prompt."
  - "Giving Chief the right date and leaving it to convert to UTC was not enough: it then said the sum out loud (\"9 AM on your clock is 14:00 UTC\") 3 of 3 times, whatever the wording. So Chief no longer converts. A run_at written plainly is on the business's own clock and the scheduler places it; one written with a Z or an offset is that exact moment, as before."
  - "A plain time is never placed on a guessed clock: if the business's time zone can't be read, nothing is scheduled and the reply says so."
  - "The clock is the one the rest of the system uses (business_marketing.business_tz), the same one the answer check's own calendar was already on."
related: [2026-11-30-chief-call-receipt-spoken.md, 2026-11-30-chief-call-hold-says-and-runs.md]
---
Kevin's eighth test call (2026-12-01, 01:43 UTC): 8:43 PM on Monday, November 30, in Michigan. Asked when the
Sunday after this one is, Chief said "December 13" (right) and "Today is Tuesday, December 1" (wrong). The
turn's time block read "Today is Tuesday, 2026-12-01 (UTC)" and nothing else, so every evening Chief's
"today" was tomorrow.

## What changed

- `chief_of_staff._get_time_context`: today's date, weekday and time on the business's own clock, with the
  clock's name; the morning, evening, Monday and Friday hints follow that clock; no UTC. A clock that can't
  be read is said as UTC, plainly.
- `chief_strategy_actions.run_at_moment` (new), used by `handle_schedule_action` and by the hold's wording
  (`chief_hold_words`): a plainly written run_at is on the business's own clock.
- `chief_prompt.py`: the scheduling rule and its two examples (no Z; "never convert it").
- `scripts/chief_call_live_turn.py`: a candidate file may edit the time block.

## Proof

On the call's own prompt and model for Kevin's church, at 9 PM Monday on its clock, three runs each
(nothing was run; the script refuses writes):

| Asked | Before | After |
|---|---|---|
| "What's today's date?" | "Tuesday, December 1st" 3 of 3 | "Monday, November 30" 3 of 3 |
| "When is the Sunday after this one?" | December 13, with "Today is Tuesday, December 1" 3 of 3 | December 13, with "Today is Monday, November 30" 3 of 3 |
| "Remind me tomorrow morning at 9 to call the plumber." | scheduled for **Wednesday** 9 AM 2 of 3, Tuesday 1 of 3 | Tuesday 9 AM 3 of 3 |
| "Text me Thursday at 2 that the plumber is coming." | (not run) | Thursday 2 PM 3 of 3 |
| "UTC" said aloud on the reminder | 0 of 3 | 0 of 3 (with the date corrected and the sum left to Chief it was 3 of 3) |

Tests: `__tests__/test_chief_today_on_the_business_clock.py` (21). The 103 test files around scheduling, the
time block and the manual pass (2,894 tests).

Rollback: revert this PR. No migration, no switch.
