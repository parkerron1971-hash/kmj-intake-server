---
title: Owner-only verbs set for later, the asker kept on the schedule, and a scheduled result goes to the asker (M-23 step 1, part 1)
date: 2026-12-09
agent: Claude Code (Claude Opus 5.5)
asked: "M-23 step 1 (Kevin said go, for every church). PR A: only the owner may schedule approve_draft; mark_invoice_paid, create_invoice, send_invoice; recall_conversation; delete_contact, delete_module_entry, forget, dismiss_draft; grant_standing_permission, plus anything you can't prove safe, and a mission that contains any of those. The same pattern as enroll_student. Also: a scheduled result goes to the asker, not to every seat. PR B: store who asked on the schedule row, refuse to schedule what that login can't do now, and at run time run as that login, or refuse when it's gone, its seat changed or the check can't be made."
status: waiting on Kevin
prs: ["kmj-intake-server (this PR, part 1)"]
migrations: []
left_undone:
  - "Part 2 (its own PR): a schedule made by anyone may hold only what that login can do now, and a run later is held to that login's own rights and areas, or refused when it's gone, its seat changed or the check can't be made. Then OWNER_ONLY_LATER can relax to whoever may do it."
  - "A scheduled outcome or reminder someone other than the owner set goes only to their phone and their own Chief activity. Someone with no phone notifications sees it only in their Chief activity."
  - "An announcement scheduled from the Text page keeps who scheduled it as scheduled_by, not _asked_by, so its outcome still goes to the owner. One line in chief_scheduler._asker would send it to the person who scheduled it."
decisions:
  - "OWNER_ONLY_LATER (chief_strategy_actions): enroll_student, approve_draft, dismiss_draft, create_invoice, send_invoice, mark_invoice_paid, void_invoice, delete_invoice, consume_balance, grant_balance, recall_conversation, delete_contact, delete_module_entry, forget, grant_standing_permission, and the verbs that run or release other actions as the owner: confirm_workflow_step, undo_last, submit_work_order, respond_work_order."
  - "A mission (start_mission, advance_mission) can't be undone, so it's the owner's to set for later. For anyone else the mission is read first (named by its id, readable, with no step on that list) so the refusal says why; its steps are read again when it runs."
  - "later_refusal is read when the schedule is made and again when it runs. A check that can't be made refuses."
  - "Anything that can't be undone (class C in action_registry: a text, a payment link, a mission, an errand) is the owner's to set for later, per Kevin's rule that such actions run on their own only on the owner's word (policy_engine, 2026-10-11). For anyone else it's refused when it's scheduled, and the scheduler names owner_scheduled to the safety check only for a row the owner asked for (or one with no asker, which the server made). An announcement scheduled from the Text page keeps its own path (practitioner_scheduled)."
  - "The login that asked is kept on the stored action (_asked_by), written by the server; a value arriving with the action is dropped, and so is _unattended. The verb never sees _asked_by. A row without one (made by the server itself, or before this) is the owner's, as before."
  - "The outcome goes to the asker: a push to their devices and a line in their own Chief activity. The business's shared notifications carry only the owner's own outcomes, failures included, as before. A reminder (notify_practitioner) set for later by someone other than the owner goes to them only; the owner's own reminder is unchanged. The audit row's payload names asked_by."
  - "Chief impact: one prompt line under scheduling says who gets the outcome and which actions only the owner sets for later."
  - "Turning on a standing permission is the owner's in chat too (standing_permissions._owner_grants): the owner signed in, or a run the owner set for later. Anyone else is told only the owner can let Chief send that kind on its own, and nothing changes. Turning one off is unchanged. The prompt's standing-permission line says so."
related: [2026-12-08-class-leads-reads.md]
---
Part 1 of who may set an action for later. A short list of actions (approvals, invoices and balances, a search of past
chats, deletes and forgetting, standing permissions, undo, releasing a paused automation, work orders and
enrollments, and a mission holding any of them) is the owner's to set for later; everyone else does them now. The
schedule keeps who asked, the rule is read again when it runs, and the outcome goes to that person. Part 2 holds
every later action to the asking login's own rights.
