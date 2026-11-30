---
title: The answer check knows today's date and the Sundays ahead
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, after Kevin''s fifth test call: "1. The check knows today''s date and the next few Sundays as facts." Small PRs, each proven before and after, CHIEF_FLOW still owner-only.'
status: PR open, merge on green (Kevin's yes through KAI)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Only Sundays have names ('this Sunday', 'the Sunday after this one'), plus today, tomorrow and yesterday. 'Next Friday' and 'next Sunday' are not held to the calendar by code ('next Sunday' means two different days to different people); the reviewer can still cite the calendar's line for them."
  - "A date said on its own ('That's Sunday, December 13th.') is not said early by this rule: nothing in the sentence says which day it answers. It goes to the ordinary check, which now has the calendar to cite."
  - "On a call, the bigger change (the check blocks only a claim of work done) is the next PR; this one also fixes typed chat."
decisions:
  - "The calendar is a fact the server states with no model (`calendar_facts`): today, tomorrow, yesterday, this Sunday, the three after it, last Sunday, and the next 21 days, in the business's own timezone, from the same clock the turn already uses."
  - "A date is never proved by finding its number. A calendar holds every number from 1 to 31, so matched like a record it would 'prove' 'It takes 13 steps.' and a wrong date alike. The instant lane does not read it as a record; `date_verdict` works the date out and compares."
  - "A wrong date fails in all three places (said early, the early model check, the full review), whatever the reviewer cited. I measured it: 'The Sunday after this one is December 14.' was held and cut in 2 of 2 live runs."
  - "A right date overrules the reviewer's 'no record says that' only when the claim says nothing else. 'Nobody is serving this Sunday, December 6' still needs its record."
  - "A weekday is held only beside a named day ('Tomorrow is Wednesday, December 1' fails). A date on its own may be a record from another year: an existing test ('Wednesday, September 24', a 2025 record) caught my first version failing it."
  - "No calendar when the context has no business (five existing tests build evidence from an empty context)."
related: [2026-11-30-chief-ability-not-receipt.md, 2026-11-30-chief-no-stopped-there-line.md]
---
Kevin's fifth call (2026-11-30, a Monday; kai/reviews/chief-progress.md). "When is the Sunday after this
one?" was asked twice. Chief wrote "December 13" both times. Both checks cut it both times: no record says
"December 13". He heard no date the first time, and only "the 13th" in passing the second.

Before and after: the two answers as Chief wrote them, through the real checks (the early sentence check,
then the full review with its cuts), on Love City's saved evidence and the call's own conversation. Two live
runs a side, about 60 cents in all.

| | main | This PR |
|---|---|---|
| The right date reaches him, of 4 | 0 | 4 |
| Its sentence is said at once, of 4 | 0 (held every time) | 4 |
| A wrong date ("December 14") let through, of 2 | 0 | 0 |

On main, turn 12 came out as "I haven't checked whether anyone is serving that week yet." and turn 13 was
withheld whole. Here both come out as written.

What changed, all in `chief_truth.py`:

1. `calendar_facts` and the `system:calendar` source, added last in `evidence_for_review` so the budget
   keeps it. It is per-message, so it rides outside the cached records.
2. `date_verdict(sentence, today)`: True when a named day and its date agree, False when they do not, None
   when there is nothing to hold.
3. The instant lane (`_SentenceProver.prove`, typed chat's review-skip lane too): a right date that says
   nothing else is said at once; a wrong one never is. `_fast_evidence` keeps the calendar out of
   number matching.
4. The early model check refuses a wrong date before asking (`date_mismatch`).
5. `assess_review`: a wrong date is `date does not match the calendar` (cut like one bad figure); a right
   date that is only a date is supported from the calendar even when the reviewer gave it a gap.
6. `REVIEW_SYSTEM`: two lines telling the reviewer the calendar is there to cite.

Tests: `__tests__/test_chief_check_knows_the_date.py` (45). The answer-check and stream test files with
it: 4,118 passed. The offline flow eval passes.

Rollback: revert this PR. No switch, no migration. CHIEF_FLOW is still owner-only.
