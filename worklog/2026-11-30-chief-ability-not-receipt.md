---
title: An ability, an offer or a dated account of the system is not work done
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'KAI, after Kevin''s fifth test call: "Kevin says YES to your fixes 1-3 AND a bigger change. 2. ''I can / I''ll'' is an ability, not a receipt (plus ''I did get'', ''were asked'', ''got rebuilt'' in describing context)." Small PRs, each proven before and after, CHIEF_FLOW still owner-only.'
status: PR open, merge on green (Kevin's yes through KAI)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "'The invoice was sent.' and 'I rebuilt the page.' are NOT read as work done by the past-tense rule, on main or here (the rule needs a letter before 'sent', and misses 'rebuilt'). Found while testing; left alone because this PR only removes false alarms. The call-only check (the next PR) reads them."
  - "Three more of Kevin's fixes are separate PRs: the check knows today's date, the 'couldn't confirm the rest' line goes, and on a call the check blocks only a claim of work done."
decisions:
  - "After a modal, 'to', 'I'll' or a habit word, 'put', 'set', 'set up' and 'let' are base forms. Only the verb right after the modal: 'I can name her, and I set the overseer' is still work done."
  - "'I did' before a verb of seeing, hearing or saying is emphasis. 'I did send it' and a bare 'I did.' still count."
  - "A dated, third-person sentence is history to check as a fact ('On November 28th, the page got rebuilt'). Any first person in it, or no date, keeps the rule. Weekday names and 'yesterday' are not dates here: too close to now."
  - "An offer the reviewer files as an action is held to the list of actions only when the reviewer itself cited that list. I first exempted every offer; three existing tests ('Now I can actually see it', 'Which invoice should I text?') showed that was too wide, so it is narrow."
related: [2026-11-30-chief-early-check-harmless.md, 2026-11-29-chief-negation-not-done.md, 2026-11-29-chief-call-what-can-you-do.md]
---
Kevin's fifth call (2026-11-30 16:32-16:39 UTC, deploy c816c620; kai/reviews/chief-progress.md). Four first
sentences were held and the greeters answer was withheld, ending on "I couldn't confirm the rest of that from
your records, so I stopped there", because words that only look like a past tense were read as "Chief did
this".

Before and after, on the sentences recorded in calls 4 and 5 (offline, the check's own function, free):

| Sentence | Where it bit | main | This PR |
|---|---|---|---|
| "I can put people into leadership." | early check, call 5 turn 2 | work done | not |
| "Here's what I did get." | early check, turn 7 | work done | not |
| "Until they do, I'll say they were asked, never that they lead it." | early check, turn 10 | work done | not |
| "On November 28th, the This Sunday page got rebuilt..." | early check, turn 11 | work done | not |
| "If you tell me who should lead it, I can set them as the lead..." | full check, turn 6: the answer was withheld | work done | not |
| "I can set a group's lead through the leaders page" | the rewrite of turn 6: refused | work done | not |
| Two from call 4 (already fixed by #2175) | | not | not |
| **Read as work done, of 8** | | **6** | **0** |
| **Real claims of work still caught, of 20** | | **20** | **20** |

The 20 real claims include "I set them as the lead.", "I just put her on the schedule.", "I did send it.",
"Anthony has been asked.", "The page got rebuilt." (no date) and "On November 28th, I updated the page."

What changed, all in `chief_truth.py`:

1. `_work_text`: what `_DONE_CLAIM` reads, with four kinds of look-alike set aside (`_BASE_FORM`,
   `_DID_NOTICE`, `_WILL_SAY`, and passives in a sentence `_dated_history` calls history). Used by
   `_says_done`, the instant lane of the early check, and `_reads_as_ability`.
2. `_says_done` reads one sentence at a time, so a date in one sentence never excuses the next.
3. `assess_review`: an offer filed as an action and cited to the list of actions is held to that list.

Tests: `__tests__/test_chief_ability_not_receipt.py` (40). The answer-check files with it: 2,459 passed.
The offline flow eval passes. No live run: nothing here changes what the model writes.

Rollback: revert this PR. No switch, no migration. CHIEF_FLOW is still owner-only.
