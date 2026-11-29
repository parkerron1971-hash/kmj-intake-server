---
title: Deleting a church or business stops its Stripe subscription first
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: "CANCEL ON DELETE (urgent) ... refuse the delete with a clear message if the cancel fails ... a read-only script that lists any live Stripe subscription whose business no longer exists"
status: in progress
prs: [kmj-intake-server#2142]
migrations: []
left_undone: ["account-2 cross-review before merge"]
decisions: ["a paid-up plan ends at the period end, like cancelling in the Billing portal; one behind on payment (past_due, unpaid, incomplete, paused) ends now so Stripe stops retrying the card", "no refund on delete", "the ledger row goes to the platform's own business (PLATFORM_BUSINESS_ID, else the platform-books row): the deleted business's ledger is erased with it", "delete account stops every business's billing before deleting any of them"]
related: [2026-11-14-money-room-backend.md]
---
Deleting a business, or the account that owns it, removed every row and
left the subscription running on the platform's Stripe account, so a
church that had left could be charged again (M-10 customer journey,
"money problems happen silently").

`billing_on_delete.stop_billing` now runs first in
`account_lifecycle._delete_business` (the one-business delete, the account
delete and the sample church cleanup all go through it). It reads every
subscription on the business's own customer plus the one on its row, sets
each paid-up one to end at the period end and ends any behind on payment
now, with an Idempotency-Key on each change. Already ended or already
ending is left alone, so it is safe to repeat. If Stripe can't be read or
refuses, the delete answers 502 with a plain message ("nothing was
deleted") and removes nothing. A business with no Stripe ids makes no call.
Every stop and every refusal is a `billing:cancel_on_delete` row in the
platform's ledger.

`scripts/stripe_orphan_subscriptions.py` is read-only (GETs only): it lists
live subscriptions whose business is gone, matched by metadata business_id,
the row's subscription id or the row's customer id.

The orphan check ran once on 2026-11-28 (read-only): no live subscription
without its business. Nothing to cancel.

M-11 review (account 2), fixed in this PR: a business whose Stripe customer
doesn't exist in this key's mode (made under the test key, or deleted in the
Dashboard) could never be deleted. Stripe's 400 resource_missing on
param=customer now counts as nothing to stop, is logged, and is a ledger row
(done: nothing_bills); any other refusal still refuses. The account delete's
refusal now says a plan already set to end still ends (REFUSED_ACCOUNT).
