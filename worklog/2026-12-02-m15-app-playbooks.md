---
title: A member-app leader's role and their team's guided questions (M-15 guidebook PR 5)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: "carry on with the build order"; section 8a of kai/reviews/M-15-chief-guidebook.md (Kevin, 12-02: people with only the member app get their playbook and guided questions there)
status: in review
prs: [kmj-intake-server#2234]
migrations: []
left_undone: ["the role course's progress on the card comes with the role courses (PR 6)", "\"Not now\" is kept on the phone (a cookie, a week), not on the server", "a person-type question picks from the group's members (group_members); a serving team whose people aren't in group_members shows no one to pick and says the office can add them", "playbook part 4 (where it's done, what Chief can do) is left out: those are office pages and Chief for logins"]
decisions: ["one save: the member app calls church_guide_answers.save as a Member seat by their contact (no login: answered_by is empty and their name comes with them), so the walls are the office's: only a team or group they lead", "a co-leader answer is saved, then the page offers the Lead tab's own add-a-co-leader (which tells the person); the answer never makes it so", "the card is drawn once per request in member_portal_lead._context (ROLE_CARD) and shown beside the doors on every Lead page, and passed as a door to My serving", "CHURCH_APP_PLAYBOOKS (owner) needs CHIEF_GUIDEBOOK and CHURCH_GUIDE_ANSWERS; with the answers off the card shows the playbook only"]
related: [2026-12-02-m15-guide-answers.md, 2026-12-02-m15-role-playbooks.md, 2026-12-02-m15-help-center-server.md]
---

# A member-app leader's role and their team's guided questions (M-15 guidebook PR 5)

**What Kevin asked:** many volunteers and team leaders have only the member app. Their playbook and their team's
guided questions should work there, in the Lumen look and drawn on the server like the rest of the app.

**What I built:**
- **`member_portal_playbook.py`:**
  - **"Your role" card** at the top of the Lead tab and My serving. It shows the playbook parts the office and
    Chief read (`church_playbooks`): in short, yours, your week, who you answer to, and not yours. Each role
    folds.
  - **"Your <team>, in your words" card** while their team's questions are unanswered, with "Save our answers"
    and "Not now" (hides it on that phone for a week).
  - `GET /my/lead/questions` ("Change our answers"), plus `POST /my/lead/questions` and `/later`.
- **`church_guide_answers.save`** takes a member with no login: their name comes with them.
- **Wiring:** `member_portal_lead` draws the card once per request and serves `/my/lead/questions`;
  `member_portal_serving` shows it on My serving.
- **Switch:** `CHURCH_APP_PLAYBOOKS` (owner), with a row in `feature_switches.json` and in the push list (with
  test step 5).
- **Chapter:** member-app.
- **Tests:** `__tests__/test_member_portal_playbook.py` (10).

**Status:** in review. **Chief impact:** not needed, because these are member-app pages for people without a
login (Chief for members stays "later"), and the office already saves the same answers through `guide_answer`.
