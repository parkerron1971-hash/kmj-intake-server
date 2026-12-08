---
title: Booking hours and time zone never wipe a business's other settings when a read fails
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "In both, stop when the read isn't a list or finds no row. Nothing is written, and Chief says it wasn't saved and to try again."
status: waiting on Kevin
prs: [kmj-intake-server#2320]
migrations: []
left_undone: ["the same read-then-write-everything pattern elsewhere (listed below), for Kevin to decide; not in this PR", "every read-then-write of the whole settings can still lose a change made between the read and the write; only a database-side merge would close that"]
decisions: ["one PR, only chief_offering_actions.py's two availability functions and the verbs that use them", "a row whose settings are empty saves as before: there is nothing to lose", "a write that doesn't answer with the changed row says \"I couldn't confirm that saved\", because a write can land before an error", "reviewed on the other account and merged only on Kevin's OK"]
related: [2026-12-08-own-events-older-tasks.md]
---
Found in review of the own-events launch (OWN_EVENTS on for every church), which
sends more churches through set_business_timezone because Chief now asks for a
missing time zone.

## The problem

In `chief_offering_actions.py`, `_save_availability_settings` read the
business's `settings`, put the new `availability` in, and wrote the whole
`settings` back. A read that failed was taken for empty settings, so a working
write after it wiped every other setting. `_load_availability_settings` did the
same with the hours: a failed load gave the verb an empty schedule, and saving
one day wrote that over the rest. Neither checked the write, so every verb said
"updated" even when the write failed. `list_availability` called a failed read
"No availability set, open by default".

## What changed

- `_read_settings`: the whole settings, or None when the read isn't a list, finds
  no row, or holds settings that aren't an object. Empty settings are `{}`.
- `_load_availability_settings` returns None on a failed read, never `{}`.
- `_save_availability_settings` writes nothing on a failed read and is a save
  only when the write answers with the changed row. It returns None when saved,
  otherwise the words to say.
- Each verb that uses them stops: `set_availability_day`,
  `set_availability_override`, `add_block_range`, `remove_block_range`,
  `set_slot_granularity`, `set_lead_time`, `set_business_timezone`. A failed read
  says "Nothing was saved: I couldn't read your settings just now, so I left them
  as they were. Try again in a moment." A write that didn't land says "I couldn't
  confirm that saved. Look at your booking hours before trying again."
- `list_availability` says it couldn't read the booking hours.
- `chief_assignments._tz_for` already treated None as no zone (UTC).

Tests: `__tests__/test_availability_settings_safe_save.py`. Each rule was broken
in turn and failed tests: a failed read taken for empty, the write's answer
unchecked, list_availability's "open by default", and a verb ignoring the save.

## Other places that write the whole settings back

Not changed here; for Kevin to decide.

Same gap (a failed read starts from empty):
- `chief_grow_actions.py`: `_fetch_business_settings` returns `{}` when the read
  fails, and the verbs that use it write the whole settings back from that.
  Most of those writes aren't checked either.

Built from the turn's copy of the business, not a fresh read, with the write
unchecked (a copy without settings would wipe them, and a change since the turn
began is lost):
- `chief_offering_actions.py`: set_site_capability and setup_store.
- `chief_sms_actions.py`, `chief_agent.py` (autonomy),
  `chief_strategy_actions.py` (the second whole-settings write),
  `business_track_actions.py` (the second whole-settings write).

Stop on a failed read but don't check the write, so they can say it worked when
it didn't:
- `chief_offering_actions.py`: publish_booking_page.
- `chief_door_actions.py`: set_giving and its neighbour.
- `chief_of_staff.py`: add_testimonial, remove_testimonial and
  save_email_template.
- Outside Chief: `availability_router.py` (the same booking hours) and
  `booking_page_router.py`.

Already check both the read and the write, and can serve as the pattern:
`chief_strategy_actions.py` (the first), `business_settings.py`,
`celebrations.py`, `church_news.py`, `church_assignments.py`,
`church_leaders_note.py`.
