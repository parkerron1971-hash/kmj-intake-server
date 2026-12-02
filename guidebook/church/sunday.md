---
id: sunday
title: This Sunday and Sunday roles
group: Sunday
order: 5
covers: 'The Sunday hub: the order of service, rehearsing and running it, announcements, screens, bulletins and
  the Sunday roles'
for:
- pastor
- team leader
owner: live-media
checked: '2026-12-02'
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

The Sunday hub: the order of service, rehearsing and running it, announcements, the screens, the Sunday roles and the printed bulletin.

## Off-limits

- Nothing beyond the screens' own walls.

## Common questions

(Grown from what people ask: the misses list adds them.)
