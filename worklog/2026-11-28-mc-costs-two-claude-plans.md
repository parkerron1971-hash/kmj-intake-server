---
title: Mission Control Money counts two Claude plans, Stripe Billing's 0.7%, and Anthropic as measured
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: "MISSION CONTROL COSTS. Two Claude Code subscriptions, so the Claude plan is $400 a month, not $200. Read Anthropic's cost from the measured api_usage, not the typed $70. Count Stripe Billing's 0.7% in the fee. Only the defaults or seeds the code holds; if a value is typed in the DB by Kevin, give him the exact change instead."
status: in progress
prs: [kmj-intake-server#2146]
migrations: []
left_undone: ["Kevin's typed rows in platform_money_bills still say $200 (claude) and $70 (anthropic): change them in Mission Control → Money, or run the two UPDATEs in the PR", "account-2 cross-review before merge"]
decisions: ["the applied migration file is not edited; the code's seed (read only before the migration) and the plan model's fee are", "Anthropic was already read live from api_usage; the typed amount only stood when the read failed. Now a failed this-month read shows last month's measured total, tagged Check, and the typed amount only when no month can be read", "the plan model's card fee is 2.9% + 0.7% = 3.6% + 30¢ (November measured 3.6%)"]
related: [2026-11-14-money-room-backend.md]
---
`platform_money.py`. In `DEFAULT_BILLS`, the Claude plan is now $400 ("two
Claude Code plans") and Anthropic's last-resort amount $90. `CARD_FEE_PCT`
is 2.9 + `STRIPE_BILLING_PCT` 0.7. `read_api_usage` now falls back to last
month's measured total when this month can't be read. Nothing in the
frontend changes: it already reads `card_fee_pct` from the plan model, and
a failed read already tags the bill Check.
