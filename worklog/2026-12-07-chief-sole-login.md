---
title: Has only one login ever used this church? (old Chief chats go back to a sole owner)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: "D7: when the server shows a church has only ever had one login, its old copies can only be that person's, so give them back. If that can't be proved, don't." (KAI, follow-up to solutionist-studio#1821)
status: in progress
prs: [kmj-intake-server#PENDING, solutionist-studio#PENDING]
migrations: []
left_undone: []
decisions:
  - "Yes only when nothing on record shows a second login: a seat another login took or joined (business_users), a collaborator who took or accepted a seat (business_collaborators), a Chief turn saved for another login (chief_conversations), a metered call by another login (api_usage)."
  - "A past member still counts: removal only changes a seat's status, and deleting one's own account leaves the church's rows (account_lifecycle deletes them only with the church). Checked 2026-12-07: no foreign key from these tables to auth.users cascades."
  - "Owner only (business_access('owner')), and about the login the church names as owner: a seat that only carries the owner role hears no."
  - "Any failed read answers 503; the app takes it as no and falls back to proof."
related: [2026-11-24-chief-turns-saved-by-login.md]
---
`GET /chief-device/sole-login?business_id=` (chief_sole_login.py) answers
`{"sole": true}` when the church's owner is the only login it has ever had.
The app (solutionist-studio lib/chiefSoleLogin, lib/chiefDeviceCopy) asks it
before handing a church's owner the Chief chats kept on a device by church
only, before 2026-12-07: with a yes, every old copy there is the owner's;
otherwise only copies the server's turns prove come back. Read-only, no SQL.
