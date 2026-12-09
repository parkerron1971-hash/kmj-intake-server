---
title: The members app's Connect tab shows the church's events at the top
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "look at where in the app under connect that any events actually appears, because people can't see it until they click it from home ... fix and push to every church"
status: PR open; merges when CI is green (Kevin asked for every church)
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New line)]
migrations: []
left_undone:
  - "An event drops off every list (Home, Connect, Events, the public events page) at midnight UTC, not the church's midnight, and an RSVP then says it's past: events_rsvp_router.build_occasions and member_portal_church.member_rsvp use date.today() on a UTC server. In winter that is 7 PM Eastern and 4 PM Pacific on the day itself. Found here, not changed here."
decisions:
  - "Events is Connect's first section, above Your groups: three rows at most, so both show on a phone's first screen. Before, Events was one row in More at the foot of the page, under the first screen for every member."
  - "One row per title, its next date: a church with every Sunday on its calendar still shows what else is coming. See all opens Events, which lists every date."
  - "More keeps an Events row only when the section has nothing to show. That includes a failed read, which used to leave Connect with no way to Events at all."
  - "No switch: a fix to a page already on for every church, on data the page already read (no new read)."
related: [2026-12-07-this-sunday-says-the-days-events.md]
---
Connect (`member_lumen_connect.events_list`, drawn by
`member_portal_lumen.render_connect`) now opens with the next three events:
the day on a leaf, when and where, and the member's own answer or what they
can do (I'm coming, Sign up, Full). I'm coming posts to `/my/rsvp` and comes
back to Connect: `/my/connect` joined `member_portal_church._back`'s list,
without which it would have landed on Home.

Youth and Kids keep their own pages; nothing changes there.

Tests: `__tests__/test_member_lumen_connect.py`.
