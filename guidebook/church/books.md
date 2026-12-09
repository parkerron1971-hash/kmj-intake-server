---
id: books
title: The church books
group: Money
order: 15
covers: The bank, filing and matching, expense categories, funds for the year, the housing allowance, closing the
  month, QuickBooks, money controls, a grant's budget
for:
- pastor
- office
owner: money
checked: '2026-12-09'
spoken: 'The church books are the treasurer''s monthly work: match the bank, file what came in and went out, keep
  the funds right and close the month. I can match deposits or file a statement.'
pages:
- operate:money-controls
verbs:
- set_fund
- fund_status
- find_fund_payments
- place_fund_payments
- unplace_fund_payments
- expense_categories
- set_expense_category
- set_expense_line
- undo_category_change
- bank_history
- bank_to_file
- file_bank_rows
- undo_file_bank_rows
- reconcile_books
- undo_reconcile_books
- review_books
- search_transactions
- search_ledger
- housing_allowance_status
- set_housing_allowance
- log_housing_entry
- delete_housing_entry
- find_housing_payments
- attach_housing_payments
- detach_housing_payments
- list_bookkeeping_proposals
- approve_bookkeeping_proposal
- reject_bookkeeping_proposal
- log_expense
- list_expenses
- update_expense
- delete_expense
- save_category_rule
routes:
- /bank-statements
- /plaid
- /quickbooks
- /accounting-periods
- /bookkeeping
- /gl
- /year-funds
- /housing-allowance
- /period-overrides
- /financial-policy
- /receipts
- /reports/accountant
- /reports/budgets
- /grant-budget
never: []
related:
- giving
- money-out
- records
questions:
- id: close-by
  ask: By which day of the month should the books be closed?
  kind: number
  for: church
  saves: ours
- id: treasurer
  ask: Who is the treasurer?
  kind: person
  for: church
  saves: ours
- id: two-signers
  ask: Above what amount does a payment need two people?
  kind: number
  for: church
  saves: ours
- id: year
  ask: When does your church's money year start?
  kind: choice
  for: church
  saves: ours
  options:
  - January
  - July
  - Another month
not_yet: []
---

## What it is

The treasurer's monthly work: the bank, filing and matching, expense categories, funds for the year, the housing allowance, closing the month, QuickBooks and the money controls. A grant's budget lines, on the grant's own page, are part of the books too.

## Off-limits

- The books are the pastor's, Admins' and the treasurer's only. An area never opens them.
- For any other login, Chief says the books aren't open to it. It never reads books it can't see as $0.

## Common questions

(Grown from what people ask: the misses list adds them.)
