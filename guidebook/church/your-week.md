---
id: your-week
title: Your week
group: The office
order: 2
covers: 'Home, My week, Needs you, the briefing, the calendar and tasks: what is yours and what is waiting'
for:
- pastor
- office
- team leader
owner: church-office
checked: '2026-12-02'
spoken: Your week is your home page. It shows what's yours today, what needs you, the calendar and your tasks. Ask
  me what's on your plate and I'll read it for you.
pages:
- operate:my-week
- operate:dashboard
- operate:overview
- grow:briefing
- operate:calendar
- operate:tasks
verbs:
- my_work
- confirm_my_work
- set_my_day
- generate_briefing
- catch_up
- get_dashboard_layout
- set_dashboard_focus
- set_start_page
- create_task
- complete_task
- delete_task
- list_tasks
- add_reminder
- open_calendar
routes:
- /church/alerts
never: []
related:
- office-team
- chief
- sunday
questions:
- id: week-starts
  ask: Which day does your church week start for planning?
  kind: choice
  for: church
  saves: ours
  options:
  - Sunday
  - Monday
  - Tuesday
- id: staff-meeting
  ask: When is your weekly staff meeting, if you have one?
  kind: text
  for: church
  saves: ours
- id: office-hours
  ask: What are the church office's hours?
  kind: text
  for: church
  saves: ours
- id: briefing-time
  ask: When should the morning briefing be ready?
  kind: time
  for: church
  saves: ours
not_yet: []
---

## What it is

Home and My week: what is yours today and this week, what needs you, the morning briefing, the calendar and tasks. Every login has it, showing only that login's own work.

## Off-limits

- Each login sees only its own work and the areas it has.

## Common questions

(Grown from what people ask: the misses list adds them.)
