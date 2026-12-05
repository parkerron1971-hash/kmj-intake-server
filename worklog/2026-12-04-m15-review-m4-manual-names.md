---
title: The shared manual names only made-up people, and a wider guard holds it (M-15 review, M4)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from the M-15 cross-review (kai/reviews/M-15-review.md): M4, remove the real Love City admin''s full name from the shared manual (chief_prompt.py:2327) and add it to the made-up-names guard. Small PR, merged after green (Kevin confirms).'
status: shipped
prs: [kmj-intake-server#2272]
migrations: []
left_undone:
  - "Test fixtures still use some of Love City's real names and its street address as test data (for example test_church_duties.py, test_chief_church_assignments.py, test_business_faq.py). They never reach a prompt, but the repo is public: a separate clean-up if Kevin wants it"
decisions:
  - "The admin's name is gone from the manual, and the guard was widened rather than given her name: a list of real names in the repo would itself publish them. The new guard catches any person-shaped name in the shared text (a titled name, a person field's value, a list of people, \"X's now\", \"Hey X!\") whose words aren't all from MADE_UP"
  - "The six names the review asked Kevin to confirm (Minister Ray, Deacon Brown, Dana Johnson, Grace Holloway, Marcus Thompson, Marcus Webb) and Deacon Harris and Sandra were replaced with made-up ones rather than waiting on his answer: an example's name changes nothing Chief does"
  - "Love City's street address in the events example (create_module_entry) is now a made-up one"
  - "\"Marcus\" alone stays: the business manual's one example client, by first name, now in MADE_UP"
  - "The guard reads _build_system_prompt (not the whole module, whose comments name the platform owner as examples of name handling), the lean brief, the playbooks, the guidebook's church chapters and the church skills"
related: [2026-12-04-m15-review-m2-switched-off-promises.md]
---
The cross-review's M4: Love City's real office login's full name was in the manual every business's Chief reads
(the `suggest_work_change` example), and #2217's test didn't see it. Its pattern caught a `"to":` only when the name
started with "Pastor".

## What changed

- `chief_prompt.py`: the example now says "Kids check-in is Ruth's now" and `"to":"Ruth Okafor"`. Every other example
  person the review listed is now made up as well (Minister Reyes, Deacon Ortiz, Deacon Price, Dana Reed, Lena Brooks,
  Sam Ortiz, Tom Reyes, Alma). The events example's address is made up.
- `__tests__/test_chief_people_words.py`: `test_every_person_shaped_name_in_the_shared_text_is_made_up` over the
  manual's function, the lean brief, the playbooks, the guidebook's church chapters and the church skills. A second
  test pins the shapes the old guard missed.
- `__tests__/test_chief_map.py`: the change_map example it checks for is now "Make Deacon Ortiz the overseer of Youth".

## Proof

- The new guard, run against main's manual, names every one of the real or unconfirmed names. On this branch it finds
  none.
- 326 pass across the people-words, map, assignments, map asks, capability, contract, roster and builds tests.
