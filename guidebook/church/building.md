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
checked: '2026-12-02'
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
