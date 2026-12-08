---
title: Launch the new Social media page for every church and the platform owner's own businesses (REACH_SOCIAL on)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, for Kevin: "Kevin wants the new Social media page on for every church, not just his own businesses. Prepare the launch as its own small PR: REACH_SOCIAL''s code default becomes on, the way CHIEF_GROUP_LEADS and CHIEF_SUNDAY_HUB were launched in #2305." Then, after the first look showed on reached every business: "The launch is for churches, plus the businesses Kevin owns, because he said yes to both. So in the launch PR, on means: the business is a church, or it''s one that owner already covers today. Every other business keeps exactly what it has now. Use the server''s existing test for what counts as a church, not a new one, and make an unknown or unreadable type mean no." Don''t merge: it waits for #2312, #1827, the Chief directions PR (#2313) and W9''s answer on every church.'
status: PR open, NOT to merge until KAI says (waits for #2312, #1827, #2313 and W9)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Merge order: after #2313 merges, update this branch onto main (they touch different files). #2313's tests already pass with on as the default: they set the mode they test."
  - "Railway: REACH_SOCIAL is set on neither service (read 2026-12-08), so the default decides and this goes live when it deploys. Nothing to change there; it is only the rollback."
decisions:
  - "on = a church (reach_social.church_here: the business's type read once and checked by church_follow_up.is_church, the rule every church module uses) or what owner opens today (member_asks.platform_church, the platform owner's own businesses, and the platform owner's own login). Any other business keeps today's Reach."
  - "No: an id that isn't one, no such business and a type the server can't place. A business's answer is kept ten minutes per replica, like platform_church; a failed read isn't kept, so the next ask reads again."
  - "A failed read (W9's review): the app keeps an OK {\"on\": false} for the whole visit, so /reach/status answers 503 when the church read failed, never a no. The app reads any answer that isn't OK as a no for now and doesn't keep it (reachSocial.ts askReachSocialOn): the next screen that asks asks the server again, and one yes reaches every screen. Its authedFetch passes a 503 through untouched, and app #1827 doesn't change any of this. Chief's turn and What's New read a failed read as a no for that one turn (church_here)."
  - "The try-it note in feature_switches.json is what's built: Make a post opens Start blank, connect an account on Accounts, Save for my OK and see it waiting on This week (it said send one for a yes, which isn't built)."
  - "What's New follows the same rule: platform_updates.switch_on asks a feature's own business_open when it has one (only reach_social does), so the two Social media entries never show at a business that kept today's Reach. Every other switch reads exactly as before."
  - "The suite keeps off as it was written (conftest), the way #2305 kept its switches at owner; test_reach_social pins that unset is on."
related: [2026-12-08-reach-social-chief-directions.md, 2026-12-07-reach-social-switch.md, 2026-12-07-group-leads-sunday-hub-push.md]
---
Read first: the switch's own log (2026-12-07-reach-social-switch.md), the
#2305 push (2026-12-07-group-leads-sunday-hub-push.md) and the Chief
directions PR (#2313), which reads `reach_social.open_for` and so follows
this rule with no change. No open PR touches `reach_social.py`.

Who sees the new Social media page once this deploys:
- every login at a church;
- every login at a business the platform owner owns, church or not;
- the platform owner's own login anywhere (as at owner today).
Everyone else: today's Reach, unchanged.

Rollback: `REACH_SOCIAL=owner` (the platform owner's own login and
businesses) or `REACH_SOCIAL=off` (nobody), set on BOTH services.
