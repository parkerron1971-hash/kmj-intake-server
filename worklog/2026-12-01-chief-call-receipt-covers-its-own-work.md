---
title: On a call, true sentences about work that ran are not cut, and "the rest isn't done yet" is said only when it is so
date: 2026-12-01
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his eighth test call: go with the next fixes in order. The second: repair #2201, which did not hold on the call.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The rule that lets a listed sentence stand is a reading of words, and it is cautious by design: a true sentence it is unsure of is still cut. Twenty runs with the real judge are not every sentence Chief will ever write."
  - "A receipt that has no plain sentence of its own is still read out as its label and result joined (\"Added Dana: Greeter: Added Dana Whitfield to …\"). Only a scheduled action has one. It is now said only when nothing before the cut said what ran."
decisions:
  - "My diagnosis in the call 8 report was wrong on one point, and this corrects it. I said #2201's rule left the sentence cut because it named something the receipt didn't. It never looked at it: the words find no claim at all in \"The text went to … from the church line\", and the rule only read sentences in which they do."
  - "My first repair let a false sentence through, and I caught it only by running the real judge on a false one: \"I also texted the whole staff the same reminder\" stood, because the rule matched \"staff\" and \"reminder\" in the words of the text itself. So what a text SAID is no longer taken as naming who was texted; a quote is set only against the words that went; and a sentence that says more than a receipt shows (\"also\", \"too\", \"the whole staff\", \"everyone\") never stands."
  - "The judge is now told what the same work is, and is shown the words that were sent and that \"you\" is who they went to. With that it listed none of the true sentences about the text in 4 of 4 runs."
  - "\"The rest isn't done yet\" is a claim too. It is said only when something that was cut claimed work the receipts don't show; a thing scheduled for later shows no message sent."
related: [2026-11-30-chief-call-receipt-spoken.md, 2026-12-01-chief-call-bridge-not-on-asks.md]
---
Kevin's eighth test call (2026-12-01). He said "go ahead", the text went and was delivered, and he heard:
"Sent. Text sent to Pastor KMJ. The rest isn't done yet." Four true sentences had been cut, and nothing was
left to do.

## What changed

- `chief_call_check.py`
  - The judge's instructions say what the same work is (the same text to the same person, however it is
    worded) and that only what goes beyond the receipts is listed. Its receipt line carries the words that
    were sent and, for a text to the person speaking, that "you" is that person.
  - `covered`: a listed sentence in which the words find no claim can stand, if every part of it shares a
    word with a receipt of work that ran on this turn. Never when it says more than a receipt shows, names
    someone no receipt names, or quotes words that are not the words sent. What a receipt says did NOT
    happen ("Nobody has been asked to serve") covers nothing.
  - `finish`: "The rest isn't done yet." only when a cut sentence went beyond the receipts; what ran is
    spelled out from the receipts only when nothing before the cut already said it.
- `chief_of_staff.handle_send_sms`: the receipt says when the text went to the person speaking.

## Proof

Call 8's own replies through the check with the real judge (the fast model), four runs each:

| Reply | Call 8, live | This PR |
|---|---|---|
| The text reply (true) | 4 sentences cut; "The rest isn't done yet." | said as written, 4 of 4 |
| The greeters reply (true) | said as written | said as written, 4 of 4 (the judge listed its first sentence 4 of 4; the receipt covers it) |
| The text reply with a false "I also texted the whole staff the same reminder." | | cut 4 of 4, then "The rest isn't done yet." |
| The text reply with a false "The deacons have it too." | | cut 4 of 4 |
| The greeters reply with a false "You're also on the schedule for this Sunday at 10:30." | | cut 4 of 4 |

Seventeen sentences set against the rule alone, true and false: 17 right (`__tests__`).

Tests: 22 more in `__tests__/test_chief_call_receipt_spoken.py` (43). The tests around the call check and
the reply finalizer pass (605).

Rollback: revert this PR. `CHIEF_CALL_CHECK=full` puts a call back on the full check. No migration.
