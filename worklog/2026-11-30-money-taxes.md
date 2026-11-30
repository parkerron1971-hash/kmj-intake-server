---
title: Mission Control Money, step 3, server half - the sales-tax check (Stripe Tax read live) and the quarterly estimated-tax reminders with a suggested amount
date: 2026-11-30
agent: Claude Code (Claude Opus 5.5)
asked: "Money desk, step 3, TAXES: a sales-tax check. Is Stripe Tax on, and which states would tax a software subscription to a church (many exempt nonprofits)? Write a short answer for Kevin, but don't switch anything on. Plus quarterly estimated-tax reminders for a single-member LLC (Apr 15, Jun 15, Sep 15, Jan 15) with a suggested amount from the TAX account."
status: in progress
prs: [kmj-intake-server#2172, solutionist-studio#1754]
migrations: []
left_undone: ["account-2 cross-review before merge", "app half (solutionist-studio, Money → Taxes)", "Kevin + accountant: whether to collect a church's exemption certificate at signup, and which state to watch first (docs/SALES_TAX_CHECK.md)"]
decisions: ["read live 2026-11-30 (GETs only, with the live key, statuses only printed): Stripe Tax settings active, head office Michigan, NO registrations, automatic tax on none of the plan subscriptions, no product tax codes: no sales tax is charged; nothing switched on", "the answer for Kevin: nothing owed today (Michigan doesn't tax SaaS; far under every state's ~$100k line); ~24 states + DC tax SaaS, California and Colorado from 2027-01-01; churches often exempt with a certificate, some states give no general exemption; docs/SALES_TAX_CHECK.md", "suggested estimated tax = the This-month split's tax share (tax_pct, 30% by default) of the period's profit: Stripe payouts that landed (fees already taken) less Money's on-pace bills a month; rounded up to the dollar; nothing on a loss; the rest of an unfinished period projected from today's plans; a period not begun is all projected", "a failed Stripe read leaves the started period's amount unsaid, never $0", "platform_stripe_landed.py is the same file as in kmj-intake-server#2167 (identical copy, so either merges first cleanly; the support_staff.py precedent)", "the owner's own church paying (own_cents from #2167) is counted when present and read as 0 before #2167"]
related: [2026-11-30-money-the-split.md, 2026-11-30-money-cost-to-serve.md]
---
`platform_money_taxes.py`: GET /platform/money/taxes (owner only): the
live Stripe Tax state, the short answer (`SALES_TAX`), the last and the
next four estimated-tax dates with the months each covers, what landed, the
bills, the profit and the suggestion. `docs/SALES_TAX_CHECK.md` is the long
answer with sources.

Tests: `__tests__/test_platform_money_taxes.py` (months per date, next and
last dates, part months, the suggestion's rounding and loss, in-progress /
not begun / unread periods, owner gate, the route with Stripe up and down,
no ids, no writes) + `test_platform_money.py`: 47 passed. Made-up numbers.

M-12 review fixes (2026-11-30): the sales-tax answer's first line is built
from this read (`sales_tax_answer`, verdict clear / registered /
collecting / unknown): "Couldn't check Stripe" when the read failed or no
key is set, the states when a registration exists, never a fixed all-clear
(must-fix 2). The law lines stay as words. A period still to come answers
null (not "$0 suggested") when subscriptions couldn't be read
(`income_read`). The 30%-of-profit vs the split's 20%-of-what-lands
labels are on the app page.
