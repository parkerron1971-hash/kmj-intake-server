---
title: Chief impact, the rule and its CI check (every new thing a user can do teaches Chief or says why not; M-9 step 3, layers 2 and 3)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: "Any changes we do in the system, Chief needs to be aware of, at all times. Find the best approach." Layer 2 (a short Chief impact rule + PR template line) and layer 3 (a CI guard on new routes, seeded with today''s gaps, printing a report)'
status: PR open, waiting on cross-review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["step 4: verbs for M-8 group leaders and M-7 Sunday hub roles; their routes are the report's NEXT lines", "the chief desk works down the other 662 gaps (python scripts/chief_impact_tool.py report; suggest church/groups for one area)", "the frontend repo has no matching rule or PR template line yet: a screen that writes straight to Supabase is covered by the rule but not by the check", "check PUT /church/map/answers-to: the scan maps it to apply_map_change; confirm that verb sets who a group answers to"]
decisions: ["the check reads the real app's routes (kmj_intake_automation.app), not the source: only what is mounted counts", "in scope: write routes whose dependencies include a signed-in login (require_user, require_user_session, authed_request, business_access) and not lead_admin.require_owner; no-login routes (public, webhooks, the member app's own token) are out by construction; skip_prefixes names the rest (Chief's own endpoints, AI plumbing), each with a reason", "one file, chief_impact.json: verbs (route → write verb in ACTION_HANDLERS and action_registry), not_for_chief (route → a real reason; 'later' fails), gaps (seeded today, grouped by area, a count ratchet SEEDED_GAPS that only goes down)", "a mapped verb must be a write: a navigate or a read doesn't do what a write route does", "the seed came from a source scan (a write verb's handler reaches the route's function, its path, or a write function only they share), then a read by hand: 32 wrong links moved to gaps, 26 narrowed", "the report prints into the CI log on every run, M-9 step 4 first"]
related: [2026-11-28-chief-whats-new-feed.md]
---
804 write routes a signed-in login can call today: 121 have a Chief verb, 11
are not for Chief (closing the account, sign-up steps, a wallet's passkey
approval), 672 are gaps. `chief_impact.py` holds the scope and the check,
`chief_impact.json` the lists, `scripts/chief_impact_tool.py` the report,
the suggestions and the seed (`seed` never overwrites a line already in the
file). The rule is in CLAUDE.md, docs/desks/README.md, the chief playbook
and the new `.github/pull_request_template.md`. Checks:
`__tests__/test_chief_impact.py` (9; a gap line removed on purpose failed
with the fix instructions). The scanner first missed handlers built by a
factory and modules handed back by a helper; both are followed now, which
is how the serving-spot and schedule verbs got linked.
