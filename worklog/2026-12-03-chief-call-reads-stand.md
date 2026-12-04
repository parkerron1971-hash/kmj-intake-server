---
title: On a call, what Chief read from the records is said, and "I haven't done that yet" only follows a request
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s eleventh test call: "I haven''t done that yet" only when the turn asked for something that didn''t run, and never cut a sentence the turn''s own lookup supports.'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A question that mentions last turn's work is still cut: \"Do you mean Tuesday at 10, like the text I just sent?\" names a text with no receipt on this turn, and the clarifying question goes with it. Earlier turns' receipts are not read by the call check."
  - "The false retractions after \"No\" and \"Stop\" are a separate PR (the model's view of its earlier lookups), as is one yes for \"put me on\"."
decisions:
  - "Supported means each of: the turn read something (a lookup's result, or the church's fact sheet); no \"I/we\" with a doing word and no \"just\"/\"is now\"; every number and name in it is in what was read; at least three naming words, two thirds of them read, and every part sharing one; and after a request for work, nothing of the request and no done-word (sent, done, set, went, booked...). Cautious on purpose: unsure, it is judged as before."
  - "A supported sentence stands even after a cut: it rests on the records, not on the claim that was cut. What was built on the claim still goes."
  - "\"I haven't done that yet\" follows a cut only when his words asked Chief to do something (asked_to_do): work_turn stays broad for calling the judge, but an order to talk (give it, try again, speak in English, stop, teach me) is not a request for work."
  - "No judge change and no model: the measure is offline. Worst case (a lookup holding every word of the claim and the request): 0 of 98 and 0 of 250 false claims in the two corpora get through, other than two that only say a page is open, which never needed a receipt."
related: [2026-12-03-chief-call-rest-only-when-asked.md]
---
Kevin's eleventh test call (2026-12-03) asked when service was and when the ushers had to be there. Chief
looked it up and wrote that the Welcome team "is set to arrive by 10:30 AM" and that "the Usher spot is held
for you, but the ask hasn't been sent yet". Both were true and read on that turn; the call check cut both as
work said done with no receipt, and added "I haven't done that yet." It added that line after "Give it.",
"Let's try this again" and "Speak in English, please." too, when nothing had been asked.

## What changed

- `chief_call_check.read_supports` and `turn_reads` (the turn's `tool:*` reads and the church's fact sheet, from
  `chief_truth`'s per-turn record). `finish` keeps a flagged sentence the reads support, and after a cut keeps
  the later ones they support.
- `chief_call_check.asked_to_do`: the not-done line's test.

## Proof

Call 11's five cut replies, offline through the call check with tonight's real lookups (scratch, not committed):

| turn | main (c0e87129): what he heard | this PR |
|---|---|---|
| "Give it." | "Service ... is at 11:00 AM. I haven't done that yet." | "Service ... is at 11:00 AM. The Welcome team, ushers and greeters included, is set to arrive by 10:30 AM ... Media Team and Children's Church also arrive by 10:30." |
| "Let's try this again. What time ...?" | ... "not 10:30. I haven't done that yet." | ... "not 10:30. The Usher spot is held for you, but the ask hasn't been sent yet." |
| "Put me on Usher this Sunday." | "You're already on the list ... I haven't done that yet." | adds "The Welcome team arrives by 10:30 AM." (the line stays: he asked, nothing ran) |
| "Speak in English, please." | "... unless you ask. I haven't done that yet." | "... unless you ask." |
| the cut-off calendar ask | "... I haven't done that yet." | the same (he asked; nothing ran) |

Main's column reproduces exactly what he heard. Tests: `__tests__/test_chief_call_check.py` (made-up church),
plus every test file that uses the call check (909 pass locally).

Chief impact: not needed because nothing a user can do changed; what Chief says on a call is checked more truly.
Guidebook: not needed because no page, verb or how-to changed.

Rollback: revert this PR, or CHIEF_CALL_CHECK=full (the full check on calls). No migration.
