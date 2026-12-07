---
title: Kevin is told before Twilio's balance or the AI budget runs out (prepaid balance alerts)
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: "LOW-BALANCE ALERTS. Twilio's balance (its API) and Anthropic spend vs a monthly budget (from api_usage, since Anthropic has no simple balance API) are checked every few hours. Alert Kevin's phone and email when Twilio drops under a threshold (for example $20) or AI spend passes a set share of budget. The thresholds go in config. This prevents a repeat of the 10-07 texting outage."
status: in progress
prs: [kmj-intake-server#2166]
migrations: []
left_undone: ["account-2 cross-review before merge", "Kevin sets AI_MONTHLY_BUDGET_USD on the worker if $150 isn't his number (measured Anthropic spend was $87 to $95 a month in Oct/Nov)", "the app's alert settings don't list the new 'money' source yet (it shows as 'money' in the inbox and can't be turned off from the screen): one line each in AlertsView.tsx SOURCE and AlertSettings.tsx SOURCES, frontend", "the Money room doesn't show the Twilio balance itself (M-10 ops-money item 3 asked for an alert; the card is a screen, mock first)", "not proved live: the Balance read was not run against the real Twilio account"]
decisions: ["thresholds are Railway variables read at call time (TWILIO_LOW_BALANCE_USD 20, TWILIO_URGENT_BALANCE_USD 5, AI_MONTHLY_BUDGET_USD 150, AI_BUDGET_ALERT_PCTS 80,100); no migration", "a Twilio alert repeats at most once a day while the balance stays low; an AI alert goes once a month per share; only the highest share passed is told", "the record of 'already told' is the alert inbox row itself (dev_alerts, kept 30 days): no new table", "under the urgent Twilio line the alert is level urgent, which breaks quiet hours; AI budget alerts are never urgent", "a new alert source 'money' so turning off New customers doesn't silence it; source off quiets the email too", "a reading that can't be taken alerts nobody", "AI spend = the calendar month's Anthropic rows in api_usage, read strictly page by page (platform_money._api_usage_by_provider)"]
related: [2026-11-14-money-room-backend.md, 2026-11-28-mc-costs-two-claude-plans.md]
---
`prepaid_watch.py` and the `prepaid_watch` job (a cron, every three hours
at :35, so a deploy never resets the wait). It reads Twilio's Balance
resource with the credentials `platform_money` already uses, and this
month's Anthropic spend from `api_usage`. Under a line, Kevin gets one
owner alert (source `money`, opens Mission Control → Money → This month)
and one plain email to `PLATFORM_OWNER_EMAIL` with the numbers, where to
add funds, and which variables move the lines.

`dev_alerts.py` gains the `money` source and the Money page as an allowed
place for an alert to open. The scheduled-job ratchet
(`test_sample_church_no_sends.py`) lets the platform's own
`GET api.twilio.com` through; a POST to Twilio still fails it.

Anthropic's real credit balance still can't be read (no simple API). The
budget alert is the stand-in; auto-reload on Anthropic and auto-recharge on
Twilio are Kevin's to switch on (M-10 ops-money, question 9).
