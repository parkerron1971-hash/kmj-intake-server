---
title: Chief's serving read says your own spots, asked or said yes, so a lesson's "your week" can say them
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s twelfth test call: your serving read used by the lesson must include the person''s own serving and asks (asked to usher this Sunday, unanswered; on Usher the Sunday after), so W4''s lesson part 2 can say it. A small proven PR merged after green (Kevin confirms).'
status: PR open, merge on green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The lesson's part 2 (church_playbooks.lesson, W4's) still tells Chief to read serving_spot with no arguments. W4 changes it to {\"me\": true}. Until then the day read's new \"Yours that day\" line covers this Sunday."
decisions:
  - "The cause on the call: part 2 read the day's open spots. His own Usher ask sat on a place with no open spot left, so the read never showed it, and Chief listed seven open spots as his week."
  - "Two changes in the one read verb, and no new verb. serving_spot {me: true, weeks?} returns the speaker's own serving from today: each service they're asked for (answered or not, and when it went to them) or said yes to, with the team's arrive-by time, and the places they're on. With no place, the day read also ends with the speaker's own spots that day, on any team."
  - "Reading your own serving needs no scheduling duty (it is yours), only the page's own switch for the login, as every read here."
related: [2026-12-03-put-me-on-one-yes.md, 2026-12-02-m15-teach-me-my-role.md]
---
On Kevin's twelfth test call (2026-12-04), "teach me my role", part 2 ("your week"), said "on Sundays you serve on
the ones you've said yes to" and then listed the church's seven open spots. It never said that he had been asked to
usher that Sunday and hadn't answered (the ask went to his phone the day before), or that he was on Usher the
Sunday after.

## What changed

- `chief_serving_spots._my_serving`: `serving_spot` with `me: true` (and `weeks`, 1 to 8, 4 unless said).
- `chief_serving_spots._yours_that_day`: the day read's "Yours that day" line.
- The tool's schema and description, and the turn's SERVING SPOTS block, say how to read your own serving.
- Guidebook, serving chapter: "when am I serving?".

## Proof

- Tests (a made-up church, `__tests__/test_chief_serving_spots.py`, 74 pass):
  - an unanswered ask, with the day it went out, and a yes, in date order;
  - someone else's spot is never in yours;
  - nothing asked;
  - a login with no person of its own;
  - a Manager who schedules nothing still reads their own;
  - the day read shows your spot on a place with no open spot left.
- Every other test file that touches the serving read passes (551).
- Read-only on the owner's own church, main against this branch:
  - The day read on main lists the seven open spots and nothing of his. This branch adds "Yours that day: Usher
    (Welcome), spot 1: you, asked, waiting for an answer".
  - `me: true` lists his unanswered ask for that Sunday (and the day it went to him), his yes for the next Sunday,
    and the two places he's on.

Chief impact: serving_spot gains `me` and `weeks` (the speaker's own serving), and its day read adds the speaker's own spots; the tool text and the SERVING SPOTS block say so.
Guidebook: serving (your own serving: "when am I serving?"; checked moved to 2026-12-04).
