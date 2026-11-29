---
title: The early sentence check gets the list of actions, so "I can ..." is spoken without waiting
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, after a voice call with Chief at Love City ("got stuck", "improve the conversation"); KAI: build PR D after A'
status: shipped
prs: [kmj-intake-server#2134]
migrations: []
left_undone:
  - "M-9 step 2 (natural flow: short in-context opener, spoken failure line, answer-length discretion, conversation cues) is the next PRs, behind a switch"
decisions:
  - "The list of actions is offered to the early check only for a sentence that is Chief's own 'I can / I'll / want me to' with no name, figure, state, absence, standing claim or work done (_offer_only); the code re-checks that after the reviewer cites it, whoever supplied the list"
  - "The early reviewer prompt gains one line on what a capability source can back"
related: [2026-11-28-chief-ability-in-its-sentence.md]
---
On Kevin's call (request fc8e176a) the early check let the first sentence
through and then held "For a leader role, I can ask the person." as
not_supported: the list of actions was only ever given to the full review,
so the rest of the spoken answer waited about 4-5 s for it. The early check
reviews a whole sentence as one claim, so the list may back it only when
nothing in it is about the records. Tests:
`test_chief_early_check_capability.py`.
