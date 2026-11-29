---
title: A failed card emails the church and alerts Kevin, with one reminder before the pause
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: "A FAILED CARD. On invoice.payment_failed and customer.subscription past_due, email the church owner in plain words ... Alert Kevin ... one more reminder before the pause. Idempotent per invoice."
status: in progress
prs: [kmj-intake-server#2144]
migrations: []
left_undone: ["Kevin confirms Stripe Dashboard → Billing → Revenue recovery → Retries matches CARD_RETRY_DAYS (default 14, Stripe's default) and that after the last retry the subscription is cancelled; otherwise the pause day in the email is wrong", "account-2 cross-review before merge"]
decisions: ["the link goes to the app's Billing page, where the existing Fix payment banner opens the Stripe portal; a portal link in an email would be a bearer link past the step-up", "plain text like every billing email", "only a plan past due NOW (read from Stripe) is told: a failed first checkout and an already-ended plan are not", "the hourly tick also sends a first email a missed webhook never sent, and only then alerts Kevin", "switch CARD_FAILED_NOTICE=on|off, default on; LIFECYCLE_EMAILS=off quiets the emails but not Kevin's alert"]
related: [2026-11-28-cancel-on-delete.md]
---
`card_failed.py`. On `invoice.payment_failed`, or a subscription turning
past due, the owner gets one email: what happened, the link to update the
card, and the day the plan pauses (first failure + CARD_RETRY_DAYS). Kevin
gets one `customers` alert (kind `card_failed`). The hourly
`card_failed_reminders` job sends the one reminder in the last 3 days
before that day while the invoice is still open. Each email goes through
`lifecycle_delivery.send_once` under `business/<id>/card_failed/<invoice>`
or `.../card_reminder/<invoice>`, so it goes once per invoice. Suppressed
addresses (unsubscribes, bounces) are refused by `send_via_resend`.

M-11 review (account 2), fixed in this PR: Kevin was alerted again on every
Stripe retry (each retry is a new invoice.payment_failed with a new event id,
and the alert's dedupe lasts 30 minutes). Now the alert goes once per invoice:
with the first email sent, or, when no email can go, from the invoice's first
failed attempt only (attempt_count 1). The pause line no longer says "sign in"
(after Stripe cancels they can sign in but see the plan screen): "won't be
able to use it until the plan is paid again". Still open from the review:
must-fix 2 (info@ isn't watched, and these emails say "A person reads it"),
a separate PR to merge before this one.
