---
id: getting-started
title: Getting started
group: The office
order: 1
covers: Moving in, the standard start, and the guided questions a church answers on its first day
for:
- pastor
- office
owner: church-office
checked: '2026-12-02'
spoken: Getting started is your church's first day here. The standard start fills in the departments, duties and
  roles most churches use, and a few questions say how your church does things. Anything it fills in, you can change
  or undo.
pages:
- operate:move-in
verbs:
- fill_move_in
- undo_move_in_fill
- move_in_status
- draft_church_structure
- church_structure_status
- guide_answer
routes:
- /church/move-in
- /church/structure
- /church/type
- /structure-import
- /contacts-import
never: []
related:
- roles
- your-week
- people
questions:
- id: service-times
  ask: When are your Sunday services?
  kind: text
  for: church
  saves: ours
- id: sunday-word
  ask: What do you call your main gathering?
  kind: choice
  for: church
  saves: ours
  options:
  - Sunday service
  - Worship
  - Gathering
  - Mass
  - Something else
- id: counts-offering
  ask: Who counts the offering, and when?
  kind: text
  for: church
  saves: ours
- id: first-call
  ask: Who should people call first when something comes up during the week?
  kind: person
  for: church
  saves: ours
not_yet: []
---

## What it is

Moving a church in: the standard start fills in the departments, duties and roles most churches use, and the first-day questions say how this church does things. Everything it fills in can be changed or undone.

## Off-limits

- Moving in fills in structure only: it never invites anyone or sends anything.

## Common questions

(Grown from what people ask: the misses list adds them.)
