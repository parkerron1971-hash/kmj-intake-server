---
title: Connect, Coming up and Find a group, redesigned (preview for the platform owner)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"I want to upgrade the look of the layout of things in the connect tab. it look generic and I want you to put your foot in the design of how the layout is ... keep it clean but put a better approach into this look. do the same for the group layout part in the app where people look to find groups to join. make the upgrade to it and show me." Then, on seeing it: "I like the dates layout look on new redesign. make sure that the date list doesn''t get too long in the view ... make a little flyer to the right of the date if there is a flyer. like a tiny thumbnail. once someone goes to all evnts, make sure that layout is nice and updated as well. the upgrade for groups is nice." Then: "when i click into the event section the orginal design size flyer look should show like you had it but have the hybrid look of how you have the date time and the line look. with the ability for people to click flyer and add dates to their personal calendar."'
status: shipped; preview (the platform owner) from #2329, on for every church in the next PR (2026-12-09-connect-look-every-church.md)
prs: [kmj-intake-server#2329]
migrations: []
left_undone:
  - "Push for everyone: change CONNECT_LOOK's code default to on (feature_switches.json row, .env.example), add the guidebook sentence (guidebook/church/member-app.md, Connect and Find a group) and the app's What's New entry in the same pass."
  - "Seen in Playwright Chromium (390, 320 and 1280 wide; Light and Dark; the finder's filters driven, and without JavaScript), not yet on a real iPhone."
  - "Kevin's next ask, after the app work: a text blast to just members, or guests, and so on, picked with a toggle. Not started here."
  - "Kids and Youth keep today's Connect: the redesign is only where the new look itself is on (member_lumen.page(), Church)."
decisions:
  - "One new module, member_connect_look.py: the switch, the crest, This week, the Connect body, the finder, its script and its CSS (joined into /my/lumen.<hash>.css). member_portal_lumen.render_connect and member_portal_church.render_groups hand over to it when here(); off, every page is exactly today's."
  - "CONNECT_LOOK = off | preview | owner | on, preview when unset or blank. preview = member_lumen's own rule: the platform owner's Preview as a member, or their own member sign-in, at a church they own. Decided once per page in member_portal.serve, right after member_lumen; a read (member_asks.platform_church, kept ten minutes) only for the platform owner under preview and for every page under owner."
  - "Connect, by what this member has on: This week (a strip of the seven days, each day with something a jump to it; by day, each row with its own button: I'm coming, I'll be there, You're on, the chat's unread count, Join for a meeting happening now). Every one of the member's own shows (their groups' gatherings, serving dates at their call time, their next lesson, an event they said yes to); the church's next three events beside them, a weekly one once; Later: the next three beyond the week. Then Your groups as a shelf of crests, Pray for your people, Groups to join, Next steps, More."
  - "The crest: a group with no photo of its own gets a cover in its kind's colour family (small group teal, serving team violet, class gold, ministry coral, anything else the church's colour), a pattern for its kind (rings, rays, ruled lines, waves, arches) and its first letter (past The / A / An) large in the serif. The church's own photo for the group still wins (member_app_photos.choose, black and white as Look 5.1 draws named photos). The same crest is the cover on a group's own page when it has no photo, under the same switch."
  - "Events take the church's own colour on This week, not coral, so a ministry's gathering and a church event never look alike."
  - "Find a group is Find your people: the shell's Back to Connect, search, kind chips with counts, When are you free? (day buttons; a day no open group meets is disabled), the member's own groups as a shelf, every open group as a card (crest, kind, name, about, when, where, who leads, how many, Join / Ask to join with 'A leader says yes' / Asked), a no-match state with Show every group, and Tell the office you'd like a group. Filtering is the page's own script; without it every group shows and the tools stay hidden. Leave this group is on the group's own page, not on the list. With no groups at all, today's 'Groups are coming' stays."
  - "groups_for now hands each group open to join its regular time (sched, read with the group already: no new read), for the finder's days and This week. A group with no regular time gives its days from its own words (Tuesdays, Thurs, Sat.), never a word that only starts like one (months)."
  - "This week keeps five rows in view (WEEK_SHOWN): whole days, the first day always even when it has more; the rest of the week, and Later when it doesn't fit, sit behind Show N more, a <details>, so it opens without the script. The page's small script opens it when the strip's tap lands on a day inside it."
  - "An event with a flyer (event_volunteers.flyer_of, already on each occasion) shows its thumb tiny to the right of its time on This week and Later: a way to the event, hidden from screen readers (the row's link carries the title)."
  - "Coming up (/my/events) is redesigned under the same switch when there is something to show: Coming up in the serif, a strip of the days with something on (each a jump, the month marked where it turns), then month and day headings going down, each event with its time, its flyer (a tap opens it large in a native <dialog>; without it the link opens the flyer), what and where, its Share. Its answers are today's card's own: _lumen_occasion is split into lumen_occasion_parts (the forms, Sign up to serve, the sign-up block, what they said, the kids note) and its layout. The old layout's HTML is byte for byte what it was (44 cases compared, the sign-up form's one-time request id masked). Its ids stay mp-occ-<id>, so Connect's rows and alerts still land on the event. Nothing to show, or a failed read: today's words."
  - "Third look (Kevin): Coming up keeps the old card's flyer (the 480 thumb at its shape) beside the new time and line, instead of a small one; then, on seeing it (Kevin: reduce the size of the flyer a quarter ... the tapped flyer and look is perfect), three quarters of that size: 75% of the column, up to 315 wide. Add to calendar on every event, and a tap on the flyer, open one sheet: the flyer large, the day and time, Add to calendar and Google Calendar. On Connect the flyer stays tiny beside the time; the show page's sample week now has flyered events in view (before, every one sat behind Show more, so Kevin saw none)."
  - "Add to calendar is a calendar file, GET /my/events/<id>.ics, written as member_lumen_watch writes the weekly service (the church's zone with its rules, lines folded): only for an occasion in upcoming_for (what this person can see, samples in the owner's preview), only where the redesign is on; anything else goes back to Coming up. Google Calendar is its own add-an-event link, first on Android (Google's calendar there doesn't open a calendar file). An event keeps no end time, so both run an hour from the start, or the whole day."
  - "The dim behind an opened flyer is black at 64% in every look, as a photo viewer's is: the one colour that isn't a token."
  - "Tokens only (no hex, no rgba), every rule under .lm, color-mix behind @supports with a token fallback, movement only with reduced motion off."
  - "The suite keeps CONNECT_LOOK off (conftest), as Connect's and the groups' tests were written; test_member_connect_look pins unset = preview and that only the platform owner at their own church sees it."
related: [2026-12-08-post-to-the-church-from-home.md]
---
Kevin found Connect generic: eight sections in one pattern (a heading, a link,
a bordered list), every group the same mint square with its initials, and a
finder of identical cards in a sideways rail with Leave this group beside each
of the member's own groups.

The redesign keeps Look 5.1's type, tokens and the church's colour, and changes
the structure. Connect opens on This week: a seven-day strip with marks in each
kind's colour, then one list by day with each thing's own button. Groups get a
crest, a cover in their kind's colour with their letter set large in the serif.
The finder becomes Find your people, with search, kinds and days.

Checked (third round: 43 tests in the file, 1,802 across 84 files; the calendar file read by a real calendar library, landing right in five zones on four dates, the clock change included; the sheet driven on an iPhone, an Android phone and a 320-wide one, light and dark; the file, the link and the flyer's size each broken on purpose went red). Second round: 38 tests, 1,315 across 62 files; the cap, the thumbnail and the events wiring each broken on purpose went red; Show N more, the strip opening it and the flyer viewer, closing by backdrop, Escape and the button, driven in the browser). First round: 31 new tests (switch modes, the preview gate through the page, This
week's rules, the finder's markup, crest colours and photo, styles under .lm
with tokens only). The gate and the schedule read were each broken on purpose
and the tests went red. The member-app suites pass: 55 files, 1,027 tests,
TZ=UTC0. Rendered in Chromium at 390, 320 and 1280 wide in Light and Dark,
nothing runs off the side. The finder's filters were driven in the browser:
search, kinds, days, no match, reset; and without JavaScript every group shows.
