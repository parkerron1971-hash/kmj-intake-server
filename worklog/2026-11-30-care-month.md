---
title: "The care month: a church in a hard season gets its next month on us (server half)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "the CARE MONTH, for churches facing hardship. 12+ months paid, in good standing, no care month in the last 12 months: AUTOMATIC ... one tap applies a one-time 100%-off coupon to the next invoice. Full access, not the paused limits. 6 to 12 months: Kevin or his wife decides ... Under 6 months: 'Tell us what's happening' goes to the team as a ticket. Log every care month, and give W4's owner scoreboard a 'care months' count. Server-side eligibility checks, idempotent, with tests."
status: in progress
prs: [kmj-intake-server#2174]
migrations: [supabase/APPLY-2026-11-30-care-months.sql (not applied)]
left_undone: ["THE APP is solutionist-studio#1756 (open, not yet looked at in a browser): the care month is the first offer in the cancel sheet when the reason is money, and Mission Control's Subscriptions has the care log and Give a care month", "W4's owner scoreboard (#2173) shows no care months yet: care_month.summary() is ready for it to call (count, automatic, by a person, cost, stayed, left, too early over twelve months); it is their branch to change", "apply supabase/APPLY-2026-11-30-care-months.sql: until then nothing is automatic, a note still becomes a ticket, and granting answers 503", "CARE_MONTH=on on both services on a Thursday, once the screen ships (default owner)", "the cancel flow's reason for this is 'It costs more than we can do right now' (too_expensive, #2171); Kevin's words are 'money is tight right now': the app can label it either way", "account-2 cross-review before merge", "not proved live: no coupon was made or applied against the live Stripe API; in particular, adding a coupon beside an existing discount with discounts[] was not tried"]
decisions: ["'12+ months paid' is counted, not dated: paid plan bills with money on them (the first bill and each renewal), so a paused or comped month doesn't count and an upgrade isn't a month", "monthly plans only: on a yearly or three-monthly plan 100% off the next bill would be a year or a quarter, so those churches write to the team", "good standing = Stripe holds the plan active and it isn't paused (and no read-only pause row once #2171 is in)", "one in any twelve months, from the log; a log that can't be read grants nothing", "the log row is claimed BEFORE Stripe is asked, one per church per bill (unique business_id + bill_date): a second tap, a retry or a second replica changes nothing; if Stripe refuses, the claim is taken back", "the coupon is one Stripe coupon, care-month (100% off, duration once), made the first time it's needed; it joins any discount the plan already has, and the price is untouched, so a founding church stays on its founding price", "the cost logged is what that bill would have been (Stripe's preview, else the plan's own prices)", "whether they stayed is read live (still active and not set to end, 45 days on), never stored", "the team's grant needs 6 or more paid months too: under 6 there is no grant, as asked; Kevin and staff use the same door (require_support)", "Kevin gets one alert per care month and the owner one plain email", "the routes are their own module and PR, not stacked on #2171: the app calls GET /billing/care/options when the church picks the money reason"]
related: [2026-11-30-cancel-flow.md, 2026-11-28-support-team.md, 2026-11-30-money-scoreboard.md]
---
`care_month.py`. For the church's owner: `GET /billing/care/options` (which
of the three it is offered, and the words), `POST /billing/care/accept`
(automatic only, checked again on the server), `POST /billing/care/tell`
(the note becomes a `CARE:` support ticket that says whether a care month
can be granted). For Kevin and the support team: `POST
/platform/billing/care/grant` (one click and a note) and `GET
/platform/billing/care` (the log, with whether each church stayed, and the
twelve-month summary). Behind `CARE_MONTH=off|owner|on`, default `owner`;
the team's grant works either way.

Before building more here: `tier_for` is the whole rule in one function.
The scoreboard should import `care_month.summary`, which returns None
(never zero) when the log can't be read.
