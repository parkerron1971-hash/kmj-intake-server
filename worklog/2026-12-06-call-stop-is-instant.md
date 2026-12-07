---
title: On a call, "Stop" is answered at once, and the answer it cut is not taken up again
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s thirteenth test call: fix D, a lone "Stop" on a call answered instantly without a full model turn, like the other call cues (he waited 5 seconds), and the rest of the cut answer dropped so nothing from it is corrected or picked up later. Small PRs, proof each, don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The app still keeps the whole cut answer in its own history and on screen; the server now withdraws it from what the model reads. A frontend change could send only what was heard."
  - "\"Wait\", \"hold on\" and \"never mind\" still take a full turn; only \"Stop\" was on this call."
  - "Lookups the stopped turn made stay in \"earlier on this call\" (chief_call_earlier): they are records, not the answer, and say which day they are about."
decisions:
  - "No model at all for a lone stop: \"Okay.\" from the server, the same wire frames as any turn, remembered for the app's plain re-send."
  - "A lone stop only (the word, stop it/that/talking/there, a few soft words around it). \"Stop the stream\" or \"Stop texting Mary\" is an ask and gets the full turn."
  - "Rides CHIEF_FLOW for the church, as the call's natural flow does; kill switch CHIEF_CALL_STOP=off (two-way, like CHIEF_CALL_EARLIER, so no feature_switches row)."
  - "The cut answer is replaced by one line in the history the model reads (\"cut off: they said Stop. Treat it as never said...\"); the question, the stop and the Okay stay."
  - "After the PR's review: a reply short enough to be heard whole (30 words or fewer: \"Want me to send it?\" then \"Stop\" is a no) and a reply that reports work or describes an action (the turn's own _looks_like_action_description and _described_action_phrase) are never withdrawn. A test pins that a stop between a read-back and a yes means the yes runs nothing: the stop is counted as a turn before the Okay."
related: [2026-12-06-call-check-keeps-what-a-lookup-showed.md]
---
On Kevin's thirteenth test call (Sunday 2026-12-06) he said "Stop" part-way through a long answer about Sunday.
The app cut the voice at once, then sent "Stop" as a turn. The full model turn ran for about five seconds and
came back with "Okay, I'll stop there. One correction before I do: the Sunday plan details I read out were for
next Sunday…". That corrected an answer he had chosen to stop.

## What changed

- `chief_call_stop.py` (new):
  - `is_stop`, `answers_at_once`, `final_payload`, `withdrawn`;
  - `REPLY = "Okay."`;
  - kill switch `CHIEF_CALL_STOP`.
- `chief_of_staff.chief_chat_stream`: a lone stop on a call where the flow is on gets "Okay." with no router plan
  and no model turn. A turn still running is stopped first, as any talked-over turn is (`chief_call_turns.begin`).
- `chief_of_staff.chief_chat`: on a call where the flow is on, an answer a lone stop cut is taken out of the history
  the model reads.

## Proof

`__tests__/test_chief_call_stop.py` (a made-up church):
- the stop words, and the asks that are not stops;
- through the real stream endpoint: "Okay." in under half a second, with no plan and no model turn, and the same
  answer for the app's re-send;
- a stop while the answer is still being made stops it, and it is never saved;
- a typed chat, flow off and switch off are a full turn;
- the withdrawal in the history;
- through a real `chief_chat` turn, the cut answer's words are not in what the model is given (a typed chat
  keeps them).

36 pass; the module doesn't exist on main. The stream, call-turn, spoken-yes, two-track, farewell, earlier-on-call
and switch tests pass.

Chief impact: not needed because no verb or prompt changed; a lone "Stop" on a call is answered by the server, and the cut answer leaves the history the model reads.
Guidebook: not needed because no page, verb or how-to changed.

## After merge (2026-12-07)

Merged with the other call-13 fixes as #2290. Its review found the switch missing from `.env.example`, the list of every variable, so a follow-up PR adds `CHIEF_CALL_STOP=on` there with what `off` does.
