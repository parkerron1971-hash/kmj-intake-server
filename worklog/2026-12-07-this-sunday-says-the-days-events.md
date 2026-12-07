---
title: This Sunday says the day's own events first
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s fourteenth test call: the answer about this Sunday left out the church anniversary Kevin made in Events. Find why. When someone asks what''s going on a day, include that day''s events from Events alongside the service plan, something special first, before what''s missing. Cover no events, several, one over days, one that repeats, one only some people may see (keep its wall). Check chat and the This Sunday page. Keep the answer short. Replay the call''s question before and after. Don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The This Sunday page doesn't draw the day's events yet. Its read (GET /worship/services/{id}/sunday) carries them now as `events`; ThisSunday.tsx needs a small frontend change to show them."
  - "Length: with an event the answer runs a little longer than main's without it (108 to 130 words against 83 to 105 on the call's own question). Holding the screens and the stream back made it no shorter for certain (92 to 117), and on an \"everything\" question it was wrong, so it is gone."
  - "An event that repeats: the stock Events room keeps one date; a church writes a repeat in the notes, which the calendar doesn't show as a repeat, so this read doesn't either. What repeats on the calendar is a group's gathering, and those are read."
  - "An event over days is read only where the room keeps an end day (a field named end date, ends, until or through); the stock room has none, so there a weekend is one entry a day."
  - "Rooms booked and celebrations, also on the church calendar, stay out: the question is about gatherings."
decisions:
  - "One reader, in the page's own read (sunday_summary `events`, from church_day_events), not a rule of Chief's own: the hub verbs read only through the hub's routes."
  - "The church calendar's rules: an occasion that is the service itself (a service occasion within two hours of a plan, or with no time on one side, as church_leaders_note.calendar) stays out; groups on their cycle are what repeats."
  - "The wall: an invite-only occasion is for the owner and the people it was shared with or on its roster (events_rsvp_router.visible_to_member); no other login hears it is there. A church-only one is for every login that reads This Sunday."
  - "To keep the answer from growing: a coming service's empty After step and a team with no spots that day are left out of the read, and the lead line asks for the rest more briefly. A first wording told Chief to hold the screens and the stream until asked; the PR's review said an \"everything\" question should get everything, and it is gone. No word or sentence count."
  - "Every kind of group with a meet day is read (a team's rehearsal, a class), as the church calendar reads them (useChurchCalendar: every active group)."
  - "What's New: none in this PR. It mends Chief's answer to a question it already took, like the call-13 Sunday read (#2290); the entry comes with the page's half, when This Sunday draws the day's events."
  - "No new switch: the read sits under the hub's own SUNDAY_HUB and Chief's CHIEF_SUNDAY_HUB."
related: [2026-12-06-sunday-read-says-today.md, 2026-12-06-call-answers-lead-with-today.md]
---
On Kevin's fourteenth test call (Monday 2026-12-07) he asked "Tell me everything that's going on this Sunday."
Chief read the coming Sunday right and told him what its plan still needed, and never that the day is the
church's anniversary, which he had made in Services & Events two days before. "It explained what was missing and
ready but not the event part."

## Why Chief missed it

It was never in front of Chief. The This Sunday read (`chief_sunday_hub.this_sunday`) is the hub's own summary
(`sunday_summary`), and that read never looked at Services & Events. Chief's context lists the Events room by
name and count only, never its entries. The call check cut nothing from that answer. The This Sunday page reads
the same summary and misses it too.

## What changed

- `church_day_events.py` (new): `on_day(church, day, user)`, the day's other gatherings where the church calendar
  reads them: each Services & Events occasion dated that day (not the service itself), one that runs over days
  where its room keeps an end day, and the groups that meet that day on their cycle. Events first, by time; at
  most six; invite-only behind its wall. A read that fails raises.
- `sunday_summary.py`: the summary carries `events` (null and named in `unavailable` when it can't be read).
- `chief_sunday_hub.py`: This Sunday says the day's events first, right after its header ("On the church calendar
  that day: …. Say this first, before what the plan still needs"), and the groups on their own line after
  serving. A coming service leaves out its empty After step; a team with no spots that day says nothing. The
  verb's description names the events.
- `guidebook/church/sunday.md`: one paragraph on what Chief says first.

## Proof

- `__tests__/test_church_day_events.py`, 11 tests: no events; the call's shape (the anniversary at the
  service's time first, before the plan, the check-in copy of the service out); several by time, a later service
  in, an undated one out, groups on their own line; at most six; over days; groups on their cycle (every week,
  every other week, the first Sunday, a skipped date); the invite-only wall (owner, invited, on its roster,
  another login); every kind of group (a team, a class); the page's read carries `events` and names a failed read; the empty After step and a team with
  no spots. The file doesn't load on main (the reader isn't there).
- The hub, its wall, the leaders note, Chief impact and guidebook tests: 277 pass.
- Read-only on Kevin's church: main's read of the 13th has no event; this branch's second line is the
  anniversary at the service's time, and the check-in copy of the service stays out.
- The call's own question on the call's own prompt (`scripts/chief_call_live_turn.py`, production key):

| Tree | Runs | Words | The anniversary said | Said first |
|---|---|---|---|---|
| main | 2 | 83, 105 | 0 of 2 | — |
| first version | 3 | 134, 115, 116 | 3 of 3 | 3 of 3 |
| plus the trims | 3 | 109, 130, 122 | 3 of 3 | 3 of 3 |
| plus "what is ready waits" | 3 | 92, 117, 108 | 3 of 3 | 3 of 3 |
| the rest said briefly (this PR) | 3 | 130, 108, 109 | 3 of 3 | 3 of 3 |

The 14 runs cost $1.65 on the production key.

Chief impact: this_sunday's description and read now say the day's other events (Services & Events, the groups that meet) first; no new verb.
Guidebook: sunday (a paragraph on what Chief says first about a Sunday; checked moved to 2026-12-07).
What's New: not in this PR; it comes with the page's half (see decisions).
