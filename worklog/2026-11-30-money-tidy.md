---
title: Mission Control Money tidy, server half - the Scoreboard's cancel reasons come from the cancel flow's own record
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "KAI: Do the small tidy PR: the Money tab order puts Scoreboard first (or right after This month), Cost to serve near This month, and Coupons last. Also point the cancel reasons at W3's plan_cancellations table, which is live now. Merge on green (Kevin confirms), then report."
status: in progress
prs: [kmj-intake-server (this PR), solutionist-studio (the tab order and the "set to leave" line)]
migrations: []
left_undone: ["a reason for a business whose row was deleted after it cancelled is left out (its owner can't be checked, so the owner's own test businesses could show as churches); plan_cancellations keeps the name and plan for exactly that, if Kevin wants them counted"]
decisions: ["the Scoreboard's reasons read plan_cancellations (W3, plan_cancel.py): cancels and endings with ends_at from this month on, undone_at null; per business the latest row where the church picked a reason or wrote a note", "a church that left this month: its own pick and words from the record; with no row, Stripe's cancellation_details as before", "a plan Stripe ended because the card failed is still said as such, from the deleted event's own reason, whatever was picked", "a church set to leave (businesses.cancel_at_period_end) that said why is listed too, as status leaving with the day it ends, so a reason given today shows today and not only when the plan runs out; a stale cancel row on a business not set to leave never shows", "business_name is never read: no name beside a church's words", "if the record can't be read, cancellations_read is false and the reasons are Stripe's alone (the section stays ok)", "the new query was run once against the live database (read-only): it reads, 0 rows today"]
related: [2026-11-30-money-scoreboard.md, 2026-11-30-cancel-flow.md]
---
`platform_scoreboard.py`: `_cancellations`, `_said`, `_why`; each reason
now carries `status` (left / leaving) and `ends`; the churches section
says `cancellations_read`. `__tests__/test_platform_scoreboard.py` (+3: the
record's words win over Stripe's and a failed card is still said as such,
the owner's own cancel never shows; a cancel row on a business not set to
leave never shows; the record unread falls back to Stripe). Made-up rows
only.
