---
id: people
title: People and families
group: People and care
order: 10
covers: The roll, families, the member directory, tidying duplicates and bringing a list in
for:
- pastor
- office
owner: church-office
checked: '2026-12-09'
spoken: 'People is your church roll: everyone, their families and the member directory. I can find someone, or tell
  you who''s in a family.'
pages:
- operate:contacts
- operate:directory
- operate:families
verbs:
- create_contact
- update_contact
- update_contact_status
- delete_contact
- contact_deep_dive
- mark_real_person
- log_activity
- update_contact_health
routes:
- /church/roll
- /church/families
- /inbound
never: []
related:
- guests
- care
- groups
questions:
- id: member-means
  ask: What makes someone a member here?
  kind: text
  for: church
  saves: ours
- id: directory
  ask: Who may see the member directory?
  kind: choice
  for: church
  saves: ours
  options:
  - Members
  - Everyone signed in
  - Leaders only
- id: roll-keeper
  ask: Who keeps the roll up to date?
  kind: person
  for: church
  saves: ours
- id: new-member-class
  ask: Is there a class before someone becomes a member?
  kind: yesno
  for: church
  saves: ours
not_yet:
- does: Merge two records of the same person
  page: operate:contacts
---

## What it is

The church's roll: members and regular attenders, families, the member directory, tidying duplicates and bringing a list in. Once the owner turns the member directory on, every adult member with a birthdate on file is in it (name and photo, found from New message in the member app) unless they take themselves out; the directory's list shows who's listed, how many took themselves out and how many have no birthdate yet, and Take out removes someone with a reason they see. Children, teens and visitors are never listed.

## Off-limits

- Giving and care notes aren't part of someone's card for logins without those areas.

## Common questions

(Grown from what people ask: the misses list adds them.)
