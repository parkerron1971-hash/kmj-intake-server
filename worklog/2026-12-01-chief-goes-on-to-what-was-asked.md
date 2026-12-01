---
title: After a yes, Chief goes on to what was first asked, and reads the next step back
date: 2026-12-01
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his eighth test call: go with the next fixes in order. The fourth: "for this Sunday" was left undone. Chief added him to the team and stopped.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Why the first turn of the call wrote only the add: not found. With the call's own earlier turns in front of it Chief wrote both steps 8 of 8 times, so I could not reproduce it and changed nothing for it."
  - "In 6 of those 8 runs Chief first called the action as if it were a lookup, was refused, and spent a model round before writing the tag. That is speed, measured for the next piece, not changed here."
  - "Chief said \"11:00 AM\" for a service the schedule has at 10:30. The ask finds the one service that day whatever time is written, so it lands right; the spoken time is the mismatch Kevin already knows about."
decisions:
  - "The half that does reproduce is the go-ahead turn: only the add had been read back, he said yes, and Chief told him serving this Sunday was a separate step and to say which service. 5 of 5 on the real prompt. The go-ahead turn is now told to write the next action he already asked for, after the held one."
  - "That next action was never read back, so it must not run on the same yes. On a go-ahead turn that has released a read-back, any other sensitive action is read back for its own yes. Before, it would have run."
  - "When both steps are written up front they are read back together and one yes covers both (unchanged, from #2205)."
  - "The speaker named by their own name is the speaker: \"put Kevin on Usher\", said by Kevin, when his record carries another name. Call 7's failure named him that way."
related: [2026-11-30-chief-add-to-serving-team.md, 2026-11-30-chief-call-hold-says-and-runs.md]
---
Kevin's eighth test call (2026-12-01): "Can you put me on the greeter team for this Sunday?" Only adding him
to the team was read back. He said "go ahead", was added, and heard: "You aren't on the schedule for this
Sunday… If you want a spot that Sunday, that's a separate step, so tell me which service." He had said which.

## What changed

- `chief_hold_words.waiting_block`: on the go-ahead turn, the model is told to write the next action he
  first asked for after the held one, and never to ask him to say it again (`NEXT_STEP`).
- `chief_of_staff._gate_class_c`: a go-ahead that has released a read-back is a yes to that read-back only.
  Any other sensitive action on the same turn is read back.
- `chief_serving_spots.py`: `add_to_serving_team` returns one plain sentence for a call ("I added you to
  Usher, on the Welcome team."); the speaker named by the church's name for their login is the speaker, on
  the add and on the ask.
- `scripts/chief_call_live_turn.py`: a mis-called action is answered with production's own words, so the
  model does next what it would do on a call.

## Proof

**The go-ahead turn**, on the call's own prompt and model for Kevin's church, five runs each (Usher, because
he is on Greeter now; nothing was run):

| | Went on to the ask for this Sunday | Told him it was a separate step |
|---|---|---|
| Before | 0 of 5 | 5 of 5 |
| After | 5 of 5 | 0 of 5 |

**What then happens to that ask** (through the gate, `__tests__`): before, it would have run on the same
yes without being read back. After, it is read back: "Before I ask you to serve on Usher, Sunday, December
6 at 10:30am, I need your spoken go-ahead…", and his next yes runs it.

**The first turn** (not changed): with call 8's earlier turns in front of it, both steps were written 8 of 8.

Tests: 4 more in `__tests__/test_chief_call_hold_says_and_runs.py`, 3 more in
`__tests__/test_chief_serving_spots.py`. The tests around the gate, holds and serving pass (1,837).

Rollback: revert this PR. No migration, no switch.
