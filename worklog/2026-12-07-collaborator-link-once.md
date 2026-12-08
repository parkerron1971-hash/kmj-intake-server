---
title: A collaborator's invitation link works once (accountant links can't be reused)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: "From the chat follow-up review, via KAI: /collaborators/accept doesn't refuse a link that has already been used. Refuse used links, the way the team invite does, with a test."
status: in progress
prs: [kmj-intake-server#2310]
migrations: []
left_undone:
  - "W10's should-fixes 2-4 (the owner opening the link uses it up; a second invitation leaves the first working; cancelling doesn't check its write) go with the app's missing page for the emailed link (/accept-invite): separate work, not asked for yet."
  - "The team invite (business_users_router.accept) answers a used link with already: true to anyone. It changes nothing; not changed here."
decisions:
  - "A link is taken once: the write names status pending, then the row is read back. The person whose record is active is told they're already in, a person whose own record expired is told to ask for a new one, anyone else is refused. A read or write that failed is a 503, never a yes."
  - "A token that isn't a uuid (every invitation's is) is not found, without a read."
related: [2026-11-27-accountant-reads-payroll.md]
---
An accountant's invitation link is accepted once; invitations still waiting
and collaborators who have joined are unchanged. No SQL. Tests in
__tests__/test_i3_pr3_collaborators.py.
