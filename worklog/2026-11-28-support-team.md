---
title: Support team list and ticket assignment (M-10, support step 1, the server)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: support is Kevin today and his wife is joining; a small platform-level list of support people managed in Mission Control, owner-only with RLS; tickets can be assigned and the queue shows who has it, plus the church name, plan and type'
status: in progress
prs: [kmj-intake-server#2143]
migrations: [supabase/APPLY-2026-11-28-support-team.sql (NOT APPLIED; apply after merge)]
left_undone: ["the Mission Control screens (solutionist-studio, its own PR)", "new-ticket alerts and the instant reply use this list (support-heard, its own PR)"]
decisions: ["Kevin (11-28, after the M-11 review): people on the support team are PLATFORM STAFF: support-level Mission Control (queue, assign, reply to churches, read-only church accounts) through require_support (support_staff.py); money, pricing, Stripe, settings, deploys, coupons, dispatch and managing the team stay require_owner; PLATFORM_OWNER_EMAIL stays the one owner", "support_team is platform-level and service-role only (RLS on, no policies); the owner manages it through /platform/support/team", "the assignment lives on support_triage (operator-only), never on the tenant-readable support_tickets", "removing a person lets go of their tickets (on delete set null); turning them off keeps their name on old tickets"]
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

**Platform staff (Kevin, after the M-11 review).** `support_staff.require_support`
lets the owner or an ACTIVE support_team login through (same verified JWT
email as require_owner; a failed read is not staff; the owner never depends
on the table). Open to staff: the queue, triage (assigning), reply (the
church gets it; `triaged_by` records who), the team's names, `/platform/support/me`,
and read-only `/platform/support/accounts[/{id}]` (no amounts, no Stripe ids).
`test_support_staff.py` pins the exact staff route list and calls the
owner-only doors as staff (403); rehearsed by opening dispatch to staff (red).

**M-11 re-check (W22) must-fix 1, 11/29: staff needs a CONFIRMED address.**
`support_staff.staff_for` counts a login as staff only when its support_team
row matches AND `confirmed_email(user.id)` (the office-login door's own
`business_users_router._confirmed_email`, #2058) returns the same address.
One admin read per staff request, only for someone already on the list; the
owner path never reads. Fails closed. support_staff.py stays byte-identical in
#2143 and #2151. Rehearsed: dropping the check turns the new tests red.
