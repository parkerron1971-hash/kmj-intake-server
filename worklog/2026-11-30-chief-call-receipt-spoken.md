---
title: On a call a sentence the receipt covers stands, and a receipt is said in plain words on the church's own clock
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "A sentence the receipt covers stands, and the receipt is spoken in plain words with LOCAL time (never raw)."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A true sentence in which the words find no claim (\"The reminder is set for Tuesday morning.\") is still the judge's to decide. With the plain receipt in front of it the judge did not list one in six runs; not proven beyond that."
  - "Only schedule_action writes its own plain sentence (say). Other receipts are still label and result joined; none of them carries a raw timestamp that I found."
  - "The hold line (\"Before I schedule action I need your spoken go-ahead\") is the next PR."
decisions:
  - "The judge's word alone no longer cuts a sentence the turn's own receipt covers. Covers means three things read from the words and the receipt with no model: the words find a claim and one receipt is of every kind it claims; the sentence and that receipt share a word that names the thing; and the sentence names nobody the receipts don't."
  - "Something scheduled for later is a change that was made. It never covers a message sent or money moved, so \"I sent the reminder text to your phone\" beside a scheduled reminder is still cut. Tried with the real judge three times: cut three times."
  - "The time is said on the business's own clock (the zone the rest of the system uses). When that can't be read it is said in words and says it is UTC, never a guessed clock."
  - "On a call a failed action is no longer followed by \"Check the actions panel below for full details\": there is no panel on a call."
related: [2026-11-30-chief-text-me.md, 2026-11-30-chief-call-greeting-once.md]
---
Kevin's seventh test call (2026-11-30). He said "go ahead", the reminder was scheduled, and Chief wrote four
true sentences, the third of them "It will arrive Tuesday at 8:00 AM, two hours before the staff meeting at
10." The call-only check cut them on the small judge's word and he heard the stored receipt in their place:

> Scheduled: Reminder: staff meeting Tuesday at 10 (2026-12-01 13:00 UTC): scheduled 'Reminder: staff meeting
> Tuesday at 10' for 2026-12-01 13:00 UTC — I'll notify you with the outcome when it runs. The rest isn't
> done yet.

## What changed

- `chief_call_check.py`: `covered(sentence, taken, message)`, used by `finish` wherever the judge's list was
  taken alone. The grounding says which sentences stood (`kept_by_receipt`). The judge is also shown the
  receipt's plain sentence.
- `chief_strategy_actions.py`: `when_words(biz, at)`; `handle_schedule_action`'s label and result say the
  time in words on the business's clock, and it returns `say`, one plain sentence of what was scheduled.
- `chief_receipts.py`: a receipt with `say` is said as that sentence, once.
- `chief_of_staff.py`: the screen-only line after a failed action is left off on a call.

## Proof

Call 7's own reply, through the check with the real judge (the fast model), three runs each:

| | Sentences cut | What he would hear |
|---|---|---|
| Call 7, live | 4 | the stored receipt, twice over, with "2026-12-01 13:00 UTC" |
| This PR, the receipt as call 7 had it | 0 of 3 runs (the judge listed the sentence 3 of 3; the receipt covers it) | the reply as written |
| This PR, the receipt in plain words | 0 of 3 runs (the judge did not list it) | the reply as written |
| This PR, the same reply with a false "I sent the reminder text to your phone just now." | cut 3 of 3 | "I can't send a text… I scheduled a reminder to your phone and the app for Tuesday, December 1 at 8:00 AM: Staff meeting today at 10:00 AM. The rest isn't done yet." |

Tests: `__tests__/test_chief_call_receipt_spoken.py` (21). The 22 test files around the call check, receipts
and scheduling pass (921 tests).

Rollback: revert this PR. `CHIEF_CALL_CHECK=full` puts a call back on the full check. No migration.
