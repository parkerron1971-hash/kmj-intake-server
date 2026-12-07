---
title: The guidebook's nightly test church and the Monday misses list (M-15 guidebook PR 7)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s twelfth call: carry on with the M-15 order, the nightly test church (Kevin: "fine at about $0.50") and then the Spanish setup'
status: shipped
prs: [kmj-intake-server#2263, kmj-intake-server (the test church follow-up)]
migrations: []
left_undone:
  - "whos_who's [whos_who] not recorded lines and the guidebook's not-found lines are log lines, not rows, so the misses list doesn't read them yet; a small table (APPLY SQL for Kevin) would let it"
  - "Mission Control has no screen for last_clean (each chapter's last clean night); it's in the misses run's details until the Help Center or Switches page shows it"
  - "Common questions are still almost empty: the first Monday lists are what fill them, by hand"
  - "PR 8, the Spanish setup (switched off)"
decisions:
  - "The test reads the book only: Chief's chat model gets the chapter exactly as its guidebook lookup returns it to a full-access login at the test church, and answers; Haiku grades. A full Chief turn with tools at a real church could write, and would cost several times the $0.50"
  - "The questions are the Help Center map's 333 how-tos plus each chapter's common questions (335 today), sorted by chapter, a contiguous seventh a night, so a chapter is mostly one night and each question is asked once a week"
  - "Wrong is section 5's four: another page, offering what isn't under What Chief can do here, contradicting the chapter's answer, and couldn't confirm. Naming no page isn't wrong. A question whose words don't find its chapter is a miss for the Monday list, not a fail: Chief picks the chapter from the table of contents"
  - "The test church is the platform owner's church with test in its name (Grace Fellowship (test)), else its oldest (GUIDEBOOK_TEST_CHURCH names another), never a sample; nothing is written there. The follow-up PR added the name rule after the first read-only check in production picked an old placeholder church"
  - "A clean night doesn't move the chapter file's checked: date (the server can't commit); last_clean() reads it from the runs, and checked: stays a person's re-read"
  - "Spend: metered by llm_call like every call, stopped by the spend guard and at $1 a night, and each run's summary says what it spent (measured: a chapter is about 3,400 characters, so a night is about $0.30-0.50)"
  - "GUIDEBOOK_NIGHTLY is a kill switch (on unless off) like CHIEF_QUALITY: a platform job, not something a church sees"
---
# The guidebook's nightly test church and the Monday misses list (M-15 guidebook PR 7)

**Kevin asked** (the guidebook design, §5, approved 12-02): a test church that asks each chapter's questions
every night, about $0.50 a night, so each is asked once a week; a wrong answer goes to the chapter's owner;
and every miss (what Chief couldn't answer) becomes an improvement, as one weekly list.

**Built:**
- `guidebook_nightly.py`: `night_tick` (06:30 UTC) asks 48 questions, answer then grade, and writes a run
  (asked, failed, spent) and one Mission Control item per chapter that went wrong, for its owner desk.
  `misses_tick` (Mondays 13:00 UTC) lists the week's misses by chapter, most asked first: the test's wrong
  answers, questions whose words don't find their chapter, note_gap, and the answer check's walls.
- Scheduled in `kmj_intake_automation.py`; on the agent cards (`agents_live.py`) and the console's agent
  list, with "Run now" routes (`POST /platform/agents/guidebook-nightly/run`, `.../guidebook-misses/run`).
- Both ticks are run against the sample church in `test_sample_church_no_sends` (TICKS): no model call there.
- `__tests__/test_guidebook_nightly.py`.
