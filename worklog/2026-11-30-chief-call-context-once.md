---
title: On a call, the church's standing context is read once, not on every turn
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his sixth test call: "The context PR (stop re-reading the church every call turn)."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The first turn of a call still reads everything (1.97 s from my PC). The mic-open prewarm covers other reads, not these blocks."
  - "The 0.8 s limit on the memory recall is set from my PC, where the recall is always late. The new log line shows what production does; the limit should be set again from call 7."
  - "The recall itself is slow because it opens a fresh connection and makes an embedding on every message. A pooled connection or an earlier start would let it finish in time more often. Not built."
  - "The billing checks before the context step (0.25 to 0.36 s on call 6) still run one after the other. Not touched."
decisions:
  - "Only the prose blocks and the two raw profile rows are kept. Every record (people, schedule, queue, invoices, messages, counts) is read fresh on every turn, as before."
  - "Kept for 90 s per replica and per church, and dropped the moment a turn runs any action that is not a read. A change made on a screen during a call can take up to 90 s to reach these blocks."
  - "A failed read is never kept."
  - "Only on a voice turn with CHIEF_FLOW on (still owner-only). CHIEF_CALL_CONTEXT=fresh turns it off."
related: [2026-11-30-chief-call-check-narrow.md, 2026-11-30-chief-call-greeting-once.md]
---
Before the model is asked anything, each call turn "reads your business". On Kevin's sixth test call
(2026-11-30) that step took 0.5 to 0.8 s on six turns and 1.4, 2.0, 2.0 and 2.5 s on the other four.

Timed read by read from my PC (the same snapshot a turn loads), the slow ones were:

- the memory recall by meaning: an embedding and a search on every message, 1.6 to 2.8 s;
- prose blocks that depend only on which church is asking (the church's profile, the pastor's profile and
  voice, the brand, the playbook, the blueprint, the maturity and growth blocks, the site's doors), the
  same answer from one sentence of a conversation to the next.

`chief_context_keep.py` (new): on a call those blocks are kept for 90 s and dropped on any change, and the
recall gets 0.8 s. Late, the turn goes on with the memories ranked by importance and recency, which are read
as always; only the extra ones matched by meaning are left out of that turn.

## Proof

The context step for Love City, five turns in a row, read-only, from my PC:

| | main | this PR |
|---|---|---|
| First turn of the call | 2.91 s | 1.97 s |
| Turns 2 to 5 | 2.77 to 3.19 s | 0.81 to 0.82 s |
| Reads per turn | 38 | 26 to 28 |
| What the turn is given (context keys, memories) | 57 and 7 | 57 and 7 |

What it costs: from my PC the recall by meaning was late on every turn, so its extra memories were never
added. In production the step finished inside 0.8 s on six of call 6's ten turns, so the recall made it
there; on the other four it would likely have been late. I cannot measure production from here. Each call
turn now logs one line, `[chief context keep] kept=… read=… recall=…ms|late`, and a late recall logs how
long it took in the end.

Tests: `__tests__/test_chief_context_keep.py` (new, 20).

Rollback: `CHIEF_CALL_CONTEXT=fresh` on both services, or revert. No migration.
