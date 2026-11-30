---
title: "A cancel flow: asked why, offered a pause or a smaller plan, Kevin told on every cancel (server half)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "A CANCEL FLOW. When a church cancels from Billing: ask why (a short list plus a note, optional); offer a PAUSE (for example 1-3 months at no charge, with the data kept, if Stripe's pause_collection fits) or a smaller plan; then cancel at the period end. Record the reason, so Mission Control shows the reasons. Alert Kevin on every cancel, with the reason. The win-back email (#2149) still goes 30 days later."
status: waiting on Kevin
prs: [kmj-intake-server#2171]
migrations: [supabase/APPLY-2026-11-30-plan-cancellations.sql (not applied)]
left_undone: ["THE SCREEN: the Billing page's cancel sheet and Mission Control's reasons card are not built. Money screens are mock first (the owner's rule); the mock is at https://claude.ai/artifact/4o6uYt36oQQLPnqvF9QPVV for Kevin's go-ahead, and the frontend PR follows it", "Kevin decides what a pause means: built as Stripe's pause_collection (no charge, the church keeps working, billing starts again by itself). The other reading, locked until it resumes, needs the access gate and a paused screen", "apply supabase/APPLY-2026-11-30-plan-cancellations.sql (until then the reasons reach Kevin's alerts and Stripe, but Mission Control's list is empty)", "CANCEL_FLOW=on on both services on a Thursday, with the What's New entry and the Help Center card, once the screen ships (default owner)", "teach Chief where to cancel or pause (a Help Center card Chief reads) in the screen's PR: until the button exists the sentence would be untrue", "account-2 cross-review before merge", "not proved live: no real subscription was cancelled or paused, and Stripe accepting cancellation_details on update was not tried against the live API (it is written in a second call, so a refusal there can't stop a cancel)"]
decisions: ["the reasons are Stripe's own eight feedback values, in church words: one list for the app, the portal and Stripe's cancellation_details", "a pause is offered only on a plan paid monthly (on a yearly or three-monthly plan one voided bill is a whole year or quarter free), only while paid up, once in twelve months; PLAN_PAUSE_MAX_MONTHS (3) is the longest, 0 takes it away", "pause = pause_collection behavior void with resumes_at a day after the last skipped bill, so N months skips exactly N bills", "a smaller plan goes through stripe_billing.create_checkout, the same switch the plan cards make, and only when that plan's price is set for the same term", "every cancel is recorded and alerted whichever door: the routes at once, the Stripe portal and a plan Stripe ended from the webhook; a cancel made in the app marks the subscription (metadata cancel_via) so its own webhook isn't a second alert", "the portal now asks the same reasons (its configuration is brought up to date once, on the next portal session)", "the owner gets one email per cancel or pause saying what was set and how to take it back; it doubles as the notice if someone else did it", "Chief never cancels, pauses or changes the plan: the four routes are in chief_impact.json not_for_chief", "plan_cancellations.business_id has no foreign key: the reason has to outlive the church's row", "keeping the plan (/billing/cancel/keep) works whatever the switch says"]
related: [2026-11-28-church-win-back.md, 2026-11-28-card-failed-notice.md, 2026-11-28-cancel-on-delete.md, 2026-11-30-renewal-reminders.md]
---
`plan_cancel.py`. Routes under `/billing/cancel` (owner only, like the
portal): `GET /options` (the plan, the day it would end, the reasons, what
each pause length skips, the next plan down), `POST` (cancel at the period
end with the reason), `POST /pause`, `POST /smaller`, `POST /keep`. Behind
`CANCEL_FLOW=off|owner|on`, default `owner`.

Every cancel, pause and smaller plan is a row in `plan_cancellations`, and
Kevin gets one alert on the owner channel (source `customers`) with the
plan, the day and the reason. `stripe_billing.stripe_webhook` hands each
subscription event to `plan_cancel.on_subscription_event`, which covers
the doors that aren't these routes: a cancel in Stripe's portal, its
reason arriving a moment later (a second short alert), a cancel taken
back, and the plan ending (with why: cancelled, the card kept failing, a
dispute). `GET /platform/billing/cancellations` (owner only) gives Mission
Control the latest rows and a count by reason.

The win-back note (#2149) is untouched and still goes 30 days after the
plan ends: a plan cancelled here ends as `cancellation_requested`, and the
reason written to Stripe's `cancellation_details` is what stops the note
asking again.

Before building more here: the screen is the missing half. Nothing in the
app calls these routes yet.
