---
title: One kind note a month after a church chooses to leave (win-back)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin said YES to a win-back note. When a church cancels, send ONE kind email 30 days later (what's new since they left, their records are still exportable, and a link to come back), with the cancellation reason asked but optional. One email only, never repeated, and it respects unsubscribes."
status: in progress
prs: [kmj-intake-server#2149]
migrations: []
left_undone: ["WIN_BACK_EMAIL=on on the web and the worker, on a Thursday, once merged (default off)", "account-2 cross-review before merge"]
decisions: ["only a church whose plan was cancelled because someone asked (Stripe cancellation_details.reason cancellation_requested); a plan ended by a failed card is not written to", "30 days after the subscription's ended_at, on a daily run, up to day 44 if a run was missed", "once: lifecycle_delivery key business/<id>/win_back", "the reason is asked in the email and answered by reply; not asked again when the Billing portal already took one", "what's new = up to three What's New updates dated after the plan ended, in the church's words; none, and the list is left out", "no new table, no migration: narrowed in SQL by current_period_end, then read exactly from Stripe"]
related: [2026-11-28-card-failed-notice.md, 2026-11-27-whats-new-ledger.md]
---
`church_win_back.py` and the daily `church_win_back` job (15:10 server
time). The email is plain text, from the lifecycle sender, with
reply-to the support address. It covers: it's been a month, what's new
since then, that everything is still there and can be downloaded from
Settings → Your Data, how to come back (`?settings=billing`), the optional
question ("what made you leave?") and "this is the only note". Suppressed
addresses are refused by `send_via_resend`, and List-Unsubscribe rides on
every send.
