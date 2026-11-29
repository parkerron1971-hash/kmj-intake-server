---
title: "Mail to info@ (and support@, billing@) reaches a person: a copy to Kevin's own mailbox and the support team, replying to whoever wrote"
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, 2026-11-28, from the M-11 cross-review (must-fix 2): "nobody reads info@ yet. Make info@mysolutionist.app actually reach Kevin (and the support team list from W20''s #2143). Either an inbound route in platform_addresses plus the SES receipt rule, or a forward. Tell me exactly what Kevin must click, if anything."'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Kevin has nothing to click. The route already works: mysolutionist.app's MX is AWS SES inbound, and the inbound webhook files info@ in platform_emails (47 messages so far). No SES receipt rule changes. Optional: SUPPORT_FORWARD_TO=<address> on the kmj-intake-server service sends his copy somewhere other than his login Gmail. To add his wife or anyone else: the support team list (#2143, its SQL, Mission Control's team card in FE #1743)."
  - "Not proved with a real message yet: after deploy, send one email to info@mysolutionist.app from an outside address; Railway logs '[inbox-forward] info@ row=<id> copies=N/N' and the copy arrives with the writer as Reply-To."
  - "Answering is in Mission Control (it comes from info@ and stays on the ticket). An emailed reply to a copy goes to info@ and lands back in the inbox, not to the writer: there is no inbound address yet that writes an emailed reply onto a ticket or passes it on to the church."
  - "The 32 messages already unread in Mission Control's inbox are not re-sent: only new mail is copied."
decisions:
  - "A forward, not a new route: email_sender already stores the message (step 2 of inbound_email, named platform addresses). Right after the store, platform_inbox_forward.schedule(parsed, address, row id) copies it in the background. The storing and the webhook's answer are unchanged, and any failure only logs."
  - "Which mail: to info@, support@ or billing@ at the inbound domain (the customer-facing ones), from an address outside our domains. Not admin@ (the system's own notices, 229 rows), kevin@, catch-all, our own senders, noreply/no-reply/mailer-daemon/postmaster/bounce senders, or a subject starting [info@]/[support@] (a copy coming back)."
  - "Who: SUPPORT_FORWARD_TO when set, else platform_addresses.FOUNDER_FALLBACK_EMAIL (Kevin's private mailbox, never shown to customers), then every active support_team member (#2143's table, read leniently: before it is applied, Kevin alone). Deduped, and never a forwarded address of ours, so it can't loop."
  - "Once: Resend's idempotency key is inbox-forward/<message id or row id>/<recipient>, so a retried webhook sends no second copy. One failed send doesn't stop the rest."
  - "The copy: subject '[info@] <their subject>', who wrote and their address, their text (escaped, capped at 20,000 characters), and 'From <them>. Replying to this email goes to info@, not to them: answer in Mission Control.' (Reply-To was the writer until the M-11 re-check; see below.) It's the platform's own mail (no business_id), so a business's sending settings don't apply."
  - "M-11 re-check (must-fix 2): the copy's footer line printed the writer's display name unescaped, so a From name like <a href=...>Kevin</a> would have been a live link in mail from our own domain. Everything the writer controls (name, address, subject, text) is escaped now; a test sends that name, an <img onerror> subject and a <script> body and asserts the only link in the copy is the writer's own mailto (rehearsed: red without the fix)."
  - "M-11 re-check D5, matching the support team's alert (#2147): every copy opens with 'Reply from Mission Control so it comes from info@ and stays on the ticket' and an Open Mission Control link (system.mysolutionist.app/?view=platform-support), and its Reply-To is info@ (public_contact_email), never the writer, so an emailed reply can't show Kevin's Gmail, which #2152 hides everywhere else. Loop guards for that (W20 flagged it): a subject carrying a copy's tag anywhere ('Re: [info@] ...', any case, info/support/billing) is never copied, and mail from one of the people we copy (Kevin's mailbox, a team member) stays in the inbox and goes to nobody."
  - "PLATFORM_INBOX_FORWARD=off stops it with no deploy. On at merge: it closes a silent failure."
  - "Pinned by __tests__/test_platform_inbox_forward.py (19), including one that runs the real inbound_email handler. Rehearsed: taking the schedule() call out of email_sender turns that one red."
related: [2026-11-28-customers-see-info-address.md]
---
Overlaps: read `worklog/` in both repos. #2152 (info@ wherever a customer sees
an address) found the gap and left it to Kevin. The M-11 review made it a
must-fix before #2144 (failed-card emails, "a person reads it") goes live.
#2143/#2147 (support team, W20) own the team list; this only reads it, the
same way #2147's _team_emails does, but falls back to Kevin's own mailbox
instead of admin@, which nobody watches.
