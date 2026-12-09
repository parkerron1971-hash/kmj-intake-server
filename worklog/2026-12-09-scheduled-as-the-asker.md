---
title: A scheduled action runs as the person who set it, under the same seat, or not at all (M-23 step 1, part 2)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "PR B, the proper fix: store who asked on the schedule row, refuse to schedule what that login can't do now, and at run time run as that login (its token or its rights and areas), or refuse when it's gone, its seat changed or the check can't be made. Then the owner-only stopgap can relax to \"whoever may do it\"."
status: waiting on Kevin
prs: ["kmj-intake-server #2330 (part 1, merged as 4b3acda8)", "kmj-intake-server (this PR, part 2)"]
migrations: []
left_undone:
  - "Login tokens here are signed with a key the server doesn't hold, so a run later carries the login's rights and areas, not its own sign-in. The actions whose rule rests on the sign-in stay the owner's to set for later (OWNER_ONLY_LATER); each can move to whoever may do it once a run can carry the sign-in, or once its rule is also checked by the server."
decisions:
  - "Anything that can't be undone (class C) stays the owner's to set for later, as part 1 left it, an Admin included: Kevin's rule that such actions run on their own only on the owner's word (policy_engine, 2026-10-11) wins. setup_store and complete_strategy_track are class C, so they're the owner's, not on the owner-or-Admin list, and a test keeps that list free of class C."
  - "Kept beside who asked: their seat (role, areas, money tick), for anyone but the owner (chief_strategy_actions.SEAT). Written by the server; a seat sent with the action is dropped."
  - "When it's scheduled: no seat, or one that can't be read, schedules nothing. A login that only looks (viewer) sets only reads. Settings, goals and plans (OWNER_OR_ADMIN_LATER) are the owner's or an Admin's. A church login Chief can't place in its areas yet sets only reads. The areas check on the inner action stays as it was."
  - "When it runs (run_refusal): the seat is read again and has to be the same; gone, changed, unreadable, or never kept (a row from before this) doesn't run. Then the owner-only rule, the seat rule and the areas check, with the seat's areas now."
  - "It runs as them: the turn's login and their areas are set for the verb, the policy check is told who (user_id) and names no owner authority, so the engine's unattended class-C refusal holds for it. The owner's own run keeps no login, as before, so nothing reads it as the owner there in person (_owner_signed_in)."
  - "recall_conversation leaves OWNER_ONLY_LATER: run as the asker, it searches their own chats (_recall_whose). remember, save_draft and rewrite_draft join it: Chief's notes and the suggestions are the owner's."
  - "Chief impact: the scheduling prompt line says it runs as the person who set it and stops if their seat changes, and who sets what for later."
related: [2026-12-09-scheduled-for-later.md]
---
Part 2 of who may set an action for later: the schedule keeps the asker's seat, and the run happens as that person,
under the same seat, or not at all.
