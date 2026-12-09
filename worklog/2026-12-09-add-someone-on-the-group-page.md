---
title: Add someone on the group's own page, as well as on the Lead tab
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"yes add the Add someone button on the group page too"'
status: on for every church since 2026-12-09, with Messages, redesigned (2026-12-09-messages-every-church.md)
prs: [kmj-intake-server#2338]
migrations: []
left_undone:
  - "No guidebook line or What's New note yet: Add someone is still behind the Messages preview (MSG_LOOK); both go in with push to everyone."
  - "Seen in Playwright Chromium (390 and 320 wide, Light and Dark), not yet on a real phone."
decisions:
  - "Why: Kevin looked for Add someone and didn't find it. It sat only in Lead, My groups, the group, the Quick row; his Lead tab opens on People because he holds a church role, so it was three taps from where he started."
  - "On the group's Members tab, a leader's list of people in the group starts with an Add someone row (the people list's own row: a disc with the add-person icon, 'Any adult at church. They'll be told.'). The group's More menu (top right) has Add someone under Members. Both for the group's leaders only, not a youth group, and only where Add someone itself shows (member_messages_look.here()): member_portal_groups.add_href is the one rule."
  - "Opened from the group page, Add someone's Cancel and Back go back to the group's Members tab: the page carries from=group through its search, its Clear, each Add and the POST's redirects. Opened from the Lead tab it stays as it was."
related: [2026-12-09-group-leaders-add-someone.md]
---
Kevin couldn't find Add someone on the Lead tab. A group's leader now finds
it on the group's own page too: at the top of its people, and in its More
menu.
