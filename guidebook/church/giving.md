---
id: giving
title: Giving
group: Money
order: 14
covers: Gifts and the Sunday count, deposits, recurring gifts, pledges, year-end statements, the giving page, funds
  and the store
for:
- pastor
- office
owner: money
checked: '2026-12-02'
spoken: 'Giving is what comes in: Sunday''s gifts, online gifts, pledges and the year-end statements. Only money
  logins see it. I can record Sunday''s gifts or read you a giving summary.'
pages:
- operate:bookkeeping
- operate:payments
- operate:recurring-gifts
- operate:pledges
- operate:statements
- grow:intelligence
- operate:giving-page
- operate:offerings-manager
- operate:grants
verbs:
- record_service_gifts
- undo_service_gifts
- giving_counts
- giving_summary
- giving_statement
- giving_statements_run
- giving_deposits
- match_giving_deposits
- unmatch_giving_deposits
- set_giving
- create_offering
- update_offering
- archive_offering
- list_offerings
- offering_readiness
- setup_store
- create_product
- update_product
- list_products
- generate_payment_link
- show_revenue
- growth_report
- save_growth_record
routes:
- /giving
- /church/giving
- /payments
- /grants
- /offerings
- /stripe/create-payment-link
- /stripe/product-link
never: []
related:
- books
- money-out
- account
questions:
- id: counters
  ask: How many people count the offering together?
  kind: number
  for: church
  saves: ours
- id: deposit-day
  ask: Which day does the deposit go to the bank?
  kind: days
  for: church
  saves: ours
- id: statements
  ask: When do giving statements go out?
  kind: choice
  for: church
  saves: ours
  options:
  - January
  - Quarterly
  - On request
- id: thank-you
  ask: Who thanks first-time givers?
  kind: person
  for: church
  saves: ours
not_yet: []
---

## What it is

What comes in and is thanked for: gifts and the Sunday count, deposits, recurring gifts, pledges, year-end statements, the giving page, funds and the store.

## Off-limits

- Giving is seen only by the pastor, Admins and the treasurer: never a team leader or volunteer.

## Common questions

(Grown from what people ask: the misses list adds them.)
