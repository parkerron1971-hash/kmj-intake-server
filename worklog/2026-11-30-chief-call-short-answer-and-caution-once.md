---
title: On a call, a wide question gets the short answer and a caution is said once
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his sixth test call: "The judgment line covering 3, 4 and 7 (say what''s known before a second lookup; keep call answers to a natural spoken length; say a caution once per call), with no cuts and no filler."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Say what is known before a second lookup: measured and NOT shipped. It changed nothing in 6 live runs. In those turns there was nothing settled to say: the second lookup was a retry after the first failed on an everyday name (Kids for Children's Church, Greeters for a place on the Welcome team). A lookup that accepts the everyday name would save a round of 2 to 3 s. Not built."
  - "A walkthrough still names the time mismatch after it was already raised (2 of 2 before, 2 of 2 after). On a walkthrough of Sunday the service time is part of the answer, so I left it."
  - "Both live what's-new answers opened with a near echo of the instruction (the change 'you'll meet first'). It varies, but it is close to a set opening. Watch it on call 7."
  - "The measuring script is close to a real turn, not identical: it leaves out the office roster, the church's facts and its skills. The numbers in the tables were taken before it carried the per-login lines that say which lookups are open here; the last table was taken with them."
  - "Few runs: 2 to 5 a side per question. Call 7 is the real measure."
decisions:
  - "Judgment, not a cut: no count of words or sentences, no set closing line, nothing server-side. The line that works carries one worked answer; the same line without it changed nothing."
  - "The worked answer names no church's facts."
  - "In the call's delivery block (the uncached tail), so no church's prompt cache is rewritten."
  - "Measured on the call's own prompt, model and lookups for Kevin's church, because the fictional church the earlier wording was measured on did not predict the call (44 to 47 words there, 207 on the call). The script is in the repo: scripts/chief_call_live_turn.py."
related: [2026-11-30-chief-call-check-narrow.md, 2026-11-30-chief-offered-lookups-run.md]
---
Kevin's sixth test call (2026-11-30): with the answer check no longer cutting, "What can you do with the
roles and leaders?" ran 207 words and "What's new in the system?" 184, each over a minute of talking. The
schedule's 10:30 against the 11:00 service was raised on three turns.

Two lines added to the call's instructions (`chief_conversation_cues._DISCRETION`):

- a wide question has a long true answer; on a call, say the short one, with one worked answer to show it;
- something already flagged on this call is left out of later answers unless they ask or it has changed.

## Proof

Live, on the call's own prompt, model and read-only lookups for Kevin's church, the instructions on main
against these (words heard, each run):

| Question | main | this PR | On call 6 |
|---|---|---|---|
| "What can you do with the roles and leaders?" | 98, 132, 136 | 60, 69 | 207 |
| "What's new in the system?" | 143, 130 | 87, 82 | 184 |
| "Is anyone on parking this Sunday?" | 58, 45, 67 | 55, 44, 61 | 35 |
| "And what about the kids?" | 130, 103, 100 | 84, 79, 103, 84, 96 | 94 |
| "Walk me through how this Sunday works." (should stay whole) | 202, 186 | 184, 175 | 126 |

What's new still names real changes and where they are, and says the rest are behind the bell.

**Correction, the same evening.** Measured again on merged main with a fuller prompt, "What's new in the
system?" ran 120 and 108 words. So the four runs after the change are 87, 82, 120 and 108, against 130 and
143 before: shorter, by less than the table above says.

A caution already raised earlier on the call, raised again:

| Question | main | this PR |
|---|---|---|
| "And what about the kids?" | 1 of 3, and the time named in passing in 1 more | 0 of 5 |
| "Is anyone on parking this Sunday?" | 0 of 3 | 0 of 3 |
| "Walk me through how this Sunday works." | 2 of 2 | 2 of 2 |

Tried and not shipped:

| Wording | Result |
|---|---|
| The wide-question line with no worked answer in it | roles question 113 and 158 words: no better |
| "Say what you now know before a second lookup" | said before the last lookup in 0 of 6 runs: no change |

The lookup questions were run on main with #2193's lookup fix in place, on both sides, so the lookups ran as
they will once it merges.

A correction to #2193's worklog. It says the model reached for the This Sunday read in only 2 of 6 live runs
of "walk me through how This Sunday works". That was my test, not Chief: the test prompt left out the line a
real turn carries that says the Sunday hub is open at this church, so the model was never told it could read
it. With that line in (the script carries it now), on main with #2190, #2192 and #2193 merged plus these two
lines:

| Question | Runs | What happened |
|---|---|---|
| "Walk me through how this Sunday works." | 2 | Read This Sunday 2 of 2 and walked its six steps (235 and 183 words). On call 6: "the step-by-step page isn't something I can read from here". |
| "Who leads the greeters?" | 2 | Said nobody leads them and why, in 50 and 43 words, with nothing about a cut-off read. Two lookups each: the first asks for "Greeters", which is not a group, and the second finds Welcome. |

Cost of the live runs for this PR and #2193 together: about $7 of model use on the production key (my
estimate from the number of model rounds; the Costs view has the exact figure).

Tests: two more in `__tests__/test_chief_conversation_cues.py`. The 95 test files around the prompt pass
(2,671 tests).

Rollback: revert this PR. `CHIEF_FLOW=off` also removes it. No migration.
