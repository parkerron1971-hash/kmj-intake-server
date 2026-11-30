---
title: The lookups Chief is offered run when Chief calls them, and the leaders read fits one lookup
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his sixth test call: "Measure the leaders lookup''s 6,000-character limit and fit that read inside it." KAI also said to leave This Sunday reading for Chief always knows; measuring found it is the same fault, so it is fixed here and said plainly.'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "group_leaders is asked for 'Greeters' and answers that it is not a running group, listing the six that are. Chief then finds Welcome by itself. A lookup that matched a serving place to its team would save that step. Not built."
  - "On 'walk me through how This Sunday works' the model chose the This Sunday read in 2 of 6 live runs, and in neither of the 2 on this PR. It runs now when called; whether Chief reaches for it is a prompt question, for the judgment-line PR or after call 7."
  - "A church with many more roles than Kevin's could still pass the limit with every definition left out. Not seen; the read would then be cut by the lookup limit as before."
decisions:
  - "The fault is mine: #2140 and #2141 (2026-11-29) added four lookups to the list the model is shown and not to the list that lets a lookup run. A test now walks every offered lookup through the dispatch gate, so the two lists cannot drift again."
  - "The leaders read says which teams have a leader first, then the roles. Over the limit it keeps who holds what and shortens each definition to its first sentence, then leaves them out, and says so."
  - "No new verb and no prompt change: Chief already had these four in front of it."
related: [2026-11-29-chief-always-knows.md, 2026-11-30-chief-call-greeting-once.md]
---
Kevin's sixth test call (2026-11-30): "Walk me through how This Sunday works" was answered "the step-by-step
page isn't something I can read from here", and "Who leads the greeters?" with "the leaders lookup came back
cut off, and it didn't reach the group list". Two causes.

1. **Four lookups were offered and refused.** `this_sunday`, `sunday_roles`, `everyone_who_leads` and
   `group_leaders` are in `chief_tool_loop.read_tool_definitions` (what the model is shown) and were missing
   from the names `execute_tool_use` lets run. Each call came back "'<name>' is not a mid-turn lookup". They
   are in the list now.
2. **The leaders read was cut in half.** `church_people` with `section: leaders` was 7,013 characters at
   Kevin's church against a limit of 6,000 for one lookup, so the model got the first half and a note not to
   infer anything. The line that says which teams have a leader was at the end. That line is first now, and
   the read fits itself inside the limit.

## Proof

The lookups called directly through the turn's own dispatch for Kevin's church, read-only, no model:

| Lookup | main | this PR |
|---|---|---|
| `this_sunday` | refused | ran |
| `sunday_roles` | refused | ran |
| `everyone_who_leads` | refused | ran |
| `everyone_who_leads`, no leader | refused | ran |
| `group_leaders` for one team | refused | ran |
| `church_people`, leaders | 7,013 characters, cut in half, teams line missing | 5,326 characters, whole, teams line present |
| Ran | 1 of 6 | 6 of 6 |

The whole turn, live (the call's own prompt, model and lookups), "Who leads the greeters?":

| | main (2 runs) | this PR (2 runs) |
|---|---|---|
| The two "who leads" lookups ran | 0 of 2 | 2 of 2 |
| The answer said its read was cut off and it could not be certain | 2 of 2, as on the call itself | 0 of 2 |

Tests: `__tests__/test_chief_offered_lookups_run.py` (new, 89: every offered lookup reaches its handler; on
main 4 of them fail) and three more in `__tests__/test_church_roles.py`. The 123 test files around the
lookup loop, the roles read and the two hubs pass (3,831 tests).

Rollback: revert this PR. No migration, no switch.
