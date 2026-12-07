---
id: building
title: The building
group: Money
order: 17
covers: Rooms and spaces, keys, rentals and what they're billed, supplies and equipment
for:
- office
- team leader
owner: church-office
checked: '2026-12-04'
spoken: The building chapter covers rooms, keys, rentals and supplies. I can book a room or bill a renter.
pages:
- operate:spaces
- operate:inventory
- operate:invoices
- operate:rentals
verbs:
- check_inventory
- adjust_stock
- draft_purchase_order
- send_purchase_order
- create_invoice
- send_invoice
- mark_invoice_paid
- void_invoice
- archive_invoice
- delete_invoice
- restore_invoice
- cancel_recurring_invoice
- set_reorder_plan
routes:
- /church/spaces
- /church/keys
- /suppliers
- /store
- /invoices
never: []
related:
- money-out
- your-week
- records
questions:
- id: rooms
  ask: Who says yes when someone wants a room?
  kind: person
  for: church
  saves: ours
- id: keys
  ask: Who keeps track of keys?
  kind: person
  for: church
  saves: ours
- id: rent
  ask: Do you rent rooms to groups outside the church?
  kind: yesno
  for: church
  saves: ours
- id: lockup
  ask: Who locks up after Sunday?
  kind: person
  for: church
  saves: ours
not_yet: []
---

## What it is

The building: rooms and spaces, keys, rentals and what renters are billed, supplies and equipment.

## Off-limits

- Renters' bills are seen by money logins only.

## Common questions

(Grown from what people ask: the misses list adds them.)

### Where does a member's request to use the building go?
To Rooms & spaces, as a room request for whoever books the rooms to say yes or no. A member can ask with Book a room when the church has turned it on. When they plan a life event, such as a wedding or a funeral, the form also asks whether they'll need the building, if Rooms & spaces is open and has rooms. If they pick a room, a day and the times, the room request goes to Rooms & spaces at once, even if Book a room is off. The person who books the rooms sees their name, the room, the times and what it is, like A wedding. What they wrote stays in Prayer & care with the pastors. A room that's already taken at that time files nothing, and the member is asked to pick another time.

### Who hears about a room request?
Whoever books the rooms hears at once: an alert in the app, and on their phone if they turned phone alerts on. The member who asked hears it too: a note in their conversation with the church, saying the office has their request for that room and time and will say yes or suggest another time. It goes to their phone where they let the church's notes ring. Each request is heard once, even if it's sent twice, and neither note carries what the member wrote.
