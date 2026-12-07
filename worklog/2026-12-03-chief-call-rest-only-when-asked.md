---
title: On a call, "The rest isn't done yet" is said only when his own words asked for more than ran
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his tenth test call: fix the false "The rest isn''t done yet", a small proven PR merged after green.'
status: PR open, merge on green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A bare \"Done.\" is still cut beside a receipt of the same work (it names nothing), and everything after it goes with it. He hears what ran, from the receipt, and nothing false; the model's own words are lost."
  - "A true sentence about work done on an earlier turn of the call (\"the reminder text did go out\") is still cut: a turn's check sees only its own receipts. Nothing is added in its place now."
  - "He still hears himself in the third person (\"Text sent to Pastor KMJ\"): the next PR."
decisions:
  - "\"The rest isn't done yet\" is a claim about what HE asked for, so it is read from his words, not from the model's: something tried this turn did not run (failed, or held for a yes); a yes to a read-back left part of it waiting; or his words ask for a kind of work no receipt shows, for more than the receipts show (\"and tell the team\"), or name someone no receipt names. A false claim beside a real receipt is still cut every time; when he asked for nothing more, nothing is added after what ran."
  - "On a call a sentence that claims work waits for the receipts, so a false claim that is cut was never heard. A line pointing at \"the rest\" points at nothing he heard or asked for."
  - "A group's name before \"meeting\" (\"the staff meeting\", \"the team's meeting\") names a meeting, not its people. \"The whole staff\" and \"the staff\" are still more than one receipt shows."
related: [2026-12-01-chief-call-receipt-covers-its-own-work.md, 2026-11-30-chief-call-receipt-spoken.md]
---
Kevin's tenth test call (2026-12-03) did all four things he asked: the text, the calendar task, the Usher
team and the Sunday ask. Three times, after what ran, he heard "The rest isn't done yet." Nothing else had
been asked. On the next turns Chief corrected itself ("Earlier I said it wasn't finished, and that was
wrong", cut) and doubted its own work ("I can't confirm the usher ask for December 6 actually went out").

## What changed

- `chief_call_check.py`
  - `_asked_for_more`: the line is owed only when his own words on this turn asked for more than ran (see
    decisions). `finish` says it only then, and only when a cut sentence also went beyond the receipts, as
    before.
  - `_read_back_left_unrun`: on a yes that released a read-back, part of that read-back still held.
    `finish_turn` passes it to `finish`.
  - `_MORE`: "staff", "team" and the other group words before "meeting" are not more people.

## Proof

Call 10's three replies, the model's own words from the server log, through the call check with every
sentence listed as the live judge listed them (offline, no model):

| Turn | Live code (9a908564): what he heard | This PR |
|---|---|---|
| 4, "Yes." (the text) | "Text sent to Pastor KMJ. The rest isn't done yet." | "Text sent to Pastor KMJ." |
| 5, "Put the staff meeting on my calendar…" | "I added a task: Staff meeting, 10:00 AM, due Tuesday, December 8. The rest isn't done yet." | "I added a task: Staff meeting, 10:00 AM, due Tuesday, December 8." |
| 9, "Yes." (the ask) | "I've asked Pastor KMJ to serve as Usher (Welcome) on Sunday, Dec 6 at 10:30am. The rest isn't done yet." | the same, without the last sentence |

The live code's output is word for word what he heard, all three turns. (Turn 9's reply leaves out its two
sentences on when the ask goes out: the stored receipt is cut short, so they can't be replayed as they ran.)

Still said when it is so (tests): seven false claims beside a real receipt, each cut; with "Go ahead." nothing
is added, and with his own words asking for more ("Text Dana and tell the team", "Text Dana and Minnie",
"Text Dana and refund her gift", a text he asked to send beside one only scheduled) the line is said, 7 of 7.
Also said: a step this turn that failed or is held, and a yes that left part of its read-back waiting.

Tests: `__tests__/test_chief_call_receipt_spoken.py` (68, 13 new), and the call, truth, spoken-yes and
holds tests (715 pass).

Chief impact: not needed because nothing a person can do changed; Chief stops saying one false line on calls.
Guidebook: not needed because nothing a person sees changed.

Rollback: revert this PR. `CHIEF_CALL_CHECK=full` puts a call back on the full check. No migration.
