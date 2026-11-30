---
title: A call's length is Chief's judgment, with no count and no tag line
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, on length: NO server-side cut and no mechanical "Want the rest?". "If it''s not something Claude would do, I don''t want Chief to do it either." Teach judgment: answer what was asked at the length a thoughtful person would use out loud; a four-word question gets a short answer and "walk me through it" gets the walkthrough; offer more only when there is more they would want, in varied words; read the cues. Soften #2158''s "three biggest things plus Want the rest?". Prove it on the eval.'
status: PR open, merge on green (Kevin's yes through KAI)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Measured on a fictional church with the lookups written into the conversation. A real call turn reads its lookups through tools and carries a far longer prompt, so Kevin's next call is the real measure: `reply review input ... draft_chars=` logs each draft's length."
  - "Typed chat reads the same first cue, softened the same way; only the call's block was measured."
decisions:
  - "No count of words or sentences anywhere in the call's instructions, and no set phrase. A test holds that."
  - "The example in the instructions ('Three of the eight are filled; the other five are open') is no church's own facts. An earlier draft used the test church's, and the model repeated it."
  - "The eval's 'offers the rest' check is gone: an offer is no longer required. 'Doesn't read all fourteen names' stays, as a judgment a listener would share."
  - "Three wordings were measured before this one shipped. A repeated length line and a first judgment draft were no better than what was there, and were dropped."
  - "church_words.slips: Chief correcting itself ('I shouldn't have called them clients') is not a slip."
related: [2026-11-28-chief-flow-conversation-cues.md, 2026-11-29-chief-call-what-can-you-do.md, 2026-11-29-chief-call-ordinary-talk.md]
---
Kevin's fourth call (2026-11-30): "The roles and leaders." was answered with the whole leaders map and every
empty role, 177 words, right after the lookup returned them. Telling the model "two to four sentences" had
not held, twice.

Measured live on a fictional church with the same kind of lookups in front of Chief (Sonnet, the call's own
instructions, 2 to 4 runs a side; about $1.20 across the four rounds):

| Spoken question | Wording before | This wording |
|---|---|---|
| "The roles and leaders." (after the map lookup) | 84 to 137 words | 42 to 55 |
| "Who's serving this Sunday?" | 59 to 71 | 28 to 42 |
| "And what is today, Monday." | 12 to 15 | 5 to 6 |
| "Who's on the serving teams?" (fourteen names) | 33 to 34, four names then "Want the rest?" | 34 to 40, how many per team, no names read out |
| "What can you do with roles and leaders?" | 65 to 75 | 60 to 72 |
| "Walk me through how you put people in roles..." | 131 to 229 | 111 to 221 |
| "Go through every one of them, all of them." | 85 to 113, sometimes cut short | 71 to 129, all twelve |
| Answers ending in the set phrase "Want the rest?" | 4 of 28 | 0 of 54 |

The whole eval on this branch: 45 of 48 checks on the first live run; the three misses were one real (all
fourteen names read out, fixed by one more sentence and re-run 3 of 3) and two of the eval's own.

What changed: `chief_conversation_cues.py` (`_DISCRETION`, the call's four judgment lines; the first cue of
`CUES_BLOCK`), `scripts/chief_flow_eval.py` (three length cases with a lookup in the conversation; the old
"offers the rest" check removed), their tests, and one pattern in `church_words.slips`.

Checks: `test_chief_conversation_cues.py`, `test_chief_flow_eval.py`, `test_chief_church_words.py` and the
14 test files that touch the call's instructions (395 passed).

Chief impact: prompt updated (the call's delivery block under CHIEF_FLOW and the first conversation cue);
no new verb.
