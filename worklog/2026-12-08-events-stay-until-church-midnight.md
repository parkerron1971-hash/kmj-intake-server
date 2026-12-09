---
title: An event stays listed, and takes an answer, until midnight on the church's own clock
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "yes fix the early cutoff next and push to every church"
status: PR open; merges when CI is green (Kevin asked for every church)
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New line)]
migrations: []
left_undone:
  - "Today's devotional and today's reading still turn over on the server's clock (date.today() in member_portal_devotionals, member_portal_reading, member_portal_bible, member_lumen_plans): the next day's shows from 7 PM Eastern in winter. Found in the sweep here; its own change, because a member's progress is kept by that date."
  - "On a PC set to Eastern, three tests in __tests__/test_celebrations.py fail after 7 PM: they mix the PC's date with UTC. CI runs on UTC and passes. Not touched here."
decisions:
  - "One helper, events_rsvp_router.church_today, on the clock the member app's pages already read (church_checkin.church_zone_name; New York when the church saved none). build_occasions uses it by business_id when no day is given, so a new caller can't fall back to the server's date."
  - "Pages that hold the church's row read nothing new. The member app's list only has the id: one small read, kept ten minutes (member_cache.zones). A failed read means New York and isn't kept, so it never hides tonight's event."
  - "No switch: a fix to lists already on for every church."
related: [2026-12-08-connect-shows-events.md]
---
The server runs on UTC, where 7 PM in New York (in winter) and 4 PM in Los
Angeles are already tomorrow. An evening event left Home, Connect, Events and
the public events page before it began; "I'm coming" said it was past, and a
ticketed sign-up closed.

Now on the church's own day: `events_rsvp_router.build_occasions` (the member
app, the public page and the site's events section, the text room's facts,
the events page Chief names), `member_portal_church.member_rsvp`, and
`church_event_signups.public_view`. The words went with them: Today, Tomorrow
and "in 3 days" on Live, Watch and today's-look Home and Events, and Live's
Coming up (the review of this PR found that one).

Tests: `__tests__/test_events_church_midnight.py`, at 8:30 PM and 12:01 AM in
New York and Los Angeles; all red on the server's clock.
