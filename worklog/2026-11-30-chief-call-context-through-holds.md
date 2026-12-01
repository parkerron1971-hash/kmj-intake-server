---
title: On a call the kept context lasts through a hold and through a long answer
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "Keep the context across holds and long turns."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The memory recall was late on 2 of 8 turns of call 7 (over its 0.8 s). Not touched here."
  - "The count on a live call is still to be read from call 8's log line ([chief context keep] kept=N read=N)."
  - "An action whose handler ran and failed still drops the kept blocks, because a handler may write before it fails. On call 7 that was the ask to serve; it cost one re-read."
decisions:
  - "A drop now waits until an action that changes records is about to be handed to its handler. An action only held for a yes, refused at a gate, a lookup, or a page shown drops nothing. An action the registry can't classify still counts as a change."
  - "A kept block lasts 3 minutes after its last use and 10 minutes at most after it was read (was 90 s from the read). Ten minutes is what the church fact sheet already allows itself."
  - "What this costs: a change made on a page, outside Chief, to the profile, brand, playbook or site blocks can take up to 10 minutes to reach a call already in progress (was 90 s). The records (people, the schedule, the queue, money, messages) are still read fresh every turn."
related: [2026-11-30-chief-call-context-once.md, 2026-11-30-chief-call-hold-says-and-runs.md]
---
Kevin's seventh test call (2026-11-30) used the kept context on 2 of 8 turns. #2192 had measured 2.8 to
3.2 s saved on each turn that uses it. Two causes:

1. **Every action dropped it before it ran, whatever came of it.** Four of the eight turns had an action.
   Two of those were only held for his spoken yes: nothing had run and nothing had changed.
2. **It was kept 90 s from the read.** The walkthrough of This Sunday took over 70 s to say, so by his next
   question the blocks read at the start of that turn had run out.

## What changed

- `chief_of_staff._execute_actions`: the drop moved from the top of the loop to just before the handler is
  called (and before a reasoned-out unknown action, and when a gate queued something instead of holding it).
- `chief_context_keep.py`: `KEEP_S = 180` since last use, `MAX_AGE_S = 600` since the read; a use re-stamps.
- `docs/desks/chief.md`: the note.

## Proof

Call 7's own eight turns, at the seconds they began and with what each did, through the keep and the real
dispatcher and gate (`test_call_sevens_own_timeline_reads_the_church_three_times_not_six`):

| Turn | What it did | Call 7, live | This PR |
|---|---|---|---|
| 1 | a lookup | read | read |
| 2 | reminder held | kept | kept |
| 3 | "go ahead": ran | read (the hold had dropped it) | kept |
| 4 | ask to serve held | read | read (turn 3 really changed something) |
| 5 | "go ahead": ran, failed | read (the hold had dropped it) | kept |
| 6 | a question | read | read (turn 5's handler ran) |
| 7 | the long walkthrough | kept | kept |
| 8 | a question, 90 s later | read (run out) | kept |
| | **Kept** | **2 of 8** | **5 of 8** |

At #2192's measure of about 3 s a read, that is about 9 s less waiting across the same call.

Tests: `__tests__/test_chief_context_keep.py` (30; 10 new). The 40 test files around the dispatcher and the
keep pass (1,734 tests).

Rollback: revert this PR. `CHIEF_CALL_CONTEXT=fresh` reads everything every turn. No migration.
