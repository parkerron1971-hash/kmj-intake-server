---
title: The voice preview keeps its strict check under the call-only check
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Nobody asked. I found it reading the code for the next piece, minutes after #2184 merged and before any call was made on it.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Whether the preview should become the thing said while a lookup runs is the next piece, proposed separately. This PR only puts it back as it was."
decisions:
  - "The narrow check is for the main answer. The preview (chief_voice_bridge) is a second, smaller model guessing a first answer from the records before any lookup, so it keeps the strict record prover."
  - "No proof table: this restores the behaviour before #2184 for one object, and a test holds it."
related: [2026-11-30-chief-call-check-narrow.md]
---
#2184 handed one prover to two things: the main answer's streamer and the voice preview. Under the narrow
check that prover lets any sentence go that claims no work. So on a turn the preview is eligible for (4 of
13 on Kevin's fifth call), the small model's guess, such as "No one is scheduled for parking this Sunday.",
would have been spoken about two seconds in with nothing checking it, and the main answer would then have
said the same fact again in its own words.

Changed, in `chief_of_staff.chief_chat`: the main streamer gets `_main_prover` (the narrow one on a narrow
call turn); the preview is given `_prover`, the strict record prover, as before #2184.

Tests: one more in `__tests__/test_chief_call_check.py` (the preview gets the strict prover, and the strict
prover refuses a guess the narrow one lets through). The call-check, stream, headline, bridge and call-turn
files pass with it.

Rollback: revert this PR. `CHIEF_CALL_CHECK=full` also avoids it. No migration.
