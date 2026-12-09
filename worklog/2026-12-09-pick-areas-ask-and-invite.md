---
title: Chief asks the owner or an Admin, once a week, to pick areas for office logins, and a new office login is invited with its areas (M-23 step 2, server)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "One small server piece for M-23 step 2, in its own PR: Chief asks the owner or an Admin to pick areas when any active office login has none, or has only areas Chief guessed. W4's line: \"Two office logins still see the whole church because no areas are picked for them: Jordan Ellis and Maria Santos. Want to pick their areas? It's one step on Logins & areas, under Office logins, and nothing else about their logins changes.\" Add a matching line for guessed areas (\"confirm or change\"). Say it once per week at most, not every turn. Also make new invites require an area, per Kevin's call. W4's app PR is #1837."
status: waiting on Kevin
prs: ["kmj-intake-server (this PR)", "solutionist-studio #1837 (the app's ask)"]
migrations: []
left_undone:
  - "This merges after the app's #1837, whose invite form requires an area (it sends areas, or a lane). Before it, the app's No lane invite for anyone but an Admin would get the server's plain 400."
  - "The What's New entry rides with the app (src/core/updates/whatsNew.ts, #1837 or its follow-up)."
decisions:
  - "PICK_AREAS is on for every church from the start (Kevin, 2026-12-09); owner or off on both services is the rollback. The suite keeps owner (conftest), and test_church_pick_areas pins that unset is on."
  - "The ask reads the turn's own role (chief_areas.WHO, already read for the turn) rather than reading it again, so a staff turn costs no extra read; the owner is told by owner_id."
  - "church_pick_areas.turn_line: at a church that keeps its office to areas (CHURCH_AREAS on) where PICK_AREAS is open, for the owner or an Admin only, the turn's tail gets the logins to place: W4's line for logins with no areas picked (by none, never an Admin), and a matching one for logins with only Chief's guess (by guess): \"...see only the areas Chief guessed for them: ... Want to confirm or change them? It's their sheet on Logins & areas, under Office logins...\". The guessed line names the sheet because #1837's row picker is only for logins with none; a guessed row is changed from its sheet."
  - "Once a week at most for each business and login: the shared limiter (rate_limit pick_areas_ask, 1 a week, fail-closed), taken only when there's someone to name, plus a local note so a replica that said it skips the map read for the week. The map (church_areas.build) is read at most once an hour per church per replica; a failed read says nothing."
  - "Names as Logins & areas shows them: the person's name, else the login's email; up to three, then \"and N more\", as #1837's Home card does."
  - "The invite (business_users_router.invite) takes areas beside a lane (InviteBody.areas), cleaned as Logins & areas cleans them (never Giving; a lane wins). Where PICK_AREAS is open, an office login invited at a church that isn't an Admin needs a lane or areas, or the invite is refused before anyone is invited. Areas picked on an invite are kept whatever the switch says."
  - "Chief impact: the turn's tail carries the weekly ask for the owner or an Admin; no new verb (Chief can't place logins; the page does)."
related: [2026-12-09-scheduled-for-later.md]
---
Every office login gets areas its church picked: Chief asks the owner or an Admin once a week, by name, and a new
office login is invited with a lane or its areas.
