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
checked: '2026-12-08'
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
- add_my_event
- move_my_event
- cancel_my_event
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

A meeting of your own (a staff meeting, an appointment) goes on your calendar at its time, not as a task. Ask Chief to put one on, move it or take it off: it says the day and the time back on the church's clock, and tells you when it looks like one you already have. Only you see it on the calendar, not even the pastor, and History says only that your own calendar changed. With no end time it shows as an hour. A meeting Chief saved as a task before your calendar had meetings of your own (like “Staff meeting, 7:00 PM”) can be moved or taken off too: Chief says it's a task and asks first, then on your yes puts it on your calendar at the new time and closes the task, or just closes the task. Your yes is your very next message (on a call, a clear yes right after the question), and anything else changes nothing. Only a task given to you, or to nobody, one at a time, and only for someone on the church's team: a Viewer can't change tasks this way either.

## Off-limits

- Each login sees only its own work and the areas it has.

## Common questions

(Grown from what people ask: the misses list adds them.)
