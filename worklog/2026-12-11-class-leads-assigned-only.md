---
title: Only assigned Managers run classes
date: 2026-12-11
agent: Claude Code (Claude Opus 5.5)
asked: "yes only assigned managers should do all class stuff"
status: done
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: []
decisions:
  - "over teachers = the owner, an Admin, or a Manager the church picked Groups & classes for (business_users.areas); a Manager who sees the whole church, is there by Chief's guess, or is at a church with Who sees what off is not"
  - "the pick counts even with Who sees what off: it is the church's own assignment"
  - "a class's own teachers are unchanged: they still teach their classes in the teaching workspace"
related: [2026-12-11-class-settings-for-leaders.md, 2026-12-08 M-21 class leads]
---
academy_lead.lead_for reads the Manager's seat (business_users.areas) and says yes only when Groups & classes is
picked; church_areas.my_areas (Chief's guess, "the whole church") is no longer asked. WHO_CAN now says where the
pick is made (Settings, Logins & areas). Every class route and Chief's class verbs use lead_for, so both follow.
Lead.settings now matches ok for every login; its check stays so the two rules can't drift.

Tests: __tests__/test_academy_lead.py (270): who is over teachers (owner, Admin, picked Managers yes; whole-church,
guessed, other-area, unread Managers no); a guessed or whole-church Manager is refused a description change,
Who can join, the look, starting, publishing and enrolling, and nothing changes; a failed seat read is 503 "try
again"; Chief's guess is never asked; Who sees what off still needs the pick.
