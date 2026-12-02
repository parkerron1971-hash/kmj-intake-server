---
id: groups
title: Groups and classes
group: People and care
order: 13
covers: Every group and class, who leads and who comes, co-leaders, lessons, enrollment and how far each has come
for:
- pastor
- office
- team leader
owner: member-app
checked: '2026-12-02'
spoken: Groups and classes is where the church gathers in smaller rooms. Every group has a leader, and classes have
  lessons and enrollment. I can name a group's leaders or add a co-leader.
pages:
- operate:groups
- build:course-studio
verbs:
- group_leaders
- set_group_lead
- add_group_co_leader
- set_group_answers_to
- everyone_who_leads
- create_course
- save_course_content
- save_lesson_slides
- publish_course
- enroll_student
- inspect_course
routes:
- /church/groups
- /academy-slides
never: []
related:
- people
- member-app
- roles
questions:
- id: meets
  ask: When and where does your group meet?
  kind: text
  for: group
  saves: ours
- id: co-leader
  ask: Who helps you lead?
  kind: person
  for: group
  saves: add_group_co_leader
- id: open
  ask: Can anyone join, or by invitation?
  kind: choice
  for: group
  saves: ours
  options:
  - Anyone
  - By invitation
- id: childcare
  ask: Is there childcare during your group?
  kind: yesno
  for: group
  saves: ours
not_yet: []
---

## What it is

Every group and class: who leads and who comes, co-leaders, lessons, enrollment and how far each has come, with Course Studio for the church's own classes.

## Off-limits

- A group's leader sees their own group, never the church's giving or prayer.

## Common questions

(Grown from what people ask: the misses list adds them.)
