---
title: Support team list and ticket assignment (M-10, support step 1, the server)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: support is Kevin today and his wife is joining; a small platform-level list of support people managed in Mission Control, owner-only with RLS; tickets can be assigned and the queue shows who has it, plus the church name, plan and type'
status: in progress
prs: [kmj-intake-server#2143]
migrations: [supabase/APPLY-2026-11-28-support-team.sql (NOT APPLIED; apply after merge)]
left_undone: ["the Mission Control screens (solutionist-studio, its own PR)", "new-ticket alerts and the instant reply use this list (support-heard, its own PR)"]
decisions: ["support_team is platform-level and service-role only (RLS on, no policies); the owner manages it through /platform/support/team", "the assignment lives on support_triage (operator-only), never on the tenant-readable support_tickets", "removing a person lets go of their tickets (on delete set null); turning them off keeps their name on old tickets"]
related: [2026-11-28-support-heard.md]
---
Read both repos' work logs and open PRs first: nothing else builds a support
team or assignment. Added `support_team` (name, email, active) and
`support_triage.assigned_to`/`assigned_at`; the team endpoints
(`GET/POST /platform/support/team`, `PATCH/DELETE /platform/support/team/{id}`)
in `support_router.py`; `assigned_to` on the triage call (only an active
member, `""` lets go); and the queue now carries `business_kind`,
`business_type`, `plan`, `plan_label`, `on_trial`, `assigned_to`, `assignee`
and the `team`. Until the file is applied, the team reads as empty and the
queue works as before. Tests: `__tests__/test_support_team.py`.
