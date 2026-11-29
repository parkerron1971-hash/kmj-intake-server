---
title: On a call, "what can you do" is the three biggest things and an offer of the rest (CHIEF_FLOW)
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI: fix 4 of kai/reviews/chief-test-call-2.md. Kevin already asked for length by discretion, so make "what can you do" answers on a call the three biggest things plus an offer of the rest (about 60-80 words), inside the CHIEF_FLOW block.'
status: PR open, waiting on cross-review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["measure it on Kevin's next call: the reply's length and review time for a 'what can you do' question"]
decisions: ["one sentence in VOICE_DELIVERY_BLOCK_FLOW (the call's delivery block under CHIEF_FLOW, in the uncached tail): the three biggest things in about 60 to 80 words, then 'Want the rest?', never the whole list on a call", "the typed answer's cues (CUES_BLOCK) and today's call block are untouched"]
related: [2026-11-28-chief-flow-conversation-cues.md, 2026-11-29-chief-cut-not-withhold.md]
---
Kevin's second call (11-29): "What can you do with roles and leaders?" was drafted at about 190 and 230 words
(1,103 and 1,374 characters), 75-90 s if spoken, and the first review alone took 6.9 s and 6.3 s. Checks:
`__tests__/test_chief_conversation_cues.py` (a new case) plus the voice and flow suites (50 passed).
