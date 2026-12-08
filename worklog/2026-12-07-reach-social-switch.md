---
title: REACH_SOCIAL, the Reach redesign's one switch (M-18 step 3, built dark)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Via KAI, after Kevin approved the Reach design: "Everything else sits behind one new switch (off / owner / on, default off), with its feature_switches.json row. Switch off means today''s Reach, unchanged. It launches for every church at once, on Kevin''s word." Then: "the small server PR for the new switch, then the One place app PR behind it."'
status: in progress
prs: [kmj-intake-server#2302, solutionist-studio#1820]
migrations: []
left_undone:
  - "The app half is solutionist-studio#1820 (lib/reachSocial asks GET /reach/status; step 1, One place, behind it). Merge this first."
  - "The server checks that come with later steps (Send for a yes, safety) must call reach_social.open_for themselves; the status route only decides what the app draws."
  - "Before the switch goes to owner: Chief's directions (church_findway.json, the app's map exported) and the guidebook's Reach chapter must follow the switch, a second copy of the Reach, Messages and Media doors with it on (M-18 review)."
  - "Launch: a PR that changes DEFAULT to on, on Kevin's word, for every church at once."
decisions:
  - "One switch for the whole redesign, REACH_SOCIAL, default off; intent every_church"
  - "owner opens it for the platform owner's login AND every login at a business he owns (member_asks.platform_church), as church_documents does, so a volunteer there can try Send for a yes"
  - "GET /reach/status?business_id= answers {on} for this login at that business; no seat there is a plain no, never a 403 or 404 the app has to tell apart"
  - "reach_social is in platform_updates.SWITCHES, so the app's What's New entry (needs reach_social) shows where the switch is on and Chief can mention it (M-18 review)"
related: [2026-12-07-retire-old-facebook-path.md, 2026-12-02-switches-registry.md]
---
Read first: the switches registry log (every three-way switch has a row,
held by test_feature_switches) and church_documents' switch, which this
copies (open_to, a business check for owner, open_for). No other open PR
adds a Reach switch. `reach_social.py` is the switch and the status route;
`__tests__/test_reach_social.py` holds the default, the three modes, the
owner-mode business rule, the status answer and its seat check, the live
route and the row.
