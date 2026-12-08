---
title: Booking hours and time zone never wipe a business's other settings when a read fails
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: "In both, stop when the read isn't a list or finds no row. Nothing is written, and Chief says it wasn't saved and to try again."
status: in progress
prs: []
migrations: []
left_undone: ["the fix itself: no code is changed yet on this branch (see where this was left)", "tests: a failed read, an empty read and a failed write each leave settings untouched with an honest reply; a normal save keeps every other setting", "a read-only check of whether any business already lost its settings this way (settings holding nothing but availability), counts only", "list the other places with the same pattern for Kevin; don't widen this PR without asking"]
decisions: ["one PR, only chief_offering_actions.py's two availability functions and the verbs that use them", "not merged without Kevin's approval"]
related: [2026-12-08-own-events-older-tasks.md]
---
Found in review of the own-events launch (OWN_EVENTS on for every church), which
sends more churches through set_business_timezone because Chief now asks for a
missing time zone.

## The problem

In `chief_offering_actions.py`, `_save_availability_settings` reads the
business's `settings`, puts the new `availability` in, and writes the whole
`settings` back. If that read fails (`sb_get_as_service` returns None) it
starts from an empty dict, so a working write that follows wipes every other
setting. `_load_availability_settings` has the same gap: a failed read returns
`{}`, the verb adds one day or one value to it, and the save writes that over
the saved hours. Neither checks the write: `sb_patch_as_service` returns None on
a failure and `[]` when no row matched, and every verb still says "updated".

## Where this was left

Stopped for a PC restart before any code change. The branch holds only this
note.

Done:
- Read both functions, the helpers' return values (`sb_clients._sync_request`:
  None on a transport error or 4xx/5xx; PATCH returns the changed rows because
  the service headers ask for `return=representation`), and every caller.

Callers of the two functions:
- In `chief_offering_actions.py`: `handle_set_availability_day`,
  `handle_set_availability_override`, `handle_add_block_range`,
  `handle_remove_block_range`, `handle_set_slot_granularity`,
  `handle_set_lead_time`, `handle_set_business_timezone` (load, then save), and
  `handle_list_availability` (load only: on a failed read it says "No
  availability set, open by default", which is wrong).
- `chief_assignments._tz_for` (load only; already safe with `or {}`, falls back
  to UTC).

Next, the plan:
1. `_load_availability_settings` returns None when the read isn't a list, finds
   no row, or the row's `settings` isn't a dict (a row whose `settings` is null
   is fine: nothing to lose, start from `{}`).
2. `_save_availability_settings` does the same read check, returns False
   without writing when it fails, and returns True only when the PATCH answers
   with a non-empty list.
3. Each verb above stops on None from the load ("Nothing was saved: I couldn't
   read your settings just now. Try again in a moment.") and on False from the
   save ("I couldn't confirm that saved. Look at your booking hours before
   trying again."), never "updated". `handle_list_availability` says it
   couldn't read the hours instead of "open by default".
4. Tests in a new `__tests__/test_availability_settings_safe_save.py` with a
   fake `sb_clients`: a failed read, an empty read and a failed write each
   leave settings untouched with an honest reply; a normal save keeps every
   other setting. Run only that file and `test_chief_sets_up_booking.py`, one
   process, no `-n`.
5. The read-only count on the live service: businesses whose `settings` hold
   nothing but `availability`. Counts only, in chat, never here.

## Other places that write the whole settings back (not yet read one by one)

Each needs checking for "a failed read starts from empty" and "the write isn't
checked". To list for Kevin, not to fix in this PR:
- Chief's actions: `chief_offering_actions.py` (other writes near lines 373,
  652, 851), `chief_door_actions.py` (114, 171), `chief_grow_actions.py` (233,
  335, 628, 764, 845), `chief_of_staff.py` (11698, 11773, 12058),
  `chief_sms_actions.py` (256), `chief_strategy_actions.py` (481, 1165),
  `chief_agent.py` (546), `business_track_actions.py` (481, 1077).
- Outside Chief, the same booking hours: `availability_router.py` (339) and
  `booking_page_router.py` (199).
- Some already check the write (`business_settings.py`, `celebrations.py`,
  `church_news.py`, `church_assignments.py`, `church_leaders_note.py`), which
  can serve as the pattern.
