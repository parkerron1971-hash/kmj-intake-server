---
title: "A stream's sermon draft arrives named from Sunday's plan (title, speaker, passage, current series)"
date: 2026-11-30
agent: Claude Code (Claude Fable 5.2)
asked: 'Kevin on the mock: "This mock is good. Let''s build it." (mission M-13; the mock''s "From Sunday" draft arrives "already named from Sunday''s plan", one of the nine things added that he approved with the design)'
status: merged 2026-11-30 (kmj-intake-server#2187); on for the owner's own churches; not yet seen live (it needs a stream to end)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The relay server (stream_relay/ on its droplet) is untouched: this is the backend's side of the finish step only, so nothing needs deploying there."
  - "The speaker, the passage and the series go on in a second, guarded write after the draft is made (the title is in the same locked step as the draft). If that second write fails, the draft keeps its title and the three stay blank; nothing retries it."
  - "The series comes from 'this is our current series', a column kmj-intake-server#2185 adds. Before that SQL file is applied the read answers nothing and no series is set."
  - "A stream is still matched to its plan by the day and the nearest start, not by a saved link (the M-7 review's optional stream_sessions.worship_service_id). Two services on one day with the stream started far from both could pick the wrong one."
  - "The app's Sermons page shows the draft as 'From Sunday' in the app PR."
decisions:
  - "The names are read the way the This Sunday hub reads them (sunday_summary._plan): the plan's longest words item is the message (its title and who), the first Scripture item with a reference is the passage."
  - "A template's placeholder ('Sermon', 'Message', 'Preaching') is not a title: the draft then keeps the day's title."
  - "Never in the way of a recording. No plan that day, a failed read, an exception or the switch off all leave the draft named for the day exactly as before ('Service, November 29, 2026')."
  - "Nothing a person typed is overwritten: the second write touches a field only while the draft is unpublished and that field is still empty, so a late finalizer or the sweep is harmless."
  - "Behind SERMON_PICTURES (off | owner | on, default owner), M-13's one switch, read here on its own so this PR depends on neither of the other two."
  - "Chief impact: not needed because no login takes a new action here: it changes what a recording's own draft is called."
  - "Cross-desk: it reads worship_services (church-office's plan table), read-only."
related: [2026-11-30-sermon-pictures-place.md, 2026-11-30-sermon-pictures-show.md]
---
`sermon_draft_names.py` (new): `from_plan` reads that day's plan on the church's own clock and `fill` puts the
speaker, the passage and the current series on a still-blank draft. `stream_relay_router._sermon_draft` takes
the plan's title when there is one, and `finalize` calls `_name_draft` once the draft is made.

Checked: `__tests__/test_sermon_draft_names.py` (29) and the stream relay, storage and recording-copy suites
(320 passed together). No real stream was run: the draft's naming is tested on the functions, never on a
church's key.
