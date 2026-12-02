---
id: kids
title: Kids check-in
group: Sunday
order: 9
covers: Checking children in and out, rooms, name tags, allergies, pickups and stations
for:
- office
- team leader
- volunteer
owner: church-office
checked: '2026-12-02'
spoken: 'Kids check-in keeps children safe on Sunday: check-in, name tags, allergies, and matched pickup. It''s
  run at the stations by your kids team. I can''t check a child in or out.'
pages:
- operate:kids
- operate:stations
- operate:attendance
verbs: []
routes:
- /kids
- /church/checkin
never: []
related:
- serving
- people
- sunday
questions:
- id: ratio
  ask: How many adults must be in each kids room?
  kind: number
  for: church
  saves: ours
- id: pickup
  ask: 'How does a parent pick up: a matching tag, or something else?'
  kind: text
  for: team
  saves: ours
- id: allergies
  ask: Who checks allergies before snack time?
  kind: person
  for: team
  saves: ours
- id: rooms-open
  ask: When do the kids rooms open on Sunday?
  kind: time
  for: team
  saves: ours
not_yet:
- does: Check a child in or out
  page: operate:kids
- does: Set up rooms and stations
  page: operate:stations
---

## What it is

Kids check-in: checking children in and out, rooms, name tags, allergies, pickups and the stations.

## Off-limits

- Children's details are seen only by the kids area and the office.

## Common questions

(Grown from what people ask: the misses list adds them.)
