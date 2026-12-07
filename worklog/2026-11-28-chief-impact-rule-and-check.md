---
title: Chief impact, the rule and its CI check (every new thing a user can do teaches Chief or says why not; M-9 step 3, layers 2 and 3)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: "Any changes we do in the system, Chief needs to be aware of, at all times. Find the best approach." Layer 2 (a short Chief impact rule + PR template line) and layer 3 (a CI guard on new routes, seeded with today''s gaps, printing a report)'
status: cross-review (2026-11-29, M-9-review.md) M3-M6 fixed; PR open, waits for #2140/#2141 to merge first
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["step 4: verbs for M-8 group leaders and M-7 Sunday hub roles; their routes are the report's NEXT lines", "the chief desk works down the other 662 gaps (python scripts/chief_impact_tool.py report; suggest church/groups for one area)", "the frontend repo has no matching rule or PR template line yet: a screen that writes straight to Supabase is covered by the rule but not by the check", "check PUT /church/map/answers-to: the scan maps it to apply_map_change; confirm that verb sets who a group answers to"]
decisions: ["the check reads the real app's routes (kmj_intake_automation.app), not the source: only what is mounted counts", "in scope: write routes whose dependencies include a signed-in login (require_user, require_user_session, authed_request, business_access) and not lead_admin.require_owner; no-login routes (public, webhooks, the member app's own token) are out by construction; skip_prefixes names the rest (Chief's own endpoints, AI plumbing), each with a reason", "one file, chief_impact.json: verbs (route → write verb in ACTION_HANDLERS and action_registry), not_for_chief (route → a real reason; 'later' fails), gaps (seeded today, grouped by area; every gap must be one of the frozen seed in chief_impact_seeded_gaps.txt, whose count and sha256 the test pins, so a gap is removed but never added or swapped: the cross-review's M5 found a count ratchet let one gap be traded for a new route)", "a mapped verb must be a write: a navigate or a read doesn't do what a write route does", "the seed came from a source scan (a write verb's handler reaches the route's function, its path, or a write function only they share), then a read by hand: 32 wrong links moved to gaps, 26 narrowed", "the report prints into the CI log on every run, M-9 step 4 first", "a reason (not_for_chief and skip_prefixes alike) is more than 15 characters and three words and not only placeholder words once punctuation is gone (chief_impact.real_reason); '.', 'x', 'no', 'skip', 'n.a.', 'TBD.' and 'later.' used to pass (M4)", "skip_prefixes is pinned in the test: a new prefix exempts a whole area, so it is a reviewed test change (M6)", "the three support-team routes that landed after the base (#2143/#2147/#2151: ticket reply, ticket triage, a support person's hours) are not_for_chief: Solutionist's own support work, not a practitioner's (M3)"]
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

2026-11-29, after the account-1 cross-review (kai/reviews/M-9-review.md):
main brought in (it was red on today's main: three new support-team write
routes, now not_for_chief with reasons); `chief_impact.real_reason` holds
every reason to more than 15 characters and three real words; the seeded
gaps are frozen in `chief_impact_seeded_gaps.txt` (672 routes, its sha256
pinned in the test) and `check(..., seeded=)` reports any gap outside it as
`unseeded`; the test pins the exact `skip_prefixes`. Closing a gap is now
only moving its route to `verbs`: no number in the test changes.
`__tests__/test_chief_impact.py`: 30 pass.

2026-11-29, after #2140 and #2141 merged:
- Brought main in, and moved the three routes Chief now does from `gaps`
  to `verbs`:
  - `PUT /church/groups/{group_id}/leads` → set_group_lead,
    add_group_co_leader, set_group_answers_to;
  - `PUT /worship/team/{member_id}` → give_sunday_role,
    take_back_sunday_role;
  - `PUT /worship/services/{service_id}/live-ok` → open_sunday_live_changes.
- The step-4 NEXT notes now say what is Chief's and what stays the page's.
- The frozen seeded list is unchanged: the gaps only shrink.
