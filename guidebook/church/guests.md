---
id: guests
title: Guests and the Welcome Path
group: People and care
order: 11
covers: First-time guests, connect cards, the follow-up board, New here texts and next steps
for:
- pastor
- office
- team leader
owner: church-office
checked: '2026-12-02'
spoken: Guests is the Welcome Path. A guest fills in a card, gets a welcome, and someone follows up until they find
  a next step. I can read the follow-up board or welcome a guest.
pages:
- grow:funnel
- operate:follow-up
- build:next-steps
- build:intake-forms
verbs:
- church_people
- mark_not_a_guest
- acknowledge_follow_up
- create_client_form
- update_client_form
- list_client_forms
- draft_nurture
routes:
- /church/follow-ups
- /new-here
- /church/guest-card
- /church/guest-calls
- /journeys
never: []
related:
- people
- serving
- groups
questions:
- id: follow-up-by
  ask: How soon should a first-time guest hear from you?
  kind: choice
  for: team
  saves: ours
  options:
  - The same day
  - Within two days
  - Within a week
- id: follows-up
  ask: Who follows up with first-time guests?
  kind: person
  for: team
  saves: ours
- id: welcome-gift
  ask: Do guests get something on their first visit?
  kind: text
  for: team
  saves: ours
- id: next-step
  ask: What's the first next step you invite guests to?
  kind: text
  for: church
  saves: ours
not_yet:
- does: Note, close or hand on a follow-up
  page: operate:follow-up
---

## What it is

First-time guests and the Welcome Path: connect cards, the follow-up board, the New here texts and next steps.

## Off-limits

- A card held in Needs a look is never welcomed until a person clears it.

## Common questions

(Grown from what people ask: the misses list adds them.)
