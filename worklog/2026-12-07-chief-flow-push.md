---
title: Push for every church, Chief's natural call flow (CHIEF_FLOW, M-9)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s yes after his fourteenth test call: push CHIEF_FLOW for every church once the day''s-events fix (#2298) is live. By hand, as its own PR, because the Switches page''s GitHub helper has a sign-in problem: code default to on, the switch row, What''s New and worklog, the way the Church documents and SUNDAY_SPLIT pushes were done. First check Railway sets no CHIEF_FLOW that would override the default. Merge on green, confirm the deploy, and confirm read-only that a church other than Love City gets the flow.'
status: PR open, merges on green (Kevin confirms in Solution Space)
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry)]
migrations: []
left_undone:
  - "Not tried on a live call yet: text times on the church's clock, the service-day Sunday read, a one-yes put-me-on (proven on the gate with faked writes), and the cold first turn after a deploy (about 14 s to the answer and 50 cents, #2239 held)."
decisions:
  - "Straight from owner to on: CHIEF_FLOW is set on neither Railway service (checked kmj-intake-server and kmj-intake-worker before this PR), so the code default is what every church gets."
  - "Call 14 passed the switch's own test (W15's four checks: the first sentence, no turn splits, a short first answer, the dates). What it missed, the church's anniversary, was in the This Sunday read every church has with the switch on or off, and #2298 fixed that first."
  - "The switch row needs no change: its intent is already every_church, and the Switches page reads the code default from the source, so it stops listing CHIEF_FLOW as waiting."
  - "The suite stays at off, as it was written (conftest); test_chief_flow_question_line.test_the_switch pins that unset is now on."
  - "The calls that ride it (CHIEF_CALL_CHECK narrow, CHIEF_CALL_CONTEXT, CHIEF_CALL_EARLIER, CHIEF_CALL_STOP) go to every church with it; each keeps its own kill switch."
related: [2026-12-07-this-sunday-says-the-days-events.md, 2026-12-05-sunday-split-push.md, 2026-12-06-church-documents-push.md]
---
# Push for every church: Chief's natural call flow (M-9)

**Kevin asked (through KAI):** after his fourteenth test call he said yes to pushing CHIEF_FLOW. The Switches page's
push button files a GitHub issue that the Claude Code Action should turn into this PR, and that Action has a sign-in
problem, so this PR is the push, made by hand the way pushes look in this repo.

**Built:**
- `chief_flow.mode()`: unset is `on` (was `owner`). Its docstring says Railway (`owner` or `off`, both services)
  is the rollback.
- `test_chief_flow_question_line.test_the_switch` pins that unset is on, for every business.
- `conftest.py`: the comment says the suite keeps it off as it was written.
- `chief_call_check.py`: its docstring no longer says the narrow call check is owner-only.
- `.env.example`: a CHIEF_FLOW entry (on when unset, owner or off rolls it back, set on both services, and what
  rides it).
- `guidebook/church/chief.md`: a paragraph on how a call with Chief goes; `checked:` moved to 2026-12-07.
- The app's What's New entry is its own small PR in solutionist-studio (`chapter: 'chief'`).

**Checked before:** Railway sets no CHIEF_FLOW on either service. #2298 (the day's events) was live and healthy
first: both services deployed it, `/health` reported 4e4e3788, `/health/ready` 200, a clean startup.

Chief impact: every church's calls get the natural flow (the cues block and discretion lines in the prompt, the short opener, the narrow call check); no new verb.
Guidebook: chief (a paragraph on how a call goes; checked moved to 2026-12-07).
