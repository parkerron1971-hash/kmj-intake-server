---
id: sunday
title: This Sunday and Sunday roles
group: Sunday
order: 5
covers: 'The Sunday hub: the Sunday tab plans the order of service and its people; Church Savvy builds, rehearses
  and runs it, with the screens and the stream; announcements, bulletins and the Sunday roles'
for:
- pastor
- team leader
owner: live-media
checked: '2026-12-07'
spoken: 'The Sunday hub is this Sunday in one place: the order of service, who''s in which role, the announcements,
  the screens and the bulletin. I can read you this Sunday or give someone a Sunday role.'
pages:
- operate:sunday-home
- operate:serve-order
- operate:sundays
- operate:worship-announcements
- operate:worship-media
- operate:worship-setup
- operate:@roster
- build:print-materials
verbs:
- this_sunday
- sunday_roles
- give_sunday_role
- take_back_sunday_role
- open_sunday_live_changes
routes:
- /worship
- /churchsavvy-billing
never: []
related:
- serving
- live
- media
questions:
- id: plan-done-by
  ask: By which day should Sunday's order of service be done?
  kind: days
  for: church
  saves: ours
- id: rehearsal
  ask: When does the worship team rehearse?
  kind: text
  for: team
  saves: ours
- id: announcements-due
  ask: When are announcements due, and to whom?
  kind: text
  for: church
  saves: ours
- id: bulletin
  ask: Do you print a bulletin?
  kind: choice
  for: church
  saves: ours
  options:
  - Every Sunday
  - Special Sundays
  - 'No'
not_yet: []
---

## What it is

The Sunday hub: the order of service, announcements, the screens, the Sunday roles and the printed bulletin.

The Sunday tab plans the service: This Sunday in five steps, where The plan moves items up or down, adds a moment,
an announcement or a section, takes one out, and sets who's on it and how long it runs. Church Savvy, with the same
sign-in, runs it: Build, Rehearse and Run open there, it starts on Today (the next service, the plan as a cue list,
the stream and who's on), and the stream is run from its Stream tab. In the office, the Live row is Watch and recap.
A change to the plan during a service reaches the booth at the next item, with a note telling them.

Asked what's going on that Sunday, Chief starts with what else is on the church calendar that day: an event from Services & Events (an anniversary, a baptism class), then the groups that meet, and then what the plan still needs. An invite-only event is said only to the people it was shared with and the pastor.

## Off-limits

- Nothing beyond the screens' own walls.

## Common questions

(Grown from what people ask: the misses list adds them.)
