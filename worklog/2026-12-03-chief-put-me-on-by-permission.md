---
title: Put me on a serving spot, by what the person may do
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his tenth test call: when the asker is allowed (pastor, admin, a scheduler, the team''s leader), Chief adds them on the FIRST yes: one read-back, one yes, done, with no invitation text to themselves. A volunteer without scheduling rights gets an ask sent to that team''s leader or scheduler ("I''ve asked [leader] to add you"), never a direct add. When adding someone else, default to asking that person, unless the church''s serving settings say schedulers add directly. Prove each case with tests and a replay of call 10''s usher turn.'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "No church has a \"schedulers add directly\" serving setting: none exists to read, so someone else is always asked. Adding the setting (a column or settings key and its switch on Who serves when) is a feature for Kevin's word."
  - "No background-check rule on a team exists to hold a self-add back (Checkr is parked). A conflict (away, already on another place then) is the page's own check and is said."
  - "The replay used Sunday the 13th: Dec 6's Usher spot is held by his own call-10 ask, so the open-spots read no longer lists Usher (the model then said there was no Usher spot, 3 of 3, on main as on this branch: a separate wording gap, not fixed here)."
  - "A volunteer's note to a team leader goes by the member app's push, as the leaders' other serving notes do; a leader with no push on is not reached, and then the people who schedule the team are told in the office app and by email. Asking twice sends twice."
  - "Rides CHIEF_SERVING_SPOTS (owner): Love City only until Kevin pushes it for everyone."
decisions:
  - "One tag. ask_to_serve with \"person\":\"me\" does the whole thing: for someone who schedules that team it adds them to the place's team when they aren't on it (trained, unless the tag says learning) and puts them on with their own yes; for anyone else it asks the team's leader. The model never has to know which; the read-back does (chief_hold_words via chief_serving_spots.for_me)."
  - "Their own yes is the page's own ask route with \"yes\": true, which the route allows only for the caller's own record (sunday_planning.own_person, the church's rule for which person a login is): it writes status yes, so no ask goes out. An ask of theirs already there becomes their yes."
  - "Chief's pre-check for scheduling one team now uses the routes' own gate (schedule=True), so a team's own leader schedules their team through Chief as on the page. It was stricter than the route."
  - "Who may: the page's own gates (_scheduler, _place_gate). A refusal from them for the person's own record becomes the leader ask; for anyone else it stays a refusal."
related: [2026-12-03-chief-receipts-say-you.md, 2026-12-03-chief-service-time-and-arrival.md, 2026-11-30-chief-add-to-serving-team.md]
---
Kevin's tenth test call (2026-12-03): "Put me on the ushers' team for this Sunday" took three yeses (add him,
then the Sunday ask offered, then its read-back) and ended as an ask texted to himself the next morning.

## What changed

- `chief_serving_spots._ask`: the person speaking (`_me_said`: "me", their record's name, or the church's
  name for their login) is put on (`_put_me_on`) when the page lets them schedule that team, else their team's
  leaders are asked (`_ask_their_leader`, `sunday_leading.tell` "wants"), else whoever schedules the team
  (`_tell_who_schedules`, `church_schedule_tell.to_login`). Anyone else is asked, as before.
- `sunday_planning.ask` / `do_ask`: `"yes": true`, only for the caller's own record.
- `chief_hold_words`: the read-back says which ("put you on Usher, Sunday, December 13", "Should I put you
  on?"; "ask Jo Park, who leads Welcome, to put you on Doors", "Should I ask them?").
- The turn's serving block: one tag for the person themselves, never add first; don't guess which aloud.
- `guidebook/church/serving.md`, `action_registry` wording.

## Proof

Who may, each case (`__tests__/test_chief_serving_spots.py`, the page's own gates on a made-up church):

| login | for themselves | for someone else |
|---|---|---|
| pastor (owner) | put on, their yes, no ask sent | asked |
| Admin | put on (added to the team first) | asked |
| scheduler (serve_schedule) | put on; on a ChurchSavvy team they don't schedule, its leader asked | asked |
| the team's own leader (hub) | put on | asked |
| volunteer (member seat) | Jo Park (Welcome's leader) asked; never put on | refused, nothing sent |

Plus: no leader on the team asks whoever schedules it; away that Sunday is said and nothing changes; an ask of
their own becomes their yes; the page refuses `yes` for anyone but the caller.

Call 10's usher turn on the real prompt, model and read-only lookups (`scripts/chief_call_live_turn.py`,
Love City, "Put me on the ushers' team for Sunday the 13th", 3 runs each; about 75 cents on the production key):

| | tags | the read-back heard (built from the live records) |
|---|---|---|
| main (14cf314d) | add_to_serving_team + ask_to_serve, 3 of 3 | "I'm ready to add you to Usher, and then ask you to serve on Usher, Sunday, December 13 at 10:30am. Nothing has run yet. Should I do both?", then an ask texted to himself |
| this PR | ask_to_serve alone, 3 of 3 | "I'm ready to put you on Usher, Sunday, December 13 at 10:30am. Nothing has run yet. Should I put you on?", then he is on it, with nothing sent |

(10:30 until Love City's planned Sundays are moved to 11:00, the data in #2245.)

Tests: every test file that uses the touched modules (1005 pass locally).

Chief impact: verbs updated: ask_to_serve puts the person asking on with their own yes when they schedule
that team, else asks the team's leader; its read-back says which.
Guidebook: serving (putting yourself on, by who may; arrive-by times said with the service).

Rollback: revert this PR, or CHIEF_SERVING_SPOTS=off. No migration.
