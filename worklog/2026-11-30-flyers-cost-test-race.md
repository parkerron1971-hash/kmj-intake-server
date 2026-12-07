---
title: "The flyers cost test holds what each call cost, not the order the rows were written"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Nobody asked for this one. It turned main red twice on 2026-11-30 and failed five runs in a row on #2195 (mission M-14), so it had to be understood before that PR could go green.'
status: "PR open, not merged"
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Only the test changed. The planning call is still metered on a background thread, on purpose (llm_call keeps the write alive past a timed-out reviewer). Nothing about what a church is charged changed."
  - "I did not look for other tests that read a background meter's rows by position."
decisions:
  - "The cause: creative_director.structured meters its planning call through llm_call._meter(background=True), which writes on a thread. The test read the three cost rows by position and expected planning first. On a busy CI runner the first render's row was written before the planning row, giving [30, 0, 0] against [0, 30, 0]."
  - "The test now sorts the rows by what they are: the two render rows cost a design's credits and then nothing (the free repair), and the one planning row costs nothing. The order between a background row and the others is not held, because the code never promised it."
  - "Proved by forcing the order that failed: with the background write slowed, the rows land render, render, planning, and the fixed test passes. The old assertion fails on that order."
  - "Chief impact: not needed because only a test changed."
related: []
---
`__tests__/test_designed_flyers.py::test_a_repair_render_and_the_planning_calls_cost_no_credits`.

Checked: `__tests__/test_designed_flyers.py` (29 pass); the one test six times in a row; and once with the
background write slowed so the planning row lands last.
