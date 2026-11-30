---
title: Mission Control Money, step 2, server half - cost to serve per church and business (AI + texts), the owner's own apart; yearly bills and the tax dates on the calendar
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "Money desk, step 2, COSTS: a cost line per business (AI plus texts), with Love City and Kevin's own test businesses shown separately from paying churches. Yearly bills (domains, Apple) and the quarterly tax dates go on the bill calendar."
status: in progress
prs: [kmj-intake-server#2170, solutionist-studio#1753]
migrations: [supabase/APPLY-2026-11-30-platform-money-yearly.sql (NOT applied; Kevin applies)]
left_undone: ["apply APPLY-2026-11-30-platform-money-yearly.sql (adds every / due_month and seeds Apple $99 a year and a Domains row, both with a note to fill in the month); until then every bill reads monthly and saving a yearly one answers 503 naming the file", "Kevin: set Apple's renewal month and each domain's price and month in Money → This month", "account-2 cross-review before merge", "app half (solutionist-studio)"]
decisions: ["new GET /platform/money/serve (platform_money_serve.py): the last 30 days of api_usage per business, texts = endpoint sms, in five groups: paying / your own church / your test and demo businesses / on the house, trials and the rest / the platform itself", "the owner's own church is told from his tests by the business type (church_billing.is_church), not by a hard-coded id", "a paying line shows what reaches the bank of its plan a month (after 3.6% + 30 cents) and what it keeps; by_plan averages per plan", "a short ledger read answers ok:false with why, never a page of zeros", "names are shown (owner's view, as Costs already does); no ids, owners or price ids leave", "a yearly bill counts a twelfth of itself in each month's costs and shows its whole amount on its renewal day; one with no month yet is listed in the year ahead without a date", "the tax dates (Jan 15, Apr 15, Jun 15, Sep 15) live in code and sit in due_next (when within 35 days) and the new year_ahead list; their amounts come in step 3", "a monthly bill never names the new columns, so it still saves before the migration"]
related: [2026-11-30-money-the-split.md, 2026-11-14-money-room-backend.md]
---
`platform_money_serve.py` (owner only, cached ten minutes) and changes in
`platform_money.py`: `every` / `due_month` on bills, `next_yearly`,
`bill_due`, `tax_dates`, `year_ahead` in the summary, and a 503 that names
the yearly migration when a write meets a column the table doesn't have
(PGRST204).

Tests: `__tests__/test_platform_money_serve.py` (groups never mixed, AI vs
texts, keeps and margin, totals and the owner's share, short read said,
no ids leak, yearly dates over month ends and the year, tax dates in a
window, a twelfth a month and the whole on its day, monthly saves before
the migration and yearly after) and `test_platform_money.py` unchanged:
45 passed. Made-up names and numbers only.

M-12 review fixes (2026-11-30): the yearly APPLY file ends with `NOTIFY
pgrst, 'reload schema';` and has its row in `docs/MIGRATIONS.md` (must-fix
1); a business whose owner can't be read goes to a new "Couldn't check
whose these are" group instead of free (Love City never moves to free),
and the owner lookup is asked once per owner per read (`memo`). Not done
(nits): PATCH still accepts `every: year` on a usage bill; the tax dates
don't roll off a weekend (Jan 15, 2028 is a Saturday).
