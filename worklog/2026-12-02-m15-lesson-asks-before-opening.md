---
title: Teach me my role, a page is asked about and opened only on a yes (M-15, call 11)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from call 11 (kai/reviews/chief-progress.md): "a lesson part must ASK before opening a page (Want me to open Leaders & roles?) and never open it on its own"'
status: in review
prs: [kmj-intake-server#2248]
migrations: []
left_undone:
  - "Not heard live yet: Kevin's next call is its measure"
decisions:
  - "No verb's name in the part's text: 'Offer to open the first one for them (navigate)' read as a go. The part asks and stops; the open is on their yes"
---
# Teach me my role: a page is asked about, opened only on a yes (M-15, call 11)

**Kevin asked (through KAI, from call 11):** the M-15 people pieces passed (who leads, "you", the five short
parts). One small fix: a lesson part must ASK before opening a page ("Want me to open Leaders & roles?") and never
open it on its own.

**Why it opened:** part 3's result said "Offer to open the first one for them (navigate)." A verb's name beside
the page reads to Chief as a go, and on the call it opened Leaders & roles by itself.

**Built:**
- `church_playbooks.ASK_OPEN`: "Ask if they'd like you to open … as a question ("Want me to open it?"), and stop
  there. Open it only when they say yes, never on your own." Part 3 uses it; so does part 4 when Chief can do
  nothing in the role (it used to say "offer to open the page"). No verb's name is in either.
- `church_skills/teach-me-my-role.md`: step 5 asks with Kevin's example and stops; a NEVER line: never open a page
  in the same turn you offer it.
- Test `test_a_page_is_asked_about_and_opened_only_on_a_yes` (typed and said, part 4's bare case, the skill); the
  five-parts test now holds part 3 to the ask instead of to "navigate". Both fail on the old code.
- Rides along: `docs/MIGRATIONS.md` and the role-courses worklog say the role-courses SQL is applied (Kevin,
  2026-12-02, checked read-only).

**Left:** nothing for this fix. Next: the push of the who's-who and "teach me my role" to every church (KAI,
Kevin's word), then PR 7 (nightly test church) and PR 8 (Spanish setup).
