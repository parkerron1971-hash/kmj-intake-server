---
title: Love City's wedding ask moves from Prayer & care to a room request in Rooms & spaces (a one-off script)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "file ONE as a room request (the wedding at the church, Jan 2, 2027, 2-4 PM) in Rooms & spaces, keeping the requester and their details, and close the duplicate in Prayer & care. Use the newer one (ffb30b83, 12-04) unless the older one has more detail; your call. Note in each record what was moved and why. Do it through the app''s own routes or a small reviewed script. Confirm it shows in Rooms & spaces for the office, and that the requester gets the normal room-request acknowledgment."'
status: in review; run against production once merged
prs: [kmj-intake-server (this PR, branch wedding-move)]
migrations: []
left_undone:
  - "Run it against production once merged (railway run), first without --apply to read the plan, then with it"
decisions:
  - "Kept the OLDER ask (2c96b2bd, 12-02), not the newer: it carries the time (2 to 4 PM) and asked for a call. The newer (ffb30b83, 12-04) says only that she's trying to book the church; it closes as the duplicate"
  - "The Sanctuary: the wedding is at the church, and Love City's other room is the Fellowship hall. Nothing is booked there on 2027-01-02"
  - "The room goes through member_asks.ask_room, the same path a member's own ask takes now (#2259): requested, kind use, the member's own, the clash check, one per ask, whoever does the rooms duty told (the bell and their phones). The office says yes or no in Rooms & spaces as for any request"
  - "The life event itself stays open in Prayer & care with the pastors (the plans, the call she asked for), as a new life event with a room does since #2259: it keeps the room and its time, and a note says where the room went"
  - "Every record says what moved and why: the booking's notes (the pick and the days only, never her words: the rooms side never sees them), a note on the kept request, a note on the duplicate before it closes. The notes are written as the church's owner, saying as Kevin asked"
  - "The acknowledgment: a member's own room ask shows Asked on screen (the office will say yes, or suggest another time) and lists it under Book a room. A moved one can't show that screen, and Book a room is off at Love City, so she hears it once in the church's conversation with her (member_push announcements to her alone, one per booking by ref_id), and on her phone where she lets the church's notes ring"
  - "Reads only without --apply; run again and it writes nothing new"
related: [2026-12-04-life-event-books-room.md, 2026-12-04-prayer-given-to.md]
---
Looked first: worklog/2026-12-04-life-event-books-room.md (#2259, the fix
for new asks; it listed these two records for Kevin's yes) and the member
asks and Rooms & spaces logs. Nobody else is on them today.

Files: `scripts/move_life_event_room.py`, `__tests__/test_move_life_event_room.py` (8).
