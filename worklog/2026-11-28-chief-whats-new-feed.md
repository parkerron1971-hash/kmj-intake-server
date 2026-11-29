---
title: Chief knows what changed in the app lately (the What's New feed, M-9 step 3, layer 1)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: "Any changes we do in the system, Chief needs to be aware of, at all times. Find the best approach." Layer 1 of 3: Chief reads the What''s New list'
status: PR open, waiting on cross-review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["switch it on for everyone (CHIEF_WHATS_NEW=on) on a Thursday, after a look at one Love City turn", "a read verb for an update's full words, if title + one line proves too thin", "layers 2 and 3 (the Chief impact rule and its CI check) are their own PR", "step 4: the verbs for group leaders (M-8) and the Sunday hub roles (M-7)"]
decisions: ["the block ends the cached state snapshot, not the uncached tail: it changes at most once a clock hour, so it caches at a tenth of the price", "every replica writes the same block in an hour: rows are read once a clock hour and only updates published before the hour began are listed (a block that differed between replicas would rewrite the snapshot cache every turn)", "the login's own list (platform_updates.for_viewer: kind, role, church areas, one row a group) but NOT the card's join-day or old-news rules: Chief must know the app changed even for a church that joined yesterday", "about 1,000 tokens (CHIEF_WHATS_NEW_TOKENS), newest first, then how many were left out", "a church reads its own words and its menu's names (church_findway), never Operate/Grow", "the answer check reads it (chief_truth context:whats_new)", "'what changed?' and 'any updates?' go to the full turn (model_router), which has the list; Haiku's fast lane doesn't", "switch CHIEF_WHATS_NEW, owner by default (Love City and KMJ) until a Thursday flip"]
related: [2026-11-27-whats-new-ledger.md, 2026-11-27-whats-new-import.md, solutionist-studio:worklog/2026-11-27-whats-new-card.md]
---
Read both work logs first: the What's New rework lists "Chief's whats_new
tool (backend step)" as undone, and nothing had started it. This is that
step, as a block rather than a tool, so Chief also uses it when a question
touches something that changed (a tool is only called when Chief already
suspects it should).

`chief_whats_new.py` builds WHAT CHANGED IN THE APP LATELY: the last 30 days
of published updates this login would see, title and one line each, with a
short rule (answer "what's new?" from it; something listed already works the
new way; the list is not a list of what Chief can do). `chief_prompt` puts
it at the end of the state snapshot; `chief_chat` reads it beside the
church fact sheet and records it for the answer check. A read that fails is
no block, asked again after five minutes. The migration was applied on
2026-11-28 (705 published updates); a read-only run with production's
settings built each of the platform owner's four churches a block of about
990 tokens: 18 updates, M-8 and M-7 at the top, then "and 103 older". Checks:
`__tests__/test_chief_whats_new.py` (14), plus the cache and prompt-shape
suites unchanged.
