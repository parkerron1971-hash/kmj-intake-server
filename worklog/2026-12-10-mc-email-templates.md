---
title: Mission Control's compose can start from an email template (the prospect-church emails), and kevin@ sends as Kevin McCloud
date: 2026-12-10
agent: Claude Code (Claude Opus 5.5)
asked: "pushing this setup where templates of emails that can be sent out through my mission control with these are a great idea. so these should be setup in my system right away."
status: shipped (backend), frontend picker in solutionist-studio PR on module-system
prs: ["kmj-intake-server #2344", "solutionist-studio #1849"]
migrations: []
left_undone:
  - "Templates live in code. Saving his own templates from Mission Control would need a table; not asked for yet."
  - "The Sent folder keeps the words, not the file: platform_emails has no attachments column."
  - "The PDF in outreach/ is dated December 9, 2026 (prices, 8 of 10 founding places). Rebuild it when prices or the founding count change; the builder is the 12-09 session's scratchpad handout/build.py."
  - "Compose still sends to one address per send; a pastor with two addresses means two sends."
decisions:
  - "Two templates, the emails sent to the first prospect church on 12-09 made general: 'How to look around (sample church)' and 'A closer look (PDF attached)'. Each opens 'Hi [[Pastor's name]],' and is signed Kevin McCloud / Solutionist."
  - "A [[blank]] left in the subject or body is refused by the server (400) and by the screen (Send stays off), so a half-filled template can't go out."
  - "The founding-offer sentence is written from church_founding.public_state and dropped when the offer is closed, full or unreadable."
  - "Attachments go by key from platform_email_templates.ATTACHMENTS only; never a path or bytes from the request. At most 3."
  - "kevin@ sends and replies as 'Kevin McCloud' (Kevin, 12-09: 'make sure to put my last name as well'). PLATFORM_SENDER_NAMES replaces the list."
  - "Chief impact: none. Owner-only Mission Control routes; Chief's prompt and verbs are unchanged."
  - "Guidebook: not needed. Owner-only Mission Control; no church or business user sees it."
related: [2026-09-13 mc-compose-email]
---
Kevin's prospect-church emails are now templates in Mission Control's New email: pick one, fill in the pastor's
name, read it, send. The 18-page "A closer look" PDF goes with the second one. Mail from kevin@ now carries his
full name.
