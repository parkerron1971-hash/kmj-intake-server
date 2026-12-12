---
id: money-out
title: Money going out
group: Money
order: 16
covers: Pay staff, contractors, check requests and pay-backs, bills the church owes, money asks from leaders
for:
- pastor
- office
owner: money
checked: '2026-12-02'
spoken: 'Money going out is how the church pays: staff, contractors, check requests and bills. Paying a deacon back
  for paint is a check request: that page is Check requests, under Money out.'
pages:
- operate:pay-staff
- operate:contractors
- operate:checks
verbs:
- bills
- add_bill
- remove_bill
- match_bill_payment
- unmatch_bill_payment
- list_money_asks
routes:
- /payroll
- /contractors
- /bills
- /church/checks
- /church/money-asks
never: []
related:
- books
- giving
- building
questions:
- id: approves
  ask: Who approves a check request?
  kind: person
  for: church
  saves: ours
- id: pay-day
  ask: When are staff paid?
  kind: choice
  for: church
  saves: ours
  options:
  - Weekly
  - Every two weeks
  - Twice a month
  - Monthly
- id: receipts
  ask: How long do people have to turn in receipts?
  kind: text
  for: church
  saves: ours
- id: bills-paid
  ask: Which day are bills paid?
  kind: days
  for: church
  saves: ours
not_yet:
- does: Run payroll
  page: operate:pay-staff
---

## What it is

Every way money leaves: paying staff, contractors, check requests and paying people back, the bills the church owes, and money asks from leaders.

## Off-limits

- Paying anyone is the pastor's, Admins' and the treasurer's only.

## Common questions

(Grown from what people ask: the misses list adds them.)
