---
title: Posting to the whole church from the member app's Home, on for every church
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "push for everyone"
status: PR open; merges when CI is green, then the app's What's New entry
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry)]
migrations: []
left_undone:
  - "Not yet seen on a real iPhone (Playwright Chromium only, as in #2325); Kevin hadn't tried it at Love City before saying push."
decisions:
  - "CHURCH_HOME_POST's code default goes from owner to on; unset or blank (spaces too) is on. owner or off, on both services, rolls it back. Read today: the variable is set on neither service, so the code default is what runs."
  - "on means every church with no read: only a pastor or someone the church picked to post (member_moments.home_rights == 'church') ever gets the box, and the switch is asked only for them."
  - "The suite keeps off (conftest), as Home's other tests were written; test_member_home_post pins that unset is on and never asks whose church it is."
  - "The guidebook drops 'Where posting from Home is turned on': it is on at every church now."
related: [2026-12-08-post-to-the-church-from-home.md]
---
Kevin said "push for everyone" after the box went live at Love City (#2325).
`member_home_post.mode()` now defaults to on. The feature_switches.json row says
every church, `.env.example` lists the switch, and the worklogs for #2325 and
#2324 are marked shipped.
