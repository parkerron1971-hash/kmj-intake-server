---
title: Accountant invitations - a look at the link before accepting, one working link per person
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "Via KAI: build the missing accept page for accountant invitations, and in one small server PR W10's should-fixes 2 to 4 for #2310, with plain, low-key text because the repo is public."
status: in progress
prs: [kmj-intake-server#2316]
migrations: []
left_undone:
  - "The app's /accept-invite page (solutionist-studio) reads GET /collaborators/validate; it opens after this PR is live."
  - "Bills and Contractors still refuse an accountant (bills_router has no accountant reader); the books-only view reaches Bookkeeping, Documents, History and a church's Pay staff."
  - "A link opened in a different browser from the one that signed up loses the token; reopening the email's link there works. No 'invitations for my address' lookup was added (accepting must be a press, never automatic)."
decisions:
  - "GET /collaborators/validate needs no sign-in and changes nothing: the token is the secret, and it answers what the email already said (business, role; the address only while waiting). Signed in, it says whether this login accepted it (then the business id) or sent it."
  - "The business's owner, or whoever sent the link, can't take it: 409, the link stays waiting. A failed read of the business is a 503."
  - "A new invitation to the same address cancels the waiting ones first; an address that already has access is refused (cancel it, then invite). A read or cancel that failed is a 503, before a second link exists."
  - "Cancelling answers ok only when the write came back; a failed write is a 503, as the team route does."
  - "W9's review: the request log and error reports hide an invitation link's secret (access_log_redaction: ?token=, a query string on its own, and a failed read's token=eq.); this covers the team invitation's look-up too."
  - "W9's review: a new invitation reports how many links the write really cancelled; if fewer than it found, it checks again and refuses when the person has just accepted, so no second link goes to someone with access."
related: [2026-12-07-collaborator-link-once.md]
---
Server half of the accept page for accountant invitations. No SQL. Tests in
__tests__/test_collaborator_invite_tidy.py (26 of 27 fail on main; the one
that passes is a cancel that saved).
