---
title: "A church's stream waits for a check before it goes out (M-14, server step 1)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin, through KAI, on the Live room design (https://claude.ai/artifact/L6EAViRJAceCJh9KbZVfLC): "go with the suggestions" for all ten questions, so build it. The first: "hold video for a check before live (live at Go live or the service start time)".'
status: "PR open, not merged (a cross-review comes first)"
prs: [kmj-intake-server (this PR)]
migrations: ["supabase/APPLY-2026-11-30-stream-hold.sql (NOT applied; five columns)"]
left_undone:
  - "Nothing in the app uses this yet. The Live room's Get ready screen, its Go live button and the setting are the app's step (solutionist-studio, M-14)."
  - "YouTube and Facebook follow Go live by up to a minute. The relay learns where to send copies from its heartbeat, which it sends once a minute. Making that faster means changing the relay on the droplet, which is its own step."
  - "A check's recording is kept like any recording: no draft, but it still takes storage (a ten-minute check is roughly 300 to 450 MB). Removing it by itself is not built."
  - "The replay of a held service starts at the first frame, check included. Trimming a recording to where the service starts is still not built."
  - "With the backend unreachable at the moment video arrives, the relay falls back on the destinations it last remembered, as it always has. So a church that holds, whose last stream was on air when it stopped, would send copies at once in that one case."
  - "The same hole on the relay's side: a relay that restarts in the middle of a held stream starts with whatever it remembered until its first heartbeat, about a second later."
  - "Not tried on a real stream. Stream tests use a test church's key, never a real one; this was tested against the stream tests' own database."
decisions:
  - "Off is exactly today. A church without the setting costs no extra read on the relay's calls. LIVE_FLOW off, or the columns not applied, ignores every church's setting."
  - "Fails closed. Once a stream is marked held nothing calls it public on a failed read: the watch page and both relay calls answer 503. A stream that can't be marked held is not let out as public."
  - "Held is a mark on the stream itself (stream_sessions.held), set once when it arrives. So a church that turns the hold on in the middle of a service stays on air, and one that turns it off in the middle of a check still has to press Go live."
  - "It goes on air by itself only inside a service the church planned for today: from its start time to its planned length (at least an hour) plus fifteen minutes. A test later that afternoon stays held. A church with no plan for the day waits for Go live."
  - "A stream that stayed held to its end was a check. It leaves no sermon draft however long it ran, from the relay's own end or from the sweep."
  - "The stream's database functions are not touched. They return the whole session row, so they carry the new columns as they are."
  - "The overview also says whether members will be told when it goes on air (hold.alert_on: the church's own Live now switch, read with member_push.church_kinds; None when it couldn't be read, never a tick on a guess). The Live room's pre-flight needs it, and the only other read of that switch is the owner's settings page."
  - "What's New can wait on this mission's switch: platform_updates.SWITCHES gains live_flow, read from stream_hold.mode()."
  - "Chief impact: not needed because the one new write (POST /stream-relay/go-live) is not Chief's to do. It is in chief_impact.json under not_for_chief: putting a church on air is one person's press, looking at the picture."
related: [2026-10-16-church-streaming-review-fixes.md, 2026-10-29-church-stream-relay-service.md, 2026-11-30-sermon-draft-named.md]
---
`stream_hold.py` (new) and its hooks in `stream_relay_router.py`: the relay's `verify` and `started` answers
(`destinations` is empty while held, and `started` says `held`), who may watch (`_access`), the draft rule
(`finalize`), the overview (`hold`, and `held` on the live session), the setting (`hold_for_check` on
`PATCH /stream-relay/settings`) and one new route, `POST /stream-relay/go-live`.

Checked: `__tests__/test_stream_hold.py` (34, new) and `__tests__/test_stream_relay.py` (84, unchanged) pass, with
the stream agent, setup, live, draft names, storage, recording copy and service clips tests, the Chief impact check
and the access ratchet.
