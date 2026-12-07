---
title: Love City's wedding ask moves from Prayer & care to a room request in Rooms & spaces (a one-off script)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "file ONE as a room request (the wedding at the church, Jan 2, 2027, 2-4 PM) in Rooms & spaces, keeping the requester and their details, and close the duplicate in Prayer & care. Use the newer one (ffb30b83, 12-04) unless the older one has more detail; your call. Note in each record what was moved and why. Do it through the app''s own routes or a small reviewed script. Confirm it shows in Rooms & spaces for the office, and that the requester gets the normal room-request acknowledgment."'
status: merged (#2260, 8c02909b) and run against production 2026-12-04 17:49 UTC
prs: [kmj-intake-server#2260 (the script), kmj-intake-server (this log's update)]
migrations: []
left_undone:
  - "The phone rings didn't go. The run was on a PC without pywebpush (in requirements.txt, not installed there), so push_notifications skipped every phone: the two office logins with phones and Jessica's one member-app phone. What did land: the office's in-app alert (chief_notifications, 17:49 UTC) and the note in Jessica's church conversation (church_thread_notes, announcements; member_push_sends claimed its ref_id, so a rerun of the script won't ring her). Ringing them now needs pywebpush on the machine that runs it, and Kevin's yes"
  - "Next time, run a script that notifies where the server's packages are, or check push first: python -c 'import pywebpush'"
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

The run (railway run, the plan first, then --apply), read back from the database:
booking a98acd76 is requested, kind use, Jessica's, Sanctuary, 2027-01-02
14:00 to 16:00 Eastern, with its note, and it is on the office's Rooms & spaces
request list (status requested, ends after now: the list's own filter).
2c96b2bd stays new with the room and time and a note. ffb30b83 is closed
with a note.

Files: `scripts/move_life_event_room.py`, `__tests__/test_move_life_event_room.py` (8).
