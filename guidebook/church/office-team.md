---
id: office-team
title: Leading the office team
group: The office
order: 3
covers: The office team's weeks, assignments, one-on-ones, handovers, the leaders note, the monthly report, reports,
  goals and projects
for:
- pastor
- office
owner: church-office
checked: '2026-12-02'
spoken: This is for whoever leads the office. You hand out work, see how each person's week is going, send the leaders
  note and the monthly report, and keep goals and projects moving. I can give an assignment or check how the team
  is doing.
pages:
- operate:team
- operate:leaders-note
- operate:monthly-report
- operate:reports
- grow:goals
- operate:projects
verbs:
- give_assignment
- mark_assignment
- mark_stuck
- send_up_assignment
- start_first_assignment
- take_back_assignment
- stop_assignment
- assignment_status
- team_week
- one_on_one
- send_handover
- monthly_report_draft
- team_conversations
- check_goals
- create_goal
- create_project
- update_project
- list_projects
- send_report
routes:
- /church/handovers
- /church/leaders-note
- /church/monthly-report
- /growth-objectives
never: []
related:
- your-week
- roles
- records
questions:
- id: one-on-ones
  ask: How often do you meet one-on-one with each staff member?
  kind: choice
  for: church
  saves: ours
  options:
  - Weekly
  - Every two weeks
  - Monthly
  - As needed
- id: report-to
  ask: Who reads the monthly report?
  kind: text
  for: church
  saves: ours
- id: note-day
  ask: Which day does the leaders note go out?
  kind: days
  for: church
  saves: ours
- id: goals-season
  ask: What are this season's top goals, in a few words?
  kind: text
  for: church
  saves: ours
not_yet: []
---

## What it is

Leading the office team: the work you hand out and check on, one-on-ones and handovers, the leaders note, the monthly report, reports, goals and projects. It's the overseer's chapter.

## Off-limits

- Only the pastor and the office seats over others see the whole team's work.

## Common questions

(Grown from what people ask: the misses list adds them.)
