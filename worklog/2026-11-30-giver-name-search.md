---
title: Giver type-ahead search - find a giver by typing their name (server)
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "When the treasurer or I record a gift, picking the giver means scrolling a whole list. Make it so we type their name and matching names pop up as we type (or at least a searchable drop-down)."
status: in progress
prs: [kmj-intake-server (this PR), solutionist-studio (giver-name-typeahead)]
migrations: []
left_undone: []
decisions: ["GET /giving/{business_id}/people?q=&limit=&offset= sits behind the gift ledger's own doors (giving_records.require_finance at see, then church_keys.wall giving_money): the people who may record a gift are the people who may search", "every typed word must be in the name or the email, any order; punctuation PostgREST or LIKE would read is dropped, so typing can't change the filter", "20 a page (max 50), alphabetical, has_more; the database pages, never the server", "each person comes back with email + household name to tell two John Smiths apart; a failed household read leaves it blank, a failed contacts read is a 503, never an empty list", "no index migration: a church's contacts are already narrowed by business_id, thousands of rows is a small scan"]
related: [solutionist-studio:worklog/2026-11-30-giver-name-typeahead.md]
---
`giving_people.py` (the search), the route in `giving_router.py`,
`__tests__/test_giving_people.py` (made-up people: words in any order, only
this church, paging over 3,000, clamped page size, punctuation, the 503,
the doors asked before any read). The app's shared PersonPicker calls it
from Record a gift, Correct, the service-count rows and the pledge form.
