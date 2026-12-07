---
title: REACH_SOCIAL, the Reach redesign's one switch (M-18 step 3, built dark)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Via KAI, after Kevin approved the Reach design: "Everything else sits behind one new switch (off / owner / on, default off), with its feature_switches.json row. Switch off means today''s Reach, unchanged. It launches for every church at once, on Kevin''s word." Then: "the small server PR for the new switch, then the One place app PR behind it."'
status: in progress
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The app half (next): lib/reachFlag + GET /reach/status, and step 1 One place behind it (solutionist-studio worklog 2026-12-07-reach-redesign-build.md)."
  - "The server checks that come with later steps (Send for a yes, safety) must call reach_social.open_for themselves; the status route only decides what the app draws."
  - "Launch: a PR that changes DEFAULT to on, on Kevin's word, for every church at once."
decisions:
  - "One switch for the whole redesign, REACH_SOCIAL, default off; intent every_church"
  - "owner opens it for the platform owner's login AND every login at a business he owns (member_asks.platform_church), as church_documents does, so a volunteer there can try Send for a yes"
  - "GET /reach/status?business_id= answers {on} for this login at that business; no seat there is a plain no, never a 403 or 404 the app has to tell apart"
related: [2026-12-07-retire-old-facebook-path.md, 2026-12-02-switches-registry.md]
---
Read first: the switches registry log (every three-way switch has a row,
held by test_feature_switches) and church_documents' switch, which this
copies (open_to, a business check for owner, open_for). No other open PR
adds a Reach switch. `reach_social.py` is the switch and the status route;
`__tests__/test_reach_social.py` holds the default, the three modes, the
owner-mode business rule, the status answer and its seat check, the live
route and the row.
