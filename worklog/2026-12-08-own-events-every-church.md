---
title: A meeting of your own on your calendar, on for every church (OWN_EVENTS on)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, for Kevin: "push the calendar to every church now", without waiting for the older-meeting fix. OWN_EVENTS launched for every church the way #2314 did REACH_SOCIAL: the default goes from owner to on, and on means every login at a church plus the businesses the platform owner owns (the existing church rule, reach_social.church_here and church_follow_up.is_church). open_for, open_here (which must not read), the verbs, Chief''s line, the read route and What''s New agree; a failed read is a no before any write, and the read route must not answer 404 for one if the app keeps it. Recount the churches with no time zone (read only). Tests: a church the platform owner doesn''t own is on, someone else''s non-church is off, the platform owner''s non-church is on, owner and off still work, one login never sees another''s. Kevin approved the merge once W9 clears it and CI is green.'
status: PR open; merges when W9 clears it and CI is green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The older-meeting gap from Kevin's test call (a meeting saved as a task before the upgrade can't be moved or cancelled as an event): its own small PR on top of this one."
  - "Some churches have no time zone of their own and no owner's profile zone (read only, 2026-12-08; none is the platform owner's; the counts went to KAI, not into this public repo). There Chief asks an owner or admin and sets it on their answer, and tells anyone else who can; nothing was set."
  - "business_access's own failed reads still answer 404 on the read route, as on every route behind it; the app reads again on the next change, range or focus. Only the switch's own reads answer 503."
decisions:
  - "own_events.mode(): on when unset or blank, off for a value it doesn't know. on = a church (reach_social.church_here: the type resolves to the ministry vertical, kept ten minutes) or a business the platform owner owns (member_asks.platform_church); any other business stays off. owner and off as before. Rollback: OWN_EVENTS=owner (the platform owner's own businesses) or OWN_EVENTS=off, on BOTH services. No Railway variable changed: OWN_EVENTS was unset on both services (read 2026-12-08)."
  - "open_here never reads. It says yes where this turn's line gave Chief the verbs for this business (turn_line notes the business in the turn's holder), so a true 'it's on your calendar' is never marked as something Chief can't do, even if the kept answer lapses mid-turn; otherwise the answers this replica keeps (member_asks.platform_church_kept; reach_social.church_kept, new, read-free). Nothing kept and no line: no, never offered on a guess."
  - "own_events.business_open: What's New asks it (platform_updates.switch_on), so the news follows churches, not every business. The app's entry (2026-12-07-your-own-meetings-on-your-calendar: kinds ministry, needs own_events) already reads right for a church and shows once the app's read answers; nothing to change in the app."
  - "The read route: open_answer tells a failed read apart (reach_social.church_answer and owner_answer, each once more after a no). A failed read answers 503 (CANT_TELL): the app then says 'your own events' didn't load and offers Retry (useChurchCalendar, usePastorBand), where a 404 is an empty list with no word. A yes on the second read is a yes."
  - "A failed read before a write is still a no: _signed refuses with NOT_ON and writes nothing, and the turn's line is left out."
  - "Time zones (read only, 2026-12-08): churches with their own zone, with the owner's profile zone (zone_of falls back to it) and with neither were counted; the counts went to KAI, not into this public repo. Tested: an owner or admin is asked and set_business_timezone is sent in the same reply (test_no_time_zone_asks_for_one, test_a_login_that_cant_set_the_zone_is_told_who_can, test_a_zone_just_set_is_read_again)."
  - "The guidebook's Your week chapter drops 'Where your own calendar is turned on' (it is on at every church now); checked 2026-12-08. The switch row, .env.example, chief_of_staff's comments, the MIGRATIONS row and conftest's note say on."
related: [2026-12-08-own-events-owner.md, 2026-12-07-own-timed-events.md, 2026-12-08-reach-social-launch.md]
---
Read first: 2026-12-08-own-events-owner.md (the owner step this morning) and
2026-12-08-reach-social-launch.md (the same launch shape for Reach).

What changes once this deploys: at every church, every login can ask Chief to
put a meeting of their own on their calendar, move it or cancel it, and sees
it on the Calendar and Church Home; What's New tells them. Each login sees
only their own. Businesses the platform owner owns keep it. Any other
business: as today, no verbs, a 404 from the read, nothing in the app.

Rollback: `OWN_EVENTS=owner` (the platform owner's own businesses) or
`OWN_EVENTS=off`, on BOTH services (unset or blank is on now).

Tests: `__tests__/test_own_events.py`, at four made-up businesses (a church
and a non-church, the platform owner's and someone else's), each checking
the turn's line, the verbs the answer check backs, an add, the read route
and What's New: unset is on; a church the platform owner doesn't own is on;
his church and his non-church are on; someone else's non-church is off;
owner is his businesses only; off is off everywhere; at a church one login
never sees, reads, moves or cancels another's; a failed read is a 503 on
the read route, a refusal before a write, and a yes once it reads again;
open_here backs the verbs for the whole turn without a read.
