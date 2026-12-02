---
title: The guidebook CI check and the Guidebook PR line (M-15 guidebook PR 2)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "build in order after #2227: the guidebook core, the CI check, the notes and answers table, the Help Center, ... Small PRs, tests, merged after green with Kevin's confirm"
status: in review
prs: [kmj-intake-server#2231]
migrations: []
left_undone: ["the frontend half of rule 5: whatsNew.ts entries carry chapter: and the frontend's check holds the ids (with the Help Center, PR 4)", "the guided answers' table church_guide_answers and its save (PR 3, an APPLY SQL for Kevin)", "the nightly test reads the sync's stale chapters into the owner desks' list (PR 7)"]
decisions: ["coverage counts the church's abilities (chief_areas.VERBS, 277) and every route in chief_impact.json; 37 church-hosted abilities and 13 route prefixes went into the chapter whose page hosts them (Meetings page bookings in Web, the Store and Giving health in Giving, Bills and inventory in Building, the accountant pack and budgets in Books, Goals in Office team, the strategy track in Planning, Square and About your business in Account)", "the rest went to guidebook/outside.json with a reason each (17 abilities: internal display blocks and a practitioner's billable time, balances, sessions and contracts; 14 route prefixes: wallets, sign-up, sourcing, superbills), and it only shrinks (31 lines)", "What's New entries live in the frontend, so rules 5 and 6 run on the entries the sync reads: whats_new_ledger.guidebook_notes reports an unknown chapter and a chapter older than its newest entry, and never holds an entry back", "rule 7 (Spanish) is in place with no Spanish chapters yet: each must name its English chapter and the date it was made from, and a newer English chapter lists it to refresh"]
related: [2026-12-02-m15-guidebook-core.md]
---

# The guidebook CI check (M-15 guidebook PR 2)

**What Kevin asked:** the build order after the core: the CI check, with the `Guidebook:` line beside Chief
impact on every PR and a What's New `chapter:`.

**What I built:**
- **`__tests__/test_guidebook.py`**, the seven rules from the design (two already lived in
  `test_church_guidebook.py`):
  - every church ability is in a chapter or in `guidebook/outside.json` with a reason;
  - every route in `chief_impact.json` maps to a chapter's area, or to an outside prefix with a reason;
  - no chapter keeps a route prefix that matches nothing any more;
  - the outside list is honest (real abilities, not also in a chapter, reasons a reviewer can read) and only
    shrinks;
  - a What's New entry's `chapter:` names a chapter, and a chapter older than its newest entry needs a re-read;
  - a Spanish chapter names its English one, and a newer English version lists it to refresh;
  - the rule is written in CLAUDE.md and the PR template.
- **`church_guidebook.py`:** `outside`, `chapter_for_route`, `stale_chapters`, `unknown_chapters`,
  `translations`, `to_refresh`.
- **`whats_new_ledger.py`:** the sync's result carries `guidebook: {unknown, stale}` when there's anything to
  say. It never holds an entry back.
- **Chapters:** 37 abilities and 13 route prefixes placed in the chapters whose pages host them.
- **CLAUDE.md** "Guidebook (every PR)" and the PR template's `**Guidebook:**` line.

**Status:** in review. Tests run locally: test_guidebook, test_church_guidebook, the ledger and Chief-impact
tests (97 passed).
