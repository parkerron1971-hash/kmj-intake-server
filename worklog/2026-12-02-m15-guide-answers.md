---
title: A church's answers to its guidebook's guided questions, and Chief's guide_answer (M-15 guidebook PR 3)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "build in order after #2227: the guidebook core, the CI check, the notes and answers table (APPLY SQL for Kevin), the Help Center, ... Small PRs, tests, merged after green with Kevin's confirm"
status: merged
prs: [kmj-intake-server#2232]
migrations: [supabase/APPLY-2026-12-02-church-guide-answers.sql]
left_undone: ["Kevin applies APPLY-2026-12-02-church-guide-answers.sql; until then the guidebook reads as today and a save answers 503", "the Help Center's questions and Change our answers (PR 4, frontend) call GET /church/guide/{chapter} and PUT /church/guide/{chapter}/answers", "the members app's questions for app-only leaders (PR 5) use the same save", "the pastor's church-wide questions on the first day are the guided new-church setup (M-15 step 4, later)", "an answer that contradicts the records is not yet flagged to the pastor; the prompt says the records win"]
decisions: ["one table, church_guide_answers, server-only (RLS on, no policies, browser roles revoked); one answer per question per team (or the church) per language; a person-type answer keeps only the contacts id", "who answers what, checked in church_guide_answers.targets on every save: the pastor and Admins any chapter, a Manager the chapters its areas show (church_guidebook.readable), a Member seat only team or group questions for groups it leads (group_members role leader), a Viewer nothing; a team question is for a Sunday serve team (serve_teams), a group question for any other group", "a fact the system keeps (groups' co-leader) is never written by this table: the save returns then: {verb, group_id, contact_id} and Chief calls add_group_co_leader on their yes, which asks the person first as the page does", "Chief's guide_answer is a class-A write (undo puts back the answer before), never unattended, chief_only, in getting-started's verbs and chief_impact.json's verbs for PUT /church/guide/{chapter}/answers", "At our church in the guidebook lookup lists the answers with whose they are, then the questions this login can still answer with their ids; the save line is in the guidebook's table of contents where the switch is open", "after teach me my role, Chief offers once to save the team's answers (chief_whos_who.QUESTIONS_OFFER)", "CHURCH_GUIDE_ANSWERS defaults to owner (Love City), needs CHIEF_GUIDEBOOK; on the switches list and the push list"]
related: [2026-12-02-m15-guidebook-core.md, 2026-12-02-m15-guidebook-ci.md, 2026-12-02-m15-teach-me-my-role.md]
---

# A church's answers to its guided questions (M-15 guidebook PR 3)

**What Kevin asked:** the build order's third step: the notes and answers table, with its APPLY SQL for him,
the guided questions' save, and Chief's offer of the questions when a role is given.

**What I built:**
- **`supabase/APPLY-2026-12-02-church-guide-answers.sql`**: one server-only table, a trigger that keeps a team's
  answer on this church's group, check-after queries and the rollback. Ledger row in `docs/MIGRATIONS.md`.
- **`church_guide_answers.py`**:
  - who may answer which question, for which team;
  - each kind held to one shape (a time, a choice, yes or no, a number, days, 300 characters of text, a person
    from the church's roll);
  - the save (one answer replaces the last, and a record fact names the record's own verb);
  - "At our church" for the guidebook lookup;
  - `GET /church/guide/{chapter}` and `PUT /church/guide/{chapter}/answers` (any seat from Member up; the walls
    decide the rest).
- **`chief_guide_answer.py`**: the `guide_answer` verb, wired like the group-lead writes (handlers, registry,
  undo, lanes, the person's-own-word list, Chief impact) and taught in the guidebook's table of contents.
- **The guidebook lookup** fills "At our church" from the answers; **teach me my role** ends with the offer.
- **`CHURCH_GUIDE_ANSWERS`** (owner) on the switches list and the push list, with Kevin's test.

**Status:** merged 12-02 (#2232); Kevin applied the SQL the same day, checked read-only. Tests: 27 new; 344 around them pass locally.
