---
title: The church money guard on the books' other ten tables, a grant's budget through the server, and Chief told when money is hidden
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "start M-23 step 3, group 1 (money and books) ... push the PR, don't apply the SQL"
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-09-church-money-books.sql (not applied)]
left_undone:
  - "The app's grant page (solutionist-studio src/core/intelligence/matterData.ts: loadMatter's budget read, addBudgetLine, updateBudgetLine, deleteBudgetLine) moves to /grant-budget before the SQL runs."
  - "The SQL runs by hand after review, once the grant page is on the server's routes."
decisions:
  - "The rule is the one the eleven guarded money tables already have (ministry_finance_guard to read, the write guard to change, the bank guard for outbound_transfers); nothing new is invented, and an area never opens money."
  - "The file checks itself in its own transaction and stops with nothing applied if anon, a login with no seat, or a church login the guard keeps out reads a row, or if an owner, Admin or accountant would read differently."
  - "Chief asks the database's own guard, as the login, once a minute; a login it keeps out gets its money trimmed, its money verbs refused, and a prompt line that money is hidden, not zero."
  - "No switch: the routes do what the grant page already did, for the same people; Chief's change applies only where the database already keeps the login out."
related: [2026-11-18-church-money-holders.md, 2026-12-09-pick-areas-ask-and-invite.md]
---
M-23 step 3, group 1: money and books.

`supabase/APPLY-2026-12-09-church-money-books.sql` puts the church money guard on ten more books tables:
`chart_of_accounts`, `coa_external_mappings`, `accounting_periods`, `period_edit_overrides`, `category_rules`,
`gl_divergence_alarms`, `quickbooks_pushed_entries`, `outbound_transfers`, `business_budgets` and
`grant_budget_lines`. It adds four restrictive policies to each and drops nothing. At a church or nonprofit,
their rows open for four kinds of login: the owner, an Admin, the accountant, and a money tick. A business of
any other type is untouched. The rollback drops the forty policies. `__tests__/church_money_books_db.mjs` runs
the file on PGlite against production's policies as they read on 2026-12-09.

`grant_budget_router.py` (`/grant-budget/{business_id}/...`) carries a grant's budget lines: read, add, change
and delete. Before this, the grant page wrote them straight to the database with the login's token. The router
asks the money wall first, then the seat ladder the database used.

Chief (`chief_areas.money_view`, `MONEY_HIDDEN`) is told when the money rows don't open for a login. Its own
reads in a chat turn go out as the login, and for such a login they come back empty. Chief now treats that as
hidden, not zero.

Before building more here: the other groups of W2's plan are separate PRs.
