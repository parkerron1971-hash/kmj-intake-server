---
title: On a call, "the lookup I ran shows" stays, and a cut takes with it what leaned on it
date: 2026-12-06
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s thirteenth test call: fix A, the call check cut the sentence that said the plan was next Sunday''s. Make sure the cut never leaves later sentences that depended on the one removed, and test the general case. Small PRs, proof each, don''t merge.'
status: PR open, not merged (KAI merges)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The Sunday read's day on a Sunday afternoon (fix C), text times (B), Stop (D) and answer length (E) are their own PRs."
decisions:
  - "\"I ran\" after a lookup word (the lookup I ran, the check we did, the report I pulled) or before one (I ran a quick check) is reading. \"The report I made\" and \"I ran the payroll\" are still work."
  - "After a cut, a later sentence is said only when it stands alone (stands_alone). It must not lean on the sentence before it (It's, That, They, So, Also...), and nothing cut may have named the day the answer was about (next Sunday, December 13, today, the 20th). Cautious on purpose: a true sentence dropped is a shorter answer; a true sentence kept without its day is a false one."
  - "After the PR's review: the day pattern takes real month names and abbreviations only (\"decided 3\", \"maybe 5\" and \"marked 3\" no longer read as a day)."
related: [2026-12-03-chief-call-reads-stand.md]
---
On Kevin's thirteenth test call (Sunday 2026-12-06, 5:17 PM), he asked "Tell me everything that's going on this
Sunday." Chief's draft said today's giving, then "The lookup I ran shows next Sunday, December 13 at 11:00 AM, not
today.", then next Sunday's empty plan, its one yes and its stream. The call check cut that one sentence ("I ran"
read as work done with no receipt) and kept the sentences after it that the lookup supported. He heard next
Sunday's empty plan as today's.

## What changed

- `chief_call_check._lookups_named` / `_LOOKUP_I_RAN`: "the lookup I ran" is read as "the lookup", both in
  `families` (what a sentence claims) and in `read_supports`. "ran" before a lookup word joins its talk forms.
- `chief_call_check.stands_alone` and `finish`: after a cut, a later sentence is kept only when it stands
  alone. Each sentence not kept joins what was cut, so the next one is judged against it too.

## Proof

- The call's own draft through the check, offline (no model, no cost). Main cuts it at "The lookup I ran…" and
  keeps "Only one Welcome volunteer has said yes." and the stream line, heard as today's. On this branch it goes
  out whole, day included (0 cuts).
- Tests (`__tests__/test_chief_call_check.py`, made-up church and figures):
  - a lookup said as such is reading;
  - the payroll and a report Chief made are still work;
  - the call-shaped draft goes out whole;
  - the general case: a rightly cut sentence that named the day takes everything after it, and one that named no
    day takes only what leans back on it;
  - `stands_alone` cases.

  10 of them fail on main. 399 pass on this branch, plus 162 in the other test files that use the call check.

Chief impact: not needed because no verb or prompt changed; the call check keeps a true sentence and drops what depended on a cut one.
Guidebook: not needed because no page, verb or how-to changed.
