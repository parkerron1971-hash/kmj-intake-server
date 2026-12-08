---
title: A meeting of your own on your calendar, on for the platform owner's own businesses (OWN_EVENTS owner)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, for Kevin: "turn on my calendar": OWN_EVENTS on for the businesses the platform owner owns, and nobody else yet. Change own_events.mode()''s default from off to owner, keep an unrecognised value meaning off, update whatever else states the default, no What''s New entry other churches would see, and tests (one of his businesses gets the verbs and the read route, another church gets neither, off still turns it all off, one login never sees another''s events at a business he owns). Kevin approved the merge once W9 clears it and CI is green.'
status: PR open; merges after the launch (#2314), before #2315
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Kevin adds the first event himself, on a call: no test event goes on his real calendar."
  - "Pushing it to every church is a later small PR (default on), on Kevin's word."
  - "Facebook, still Kevin's: remove the Solutionist app (Settings, Business integrations) to revoke the old Page tokens there too; then the META_* OAuth settings the cleanup file names can come out of Railway."
decisions:
  - "own_events.mode(): owner when unset or blank, off for a value it doesn't know (as before). The rollback is OWN_EVENTS=off on both services, since a blank or deleted value now means owner. No Railway variable changed: OWN_EVENTS was unset on both services when read (2026-12-08)."
  - "feature_switches.json: owner_since 2026-12-08 and the try-it line (Kevin's call: a staff meeting tomorrow at 7 PM, moved to 2 PM, then cancelled). The .env.example line, chief_of_staff's import comment and the MIGRATIONS row say owner now."
  - "The suite keeps off as it was written (conftest), as SUNDAY_SPLIT and CHURCH_DOCUMENTS did; test_own_events pins that unset is owner."
  - "The guidebook's Your week chapter already says 'Where your own calendar is turned on', so it stays as it is. Chief's verbs follow open_here (member_asks' kept answer), so they show only at the platform owner's businesses."
  - "The app half (solutionist-studio#1818, live) needs nothing more: it shows own events where GET /own-events/mine answers and none on a 404, and its What's New entry waits on that same answer (needs own_events), so another church never sees the news."
  - "Time zones (read only, 2026-12-08): none of the platform owner's churches has one of its own, and each gets the owner's own profile zone, which zone_of reads next, so none refuses. Nothing written; the names went to KAI, not into this public repo."
  - "docs/MIGRATIONS.md also records the 2026-12-07 Facebook cleanup as applied (Kevin ran it; read after, counts only), as KAI asked for the next PR touching the ledger."
related: [2026-12-07-own-timed-events.md]
---
Read first: the backend half's log (2026-12-07-own-timed-events.md) and the
app half's (solutionist-studio worklog 2026-12-07-your-own-meetings-on-the-calendar.md).

What changes once this deploys: at a business the platform owner owns,
every login there can ask Chief to put a meeting of their own on their
calendar, move it or cancel it, and sees it on the Calendar and Church Home.
Each login sees only their own. Every other business: as today, no verbs, a
404 from the read, nothing in the app.

Rollback: `OWN_EVENTS=off` on BOTH services (unset or blank is owner now).

Tests: `__tests__/test_own_events.py`: unset is owner and an unknown value
is off; one of the platform owner's businesses gets the verbs, the turn's
line, an add and the read route; another church gets neither (no verbs, a
refusal with nothing written, 404); off turns it all off there; and at a
business he owns, one login never sees, reads or cancels another's.
Rehearsed with the default back at off: the three owner tests fail.
