---
title: Teach me my role, part 2 leads with your own serving before the church's open spots (M-15, call 12)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from call 12: "teach me my role" part 2 ("your week") left out the person''s own serving and asks. W3 makes its serving read include those. Make part 2 lead with "you''re asked for… / you''re on…" before the church''s open spots. A small PR after W3''s read lands, merged after green (Kevin confirms).'
status: PR open, merge on green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Not heard on a live call yet. Kevin's next call is its measure: part 2 should open with his unanswered Usher ask and the Sunday he's on, then the open spots"
decisions:
  - "The own-serving line is offered to anyone whose login may read serving_spot and where its switch is on, whatever their roles' verbs. A senior pastor's roles carry no serving read, and on call 12 that was Kevin. Off, or not this login's: no line, and the part reads as before"
  - "It goes first in the part, before the role's set days. The plate read that follows says 'after their own' when the line is there, so the church's open spots come second"
  - "Chief has no verb to answer an ask for the person, so the line says they say yes or no in the member app (the serving chapter's own words) rather than offering to answer it"
  - "The church skill's step 4 says the same order, without naming the verb, so the skill's actions stay whos_who"
related: [2026-12-04-serving-read-says-your-own-spots.md, 2026-12-02-m15-lesson-on-a-call.md, 2026-12-02-m15-teach-me-my-role.md]
---
On Kevin's twelfth test call (2026-12-04), "teach me my role", part 2 ("your week"), listed the church's open spots and
never said he had been asked to usher that Sunday and hadn't answered, or that he was on Usher the Sunday after. W3's
serving read (`serving_spot {"me": true}`, #2267) now says a person's own asks and spots.

## What changed

- `church_playbooks.lesson`, part 2: a new first line (`OWN_SERVING`) tells Chief to read `serving_spot {"me": true}`
  first and open the part with what they're asked for and haven't answered, then what they're on, and only then what
  the church still needs filled. The plate line after it starts "After their own".
- `church_skills/teach-me-my-role.md`, step 4: the same order.

## Proof

- `__tests__/test_church_playbooks.py`: the owner (no serving read in their roles) and a ministry leader both get the
  line first, typed and on a call. The Welcome Team's leader still gets the open spots, after their own. With the
  serving read switched off, or not this login's, there's no line. No count in any part (the call test still holds).
