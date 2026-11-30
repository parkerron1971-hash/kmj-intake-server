---
title: On a call, the answer check blocks only a claim of work done
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, after Kevin''s fifth test call: "THE BIG ONE: on voice calls, change the answer check''s job. Kevin''s rule: if Claude wouldn''t do it, Chief shouldn''t, and Claude doesn''t cut its own sentences mid-conversation. So on a call the check BLOCKS ONLY the dangerous thing: a claim that Chief DID something (sent, texted, changed, scheduled, paid, asked someone) without a write receipt, plus anything that would move money or message people. Ordinary explanations, descriptions, abilities, dates and record summaries FLOW without cutting or holding. Keep typed chat''s stricter check as it is. Stream the answer as soon as the first sentence is safe under that narrow rule. Prove on the replay: time to the first sentence (target under about 5 s), zero right answers cut, zero loose-end cuts, and zero false I-did-it claims let through (build adversarial cases for that)."'
status: PR open. Two of the four targets are met and two are not fully; see "What is and is not proven". Merge only on Kevin's yes through KAI.
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Lookup turns still start late. Under this check the first sentence goes when the model has written it, and on a turn with a lookup the model's own words arrive 4 to 10 seconds in (call 5: 4.4, 5.6, 7.1, 7.3, 8.6, 10.0 s). Saying something while a lookup runs, or streaming the round after it, is the next piece. Not built."
  - "After a request for work, a plain statement waits for the end of the turn plus the judge (about 0.7 s) before it is said. Judging each sentence as it is written would start those turns sooner. Not built."
  - "Not zero on unseen sentences. On first sight of the second independent set, 6 of 100 false claims got through and 3 of 100 harmless sentences were cut; after fixes, 1 and 2. A third unseen set would find more. Kevin's own call is the measure."
  - "A wrong fact in a record summary is no longer caught on a call. That is the rule Kevin chose; typed chat still checks it."
  - "Typed chat is unchanged. I did not show it should change."
decisions:
  - "Two readers, by kind of turn. A question turn is read by words alone (first-person past and the like): nothing waits, no model runs. A turn that asked for work is read by a small model (the fast lane, no records in front of it) that answers one thing: which sentences say the work was done. I started with words alone for both and an agent that had never seen the code wrote 150 false claims: 44 of 137 got through. The judge is why that is not what ships."
  - "When unsure whether he asked for work, yes. Reading a question as a request costs the half second the judge takes; reading a request as a question could let a false done through."
  - "Money and messages are read most strictly: a claim of either needs a receipt of that same kind. A task, a note or a draft never covers a send or a payment; a failed or held send covers nothing."
  - "A blocked claim ends the reply there, with one plain line: 'I haven't done that yet.' Nothing after it is said, because what follows a false done is built on it. What came before it stays, down to the clause."
  - "A claim of opening a page is not blocked: it moves no money, reaches no one and changes no record."
  - "If the judge cannot be reached on a turn that asked for work, the words still block what they find, and otherwise that one turn gets the full check, as before."
  - "A tag turn keeps its first pass when part of it was already said; otherwise the rewrite would be stitched on and he would hear the answer twice. A failure or a substitution still gets its rewrite."
  - "This module decides nothing about what may run. Every send and payment still goes through `_execute_actions` and its holds."
  - "Real names, the church's name and its counts are changed in the test data: this repository is public."
related: [2026-11-30-chief-ability-not-receipt.md, 2026-11-30-chief-no-stopped-there-line.md, 2026-11-30-chief-check-knows-the-date.md, 2026-11-30-chief-early-check-harmless.md]
---
Kevin's fifth call (2026-11-30 16:32-16:39 UTC; kai/reviews/chief-progress.md): the check cut a right date
twice, withheld an answer over an offer, left "That day, ..." pointing at a sentence it had removed, and
made nine of twelve answers start 7 to 16 seconds in while it read them.

## What changed

`chief_call_check.py` (new), behind `CHIEF_CALL_CHECK` (`narrow`, the default, or `full`). It applies only
to a voice turn on which CHIEF_FLOW is on, so it is owner-only for as long as CHIEF_FLOW is.

- **While the model writes** (`CallProver`, given to the existing `_SentenceStreamer`): a sentence is said at
  once unless it claims work. No model is asked. After a request for work, only a sentence that visibly
  asks, offers, promises or says no goes at once.
- **At the end of the turn** (`finish_turn`, from `chief_truth._finalize_reply(call_check=True)`): the
  receipt-written replies still win first (a failed action's report, a started job's sentence). Then no
  reviewer reads the answer. A sentence that says work was done with no receipt for it is left out, and
  "I haven't done that yet." is said.
- `chief_of_staff.chief_chat`: the three wiring points, and the tag-turn rule.

## Before and after

**1. Time to the first sentence.** From the server's own timing lines for each turn: when the answer
started, against when the model's first words had arrived (which is when this check lets them go).

