---
id: roles
title: Leaders, roles and logins
group: The office
order: 4
covers: 'Who does what: logins and their areas, roles, duties, job descriptions, departments, the leaders map, playbooks'
for:
- pastor
- office
owner: church-office
checked: '2026-12-02'
spoken: This chapter is who does what. Each login has its areas, each person their roles and duties, and every role
  has a playbook. Ask me who leads something, or what you're responsible for.
pages:
- operate:areas
- operate:leaders
verbs:
- whos_who
- list_duties
- move_duty
- undo_duty
- sheet_of
- ask_into_role
- take_off_role
- draft_church_role
- list_church_jobs
- draft_church_job
- save_church_job
- remove_church_job
- job_of
- whose_job
- draft_job_description
- set_job_description
- undo_job_description
- list_map
- draft_map
- change_map
- apply_map_change
- discard_map_change
- undo_map_change
- adopt_template
- answer_ask
- undo_ask
- list_asks
- everyone_who_leads
- people_under
- assignments_of
- suggest_work_change
routes:
- /church/areas
- /church/roles
- /church/leaders
- /church/duties
- /church/keepers
- /church/owner-person
- /team
- /collaborators
never: []
related:
- getting-started
- office-team
- groups
- serving
questions:
- id: new-leader-ask
  ask: Who should a new leader go to first with questions?
  kind: person
  for: church
  saves: ours
- id: background-before
  ask: Must leaders have a background check before they start?
  kind: yesno
  for: church
  saves: ours
- id: leader-term
  ask: How long does a leader usually serve before you check in about it?
  kind: choice
  for: church
  saves: ours
  options:
  - One year
  - Two years
  - No set term
- id: leaders-meet
  ask: When do your leaders meet together?
  kind: text
  for: church
  saves: ours
not_yet:
- does: Invite a new login or change its areas
  page: operate:areas
---

## What it is

Who does what: each login and the areas it has, the leaders and roles at the church, the office's duties, job descriptions, departments, the leaders map, and each role's playbook.

## Off-limits

- Only the pastor and Admins give or take back logins and areas.

## Common questions

(Grown from what people ask: the misses list adds them.)
