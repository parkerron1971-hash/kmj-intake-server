---
title: Chief reads the cues of a conversation and answers as long as the question needs (CHIEF_FLOW)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin said GO on M-9, step 2: F "NOT a fixed cap ... DISCRETION: answer first, as short as the question allows ... want the rest?", and NEW "conversation cues" (just asking, do it, never mind, follow-up, you already said that, thinking out loud, frustration), with eval and replay cases'
status: shipped (on for Kevin's own businesses)
prs: [kmj-intake-server#2138]
migrations: []
left_undone:
  - "After Kevin's test call at Love City: CHIEF_FLOW=on in Railway (both services) for every business, or CHIEF_FLOW=off to roll back"
  - "Live replay (C+E+F merged locally, 2 runs, 46.4 cents): checks today 20/26, CHIEF_FLOW 24/26 (the 2 misses were the check's own, fixed); short openers spoken 12/12 vs today's dropped 7/12. Open explanations ran slightly longer with flow: watch on Kevin's call"
decisions:
  - "KAI, 2026-11-29: CHIEF_FLOW's code default is owner, so this merge alone turns step 2 on for the platform owner's own businesses (Love City checked: its owner is the platform owner). Checked first, read-only: CHIEF_FLOW was set on neither Railway service. Tests run with it off (conftest) unless they set it"
  - "The cues block (8 lines, about 400 tokens) rides the per-business stable segment, after 'Keep responses concise unless asked for depth.': the same bytes every turn of a business, so its cache holds; never above the global split; the turn tail is step 3's (the what-changed feed)"
  - "Off, the prompt is byte-identical; with CHIEF_FLOW on, a call's delivery block trades 'under ~110 words' for discretion and nothing else"
  - "scripts/chief_flow_eval.py: an offline half (today's three turns and the cues, no model; in CI through test_chief_flow_eval.py) and --live, today's prompts against CHIEF_FLOW's on a fictional church, capped by --max-cents"
related: [2026-11-28-chief-flow-short-opener.md, 2026-11-28-chief-flow-question-line.md]
---
Kevin's call (2026-11-28): "I'm just trying to get an understanding of your
limits ... that's me just asking" came right after a reply that ended "Who
did you have in mind, and for what role?", and a 142-word spoken answer ran
about fifty seconds. With CHIEF_FLOW on, Chief is told to answer first and only
as long as the question needs, and to read eight cues. Tests:
`test_chief_conversation_cues.py`, `test_chief_flow_eval.py`.
