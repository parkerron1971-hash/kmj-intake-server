---
title: Push for every church, Chief names group leaders and works This Sunday (CHIEF_GROUP_LEADS, CHIEF_SUNDAY_HUB)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s yes: a small PR that pushes CHIEF_GROUP_LEADS and CHIEF_SUNDAY_HUB to every church, the way CHIEF_FLOW went: the code defaults to on, the switch rows, What''s New, the worklog, and the tests that expect owner. Merge it when it''s green; afterwards confirm, read-only, that both are on for a church that isn''t Kevin''s, and say the rollback.'
status: PR open, merges on green (Kevin approved the push)
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry)]
migrations: []
left_undone: []
decisions:
  - "Straight from owner to on: neither CHIEF_GROUP_LEADS nor CHIEF_SUNDAY_HUB is set on either Railway service (kmj-intake-server and kmj-intake-worker, checked 2026-12-07 before this PR), so the code default is what every church gets. Both pages' own switches are on: GROUP_LEADS defaults to on and is unset, SUNDAY_HUB is on in both services."
  - "The switch rows need no change: both already say intent every_church, and the Switches page reads the code default from the source, so neither is listed as waiting any more. owner_since stays as the record of the owner run."
  - "The suite stays at owner for both, as it was written (conftest, the same as the 2026-12-01 pushes); each switch's own test pins that unset is now on, at a church that isn't the platform owner's."
  - "Chief's What's New list already waits on Chief's side of these two (chief_whats_new.CHIEF_SIDE), so news about the group leaders page and This Sunday reaches Chief at every church from now on. The app gets one entry for Chief's new abilities, in its own small PR."
  - "The guidebook needs no change: groups and sunday list these verbs with no church limit, and the guidebook's what-Chief-can-do-here follows the switches."
related: [2026-12-07-chief-flow-push.md, 2026-11-28-chief-group-leads-verbs.md, 2026-11-28-chief-sunday-hub-verbs.md]
---
# Push for every church: Chief names group leaders and works This Sunday

**Kevin asked (through KAI):** push Chief's side of group leaders and This Sunday to every church, the way
CHIEF_FLOW went this morning. Both ran at `owner` (his own churches) from 2026-11-29; the pages themselves were
already on for every church.

**Built:**
- `chief_group_leads.mode()` and `chief_sunday_hub.mode()`: unset is `on` (was `owner`). Each docstring says
  Railway (`owner` or `off`, both services) is the rollback.
- `__tests__/test_chief_group_leads.py` and `__tests__/test_chief_sunday_hub.py` pin that unset is on, and open
  at a church that isn't the platform owner's.
- `__tests__/conftest.py`: the suite keeps both at owner, as it was written.
- `docs/M-15-PUSH-LIST.md`: rows 3 and 4 are pushed. `.env.example`: an entry for each.
- The app's What's New entry is its own small PR in solutionist-studio.

**Rollback:** set `CHIEF_GROUP_LEADS` or `CHIEF_SUNDAY_HUB` to `owner` (Kevin's own churches) or `off` (nobody) on
BOTH services, kmj-intake-server and kmj-intake-worker.

Chief impact: every church's Chief gets group_leaders, set_group_lead, add_group_co_leader, set_group_answers_to,
everyone_who_leads, this_sunday, sunday_roles, give_sunday_role, take_back_sunday_role and open_sunday_live_changes
(the verbs and their turn lines already exist; only the switch's default moved).
Guidebook: not needed because groups and sunday already list these verbs with no church limit.
