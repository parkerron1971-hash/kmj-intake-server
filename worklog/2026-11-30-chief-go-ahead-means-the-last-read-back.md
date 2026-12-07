---
title: A go-ahead means the last thing read back, never an older hold
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Nobody asked for this one. Re-reading #2203 after it merged (Kevin, through KAI: "what runs after go ahead matches exactly what was held"), I found a case it got wrong.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Not seen on a call; found by reading. Call 8 has one hold answered at once each time, which this does not change."
decisions:
  - "The gap was mine, in #2203. A hold waits 15 minutes. If he was read one back, said nothing to it and went on, a later bare \"go ahead\" to something else could have the older hold shown to the model as \"they have just said yes to exactly that\", and could have it stand in for a rewritten action of the same kind."
  - "Each person's newest read-back is marked when it starts (holds made within 30 s are one reply's). On a go-ahead turn only that read-back's holds are shown to the model, stand in for a rewritten copy, or make a different action be read back first, and only for 3 minutes after it."
  - "Unchanged: the very same action written again is released at any time within the hold's 15 minutes, and a hold that named its target is released only for that target."
related: [2026-11-30-chief-call-hold-says-and-runs.md]
---
#2203 made a "go ahead" run the held action as it was read back, and showed the model what waits. It asked
`chief_holds` for everything waiting for that person, up to 15 minutes old.

The case it got wrong: a reminder is read back; he does not answer it and asks for something else; later he
is asked "want me to text Dana?" and says "send it". The old reminder was still waiting, so the model was
told he had just said yes to it, and the text to Dana was read back a second time instead of sent.

## What changed

- `chief_holds.py`: `_batch_began`, `BATCH_S = 30`, `FRESH_S = 180`; `waiting(..., last_read_back=True)`;
  `held_to_run`'s stand-in for a rewritten copy looks only in the last read-back; an action held a second
  time joins the new read-back.
- `chief_of_staff._gate_class_c` and `chief_hold_words.waiting_block` ask for the last read-back only.

## Proof

`__tests__/test_chief_call_hold_says_and_runs.py`, six more (33 in all):

| Case | #2203 as merged | This PR |
|---|---|---|
| An older hold he walked away from, then a new one read back, then "go ahead" | both shown to the model as just agreed to | only the new one |
| "Send it" to a question, with an unrelated hold from ten minutes ago | the text is read back again instead of sent; the model is told the old hold waits | the text is sent; nothing is said of the old hold |
| A rewritten reminder, when the only reminder waiting is an old one | the old one runs | nothing is released; the turn's own action is read back or run by the usual rule |
| Call 7's sequence (held, "go ahead", each time at once) | the held one runs | the same |

The 1,723 tests around holds and the gate pass.

Rollback: revert this PR. No migration, no switch.
