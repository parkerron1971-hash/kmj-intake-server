---
title: A meeting of your own on your calendar at its time, behind OWN_EVENTS (M-19, backend half)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s yes after his fourteenth test call: build his own timed events as proposed. An own_events table visible only to its owner; Chief''s add, move and cancel on the church''s clock; the Calendar at the real time and Church Home''s next meetings. Every login gets this for itself, at every church. Cover daylight saving changes, a meeting with no end time and two at once. Chief says the day and time back when it adds one and warns about a likely duplicate. Behind a switch, default off. A cross-review on account 1 before merging, since it is private data, and Kevin runs the SQL himself. Do not touch his existing staff-meeting tasks. Say whether a reminder before the meeting is a small addition on the alerts that exist; do not build it yet.'
status: PR open. Account 1's review, its recheck and the final check each said fix first; all three rounds are fixed here (below), and it waits on account 1 again. Not to merge before that. Kevin applies the SQL by hand
prs: [kmj-intake-server (this PR), solutionist-studio#1818 (the Calendar and Church Home half)]
migrations: [supabase/APPLY-2026-12-07-own-events.sql (NOT APPLIED)]
left_undone:
  - "The app's half is solutionist-studio#1818, also for cross-review: the Calendar at their time (a church calendar kind through useChurchCalendar), the pastor's next meetings on Home, and What's New with needs own_events. Only a church's Calendar draws them, and an office login's Home has no meetings list."
  - "A reminder before the meeting: not built, as asked. It is a small addition: two columns (remind_minutes, reminded_at), a sweep tick on the worker that claims due rows the way academy_reminders does, and push_notifications.send_to_user to the login that made it. chief_scheduler's schedule_action is not the path: it pushes to the business's owner, not the asking login, and is class C."
  - "Not tried on a live call. With OWN_EVENTS at owner, Kevin's test: \"put a staff meeting on my calendar tomorrow at 7 PM\", then move it to 2 PM, then cancel it."
  - "His existing staff-meeting tasks are untouched; nothing moves them into the new table. Chief only warns that a task with a name like it is due that day."
  - "Some churches had no time zone of their own on 2026-12-07 (a read-only count, given to KAI and not kept in this public repo; nothing written). Where one has none, the owner's or an admin's Chief asks for it and sets it with set_business_timezone, then adds the event in the same reply; any other login is told the owner or an admin needs to set it. Worth asking those churches before OWN_EVENTS goes to every church."
  - "The overnight notes and the standing playbook: made the owner's alone in their own PR (kmj-intake-server#2304), apart from M-19."
  - "No word list catches every conversation about one's own events, so the promise is only what is kept: \"Only you see it on the calendar\" (the app, the receipt, the guidebook, What's New). The private mark on a saved turn is on top of that, as far as words can tell."
  - "Tried on the call's real prompt (scripts/chief_call_live_turn.py, Love City, the login's block with an empty week, about 50 cents): the block won over the shared task line in 10 of 10 turns. With the firmer wording a bare hour went as said in 4 of 4, but Chief can still say a time aloud (\"10 AM\") before the server asks which; worth hearing on Kevin's test call."
  - "Not timed: turn_line's reads (the switch, the clock, the week) before Chief answers, on every turn where the switch is on."
decisions:
  - "Its own table, not sessions: a session needs a person (sessions.contact_id), and every office login can read sessions. RLS has one rule, select only, user_id = auth.uid(): the owner never reads a seat's events. No login writes through the API; the server writes with the service role for the login it verified on the turn."
  - "The model writes the day and the time as said (\"tomorrow\", \"7 PM\"); the server places them on the business's clock, never a guessed one. Daylight saving: a time that doesn't happen that day is an hour later and the receipt says so; a time that happens twice is the first."
  - "After account 1's review (reviews/M-19-review.md on account 1), the private part is the whole turn, not just the table. History (audit_log) keeps fixed words for the three verbs, on success and on failure (\"Changed their own calendar\"): no title, time, place or result. A turn where one of the verbs ran or was tried, or whose words name one of the login's own events from the turn's line, is saved with metadata {\"private\": \"own\"} (chief_turns_by_login.PRIVATE). The owner's read of the team, the overnight notes, the weekly couldn't-answer list and the owner's export skip it; the login's own recall still reads it. The export also gives another login's activity rows for these verbs fixed words. The verbs carry \"private\": True in action_registry."
  - "The holder for the turn's mark is set once per turn and changed in place, because the verbs run in asyncio.to_thread (a copy of the context): a ContextVar set inside the thread would never reach the save."
  - "The clock is the church's hours' zone, then its owner's profile, and stops there: never PLATFORM_DEFAULT_TZ or UTC (business_tz goes on to those). No zone: Chief asks for it."
  - "An hour from 1 to 12 with no AM or PM is asked about (\"07:00\" and \"19:00\" are a 24-hour clock). A move or cancel acts on an exact name, or a title holding every word said; a name only alike is asked about by name. A day or a time that was said and couldn't be read refuses. from_time on a move and time on a cancel say which one; a six-letter id is in the turn's line and the which-one reply, and event_id takes it. Names match in any alphabet, and a title with no words left (\"1:1\") matches as written."
  - "The likely-duplicate warning reads only tasks given to this login or to nobody."
  - "After the recheck (account 1, at aa09098c): Chief always sends the verb with what was said, a bare hour or no time zone included, and the server says what is missing, so a turn that only asked is still a try and is marked. Where the switch is on, asking about \"my calendar\", \"my schedule\", \"my appointment\", \"what do I have\" or \"am I free\" marks the turn too. Titles mark it from 30 days back to 400 ahead, cancelled ones included (one read, which also gives the week): one distinctive word was enough then (narrowed after the final check, below), whole words only, and a title of everyday words needs two or more, all there (own_events.EVERYDAY), so \"the rest of the staff keys\" stays readable for the pastor."
  - "The overnight pass and the weekly couldn't-answer list read only rows with a login while turns keep one: a row with none is the app's second copy of a chat the server saved, without the mark."
  - "Names: as written first, then the same words, then every word said; a number is dropped only when it is a time (AM, PM or a colon), so Week 4 never cancels Week 3, and \"Kim\" asks between \"1:1 with Kim\" and \"Lunch with Kim\". An id and a name that disagree ask. A failed try's History says \"Their own calendar wasn't changed\" on both its lines."
  - "The shared guide still maps \"Put my staff meeting on my calendar Tuesday at 10\" to a task (unchanged where the switch is off); the login's block names that line and replaces it for this login."
  - "Undo: the turn's block tells Chief to cancel or move back the one it just changed, never undo_last. Nothing goes in the shared undo log, which the owner can read."
  - "Switch off is exactly today: add_my_event's words are only in the per-login block, not the cached guide line or the session tool's text."
  - "No end time is stored as none and counts as an hour for a clash and on the calendar (minutes_when_no_end in the read)."
  - "Two at once are both kept, and the receipt names the other. The very same name at the very same time is not added twice. A name like one of theirs that day, or like an open task due that day, is a likely duplicate: said, still added."
  - "A cancel keeps the row (cancelled_at), so it can be put back. Moves and cancels find the event by name from today on, and ask which when two fit."
  - "Verbs class A and chief_only (off MCP, like the leaders schedule), every login (chief_areas ALL). The turn's line lives in the per-login tail, never a cached segment."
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
  `__tests__/own_events_db.mjs` runs it on PGlite (18 checks, with the three indexes).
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

**Fixed after account 1's review (same PR):**
- Must fix 1, History: `audit_log.record_chief_turn` keeps fixed words for a private verb (`action_registry.is_private`).
- Must fix 2, saved turns: the private mark (`chief_turns_by_login.PRIVATE`, `is_private`), set in `_conversation_row`
  and `_archive_turn`. `chief_team_conversations`, `chief_brain_pass.gather`, `guidebook_nightly.misses` and
  `account_lifecycle`'s export skip it.
- Must fix 3, finding the one meant: the exact name first, time and id, any alphabet, "1:1".
- Should fix 1 to 8, and the small things: a bare hour asked about; never a near name, an unread day or an unread
  time; tasks only theirs; no guessed time zone; undo words; the shared words as before; the move's length measured as
  moments; the read's clock off the event loop; "on your calendar" in the call check; an index on `user_id`; the
  guidebook's sentence.
- `__tests__/test_own_events.py` now has 68 tests, the review's nine among them.

**Fixed after the recheck (same PR):**
- The must-fix: always send the verb (a bare hour, no time zone); the backstop on asking about one's own calendar;
  titles over 30 days back to 400 ahead with cancelled ones, by distinctive words; the overnight pass and the weekly
  list skip rows with no login.
- The promise is "Only you see it on the calendar" in the receipt and the guidebook (and the app and What's New, #1818).
- An id and a name that disagree ask; names as written before numbers are dropped; a login that can't set the time
  zone is told who can; the zone set earlier in the same turn is read again; one History line for a failed try; the
  header's clock sentence.
- The login's block replaces the shared guide's task line for this login, tried on the real prompt (above).
- `__tests__/test_own_events.py` now has 93 tests, the recheck's nine among them.

**Fixed after the final check (same PR):**
- One distinctive word of a title no longer marks a turn on its own: it needs the event's own time or date said as
  one ("at 12", "7 PM", "the 28th", its weekday, today or tomorrow; never a bare number), or "my" or "your" just
  before it. All of a title's words, two or more, still do. Church words (pastor, Easter, baptism, wedding, usher
  ...) are everyday, and so are the words of the church's own name; small words like "con" never count.
- "What do I have" counts only at the end of the question or before a time word, so "What do I have to do to add a
  visitor?" is ordinary work.
- The owner's read of the team never says "nobody" where own events are open: it says there is nothing to show,
  and every answer adds "Turns about someone's own calendar aren't included" (said every time, it gives nobody
  away).
- The verb reads the church's row again for its time zone, so a zone changed earlier in the same turn is the one
  used. With CHIEF_TURNS_BY_LOGIN off, the overnight pass and the weekly list count rows with no login again.
- `__tests__/test_own_events.py` now has 105 tests, the final check's four among them.

**To apply (Kevin):** run `supabase/APPLY-2026-12-07-own-events.sql` in the SQL editor. Its checks after are in the
file. Then set `OWN_EVENTS=owner` on both services to try it.
