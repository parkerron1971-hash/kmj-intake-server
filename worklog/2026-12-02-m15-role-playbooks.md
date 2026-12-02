---
title: Role playbooks, through Chief's who's who (M-15 step 2)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "Go ahead with mission M-15 steps 2-3 yourself (the who's-who lookup and role playbooks, then teach-me-my-role and the guided new-church setup)"
status: in review
prs: [kmj-intake-server#2225]
migrations: []
left_undone: ["the church's own wording: the small role-notes table (an APPLY SQL for Kevin) and draft/save verbs are the next PR", "teach me my role (the church skill, offered once after a role is given) builds on whos_who {me: true, playbook: true}", "the guided new-church 'who does what' pass", "Sunday team leaders' Chief verbs are still narrower than the page (M-7 scope, the loose-ends PR)"]
decisions: ["no new verb: playbook: true on whos_who, so Chief's tool list and chief_of_staff.py don't change (KAI: keep chief_of_staff.py edits small)", "no model call: put together from the duty catalog, the church's own roles and their jobs, M-8's group kinds, M-7's Sunday roles, serving places and the who's who's answers-to", "a playbook names a Chief verb only where it exists and its switch is open at the church (chief_truth._switched_off), and for the asker's own playbook only verbs their lane allows", "CHIEF_ROLE_PLAYBOOKS defaults to owner (Love City) and needs CHIEF_WHOS_WHO open too; push list row 8"]
related: [2026-12-01-m15-whos-who.md, 2026-12-01-m15-people-words.md]
---
`church_playbooks.py` gives every role at a church the same six parts: in short, yours, your week, where
it's done (the menu's words, and what Chief can do there), who you answer to and who to go to, and what
isn't yours. It covers office duties, a church's own leader roles, group and team leaders by kind, the
Sunday planner and media and tech, a serving place, a department, Kids check-in and each kind of login.
A person's playbook puts all their parts together ("teach me my role"); a Member asking about someone
else never sees that person's office duties. `chief_whos_who` reads it with `playbook: true`, and the
turn's WHO'S WHO block tells Chief so only where playbooks are on. Tests:
`__tests__/test_church_playbooks.py` (Grace Baptist; every named verb exists; a switched-off verb is
never promised; the switch; no church's own words in the tables).
