---
title: "End stream ends the stream, everywhere (M-14, server step 2)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, on the Live room design (https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC): "go with the suggestions", so "End stream stops every destination".'
status: "PR open, not merged (a cross-review comes first)"
prs: [kmj-intake-server (this PR), kmj-intake-server#2195]
migrations: ["supabase/APPLY-2026-11-30-stream-end.sql (NOT applied; three columns)"]
left_undone:
  - "Nothing in the app uses this yet. The Live room's End stream button and its confirm are the app's step."
  - "YouTube and Facebook stop within a minute, not at once. The relay learns it is refused at its next call, and it calls once a minute. Faster needs a relay change, which is its own step."
  - "The old route POST /live/{sid}/end is unchanged: it still closes the members' room only. The app will call the new route for a stream that came through the relay and keep the old one for a service the team started with a pasted link."
  - "This PR and kmj-intake-server#2195 (the quiet check) both add a LIVE_FLOW block to .env.example, a row to docs/MIGRATIONS.md, lines to docs/desks/live-media.md and chief_impact.json, and hooks in stream_relay_router.py. The second to merge will conflict in those few places; each is a keep-both."
  - "Not tried on a real stream. Stream tests use a test church's key, never a real one."
decisions:
  - "The stream is closed BEFORE the session is finished. So if the finish fails, nothing new goes out, and pressing End again finishes it."
  - "Closing uses the answer the relay already understands. A 403 on its heartbeat makes it stop the recording and every copy and disconnect the switcher; a 403 on its key check turns a reconnecting switcher away. No relay change is needed."
  - "The close lifts by itself. It holds while the switcher keeps trying to come back and lifts once it has been quiet for three minutes, so a church with two services presses End after the first and the second streams with no extra press. A church locked out of its own second service would be worse than a switcher someone forgot to stop."
  - "There is no upper limit on how long it holds while the switcher keeps trying. A switcher left on all afternoon stays refused; it never goes public again by itself."
  - "A refused call pushes the close out at most once a minute, and a church that never pressed End costs the relay's calls no extra read or write."
  - "The relay's own end (POST /stream-relay/relay/ended) names a session, not a church, so it is never refused: a recording can always finish, and it adds the last minute's length to a draft End made."
  - "Chief impact: not needed because neither new write is Chief's to do. Both are in chief_impact.json under not_for_chief: ending a stream ends it for everyone watching, and reopening only undoes that on the same screen."
related: [2026-11-30-stream-hold.md, 2026-10-16-church-streaming-review-fixes.md, 2026-10-29-church-stream-relay-service.md]
---
`stream_end.py` (new) and its hooks in `stream_relay_router.py`: `church_from_stream_key` refuses the relay while
the church's stream is closed, two new routes (`POST /stream-relay/end`, `POST /stream-relay/reopen`), and `end`
on the overview.

Checked: `__tests__/test_stream_end.py` (21, new) and `__tests__/test_stream_relay.py` (84, unchanged) pass, with
the stream agent, live, draft names, storage, recording copy and service clips tests, the Chief impact check and
the access ratchet.
