---
title: The early sentence check stops holding harmless first sentences
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, after Kevin''s fourth test call: "Start on 1 and 2 now, as small PRs, proving each with the before-and-after method. 1. The early check holding harmless first sentences (4 of 8; the cause of the ~14 s starts)." Also the smaller ones: "which got muddled" and "I looked at" are not work done, and an invitation ("give me a department...") is not an action.'
status: PR open, merge on green (Kevin's yes through KAI)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A real claim that is held ('The eight spots for Sunday, December 6 are all still open.') still makes the whole answer wait for the full review. This PR lets such a sentence REACH its check (it was dying on size); whether it is then said early depends on the lookup being in its evidence, which the offline replay does not have. To be read from Kevin's next call."
  - "When one sentence is held, everything after it waits (the streamer stops at the first refusal and after two checks). That is the larger change, still to build."
  - "A phrase quoted back from the caller is still held."
decisions:
  - "The size limit goes from 24,000 to 36,000 characters: the five sentences held for size on the call matched 27,400 to 34,500. Measured live at 17,000 to 27,000 characters the check answered in 0.5 to 1.8 s, inside the streamer's 4 s."
  - "A person's own name is set aside only where it is an address (the very start before a comma, the very end after one), and only when the words are theirs. 'Pastor Kevin leads worship' is still a claim."
  - "How Chief works ('I ask people, I don't assign them') stands on the list of actions like an offer, early and in the full review, but only as a plain present-tense sentence: no past tense, no 'has/have', no count, no name."
  - "Only what is said early changed for names and self-talk; the whole-reply fast lane keeps its bar."
related: [2026-11-29-chief-call-ordinary-talk.md, 2026-11-29-chief-log-refused-sentence.md]
---
Kevin's fourth call (2026-11-30 12:21-12:25 UTC, deploy facbe3f4; kai/reviews/chief-progress.md). The answer
started about 14 s in on four of five turns, with or without a lookup: the first sentence was held, and the
whole answer then waited for the full review. Eight first sentences were held. Four said nothing about the
records, and five were held for size alone.

Before and after, on the four harmless ones (Love City's real context, saved read-only, plus the conversation
as it stood; two live runs of the real check, about 12 cents in all):

| Sentence | On the call | With this PR |
|---|---|---|
| "It's more accurate than what I said earlier, which got muddled." | held: read as work done | said at once |
| "I looked at the Greeter spot for Sunday, December 6." | held: read as work done | checked and said early in 2 of 3 runs (the lookup itself is not in the replay's evidence) |
| "Here's how it works, and the key thing is that I ask people, I don't assign them." | held: too much to check (34,500 characters) | checked against the list of actions and said early, 2 of 2 runs |
| "Glad that helps, Pastor Kevin." | held: too much to check (28,000) | said at once |

The four real claims now reach their check instead of being dropped for size; none was said early in the
replay, which lacks the lookups those claims rest on.

What changed, all in `chief_truth.py`:

1. `_SAID_UNCLEARLY`: "got muddled", "came out garbled" is how an answer read, not a change.
2. The early guard sets aside a described read (`is_read_narration`) on a turn that read the records.
3. `_addressee_words` / `_without_addressee`: the person's own name, said to them, is not a name to prove.
4. `_SELF_TALK`: a sentence whose only "I" is Chief's own earlier answer is said at once.
5. `_OWN_WAY`: how Chief works, in the present tense, is backed by the list of actions (`_offer_only`,
   `_reads_as_ability`, and one clause in the early check's instructions). The same rule had cut that
   sentence from the walkthrough Kevin asked for (605 of 1,270 characters went out).
6. `is_invitation`: Chief asking the person for something is not an action. Filed as one, it withheld a
   whole answer on the call.
7. `STREAM_REVIEW_EVIDENCE_CHARS` 24,000 → 36,000.

Checks: `__tests__/test_chief_early_check_harmless.py` (26), two fixtures resized past the new limit
(`test_chief_connected_stream.py`, `test_chief_early_check_rows.py`), and the 108 test files that touch
the answer check (two workers).

Chief impact: the answer check and one clause of the early check's instructions; no new verb.
