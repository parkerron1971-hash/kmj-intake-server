---
title: A short course from each role's playbook, for whoever is given the role (M-15 PR 6, server half)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, 2026-12-02: "merge #2234, then #1776, then carry on with role courses." Kevin, 2026-12-02 (kai/reviews/M-15-chief-guidebook.md 8b): "When someone is given a role, the system makes a short course from that role''s playbook in the existing Classes & discipleship (Course Studio), and enrolls them."'
status: in review; APPLY-2026-12-02-church-role-courses.sql waits for Kevin
prs: [kmj-intake-server (this PR)]
migrations: [supabase/APPLY-2026-12-02-church-role-courses.sql]
left_undone:
  - "Kevin applies APPLY-2026-12-02-church-role-courses.sql; until then nothing is built or enrolled (the sweep counts the roles as waiting)"
  - "The frontend half: Course Studio shows which courses are role courses, edited or not, and 'the playbook has changed since' from GET /church/role-courses; the What's New entry (chapter: roles) comes with it"
  - "Office duties and login seats get no course: business_users has no start time to say when one was given (the same gap as teach me my role)"
  - "A changed playbook is said, never rebuilt into the course; a 'make it again from the playbook' button for an unedited course is a later choice"
decisions:
  - "No new course store: the course is ordinary academy_courses/lessons/enrollments rows (published, private, not self-join), so the member app's Classes and the office's take it as they are"
  - "The lessons are teach me my role's five parts (the role, your week, where it's done, one real thing, who to go to), so Chief and the course say the same thing; the first week's checklist is the One real thing lesson's workbook"
  - "Three multiple-choice questions written from the playbook (what's yours, where it's done, what isn't yours) with stock wrong answers no church wrote; passing is one right (34), and the classroom lets them try again: never graded harshly. A question the playbook can't answer is left out"
  - "Given a role means a leader role said yes to, a group leader row, or a serving place, in the last 14 days: nobody given a role before the switch opened is enrolled after the fact"
  - "Built once per role per church (role:<key>, group:<id>, place:<id>); a dropped enrollment is never re-made (one row per course and person)"
  - "Edited = the lessons no longer match the fingerprint of what was written; never written over. Changed playbook = today's playbook for someone holding the role would write something else"
  - "A finished serving place's course moves learning to trained on that place; trained is never moved back"
  - "A sweep every 30 minutes (only roles without a course or an enrollment read the who's who); CHURCH_ROLE_COURSES default owner, needing CHIEF_ROLE_PLAYBOOKS (its row needs CHIEF_WHOS_WHO, the registry's switch; CHIEF_ROLE_PLAYBOOKS is read through a helper the registry doesn't count)"
related: [2026-12-02-m15-role-playbooks.md, 2026-12-02-m15-teach-me-my-role.md, 2026-12-02-m15-app-playbooks.md]
---

`church_role_courses.py`: `lessons(block)` writes the course from one playbook block, `church_sweep` builds and
enrolls, `trained` marks a finished serving place, `sweep_tick` runs every 30 minutes, and
`GET /church/role-courses` (Admin and up) lists each role's course with who's in it, who finished, edited, and
playbook changed. Tests: `__tests__/test_church_role_courses.py` (the parts, checklist and questions; the same
playbook writes the same course; an edit shows; built once for two people; nothing before the SQL; trained
never moves back; off and owner-only sweeps).
