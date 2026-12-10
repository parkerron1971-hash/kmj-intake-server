---
title: A church's texts, email replies and member messaging by area, the Texts list through the server, and Chief told when they're hidden
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "Now group 2 (texts, email replies and messaging) from W2's plan, the same way as group 1 ... Add the server routes those calls need in your PR ... Worship & media don't read every text, only what their own pages need."
status: waiting on Kevin
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-09-church-texts-messaging.sql (not applied)]
left_undone:
  - "The app's Texts list and badge (solutionist-studio SmsHub.tsx, SolutionistLayout.tsx) read /sms/list and /sms/unread, and Member messaging (MessagingPanel.tsx) links and unlinks a teen's parent through /messaging/guardians and shows the buttons by you_link_parents, before the SQL runs."
  - "The SQL runs by hand after review, once the app is on those routes."
decisions:
  - "Worship & media's Texts holds their volunteers' conversations: the people on a Sunday serving team (serve_teams' groups). It works for every text already sent, and it's why the menu gives them Texts. A whole-church room (the prayer list, naming a number, New here) stays the texts' own lanes'."
  - "The server's check reads exactly what the database's rule reads: the business's type (the 2026-11-18 church wall), the login's active seat, its picked areas and the duties given to it by name. So the Texts page, Chief and the app's own reads never disagree."
  - "Each Texts route keeps its own seat check, unchanged, and asks the texts' check after it."
  - "A teen's parent is linked by the owner, an Admin or a safety officer at a church; a Manager and up anywhere else, as before."
  - "Chief asks the same check once a minute per login. A login the texts or the replies don't open for has them taken out of its context, is told they're hidden (not none), and its mark-read verb is refused in words. mark_sms_read writes through the server after the same check as POST /sms/read."
  - "No switch: this is the database rule's server half, as group 1 was."
  - "Kevin, 2026-12-09: Worship & media see their volunteers' conversations, but any text that became a prayer or care request is hidden from them. A text becomes one through Add to prayer in the Text room, which keeps the text's id on the request (submission.sms_message_id); the server leaves those texts out of the volunteers' list, badge, conversation and draft, and their opening a conversation doesn't mark one read. The database already keeps every text from Worship & media, so it needs no more."
  - "The birthdate guard (msg_grant_guard) looks in msg_members with its owner's rights, so it still finds a person who can message whoever changes the birthdate."
  - "A login the database lets into the texts or the replies by a duty (the weekly text, first guests, the church email) reads them through Chief too, and may mark them read, as its Texts page shows them."
  - "Chief's look at one person (contact_deep_dive) doesn't read the texts or the email replies, or the events that copy them, for a login they don't open for (Kids & youth, Groups & classes)."
  - "The module is texts_reach.py, not church_texts_reach.py: church_texts.py is the texting allowance, and a test holds the sending code to never naming it."
related: [2026-12-09-church-money-books.md, 2026-11-18-church-money-holders.md]
---
M-23 step 3, group 2: texts, email replies and member messaging.

`supabase/APPLY-2026-12-09-church-texts-messaging.sql` adds three checks and thirteen restrictive policies, and
drops nothing. At a church or nonprofit, each part opens for the owner, an Admin, a login with no area picked
yet, and whoever is over the lanes, and:
- texts (`sms_messages`, `sms_bindings`, `sms_consents`, `sms_opt_outs`, `sms_keywords`): People & care and the
  Office, or whoever does the weekly text or the first-time guests;
- email replies (`email_replies`): People & care, the Office and Messages & safety, or whoever does the church's
  email;
- member messaging (`msg_members`, `msg_guardians`, `msg_safety_officers`, `msg_member_officers`): Messages &
  safety and Kids & youth, whoever keeps the chat rules, or a safety officer.

A teen's parent link is added, changed or taken off by the owner, an Admin or a safety officer. A business of any
other type is untouched. The file checks itself in its own transaction and stops with nothing applied if the
signed-out role or a login with no seat reads a row, if a login the rule lets in would read differently, or if
a church login it keeps out still reads one. The rollback drops the thirteen policies and the three checks.
The file also has the birthdate guard (`msg_grant_guard`) look in `msg_members` with its owner's rights, and the
rollback puts it back.
`__tests__/church_texts_messaging_db.mjs` runs the file on PGlite against production's policies as they read on
2026-12-09.

`texts_reach.py` answers who the texts open for, and serves the Texts list and its badge
(`GET /sms/list/{business_id}`, `GET /sms/unread/{business_id}`). The routes that read or change one
conversation (`/sms/conversation`, `/sms/read`, `/sms/person`, `/sms/draft`, `/sms/guest`, `/sms/prayer`,
`/new-here`) ask it after their own seat check. `POST /messaging/guardians` links or unlinks a teen's parent,
and `GET /messaging/settings` says `you_link_parents`.

Worship & media's view never holds a text that became a prayer or care request (`texts_reach.shown`,
`visible_unread`).

Chief (`chief_areas.inbox_view`, `INBOX`) is told when the texts or the replies don't open for a login, the way
group 1 told it about money, and reads them when a duty opens them. The texts verb is People & care's and the
Office's (Messages & safety keeps the replies). `mark_sms_read` writes through the server. A person's record
leaves out what's hidden.

Before building more here: the other groups of W2's plan are separate PRs.
