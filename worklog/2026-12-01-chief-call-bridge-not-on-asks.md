---
title: The early sentences on a call never speak for Chief, and are not written when work is asked for
date: 2026-12-01
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his eighth test call: go with the next fixes in order. The first: on a turn that asks for work, the bridge line says nothing about what Chief can do.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "I could not make the small model write call 8's exact sentence again (0 of 14 runs with no earlier turns in front of it). The call itself is that evidence; the same kind of sentence came back 2 of 4 times on the greeters ask."
  - "The early sentences said nothing at all in most of my runs, on questions too. Whether they earn their place on a call is a separate question, not looked into."
decisions:
  - "Two rules, either of which would have stopped it. A request for work is never previewed (the turn's own test for that, chief_call_check.work_turn, beside the router's score, which read the ask as a lookup). And a preview sentence in the first person is never said and ends the preview."
  - "The record prover stays as it is. It passed the sentence correctly by its own lights: it states no fact a record could contradict."
related: [2026-11-30-chief-text-me.md, 2026-11-30-chief-call-receipt-spoken.md]
---
Kevin's eighth test call (2026-12-01): "Do me a favor, text me a reminder that the staff meeting is on Tuesday
at 10." He heard "I can't send texts from here, and I don't see a staff meeting in the records, so I can't
confirm the date or time", then "Before I text you…", and 26 seconds later he had the text.

The first sentence was not the answer. On a call a small model writes up to three early sentences from some
of the church's records while the answer is prepared (`chief_voice_bridge`, `preview` in the log). It is
meant for questions about the records. The router scored this ask as a lookup, so it ran; it knows nothing
of what Chief can do; and the record prover passed its sentence, which names no record.

## What changed

- `chief_headline.eligible`: a request for work is never previewed.
- `chief_voice_bridge.py`: a preview sentence that speaks in the first person is never said, and ends the
  preview. The small model is also told never to speak of itself.

## Proof

On Kevin's church's real records (read-only; one small-model call a run):

| | Before | After |
|---|---|---|
| "Do me a favor, text me a reminder…": would the turn start the early sentences? | yes | no |
| Call 8's sentence, handed to the preview | said (the record prover passes it) | not said |
| The greeters ask, early sentences forced on | "I don't have a greeter team or Sunday schedule in the records I can see, so I can't confirm a spot for you." 2 of 4 | nothing said, 6 of 6 |
| "Who's serving this Sunday?": would the turn start them? | yes | yes |

Tests: 13 more in `__tests__/test_chief_voice_bridge.py`. The stream, headline and two-track tests pass (182).

Rollback: revert this PR. No migration, no switch.
