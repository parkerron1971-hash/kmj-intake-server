---
title: The roll's writes never call a failed save saved
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin: yes, do both, start with #2006 (open since 2026-11-20 from the review of #2004, stuck on a test that read the clock)'
status: shipped
prs: [kmj-intake-server#2006]
migrations: []
left_undone:
  - "The app has to show the warning these routes send back (it drops it today): its own PR in solutionist-studio"
decisions:
  - "A family move writes the new family first and takes the old row out after. A join that stops halfway says so and the next try finishes it; a start that stops halfway takes the new family back, so tries don't pile up families."
  - "A grade or an allergy that didn't save is never in saved. On a new family, an allergy that didn't save is in the warning, with or without the family."
  - "A merge still hides the other record last. #2006 first hid it before the rows moved; a merge cut off after that left its rows on a record nobody could see or merge again. Hidden last, both stay on the roll and merging again finishes it. A move that fails is tried once more before the record is hidden."
  - "Splitting a record that holds two people says when they aren't in one family."
  - "A read that failed is never 'not a child': a child would have been filed as an adult."
  - "of, the, and, for stay small inside a name (House of Mercy), never as its first or last word."
related: [2026-11-20-roll-edit-in-place.md, 2026-12-06-merge-moves-check-ins.md]
---
Follow-up to #2004 from its review, and to #2006's own review (two points).
The failure tests use the fake the way Supabase answers a failed write (None,
False).
