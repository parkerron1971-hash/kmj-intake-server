---
title: Mission Control Money → The split, server half (five accounts, the 10th / 25th move from what Stripe paid out, the $6k pay goal)
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "Money desk, step 1, THE SPLIT: the five accounts (BILLS, TAX, PAY, RESERVE, GROWTH) with percentages that change with the church count (M-10 plan), an 'on the 10th and 25th, move $X to each' checklist computed from what actually landed (after Stripe's fee, Billing's 0.7% included), and progress toward Kevin's $6k-a-month pay goal shown as 'N more churches'."
status: in progress
prs: [kmj-intake-server#2167, solutionist-studio#1751]
migrations: []
left_undone: ["account-2 cross-review before merge", "frontend half (solutionist-studio, The split page)"]
decisions: ["the stages are M-10's table in code (0-2 churches all BILLS; 3-17 the 10-church plan 35/20/30/10/5; 18-37 the 25-church plan 20/20/40/10/10; 38+ the 50-church plan 15/20/40/10/15): no migration, nothing for Kevin to apply", "BILLS is never short: when the stage's BILLS share of the month's landed money won't cover the month's on-pace bills, BILLS takes what it needs (to the next 5%) and the other four keep their proportions", "what landed = Stripe payouts that reached the bank in the window (paid), already net of the card fee and Billing's 0.7%; in-transit ones are 'on the way'; balance rows show billed / Stripe kept", "the window for a move day is the previous move day to this one, Eastern midnights", "the owner's own church paying a church plan (Love City soon) is counted apart (income own_paying/own_cents): still not income on This month (that decision stands), but it counts for the split's church count and money", "pay goal: smallest church count whose projected PAY reaches $6,000 a month; new churches in M-10's size mix, founding prices first, $18.50 a month each to serve, servers stepping up at 10/25/50", "the existing tax/reserve/pay 'split what's left' stays as the other view"]
related: [2026-11-14-money-room-backend.md, 2026-11-28-mc-costs-two-claude-plans.md]
---
New `platform_money_accounts.py` (GET /platform/money/accounts, owner only)
and `platform_stripe_landed.py` (GETs only on the platform Stripe account:
payouts and balance rows between two moments, totals only, never an id).
A Stripe read that fails says so (`read: failed`, landed null): it never
reads as $0 landed. `platform_money.income_from_rows` adds `own_paying` and
`own_cents` without changing what This month counts.

With made-up numbers close to today's (2 churches, ~$640 of bills) the goal
comes out at about 58 churches (56 more); M-10's table said $5,165 a month
at 50.

Tests: `__tests__/test_platform_money_accounts.py` (shares always 100, moves
add to the cent, BILLS guard, move windows over the year, the goal's first
count, Stripe paging/fees/failure/no key, owner gate, no ids leak) and
`test_platform_money.py` unchanged and green.

M-12 review fixes (2026-11-30): when subscriptions can't be read the route
answers `stage`, `month`, `goal` and `churches` as null and the accounts'
shares as null, and a move window says what landed with no split (never
"before the plan, 58 more churches, $0 to move"). The stages count paying
CHURCHES (church plans from `by_plan`, plus the owner's own church paying)
while every paying customer's money lands and pays the 30-cent fee
(`customers`). The Pay-yourself slider's per-church cost is M-10's $18.50
too (`platform_money.PER_CHURCH_COST_CENTS` 1500 → 1850). Left for Kevin:
the 3 / 18 / 38 stage boundaries are my reading of M-10 and want his OK;
the slider's base steps (25/50/100) are still its own model.
