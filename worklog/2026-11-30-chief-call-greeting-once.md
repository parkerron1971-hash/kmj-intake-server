---
title: On a call, Hey Chief is answered once
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his sixth test call: "The greeting fix (no triple answer to Hey, Chief)."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "With no opening line, the first sound on a greeting is the greeting itself. On call 6 that would have been 3.4 s in, where the opening line started at 2.0 s. The next PR (context read once per call) does not help the first turn; the mic-open prewarm does."
  - "A first turn with no prewarm behind it (the mic opened less than a moment before he spoke, or the prewarm landed on another replica) still gets the long opening. Not measured how often."
  - "Chief cannot read the This Sunday page, so 'walk me through how This Sunday works' is half an answer. That belongs with Chief always knows (2026-11-29-chief-always-knows.md), not here."
decisions:
  - "On a call the model's own greeting is the answer. The stock line stays for typed chat, and for a call turn where the model wrote nothing."
  - "A greeting that claims work is still blocked: it goes through the call-only check like any reply."
  - "Reading the church at mic open (under the practitioner's own login, so RLS decides) is enough to ASK whether CHIEF_FLOW is on. It is not enough for the fast lane, which still needs a full turn."
  - "Everything here is inside CHIEF_FLOW. With it off, or for any other church while it is owner-only, a greeting is exactly as before."
related: [2026-11-30-chief-call-check-narrow.md, 2026-11-30-chief-voice-preview-strict.md]
---
Kevin's sixth test call (2026-11-30, deploy 98d9a333): he said "Hey, Chief." and heard an opening line of
two sentences (150 characters), then the model's greeting, then "I'm here. I received your message. What
would you like help with?" Three causes:

1. **The stock line was joined on after a greeting already spoken.** `chief_truth._finalize_reply` chooses
   the stock check-in line before the call-only check runs. Before #2184 the strict check held the model's
   greeting, so only the stock line was heard (call 5). Since #2184 the greeting flows, and the stock line
   was added after it. Now, on a call, the model's greeting stands and goes through the call-only check.
2. **A greeting got an opening line at all.** `chief_fast_track.greeting_turn` (the same exact set of
   check-ins the stock line answers) joins `quiet_turn`: no opening line and no lead on a call.
3. **The first turn after a restart did not know the flow.** The lead only asked whether CHIEF_FLOW is on for
   a login and church pair that had finished a full turn in the last half hour. On call 6 none had, so the
   check was skipped (the opening started 36 ms in, and wrote 47 tokens where the short line's limit is 40)
   and the turn got the long opening. `read_allowed` also accepts the mic-open prewarm's read.

## Proof

Offline replay of the greeting turn through each tree's own finalizer, streamer and join, with the call-only
check on (five check-ins and one greeting that claims work):

| | main (98d9a333) | this PR |
|---|---|---|
| Greetings answered twice | 5 of 5 | 0 of 5 |
| A greeting's false "I texted the team" heard | 0 of 1 | 0 of 1 |

Through the real stream endpoint (tests): a greeting on a call asks for no opening line (4 of 4); a greeting
with a question still gets its short line; with CHIEF_FLOW off a greeting is as before; a first turn the
prewarm has read gets the flow's short line where main asks for the 30 to 44 word opening.

Tests: `__tests__/test_chief_call_greeting_once.py` (new, 19) and eight more in
`__tests__/test_chief_two_track.py`. The 57 test files that touch the opening line, the finalizer or the
call-only check pass (1,778 tests).

Correction to `2026-11-30-chief-voice-preview-strict.md`: it says "no proof table". Its PR did carry one
(guesses spoken: 4 of 4 on #2184, one of them wrong; 1 of 4 after, the one the records prove), and call 6
showed the same live: the preview wrote a guess on four turns, three were held and the proven date was said.

Rollback: revert this PR. `CHIEF_FLOW=off` or `CHIEF_CALL_CHECK=full` also avoids the first two. No migration.
