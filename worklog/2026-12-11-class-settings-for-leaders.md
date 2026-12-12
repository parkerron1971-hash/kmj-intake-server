---
title: Admins and assigned Managers set a class's look and who can join
date: 2026-12-11
agent: Claude Code (Claude Opus 5.5)
asked: "yes they can only if they are assigned to that area because not every manager should be changing the class stuff" (asked whether Admins and Managers should pick a class's look and set Who can join)
status: done
prs: [kmj-intake-server (this PR), solutionist-studio (class-settings-for-leads)]
migrations: []
left_undone:
  - "the wider over-teachers rule (start, write, publish, enroll) still counts a Manager who sees the whole church or is in Groups & classes by Chief's guess; asked Kevin whether to tighten it to picked areas too"
decisions:
  - "assigned = the church PICKED Groups & classes for the Manager (business_users.areas); Chief's guess, seeing the whole church, or Who sees what off don't count"
  - "Admins count: they always see the whole church and can't be given areas, and Kevin's yes named Admins"
  - "making a class private, or not, still also needs its own Teacher (PRIVATE)"
related: [2026-12-11-class-settings-for-leaders.md (solutionist-studio), 2026-12-10-class-looks.md]
---
academy_lead.Lead gets `settings`: true for the owner, an Admin, and a Manager whose business_users.areas the
church picked with Groups & classes. start_class and change_class refuse `self_join`, `private` and `look` without
it (WHO_SETS, 403). change_class takes `look` (academy_courses.look, applied 2026-12-11) checked against Course
setup's shape: style brand/paper/glass/gold, optional #rrggbb accent and ground (stored lower case), text
regular/large, student_switch yes/no, nothing else; null puts the brand look back. The class the routes send
carries `look`, and GET /me says `class_settings`.

Tests: __tests__/test_academy_lead.py (266): who sets (owner, Admin, picked Manager yes; a Manager by Chief's
guess, one who sees the whole church, Who sees what off, no); a guessed Manager still writes the description but
is refused who can join, the look and a start with self_join; an assigned Manager saves a look (lower-cased,
in the detail read, audited), Only people you add, and null; ten bad looks are 400 and change nothing.