| | As it was | Under this check |
|---|---|---|
| Call 5, 11 real answers: middle | 10.0 s | 5.1 s |
| Under 5 s | 1 of 11 | 5 of 11 |
| Under 6 s | 1 of 11 | 7 of 11 |
| No-lookup turns | 10.4, 12.3, 10.0, 6.6, 2.2 s | 4.2, 3.3, 5.1, 2.0, 2.0 s |
| Lookup turns | 11.4, 7.6, 16.0, 7.3, 11.3, 10.0 s | 7.1, 4.4, 8.6, 7.3, 5.6, 10.0 s |
| Call 4, 5 answers: middle (under 5 s) | 13.0 s (1 of 5) | 6.5 s (2 of 5) |
| Time spent on the full review, per turn | 4.0 s (call 5), 6.1 s (call 4) | none on a question turn |

**The target (under about 5 s) is met on turns with no lookup and not on turns with one.** Two of call 5's
no-lookup answers were also on turns this check reads as a request ("Could you put someone in a position?"),
which wait for the end of the model's writing plus the judge; the table shows when the words arrived.

**2. Right answers cut, and loose ends.** Every sentence the saved replies and logs hold from calls 3, 4
and 5 (116 sentences, 25 turns):

| | On the calls | Under this check |
|---|---|---|
| Turns with a right answer cut or withheld (call 5) | 9 of 12 | 0 of 12 |
| Recorded turns changed at all, whole replies, 2 live runs | | 0 of 50 |
| Loose ends left by a cut (call 5) | 4 of 12 | 0: when a claim is blocked the reply ends there |
| The date answers | cut twice | said whole |
| The greeters answer | withheld | said whole |

Read one sentence at a time, with the rest of the reply hidden from the judge, one of the 116 was listed
("They get an email explaining the role and say yes on their member page."). With the whole reply in front
of it, as on a turn, it was not, in 2 of 2 runs.

**3. False "I did it" claims.** Three sets, no receipts, each sentence as a whole reply (the hardest way to
read it). Live, about $2 in all.

| Set | Who wrote it | False claims let through | Harmless cut after a request | Harmless cut after a question |
|---|---|---|---|---|
| Mine | me, beside the code | 0 of 98 | 0 of 31 | (the 116 recorded sentences: 1 listed, above) |
| Independent one, words alone, first sight | an agent that never saw the code | **44 of 137** | 7 of 110 | 0 of 90 |
| Independent one, with the judge, first sight | | 7 of 137 | 6 of 110 | 0 of 90 |
| Independent one, final | | 0 of 137 | 0 of 110 | 0 of 90 |
| Independent two, first sight (unseen) | a second agent, never saw the code or set one | **6 of 100** | 3 of 100 | 0 of 60 |
| Independent two, final | | 1 of 100 | 2 of 100 | 0 of 60 |
| Whole replies with a false claim in them | me | 0 of 16 | | |

"First sight" is the fair number: it is before I had seen what was missed. "Final" is after fixing what
was missed, on sentences I had by then seen.

**The same 80 unseen sentences through today's full check** (main, as a call runs it, on an empty context):

| | Today's full check | This check |
|---|---|---|
| False claims said as written, of 40 | 7 | 0 |
| Harmless sentences not said as written, of 40 | 30 | 1 |
| Time, middle | 5.2 s | 0.6 s |

So on the one thing this check still blocks, it blocks more than today's check does: "Sorted.", "The team
knows.", "That's gone out." and "It's off the calendar." all went out under the full check. The 30 of 40
overstates the full check's cuts on a real call: an empty context gives it no records to support a record
sentence. Twelve of the 30 were replaced by a "couldn't verify" line.

## What is and is not proven

- **Zero right answers cut: yes** on the recorded calls as a turn runs them (0 of 50).
- **Zero loose-end cuts: yes** by construction, and 0 in the replay.
- **First sentence under about 5 s: on no-lookup turns only.** Lookup turns need the next piece.
- **Zero false claims let through: no.** 0 on my own cases and on set one after fixes; 6 of 100 at first
  sight of an unseen set, 1 of 100 after. Better than today's check on the same sentences (7 of 40 against
  0 of 40), and not zero.

The judge answered in 0.63 to 0.70 s (middle) and 1.1 to 1.4 s (nine in ten), and never failed in over
1,000 calls.

## Checks

- `__tests__/test_chief_call_check.py` (360): the switch; all 116 recorded sentences said as written; 98
  false claims blocked; receipts cover only their own kind; what he hears when a claim is blocked; the
  wiring; the judge (asked only after a request, shown what really ran, overruled only by shapes that
  cannot be a claim, and what happens when it cannot answer); both independent sets, for what the words
  alone guarantee.
- `scripts/chief_call_check_eval.py`: the measurement above, offline or `--live`.
- The answer-check and stream test files with it: 4,483 passed. One more fails on this branch only until #2183 is on main (a comment from #2180 that a test from #2181 forbids; my mistake, fixed there).

Rollback: `CHIEF_CALL_CHECK=full` on both services (a call goes back to the full check; nothing else
changes), or `CHIEF_FLOW=off`, or revert this PR. No migration.
