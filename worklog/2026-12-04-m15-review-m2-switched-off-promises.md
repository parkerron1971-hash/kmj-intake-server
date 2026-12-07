---
title: Abilities switched off at a church are never promised there (M-15 review, M2)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from the M-15 cross-review (kai/reviews/M-15-review.md): fix forward today as small PRs, merged after green (Kevin confirms). M2: abilities switched off at a church must not be promised there; lesson part 2 must not call a lookup that refuses (fail closed, per church switches). The rollback, if it could not land within a day: CHIEF_ROLE_PLAYBOOKS=owner.'
status: shipped
prs: [kmj-intake-server#2271]
migrations: []
left_undone:
  - "The guidebook's written serving chapter still says \"ask Chief 'when am I serving?'\", which holds only where serving through Chief is on (the review's S5, before the guidebook's own push)"
decisions:
  - "Each switched verb carries its own open_here, the way chief_group_leads and chief_sunday_hub do: serving (CHIEF_SERVING_SPOTS, and the page not off), job descriptions (CHURCH_ASSIGNMENTS), the leaders schedule (CHURCH_SCHEDULE) and the volunteers' week (serving_week follows CHURCH_WEEK, its own gate, not the schedule's as the review guessed)"
  - "No read inside the gate (it also runs in the answer check, inside a streaming turn): member_asks.switch_open_kept says on, or owner and the platform owner's church as this replica already knows it. The turn's own blocks ask that every turn, so it is warm at Love City; can't tell is no"
  - "The platform owner's own login opens job descriptions and the schedule at any church (each module's _switched_on). A church-wide gate can't see the login, so at another church they aren't offered to him either: fail closed, never offered where they refuse"
  - "The WHO'S WHO block names each drill-in verb (list_map, everyone_who_leads, job_of, whose_job) only where it answers, from the same gates, and says 'use it' for one"
related: [2026-12-04-m15-lesson-your-week-yours-first.md, 2026-12-04-serving-read-says-your-own-spots.md]
---
The cross-review found that since the push (#2250), at every church but Love City, playbooks and "teach me my role"
promised serving, job-description and volunteers'-week abilities that are switched off there. Lesson part 4 offered
"offer an open spot" as the one real thing, and on a yes it failed. Since #2270, part 2 sent Chief to
`serving_spot {"me": true}`, which refuses at those churches.

## Cause

A playbook keeps only verbs that are on (`church_playbooks.chief_can` → `chief_truth._switched_off`), and that test
trusts a handler's `open_here`. The serving, job-description and schedule handlers had none, so they read as on
everywhere.

## What changed

- `member_asks.switch_open_kept(mode, business_id)`: a per-church switch's answer without a read.
- `open_here` on every handler of `chief_serving_spots`, `chief_church_jobs` and `chief_church_schedule`
  (`serving_week` on the volunteers' week's switch).
- `chief_whos_who`: the block's drill-in verbs come from the same gates.
- This also fixes, with no change of their own, the guidebook's generated "what Chief can do here", lesson part 2's
  own-serving line, lesson part 4, and role-course lessons, which all go through `chief_can`.

## Proof

- `__tests__/test_church_playbooks.py`: at Grace Baptist (not the owner's church), with every switch at its default,
  no playbook, lesson part, WHO'S WHO block or guidebook "chief" section, for any of its people, names a serving,
  job-description, schedule or group-leads verb. Switched on, the same people hear `serving_spot` and
  `offer_serving_spot`. Each switched verb's gate: on, owner (only the known owner's church), off.
- Two older tests had pinned the bug (a greeter's playbook and a team leader's lesson at Grace promised
  `serving_spot` / `offer_serving_spot`). They now say it isn't promised there, and is once switched on.
- 483 pass across the playbooks, who's who, serving, jobs, schedule, role courses, guidebook, answer check, group
  leads, Sunday hub, member asks, church skills and sample-church files.
