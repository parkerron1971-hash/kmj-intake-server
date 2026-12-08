---
title: A meeting saved as a task before the calendar can be moved or taken off (own_events)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, for Kevin, after his calendar test call: "it just couldn''t adjust what was there before the upgrade". Find out from the code what happens when someone asks Chief to move or cancel a meeting and the only match is an older task, a calendar session or a church event (no chats or records opened). If it is a meeting saved as a task: when no own event matches but one of this login''s tasks with a time in its name does, Chief says it is saved as a task and offers to put it on the calendar at the new time and close the old task, both only after a yes; a cancel offers to close the task. Never touch someone else''s task, never guess between two matches, change no old records in bulk, follow the switch. PR with tests; W9 reviews. Later, Kevin approved merging it once W9 clears it and CI is green.'
status: PR open; Kevin approved the merge once W9 clears it and every check is green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Calendar sessions and church events: move_my_event and cancel_my_event still don't look at them. A session can be changed with update_session; a church event (Services & Events) only on its page. Not part of this fix."
  - "A task whose name has an hour without AM or PM (\"Lunch at 12:30\") isn't offered: the time is never guessed."
  - "complete_task still matches any open task in the business by part of its name, not only this login's (seen while reading; not changed here)."
decisions:
  - "What the code did: move_my_event and cancel_my_event look only in this login's own_events rows. With only a task called that, Chief was told \"nothing on your calendar from today on is ... Nothing changed\", and no verb could move a task's time (complete_task only closes one; delete_task only a task made in the last day)."
  - "Which tasks: open, due from today on, a clock time with AM or PM (or hh:mm) in the name, and given to this login or to nobody. Chief's create_task records nobody (no created_by), so a task given to nobody counts as theirs, the same rule as the likely-duplicate warning (_tasks_due). Given to another login, or to a person on the roll: never named, offered or closed."
  - "Where: only after no event of theirs has the name; their own event always wins. The day and time they said narrow it. Two that fit: which one, by day, and nothing changes."
  - "The yes: the offer names the exact action to send (add_my_event or cancel_my_event with from_task). It runs only on a later turn than the offer: each offer is kept in-process for 15 minutes with chief_holds' count of this login's turns here. On the same turn, with no offer (a restart), or with no counted turn, it is asked about again and nothing changes."
  - "On the yes: a move adds the event at the new time (the task's own day and time where not said), then closes that one task (status done, completed_at, filtered by id, business, still open and still theirs); a cancel closes the task. The receipt says the task was closed, or that it couldn't be and is still on their tasks. The task being closed isn't called a likely duplicate."
  - "The switch: off, every one of these refuses before reading a task (_signed)."
related: [2026-12-08-own-events-every-church.md, 2026-12-08-own-events-owner.md, 2026-12-07-own-timed-events.md]
---
Read first: 2026-12-08-own-events-every-church.md (the launch this follows).

Tests: `__tests__/test_own_events.py`, the section "A meeting saved as a
task before the calendar". It covers:
- a move offers and runs only on a later turn, closes the task and isn't
  added twice;
- a cancel offers to close the task and closes it on a later yes;
- someone else's task, or one given to a person, is never offered, named
  or closed;
- two that fit ask which, and the day picks one;
- done, past and untimed tasks aren't offered;
- their own event wins;
- a move with no new day or time says it's a task;
- a yes with no offer, or with no counted turn, is asked first;
- off changes no task;
- the time in a task's name is read correctly.

Rehearsed: with the later-turn rule removed, the move and cancel tests
fail; with the ownership rule removed, the someone-else's-task test fails.
