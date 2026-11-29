---
title: On a call, one short line that fits the question instead of "One second." (CHIEF_FLOW)
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin said GO on M-9 ("Chief: natural conversation, always up to date"), step 2 C: "One short in-context line instead of One second., the lead waits about 900 ms for it, and the fallback rotates"'
status: waiting on Kevin
prs: [kmj-intake-server#2136]
migrations: []
left_undone:
  - "Off until Kevin test-calls it: set CHIEF_FLOW=owner on kmj-intake-server (his own businesses), call Chief at Love City, then on"
  - "The route ledger still judges a call's first word against the 500 ms budget; a turn that waits for the short line (700-900 ms) reads as an SLO miss there (the call's own first-audio SLO already misses at 1.2-1.7 s today)"
  - "Step 2 E (spoken failure line) and F + cues (answer length, conversation cues) are their own PRs, behind the same switch"
decisions:
  - "One switch for all of step 2: CHIEF_FLOW = off | owner | on (chief_flow.py; owner = the platform owner's businesses via member_asks.platform_church), read off the event loop with a 150 ms cap, calls only"
  - "The short line: one sentence, 5 to 12 words, one clause, through the same OpenerGate (16 words, whole sentences): no names, figures, 'already' or second clause"
  - "The lead waits ROUTER_VOICE_LEAD_MS (900) for it; a cut or empty line sends the lead at once instead of waiting out the deadline"
  - "The fallback lead turns over among the call's preloaded openers (callOpeners.ts), skipping any that began Chief's last three replies, read from the request (never process memory)"
  - "A quiet turn ('never mind', 'hold on', 'you already said that', short messages only) gets no opening and no lead: the live replay said 'Got it, let me drop that and check where we are.' in front of a nine-word answer"
related: [2026-10-23-chief-opener-whole-sentences.md, 2026-11-28-chief-ability-in-its-sentence.md]
---
Kevin's call (2026-11-28, 23:06-23:09 UTC): every turn logged
`opener_source=local`, `opener_cut=clause_break`. The 460 ms first-word
deadline always fires before Haiku finishes a whole sentence, and a call
releases only whole sentences, so "One second." went out first. The
30-44-word, two-sentence opening then hit ", and ..." and was dropped whole.
With CHIEF_FLOW on, a call asks for one short line, waits up to 900 ms for
it, and the line replaces the lead. Tests: `test_chief_two_track.py` (the
endpoint) and `test_model_router.py` (the turned-over lead).
