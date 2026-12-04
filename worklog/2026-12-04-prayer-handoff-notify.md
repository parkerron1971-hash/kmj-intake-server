---
title: A shared prayer request's hand-off is heard at once (app, email, text), the pastor hears when the prayer team answers, and the intake routing audit
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin (via KAI): "Jessica tested it. One of the intercessors received the prayer request, but we couldn''t see WHERE it went (who it was given to). Also make sure NOTIFICATIONS go out when a request is handed to someone." Then: "Kanisha sent a request to USE THE BUILDING, and it landed in the PRAYER REQUEST section." Audit the routing of every way in.'
status: merged (PR A, #2257, 4ef093d6, 2026-12-04)
prs: [kmj-intake-server#2257]
migrations: []
left_undone:
  - "PR B: Given to [name] on [date], the status and the history on each request in Prayer & care (server + app), plus the What's New entry for PR A and B. Built: worklog/2026-12-04-prayer-given-to.md"
  - "PR C: routing. A life event at a church with active rooms asks Use the building?, and files a room request in Rooms & spaces for the rooms duty"
  - "Misfiled real records, for Kevin's yes before anything moves: Love City's two wedding asks from Jessica's login (2c96b2bd, 12-02; ffb30b83, 12-04), asking to book the church on 2027-01-02, 2 to 4 PM. They sit in Prayer & care only"
  - "Turning on Book a room in Love City's Ask the church choices is Kevin's owner setting (Settings > Member page > What members can ask for); Love City has 2 active rooms"
decisions:
  - "Diagnosis (read-only, Love City): Jessica's shared prayer from the member app's Prayer page (2026-12-02 04:54 UTC) was handed at once to Kanisha Davis (Intercessor). The 10-minute sweep emailed her at 05:03 UTC (just after midnight Eastern); no app notice, no text. She prayed at 11:45 UTC. Jessica never heard Someone prayed for you, and nobody in the office was alerted"
  - "Routing audit, last 30 days at Love City: 5 care requests (all Jessica's tests), no bookings, check requests, money asks, event volunteer asks or group joins. The only misfiled item is the wedding ask, sent twice: Book a room isn't on, so the member used Plan a life event, which lands in Prayer & care only. Kanisha sent nothing in that window"
  - "Told at once on a thread (tell_soon) after every hand-off (on_new, pass_on, the office's hand-on), with the sweep as the retry. One caller wins the telling (a guarded claim on leader_told_at); nothing is marked told unless a way reached them, and when none can, the office hears"
  - "Every way the church has: the app (member_push kind prayer, its words now say it covers requests handed to you), an email, and a text only where the church has its own number and they said yes (sms_routing.text_people). Never the request's words; never who asked on a lock screen or in a text"
  - "Quiet hours: the app notice waits for the morning (member_push wait), the email and text and every late step wait for the first sweep after quiet hours. The day-it's-due reminder rings the app too"
  - "When the prayer team answers (I prayed, Send a note): a History line, a line to the pastor and People & care (member_asks.notify), and Someone prayed for you to the person who asked. A member-app prayer request now rings the office, like the website form's"
  - "Fixed on the way: the sweep's select had no leader_told_at, so in production a late request would have been told again on every pass (the test database ignores select, which hid it). Only one prayer hand-off has ever been told in production, so it never fired"
  - "PRAYER_NOTICES=off is the rollback (and the tests' default in conftest)"
related: [2026-12-02-care-respond.md, 2026-11-18-care-desk-server.md, 2026-11-18-care-login-due.md]
---
Looked first: worklog/2026-12-02-care-respond.md (the Respond row, #2224 / FE
#1773) and the care desk logs in both repos. No other worker is on prayer;
W6 (sunday-plan-vs-booth-split) is on Sunday files only.

PR A (this branch): `church_prayer.py` (tell_soon / tell_now / _tell, the
sweep's quiet hours, the nudge's app notice, answered, tell_office_new),
`private_care.py` (the office's hand-on tells at once),
`member_portal_church.py` (one line: the office hears of a member-app prayer),
`member_push.py` (the Prayer box's words), `guidebook/church/care.md` (who hears
what), `__tests__/conftest.py` (PRAYER_NOTICES off in tests). Tests:
`__tests__/test_church_prayer.py` (12 new).
