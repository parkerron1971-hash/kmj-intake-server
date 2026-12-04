---
title: On a call, Chief sees what its earlier turns looked up, and the overnight note gives way to a live read
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s eleventh test call: replay the two false retractions after "No" or "Stop", and fix what makes Chief withdraw a true answer.'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The \"Não\" retraction did not reproduce offline: replayed as \"Não\" and as \"No\" (3 runs each) on main, Chief let it go without taking anything back. The live turn may have had more history (the app sent 29 turns). The same fix covers it: its lookups (Dec 20 Greeter, the Dec 13 receipt) are now shown again. Watch call 12."
  - "Typed chat is unchanged: it shows the same hint on earlier answers. The retractions were on a call."
decisions:
  - "The cause on \"Stop.\" is three things at once. The history keeps only the words of earlier turns. Each earlier answer that sounds like work carries the note that prose is not proof (_enrich_history_with_action_hints). And the nightly digest, written on 12-01 before the time was fixed, still said 10:30. Faced with all three, Chief sided with the note."
  - "The fix shows each call turn's lookups (chief_truth tool:* records) and what ran (receipts) again on the next turns of the call, in the uncached tail. The window is 15 minutes, at most 8 items and 5,000 characters, kept per replica like chief_context_keep. A held action or a refusal is never kept."
  - "The same block is evidence for the call check (context:earlier_on_call), so a true answer said again from a lookup a minute ago stands."
  - "The overnight note now says it is older than anything read today and gives way to a lookup, the church's facts or the conversation."
related: [2026-12-03-chief-call-reads-stand.md, 2026-12-03-put-me-on-one-yes.md]
---
On Kevin's eleventh test call (2026-12-03), Chief read Sunday's time (11:00) and said it. He said "Stop.", and
Chief took the answer back: "I never actually looked at the December 6 service itself. My overnight notes said
it showed 10:30 AM... That was a guess." Later, after a "Não", it disowned the Dec 20 Greeter lookup and the
Dec 13 Usher spot it had just put him on.

## What changed

- `chief_call_earlier.py` (new): `keep` at the end of a call turn, `block` on the next one. It rides CHIEF_FLOW;
  `CHIEF_CALL_EARLIER=off` turns it off.
- `chief_of_staff.chief_chat` adds the block to a call turn's tail, records it as evidence, and keeps the turn's
  lookups and receipts.
- `chief_call_check._READ_SOURCES` gains `context:earlier_on_call`.
- `vertical_context`: the overnight note's new words.

## Proof

I replayed the "Stop." turn on the call's own prompt (`scripts/chief_call_live_turn.py`), using the history the
app sent and the hint the real turn adds, three runs each:

| prompt | took the true answer back |
|---|---|
| main | 3 of 3 ("my notes from last night say ... 10:30") |
| earlier lookups shown | 0 of 3 |
| only the note's new words | 1 of 3 |
| both (the measured candidate) | 0 of 3 |
| this PR's own code, unpatched | 0 of 3 |

The "No." turn did not reproduce (0 of 3 on main, 0 of 3 with the fix). The 21 replayed turns cost about $1 on
the production key. Tests: `__tests__/test_chief_call_earlier.py` (made-up church), plus every test file for the
call check, the brain pass and `vertical_context` (872 pass locally).

Chief impact: Chief's call prompt gains the "EARLIER ON THIS CALL" block, and the overnight note's framing is reworded; no verb changed.
Guidebook: not needed because no page, verb or how-to changed.

Rollback: CHIEF_CALL_EARLIER=off (both services), or revert. No migration.
