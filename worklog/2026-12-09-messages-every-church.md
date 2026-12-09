---
title: Messages, redesigned, with New message, the directory inside it and Add someone, on for every church
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"turn new message on for everyone"'
status: shipped (every church; rollback MSG_LOOK=preview|owner|off on both services)
prs: [kmj-intake-server#2340]
migrations: []
left_undone:
  - "Only adult members with a birthdate on file are listed (about 1 in 5 records at the churches with the directory on, 12/09), and New message shows only people who can use member messaging. My details now takes a birthday (kmj-intake-server#2337), so the list grows as members add theirs."
  - "When the office lets someone back after taking them out, they stay unlisted until they turn Show me in the church directory back on (the 10/27 rule, kept); the office's count of who took themselves out includes them."
  - "Kids and Youth keep today's Messages (the redesign is only in the new look's Church space)."
  - "Not yet seen on a real phone (Playwright Chromium, 390 and 320 wide, Light and Dark, in #2335, #2336, #2338)."
decisions:
  - "member_messages_look.mode() defaults to on: unset or blank is on, and on never asks whose church it is. preview, owner or off, set on both services (kmj-intake-server, kmj-intake-worker), rolls it back. Neither sets MSG_LOOK today (read 12/09); MEMBER_LUMEN is on."
  - "Turning it on also turns on what the redesign carries: New message (the round +) is the member directory, every adult member listed by default (name and photo) unless they said no or the office took them out, with a note on Home once; the old directory page opens New message; the phone, email and household choices go with it (approved 12/09). Add someone for a group's leaders, on My group (Lead) and the group's Members tab."
  - "Found on the way: the office's directory list (member_directory.office_view, the People page's Member directory) still listed only people who had said yes under the old opt-in rule, so with the redesign on for everyone it would have said 1 listed while members found 46 at the largest directory church (read 12/09: 161 members, 83 with no birthdate on file), and the office couldn't take out anyone listed by default. Now, where every member has the redesign (member_messages_look.everyone_at: on, or owner at the platform owner's church, with the new look there too), it lists everyone New message shows, name and photo only, with by_default, said_no (took themselves out) and no_birthdate (members not listed for want of a birthdate, children never counted); Take out works on anyone in it. Under preview the office view stays as it was. The app's words for it change in the What's New PR."
  - "Guidebook: member-app.md says what Messages, New message, the directory and Add someone do; people.md says the directory lists every adult member by default and what the office's list shows."
related: [2026-12-09-messages-redesigned.md, 2026-12-09-group-leaders-add-someone.md, 2026-12-09-add-someone-on-the-group-page.md, 2026-12-09-connect-look-every-church.md]
---
Kevin said to turn the new Messages on for everyone. It's on for every
church, and the office's directory list now shows the people members can
actually find, so Take out reaches all of them.
