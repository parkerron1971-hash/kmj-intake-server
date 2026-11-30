---
title: Mission Control Money, step 4, server half - the owner scoreboard (revenue, churches gained and lost and why, first wins, support)
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "Money desk, step 4, THE OWNER SCOREBOARD: one screen with monthly revenue, churches gained and lost this month, the cancel reasons (from the step-2 worker's cancel flow; coordinate), time from signup to a church's first win (first Sunday planned, first text, first giving page), open tickets, and time to first reply."
status: in progress
prs: [kmj-intake-server#2173, solutionist-studio#1755]
migrations: []
left_undone: ["account-2 cross-review before merge", "app half (solutionist-studio, Money → Scoreboard)", "cancel reasons: coordinate with the keep-churches worker (W3, branch keep-churches-renewals, not pushed yet). Today the reasons come from Stripe's cancellation_details on the deleted subscription (the Billing portal's question); when their flow stores its own reason, churches_section should read it too", "'first giving page' has no timestamp anywhere (settings.giving.enabled is overwritten, Stripe's last_account_event_at too), so the board measures the first ONLINE GIFT instead; a giving_enabled_at stamp would be a small giving-side change"]
decisions: ["new GET /platform/money/scoreboard (platform_scoreboard.py, owner only, cached five minutes); each section reads on its own and one that fails answers ok:false while the rest answer", "this month = Kevin's calendar month (Eastern midnight)", "gained = customer.subscription.created this month with status active/past_due; lost = customer.subscription.deleted this month; from stripe_webhook_events (no history before 2026-10-01, when that table started filling); leaving = businesses with cancel_at_period_end; the owner's own businesses and samples never count; churches and businesses apart; one per business", "reasons in words from Stripe's feedback codes; a failed card is said as such ('chose: false'); the church's own comment is kept (500 chars) without its name", "first wins for churches signed up in the last 90 days: first Sunday planned = worship_services not a template, kind service, not archived, items not empty (the bulk-added empty Sundays don't count); first text = api_usage endpoint sms without sign-in codes; first online gift = invoices is_gift, paid, Stripe, GIVE- but not GIVE-manual-/GIVE-subsplash- (imports would back-date it); median days from businesses.created_at", "support: open = status open/in_progress, plus the oldest's age; first reply = support_triage.first_response_at (else replied_at), which the automatic 'we got this' never sets; median hours over tickets opened in the last 30 days, and how many still wait", "every query was run once against the live database before the PR (read-only, counts only): all nine parse and return rows"]
related: [2026-11-30-money-the-split.md, 2026-11-28-church-win-back.md, 2026-11-28-support-heard.md]
---
`platform_scoreboard.py` and `__tests__/test_platform_scoreboard.py` (8:
owner gate, gained/lost/leaving with the owner's and samples out, reasons
in words without names, first wins with placeholders / sign-in texts /
imports out, support with the auto-reply out, revenue, one section down,
no ids). Made-up rows only.

M-12 review fixes (2026-11-30): gained also counts a trial or unpaid first
invoice that turned into a paying plan (customer.subscription.updated from
trialing / incomplete); the events read is live mode only; a customer
whose owner can't be read is counted as `unchecked` (never silently
dropped) and the owner lookup is asked once per owner per read (`memo`);
a board with a section down is cached one minute, not five. The new events
query was run once against the live database (read-only): it parses.
Open: once W3's kmj-intake-server#2171 is live (it writes
cancellation_details and serves /platform/billing/cancellations), pick one
source for the reasons.
