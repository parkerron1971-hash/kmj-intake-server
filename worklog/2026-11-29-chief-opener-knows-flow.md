---
title: A call's first opener knows the flow (CHIEF_FLOW's owner read, warmed at mic open)
date: 2026-11-29
agent: Claude Code (Claude Opus 5.5)
asked: 'Through KAI, after Kevin''s second test call: fix 3 of kai/reviews/chief-test-call-2.md, "The opener knows the flow on the first turn (fill it at prewarm, and keep checking inside the 900 ms lead)."'
status: PR open; merge when green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: ["fixes 1, 2 and 6 are their own PRs"]
decisions: ["the mic-open prewarm reads who owns the church (chief_flow.warm, owner switch only, beside its other reads; a failure is a warm-up not worth doing)", "the first track's check keeps going up to CHIEF_FLOW_CHECK_MS (default 450, 150-900) instead of 150 ms, and the 900 ms wait for the short line starts when it answers", "past its limit it is today's opening, as before"]
related: [2026-11-28-chief-flow-short-opener.md]
---
Kevin's second call (11-29, b4470041): the opener's flow check gave up at 150 ms on a cold owner read (one
row, then the owner's login), so the first turn got today's 30-44-word opening, dropped at its clause break,
and "One second."; turn 2 found the answer kept and got the short line. Checks: new cases in
`__tests__/test_chief_two_track.py` and `__tests__/test_chief_prewarm.py`; opener, prewarm, router and flow
suites 282 passed.
