---
title: "'I'm here' on a streamed service counts as online attendance, and the room is named for the message (M-14, server step 3)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, on the Live room design (https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC): "go with the suggestions", so "''I''m here'' on a streamed service counts as online attendance".'
status: "PR open, not merged (a cross-review comes first)"
prs: [kmj-intake-server (this PR), kmj-intake-server#2195, kmj-intake-server#2196]
migrations: []
left_undone:
  - "Nothing in the app sends the new field yet. The Live room's 'counts as attendance for' choice while live is the app's step."
  - "With two services dated the same day, a streamed service is tied to neither: the stream can't tell which it is. The team ties it in the Live room, and the earlier taps are counted then."
  - "Changing which occasion a live service counts for does not move check-ins already written under the old one."
  - "The name comes from the same plan read as the sermon draft's name (sermon_draft_names), which sits behind SERMON_PICTURES. With that off, a streamed service is still tied to today's occasion but keeps the name 'Live now'."
  - "A stream is still not tied to its plan in the database (stream_sessions has no service column). This ties the LIVE SERVICE to the attendance occasion, which is what counting needs."
decisions:
  - "No migration. live_sessions.entry_id already exists; nothing set it for a stream that came through the relay, and no route could set it afterwards."
  - "Tied only when the church has exactly one service or event dated that day. A guess would count people on the wrong service."
  - "Only the relay's own placeholder name is replaced. A title a person typed is theirs."
  - "Never in the way of a stream: every failure here leaves the live service as it opened, and the members' alert still goes."
  - "Tying a live service later counts everyone who already tapped 'I'm here', once each; someone checked in at the door is left alone. When the taps can't be read the answer says the count is unknown, never 0."
  - "The automatic part is behind LIVE_FLOW (default owner). The team's own choice on PATCH /live/{sid} is not: it is the choice the Go live form already offers."
  - "Chief impact: not needed because no new route is added and what a person can do is unchanged: PATCH /live/{sid} gains one field, and it is already listed in chief_impact.json."
related: [2026-11-30-stream-hold.md, 2026-11-30-stream-end.md, 2026-11-30-sermon-draft-named.md]
---
`stream_attendance.py` (new): `dress` ties the live service the relay opens to today's occasion and names it from
Sunday's plan; `count_earlier` counts the taps made before a live service was tied. Hooks: `_dress_live` in
`stream_relay_router._ensure_live_service`, and `entry_id` on `PATCH /live/{sid}` in `live_router.py` (the
occasion check moved into `own_occasion`, shared with Go live).

Checked: `__tests__/test_stream_attendance.py` (20, new), `test_stream_relay.py` (84) and `test_live.py` (23)
pass, with the Chief impact check and the access ratchet.
