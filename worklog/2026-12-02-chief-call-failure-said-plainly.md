---
title: On a call, what didn't go through is said in plain words, never as a verb's name, and never with "check the actions panel below"
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his ninth test call: diagnose it, list the bugs with a fix for each, and start fixing them as small proven PRs.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The reason itself is unchanged: a technical failure is still said as \"I couldn't complete that just now — try again in a moment\", which is not true when trying again cannot help. The calendar add that failed on the call is fixed at its cause in its own PR (a session needs a person)."
  - "On a screen nothing changed: the actions panel line and the verb's name stay."
decisions:
  - "The call is read from the turn's own mark (_TURN_IS_VOICE, set from the surface for the whole turn). My #2201 guard read the model's lane, and the lane is cleared as soon as the model call returns, before this reply is put together, so it never held live."
  - "What failed is named by the words Chief already uses for its progress line (_ACTION_PHRASES: \"adding it to the calendar\"). A verb with none is \"One thing I tried\", never its own name."
  - "The same failure twice is one sentence (\"…didn't go through, twice\"), as the screen already grouped it."
related: [2026-11-30-chief-call-receipt-spoken.md]
---
Kevin's ninth test call (2026-12-02, 22:22 UTC). He asked for the staff meeting on his calendar and a text to
remind him. The calendar add failed twice, the text was held for his yes, and he heard: "2 actions didn't go
through: create session ×2 (I couldn't complete that just now — try again in a moment.). I'm ready to schedule a
text to you … Want me to set it? Check the actions panel below for full details." Two turns later, the same
again with "The create session didn't go through".

## What changed

- `chief_of_staff._on_a_call` (new): the turn's own call mark, or the lane.
- `chief_of_staff._failures_said` (new): on a call, one plain sentence per kind of failure.
- `_deterministic_fallback_reply`: uses both; the panel line is a screen's only.
- `_ACTION_PHRASES`: create_session is "adding it to the calendar" (its progress line says so too).

## Proof

The call's own two replies, rebuilt offline the way production builds them (the call mark set, the lane already
cleared):

| Turn | Before (what he heard) | After |
|---|---|---|
| 2 | "2 actions didn't go through: create session ×2 (I couldn't complete that just now — try again in a moment.). I'm ready to schedule a text to you for Tuesday, December 8 at 8:00 AM (…). Nothing has run yet. Want me to set it? Check the actions panel below for full details." | "Adding it to the calendar didn't go through, twice: I couldn't complete that just now — try again in a moment. I'm ready to schedule a text to you for Tuesday, December 8 at 8:00 AM (…). Nothing has run yet. Want me to set it?" |
| 4 | "The create session didn't go through — I couldn't complete that just now — try again in a moment. I'm ready to … Want me to set it? Check the actions panel below for full details." | "Adding it to the calendar didn't go through: I couldn't complete that just now — try again in a moment. I'm ready to … Want me to set it?" |
| 2, typed | (unchanged) | (unchanged, panel line kept) |

The "before" column is byte for byte what the call's records hold. Tests: `test_chief_call_receipt_spoken.py`
(5 new), plus the 20 test files that touch this reply (631 passed).
