---
title: Chief names a group's leaders (M-9 step 4, the M-8 verbs)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI: M-9 step 4. Chief verbs for M-8 (name or replace a group''s leader on the one leader row, add a co-leader, set who a group answers to, read "Everyone who leads"), through the same server checks as the page, with prompt text, registry entries, undo where it fits, and tests'
status: PR open, waiting on cross-review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["switch it on for every church (CHIEF_GROUP_LEADS=on) on a Thursday, after a look at Love City", "chief_impact.json (kmj-intake-server#2139) still lists these five routes as gaps: whichever of the two merges second moves PUT /church/groups/{group_id}/leads to set_group_lead and lowers SEEDED_GAPS", "taking a co-leader off, and POST /church/leaders (asking someone to take a role), stay with the page for now", "the M-7 verbs (Sunday hub) are their own PR"]
decisions: ["every write IS church_group_leads.leads_save, called as the signed-in login: its switch, who may (church_group_leads.level) and every check run unchanged; Chief adds a read of the page's own GET first, so a refusal is the page's words and nothing is written", "Everyone who leads is church_leaders_all.everyone behind business_access's own role check (a manager seat and up), as its route", "naming a lead or a co-leader is class C (the page's note goes at once and can't be recalled); who a group answers to is A, and undo puts back the person it answered to before (the result carries them)", "CHIEF_GROUP_LEADS = owner by default; the block rides the turn's tail only where open and for an office seat; reads are mid-turn tools, writes are tags; plans never carry the writes; a tainted turn holds them"]
related: [2026-11-28-m8-group-leads.md, 2026-11-28-m8-everyone-leads.md, 2026-11-28-chief-impact-rule-and-check.md]
---
New `chief_group_leads.py`: `everyone_who_leads`, `group_leaders`,
`set_group_lead`, `add_group_co_leader`, `set_group_answers_to`, wired the
way chief_serving_spots is (registry, areas, the church brief's loaded reads,
missions, the read tools, the turn's line, one inverse). Checks:
`__tests__/test_chief_group_leads.py` (16) through the page's real routes at
the three-church fixture; with the page's gate bypassed on purpose, three of
them failed.

2026-11-29, the cross-review (kai/reviews/M-9-review.md), M1:
- "Asked what you can do with roles and leaders, name the group leaders too."
  moved out of the shared, cached leaders line in `chief_prompt.py` into
  `chief_group_leads.BLOCK`. The block is the uncached tail and shows only
  where the verbs are on. The shared line keeps "without it, say where
  they're set".
- The answer check's list of what Chief can do
  (`chief_truth.actions_capability`) now respects per-church switches. A
  handler carrying `open_here(business_id)` is listed only where that says
  yes. Off, can't tell, or a failing switch leaves the verb out.
  - `chief_group_leads.open_here` checks both switches (CHIEF_GROUP_LEADS
    and the page's GROUP_LEADS) and never reads: owner mode uses
    `member_asks.platform_church_kept`, which the turn's own block filled.
  - Both call sites (the early sentence check and the full review) pass the
    turn's business id.
  - A verb without the attribute is listed as before.
- S6: the job-description comment in `action_inverse.py` is back above its
  own entry.
- Three new tests in `test_chief_group_leads.py`.
