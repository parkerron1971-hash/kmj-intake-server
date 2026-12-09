---
title: Connect, Coming up and Find a group redesign, on for every church
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "yes push to everyone"
status: PR open; merges when CI is green, then the app's What's New entry
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry)]
migrations: []
left_undone:
  - "Not yet seen on a real iPhone or Android phone (Playwright Chromium, with iPhone and Android user agents, in #2329)."
decisions:
  - "CONNECT_LOOK's code default goes from preview to on; unset or blank (spaces too) is on. preview, owner or off, on both services, rolls it back. Read today: the variable is set on neither service, so the code default is what runs; MEMBER_LUMEN (the new look the redesign lives inside) is on."
  - "on means every church with no read: visible() never asks whose church it is."
  - "The suite keeps off (conftest), as Connect's, the events' and the groups' tests were written; test_member_connect_look pins that unset is on and never asks."
  - "The guidebook says what members now see on Connect, Coming up (Add to calendar) and Find your people."
related: [2026-12-09-connect-and-find-a-group-redesign.md]
---
Kevin said "yes push to everyone" after trying the redesign as the platform owner
(#2329). `member_connect_look.mode()` now defaults to on. The feature_switches.json row
says every church, `.env.example` lists the switch, the guidebook's member-app chapter
says what members see, and #2329's worklog is marked shipped.
