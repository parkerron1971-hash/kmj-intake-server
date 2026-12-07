---
id: live
title: The Live room and switcher
group: Sunday
order: 7
covers: Going live, the switcher, the members' watch page and chat, groups meeting live
for:
- pastor
- team leader
owner: live-media
checked: '2026-12-02'
spoken: The Live room is how you stream a service. You go live from the room, switch between cameras, and members
  watch and chat in the app. Going live is always a person's job, never mine.
pages:
- grow:live
verbs: []
routes:
- /live
- /stream-relay
- /group-live
never:
- /stream-relay
related:
- sunday
- media
- member-app
questions:
- id: goes-live
  ask: Who starts the stream on Sunday?
  kind: person
  for: team
  saves: ours
- id: live-start
  ask: How long before the service does the stream start?
  kind: choice
  for: team
  saves: ours
  options:
  - At the start
  - 5 minutes before
  - 10 minutes before
- id: chat-host
  ask: Who watches the live chat?
  kind: person
  for: team
  saves: ours
- id: replay
  ask: Do you keep the replay up after Sunday?
  kind: yesno
  for: church
  saves: ours
not_yet:
- does: 'Anything in the Live room: a person runs it on the day'
  page: grow:live
---

## What it is

The Live room: going live, the switcher, the members' watch page and its chat, and groups meeting live.

## Off-limits

- Nothing beyond the screens' own walls.

## Common questions

(Grown from what people ask: the misses list adds them.)
