---
title: The guidebook core, 26 church chapters and Chief's one lookup (M-15 guidebook PR 1)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "Kevin approved the Help Center design as mocked, and keep four guided questions per chapter ... build in order after #2227: the guidebook core, the CI check, the notes and answers table, the Help Center, the app-only playbooks and questions, the role courses, the nightly test, and the Spanish setup (off)"
status: in review
prs: [kmj-intake-server#2230]
migrations: []
left_undone: ["the CI check and the Guidebook: PR line (PR 2)", "At our church: the guided answers' table church_guide_answers and its save (PR 3, an APPLY SQL for Kevin)", "plain words for each verb in What Chief can do, for people (the Help Center PR 4); Chief reads verb names today", "Common questions are empty: the nightly test's misses list fills them (PR 7)", "the Help Center reading these chapters (PR 4, frontend)", "the mock's example id offer-an-open-spot is offer-a-spot-to-the-whole-team in the map; the lookup finds it either way"]
decisions: ["chapters are files (guidebook/church/<id>.md, YAML frontmatter + three written parts), one source per fact: how-tos are the Help Center map's own answers, what Chief can do is the code and the switches, not yet is chief_impact.json, never is not_for_chief in its own words", "every 'Chief never ...' line I couldn't back with code was cut; not_yet lists only things with no handler at all (kids check-in, the Live room, payroll, reading email, posting news, merging people, logins, the domain, social accounts, papers to sign)", "the walls are the screens' (church_findway.shown_to): a chapter whose pages a login has none of isn't read to it; a how-to on a page it hasn't is left out", "the table of contents sits with the church's menu in the per-church cached part (about 950 characters); the lookup is a chief_only read wired exactly like whos_who", "CHIEF_GUIDEBOOK defaults to owner (Love City), on the switches list and the push list's new guidebook section"]
related: [2026-12-02-m15-role-playbooks.md, 2026-12-02-m15-teach-me-my-role.md]
---

# The guidebook core (M-15 guidebook PR 1)

**What Kevin asked:** he approved the Help Center as mocked (kai/reviews/M-15-chief-guidebook.md), with four
guided questions per chapter, then the build order: this core first.

**What I built:**
- **The chapters.** `guidebook/church/` holds 26 chapter files, one per chapter id, in the final cut. Every
  Help Center page is in exactly one chapter. Each chapter has a spoken version under 60 words, four guided
  questions (kind, who answers, where it saves), related chapters, and the screens' off-limits walls.
- **`church_guidebook.py`.**
  - It reads the chapters and finds one by id, title or everyday words ("payroll" finds money-out).
  - It builds the table of contents for Chief's per-church instructions.
  - It assembles a chapter, or one section, or one how-to, filtered to the login's walls. "Who uses it" comes
    from the pages' `sees`, the how-tos are the map's own answers, and "What Chief can do" lists only verbs
    that are switched on at the church and allowed for the login's lane.
- **`chief_guidebook.py`:** the `guidebook {chapter, section?}` lookup. It's for a signed-in login only and
  fails closed. It is wired at every place `whos_who` is (handlers, tool loop, lane list, lean brief,
  registry).
- **The switch:** `CHIEF_GUIDEBOOK` (owner), on the switches list and the push list.
- **Tests:** `__tests__/test_church_guidebook.py`, 17 tests.

**Status:** in review. **Chief impact:** a new read verb, `guidebook`, and the table of contents in Chief's
instructions at Love City.
