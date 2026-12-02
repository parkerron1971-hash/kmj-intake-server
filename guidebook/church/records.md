---
id: records
title: Board, records and policies
group: The office
order: 22
covers: Board meetings and minutes, the church register, files and policies, papers to sign
for:
- pastor
- office
owner: church-office
checked: '2026-12-02'
spoken: Board, records and policies keeps the board's minutes, the church register, your policies and papers to
  sign. I can find a policy or a file.
pages:
- operate:board
- operate:register
- operate:documents
verbs:
- generate_document
- compose_template
- adjust_template
- search_templates
- draft_and_send
- contract_pdf
routes:
- /church/board
- /church/register
- /church/covenant
- /esign
- /doctemplates
- /docintel
never: []
related:
- office-team
- books
- roles
questions:
- id: board-meets
  ask: When does the board meet?
  kind: text
  for: church
  saves: ours
- id: minutes
  ask: Who takes the minutes?
  kind: person
  for: church
  saves: ours
- id: bylaws
  ask: Where are your bylaws kept?
  kind: text
  for: church
  saves: ours
- id: annual
  ask: When is your annual meeting?
  kind: text
  for: church
  saves: ours
not_yet:
- does: Send a paper to sign
  page: operate:documents
---

## What it is

Board meetings and minutes, the church register, files and policies, and papers to sign.

## Off-limits

- Board papers are seen by the pastor and Admins unless shared.

## Common questions

(Grown from what people ask: the misses list adds them.)
