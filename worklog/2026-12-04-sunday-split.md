---
title: Sunday plans, Church Savvy runs (M-16), server half
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin says 'go with the suggestions' for all 7, so build it. This is mission M-16; you do step 1."
status: in progress
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["the app half (solutionist-studio, M-16 PRs)", "SUNDAY_SPLIT off until Kevin tries it: set owner, then on for every church"]
decisions: ["Church Savvy keeps its own address with the same sign-in", "a plan change during a service applies at the next item by itself", "one launch for every church, built dark behind SUNDAY_SPLIT"]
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
