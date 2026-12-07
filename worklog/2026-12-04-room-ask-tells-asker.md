---
title: A member who asks for a room hears it landed; the office's phones ring, pinned end to end
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "confirm, read-only or with a test, that a NEW room request sent the normal way (the members app or the website form) DOES ring the office''s phones (push) and alerts the requester, so the missed alerts were only because of the manual move. If the normal path doesn''t push, fix it as a small PR."'
status: in review
prs: [kmj-intake-server (this PR, branch room-ask-alerts), solutionist-studio (its What's New)]
migrations: []
left_undone:
  - "When the office says yes or no to a member's room request, the member still hears nothing: church_tells_rooms tells only a login (room_answered), and a member has none. Their answer shows only under Book a room, which is off at Love City. Not built here: it's a new notice, for Kevin's yes"
decisions:
  - "The office side already rang. member_asks.ask_room calls notify(office, A room request, to=room_phones): the bell and push_notifications.send_to_user for each login with the rooms duty. Production has pywebpush (requirements.txt 2.0.0; no 'pywebpush not installed' line in 72 hours of logs), and member notices reach phones there (Love City: 6 of 13 in 30 days, the last at 12:43 UTC today). Two Love City office logins have phones signed up for the church. The phones missed on the 12-04 move (#2260) were the PC it ran on, which lacks pywebpush"
  - "The member side didn't: they saw Asked on screen, and nothing else. Now ask_room tells the asker once (tell_asker, ref_id room-asked:<booking>): a note in their conversation with the church (member_push announcements, which church_threads keeps) and on their phone where they let the church's notes ring. The room and the time only, never what they wrote. A second tap files nothing and tells nobody"
  - "Plan a life event's room (#2259) goes through ask_room, so it tells the asker too"
  - "There is no website form for a room: every room request comes from the member app (Book a room, or Plan a life event), or from an office login in Rooms & spaces (church_tells_rooms tells the rooms holder)"
  - "scripts/move_life_event_room.py drops its own member note: ask_room's tell_asker sends it now, so a future run doesn't tell twice"
  - "No member has asked for a room the normal way yet, at any church (the one member booking is the move), so the proof is the test: a room ask through the member app's route with the real notify, the bell, the phones and the member's note"
related: [2026-12-04-wedding-room-move.md, 2026-12-04-life-event-books-room.md]
---
Looked first: the 12-04 worklogs here (the move, the life event's room) and
church_tells_rooms (2026-11-21, which skips a member's ask because ask_room
phones the rooms holders itself).

Files: `member_asks.py` (tell_asker), `scripts/move_life_event_room.py`,
`guidebook/church/building.md` (Who hears about a room request?). Tests:
`__tests__/test_member_asks.py` (1 new, 2 extended),
`__tests__/test_move_life_event_room.py`.
