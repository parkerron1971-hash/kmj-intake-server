---
title: Messages, redesigned, with the church directory inside New message (preview for the platform owner)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: '"we need to upgrade the members message area. for example if I want to start a conversation with another member, I can''t because it doesn''t give me the ability to do that. so lets make by default that the members are in the directory and they can opt out in their settings. and we need to allow for group leaders to add people from the group in the church app." His answers: list everyone now, with a note; leaders can add any adult at church; straight in, and told; show the page first. Then, on the first page: "really make the message area look top tier. keep the message someone and have it be a search for chats that they already have and have the circle plus icon use to start new converations at the bottom right ... the directory shouldn''t be seen like this really only thing is when someone is wanting to start a conversation and they trying to find someone that would pull up their directory." On the second: "love the upgrades! this is awesome. and yes that is okay." (retiring the phone / email / household sharing choices with the directory page).'
status: preview (the platform owner at their own church) until Kevin says push to everyone
prs: [kmj-intake-server#2335]
migrations: []
left_undone:
  - "Group leaders' Add someone (the Lead tab: any adult on the church's records, names only, straight in and told; kids and teens still by the office): the next PR."
  - "Push for everyone: MSG_LOOK's code default to on (feature_switches.json row, .env.example, conftest note), the guidebook lines (guidebook/church/member-app.md, Messages and My details) and the app's What's New entry, in the same pass."
  - "Kids and Youth keep today's Messages: the redesign is only where the new look itself is on (member_lumen.page(), Church). A teen's New message isn't reached; findable still answers minor for one."
  - "Seen in Playwright Chromium (390, 320 and 1280 wide; Light and Dark; typing in both searches, the chips, press and hold, the menu), not yet on a real iPhone."
  - "Kevin's next ask after this: the text blast audience toggle (Everyone, Members, Guests, Leaders). Not started here."
decisions:
  - "One new module, member_messages_look.py: the switch, the inbox, New message, the chat, Home's note, My details' block, their scripts and their CSS (joined into /my/lumen.<hash>.css before the mini player's). member_portal_threads._lumen_messages (churches with the church's own conversation) and member_portal_messaging.render_inbox / _lumen_chat hand over to it when here(); off, every page is exactly today's."
  - "MSG_LOOK = off | preview | owner | on, preview when unset or blank, decided once per page in member_portal.serve right after CONNECT_LOOK, by the same rule (member_lumen's platform church; a read only for the platform owner under preview and for every page under owner). The suite keeps it off (conftest); test_member_messages_look turns it on."
  - "The inbox: Messages in the serif, Search your chats (filters as they type, the match marked; without the script, ?q= does the same on the server), chips All / People / Groups / Requests (links with ?show=, the script swaps them in place), a strip for message requests, the church's conversation as a card first, then every chat newest first: a person's face (initials in one of five token tints, kept by their id), a group's Connect crest, the last line with You: for one's own, the time and the unread count, a bell-off for a muted chat. When a search finds no chat, a way to look for that name among people at church. The round + (bottom right, above the tab bar) opens New message; it shows only when chats are open to this member."
  - "New message is where the directory lives now: a sheet with Cancel, a search that stays at the top, From your groups (faces, first names), then Everyone at the church A to Z with letter headings and an A-Z rail when there are more than three letters. Each person goes to /my/messages/to/<id>, so the rules are today's: someone outside your groups gets a request first, and the page says so. Without the church's directory switch, or for someone who isn't a member, only the people they can already message (groupmates, family)."
  - "Listed by default: member_directory.prefs(default=True) lists a member unless they said no (listed false) or the office took them out; findable() adds only members (active, vip) who are known adults (a birthdate, 18 or over), never a minor by the children table, msg guardians or youth tags, never someone blocked either way, and only people the messaging rules let them message. The old directory page (/my/directory) opens New message under the new look; Connect's Directory link and the More tab's go with it."
  - "Home tells each listed member once: You're in the church directory, what others see (name and photo, never phone or email), with Change (My details) and Got it (POST /my/directory/noted, stored as metadata.directory.noted, kept by every later save). Not in the owner's preview."
  - "My details keeps one choice: Show me in the church directory, checked by the default rule. The phone, email and household sharing choices go with the old page (Kevin: yes). Turning it off keeps the note answered."
  - "The chat: the bar has the face, the name and the group they share (In Tuesday Night), and a ... that opens a sheet (CSS :target, no script): Mute this chat (POST /my/messages/<id>/mute; msg_participants.muted, which member_alerts already honours), Block, and the hint that a message is reported by pressing and holding it. Each message is a <details>: a tap or a press and hold (420 ms, the script) opens Love / Praying / Amen (the group chat's reactions) and Reply / Report over a blurred chat. No Report line under every message any more. Reply puts a quote bar over the composer (?reply=<id>, reply_to on send); a sent message comes back drawn the same way (look=mx on the form tells sent_json)."
  - "Every rule under .lm, tokens only (no hex, no rgba), color-mix behind @supports with a token fallback, movement only with reduced motion off; no new tables, no SQL."
related: [2026-12-09-connect-and-find-a-group-redesign.md, 2026-11-24-messaging-everyone-adults.md, 2026-11-17-one-messages.md]
---
Kevin couldn't start a conversation with another member: Messages listed the
chats he had and a Start a chat link that only offered groupmates, and the
directory was its own page, off by default for each member.

Now the directory is the way in, not a page: Messages is the chats (searched,
filtered), and the round + opens New message with everyone at church who
hasn't taken themselves out. Members are listed by default, told once on Home,
and can say no in My details. The chat itself gets the menu and press-and-hold
of a messaging app.
