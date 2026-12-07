---
title: "The relay reports what a stream looks like: speed, picture and sound, each copy (M-14, server step 4)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, on the Live room design (https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC): "go with the suggestions". KAI named the server order: "stream safety, the quiet check, End stops all, online attendance". This is the facts the pre-flight check and the health view need.'
status: "PR open, not merged (a cross-review comes first)"
prs: [kmj-intake-server (this PR), kmj-intake-server#2195, kmj-intake-server#2196, kmj-intake-server#2197]
migrations: ["supabase/APPLY-2026-11-30-stream-health.sql (NOT applied; two columns)"]
left_undone:
  - "THE RELAY IS NOT DEPLOYED. A merge does not deploy it. Until someone runs stream_relay/setup/deploy.sh between services, the droplet's agent sends no reports and the Live room shows no health. The backend half is safe to merge and deploy alone."
  - "Nothing in the app shows this yet. The Live room's checks and health tiles are the app's step."
  - "'Sound' means the stream carries a sound track. It does not mean the room is not silent: the relay does not listen to the audio."
  - "What a stream carries comes from one MediaMTX call (GET /v3/paths/get/live/<id>) that was not tried against the real MediaMTX binary here. When it fails or answers something else, the report says 'not known', never 'no picture'."
  - "A copy counted as up means its ffmpeg is running. It does not prove YouTube or Facebook is showing the picture; only their own pages can say that."
  - "The pulse hands the relay no destinations, on purpose. So Go live (#2195) still starts the copies at the next heartbeat, up to a minute later. Carrying destinations on the pulse is a follow-up for after #2195 is merged; doing it here would have handed a held stream's destinations out."
  - "Not tried on a real stream. Stream tests use a test church's key, never a real one."
decisions:
  - "Reports are saved in the database, not in memory. The web tier runs several replicas, and the report and the screen that reads it land on different ones. It is one small update on the live session about every ten seconds while a church streams, and nothing between services."
  - "A report is facts for a screen. Nothing reads it to decide anything about a stream, and saving it never fails the relay's call."
  - "The relay's word is cleaned on the way in: bounded numbers, the two copy names we know, short strings. No address or key is in a report."
  - "A 403 on a pulse is the same refusal as on a heartbeat, so a replaced key, a church switched off, or End stream (#2196) cuts the stream within ten seconds, not sixty. ANY other answer is ignored: a backend that does not know the call yet answers 404, and that must never cut a stream. The agent's general list of refusals includes 404, so the pulse does not use it."
  - "An older relay keeps working with this backend (the report is optional), and this relay keeps working with an older backend (its pulse gets a 404 and is ignored; the heartbeat's extra field is dropped)."
  - "PULSE_S on the relay sets how often (default 10 seconds; 0 turns the pulse off and leaves the once-a-minute report on the heartbeat)."
  - "Chief impact: not needed because nothing a user can do changed. The one new route is the relay's own (X-Relay-Secret), not a signed-in login's."
related: [2026-11-30-stream-hold.md, 2026-11-30-stream-end.md, 2026-10-29-church-stream-relay-service.md]
---
`stream_health.py` (new): clean a report, save it, show it. `stream_relay_router.py`: `health` on the heartbeat,
`POST /stream-relay/relay/pulse`, and `live.health` on the overview. `stream_relay/agent/relay_agent.py`: `health`,
`tracks_of`, `pulse`, and the counters they read (`Copy.restarts`, `Live.reconnects`, `Live.up_since`).

Checked: `__tests__/test_stream_health.py` (25, new: the backend through the real router, the relay through the
real agent in its test harness), `test_stream_relay.py` (84) and `test_stream_relay_agent.py` (54) unchanged, with
the relay setup tests, the Chief impact check and the access ratchet.
