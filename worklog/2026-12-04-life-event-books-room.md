---
title: A life event that needs the building asks for the room in Rooms & spaces, not only in Prayer & care
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "Kanisha sent a request to USE THE BUILDING, and it landed in the PRAYER REQUEST section instead of where building or room requests go." Audit the routing of every way in, fix it as a small PR with tests, and list misfiled records for Kevin before moving any.'
status: in review
prs: [kmj-intake-server (this PR, branch life-event-books-room)]
migrations: []
left_undone:
  - "Misfiled real records, for Kevin's yes before anything moves: Love City's two wedding asks (Plan a life event, A wedding) from Jessica's login, 2c96b2bd (2026-12-02) and ffb30b83 (2026-12-04), for the church on 2027-01-02, 2 to 4 PM. They sit in Prayer & care only. Proposed: file one room request for 2027-01-02 2-4 PM in Rooms & spaces and close the duplicate; or close both if they were tests"
  - "Love City's Book a room is off (its asks are help, visit, life_event, event) with 2 active rooms. Turning it on is Kevin's owner setting: Settings > Member page > What members can ask for"
  - "Not built: guessing a building need from free words in a prayer or a help request. Only the life event asks, because a wedding or funeral is where the building comes up"
decisions:
  - "Audit (Love City, last 30 days, read-only): 5 care requests, all Jessica's tests; no room bookings, check requests, money asks, event volunteer asks or group joins in that window. Every way in routes where its code sends it; the only misfiled item is the wedding ask, sent twice from Plan a life event because Book a room isn't one of Love City's asks. Kanisha sent nothing in that window: it was Jessica's test"
  - "The fix is in the form that was used: where Rooms & spaces is open and has active rooms, Plan a life event asks Will you need the building? (room, from, to; optional). With the day, it files a room request through the same path as Book a room (church_spaces.book, requested, kind use, the clash check, one per double tap) and tells whoever does the rooms duty (room_phones). It works even when Book a room isn't one of the church's asks: the office still says yes or no"
  - "The room goes first: taken or wrong times file nothing on either side and send the member back with the reason. Not sure (no room) is the life event alone, as before"
  - "Privacy: the rooms side sees the member's name, the room, the times and the pick (A wedding), never what they wrote; the form says so. The pastor sees the room and its time on the request in Prayer & care (submission room and room_time)"
  - "No new switch: it rides CHURCH_MEMBER_ASKS and CHURCH_SPACES (Rooms & spaces closed means no question)"
related: [2026-12-04-prayer-handoff-notify.md, 2026-12-04-prayer-given-to.md]
---
Looked first: worklog/ in both repos for member asks and Rooms & spaces. The
member asks work (Ask the church) and Rooms & spaces logs; nobody else is on
them today. W6 (sunday-plan-vs-booth-split) is on Sunday files only.

Files: `member_asks.py` (the life event's building question, ask_care files
the room through ask_room first, `_life_room`, the done and error words),
`guidebook/church/building.md` (Where does a member's request to use the
building go?). Tests: `__tests__/test_member_asks.py` (3 new).
