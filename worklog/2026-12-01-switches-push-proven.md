---
title: Push for every church, the proven set (funds, statements, Sunday match, housing, bank search, app messages, payments overview, sermon pictures)
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-12-01 (via KAI): YES: "PR 3 (push, the proven set b1): FUNDS, BANK_STATEMENTS, GIVING_DEPOSITS, HOUSING_ALLOWANCE, CHIEF_BANK_SEARCH, CHURCH_THREADS, PAYMENTS_OVERVIEW, SERMON_PICTURES -> on, with What''s New entries. GIVING_DEPOSITS needs its repost SQL for every church: stage it in Kevin''s Supabase editor (not run) right after PR 3 deploys"'
status: PR open, merge on green
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entries, after this is live)]
migrations: []
left_undone:
  - "GIVING_DEPOSITS: after this deploys, supabase/APPLY-2026-10-31-giving-deposits-repost.sql runs again WITHOUT its owner line, for every church, so their non-card gifts already in the ledger move into 1160 Gifts to Deposit. Staged in Kevin's SQL editor, not run: Kevin presses Run"
  - "The What's New entries go in a frontend PR once this is live (frontend PRs merge at once). The sermon pictures and Library entries already exist and wait on their switch (needs)"
  - "None of the eight is set in Railway, so this merge turns them on; nothing for Kevin to change there"
decisions:
  - "Each was live at Love City for 2 to 4 weeks (10-30 to 11-30) with its migration applied"
  - "conftest keeps the suite at owner, as #2219 and #2220 do; anchored at BILLING_ENFORCE so it doesn't touch their lines. Each switch's own test pins that unset is now on (four new: funds, statements, deposits, housing)"
  - "Rollback per switch: X=owner on both services. GIVING_DEPOSITS rolled back needs the repost again"
related: [2026-12-01-switches-code-defaults-match-live.md, 2026-12-01-switches-push-decided.md, 2026-10-31-giving-deposits.md]
---
The audit (`kai/reviews/love-city-only-switches.md`, set b1) found eight features proven at Love City and never
opened to other churches. Their code defaults are now `on`: `FUNDS`, `BANK_STATEMENTS`, `GIVING_DEPOSITS`,
`HOUSING_ALLOWANCE`, `CHIEF_BANK_SEARCH`, `CHURCH_THREADS`, `PAYMENTS_OVERVIEW`, `SERMON_PICTURES` (read in
sermon_pictures, sermon_art and sermon_draft_names).
