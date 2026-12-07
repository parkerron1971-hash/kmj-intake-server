---
title: His own meeting goes on the calendar as a task on its day; a calendar session is only with one person
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his ninth test call: diagnose it, list the bugs with a fix for each, and start fixing them as small proven PRs.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "A calendar session WITH a person still has the time bug #2210 fixed for reminders: a plainly written time (\"2026-12-08T10:00:00\") is stored as UTC, so 10 AM in Michigan lands at 5 AM. Measured before this change, 4 of 6 runs wrote it that way. Its own PR next."
  - "A task has a date and no time, so the meeting shows on its day with the time in its title, not at 10 o'clock. A timed meeting of his own would need sessions.contact_id to be optional (SQL Kevin applies by hand, and the calendar screen checked for a session with nobody). Not done; Kevin's call."
  - "Asked in one turn (\"Put my staff meeting on my calendar for Tuesday at 10\"), Chief now opens with \"Today is Wednesday, December 2, so the next Tuesday is December 8\" (6 of 6 runs), a sentence it did not say before. Not changed."
decisions:
  - "Three places say the same thing: the tool's own words (a session can't be saved without its person; his own meeting is create_task with the day and the time in its title), the guide's calendar mapping, and the handler, which now refuses a session with nobody before the database, in plain words."
  - "The guide line first said why (\"a session is always with one person…\"), and Chief said that reason back to him in 3 of 3 runs (\"a staff meeting is a task on its day, not a session\"). It now says only what to do, and that sessions and tasks are Chief's words, not his."
  - "A name that matches nobody is said as that (\"nobody named … is in your contacts\"), not as a database failure."
related: [2026-12-02-chief-call-failure-said-plainly.md, 2026-12-01-chief-today-on-the-business-clock.md]
---
Kevin's ninth test call (2026-12-02, 22:22 UTC): "You can put it on my calendar and send me a text to remind me
of that", about his own staff meeting on Tuesday at 10. Chief wrote a calendar session with nobody, three times.
The database won't keep a session without the person it is with (`sessions.contact_id` is required, though the
tool called it optional), so each failed as "insert failed" and he heard "try again in a moment". Love City has
no calendar sessions at all.

## What changed

- `mcp_server.WRITE_TOOL_SCHEMAS["create_session"]`: a session is with one person and can't be saved without
  one; his own meeting is `create_task` with the day and the time in its title.
- `chief_prompt.py` (CALENDAR AWARENESS): one mapping line for his own meeting.
- `chief_of_staff.handle_create_session`: with nobody named, or a name that matches nobody, nothing is written
  and the reason is said plainly (`SESSION_NEEDS_A_PERSON`).

## Proof

On the call's own prompt and model for Kevin's church, three runs each (writes refused by the script; about
$2.10 on the production key):

| Asked | Before | After |
|---|---|---|
| The call's turn 2, after turn 1 as it was | `create_session` with nobody, 3 of 3 (each would fail) | `create_task` "Staff meeting, 10:00 AM", due 2026-12-08, 3 of 3, beside the reminder text |
| "Put my staff meeting on my calendar for Tuesday at 10." | `create_session` with nobody or with his own name, 3 of 3 | `create_task` "Staff meeting, 10:00 AM", due 2026-12-08, 3 of 3; "session" never said |

Tests: `test_chief_session_needs_a_person.py` (7), plus the prompt, cache, tool and Chief tests that read these
files (324 passed).
