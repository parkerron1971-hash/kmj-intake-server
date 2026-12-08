---
title: A collaborator's invitation link works once (accountant links can't be reused)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: "From the chat follow-up review, via KAI: /collaborators/accept doesn't refuse a link that has already been used. Refuse used links, the way the team invite does, with a test."
status: in progress
prs: [kmj-intake-server#2310]
migrations: []
left_undone:
  - "The invitation email links to the app's /accept-invite?token=..., and nothing in the app handles that address (BusinessContext only reads ?team_invite=). An accountant who clicks it lands in the app with the invitation ignored. Separate app fix, not started."
  - "The team invite (business_users_router.accept) answers a used link with ok and already: true to anyone, not only the person who used it. It changes nothing, so no one gains access, but the answer reads like success. Not changed here."
decisions:
  - "A used link (status active, or a login or accepted time already on it) changes nothing: the person who accepted it gets ok with already: true, anyone else 409 'this invitation has already been used'."
  - "The accept write names status=pending, so two people opening the link at once can't both take it. The row is then read back: active and this login's is a yes, anyone else's a 409, still waiting (the write failed) or an unreadable read a 503, never a yes. Read back rather than trusting the write's answer, because the shared test double (FakeSB) answers every PATCH with an empty list."
  - "The expiry branch now runs only for a link still waiting. Before, anyone opening a used link after its 7 days set the active accountant's record to expired."
related: [2026-11-27-accountant-reads-payroll.md]
---
business_collaborators_router.accept took any link that wasn't revoked or
expired and wrote the opener in as the collaborator, so whoever opened an
accountant's link within its 7 days replaced them. Now a link is taken once.
Tests in __tests__/test_i3_pr3_collaborators.py (16 pass; with the old route,
11 fail), and test_feature_gate_wiring's accept while under-tiered still passes.
