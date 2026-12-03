---
title: Push for every church, Chief's who's-who, teach me my role and the member app's Your role (M-15)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, on Kevin''s word: "PUSH the who''s-who and teach me my role to EVERY church", with the role playbooks and the member app''s Your role card and anything they require; not CHIEF_FLOW or CHIEF_SERVING_SPOTS; role courses and the guidebook only if required'
status: in review
prs: [kmj-intake-server (this PR), solutionist-studio (the What's New entry)]
migrations: []
left_undone:
  - "Check one church that isn't Love City read-only after the deploy: the who's-who answers there"
  - "Re-count the [whos_who] not recorded lines and the answer check's held people replies a week after (about 2026-12-09)"
decisions:
  - "Three switches, by code default (W5's #2221 method): CHIEF_WHOS_WHO, CHIEF_ROLE_PLAYBOOKS, CHURCH_APP_PLAYBOOKS. None is set in Railway on either service, so the default is what's live and Kevin changes nothing"
  - "CHURCH_ASSIGNMENTS isn't required: the who's-who and the playbooks read the role library, the leaders map and the group leads without it (their tests pass with it off). The one place it showed: the turn's block named job_of and whose_job, which refuse where it's off, so the block names them only where it's on"
  - "CHURCH_APP_PLAYBOOKS no longer lists CHIEF_GUIDEBOOK and CHURCH_GUIDE_ANSWERS as needs: the card shows the playbook without them, and only its team questions wait for the guided answers (member_portal_playbook._answers_open)"
  - "CHIEF_ROLE_PLAYBOOKS is read straight from the environment now (it went through a helper the switch scan couldn't see), so it has its own row in feature_switches.json and on Mission Control's Switches page"
  - "The What's New entry names no switch, as #2221's didn't: it's on for every church, and the app has no way to read the who's-who's switch. A rollback to owner leaves the entry showing"
---
# Push for every church: who does what, and teach me my role (M-15)

**Kevin asked (through KAI):** push the who's-who and "teach me my role" to every church, after calls 10 and 11
passed them at Love City. Include the role playbooks and the member app's "Your role" card, plus whatever they
need to work at other churches. Hold CHIEF_FLOW and CHIEF_SERVING_SPOTS. Push role courses and the guidebook only
if they're required.

**Built:**
- Code defaults `owner` → `on`: `chief_whos_who.mode()`, `chief_whos_who.playbooks_mode()` (now read straight
  from the environment), `member_portal_playbook.mode()`. `conftest.py` keeps the suite at owner; each switch's
  own test pins that unset is on.
- The turn's WHO'S WHO block names `job_of` and `whose_job` only where job descriptions are on.
- `feature_switches.json`: a CHIEF_ROLE_PLAYBOOKS row; CHURCH_APP_PLAYBOOKS needs nothing else.
- The What's New entry is in the front-end PR, naming no switch.
- `docs/M-15-PUSH-LIST.md`: a Pushed section listing what went on, why, what didn't, and the rollback.

The "ask before opening a page" fix shipped first as #2248.
