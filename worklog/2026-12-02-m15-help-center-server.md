---
title: The Help Center reads the guidebook, the server half (M-15 guidebook PR 4)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "carry on with the build order (the Help Center next)"
status: merged
prs: [kmj-intake-server#2233]
migrations: []
left_undone: ["the Help Center screens in solutionist-studio (the front page, chapter pages with their stable ids, the guided-questions card, What's New `chapter:` and the frontend's check on chapter ids): the frontend half of PR 4, outside this desk's folder until KAI says otherwise", "Start here's progress (2 of 5) isn't kept on the server yet; the screen can keep it per person, and the office team page showing it to whoever is over them needs a place to keep it", "reading time is a word count over every how-to in the chapter, not only this login's"]
decisions: ["one switch: the Help Center rides CHIEF_GUIDEBOOK (one book for people and Chief); off, the front page says {on: false} and the app keeps today's Help Center", "plain words for every chapter verb live in guidebook/plain.json and CI holds every chapter verb to a line there (short, no verb names)", "walls are the guidebook's own (church_guidebook.readable / how_items), so the screen and Chief's lookup can't disagree; a chapter that isn't this login's is left off the front page and answers 403", "Start here: your-week first, then the chapters this login has questions in, then the chapters whose `for` names its seat (pastor, office, team leader, member), at most four reads; then the questions; then Teach me my role", "the front page's question counts come from one read of the answers, the groups and what the login leads (targets() takes them when already read)"]
related: [2026-12-02-m15-guide-answers.md, 2026-12-02-m15-guidebook-core.md, 2026-12-02-m15-guidebook-ci.md]
---

# The Help Center reads the guidebook, the server half (M-15 guidebook PR 4)

**What Kevin asked:** the Help Center becomes the guidebook, as mocked (kai/reviews/M-15-chief-guidebook.md,
section 2), with "Start here" and the guided-questions card. This is the server half; the screens are next.

**What I built:**
- **`church_help_center.py`**:
  - `GET /church/guidebook`: the front page. It returns the chapters this login has, grouped the way a church
    thinks, and "Start here" for this login. Start here holds up to four chapters with their reading time, then
    their open guided questions, then "Teach me my role" with Chief.
  - `GET /church/guidebook/{chapter}`: one chapter in its fixed parts. Those are what, who, at our church
    (answers with whose they are, plus the questions this login may answer), how-tos with their stable ids and
    paths, common questions, what Chief can do in plain words, not yet (with the page when it's this login's),
    never, off-limits, and related.
  - Both are walled like the screens, and a viewer can read.
- **`guidebook/plain.json`:** each of the 322 chapter verbs in plain words, for people. The CI check
  (`test_guidebook`) now requires a line for every chapter verb.
- **`church_guide_answers.targets`** takes the groups and the led set when they've already been read, so the
  front page counts every chapter's questions in one pass.
- **The Help chapter** says the Help Center is the guidebook.
- **Docs:** the guide-answers SQL is marked applied in `docs/MIGRATIONS.md` (checked read-only 12-02). The
  push list now has the Help Center note and test step 4.
- **Tests:** `__tests__/test_church_help_center.py` (8 tests) and one new guidebook check.

**Status:** merged 12-02 (#2233). **Chief impact:** not needed, because these are read routes for the Help Center screen
and Chief already reads the same chapters through `guidebook`.
