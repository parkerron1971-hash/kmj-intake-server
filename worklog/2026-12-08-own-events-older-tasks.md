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
  - "A typed \"sure\" or \"ok\" alone isn't a yes (the shared rule for typed go-aheads, chief_said_again.go_ahead): Chief asks again."
  - "W9's small notes, for later: the task read takes the first 200 open tasks from today on (at a church with more, a second match could be missed; ask for the day when 200 come back); _tasks_due (the live \"may be the same meeting\" note) still reads tasks with the server's access, and the role check would fit there too."
  - "W9's fix-soon from #2318's review, its own PR: setting the time zone (chief_offering_actions._save_availability_settings) writes the settings back whole after a read that may have failed."
decisions:
  - "What the code did: move_my_event and cancel_my_event look only in this login's own_events rows. With only a task called that, Chief was told \"nothing on your calendar from today on is ... Nothing changed\", and no verb could move a task's time (complete_task only closes one; delete_task only a task made in the last day)."
  - "Which tasks: open, due from today on, a clock time with AM or PM (or hh:mm) in the name, and given to this login or to nobody. Chief's create_task records nobody (no created_by), so a task given to nobody counts as theirs, the same rule as the likely-duplicate warning (_tasks_due). Given to another login, or to a person on the roll: never named, offered or closed."
  - "Where: only after no event of theirs has the name; their own event always wins. The day and time they said narrow it. Two that fit: which one, by day, and nothing changes."
  - "The yes (rebuilt on W9's review at eb50a03f): the offer is kept whole, the action it would run and the question it asked, one per login and business, the newest only (OFFER_S, 15 minutes, in-process). It runs only when the turn is a later one than the offer's and the very next after the reply that asked (chief_holds.last_reply, which must hold the question: the task's name, and on a move its new time and day, in a closing yes-or-no question about closing the task); the words are a yes and nothing more (typed: chief_said_again.go_ahead; on a call: chief_spoken_yes.clear_plain_yes, within its YES_S); and the verb and task sent are the ones offered. What runs is the kept action, never the one sent with the yes. Anything else offers what was sent, in its own words, and changes nothing."
  - "W9's rechecks at 7f9a1bf2 and 9dfd3dfa: the question must be the kept one and ask nothing else, judged by what is ACCEPTED (a list of words to refuse was always short). The kept question word for word (quote marks, case and spacing aside) always counts, which is also what lets a move with an end, a length or an end after midnight be confirmed. In Chief's own words: a kept close is one whole-sentence form, \"Want me to / Do you want me to / Would you like me to / Should I / Shall I / Can I (go ahead and) close that task\" (_CLOSE_ONLY); a kept move says its new start and day, every time in it is the new start, its end or the task's old time, every weekday, month, date, year, today or tomorrow is the new day, and every other word is one of a short list (_MOVE_WORDS), so \"next\", \"following\", \"week\", \"fifteenth\" or \"or\" make it another question. The task's name is taken out before the reply is cut into sentences, so a \"Dr.\" or a \"?\" in it ends none. A refusal changes nothing and Chief asks again."
  - "W9's recheck at d29e331a: two tasks with the same name. The question now says which task, by its due day and time (\"Want me to close the task “Staff meeting, 7:00 PM”, due Tuesday, December 8 at 7:00 PM?\"; a move ends \"and close the task due …?\"), and the receipt says the due day. Chief's own wording counts only in the reply that made the offer, before anyone could change anything; on any later turn only the kept question word for word counts. While an offer waits, the turn's line gives Chief that question to ask again word for word, and says to send the verb again if they changed anything (own_events.waiting_line), so a yes to the question asked again still runs and never loops."
  - "On the yes turn the turn's line gives Chief the kept action word for word (own_events.yes_line, from turn_line, which now takes the turn's words and whether it is a call): the next turn's history carries no action results, so the task's id is never left to the model. The offer is needs_confirmation, so the reply's fallback reads its label (the whole question), never the instructions for Chief."
  - "Who: only a login that may change the church's tasks, as the database's rule says (business_users_router.role_of: owner, admin, manager or member). A Viewer or a login with no seat is never offered a task (it hears the old \"nothing on your calendar\" answer and its tasks are never read), and from_task changes nothing for them. The close is written as the person (sb_patch_as_user with their own token), so the database has the last word; with no token nothing is closed, and a lost answer says it couldn't tell."
  - "On the yes: a move adds the event at the new time (the task's own day and time where not said), then closes that one task (status done, completed_at, filtered by id, business, still open and still theirs); a cancel closes the task. The receipt says the task was closed, or that it couldn't be and is still on their tasks. The task being closed isn't called a likely duplicate."
  - "The switch: off, every one of these refuses before reading a task (_signed)."
related: [2026-12-08-own-events-every-church.md, 2026-12-08-own-events-owner.md, 2026-12-07-own-timed-events.md]
---
Read first: 2026-12-08-own-events-every-church.md (the launch this follows).

Tests: `__tests__/test_own_events.py`, the section "A meeting saved as a
task before the calendar". It covers:
- a move offers, runs on their next message's yes, closes the task as the
  person and isn't added twice;
- a cancel offers to close the task and closes it on their yes;
- the same turn, and anything but a yes ("no", a question, "yes, but make
  it 3"), change nothing even with from_task sent;
- a yes two turns later, after a turn with no reply, to a reply that never
  asked, or on a call after YES_S changes nothing; a yes to the same
  question asked again a turn later runs it;
- on a call, only a clear plain yes runs it;
- a yes to the move never runs as only the close, and what runs is what
  was offered, whatever is sent with the yes;
- only the newest offer is kept;
- a yes to a changed question (a close kept and a move asked in any of
  five wordings; a move kept and another date, time, month, day, "next",
  "following" or "fifteenth" asked, or a choice) never runs the kept offer;
  the same move or close in Chief's own words still does;
- a move with an end in the same half of the day, a length in minutes, or
  an end after midnight runs on the yes to the server's own question;
- a close or a move kept, then Chief asking in its own words about the
  other task of the same name, or one whose name holds the same words:
  neither task closes; Chief's own words a turn later are asked again;
- a question in between, then the kept question word for word, runs it,
  and the turn's line in between gives Chief that question;
- a name with a full stop in it ("Dr.") can be moved;
- a Viewer or a login with no seat is never offered a task, and from_task
  changes nothing for them;
- with no token of theirs nothing is closed, and a lost answer is said;
- someone else's task, or one given to a person, is never offered, named
  or closed;
- two that fit ask which, and the day picks one;
- done, past and untimed tasks aren't offered;
- their own event wins;
- a move with no new day or time says it's a task;
- a yes with no offer (a restart), or with no counted turn, changes nothing;
- off changes no task;
- the time in a task's name is read correctly.

Rehearsed (each rule removed in turn, the tests that then fail): the yes
words, the five anything-but-a-yes tests; the reply asked, two; the very
next turn after it, and the call's window, one each; the verb, and the kept
action, one each; the call's clear yes, three; the team seat, one;
after the rechecks: every time, every date, the month and today, one each;
the name taken out first, five; the kept question word for word, three; the
close's one form, four; the move's own words, four; own words only in the
offer's reply, four; the close and the move naming the task, three and two;
the waiting line, one. Before
the review: the ownership rule, the someone-else's-task test.
