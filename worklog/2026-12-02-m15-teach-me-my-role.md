---
title: "Teach me my role": five parts, one a turn, offered once (M-15 step 3)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "Go ahead with mission M-15 steps 2-3 yourself (... then teach-me-my-role and the guided new-church setup)"
status: in review
prs: [kmj-intake-server#2227]
migrations: []
left_undone: ["a new office login accepted isn't a 'role given' yet: business_users has no start time this reads", "a Sunday team part (worship_team) isn't either: its rows are read by email", "the guided new-church 'who does what' pass", "guided questions for team leaders' church notes (Kevin, 12-02) come with the guidebook's notes table"]
decisions: ["no store for progress: each part's result names the next, and the turn's WHO'S WHO block says how to ask for it, so it doesn't depend on a skill being carried", "offered once without a store: on the first chat after a role is given (a leader role said yes to or a group's leader row, in the last 30 days, and no saved turn of that login since); this turn is saved, so the next has none to offer", "the written steps are a church skill (teach-me-my-role.md) needing role_playbooks; any lane may use it, since it reads only the asker's own role", "rides CHIEF_ROLE_PLAYBOOKS (owner: Love City)"]
related: [2026-12-02-m15-role-playbooks.md, 2026-12-01-m15-whos-who.md]
---
`whos_who {me: true, playbook: true, step: 1-5}` reads one part of the asker's own role
(`church_playbooks.lesson`): 1 the role, 2 their week (with the read that says what's on their plate now),
3 where it's done, 4 one real thing now (read back, then their yes), 5 who to go to and what isn't theirs.
Each part says the next. `chief_whos_who.teach_offer` adds a one-time NEW IN A ROLE line to the turn's WHO'S
WHO block. `church_skills/teach-me-my-role.md` carries the steps where church skills are on. Tests:
`__tests__/test_church_playbooks.py` (five parts at Grace Baptist, a Member seat; offered once; an old role,
no person, the switch off never offer) and the church skills tests.
