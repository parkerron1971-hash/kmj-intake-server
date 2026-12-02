---
title: Chief's people words are every church's (M-15 PR 1)
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: "Remove the Love City names from the shared instructions, and fix the 8 contradictions you found."
status: in progress
prs: [kmj-intake-server#2217]
migrations: []
left_undone: ["contradiction 2 (six sources of 'answers to') is answered by the whos_who lookup, M-15 PR 3-4", "the per-church roles summary (church_roles.chief_lines) still reads a team's leader from the role row; the WHO'S WHO directory replaces it"]
decisions: ["the shared manual's example people are a fixed made-up few (a test holds it)", "the office-overseer lane is 'Over the office', not 'Executive Pastor'", "Chief's What's New needs Chief's own switch for group leaders and the Sunday hub"]
related: [2026-11-28-m8-group-leads.md]
---
The M-15 audit (kai/reviews/M-15-chief-people-roles.md) found one church's real names, an admin's address
and "the Executive Pastor" in the manual every business's Chief reads, the starting duties in that church's
words (Love Works, Leaderschool, Teen Bible Study), and eight places where two instructions about people
disagreed. This replaces the names with a fixed made-up few, makes the overseer lane "Over the office",
rewords the duties, and fixes contradictions 1 and 3-8: a team's leader is the group's own leader where
group leaders are on; THE OFFICE's off-switch rule names a read instead of "say you don't know", and the
manual defers to it; shepherding is a lookup, not a closed room; This Sunday, Groups and Leaders name the
M-7/M-8 reads; the serving duty no longer claims team leaders; a Member seat is "a Member login", and the
manual no longer promises it THE OFFICE; Chief's What's New waits on Chief's switch too.
`__tests__/test_chief_people_words.py` holds all of it.
