---
title: Chief can put someone on a serving team before asking them to serve
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, after his seventh test call: "Put me on greeters: find or add the step that adds a person to the team before asking them to serve, with the same server checks as the page."'
status: PR open, merge on green
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The What's New entry lives in the frontend repo's list and is not written yet."
  - "Not tried against Kevin's church's real records: nothing was added to any team there. The proof is the page's own route on the test church and what the model writes on the real prompt."
  - "Chief has no verb to take someone off a team; that stays on Who serves when."
  - "A Manager who schedules a team by a duty can add someone by name only if the page's own people finder lets that login search (sunday_planning.find_people). The verb follows the page; whether the finder's rule is the one Kevin wants for duty Managers was not looked into."
  - "In the measuring runs the model sometimes reached for a web search that is not there and then apologised for it. Seen before and after this change; not looked into here."
decisions:
  - "The step existed on the page and Chief had no verb for it: who is on a place (PUT /planning/positions/{id}/people), which also puts each person on the place's team. It was in chief_impact.json's gaps and is now under verbs."
  - "add_to_serving_team calls that route as the signed-in login, so its checks are the page's: the switch, who may schedule that team, each person one of this church's. The route saves the whole list, so the verb sends the people already there unchanged plus the one added. Nobody is taken off."
  - "A person is found by the page's own finder and never guessed between two; \"me\" is the signed-in person's own record. Adding asks nobody to serve."
  - "Class C like the other serving writes: it puts a person on a team's list, they hear that team's news from then on, and Chief cannot undo it. On a call it is read back and waits for a spoken yes."
  - "Two held actions that say what they will do are read back as one sentence in the order they run."
related: [2026-11-30-chief-call-hold-says-and-runs.md, 2026-11-30-chief-text-me.md]
---
Kevin's seventh test call (2026-11-30): "Put me on the greeter team for this Sunday." Chief asked him to
serve, which needs him on the Welcome team first, and all it could say was "isn't on Welcome. Add them to
the team on Who serves when first". Chief had no way to do that step.

## What changed

- `chief_serving_spots.py`: `add_to_serving_team {place, person, level?}`. The place is named as for an ask
  ("Greeters", "Welcome: Greeters", or a team that has one place). `ask_to_serve` and
  `take_back_serving_ask` take `"person":"me"` too. The refusal for someone not on the team now offers to
  add them.
- `action_registry.py`, `chief_areas.py`, `chief_missions.py`, `chief_impact.json`,
  `church_skills/fill-a-serving-spot.md`: the verb is registered beside the other serving writes (Chief's
  alone, never a later step of a plan), filed under the route it calls, and the skill has the step.
- `chief_hold_words.py`: plain words for holding the two serving verbs ("add you to Greeters", "ask you to
  serve on Greeters, Sunday, December 6 at 10:30am").
- `chief_of_staff._deterministic_fallback_reply`: plain holds that share one ask are one sentence.
- `scripts/chief_call_live_turn.py`: a candidate file may edit the per-login lines.

## Proof

**What Chief writes** for "Put me on the greeters team for this Sunday", on the call's own prompt and model
for Kevin's church, three runs each (nothing was run; the script refuses writes):

| | Wrote the ask only (it fails: he is not on the team) | Added him to the team, then asked |
|---|---|---|
| Before | 3 of 3 | 0 of 3 |
| After | 0 of 3 | 3 of 3 |

**What runs**, on the test church through the page's own routes (`__tests__/test_chief_serving_spots.py`):

| | Before | After |
|---|---|---|
| Ask someone who is not on the team | refused: "isn't on Production. Add them to the team on Who serves when first" | refused, and offers to add them |
| Add them, then ask | no step for it | on the place and the team; the two people already there kept; then the ask goes through |

**What he hears on a call when both are held**: "Before I add you to Greeters, and then ask you to serve on
Greeters, Sunday, December 6 at 10:30am, I need your spoken go-ahead — nothing has run yet. Say "go ahead" or
"send it" and I will do it."

Tests: 14 more in `__tests__/test_chief_serving_spots.py` (43 in all). The 136 test files around the verb,
the registry, the skills and the hold wording pass (4,092 tests).

Rollback: revert this PR. `CHIEF_SERVING_SPOTS=off` turns every serving verb off. No migration.
