---
title: Chief reads the cues of a conversation and answers as long as the question needs (CHIEF_FLOW)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin said GO on M-9, step 2: F "NOT a fixed cap ... DISCRETION: answer first, as short as the question allows ... want the rest?", and NEW "conversation cues" (just asking, do it, never mind, follow-up, you already said that, thinking out loud, frustration), with eval and replay cases'
status: waiting on Kevin
prs: [kmj-intake-server#PR_F]
migrations: []
left_undone:
  - "Off until Kevin test-calls it (CHIEF_FLOW=owner, then on)"
  - "Live replay numbers are in the PR description (scripts/chief_flow_eval.py --live, fictional church)"
decisions:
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
