---
title: Sunday plans, Church Savvy runs (M-16), server half
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin says 'go with the suggestions' for all 7, so build it. This is mission M-16; you do step 1."
status: shipped dark; review fixes in progress
prs: [kmj-intake-server#2254, kmj-intake-server (review fixes: one copy of the plan, slides in the week)]
migrations: []
left_undone: ["SUNDAY_SPLIT off until Kevin tries it: set owner, then on for every church"]
decisions: ["Church Savvy keeps its own address with the same sign-in", "a plan change during a service applies at the next item by itself", "one launch for every church, built dark behind SUNDAY_SPLIT", "decision 8 (Kevin, 2026-12-04): media and tech build slides in the week, slides only; the items and their order stay the planner's"]
related: [2026-11-27-m7-sunday-hub-backend.md]
---
The server side of the split is small. `sunday_split.py` holds the switch,
`SUNDAY_SPLIT` (off | owner | on, default off while it is built; it needs
SUNDAY_HUB). `/worship/status` says `sunday_split: true` to a login it is on
for, and the app draws the split screens. The booth's live poll,
`GET /worship/live?service_id=…`, carries `plan_rev`, the plan's last save
and its live-changes mark, so a plan edited in the Sunday tab reaches the
booth in about two seconds instead of on its 20-second re-read. The row is
read at most once every 2 seconds per service; a save through this server
(the plan route, live-ok, taking a Sunday out) tells the cache at once.

No migration, no new role: M-7's walls decide every read and write. The
design is kai/reviews/sunday-plan-vs-booth.md; the app half is the
solutionist-studio M-16 PRs.

Review fixes (kai/reviews/M-16-review.md):
- One copy of the plan (must-fix 1): `PUT /worship/services/{id}` takes
  `if_updated_at`, the copy the page read or last saved. A save from an older
  copy is refused with a 409 and writes nothing, and two saves at the same moment
  can't both land (the PATCH also matches `updated_at`). The app reads the plan
  again, puts its own changes back on top and saves once more. A page that
  doesn't send it saves as before.
- Slides in the week (decision 8, `sunday_live._slides_scope`): with
  SUNDAY_SPLIT on, Booth, Media and Media & tech may save a Sunday nobody opened
  if the items are the same, in the same order, and only what's on the slides
  changed. Who, minutes, notes, team, a section's name, an announcement's words
  and the Sunday's name and time stay the planner's (a name and time sent back
  unchanged are fine). On a Sunday the pastor opened, M-7's rule is unchanged.
  The services list says `can_slides: true` to such a login, so Church Savvy's
  Build opens the slides and locks the order.
  Tests: `__tests__/test_sunday_split.py`.
