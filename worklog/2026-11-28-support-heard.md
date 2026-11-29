---
title: A new ticket is heard - team alerts, the instant "We got this", reply times by plan (M-10, support steps 2-4, the server)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, Kevin: every new ticket alerts the team wherever it comes from (email to every support person, plus the owner phone alert for high severity or money and account topics), with the church name, plan and type; an instant fixed "We got this. You will hear from us by <time>" by plan level, business hours, Sunday mornings say Monday morning; fix the false "reply within 24 hours" in the Talk to us email from the same table'
status: in progress
prs: [kmj-intake-server#2147]
migrations: [supabase/APPLY-2026-11-28-support-heard.sql (NOT APPLIED; apply after merge)]
left_undone: ["the Mission Control clock and the promise table on screen (solutionist-studio)", "the /get-started page's own after-submit line still says 'within 24 hours' and mentions the trial; the API now returns reply_by for it, left to the worker removing the trial line", "the Book a call link in the We got this message for money and account topics (the booking calendar PRs)"]
decisions: ["one config: support_promise.REPLY_TIMES; nothing else may hardcode a reply time", "a minute pass, not a server endpoint: tickets are inserted from the browser and by several server paths, and the pass covers all of them", "sent exactly once: a PATCH on support_triage that only matches while acknowledged_at is null", "only tickets from the last 6 hours, so old tickets are never greeted", "a sample church is skipped", "times are said in Eastern time"]
related: [2026-11-28-support-team.md]
---
Read both repos' work logs and open PRs first: nothing else alerts on new
tickets or promises a time. `support_promise.py` holds the reply-time table
(the proposal for Kevin is in its docstring), business hours (Mon-Fri 9-5
Eastern), the blocker clock (8 AM-9 PM, any day) and the Sunday-morning
rule (`SUPPORT_SUNDAY_MORNING=plan` turns it off). `support_heard.py` runs
every minute: the church gets the fixed sentence on its thread and by
email, every active support person gets an email (the operator when the
team is empty), and the owner's phone (dev_alerts source `support`) gets
blockers, high ones, and money or account topics. The Talk to us email
promises from the same table and goes to the whole team. Kill switch
`SUPPORT_HEARD=off`. Tests: `__tests__/test_support_heard.py`; the sample
skip was rehearsed (removed it, the test went red).

**After the M-11 review (Kevin's decisions).** Urgent (high) and blocker
tickets page Kevin (dev_alerts level urgent, through quiet hours) AND every
other active support person's phone (their own login's push, any time); a
money or account question that isn't urgent still reaches Kevin only. A
blocker keeps its own clock on a Sunday morning (never "Monday morning").
Replying to the team's alert email reaches the church (Reply-To is the
person who wrote in; info@ only when we can't tell). Money/account matching
is phrases on word boundaries (the review's should-fix). No new switches.

**Kevin, 11/29: only a blocker pages at night and on Sundays.** A blocker
pages Kevin (level urgent, through quiet hours) and the support team's
phones, any time. A high ticket (billing included) pages both phones during
normal hours only (the business hours in support_promise, Mon-Fri 9-5
Eastern, `pages_now`), at level warn so Kevin's quiet hours still hold. A
money or account question below high reaches Kevin only, also in normal
hours. Outside them the alert is filed in Kevin's alert inbox without a push
(`raise_alert(away=False)`); the team email goes either way.

**M-11 re-check (W22), 11/29.** Must-fix 1: the staff phone list skips any
auth user without `email_confirmed_at`, so a login that merely typed a team
address never gets a ticket on its phone (rehearsed red). D5: every team
alert opens with "Reply from Mission Control so it comes from info@ and stays
on the ticket" plus the link, and its Reply-To is info@, no longer the church
(a reply typed into the alert would leave from a personal mailbox). No inbound
address writes an emailed reply onto a ticket yet. Left: the Talk to us lead
alert keeps Reply-To = the prospect (no ticket, no Mission Control reply for
leads; W21's #2145 edits that function); #2157's forwarded copy is W21's.
