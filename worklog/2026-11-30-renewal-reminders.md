---
title: A yearly or three-monthly plan emails its owner before it renews (renewal reminder)
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "RENEWAL REMINDERS. Before a yearly or every-three-months plan renews, email the church owner (about 14 days ahead for yearly, about 7 for three-monthly): the date, the amount, what they've used, a link to change or cancel ... Idempotent per renewal; church-first wording; tests."
status: in progress
prs: [kmj-intake-server#2165]
migrations: []
left_undone: ["account-2 cross-review before merge", "ships ON at merge (RENEWAL_REMINDER default on, like the failed-card notice): say so if it should wait for a Thursday"]
decisions: ["a monthly plan gets no reminder: the same amount comes every month", "the amount is Stripe's own preview of the renewal invoice (extra logins, storage, extra texts, coupons, account credit all in it); if unreadable, the plan's own prices added up; if those can't be read, no amount rather than a guess", "what they've used = this month's Chief credits and texts, the two counts the Billing page shows; a count that can't be read is left out, never told as zero", "the link goes to the app's Billing page (Manage Subscription opens Stripe's portal); a portal link in an email would be a bearer link past the step-up, the same call as card_failed", "a daily run on current_period_end, not Stripe's invoice.upcoming event: that one needs a Dashboard setting and has one lead time for every term", "a plan set to end, with payments paused, on trial or past due is not written to", "no Kevin alert: nothing is wrong"]
related: [2026-11-28-card-failed-notice.md, 2026-11-28-church-win-back.md, 2026-11-28-cancel-on-delete.md]
---
`renewal_reminder.py` and the daily `renewal_reminders` job (14:40 server
time). For each active plan billed yearly or every three months whose
period ends inside the lead time (14 days yearly, 7 three-monthly; dials
`RENEWAL_REMIND_YEARLY_DAYS` / `RENEWAL_REMIND_QUARTERLY_DAYS`), the owner
gets one plain-text email: the day, what the card will be charged, this
month's use, how to change or cancel, and that cancelling before the day
means no charge and nothing deleted. It goes through
`lifecycle_delivery.send_once` under `business/<id>/renewal/<date>`, so it
goes once per renewal and again for next year's. A missed run sends the
next day. Suppressed addresses are refused by `send_via_resend`.

The businesses read is narrowed by `current_period_end`, and also takes
rows where that column is empty (it was written empty for months under the
Basil shape); every row is then read exactly from Stripe.

Before building more here: the M-10 customer-journey review, section 5,
also lists day 14/30/90 check-ins and usage nudges. None of those are in
this PR.
