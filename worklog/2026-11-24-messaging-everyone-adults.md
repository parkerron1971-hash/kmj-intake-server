---
title: "One switch: every adult with a birthday on record can use member messaging"
date: 2026-11-24
agent: Claude Code (Claude Opus 5.5)
asked: 'can you creat a simple toggle that would work to turn on all member messaging. this would be for numbers that filled out date of birth. if you have a better option for turn on messages for everyone. that would be great. (Again on 2026-12-09: we also need to have a switch available for turning on in-app messages for everyone who has a birthday. right now turning that one requires a person to turn on one by one.)'
status: PR open; picked up again 2026-12-09 (rebased onto main, the review's three findings fixed); the app's switch in solutionist-studio#1698
prs: ["kmj-intake-server#2084", "solutionist-studio#1698"]
migrations: []
left_undone:
  - "The office switch on Messaging → People (solutionist-studio), PATCH /messaging/settings {adults_with_birthday}."
decisions:
  - "Kevin's answers: automatic (now and as birthdays are added), adults only (teens stay one by one so the office links parents first), only the birthday on their record (contacts.birthdate; a birthday typed in the app never opens messaging)."
  - "settings.messaging.adults_with_birthday. The per-person switch (msg_members.enabled) stays the one thing every reader checks; messaging_everyone writes it: on gives every adult with a record birthday and no row an enabled row (enabled_by BY_SWITCH); a row that exists is never touched, so someone the office switched off or Safety paused stays off. Off turns off only what it turned on (BY_SWITCH, now BY_SWITCH_OFF); on again brings those back."
  - "A sweep every 15 minutes (messaging_everyone.sweep_tick) opens adults added since, and a teen on their 18th birthday."
  - "Who changes it: the chat rules' keeper (messaging_router._chat_rules_keeper). The server's writes skip the database's grant guard, as every server write does; messaging still opens only once the church turns it on with two safety officers."
  - "2026-12-09, the review's three findings: (1) a Safety pause writes the officer's id into enabled_by (messaging_router.pause), so the switch, which only touches rows carrying its own markers, never reopens a paused person, paused with the switch on or off; (2) GET /messaging/settings reads the counts from a two-minute cache (counts_cached), forgotten whenever the switch changes anyone; (3) the sweep reads the church's switch again just before writing (open_for_adults recheck=True), so a sweep already running when the office turns it off writes nothing."
  - "Someone the office turns off by hand while the switch is on keeps enabled_by BY_SWITCH with enabled false: off closes only rows that are on, and on brings back only BY_SWITCH_OFF rows, so they stay off either way."
related: []
---
The office used to turn member messaging on one person at a time. Now one switch turns it on for every adult with a
birthday on their record, and keeps doing so as birthdays are added.
