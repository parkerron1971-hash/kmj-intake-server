---
title: At a church, Chief says members and guests, never clients
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI: "Chief keeps calling church MEMBERS clients. Clients must only be used for practitioner or business accounts, never for a church." Count it in the logs, find where the word comes from, fix it at the source, with a test and an eval case.'
status: PR open; Kevin said yes to merging it once the before-and-after is shown (kai/reviews/chief-progress.md)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The manual Chief reads still contains the word (verb names like create_client_form, rename_term's list of terms, examples for other trades). It is one cached text for every business, and the rule tells a church's Chief not to repeat it; saved replies show that works (0 of 354)."
  - "No second rule in the prompt for the call's first line and the quick lane. I built one and measured it live (2026-11-30, a fictional church, 63 cents in all): the first line said the word 0 of 48 times without it and 0 of 48 with it, and 0 of 30 replies either way. Not clearly better, so it is not in this PR."
  - "Lookup results are reworded only in their label and their own sentence, never in rows of data or in mail, texts and notes. A lookup that puts the word inside a row still shows it to the model, which has the rule."
  - "The older headline writer (chief_headline, behind its rollback switch) is not given the rule."
  - "The screens: this is the backend only. A screen that says Clients at a church is the app's useTerm list (FE)."
decisions:
  - "One module, church_words: say() (a server-written line) and slips() (the eval's check and the turn's count). The words come from vertical_terminology's church list, the mirror of the screens' useTerm, so they can't drift."
  - "A card's column headings are one list shared by every business: a church gets a copy with its words, the list is never changed."
  - "say() never touches quotation marks, links, addresses or ids, and say_results() never touches someone else's writing: a word in a member's email is theirs."
  - "A slip in a church reply is counted in the log ([chief church words], business and count only), not rewritten: rewriting a model's sentence could change what it means ('members and guests, not clients')."
  - "CHURCH_WORDS=off is the rollback. No other business is touched."
related: [2026-11-29-chief-call-ordinary-talk.md]
---
What the records showed, read-only (chief_conversations, service role):

| Window | Churches with replies | Saved replies | Replies with "client(s)" | The model calling people clients |
|---|---|---|---|---|
| 14 days to 11-30 | 2 | 134 | 1 ("members and guests, not clients": correct) | 0 |
| 60 days to 11-30 | 5 | 354 | 3 | 0 |

The other two of the three were one server-written line, six times, at one church on 11-07: "FAQ added: ...
live on the website FAQ and in my answers to clients." (that line has since been reworded). Notifications
(272 church rows), activity (59) and scheduled actions (11) in 14 days: none. Nobody at a church typed the word.

So the rule the model reads (chief_prompt, #1831, 11-13) works, and the word reaches a church from what never
read it:

1. Lines the server writes: 1,092 string literals in 244 files say client(s). At a church they surface as an
   action's label or result ("New client form", "Client forms — none yet") and as a step line: a verb with
   no phrase of its own is shown by its name ("List client forms", "Update client form").
2. The cards Chief shows: the invoice and booking lists have a column headed "Client" at every business.
3. What a lookup hands the model ("Clients (3): ...").

The call's first line and the quick lane are told only "a small-business owner's app", and their words are
not saved, so I tested them live instead: 96 first lines and 30 replies at a fictional church, none said it.

The fix: `church_words.py`.

- `say()` on every step line, every action's label and result (`_execute_actions`), every mid-turn
  lookup's label and result (`chief_tool_loop.execute_tool_use`), and a card's title, spoken line and
  column headings, for a church only.
- `slips()` counts a church reply that calls its people clients: one log line per turn that has any.
- `scripts/chief_flow_eval.py`: every live case (a fictional church) now fails on the word, two cases put
  it in front of Chief the way a lookup does, and the offline half has a church_words case.

Checks: `__tests__/test_chief_church_words.py` (33), `test_chief_flow_eval.py`, and the 83 test files that
touch the prompt, the steps and the lookups (2,101 passed on the last run, two workers).

Chief impact: what Chief's actions, lookups and cards say at a church; no prompt change and no new verb.
