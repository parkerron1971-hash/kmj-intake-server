---
title: On a call, ordinary talk is said at once and a cut never leaves half an answer
date: 2026-11-29
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, after his third test call at Love City: "the I couldn''t confirm my answer sounds bad, seems like Chief is broken ... the feedback should already flow like a normal conversation." He said yes to three of the five changes I proposed: let ordinary talk straight through, short answers on every call turn, and no "couldn''t confirm" line when a cut leaves little.'
status: PR open, not merged (CHIEF_FLOW stays owner; Kevin calls again after it is in)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Check each sentence as it is written, past the first two, and skip one that fails instead of holding the rest (the 5-6 s wait at the end of every turn). The big one; needs its own design."
  - "Give the writer the same list of actions the checker uses, so it stops offering what will be cut."
  - "A phrase quoted back from the caller ('\"Rows and alleys\" could be a few different things') is still held: the early check has no way to know the capital is the caller's own word."
  - "Time to first words on a real call is still to be read from Kevin's next call (`reply review kept N of M characters`, `[voice flow] first_answer_text_ms`); the offline replay of the three failed calls is in kai/reviews/chief-progress.md."
  - "Chief's drafts are not stored, so a cut can only be read from the log lines; the call-3 cases here are rebuilt from the saved replies."
decisions:
  - "No 40% floor on the clean-up and no added line. A floor turns a short true answer into 'couldn't confirm'; Kevin wants neither. What goes out is whole sentences with nothing left pointing at a cut one, however short."
  - "The opener list is narrow on purpose: words of ordinary talk only. Number words, how-many words ('Most', 'Everyone') and 'We've' stay read as names, because that is what holds the claim they open for the reviewer. Only what is said early skips them; the whole-reply fast lane is untouched."
  - "A bare list label goes with its cut heading; a list item that is a sentence of its own stays (test_business_faq)."
  - "No length line. I built one (the discretion rule again, as the last line of the call's block) and measured it live on 2026-11-30, 15 cases on a fictional church: 819 words in all without it, 890 with it; replies over four sentences 6 without, 5 with. Not clearly better, so it was taken out before the merge. Short answers on a call are still unsolved."
related: [2026-11-29-chief-cut-not-withhold.md, 2026-11-29-chief-log-refused-sentence.md, 2026-11-29-chief-call-what-can-you-do.md, 2026-11-28-chief-flow-conversation-cues.md]
---
Kevin's third test call (2026-11-29, 10:10-10:14 UTC, four turns, on the code with #2153-#2156 and before
#2158/#2140). Read-only diagnosis from `chief_conversations`, `model_route_log`, `voice_turn_log` and the
Railway logs of the three deployments the call crossed (the server restarted twice during it).

What he heard, and why:

- "What can you do with roles and leaders?": drafted at 1,168 characters, 215 delivered: "Quite a bit, and it
  splits into reading, changing, and asking. Or I can stage it so it waits for your yes first. Would you like
  me to pull up the leaders map ...?". The trim's 40% floor does not cover the clean-up that follows it
  (`_clean_review_gaps`), which cut every doubted sentence and sent the rest.
- "can you also delete positions?": "For a person's seat, If you'd like to see a change before it happens, ..."
  and "Here is what's actually open." with nothing after it. A claim the reviewer quotes across a sentence
  break was cut as its bare words (`_sentence_containing` fell back to the quote itself).
- The answer started at 12.2 s, 15.9 s and 21.4 s. Four first sentences were held by the early check; "Quite
  a bit, ..." as `name_not_in_record` because a capitalised first word is read as a name ("Partly", "Eleven"
  the same).

What changed:

1. `chief_truth._STREAM_OPENERS` gains the words of ordinary talk ("Quite", "Partly", "Maybe", "Well",
   "Thanks", "Tell", ...), and the early check's own name tests use them too (`_stream_names` in
   `_names_in_quoted_item`, `_offer_only`, the uncited-sentence test).
2. `_sentences_covering`: a doubted claim is cut as the whole sentence or sentences that carry it, in the trim
   and in the clean-up. One that can't be found in one piece is withheld as before, now with its own log line.
3. `_mend_after_cuts`: after the cuts, a sentence that only announced a cut one goes with it ("it splits
   into ...", "Here is what's ...", a heading whose whole list went), a bare list label goes with its cut
   heading, an "Or ..." goes with its other half, and "And"/"But" lose only that word. Never a sentence that
   says work was done. The rest is re-checked as before.
4. `reply review kept N of M characters after the cuts` is logged, because the cut count alone hid 215 of 1,168.
5. `_stitch_after_stream`: when the check cut a sentence before one that was already said, the reply on file
   no longer repeats what was said.

Checks: `__tests__/test_chief_call_ordinary_talk.py` (28, the call's sentences rebuilt), and the 107 test files that touch the answer
check (2,398 passed, two workers).

Chief impact: the answer check only; no prompt change and no new verb.
