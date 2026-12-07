---
title: On a call, a turn the person talked over is stopped and never saved
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, after Kevin''s fourth test call: "2. Turn splitting and interrupts: stop the turn on an interrupt and save nothing; treat a bare OK or OK, great as part of his next sentence."'
status: PR open, merge on green (Kevin's yes through KAI)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The pause that ends his turn (0.9 s) is the app's setting. This is the server's half: the frontend should wait longer after a very short utterance, so 'OK.' and the sentence after it arrive as one turn. Until then the server drops the first half."
  - "How the app shows the empty final of a dropped turn was not checked in a browser. It is the same event the app already handles, with an empty reply."
  - "A turn interrupted AFTER it changed something finishes and is saved, as before. What was spoken of it before the interrupt is not recorded separately."
decisions:
  - "A turn is stopped only if it has changed nothing. The stream endpoint leaves a turn running when its caller leaves because an action may already have run (the 2026-09-06 double build); the door now marks the turn before anything that is not a read, and a marked turn is never cancelled."
  - "A dropped turn ends its stream with a final event carrying an empty reply, and that answer is kept for the app's plain re-send: a stream with no final is a failure to the app, and its re-send would have run the turn again."
  - "'OK.', 'OK, great.' and 'That sounds good.' wait 1.5 s before the first sound on a call (CHIEF_CALL_ACK_HOLD_MS). 'Yes', 'go ahead' and 'do it' are answers and are never held."
  - "Call turns only (client_surface voice). A typed chat is never touched. CHIEF_CALL_TURNS=off is the rollback."
related: [2026-11-30-chief-early-check-harmless.md, 2026-11-28-chief-flow-short-opener.md]
---
Kevin's fourth call (2026-11-30, kai/reviews/chief-progress.md). A 0.9 s pause ended his turn, so one
sentence reached the server as two turns:

| First half | Second half, arriving | What the first half did |
|---|---|---|
| 12:23:30 "OK." | 3.0 s later: "That sounds good. So, one..." | Chief began talking at 1.4 s, over him. The turn ran 19.1 s (three model rounds, a review) and saved a 444-character reply he never heard. |
| 12:25:27 "OK, great." | 4.1 s later: "And what is today, Monday." | Chief began talking at 1.7 s. The turn ran 13.8 s and saved "Sorry, I couldn't confirm that answer". |

After, the same two pairs through the real stream endpoint (the full turn faked, timing scaled):

| | Before | After |
|---|---|---|
| First sound for "OK." | 1.4 s and 1.7 s, over his next words | none: held 1.5 s, and the rest of the sentence arrived first |
| The first half's turn | ran to the end, 19 s and 14 s | stopped when the second half arrived |
| Saved for the first half | a reply he never heard, twice | nothing |
| The second half | answered | answered, unchanged |

`chief_call_turns.py`: `begin()` notes a call turn as it arrives and supersedes the one still running for
that login at that business; `attach()` gives it the task to stop; `note_change()` is called by
`_execute_actions` before anything that is not a read; `hold()` is the beat for a bare acknowledgment.
`chief_chat_stream` ends a dropped turn's stream with an empty final (`superseded: true`).

Checks: `__tests__/test_chief_call_turns.py` (23, four of them through the endpoint) and the 65 test files
that drive the stream endpoint or the action door (2,232 passed, two workers).

Chief impact: how a call turn starts and stops; no prompt change and no new verb.
