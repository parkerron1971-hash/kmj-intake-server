---
title: Chief says the service time and when the teams arrive, and new Sundays start at the church's own time
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his tenth test call: "Love City''s service starts at 11:00 AM, and leaders must be there by 10:30 AM. Find where Chief reads the conflicting 10:30 and 11:00 and make Chief say both correctly. If it''s a data fix, tell me what to set; if it''s code, a small PR."'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The data, Kevin's to set (or whoever schedules): move the planned Sundays Dec 6, 13 and 20 from 10:30 to 11:00 AM (ChurchSavvy, Sundays: each one's time), and set Arrive by 10:30 on each serving team (Volunteers, Teams). Until then Chief still reads 10:30 on those Sundays and no arrival time."
  - "Not proven with the real model: with the data still unset, a live turn would read 10:30. Proven at the read: this branch on Love City's live records reads 11:00 as its Sunday time, and the fact sheet line with 10:30 set on its teams (simulated, nothing written) reads as below. Call 11 is the live proof."
  - "A church with two Sunday services gets new Sundays at the first one only (as before, one service a Sunday). Adding one per service is a bigger change, not made."
decisions:
  - "Where the 10:30 came from: Add the next five Sundays (POST /planning/sundays) put every Sunday at a built-in 10:30 when no time was given, and the Volunteers board never gives one. The church's own Sunday service (Giving, Services: Sunday Worship, Sundays, 11:00 AM) is what Chief's fact sheet reads, so Chief saw two times."
  - "New Sundays now start at the church's own first Sunday service (first_sunday_time), else 10:30. A time typed is still the time used."
  - "When people arrive is each team's own arrive-by time (serve_teams.call_time), already sent in the serving texts (\"Be there by 10:30\"). Chief never read it. It now rides the fact sheet's services line (team names and times only, no person) and the serving read, ask and offer receipts."
related: [2026-12-03-chief-receipts-say-you.md, 2026-10-23-sunday-planning-teams.md]
---
Kevin's tenth test call (2026-12-03): Chief asked him to serve Usher "Sunday, Dec 6 at 10:30" while the
church's own record says Sunday Worship is at 11:00. Since his sixth call Chief has raised the 10:30 against
the 11:00 as a mismatch.

## Where each time lives (Love City, read 2026-12-03)

| record | says | read by |
|---|---|---|
| Giving, Services (`giving_services`) | Sunday Worship, Sundays, 11:00 AM | Chief's fact sheet |
| the planned Sundays (`worship_services`) from Nov 22 | 10:30 AM, put there by Add the next five Sundays | the serving board, asks, Chief's serving reads |
| each team's arrive-by (`serve_teams.call_time`) | not set on any team | the serving texts; Chief never |

## What changed

- `sunday_planning`: `church_sunday_times`, `first_sunday_time`. Add the next five Sundays and a not-yet-planned
  Sunday's usual time use the church's own Sunday service before the built-in 10:30.
- `church_facts`: the services line ends with when each Sunday team arrives:
  `Services, every week: "Mid-week Bible Study" (Thursdays, 6:00 PM), "Sunday Worship" (Sundays, 11:00 AM). Serving teams arrive on Sundays: "Children's Church" by 10:30 AM, "Media Team" by 10:30 AM, "Welcome" by 10:30 AM.`
  (Love City's live records with 10:30 set on its teams, simulated.) Teams unread: the services are still said.
- `chief_serving_spots`: the read, an ask and an offer say "The Welcome team arrives by 10:30am."; the spoken
  line to the person asked for themselves: "I asked you to serve Usher, Sunday, Dec 6 at 11:00am (Sunday
  service). The Welcome team arrives by 10:30am."
- `docs/CHURCH_SCHEDULE.md`: the route's default.

## Proof

- On Love City's live records, read only: this branch reads its Sunday time as 11:00 (the live code adds
  Sundays at 10:30); the teams read works and finds no arrival time set yet.
- Tests: `test_sunday_planning.py` (2 new), `test_event_volunteers.py` (the usual time), `test_church_facts.py`
  (2 new), `test_chief_serving_spots.py` (3 new). The touched modules' tests and every other test that uses
  them pass locally (177 and 347).

Chief impact: prompt updated: the church fact sheet says when each serving team arrives, and the serving
read, ask and offer receipts say it.
Guidebook: not needed because nothing a person does changed (the Sundays button is the same; it starts at the
church's own time).

Rollback: revert this PR. No migration, no switch (a default and two read-only lines).
