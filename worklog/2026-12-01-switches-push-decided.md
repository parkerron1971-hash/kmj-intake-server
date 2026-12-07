---
title: Push for every church, the decided three (New here, ChurchSavvy plans, office reminders)
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-12-01 (via KAI): YES to the push list: "PR 2 (push, group a): NEW_HERE -> on (plus a What''s New entry, Guests can text NEW); CHURCHSAVVY_BILLING -> on (first, the read-only check that no business has settings.churchsavvy_only); CHURCH_TELLS -> on"'
status: PR open, merge on green
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry, after this is live)]
migrations: []
left_undone:
  - "RAILWAY: CHURCHSAVVY_BILLING=owner is set on BOTH kmj-intake-server and kmj-intake-worker. A Railway value beats the code default, so ChurchSavvy plans stay owner-only until Kevin deletes that variable (or sets it to on) on both services. No Railway change was made here"
  - "The What's New entry for New here goes in a frontend PR once this is live (frontend PRs merge at once)"
decisions:
  - "Read-only check first, 2026-12-01 in the SQL editor: 0 businesses have settings.churchsavvy_only (0 true, 0 with a ChurchSavvy plan). Turning ChurchSavvy billing on holds nobody today"
  - "NEW_HERE on lets each church turn New here on (settings.new_here.on, plus its own active number); nothing is texted by itself. It is what the Welcome Path's texts (GUEST_PATH, on for every church since 2026-11-22) were waiting on"
  - "CHURCH_TELLS on: the plan Kevin approved 2026-11-21 (Love City first, then every church); 10 days live at Love City"
  - "conftest keeps the suite at the old values (owner, owner, off), the same pattern as PR 1; each switch's own test pins that unset is now on"
related: [2026-12-01-switches-code-defaults-match-live.md, 2026-11-14-new-here-guest-texts.md, 2026-11-21-church-tells.md, 2026-11-13-churchsavvy-included.md]
---
The audit (`kai/reviews/love-city-only-switches.md`, group a) found three switches Kevin had decided for every
church that were never turned on. Their code defaults are now `on`: `NEW_HERE`, `CHURCH_TELLS`,
`CHURCHSAVVY_BILLING`. A church that never turned New here on sees no change until it does.
