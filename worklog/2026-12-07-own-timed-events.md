---
title: A meeting of your own on your calendar at its time, behind OWN_EVENTS (M-19, backend half)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s yes after his fourteenth test call: build his own timed events as proposed. An own_events table visible only to its owner; Chief''s add, move and cancel on the church''s clock; the Calendar at the real time and Church Home''s next meetings. Every login gets this for itself, at every church. Cover daylight saving changes, a meeting with no end time and two at once. Chief says the day and time back when it adds one and warns about a likely duplicate. Behind a switch, default off. A cross-review on account 1 before merging, since it is private data, and Kevin runs the SQL himself. Do not touch his existing staff-meeting tasks. Say whether a reminder before the meeting is a small addition on the alerts that exist; do not build it yet.'
status: PR open for its cross-review on account 1; not to merge before it. Kevin applies the SQL by hand
prs: [kmj-intake-server (this PR), solutionist-studio#1818 (the Calendar and Church Home half)]
migrations: [supabase/APPLY-2026-12-07-own-events.sql (NOT APPLIED)]
left_undone:
  - "The app's half is solutionist-studio#1818, also for cross-review: the Calendar at their time (a church calendar kind through useChurchCalendar), the pastor's next meetings on Home, and What's New with needs own_events. Only a church's Calendar draws them, and an office login's Home has no meetings list."
  - "A reminder before the meeting: not built, as asked. It is a small addition: two columns (remind_minutes, reminded_at), a sweep tick on the worker that claims due rows the way academy_reminders does, and push_notifications.send_to_user to the login that made it. chief_scheduler's schedule_action is not the path: it pushes to the business's owner, not the asking login, and is class C."
  - "Not tried on a live call. With OWN_EVENTS at owner, Kevin's test: \"put a staff meeting on my calendar tomorrow at 7 PM\", then move it to 2 PM, then cancel it."
  - "His existing staff-meeting tasks are untouched; nothing moves them into the new table. Chief only warns that a task with a name like it is due that day."
decisions:
  - "Its own table, not sessions: a session needs a person (sessions.contact_id), and every office login can read sessions. RLS has one rule, select only, user_id = auth.uid(): the owner never reads a seat's events. No login writes through the API; the server writes with the service role for the login it verified on the turn."
  - "The model writes the day and the time as said (\"tomorrow\", \"7 PM\"); the server places them on the business's clock (group_gatherings.zone), never a guessed one. Daylight saving: a time that doesn't happen that day is an hour later and the receipt says so; a time that happens twice is the first."
  - "No end time is stored as none and counts as an hour for a clash and on the calendar (minutes_when_no_end in the read)."
  - "Two at once are both kept, and the receipt names the other. The very same name at the very same time is not added twice. A name like one of theirs that day, or like an open task due that day, is a likely duplicate: said, still added."
  - "A cancel keeps the row (cancelled_at), so it can be put back. Moves and cancels find the event by name from today on, and ask which when two fit."
  - "Verbs class A and chief_only (off MCP, like the leaders schedule), every login (chief_areas ALL). The turn's line lives in the per-login tail, never a cached segment. The cached guide line and the session tool's words still say create_task, and now say: where YOUR OWN CALENDAR is in the turn, add_my_event."
  - "The read is GET /own-events/mine (two parts, so no site page name is reserved), any seat, 404 while off. Own events are not exported: they are one login's, and an export goes to the owner."
  - "The switch row's intent is every_church with no owner_since: it is off until the review and the SQL, then owner."
related: [2026-12-02-chief-own-meeting-on-the-calendar.md, 2026-12-07-this-sunday-says-the-days-events.md, 2026-12-07-chief-flow-push.md]
---
# A meeting of your own on your calendar at its time (M-19, backend)

**Kevin asked (through KAI):** in his fourteenth test call, "Put a staff meeting on my calendar for tomorrow at 7 PM"
made a task due that day. The calendar shows a task all day, at midnight, with the time only in its title, and Church
Home's next meetings never lists it. He said yes to a calendar of one's own.

**Built (backend, behind OWN_EVENTS, default off):**
- `own_events.py`: the switch, the verbs `add_my_event`, `move_my_event` and `cancel_my_event`, and the turn's line
  (the verbs plus their next seven days). Also the read `GET /own-events/mine`.
- `supabase/APPLY-2026-12-07-own-events.sql`: the table. Each login reads its own rows; only the server writes.
  `__tests__/own_events_db.mjs` runs it on PGlite (17 checks).
- Wired in: `ACTION_HANDLERS`, the step words, `action_registry`, `chief_areas`, the guidebook (Your week's verbs,
  plain words and a paragraph), What's New's `own_events` key, `account_lifecycle` (not exported, with the reason),
  `.env.example`, the switch row and the ledger row in `docs/MIGRATIONS.md`.
- A calendar session with nobody now points to the own calendar where it's on (`create_session`'s refusal).
- `__tests__/test_own_events.py` (45 tests) covers:
  - the clocks going forward and back, and 7 PM staying 7 PM across the change;
  - no end time, and two at once;
  - the very same event added twice, and a likely duplicate among their events and their tasks;
  - move keeping its length, and cancel keeping the row;
  - two that fit, and one login against another;
  - the read route, the switch off, an unattended turn, a tainted turn and an unread clock.

**To apply (Kevin):** run `supabase/APPLY-2026-12-07-own-events.sql` in the SQL editor. Its checks after are in the
file. Then set `OWN_EVENTS=owner` on both services to try it.
