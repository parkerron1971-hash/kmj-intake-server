---
title: The spoken-yes hold says what it will do, and "go ahead" runs exactly what was read back
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "The spoken-yes hold says plainly what it will do, and what runs after go ahead matches exactly what was held (the 14:00 UTC to 13:00 bug)."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Plain words are written for a text and for a scheduled reminder or text. Every other held verb reads as before (\"Before I void invoice (INV-12) I need your spoken go-ahead\"); ask_to_serve is the next one worth writing."
  - "A held action that nobody says yes to waits 15 minutes, as before. While it waits, a go-ahead that the model answers with some other sensitive action reads that one back instead of running it. Not seen to loop; not tried live."
  - "Holds live in one server's memory, as before: after a restart a go-ahead finds nothing waiting and the turn's own action runs, as it always has."
decisions:
  - "A go-ahead is a yes to what was read back, so the held action runs as it was held. The model still writes the action again on that turn; when its copy differs, the held one runs and the reply is the receipt of what ran, because the model's words describe a copy that did not run."
  - "The go-ahead turn's prompt now shows the held action word for word and tells the model to write the same one. Measured, that alone took the model from 0 of 4 to 4 of 4. The server rule is the guarantee."
  - "A hold that named its target (an invoice, a contact id) is still released only for that target. A hold that named none (a reminder, a text by name) used to match only a letter-for-letter copy; now the oldest such hold of that kind is the one."
  - "On a spoken go-ahead, while something waits for this person, a sensitive action that is not the held one is read back, not run. Before, anything the model wrote on that turn ran."
related: [2026-11-30-chief-call-receipt-spoken.md, 2026-11-30-chief-text-me.md]
---
Kevin's seventh test call (2026-11-30): "Text me a reminder that the staff meeting is Tuesday at 10."

- He heard "Before I schedule action I need your spoken go-ahead — nothing has run yet." It did not say what
  would be scheduled, for whom, or when.
- He said "Go ahead." The model wrote the action a second time with another hour. The held one was for 9:00
  AM; the one that ran was for 8:00 AM, and nobody had read that one back.

## What changed

- `chief_hold_words.py` (new): `says(biz, action)`, the plain words of a held text or scheduled action, with
  the time on the church's own clock; `waiting_block(user, biz)`, the held action shown to the model on the
  go-ahead turn.
- `chief_holds.py`: a hold keeps the action itself. `held_to_run` hands it back to run; `waiting` lists what
  waits. `release` is unchanged for its other callers.
- `chief_of_staff._gate_class_c`: on a go-ahead the held action replaces the turn's copy; a sensitive action
  that is not the held one is read back. `_execute_actions` marks a result that ran as read back when the
  copies differed, and `chief_truth._finalize_reply` then says the receipt.
- `scripts/chief_call_live_turn.py`: a candidate file may bring its own cases.

## Proof

**What he hears when an action is held** (the held action from call 7, through the gate):

| | The line |
|---|---|
| Before | "Before I schedule action I need your spoken go-ahead — nothing has run yet. Say "go ahead" or "send it" and I will do it." |
| After | "Before I schedule a reminder to your phone and the app for Tuesday, December 1 at 9:00 AM ("Staff meeting at 10 this morning"), I need your spoken go-ahead — nothing has run yet. Say "go ahead" or "send it" and I will do it." |

**What runs after "go ahead"** (call 7's two copies through the gate: held for 14:00 UTC, written again for
13:00): before, the 13:00 copy ran; after, the 14:00 one that was read back runs.

**What the model writes on the go-ahead turn**, on the call's own prompt and model for Kevin's church, four
runs each (nothing was run; the script refuses writes):

| Held | Before | After |
|---|---|---|
| A reminder for 9:00 AM | 0 of 4 wrote it again. 4 of 4 wrote a text to him instead, a different action that was never read back, and it would have run | 4 of 4 wrote the held reminder, unchanged |
| A text to him | the words were never read back, so there was nothing to compare | 4 of 4 wrote the held words, unchanged |

Tests: `__tests__/test_chief_call_hold_says_and_runs.py` (27). The 38 test files around the gate, holds and
the reply finalizer pass (1,719 tests). One line of `__tests__/test_inbound_hold.py` pinned the old call's
name in the source; it pins the new one, and its order check is unchanged.

Rollback: revert this PR. No migration, no switch.
