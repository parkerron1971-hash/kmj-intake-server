---
title: The pastor and the office answer a prayer request in Prayer & care (send a note, mark answered, who did it)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin: "Is there a specific place where the pastor or the prayer team can RESPOND to a prayer request that''s been sent? I looked and didn''t see one."'
status: in review
prs: [kmj-intake-server (this PR), solutionist-studio (the Prayer & care half)]
migrations: [supabase/APPLY-2026-12-02-care-respond.sql (NOT applied at writing)]
left_undone:
  - "Apply supabase/APPLY-2026-12-02-care-respond.sql after this merges. Until then the app doesn't offer Send a note or Mark answered (responds=false), and the routes answer 503"
  - "Text instead of email: a person who left only a phone gets a plain reason (call or text them yourself). Texting from the church's number waits on the church's own texting registration"
  - "Chief has no action for any of this ('respond to Maria's prayer request'): Chief reads no private care today and never holds the care lock's password. The new reply route is under not_for_chief in chief_impact.json with that reason. If Kevin wants Chief to do it: a chief-desk job, an action that calls care_respond.send_note / mark_answered behind care_access and a fresh care proof"
decisions:
  - "Recorded on the request (six nullable columns), read in a read of their own (care_respond.attach), so the list's select chain and its fallbacks don't change and the inbox loads the same before the SQL"
  - "Three notes only, in the church's voice: We prayed for you today / We're still praying for you / We're rejoicing with you, plus an optional line of the sender's own (500 chars, escaped). None repeats the request. Signed with the sender's name for the church"
  - "Who may: whoever may act on the request (care_access + _request). A request that needs a pastor stays with the pastors because nobody else can reach it. Help, visit, life-event and group asks get no prayer note"
  - "Mark answered finishes the request (prayed if nobody had, and closed); Open it again takes the answer off (PATCH answered=false)"
  - "Marking it prayed now keeps who did it (prayed_by), as its own best-effort write, so Mark prayed works the same before the SQL"
related: [2026-11-18-care-desk-server.md, 2026-11-18-care-login-due.md]
---
Looked first. What already existed:

- The prayer team (a member holding the Intercessor leader role, or one an
  intercessor answers to) answers on the member app's Lead tab, Prayer list
  (`member_portal_lead._pray`, `church_prayer.prayed / send_note / pass_on`):
  "I prayed", "Send a note" (one fixed email, once), pass it on. No switch:
  any church whose role library has a role that takes `prayer_shared`.
- The office (Prayer & care, `private_care.py`) could mark a request prayed
  (the person hears through their Prayer push, only when the request came
  from the member app), hand it to a login or a member of the prayer team,
  and keep private notes. No way to write to the person, no "answered", no
  record of who prayed.
- Groups have their own prayer wall with answered and praise
  (`group_prayer.py`), separate from Prayer & care.

This adds the missing answers to Prayer & care (`care_respond.py`), with
`POST /intake/private-care/{biz}/{id}/reply` and `answered` on the existing
PATCH. Tests: `__tests__/test_care_respond.py` (15); the care and prayer
suites pass beside it.
