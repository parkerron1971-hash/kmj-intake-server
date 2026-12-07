---
title: Merging two records brings every check-in, even when both were at one service
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin said yes to fixing both: a merge can leave check-ins behind, and merged people still show in the Add list in Groups'
status: shipped
prs: [kmj-intake-server#2294, solutionist-studio#1811]
migrations: []
left_undone:
  - "#2006 (open since 2026-11-20, a failing test) also edits merge(): it hides the old record before moving rows. Whoever picks it up keeps _move in the loop"
  - "The kept record keeps its own email; the other record's email stays only on the hidden record"
  - "A check-in both records have stays on the hidden record, so that service counts them twice until the office removes one"
decisions:
  - "A refused move is retried without the rows the kept record already has (ONCE: attendance, group_members, household_adults, serve_trained, church_pledges)"
  - "A shared service is not reported as left, it is the same Sunday; a shared group, family, place or pledge is, because the two can differ"
  - "Still nothing is deleted"
related: [2026-11-20-roll-edit-in-place.md]
---
`church_roll_edit.merge` moved each table in one PATCH. The database keeps a
person once per service, so one shared service refused the whole table and
every earlier check-in stayed on the hidden record.
