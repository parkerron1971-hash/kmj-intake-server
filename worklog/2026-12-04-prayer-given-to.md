---
title: Prayer & care shows where a shared prayer request went (given to whom, when, told, status, history); People & care can hand it on
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "Jessica tested it. One of the intercessors received the prayer request, but we couldn''t see WHERE it went (who it was given to)." Show "Given to [name] on [date]", its status, its history (handed, reminded, escalated, responded), and let the office hand it to another intercessor, inside the privacy rules.'
status: in review
prs: [kmj-intake-server (this PR, branch prayer-given-to), solutionist-studio (branch prayer-given-to-fe)]
migrations: []
left_undone:
  - "Merge this before the app PR. The app reads leader_history and prayer_status when they're there and hides the History panel when they aren't, so either order is safe"
  - "PR C: routing. A life event at a church with active rooms asks Use the building?, and files a room request in Rooms & spaces for the rooms duty"
  - "Misfiled real records wait on Kevin's yes: Love City's two wedding asks (2c96b2bd, 12-02; ffb30b83, 12-04)"
  - "The history shows only what History recorded at the time. The prayed, noted, passed and office hand-on lines start today, so a request handed before 2026-12-04 shows fewer steps. Not checked: which lines Jessica's 12-02 test has"
decisions:
  - "History is read from History (audit_log, target_type care_request), not a new table: church_prayer.history() reads one page per 100 requests, only the prayer verbs, oldest first. A failed read leaves the history off and the list still loads"
  - "Steps: handed (the hand-out and the office's hand-on), told, reminded (a late line that starts Nudged), escalated (any other late line), prayed, noted, passed. Names only; the lines were already written without the request's words or who asked"
  - "Status (status_of): answered, note sent, prayed, passed on (the last move was a pass and nobody has prayed), waiting; blank for a request never given to the prayer team"
  - "New History lines: passing on (church:prayer_passed) and the office's hand-on (church:prayer_reassigned, by the sender's name). The told line comes after them"
  - "A People & care login (scope shared) may now hand a shared prayer to someone else on the prayer team: the list sends it the prayer team (contact names and roles, never the logins), and update_request lets it set leader_contact_id. 11-18's rule was owner-only; Kevin's 12-04 brief asks for the office. A login that only sees what's handed to it still gets 403, and a request kept with the pastors still gets 400"
related: [2026-12-04-prayer-handoff-notify.md, 2026-12-02-care-respond.md, 2026-11-18-care-desk-server.md]
---
Looked first: worklog/2026-12-04-prayer-handoff-notify.md (PR A, #2257,
merged before this) and the care desk logs in both repos. Nobody else is on
Prayer & care.

Files: `church_prayer.py` (history, status_of, HISTORY_STEPS, the passed line,
office_fields gains leader_assigned_at and leader_told_at), `private_care.py`
(the list carries leader_history and prayer_status; shared scope gets the
prayer team and may hand on; the office's hand-on writes its History line
before the telling), `guidebook/church/care.md` (Where did a shared prayer
request go?). Tests: `__tests__/test_church_prayer.py` (8 new),
`__tests__/test_care_desk.py` (2 changed for the People & care hand-on, 1
new).
