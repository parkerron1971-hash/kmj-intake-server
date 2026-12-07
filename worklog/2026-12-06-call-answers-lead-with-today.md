---
title: On a call, "tell me everything" leads with today, and the speaker's own spot is "you"
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s thirteenth test call: fix E, length and focus. "Everything going on this Sunday" came out about 170 words with advice he didn''t ask for. Lead with what matters today, a few short sentences, no unasked advice, offer the rest; and where a record is Kevin himself, say "you". Paid replays under $3 in all. Don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Length is down by about a third, not to a few short sentences: 137 to 152 words against main's 212 and 225. What's left is mostly today's numbers read out in full (attendance, both head counts, both giving figures). A service that's over could be read in its own shape (what came in, who came, what's still open) instead of the plan-first read; not tried."
  - "Each run still made three lookups (Sunday, giving, attendance) before its first word: 8 to 11 seconds."
decisions:
  - "Wording, not a cut or a count: Kevin's rule (no fixed count, no set closing line) holds; the test still rejects a number of words or sentences."
  - "The hub read names the asker's own spots (\"Yours that day: ... you ...\") from the serving read's own rule (chief_serving_spots._yours_that_day), so \"you\" comes from the records, not a guess about who is talking."
  - "Of three wordings measured, the one with no advice in 3 of 3 shipped; a shorter one that brought advice back in 3 of 3 did not."
related: [2026-12-06-call-check-keeps-what-a-lookup-showed.md, 2026-12-06-sunday-read-says-today.md]
---
On Kevin's thirteenth test call (Sunday 2026-12-06, 5:17 PM), "Tell me everything that's going on this Sunday" drew
about 170 words: today's giving and texts, next Sunday's plan, and "Before this week gets away from you, I'd fill
those open spots", which he hadn't asked for. Welcome's one yes was his own, said as "Only one Welcome volunteer
has said yes."

## What changed

- `chief_conversation_cues._DISCRETION`, the call wording when CHIEF_FLOW is on:
  - "Tell me everything about…" opens a subject. Answer it like "how did today go?": the few things that matter
    most today, a few short sentences, then stop and offer the rest.
  - Not every lookup goes in.
  - No advice and no next step they didn't ask for.
  - A worked answer, which ends on a fact.
  - Where a record is the person talking, say "you".
  - "Walk me through it", "go on" or a yes to the offer still gets the whole thing.
- `chief_serving_spots.yours_at` and `chief_sunday_hub._yours`: the This Sunday read adds "Yours that day: Usher
  (Welcome), spot 1: you (…), said yes." when the asker holds a spot at that service. If the line fails it is
  left out, never the read.

## Proof

Measured live with `scripts/chief_call_live_turn.py`: the call's own prompt, model and read-only lookups for the
church, at 7 PM the same Sunday. The question was "Tell me everything that's going on this Sunday." Replies are
kept off the repo.

| Tree | Words | Unasked advice | Leads with today | Own spot as "you" |
|---|---|---|---|---|
| main | 225, 212 | 2 of 2 (and markdown headers) | yes, then all of next Sunday | 0 of 2 |
| all five call-13 fixes, first wording | 220, 175, 157 | 2 of 3 | 3 of 3 | 3 of 3 |
| all five, this wording | 149, 137, 152 | 0 of 3 | 3 of 3 | 3 of 3 |
| all five, plus "leave the finished service's plan out" | 154, 123, 133 | 3 of 3 | 3 of 3 | 2 of 3 (not shipped) |

The paid replays cost $1.42 in all, from the usage log: 11 runs, 22 model calls on the production key.

Tests:
- `test_chief_conversation_cues.py`: the new lines, still no count, and the example ends on a fact.
- `test_chief_serving_spots.py`: `yours_at` gives the asker's own spot, nothing for someone else, nothing for a
  login with no person, and nothing on a failed read.
- `test_chief_sunday_hub.py`: the read carries the line for its own service and day.

All 120 pass. With A to D merged in, the touched tests pass together (727).

Chief impact: call wording updated (lead with today, no unasked advice, offer the rest, "you" for the speaker's own record); the Sunday read now names the asker's own spots.
Guidebook: not needed because no page, verb or how-to changed; Chief's call delivery and one line of its Sunday read did.
