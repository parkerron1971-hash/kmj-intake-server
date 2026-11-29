---
title: Booking page polish - the rebuilt widget (the server copy)
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI for Kevin: Book a demo opens with Book a demo picked; free calls show no price; times say Eastern time'
status: in review
prs: [kmj-intake-server#BEPR, solutionist-studio#FEPR]
migrations: []
left_undone: []
decisions: ["static/embed.js is the solutionist-studio build (dist-embed/embed.js), copied byte for byte (same git blob 215c77f2)", "the staleness alarm (test_embed_bundle_current) now also requires the ?service= reader and the plain-words zone label"]
related: [2026-11-29-book-a-call-fixes.md]
---

The hosted booking pages load `static/embed.js`. The copy here dated from
2026-10-11 and predated #1745's pick-from-the-link code. Now it's rebuilt
from solutionist-studio with that code plus the polish: a link to one service
opens on its calendar, a free service shows no price or totals, and times say
"Eastern time". The source change, the browser checks and the What's New
line are in the solutionist-studio PR.

`test_embed_bundle_current` gains two markers. Rehearsed: with the old bundle
it goes red.
