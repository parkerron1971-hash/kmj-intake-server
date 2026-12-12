"""
action_registry.py — what each Chief action DOES, as data (S1.1 steps 1-2).

WHY THIS EXISTS
  `chief_of_staff.ACTION_HANDLERS` is a bare {verb: handler} dict. Nothing in
  it says whether a verb reads or writes, whether a write can be undone, or
  whether it reaches the outside world. Three things need that answer and each
  currently invents its own:

    - Chief autonomy — "may Chief do this without asking?" (the A/B/C
      reversibility model in docs/extensibility_and_autonomy.md §2.4)
    - An agent-facing MCP surface — "which verbs may an outside agent call?"
      (docs/future_architecture.md §3, and PERSONAL_AGENT_ARCHITECTURE.md §4's
      open-on-read / closed-on-write rule in the frontend repo)
    - `chief_action_reasoner.SAFE_REMAP_ACTIONS` — a hand-maintained subset
      that a comment merely *asks* to stay in sync with the registry

WHY IT IS NOT DERIVED FROM THE CODE
  Static analysis was tried and is not merely imperfect, it is confidently
  wrong in the worst places. A detector keyed on `"POST"/"PATCH"/"DELETE"` in
  the handler body reports `send_sms` as read-only (it delegates to
  `/sms/send`), and `draft_and_send` as a pure read (the verb sends email).
  Roughly 44% of verbs contain no local write yet a majority of those still
  have effects, because handlers delegate to routers, services and
  `asyncio.to_thread`. So every entry here is a HUMAN judgment with a written
  reason, and a wrong entry is a security bug, not a lint failure.

THE TWO AXES
  `effect` answers "what kind of thing is this?"

    read   — returns information, changes nothing. The set an agent-facing
             read-only surface may expose.
    ui     — a client-side directive (navigate, open a panel, start a timer).
             Touches no business data and is MEANINGLESS off the app surface:
             these are excluded from any agent surface rather than exposed.
    write  — changes state. Carries a `reversibility` (below).

  `reversibility` answers "if this write was wrong, what then?" — the A/B/C
  model from extensibility_and_autonomy.md §2.4, applied only to writes:

    A — cleanly undoable. Records, drafts, soft-deletes, deactivations.
        A wrong one is an edit away from right. Auto-eligible.
    B — recall window. Leaves the system but not instantly (a delayed send).
        Auto-eligible only with an explicit granted scope.
    C — irreversible or money-touching. Hard deletes, sends, payments, GL
        posts, anything that leaves a compliance trail. PROPOSAL-ONLY,
        FOREVER. Not a tuning knob.

WHAT CLASS C DOES AND DOES NOT MEAN
  It does NOT mean Chief cannot do the thing. It means Chief will not do it
  *unprompted*. A practitioner who says "send that invoice" has supplied the
  approval; `is_autonomy_eligible` only governs acting without being asked.
  So classing a verb C costs nothing on the explicit-request path and is the
  cheap, safe answer whenever money or the outside world is involved.

  Note the corollary for class B: §2.4 defines it as a send with a recall
  window, and this system has no delayed-send outbox — every send is
  immediate and final. So NOTHING is class B today. Each outbound verb below
  records that it becomes B on the day an outbox exists. Inventing a B now
  would hand out autonomy against a safety net that isn't there.

DEFAULT-DENY IS WHAT MAKES A PARTIAL REGISTRY SAFE
  All 149 verbs are classified. `UNCLASSIFIED` is empty and should stay that way,
  but it exists because "not decided yet" is a better entry than a guess.
  Every accessor below returns the *refusing* answer for a verb it does not
  know: not exposable, not autonomy-eligible, reversibility None. So an
  unclassified verb behaves exactly like a class-C one until somebody rules
  on it. Never add a fallback that guesses — an unknown verb must stay
  unknown.

KEEPING IT HONEST
  `__tests__/test_action_registry.py` asserts the registry and
  `ACTION_HANDLERS` describe the same verb set. A verb added to Chief without
  a classification (or an UNCLASSIFIED note) fails there instead of silently
  defaulting to denied and quietly not working. Same discipline as
  `vertical_registry.KNOWN_GAPS` + `test_vertical_registry.py`.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Set

# ── effect kinds ─────────────────────────────────────────────────────
READ = "read"
UI = "ui"
WRITE = "write"

EFFECTS = (READ, UI, WRITE)
REVERSIBILITY_CLASSES = ("A", "B", "C")


def _r(why: str, sensitive: bool = False) -> Dict[str, Any]:
    """A read. `sensitive=True` marks one that must NOT leave the app even
    though it changes nothing.

    Until this existed, `read` and `safe to hand an outside agent` were the
    same bit, and exposure was derived from effect alone. Donor giving
    records are where those two come apart: a church's giving history is
    among the most confidential data it holds — many churches restrict it
    from their own staff — and it is unambiguously a read.

    'Cannot break anything' and 'may be read by a third party' are different
    questions. This is the second one."""
    entry: Dict[str, Any] = {"effect": READ, "why": why}
    if sensitive:
        entry["sensitive"] = True
    return entry


def _ui(why: str) -> Dict[str, str]:
    return {"effect": UI, "why": why}


def _w(rev: str, why: str, bulk: bool = False) -> Dict[str, Any]:
    """A write. `bulk=True` marks a verb that acts on a whole set at once —
    those are never autonomy-eligible whatever their class, because the
    reversibility of one row says nothing about undoing forty of them."""
    entry: Dict[str, Any] = {"effect": WRITE, "reversibility": rev, "why": why}
    if bulk:
        entry["bulk"] = True
    return entry


# ─────────────────────────────────────────────────────────────────────
# REGISTRY — every entry verified against its handler, 2026-07-27.
# ─────────────────────────────────────────────────────────────────────

REGISTRY: Dict[str, Dict[str, Any]] = {
    'submit_work_order': {**_w('A', 'queues a durable build; each effect is separately authorized'), 'chief_only': True},
    'respond_work_order': {**_w('A', 'answers or resumes the exact reviewed build; approval is server-bound'), 'chief_only': True},
    "list_connected_agents": {**_r("owner-approved bot capabilities; private to Chief and owner", sensitive=True), "chief_only": True},
    "connected_agent_assignments": {**_r("delegated briefs and untrusted returned results; not shared between bots", sensitive=True), "chief_only": True},
    "delegate_to_agent": {**_w("A", "creates a cancellable brief; release is restricted by the owner's saved per-agent coordination permission"), "chief_only": True},
    "get_dashboard_layout": _r("reads only the signed-in person's dashboard and landing preferences", sensitive=True),
    "inspect_video": _r("reads private video projects and exact revision hashes", sensitive=True),
    "set_dashboard_focus": _w("A", "changes the signed-in person's featured dashboard page; clear restores the default"),
    "set_start_page": _w("A", "changes the signed-in person's opening page; clear restores Home"),
    "growth_report": _r("business-scoped growth metrics and saved growth records"),
    "save_growth_record": _w("A", "creates or revises one analytical growth record; no payment, posting or sending; archive is reversible"),

    # ── reads ────────────────────────────────────────────────────────
    # Verified: each fetches and formats, and reaches nothing that writes.
    "catch_up":            _r("summarizes recent activity from reads only"),
    "responsibility_status": _r("reads tenant-scoped work states and observed progress; no recovery or execution"),
    "acknowledge_follow_up": _w("C", "owner acknowledges an uncertain event result with a revision check; never retries effects"),
    "start_business_responsibility": _w("A", "creates a measurable assignment through the existing owner-requested assignment door; sends remain gated"),
    "open_case":           _w("A", "records a diagnosed problem and a forecast (one row, read-only measurement); sends, books and charges nothing; close_case undoes it"),
    "close_case":          _w("A", "marks a case solved or dropped; the row and its result stay on record"),
    "check_goals":         _r("computes goal progress from business settings + live data"),
    "contact_deep_dive":   _r("assembles one contact's history"),
    "inspect_module":      _r("checks a built module against the renderer's contract; "
                              "reads one custom_modules row, writes nothing"),
    "summarize_module":    _r("counts and totals a module's own rows; arithmetic "
                              "over data the caller can already read row by row"),
    "list_availability":   _r("reads the availability configuration"),
    "rehearse_booking_plan": _r("checks proposed new bookings against this business's current schedule; no writes or reservations"),
    "list_module_entries": _r("lists rows of a custom module"),
    "list_offerings":      _r("lists offerings"),
    "list_products":       _r("lists products"),
    "list_projects":       _r("lists projects"),
    "list_tasks":          _r("lists open tasks by when they are due"),
    "list_scheduled":      _r("reads queued chief_scheduled_actions"),
    "offering_readiness":  _r("offering_profiles.business_readiness — pure report"),
    "recall_conversation": _r("searches prior conversation"),
    "review_memories": {**_r("reads the business's own notes checked for tidying: which a reply carries, which "
                             "look alike or may disagree, which are unused; changes nothing", sensitive=True),
                        "chief_only": True},
    "team_conversations": {**_r("the owner reads what the team's other logins asked Chief and what Chief said and "
                                "did, each conversation named; the owner's own login only", sensitive=True),
                           "chief_only": True},
    # GUIDES, never narrates: returns a filter + a count and sends the
    # reader to the rows. Chief is deliberately given no row contents,
    # so it cannot summarise the ledger any more than the navigator can.
    # SENSITIVE, so it never reaches the MCP agent surface. Read-ness
    # asks "can this break anything"; sensitivity asks "may a third party
    # see it" — and this is the record of who did what to which client.
    # It is also the one surface now behind step-up authentication for
    # signed-in humans, and a long-lived agent token must not be the way
    # around that.
    "search_ledger":       _r("turns a question into a FILTER over the action "
                              "ledger and points at the rows. Returns counts, "
                              "never row contents", sensitive=True),
    "show_revenue":        _r("reads revenue figures"),
    "close_view":          _ui("dismisses the on-screen data view the practitioner asked to close"),
    "propose_mission":        _w("A", "drafts a multi-step plan row; executes NOTHING — "
                                 "start_mission is the practitioner's yes, and deleting "
                                 "the draft undoes it completely"),
    "start_mission":          _w("C", "releases execution of an approved plan. Each step "
                                 "still dispatches through _execute_actions (the class-C "
                                 "gate applies per step) and class-C steps pause for "
                                 "explicit approval — but the verb that sets other verbs "
                                 "in motion is classified by what it can set in motion"),
    "advance_mission":        _w("C", "lifts the gate on a paused consequential step — this "
                                 "IS the practitioner's approval of that step, so it "
                                 "carries the step's own class"),
    "abandon_mission":        _w("A", "flips an open mission to abandoned; steps already "
                                 "run stay run, nothing new executes"),
    "create_assignment":      _w("A", "one chief_assignments row: an outcome, a measurable "
                                 "target and a deadline for the standing agent to work. "
                                 "Executes nothing itself; stop_assignment undoes it "
                                 "completely, and moves the agent makes toward it each "
                                 "go through the door under their own class"),
    "stop_assignment":        _w("A", "flips an open assignment to stopped; moves already "
                                 "made stay made, nothing new happens"),
    "confirm_workflow_step":  _w("C", "releases an automation step that paused for the owner's OK; "
                                 "the step it releases may send, charge or book, so the verb "
                                 "carries that step's worst class. The owner's tap on the pause "
                                 "notification, or their words in chat, is the approval"),
    "grant_standing_permission":  _w("C", "lets Chief run one KIND of class-C proposal on its own "
                                     "after a recall window — the verb that releases future sends "
                                     "is classified by what it can set in motion; the practitioner's "
                                     "own words are the approval"),
    "revoke_standing_permission": _w("A", "removes one standing permission; every later send waits "
                                     "for a tap again, nothing already sent changes"),
    "assignment_status":   _r("reads open and recent assignments with progress and the "
                              "moves log — operational state, same class as mission_status"),
    "mission_status":      _r("reads open missions with per-step status — operational "
                              "state, same class as list_scheduled"),
    "show_view":           _r("fetches a bounded read-only list (invoices / contacts / "
                              "sessions / products) under the caller's own JWT and returns "
                              "it as typed rows for an in-chat table card; RLS is the gate, "
                              "the handler adds no reach of its own"),
    "show_plan":          _ui("draws an action plan Chief itself authored onto the "
                              "practitioner's screen. UI, not read: it fetches nothing "
                              "and returns only what the model supplied, so an outside "
                              "agent calling it would be pushing a card at someone "
                              "rather than reading anything. Stamped authored:'chief' "
                              "so the surface can say whose words they are"),
    "show_readout":       _ui("draws several show_view blocks as one artifact. UI, "
                              "not read: every block IS a show_view call, so it can "
                              "expose nothing that verb would not, and the composed "
                              "card is a drawing instruction for the app's own screen"),
    "site_health":         _r("reads site + booking config and reports"),
    "what_undo":           _r("reports what undo_last WOULD reverse. Pure read — undo is "
                              "frightening in proportion to how vague it is"),
    "check_balance":       _r("reads the customer_balances view — what a client has "
                              "prepaid and not yet consumed"),
    "unbilled_time":       _r("totals unbilled time_entries — hours worked and not yet "
                              "charged, for one client or the whole firm"),
    "campaign_status":     _r("campaigns + send progress from the campaign_sends ledger; "
                              "replies/bookings surfaced as activity, not attribution"),
    "list_expenses":       _r("lists business_expenses rows with an honest total; same "
                              "financial class as show_revenue, which is already exposed"),
    "check_inventory":     _r("stock levels + low-stock list for store products, computed "
                              "from offerings.inventory_qty and the settings thresholds. "
                              "Fetches and formats; reaches nothing that writes. Same "
                              "operational class as list_offerings/list_products"),
    # SENSITIVE. Reads, and they change nothing — but a congregation's giving
    # history is among the most confidential data a church holds. Many
    # churches deliberately keep it from their own staff, and Chief's own
    # ministry reminder is that "giving is access-isolated, not
    # transactional". It does not go on an agent surface.
    "giving_statement":    _r("one donor's annual contribution statement (IRS Pub 1771 "
                              "shape). Computes from paid gifts; persists nothing",
                              sensitive=True),
    "giving_statements_run": _r("every donor's giving totals for a tax year — the January "
                                "mailing list. Read-only", sensitive=True),
    # A church's people, read-only (Subsplash exit step 1): first-time
    # guests nobody has reached, who is drifting from their group, and
    # in-person/online attendance. Names, dates and counts from attendance
    # and groups; the same class as contact_deep_dive and list_projects.
    # Its `care` part (care inbox + children's check-in, counts only) is
    # refused unless the chat's signed-in user is the owner or a manager,
    # so an outside caller, which has no turn user, never gets it.
    "church_people":       _r("first-time guests, group drift and attendance from "
                              "church_reads; care counts gated to owner/manager; "
                              "the role library (titles, jobs, who holds them, "
                              "the chain; leaders' names only) from church_roles; "
                              "shepherding (who shepherds whom, drifting, not "
                              "reached) gated to owner/manager. Writes nothing"),
    # The owner asks Chief for a role ("add a Church Mother role"). It is
    # saved as a DRAFT: routing ignores drafts, so it hands nobody anything
    # until the owner saves it on Leaders & roles; discarding it deletes it.
    "draft_church_role":   _w("A", "creates one draft role in church_role_defs; "
                                   "inert until the owner saves it; discard deletes it"),
    # The owner asks Chief to move families between shepherds ("give both
    # Johnsons to Pastor Andre"). The moves wait in the shepherding
    # proposal: nothing is reassigned and no shepherd is emailed until the
    # office approves it on Shepherding; discarding the proposal drops them.
    "draft_shepherd_moves": _w("A", "writes moves into church_shepherd_drafts; inert "
                                    "until the office approves on Shepherding; discard drops them"),

    # ── UI directives ────────────────────────────────────────────────
    # Verified: pass-throughs the frontend acts on. No persistence.
    # Deliberately NOT exposable — an off-app caller has no UI to drive.
    "navigate":         _ui("tells the app which tab to open"),
    "open_calendar":    _ui("opens the calendar panel"),
    "open_documents":   _ui("opens the documents panel"),
    "set_chat_window":  _ui("opens/closes the chat window; voice keep-alive"),
    "start_design_session": _ui("opens the Design Coach from the chat; the Coach "
                                "saves to the dossier through its own door"),
    "show_blueprint":   _ui("shows the blueprint card; the build starts on the "
                            "practitioner's tap, never on this verb"),
    "set_timer":        _ui("returns timer metadata; timerManager runs it client-side"),

    # ── writes, class A ──────────────────────────────────────────────
    # The first 26 adopt chief_action_reasoner.SAFE_REMAP_ACTIONS, whose
    # own contract is "reversible + non-sending + non-financial". That is
    # a documented prior judgment; re-deriving it would only risk
    # disagreeing with the code that already relies on it.
    "create_contact":                _w("A", "creates an editable contact row"),
    "update_contact":                _w("A", "edits a contact; prior values re-enterable"),
    "update_contact_status":         _w("A", "sets a status field"),
    "create_note":                   _w("A", "creates a note"),
    "create_task":                   _w("A", "creates a task"),
    "delete_task":                   _w("A", "removes a task Chief created within the undo window; "
                                            "the inverse of create_task, refused for done or old tasks"),
    "complete_task":                 _w("A", "flips a task's done flag; re-openable"),
    "create_goal":                   _w("A", "creates a goal"),
    "add_reminder":                  _w("A", "creates a reminder"),
    "capture_idea":                  _w("A", "stores an idea"),
    "log_activity":                  _w("A", "appends an activity row"),
    "create_session":                _w("A", "inserts a /sessions row; verified to send nothing"),
    "update_session":                _w("A", "edits a session row"),
    "create_project":                _w("A", "creates a project"),
    "update_project":                _w("A", "edits a project"),
    # On an event at a church that asks its serving teams (chief_event_volunteers, docs/EVENT_VOLUNTEERS.md S5),
    # either may also file the event's ask to the serving teams (event_volunteers.ask, as the signed-in login:
    # taken back while it waits, and an ask that goes straight on comes off Who serves when) and put a gallery
    # picture on as its flyer (taken off on the event's page). Still A: both are undone in the app, and neither
    # runs unseen: the first send saves nothing and shows what saving does, the second needs the person's yes,
    # and neither runs unattended, from an outside agent or on a tainted turn.
    "create_module_entry":           _w("A", "creates a module row; on an event, may also file its ask to the "
                                             "serving teams and put a gallery picture on as its flyer, shown first"),
    "update_module_entry":           _w("A", "edits a module row; on an event, may also file its ask to the "
                                             "serving teams and put a gallery picture on as its flyer, shown first"),
    "ensure_module":                 _w("A", "creates a module if absent"),
    # Class A: a form is INERT until the practitioner embeds it, and the
    # off switch (is_active) is part of update. Nothing is sent, nothing
    # reaches a client, and submissions already captured live in events +
    # contacts and survive any edit to the form that collected them.
    "create_client_form":            _w("A", "writes ONE intake_forms row — a public "
                                             "questionnaire that captures nothing until it "
                                             "is embedded, and deactivates in one edit"),
    "update_client_form":            _w("A", "edits one intake_forms row the business owns: "
                                             "name, questions, thank-you message, module "
                                             "wiring, on/off. Captured submissions untouched"),
    "list_client_forms":             _r("lists the business's own forms with a submission tally"),
    # Class A because it is ADDITIVE ONLY — a field can be removed again
    # and no data is touched. The verb deliberately cannot rename, retype
    # or delete a field: those do not destroy module_entries.data (it is
    # jsonb and keeps every key) but they make a value INVISIBLE with no
    # way for the practitioner to see that it is still there, which is
    # not reversible in any sense that matters.
    "add_module_field":              _w("A", "adds one field to an existing "
                                             "module schema; additive only"),
    "create_offering":               _w("A", "creates an offering"),
    "update_offering":               _w("A", "edits an offering"),
    "draft_email":                   _w("A", "queues a draft to /agent_queue — approval still required to send"),
    "draft_nurture":                 _w("A", "queues a check-in draft; not sent"),
    "set_business_policy":           _w("A", "records a policy value"),
    "add_faq":                       _w("A", "adds an FAQ entry"),
    "remember":                      _w("A", "writes a chief_memories row; deactivatable via forget"),
    "add_testimonial":               _w("A", "adds a testimonial"),
    "update_business_profile_field": _w("A", "sets one profile field"),

    # Workspace composer, phase one. All three write the same
    # business_profiles row (archetype + validated layout + terminology)
    # and nothing else — no send, no money, no outside world. Switching
    # back is one further call, and the layout is rebuilt from a static
    # preset rather than being edited in place, so a wrong choice is a
    # tap away from right. Class A on those grounds.
    "choose_workspace":    _w("A", "classifies the business and stores the matching layout "
                                   "preset; re-runnable, and switch_workspace reverses it"),
    "switch_layout":       _w("A", "opens the workspace on a different layout of the same archetype; marks the choice user_override so the picker never overrules it, and switch_layout reverses it"),
    "switch_workspace":    _w("A", "swaps the stored archetype for another of the five "
                                   "presets; the previous one is a call away, and every "
                                   "user_override terminology row is carried across"),
    "rename_term":         _w("A", "sets what the practitioner calls one noun and stamps the "
                                   "row user_override; passing null restores the preset word"),

    # Verified individually beyond the adopted set.
    "forget":               _w("A", "deactivates a memory (is_active flip), does not delete"),
    "delete_module_entry":  _w("A", "SOFT delete — flips status to 'deleted', row survives"),
    "analyze_trends":       _w("A", "runs the insight engine now; writes insight memories + an "
                                    "activity row, both deactivatable. Note: invokes the model, "
                                    "so it is a spend vector on any metered surface"),

    # Reads that compute rather than fetch. They persist nothing, so an
    # agent surface may call them — but each spends model tokens, which is
    # why the note says so out loud.
    "propose_brand_kit_from_context": _r("generates a brand-kit proposal and returns it; the "
                                         "docstring is explicit that it does NOT save. Model spend"),
    "propose_voice_rule":            _r("returns a proposed rule; 'We do NOT store the rule here' "
                                        "— the frontend calls add_voice_rule on accept"),
    "list_bookkeeping_proposals":    _r("lists existing proposal rows"),

    # ── writes, class A (continued) ──────────────────────────────────
    "accept_module_spec":     _w("A", "materializes a draft spec into a custom_modules row; "
                                      "idempotent, and the module can be archived after"),
    "add_block_range":        _w("A", "blocks a date range; remove_block_range is the exact undo"),
    "remove_block_range":     _w("A", "removes a block; add_block_range restores it"),
    "add_voice_rule":         _w("A", "adds a voice rule; remove_voice_rule is the undo"),
    "remove_voice_rule":      _w("A", "removes a voice rule; add_voice_rule restores it"),
    "update_voice_style":     _w("A", "edits voice style fields"),
    "update_voice_sample":    _w("A", "edits a voice sample"),
    "update_voice_profile":   _w("A", "merges free-text fields into businesses.voice_profile"),
    "advance_phase":          _w("A", "moves a strategy track's phase pointer; re-settable"),
    "advance_business_phase": _w("A", "moves a business track's phase pointer; re-settable"),
    "archive_offering":       _w("A", "SOFT delete — is_active=false + archived_at, and existing "
                                      "references keep working off denormalized fields"),
    "dismiss_draft":          _w("A", "flips a queued draft's status to dismissed; the row survives"),
    # DESCRIPTION CORRECTED. This said "still a draft, still unsent" and
    # the handler approves AND SENDS in the same turn (_do_approve_one).
    # The prompt was honest about it; this file, which is the default-deny
    # classification surface, was the drifted artifact — and a verb whose
    # registry entry understates its blast radius is the wrong one to be
    # wrong about. save_draft below is the one that genuinely does not send.
    "edit_draft":             _w("A", "replaces a queued draft's body and then APPROVES it — "
                                      "sends when the row has a recipient"),
    "save_draft":             _w("A", "replaces a queued draft's body and leaves it a draft; "
                                      "nothing is approved and nothing leaves the system"),
    "rewrite_draft":          _w("A", "regenerates a queued draft's body; still unsent"),
    "bulk_dismiss":           _w("A", "flips status to dismissed across a filtered set; each row "
                                      "survives, but forty at once is not one undo", bulk=True),
    "cancel_scheduled":       _w("A", "cancels a queued scheduled action; schedule_action re-adds it"),
    "cancel_booking":         _w("A", "cancels an appointment. Verified it sends NO client email — "
                                      "only create_booking does. §2.4 lists scheduling as class A. "
                                      "Worth noting separately that a silently-cancelled client "
                                      "appointment is a product question, not a classification one"),
    "reschedule_booking":     _w("A", "moves an appointment; sends nothing, same as cancel"),
    "inspect_course": _r("owner-scoped course and lesson content; includes private answer keys"),
    "save_course_content": _w("A", "atomically authors course lessons, workbooks, quizzes and live details; published course edits are student-visible"),
    "save_lesson_slides": _w("A", "saves one lesson's slide deck (replaces it); published-course slides are student-visible and show on a presenting TV"),
    "create_course":          _w("A", "atomically creates a draft course and complete lessons"),
    "create_growth_objective": _w("A", "materializes an objective plus its modules/workflows/"
                                       "milestones — a lot of rows, all ordinary records"),
    "enroll_student":         _w("A", "inserts an academy_enrollments row"),
    "mark_reply_read":        _w("A", "flips email_replies.read; re-markable"),
    "mark_sms_read":          _w("A", "flips sms_messages.read; re-markable"),
    # Texting setup. Both are configuration — no message leaves, no client
    # is contacted, and each verb reports the state it changed FROM so the
    # practitioner can put it back.
    "set_sms_keyword":        _w("A", "claims or rewrites ONE sms_keywords row — the "
                                      "word a client texts to reach this business. "
                                      "Re-claimable; existing bindings survive a change"),
    "set_sms_alerts":         _w("A", "flips businesses.settings.sms_alerts "
                                      "{confirmations, reminders}. A toggle, and the only "
                                      "writer of a key sms_alerts has always read"),
    "sms_status":             _r("keyword, provider readiness, alert switches, the "
                                 "business's own number and an opt-out tally; writes nothing"),
    "email_setup_status":     _r("sending identity (own domain vs platform), DNS/verify "
                                 "state incl. drift, connected inbox + sync freshness, last "
                                 "test; names the next setup step. Writes nothing"),
    # Dedicated numbers (2026-09-02). Buying a line is a recurring charge
    # on the platform's carrier bill and a number clients start texting.
    "provision_sms_number":   _w("C", "buys a phone number on the platform's carrier account "
                                      "and attaches it to the sender pool — a monthly cost and "
                                      "a line the outside world starts using. Money-touching"),
    "release_sms_number":     _w("C", "hands a number back: texts to it stop reaching the "
                                      "practitioner at once, and after the 14-day window the "
                                      "sweep releases it from the account for good"),
    "restore_sms_number":     _w("A", "flips a releasing sms_numbers row back to active inside "
                                      "its window — the undo for release_sms_number"),
    "notify_practitioner":    _w("A", "in-app notification + push to the OWNER. It does leave the "
                                      "device, but never reaches a client, so it is not the "
                                      "client-facing send class B exists for"),
    "generate_image":         _w("C", "pays for image generation and saves a private original; explicit requests only"),
    "design_flyer":           _w("C", "pays for a planned, checked flyer (up to two image renders) and saves a private original; explicit requests only"),
    "study_website":          _w("A", "screenshots a public website at phone and desktop width, reads its design with a vision model, and saves the lessons to this business's site design notes (discovery dossier); no publishing, no site change"),
    "capture_website_references": _w("A", "captures a public website and logo into the authenticated business private image gallery; no publishing or paid generation"),
    "find_images":            _r("reads the authenticated business image gallery", sensitive=True),
    "plan_content":           _w("A", "adds a planned post to settings.content_calendar"),
    "learn_business": _w("A", "saves private business operating knowledge with source evidence"),
    "create_video": _w("A", "creates a private editable video project and scene plan"),
    "revise_video": _w("A", "saves a new private video revision without replacing earlier work"),
    "render_video": _w("C", "consumes rendering and narration resources for an explicitly approved revision; never publishes"),
    "recall_business_knowledge": _r("reads the current business's private operating profile"),
    "correct_business_knowledge": _w("A", "versions an owner correction to private operating knowledge"),
    "capture_business_knowledge": _w("A", "immediately saves quoted owner answers and labels tentative plans"),
    "adopt_business_rule": _w("A", "saves a do/don't the owner said or approved to the business's private rules; removable"),
    "remove_business_rule": _w("A", "removes one of the owner's rules at the owner's request"),
    "propose_business_from_idea": _w("A", "lays a whole business out from an idea: the map row "
                                          "(status=blueprint, never accepted) plus module and "
                                          "offering DRAFTS — nothing live until each card is accepted"),
    "propose_module_from_intake": _w("A", "writes ModuleSpec DRAFTS that accept_module_spec later "
                                          "materializes — the draft itself changes nothing live"),
    "record_edit_pattern":    _w("A", "silent observation row in edit_observations"),
    "reject_bookkeeping_proposal": _w("A", "the module's own docstring: 'Rejecting is inert'"),
    "reject_module_spec":     _w("A", "marks a draft spec rejected; nothing was live yet"),
    "remove_testimonial":     _w("A", "removes one entry from the testimonials array; re-addable"),
    "restore_previous_site":  _w("A", "the undo verb itself — swaps the live site back to the "
                                      "previous compose. Docstring: 'no external effects, fully "
                                      "reversible (the swap is symmetric)'"),
    "run_agent":              _w("A", "dispatches an agent whose output lands in /agent_queue as a "
                                      "DRAFT. Verified: it writes queue rows, it does not send. "
                                      "Sending is approve_draft, which is class C"),
    "generate_briefing":      _w("A", "delegates to run_agent('briefing') — inherits its class"),
    "generate_insights":      _w("A", "runs the insight engine; writes insight memories, which "
                                      "forget deactivates. Model spend"),
    "review_books":           _w("A", "writes bookkeeping PROPOSALS only — inert until approved"),
    # Kevin, 2026-10-30: Chief reconciles on request and he checks after.
    # The same matcher the bank sync runs unattended, plus clear own-account
    # transfers and 'nothing to match' for non-Stripe deposits; every row's
    # before-values are recorded and undo_reconcile_books puts the batch back.
    "reconcile_books":        _w("A", "settles bank rows only where the answer is clear (a Stripe payout or "
                                      "sent transfer that matches, a move between the business's own "
                                      "accounts, a deposit that can't be a payout); records each row's "
                                      "before-values, and undo_reconcile_books restores them", bulk=True),
    "undo_reconcile_books":   _w("A", "puts back exactly the rows one recorded reconcile batch changed, from "
                                      "their before-values, skipping any row changed since"),
    # Kevin, 2026-10-31: "place in expense and revenue": the To review queue,
    # filed in one batch the owner confirmed, one undo.
    "bank_to_file": {**_r("reads the bank rows waiting for an answer, grouped by payee; bank rows never leave "
                          "the app", sensitive=True), "chief_only": True},
    "file_bank_rows": {**_w("A", "files the waiting bank rows the owner confirmed (income, owner money, transfer, "
                                 "an expense bucket, or personal, with an optional label), each guarded on its "
                                 "values from before; undo_file_bank_rows puts the batch back", bulk=True),
                       "chief_only": True},
    "undo_file_bank_rows": {**_w("A", "puts back exactly the rows one filing batch answered, skipping any answered "
                                      "since"), "chief_only": True},
    # Kevin, 2026-10-31: his own expense categories, Chief's suggestions of
    # where a payment goes, and remembering it for next time.
    "expense_categories": {**_r("reads the business's own expense categories with this year's totals, the labels in "
                                "use and the every-time rules; bank figures never leave the app", sensitive=True),
                           "chief_only": True},
    "set_expense_category": {**_w("A", "makes, renames or merges an expense category; a rename or merge moves its "
                                       "rows and rules in one batch that undo_category_change puts back"),
                             "chief_only": True},
    "save_category_rule": {**_w("A", "remembers where a payee's payments go: a rule that files its next payments; "
                                     "undo_category_change forgets it"), "chief_only": True},
    "undo_category_change": {**_w("A", "puts back one change to the categories or rules, skipping rows changed since"),
                             "chief_only": True},
    # Kevin, 2026-11-01: the business's own names for the lines of its books
    # (a church starts with church names), and lines of its own.
    "set_expense_line": {**_w("A", "renames one of the lines spending rolls up to, adds a line of the business's own "
                                   "(it counts as one of the five in the books), or removes an added one; "
                                   "undo_category_change puts it back"), "chief_only": True},
    # Kevin, 2026-10-31: the Sunday match, gifts recorded by person to the
    # deposits that carried them; Chief does it, matches what a person says,
    # or verifies; the database refuses a duplicate.
    # Kevin, 2026-11-01: "it doesn't see the bill tab": Chief reads the Bills tab.
    "bills": {**_r("reads the Bills tab: bills owed, overdue and due soon, the recurring ones and the total owed; "
                   "never leaves the app", sensitive=True), "chief_only": True},
    # Bills step 3: Chief adds a bill the owner asks for (a recurring one starts at its next due date).
    "add_bill": {**_w("A", "adds a bill the owner asked for (one-time or recurring) under a saved category or line; "
                           "remove_bill takes it out"), "chief_only": True},
    "remove_bill": {**_w("A", "removes a bill still owed and never matched (and a recurring one's owed copies); "
                              "paid bills stay"), "chief_only": True},
    # Kevin, 2026-11-01: "give chief the ability to make adjustment and help the churches make
    # adjustments like these": a church's duties (chief_duties). Each needs the signed-in person
    # (an owner or an admin moves one), so Chief's alone: an outside agent carries no turn.
    # Church email (chief_church_mail, Kevin 2026-11-11/13): a church's own @domain addresses. Each needs
    # the signed-in person (the pastor or an Admin gives them out), so Chief's alone.
    "church_email": {**_r("reads the church's own email addresses and who each reaches now (names; for the "
                          "pastor or an Admin, forward addresses and who has none yet); never a message",
                          sensitive=True), "chief_only": True},
    "give_church_email": {**_w("C", "makes or re-points one church address (church_mailboxes) and may email the "
                               "person a note naming it; take_back_church_email turns it off"), "chief_only": True},
    "take_back_church_email": {**_w("A", "turns one church address off (its mail goes to the office box, its "
                                    "history is kept); give_church_email makes it again"), "chief_only": True},
    "switch_on_church_mail": {**_w("C", "turns on receiving for the church's verified domain at Resend and asks it "
                                   "to check the MX record; mail only moves when the owner changes the MX at the "
                                   "DNS host, and putting the old MX back moves it back"), "chief_only": True},
    "move_in_status": {**_r("reads a new church's move: the eleven things it hands in, where each stands, what "
                            "each still needs and what its people typed (names, emails, numbers); the signed-in "
                            "person's own room, so Chief's alone", sensitive=True), "chief_only": True},
    "fill_move_in": {**_w("A", "saves what someone at the church said into one move-in item as a draft, through "
                          "the room's own cleaning and write; never hands it in; undo_move_in_fill puts the "
                          "item's lines back"), "chief_only": True},
    "undo_move_in_fill": {**_w("A", "puts one move-in item's lines back the way they were before the last "
                               "fill; a draft either way"), "chief_only": True},
    # Church assignments (chief_church_assignments, PR D): whoever is over people hands them work through
    # Chief, by the same functions the routes use. Each needs the signed-in person, so Chief's alone.
    "people_under": {**_r("reads who is under the signed-in person at a church, with their assignments in counts and "
                          "what's stuck; staff and leaders by name", sensitive=True), "chief_only": True},
    "assignments_of": {**_r("reads one person's church assignments (theirs, or someone they're over): due, done when, "
                            "stuck, who gave it", sensitive=True), "chief_only": True},
    "one_on_one": {**_r("reads a one-on-one with someone the signed-in person is over: finished, stuck, late, next, "
                        "this week's jobs", sensitive=True), "chief_only": True},
    "give_assignment": {**_w("A", "hands one assignment to someone the signed-in person is over (or to themselves) "
                                  "through church_assignments.give; taken back with take_back_assignment or "
                                  "from the board"), "chief_only": True},
    "start_first_assignment": {**_w("A", "makes the missing items of someone's first assignment through "
                                         "church_startup.start, once per item"), "chief_only": True},
    "mark_assignment": {**_w("A", "marks one assignment done or not done (theirs, or someone's they're over); "
                                  "the other value puts it back"), "chief_only": True},
    "mark_stuck": {**_w("A", "marks one assignment stuck with a note, or not stuck, by the sent-up rules "
                             "(church_assignments.change)"), "chief_only": True},
    "send_up_assignment": {**_w("A", "sends a stuck assignment of someone under them up to whoever is over the "
                                     "signed-in person (church_assignments.raise_up); not stuck clears it"),
                           "chief_only": True},
    # C, not A: it removes the task for good (a hard delete, its stuck note and what was done on it too), so
    # it runs when someone asks and never on Chief's own idea; undo never reaches it (action_inverse).
    "take_back_assignment": {**_w("C", "takes one church assignment back through church_assignments.take_back "
                                       "(the board's own Take it back, by its rules): the task is removed for "
                                       "good; giving it again makes a new one"), "chief_only": True},
    "set_my_day": {**_w("A", "picks the day a login's weekly job falls on (church_assignments.pick_day); none "
                             "puts it back"), "chief_only": True},
    "send_handover": {**_w("C", "sends one of the church's leaders something for their area "
                                "(church_handovers.send): an email within the hour, no recall"), "chief_only": True},
    # The leaders schedule (chief_church_schedule, step 5): who is away, asking for time away and answering, things
    # that repeat, and the volunteers' week, by the same functions the pages use (church_schedule, _limits,
    # _repeats, church_week). Each needs the signed-in login (who may read a reason or say yes is the engine's), so
    # Chief's alone.
    "who_is_away": {**_r("reads who is away at a church on a day or a range (the leaders and the office: names, "
                         "days, who covers, things that repeat, asks still waiting that this login may see; a reason, "
                         "a note or what a thing that repeats is only where church_schedule lets it)",
                         sensitive=True), "chief_only": True},
    "time_off_asks": {**_r("reads the asks for time away waiting for the signed-in login's yes, its own, or (the owner "
                           "and whoever oversees the office) every one, through church_schedule.shape",
                           sensitive=True), "chief_only": True},
    "check_dates": {**_r("reads, for a few candidate days, who on a church's leaders schedule can't come (names and "
                         "why: away, waiting, something that repeats); sets nothing", sensitive=True),
                    "chief_only": True},
    # An event's volunteers (chief_event_volunteers, docs/EVENT_VOLUNTEERS.md S5): how full one event is, through
    # the office's own picture (event_volunteers.picture, its name rules), as the signed-in login, so Chief's alone.
    "event_volunteers": {**_r("reads how full one event is: the serving teams' spots (open, asked, yes) and its own "
                              "roles, the ask's state and its note; names only where the picture lets this login "
                              "read them", sensitive=True), "chief_only": True},
    # The one Sunday hub (chief_sunday_hub, M-7): its summary, Sunday setup's team list and parts, and the
    # pastor's live-changes mark, as the signed-in login (the hub decides who may), so Chief's alone. A part and
    # the mark are A: no note goes to anyone, and each undo is the same route back.
    "this_sunday": {**_r("reads This Sunday, step by step, for one service through the hub's own summary: the plan, songs, screens, who's serving, the stream, what comes after; the offering only where the giving gate lets this login see it", sensitive=True), "chief_only": True},
    "sunday_roles": {**_r("reads who holds which Sunday role by the hub's own rule (each office login's standing, each Sunday team member's parts, each Sunday team's leaders), for whoever sets Sunday up", sensitive=True),
                     "chief_only": True},
    "give_sunday_role": {**_w("A", "gives a Sunday team part (planner, worship leader, booth or media) to someone already on the Sunday team through Sunday setup's own change; no note; take_back_sunday_role is the exact undo"),
                         "chief_only": True},
    "take_back_sunday_role": {**_w("A", "takes one Sunday team part off someone through Sunday setup's own change, never their last part; no note; give_sunday_role is the exact undo"), "chief_only": True},
    "open_sunday_live_changes": {**_w("A", "opens (or closes) one Sunday for live changes through the hub's own route, the owner and Admin seats only: media & tech may change its items and notes until that Sunday is over; no note; the same verb the other way is the undo"), "chief_only": True},
    # Serving spots (chief_serving_spots): the serving page's own board, ask, offer, take back and fill, as the
    # signed-in login (its own gates decide who schedules which team), so Chief's alone. C: an ask reaches a
    # volunteer on the next send (every 15 minutes) and can't be recalled once it has.
    "serving_spot": {**_r("reads one service's serving spots for a place (open, asked, said yes) and who on the "
                          "team could take one, best first, for whoever may schedule that team; volunteers by name",
                          sensitive=True), "chief_only": True},
    "ask_to_serve": {**_w("C", "asks one person on a serving team to take a spot at one service through the serving "
                               "page's own ask (on the team, not away, not on another spot then, a yes never "
                               "overwritten); they get it on the next send and it stays asked until they answer. For the "
                               "person asking: put on with their own yes when they schedule that team (no ask "
                               "goes out), else that team's leader or scheduler is asked to add them"),
                     "chief_only": True},
    "offer_serving_spot": {**_w("C", "offers one spot at one service to everyone on its team who is trained and "
                                     "free, through the serving page's own offer; the first yes takes it"),
                           "chief_only": True},
    "take_back_serving_ask": {**_w("C", "takes back an ask or an offer for a serving spot that nobody said yes to "
                                        "(or a fill's asks not yet sent) through the serving page's own take back; "
                                        "one already sent may have been seen"), "chief_only": True},
    "fill_serving_spots": {**_w("C", "asks people for every open serving spot over the coming weeks, fairly (trained, "
                                     "free, not away, under their Sundays a month), through the serving page's own "
                                     "fill; taken back with take_back_serving_ask until they go out", bulk=True),
                           "chief_only": True},
    "add_to_serving_team": {**_w("C", "puts one of the church's people on a serving place's team (trained or "
                                      "learning) through the serving page's own save, keeping everyone already "
                                      "there; they hear that team's news from then on, nobody is asked to serve, "
                                      "and taking them off is the page's (Chief has no verb for it)"),
                            "chief_only": True},
    # A group's leaders (chief_group_leads, M-8): the leaders page's own GET and save and Leaders & roles'
    # Everyone who leads, as the signed-in login (the page decides who may), so Chief's alone. Naming a lead or a
    # co-leader is C: the page sends them "You now lead Parking Team" at once, and a note can't be recalled.
    # Who a group answers to is A: no note, and undo puts back who it was.
    "everyone_who_leads": {**_r("reads Leaders & roles' Everyone who leads: every role holder and group leader, who each answers to, and the groups with no leader; for a manager seat and up; leaders by name", sensitive=True),
                           "chief_only": True},
    # Who does what at a church (chief_whos_who, M-15): the assembled who's who, filtered for the login before
    # Chief sees it (a Member login gets who leads what, never another person's office duties). Chief's alone.
    "whos_who": {**_r("reads the church's who's who: who leads or does something, what someone does, what the asker is responsible for and who they answer to, who to go to, and with playbook a role's plain-word playbook; names, titles and duty labels only, never contact details, care, giving or kids' details", sensitive=True), "chief_only": True},
    # The guidebook (chief_guidebook, M-15): one chapter or section, walled by the screens' own `sees` before Chief
    # sees it. Chief's alone.
    "guidebook": {**_r("reads one chapter or section of the church's guidebook (the Help Center's book): what a part of the system is, who uses it, the how-tos, what Chief can and can't do there, off-limits; no people's details", sensitive=True), "chief_only": True},
    # The church's documents (chief_church_documents, M-17): what the bylaws and policies say, the version in
    # effect of each the login may see, walled by the library's own login_sees before Chief sees it. Chief's alone.
    "church_documents": {**_r("searches the church's own documents (bylaws, policies, agreements, the board's papers) for what they say: passages from the version in effect of each document this login may see, with its title, version and part; never drafts, files or who has read what", sensitive=True), "chief_only": True},
    "group_leaders": {**_r("reads one group's lead, co-leaders and who it answers to, and what this login may change there, through the leaders page's own read", sensitive=True), "chief_only": True},
    "set_group_lead": {**_w("C", "names or replaces a group's lead on its one leader row through the leaders page's own save (whoever led before stays on as a co-leader); the page tells them at once by phone or email"),
                       "chief_only": True},
    "add_group_co_leader": {**_w("C", "adds a co-leader to a group (at most four) through the leaders page's own save; the page tells them at once by phone or email"), "chief_only": True},
    "set_group_answers_to": {**_w("A", "sets (or clears) the one person a group answers to, someone holding a role here, through the leaders page's own save; no note goes to anyone, and undo puts back who it was"),
                             "chief_only": True},
    "guide_answer": {**_w("A", "saves (or takes back) the church's answer to one guided question of a guidebook chapter, through the Help Center's own save and walls; a fact the system keeps is the record's own verb, asked separately, and undo puts back the answer before"),
                     "chief_only": True},
    "serving_week": {**_r("reads one week of a church's volunteers by department (church_week: who is on, open "
                          "places, away; hours and checks only where church_serving lets this login); volunteers by "
                          "name", sensitive=True), "chief_only": True},
    # C, not A (#1995 review): "can't make it" and the owner's own settle at once, tell the one over them and open
    # the places they had agreed to serve, and a take-back doesn't put those places back. When asked, never on
    # Chief's own idea.
    "ask_time_off": {**_w("C", "asks for time away for the signed-in person (or, by the owner or whoever oversees "
                               "the office, for someone on the leaders schedule) through church_schedule.ask, after "
                               "the Dates page's look; whoever it goes to is told, and one that settles at once "
                               "opens the places they had agreed to serve; take_back_time_off takes the ask back, "
                               "never those places"), "chief_only": True},
    # C: the asker is told, a no is final, a yes opens the places they had agreed to serve and an exception stays
    # on record. When asked, never on Chief's own idea.
    "answer_time_off": {**_w("C", "says yes or not this one to an ask for time away through church_schedule.answer "
                                  "(may_decide; an exception only over the flags it said were in the way): the "
                                  "asker is told, and an answer is final"), "chief_only": True},
    "take_back_time_off": {**_w("C", "takes an ask for time away back through church_schedule.withdraw (the asker, "
                                     "the owner, whoever oversees the office): its away date goes, whoever it went "
                                     "to may be told, and asking again starts over"), "chief_only": True},
    "add_repeat": {**_w("A", "adds a thing that repeats for the signed-in person (or, by the owner or whoever "
                             "oversees the office, for someone on the leaders schedule) through "
                             "church_schedule_repeats.add_commitment; whoever an ask of theirs would go to is told "
                             "once, never what it is; take_off_repeat removes it"), "chief_only": True},
    "take_off_repeat": {**_w("C", "removes a thing that repeats for good through "
                                  "church_schedule_repeats.drop_commitment (theirs; the owner and whoever oversees "
                                  "the office anyone's); adding it again tells whoever is over them again"),
                        "chief_only": True},
    # A login's own timed events (own_events, OWN_EVENTS): only the login that asked ever sees them, nobody is told,
    # and cancel keeps the row (cancelled_at), so each is undone by another of the three.
    # private: the History ledger keeps fixed words for it (audit_log.record_chief_turn) and its turn is the
    # login's alone (chief_turns_by_login.is_private).
    "add_my_event": {**_w("A", "puts a meeting of the signed-in login's own on its own calendar at its time "
                               "(own_events), on the business's clock; only that login sees it, nobody is told; "
                               "cancel_my_event takes it off"), "chief_only": True, "private": True},
    "move_my_event": {**_w("A", "moves one of the signed-in login's own calendar events to another day or time "
                                "(own_events); only that login sees it; moving it back undoes it"),
                      "chief_only": True, "private": True},
    "cancel_my_event": {**_w("A", "takes one of the signed-in login's own calendar events off its calendar "
                                  "(own_events; the row is kept as cancelled); add_my_event puts it back"),
                        "chief_only": True, "private": True},
    # Church job descriptions (chief_church_jobs): everyone's job, in the church's own words, and whose job new
    # work is. Each needs the signed-in person (who may read or write whose is church_over's), so Chief's alone.
    "whose_job": {**_r("reads every person's job at a church (written job descriptions and titles, duties, "
                       "departments, roles) ranked against new work: whose it is and who is over them; staff and "
                       "leaders by name", sensitive=True), "chief_only": True},
    "job_of": {**_r("reads one person's whole job at a church: title, written job description and who wrote it, "
                    "duties, departments, roles, who they answer to and who is over them", sensitive=True),
               "chief_only": True},
    "draft_job_description": {**_r("drafts a starting job description for one person from what the system already "
                                   "holds (duties, departments, roles); saves nothing", sensitive=True),
                              "chief_only": True},
    "set_job_description": {**_w("A", "saves (or clears) one person's written job description through "
                                      "church_job_descriptions.set_description (the owner or someone over them; never "
                                      "pay); logged, and undo_job_description puts the last change back"),
                            "chief_only": True},
    "undo_job_description": {**_w("A", "puts the last change to one person's job description back from its log "
                                       "(the owner or someone over them); only the last change"),
                             "chief_only": True},
    # One sheet per person (chief_church_sheet): what a login can open and do, the church's jobs, and making a
    # job that isn't one of the ready-made ones. Each needs the signed-in person (who may read whose sheet, and
    # who sets jobs up, is church_sheet's and church_job_defs'), so Chief's alone.
    "sheet_of": {**_r("reads one church login's sheet: its level, job, areas, duties, what is guarded and "
                      "whether it is open to them; staff by name", sensitive=True), "chief_only": True},
    "list_money_asks": {**_r("reads the requests for giving access waiting for a church's owner (who asked, "
                             "for whom, for what); it answers none of them", sensitive=True), "chief_only": True},
    "list_church_jobs": {**_r("reads a church's jobs (the five starting ones and its own): each one's login "
                              "level, areas and duties", sensitive=True), "chief_only": True},
    "draft_church_job": {**_r("reads the building blocks for a new church job (the areas, the duties with their "
                              "keys, the login levels, the jobs there are); saves nothing", sensitive=True),
                         "chief_only": True},
    # The standard start (chief_church_structure): a church's office team drafted for review, and the standing
    # check. The draft is a read to Chief (it reads the proposal back in the same turn) that also KEEPS the
    # proposal in church_structure_drafts in place of the one before; nothing else is written, and no login,
    # invitation, job or sheet changes. Its handler holds it on a turn that read someone else's words.
    "draft_church_structure": {**_r("drafts a church's office team from the pastor's answers or the planning "
                                    "course (shape, jobs, each person's proposed login, the gaps) and keeps it as "
                                    "the church's one draft for review; grants nothing; staff by name",
                                    sensitive=True), "chief_only": True},
    "church_structure_status": {**_r("reads how a church's office is set up (logins, how many are placed, what "
                                     "is missing) and the draft waiting for review; staff by name",
                                     sensitive=True), "chief_only": True},
    "save_church_job": {**_w("A", "makes or changes one of a church's own jobs through church_sheet.save_job "
                                  "(the owner, an Admin, or whoever sets up jobs and people's sheets; an Admin "
                                  "job only the owner's); recorded, and never changes a login that holds it"),
                        "chief_only": True},
    "remove_church_job": {**_w("A", "takes one of a church's own jobs off the list through "
                                    "church_sheet.remove_job (a soft delete: whoever holds it keeps their areas "
                                    "and duties and still reads as it); recorded"), "chief_only": True},
    # Church leader roles (chief_church_roles): ask one of the church's people into a role, or take them off,
    # through the Leaders & roles routes' own functions. An ask emails them, and a role taken away sends its work
    # back, so both are C: done when asked, never on Chief's own idea. Each needs the signed-in person.
    "ask_into_role": {**_w("C", "asks one of a church's people into one of its roles through "
                                "church_follow_up.add_role and send_invite (the Leaders & roles page's Ask): "
                                "they get an email and say yes on their member page; no recall of the email"),
                      "chief_only": True},
    "take_off_role": {**_w("C", "takes someone off a church role, or takes back an unanswered ask, through "
                                "church_follow_up.remove_role (the page's Remove): what the role handed them "
                                "goes back; putting them back needs their yes again"),
                      "chief_only": True},
    "list_duties": {**_r("reads who does each of a church's office duties, by lane: following the lanes or moved "
                         "to named logins, which need someone, and the office logins by name; no money amounts. "
                         "Staff names, read for the signed-in person, so never an outside agent's",
                         sensitive=True), "chief_only": True},
    "move_duty": {**_w("A", "names who does one church duty, or puts it back to the lanes, through the duties "
                            "page's own move (owner or admin, or whoever is over the office's lanes for the "
                            "Managers under them, never money; money duties only to money logins); logged, and "
                            "undo_duty puts it back"), "chief_only": True},
    "undo_duty": {**_w("A", "puts the last change to one church duty back from its log (the same people, the same "
                            "rule); the put-back is logged too"), "chief_only": True},
    # Needs a look (chief_inbound, inbound_hold): the office's verdict on a card that was held before anything ran.
    # A: undo_inbound_decision puts either back (the person waits for a look again). Scam is never Chief's (it
    # reaches other churches through the shared list).
    "mark_real_person": {**_w("A", "says a held card is a real person: what it held runs now (their follow-up and "
                                   "Welcome Path, as if it never waited) and this church remembers the sender; "
                                   "undo_inbound_decision puts them back to waiting"), "chief_only": True},
    "mark_not_a_guest": {**_w("A", "says someone is not a guest: closes their open follow-ups, cancels their queued "
                                   "welcome texts and marks them inactive; undo_inbound_decision reopens and "
                                   "requeues what it closed"), "chief_only": True},
    "undo_inbound_decision": {**_w("A", "puts back a Real person or Not a guest decision from its record (the "
                                        "person waits for a look again)"), "chief_only": True},
    # The office team's week and the monthly report's draft (chief_office): staff by name, read for the signed-in
    # person behind the pages' own gates, so Chief's alone.
    "team_week": {**_r("reads a church's office team this week as its Office team page does: each Manager login's "
                       "late and open tasks and what's due from their duties; no money. Staff by name, for whoever "
                       "is over the lanes, the owner and the admins", sensitive=True), "chief_only": True},
    "monthly_report_draft": {**_r("reads a church's monthly report draft from the office's lanes (numbers the app "
                                  "keeps, never money) and the notes written for each lane; for whoever gathers it, "
                                  "the owner and the admins", sensitive=True), "chief_only": True},
    # Step 2, decision 1 (Kevin, 2026-11-03): Chief changes a church's leaders map in plain words, with Undo
    # (chief_map). Each needs the signed-in person (an owner or an admin changes it), so Chief's alone.
    "list_map": {**_r("reads a church's leaders map: its departments and who leads and oversees each, every role "
                      "with who holds it and what it can do, the settings, what waits for a yes and the recent "
                      "changes. Staff and members' names, read for the signed-in person", sensitive=True),
                 "chief_only": True},
    "search_templates": {**_r("searches the platform's ready-made church shapes, ministries and roles; names no "
                              "one, but it is read for the signed-in person's church (its tradition first)",
                              sensitive=True), "chief_only": True},
    "change_map": {**_w("A", "makes one change to a church's leaders map through its change log (owner or admin; a "
                             "money level or the board's yes the owner's); undo_map_change puts it back; staged, it "
                             "only waits for a yes"), "chief_only": True},
    "draft_map": {**_w("A", "the setup coach's: one change to the leaders map that always waits for a yes; nothing "
                            "is made"), "chief_only": True},
    "undo_map_change": {**_w("A", "puts one change to the leaders map back, whole or not at all, while nothing it "
                                  "touched has changed since; the put-back is a change too. One that saying yes to "
                                  "an office suggestion made with a duty move goes back with it, both or neither"),
                        "chief_only": True},
    "apply_map_change": {**_w("A", "makes a change to the leaders map that waits for a yes, or finishes a failed "
                                   "one; undo_map_change puts it back"), "chief_only": True},
    "discard_map_change": {**_w("A", "lets a change to the leaders map that waits for a yes go, unmade"),
                           "chief_only": True},
    "adopt_template": {**_w("A", "copies a ready-made role, ministry or whole-church shape into a church as drafts "
                                 "that route nothing, in one change undo_map_change takes back out; what it would "
                                 "change on a live role only waits for a yes"), "chief_only": True},
    # Is this right? (Kevin, 2026-11-03, "yes to both, build it"; church_map_asks): an office login checks
    # its work, and what it says is wrong goes to the owner and the admins for a yes. Each needs the
    # signed-in person, so Chief's alone. Nothing an office login says makes anything.
    "my_work": {**_r("reads the signed-in office login's own work: its seat, areas, duties, departments, roles, who "
                     "it answers to and its suggestions waiting. Staff names, read for the signed-in person",
                     sensitive=True), "chief_only": True},
    "confirm_my_work": {**_w("A", "records that an office login said its work is right; changes nothing else"),
                        "chief_only": True},
    "suggest_work_change": {**_w("A", "saves an office login's correction, in their words, with a change to the "
                                      "leaders map or a duty move that only waits for the owner's or an admin's "
                                      "yes; nothing is made"), "chief_only": True},
    "note_gap": {**_w("A", "puts something nobody seems to do on the owner's and admins' list; the same words "
                           "within a week join the one already there"), "chief_only": True},
    "list_asks": {**_r("reads what a church's office logins suggested, waiting for a yes, with their words quoted. "
                       "Staff names and their words, read for the owner or an admin", sensitive=True),
                  "chief_only": True},
    "answer_ask": {**_w("A", "says yes to (makes), marks done or lets go of one office suggestion, through the map's "
                             "change log and the duties page's own move (owner or admin; money the owner's); "
                             "undo_ask puts what it made back"), "chief_only": True},
    "undo_ask": {**_w("A", "puts back what saying yes to an office suggestion made, both parts: its map change "
                           "(undo_map_change's own) and its duty move (undo_duty's own), each with its own seats"),
                 "chief_only": True},
    # Bills step 2: a bill matched to the bank payment that paid it, so it counts once.
    "match_bill_payment": {**_w("A", "matches owed bills to the bank payments that paid them (the ones the owner "
                                     "confirmed, or only the plain ones); the bills read paid and count once in the "
                                     "books; unmatch_bill_payment takes them back", bulk=True), "chief_only": True},
    "unmatch_bill_payment": {**_w("A", "takes bill matches back: the bills are owed again, the bank payments keep "
                                       "their filing"), "chief_only": True},
    "giving_deposits": {**_r("reads the church's recorded gifts against the bank deposits that carried them, "
                             "and verifies every match; gifts and bank rows never leave the app", sensitive=True),
                        "chief_only": True},
    "match_giving_deposits": {**_w("A", "matches recorded gifts to the deposits that carried them: only the clear "
                                        "ones, or exactly what the owner names; never twice; "
                                        "unmatch_giving_deposits takes the batch back", bulk=True),
                              "chief_only": True},
    "unmatch_giving_deposits": {**_w("A", "takes one batch of gift-to-deposit matches back: the deposits wait for an "
                                          "answer again and the gifts for a deposit"), "chief_only": True},
    "giving_counts": {**_r("reads the church's service counts: each service day's giving recorded together, "
                           "online gifts placed in the week's service, what's coming up", sensitive=True),
                      "chief_only": True},
    "giving_summary": {**_r("reads what a church or nonprofit was given over a day or a span of days: the total, "
                            "the gifts and givers counted, by fund, by way and by day; names no giver",
                            sensitive=True),
                       "chief_only": True},
    "record_service_gifts": {**_w("A", "records the gifts a person names into one service's open count, dated its "
                                       "day; every name must be one of the church's people or loose/anonymous; "
                                       "undo_service_gifts takes the batch back", bulk=True),
                             "chief_only": True},
    "undo_service_gifts": {**_w("A", "takes one batch of gifts Chief recorded back out of a service count that is "
                                     "still open"), "chief_only": True},
    "run_market_research":    _w("A", "writes analysis onto the strategy track. Model spend"),
    "save_business_model":    _w("A", "saves a strategy-track deliverable"),
    "save_launch_plan":       _w("A", "saves a strategy-track deliverable"),
    "save_packages":          _w("A", "saves a strategy-track deliverable"),
    "save_phase":             _w("A", "saves a strategy-track phase deliverable"),
    "save_business_phase":    _w("A", "saves a business-track phase deliverable onto the track "
                                      "row; re-saving overwrites that phase only"),
    "business_session_summary": _w("A", "appends a Business Track session summary to "
                                        "phases.session_log"),
    "complete_business_track": _w("A", "flips the business track to completed and stamps "
                                       "settings.business_track_done. Deliberately NOT the "
                                       "composite that complete_strategy_track is — it generates "
                                       "no site, seeds no module, sends nothing. The work it "
                                       "points at is the plug-in list, which the practitioner "
                                       "drives by hand"),
    "save_pricing":           _w("A", "saves a strategy-track deliverable"),
    "save_projections":       _w("A", "saves a strategy-track deliverable"),
    "save_swot":              _w("A", "saves a strategy-track deliverable"),
    "session_summary":        _w("A", "appends a coaching-session summary to phases.session_log"),
    "save_email_template":    _w("A", "saves a reusable template into settings; editable"),
    "save_note":              _w("A", "files a note (chief_memories, a '[note:<kind>]' marker on content)"),
    "set_availability_day":       _w("A", "sets one day's weekly hours; re-settable"),
    "publish_booking_page":       _w("A", "puts the booking page live or takes it down; refused while it can't take a booking"),
    "set_giving":                 _w("A", "switches online giving on or off; owner only; refused without card payments"),
    "set_member_app":             _w("A", "switches the member app on or off; owner only; refused while sign-in codes can't be sent"),
    "set_church_part":            {**_w("A", "turns one part of a church's menu on or off through church_parts.set_part "
                                            "(the owner or an Admin); hides and shows only, nothing is deleted or "
                                            "stopped; undone by the other press"), "chief_only": True},
    "publish_course":             _w("A", "publishes or unpublishes one course; refused until Course Studio's checklist passes"),
    "publish_sermon":             _w("A", "publishes or unpublishes one sermon; refused while it has nothing to watch, hear or read"),
    "set_series_cover":           _w("A", "puts a library photo on a sermon series as its cover, or takes the cover off; the photo stays in the library"),
    "set_sermon_picture":         _w("A", "gives one sermon its own picture (its video's, or a library photo), or takes it off so it wears its series cover"),
    "set_current_series":         _w("A", "marks one sermon series as the current one, or unmarks it; re-settable"),
    "set_availability_override":  _w("A", "sets a date-specific override; re-settable"),
    "set_lead_time":              _w("A", "sets required booking lead time"),
    "set_slot_granularity":       _w("A", "sets the slot grid spacing"),
    "set_business_timezone":      _w("A", "sets the canonical timezone"),
    "set_site_capability":        _w("A", "records a capability into the discovery dossier"),
    "edit_site_text":             _w("A", "sets one editable text on the public site via a text "
                                        "override (the row Edit Mode writes); revert_site_text "
                                        "puts the stored copy back"),
    "revert_site_text":           _w("A", "removes one site text override; the stored copy shows again"),
    "set_module_feel":            _w("A", "sets a module's presentation tone / empty line — display "
                                          "only, re-settable, no field or row touched"),
    "check_module":               _w("A", "queues a visual check of one module — screenshots at two "
                                          "widths + a vision verdict; writes only a job row and its "
                                          "report, never the module"),
    "check_site":                 _w("A", "queues a visual check of the live site (screenshots + "
                                        "findings filed on the site row); changes nothing on the site"),
    "update_contact_health":      _w("A", "sets a contact's health score"),
    "update_practitioner_profile_field": _w("A", "sets one practitioner_profiles field (owner-scoped)"),
    "upgrade_module_archetype":   _w("A", "refines an existing module's archetype params"),
    "contract_pdf":           _w("A", "renders an existing draft as a branded PDF and returns the "
                                      "URL. Produces an artifact; sends nothing"),
    "undo_last":              _w("A", "runs the INVERSE of the most recent reversible action, "
                                      "from action_inverse's hand-judged table. Its own class is "
                                      "A because every inverse it can build is itself a class A "
                                      "handler — it cannot reach a class C verb, because no class "
                                      "C verb has an inverse registered. A failed undo leaves the "
                                      "row undoable rather than marking it done"),
    "grant_balance":          _w("A", "appends a POSITIVE row to customer_ledger — records that a "
                                      "client prepaid for sessions/hours/a deposit. Money-ADJACENT "
                                      "but not money-touching: reaches no Stripe object and posts "
                                      "no GL entry, so the create_invoice reasoning for C does not "
                                      "apply. The ledger is append-only, so a wrong grant is "
                                      "corrected by an adjusting row rather than an edit — which is "
                                      "the class A test, not a weaker version of it"),
    "consume_balance":        _w("A", "appends a NEGATIVE row — records that a prepaid session or "
                                      "hour was delivered. Refuses to overdraw unless explicitly "
                                      "told to, and reverses its own row if it loses a concurrent "
                                      "draw. Same reasoning as grant_balance"),
    "log_time":               _w("A", "inserts a time_entries row — records that work was done. "
                                      "Status starts 'unbilled', so nothing has been charged to "
                                      "anyone; a wrong entry is edited or written off"),
    "bill_time_to_retainer":  _w("A", "moves a prepaid retainer balance the client already funded "
                                      "and flips the entry to 'billed'. Posts no GL entry and "
                                      "reaches no Stripe object — same reasoning as "
                                      "consume_balance, which it delegates to. The ledger row id "
                                      "is stored on the entry so the same hours cannot be billed "
                                      "twice"),
    "write_off_time":         _w("A", "flips an unbilled entry to 'written_off'. The row survives "
                                      "and the status is editable back"),
    "draft_contract":         _w("A", "drafts an engagement letter for one contact — a draft, and "
                                      "there is no send_for_signature verb to pair it with yet"),
    "generate_document":      _w("A", "generates a formal document from the template library into "
                                      "ONE agent_queue draft row — same reasoning as draft_contract: "
                                      "reviewable, editable, deletable, inert until approved. The "
                                      "handler refuses to invent required fields (fee, scope, "
                                      "amount) — it asks instead, so a wrong number can't enter a "
                                      "contract without a human typing it"),
    "compose_template":       _w("A", "drafts a brand-new reusable agreement TEMPLATE into ONE "
                                      "business_doc_templates row — no document, no draft, nothing "
                                      "client-facing; generating FROM it still goes through the "
                                      "approve-first queue. The row is deletable in the picker. The "
                                      "model writes only deal-specific clauses; the server splices "
                                      "the spine (dispute, general terms, signatures), so a composed "
                                      "contract cannot omit severability or invent a signature block"),
    "adjust_template":        _w("A", "adds, removes or rewords ONE clause of a template the "
                                      "business OWNS — no document is created, nothing client-facing "
                                      "changes, and documents already generated from it are "
                                      "untouched. No model call: sections are addressable, so add "
                                      "and remove are list surgery. The built-in library is refused, "
                                      "because those rows are shared by every business"),
    "plan_campaign":          _w("A", "inserts a campaigns row with status='draft' — the same "
                                      "shape as draft_email: a reviewable artifact, and nothing "
                                      "sends until launch_campaign (which is class C). The drafting "
                                      "call is model spend, said out loud as ever"),
    "log_expense":            _w("A", "creates a business_expenses row — bookkeeping ABOUT money "
                                      "already spent, not movement of it (grant_balance reasoning). "
                                      "The GL pickup is the same trigger path as a UI-created "
                                      "expense; a wrong row is an edit or delete away from right. "
                                      "Refuses closed-period dates rather than writing into them"),

    # ── writes, class C ──────────────────────────────────────────────
    # Two families: what leaves the system, and what touches money.
    #
    # On outbound: §2.4 reserves class B for a send with a recall window
    # (its example is a 60-second delayed send). No such outbox exists in
    # this system today — every send is immediate and final — so there is
    # currently NOTHING that can honestly be class B, and each entry below
    # records that it becomes B on the day an outbox lands. Inventing a B
    # here would grant autonomy against a safety net that does not exist.
    "delete_contact":       _w("C", "HARD delete — issues DELETE /contacts; `contacts` has no "
                                    "soft-delete column and no archive, so the row is gone. Now "
                                    "guarded: Chief refuses when anything is attached (sessions "
                                    "and academy_enrollments CASCADE, eight more tables orphan), "
                                    "so it can only reach a contact with no history. Stays C — "
                                    "the guard bounds the blast radius, it does not make the "
                                    "delete undoable"),
    "approve_draft":        _w("C", "approves AND SENDS a queued draft — the result string is "
                                    "literally 'approved and sent'. Becomes B with an outbox"),
    "draft_and_send":       _w("C", "drafts and sends in one step; the name is the whole story. "
                                    "Becomes B with an outbox"),
    "send_report":          _w("C", "emails a report out. Becomes B with an outbox"),
    "send_sms":             _w("C", "Telnyx, immediate, no recall. Becomes B with an outbox"),
    "batch_email":          _w("C", "sends the same body to a list of contacts. Outbound AND bulk",
                               bulk=True),
    "launch_campaign":      _w("C", "arms a campaign's touches to send to the WHOLE audience over "
                                    "the following days — outbound AND bulk, batch_email's shape "
                                    "stretched across a schedule. The chat gate holds it toward "
                                    "the Campaigns screen (the campaign is already its own "
                                    "reviewable draft) unless nurture autopilot is full. Becomes "
                                    "no less C with an outbox — the sweep already spaces sends, "
                                    "and pausing recalls only what hasn't gone yet", bulk=True),
    "pause_campaign":       _w("C", "stops a running campaign — protective, single-target, and "
                                    "run immediately on request. C rather than A because the "
                                    "campaign lifecycle stays proposal-only end to end: "
                                    "pause/resume reshapes the send schedule of an in-flight bulk "
                                    "outreach, and Chief silently pausing a practitioner's launched "
                                    "campaign is a marketing decision, not a bookkeeping edit"),
    "update_expense":       _w("C", "edits a financial record: the GL trigger reverses and reposts "
                                    "the row's journal entries. The edit itself is one PATCH, but "
                                    "the books it rewrites carry a compliance trail — same family "
                                    "as mark_invoice_paid. Refuses closed-period dates (both the "
                                    "row's date and any new one) toward the audited override flow"),
    "delete_expense":       _w("C", "HARD delete of a business_expenses row; the GL trigger "
                                    "reverses its ledger entries. Refuses when the expense sits in "
                                    "a closed accounting period. Also the documented MANUAL "
                                    "inverse of log_expense until action_inverse rules on an "
                                    "automatic one"),
    "bulk_approve":         _w("C", "approves and sends every draft matching a filter. Outbound "
                                    "AND bulk — the worst combination in the registry", bulk=True),
    "publish_post":         _w("C", "RETIRED 2026-12-07: posted straight to a Facebook Page, around "
                                    "the desk's approvals. The handler now refuses and posts nothing "
                                    "(meta_retired.py); it stays registered, and class C, so an old "
                                    "queued run or a hardcoded caller is refused by name"),
    "publish_to_site":      _w("C", "publishes to the practitioner's OWN news page. Still C: it is "
                                    "public the moment it lands, and search may index it before "
                                    "anyone reads it twice. It is the one publishing verb the "
                                    "owner's autonomy dial may exempt from per-post approval "
                                    "(site_publish.GOVERNS) — because it is their domain, their "
                                    "server, nobody else's terms, and removing the post removes "
                                    "the page. That reasoning does not reach publish_post and the "
                                    "allow-list is written so it cannot be made to"),
    "post_clip":            _w("C", "posts an approved video clip, with its cover, publicly to the "
                                    "business's connected social accounts (clip_posting.post_clip_for, "
                                    "the same door as the Post tap in Video Clips). A scheduled one can "
                                    "be cancelled until it goes out; a sent one cannot be recalled, and "
                                    "a post that was seen cannot be unseen. Owner only; never unattended "
                                    "(chief_clip_actions holds every run nobody asked for)"),
    "post_image":           _w("C", "posts a finished design, a photo or words publicly to the "
                                    "business's connected social accounts (image_posting.post_image_for, "
                                    "through the same door as every post, social_publish_router.send_post). "
                                    "A scheduled one can be cancelled until it goes out; a sent one cannot "
                                    "be recalled, and a post that was seen cannot be unseen. Owner only; "
                                    "never unattended (chief_social_actions holds every run nobody asked for)"),
    # ── the marketing desk (B10, chief_marketing_actions) ─────────────
    # Chief works the business's own desk through the desk API's own
    # functions. There is NO approve verb: the owner approves on the desk.
    # Every write is owner-only, checked against the signed-in person on
    # this chat turn, so none is a native write tool (WRITE_TOOL_SCHEMAS is
    # also the outside agent's list, and it carries no turn).
    "marketing_desk":       _r("reads the business's own marketing desk through the engine route's own "
                               "function: this and next week's posts, what waits for the owner's OK, Chief's "
                               "read, the plan level, and on request what came through the post links. Captions "
                               "and account handles, no customer data; campaign_status's class"),
    "marketing_new_post":   _w("A", "saves ONE draft on the desk (business_marketing.create_idea, source "
                                    "chief). Nothing posts until the owner approves it there; skipping it "
                                    "takes it back. Owner only"),
    "marketing_edit_post":  _w("A", "changes a post's words, time, accounts, picture or link through the "
                                    "desk's edit_slot: a new revision, back to draft, the approval dropped, so "
                                    "a change can only make a post wait for the owner again. Owner only"),
    "marketing_skip_post":  _w("A", "skips one post (status cancelled, the row stays) through the desk's own "
                                    "cancel route; nothing leaves the system. Owner only"),
    "marketing_replan":     _w("C", "queues the week's writing again through POST /engine/run's own function: "
                                    "a model call and, at a week level, up to five Creative Director flyers "
                                    "(platform spend), replacing the week's waiting drafts once the new ones "
                                    "are saved. Money-touching, so never unprompted; the route's own limits "
                                    "(once a day, a week twice) still apply. Owner only"),
    "marketing_post_now":   _w("C", "the desk's own Post now: approves a post as the owner's and moves it to two "
                                    "minutes from now, when the sender posts it publicly to the business's "
                                    "connected accounts. A post that was seen cannot be unseen. Owner only, on "
                                    "the owner's yes in the turn; never unattended (chief_marketing_actions "
                                    "holds every run nobody asked for)"),
    # Offers and refer a friend (2026-10-11, chief_offer_actions): the Offers
    # page's own functions. Money-touching, so never unprompted.
    "make_offer":           _w("C", "makes an offer (offers.create_offer): a code and link that lower what a "
                                    "customer pays at booking once someone uses it. Nothing is sent; it can be "
                                    "paused. Owner only, never unattended"),
    "change_offer":         _w("C", "pauses or turns back on one of the owner's offers, or changes its end day "
                                    "or most uses (offers.change_offer): what customers pay at booking changes "
                                    "with it. Owner only, never unattended"),
    "set_refer_a_friend":   _w("C", "turns refer a friend on or off and sets what each side gets "
                                    "(refer_a_friend.set_referral): once on, the friend's first-visit discount "
                                    "applies at booking and thank-you codes worth money are emailed by themselves. "
                                    "Owner only, never unattended"),
    "create_booking":       _w("C", "creates the appointment AND emails the client a confirmation "
                                    "(send_confirmation defaults true). The send is what makes this "
                                    "C while cancel/reschedule are A"),
    "create_recurring_booking": _w("C", "books a weekly series (up to 26 occurrences) onto a "
                                        "client's calendar in one verb. Sends NO email (unlike "
                                        "create_booking — verified), but a standing commitment on "
                                        "a client's next six months is not something Chief should "
                                        "invent unprompted; mirrors create_booking's C. Single "
                                        "series target, not the bulk flag — one client, one slot"),
    "cancel_recurring_booking": _w("C", "cancels every FUTURE occurrence of a series in one verb "
                                        "(past entries untouched, rescheduled-detached ones "
                                        "skipped). One cancel_booking is class A; erasing a "
                                        "client's standing slot for months is a different blast "
                                        "radius, so the cheap safe answer applies. Single series "
                                        "target, not bulk"),
    "create_invoice":       _w("C", "money-touching, which §2.4 makes C on its own. Also accepts "
                                    "auto_send on a recurrence, arming future unattended sends — a "
                                    "standing rule, not a one-off write. (Revised from an earlier "
                                    "'A' recommendation made before reading the handler.)"),
    "send_invoice":         _w("C", "sends an invoice and touches Stripe"),
    "mark_invoice_paid":    _w("C", "records payment — a ledger fact with a compliance trail"),
    "delete_invoice":       _w("C", "hard-deletes only an explicitly identified unsent unpaid draft"),
    "void_invoice":         _w("C", "cancels an unpaid invoice and disables its verified payment link"),
    "archive_invoice":      _w("A", "reversible archive timestamp; invoice status and financial records remain intact"),
    "restore_invoice":      _w("A", "clears the archive timestamp without altering the invoice or payment"),
    "cancel_recurring_invoice": _w("C", "stops or cancels recurring billing; money-touching"),
    "approve_bookkeeping_proposal": _w("C", "executes a categorization/match against the books. The "
                                            "module's own header refuses to offer bulk approval "
                                            "because financial records are 'exactly the action a "
                                            "practitioner cannot un-see'"),
    "generate_payment_link": _w("C", "creates a Stripe Price + PaymentLink — external money object"),
    "create_product":       _w("C", "creates the product AND its Stripe counterpart"),
    "update_product":       _w("C", "edits the product and its Stripe counterpart"),
    "enqueue_job":          _w("C", "queues heavy server-side work such as rebuild_site. Spends real "
                                    "money and can replace a live site — the failure mode behind the "
                                    "canvas-overwrite incident"),
    "complete_strategy_track": _w("C", "composite finaliser: creates a products module and entries, "
                                       "seeds an intake form, GENERATES THE SITE, and flips the "
                                       "business to launched. Site generation alone earns the C"),
    "view_website": {**_r("renders a public web page in a guarded browser and returns its screenshot and visible text; sign-in pages refused; nothing saved to the business. Drives the server's browser, so Chief only, never an outside agent", sensitive=True), "chief_only": True},
    "lane_wallet": {**_w("C", "look at merchant pages, prepare owner-bound Lane purchase drafts and saved merchant links after the owner's go-ahead, and read saved status; approval and checkout only in Wallet"), "chief_only": True},
    "agentcard_wallet": {**_w("C", "prepare a customer-owned Agentcard cart or check status; confirmation and payment only in Wallet"), "chief_only": True},
    "link_wallet_pilot":    {**_w("C", "private owner-only Link authorization and simulated payment rehearsal; never live spending"), "chief_only": True},
    "get_weather": {**_r("reads timestamped public NWS observations and forecasts for Chief; external network requests are not exposed to outside agents", sensitive=True), "chief_only": True},
    "search_transactions": {**_r("reads the business's bank transactions and adds them up, as the person talking, behind the Transactions screen's reader gate; bank rows never leave the app", sensitive=True), "chief_only": True},
    # A minister's housing allowance (housing_allowance.py): the owner's alone,
    # and a minister's own housing costs never leave the app.
    "housing_allowance_status": {**_r("reads the owner's minister housing allowance records and their IRS figures; personal financial records, never on the agent surface", sensitive=True), "chief_only": True},
    "set_housing_allowance": {**_w("A", "records or changes the board's designated amount and date for a minister's tax year; edited back on the Housing allowance screen"), "chief_only": True},
    "log_housing_entry": {**_w("A", "adds one dated allowance-paid or housing-cost entry; delete_housing_entry removes it"), "chief_only": True},
    "delete_housing_entry": {**_w("A", "removes one housing allowance entry by id"), "chief_only": True},
    # Kevin, 2026-10-31: the allowance paid, tied to the bank payments it was.
    "find_housing_payments": {**_r("reads the business's payments out of the bank that aren't yet on a minister's housing allowance record, adds them up and lists the repeats; bank rows and a minister's records never leave the app", sensitive=True), "chief_only": True},
    "attach_housing_payments": {**_w("A", "ties bank payments the owner confirmed to a minister's housing allowance as allowance paid, all or none; detach_housing_payments takes exactly that batch back", bulk=True), "chief_only": True},
    # Kevin, 2026-10-31: funds for the year, each bank transaction placed on one.
    "fund_status": {**_r("reads the business's funds for a year and what's placed on them, adds them up; bank figures never leave the app", sensitive=True), "chief_only": True},
    "set_fund": {**_w("A", "makes a fund for a year, or changes one's name, budget or notes; edited back on the Funds tab"), "chief_only": True},
    "find_fund_payments": {**_r("reads the business's bank transactions of a fund's year that aren't on it, adds them up and lists the repeats; bank rows never leave the app", sensitive=True), "chief_only": True},
    "place_fund_payments": {**_w("A", "places bank transactions the owner confirmed on a fund, all or none; unplace_fund_payments takes exactly that batch back", bulk=True), "chief_only": True},
    # Kevin, 2026-10-31: the months before the bank feed, from the bank's statements.
    "bank_history": {**_r("reads which days of the business's bank history the app has: where the feed starts, the statements added before it and the days still missing; bank rows never leave the app", sensitive=True), "chief_only": True},
    "unplace_fund_payments": {**_w("A", "takes placed bank transactions off their fund by id (one place batch, or one row); the bank isn't touched"), "chief_only": True},
    "detach_housing_payments": {**_w("A", "takes back exactly the payments one attach batch tied: the ones it added are removed, the typed-in ones it tied are typed-in again as they were"), "chief_only": True},
    "plan_errand":          _w("A", "creates a cancellable plan only; no browser or purchase runs"),
    "approve_errand":       _w("C", "starts an explicitly approved external errand; may place an order"),
    "stop_errand":          _w("A", "stops further browser actions; does not reverse a submitted order"),
    "errand_status":        _r("reads the current errand and sanitized receipt; Secure Entry metadata stays in authenticated Chief chat", sensitive=True),
    "use_browser_hand":     _w("C", "proposes a bounded browser task for approval; the run "
                               "acts on third-party sites the practitioner named, so the "
                               "proposal itself is held to the run's class"),
    "queue_build_request":  _w("C", "the builder bridge — files a GitHub issue for the owner, a "
                                    "support ticket for everyone else. Leaves the system"),
    "schedule_action":      _w("C", "meta-verb: schedules ANY toolkit action for later. Its own "
                                    "class is whatever it schedules, so it inherits the worst — "
                                    "otherwise it is a hole straight through this table. The "
                                    "scheduled verb must be checked at execution time too"),
    "adjust_stock":         _w("C", "patches offerings.inventory_qty (delta or set, floor 0) and "
                                    "drops a stock_adjusted movement row on the event spine. The "
                                    "PATCH itself is one edit from right, but the number it "
                                    "rewrites is the one checkout gates on: stock that silently "
                                    "diverges from the shelf oversells real customer orders or "
                                    "blocks real sales — the setup_store shape (reversible "
                                    "switch, unattended downstream money effect). Chief inventing "
                                    "a stock count unprompted is exactly the failure mode; the "
                                    "practitioner saying 'add 10 tees' is the approval"),
    # THE REORDER BRAIN (2026-08-18) — Chief notices low stock, drafts
    # the PO, the practitioner's word sends it. Three verbs, three classes.
    "set_reorder_plan":     _w("A", "sets reorder_at/reorder_qty/supplier on ONE offering. Arms "
                                    "only a notification and a draft — the send stays behind its "
                                    "own class-C verb — and one PATCH reverses it completely. Not "
                                    "the setup_store shape: nothing downstream executes unattended"),
    "draft_purchase_order": _r("composes the PO email preview from the offering's reorder plan. "
                               "Writes nothing; the same composer renders the real send, so what "
                               "the practitioner approves is exactly what goes out"),
    "send_purchase_order":  _w("C", "emails a purchase order to the SUPPLIER under the business "
                                    "identity — leaves the app, commits the business to an order "
                                    "in a counterparty's inbox, no recall. Also stamps "
                                    "reorder_pending_at (the duplicate-order guard); refuses a "
                                    "second send while one is outstanding unless forced. The "
                                    "practitioner's 'send it' is the approval — never unprompted"),
    "setup_store":          _w("C", "sets storefront tax rate and flat shipping. The Stripe leg "
                                    "turned out to be a READ (select=stripe_account_id, to warn "
                                    "when checkout would refuse) — it creates no Stripe objects, "
                                    "so that was not what decided this.\n"
                                    "        What decided it: the SETTING is cleanly reversible, "
                                    "but its effect is not. A wrong tax rate is corrected in one "
                                    "edit, while the orders that checked out at that rate in the "
                                    "meantime already charged real customers the wrong amount. "
                                    "Fixing the value does not unwind them. Same shape as "
                                    "create_invoice's auto_send: reversible switch, unattended "
                                    "downstream money effect.\n"
                                    "        Note also that with no arguments this verb is a "
                                    "pure status check. A verb classes at its most dangerous "
                                    "path, not its most common one"),
}


# ─────────────────────────────────────────────────────────────────────
# UNCLASSIFIED — known-pending, NOT unknown (S1.1 steps 3-4).
#
# Listed explicitly so the drift test can tell "we haven't ruled on this
# yet" apart from "somebody added a verb and skipped the decision". Every
# one behaves as denied until it moves into REGISTRY above.
#
# The entries carrying a specific note are the contested calls that need a
# ruling rather than an afternoon; the rest are simply not yet worked.
# ─────────────────────────────────────────────────────────────────────

_PENDING = "not yet classified"

UNCLASSIFIED: Dict[str, str] = {
    # Empty, and the drift test keeps it honest: a verb added to
    # ACTION_HANDLERS without a classification fails there rather than
    # silently inheriting deny-by-default and quietly not working.
    #
    # Adding an entry here is a legitimate move — "I have not decided yet"
    # beats a guess, and default-deny makes a pending verb behave as class
    # C meanwhile. What is NOT legitimate is leaving a verb in neither map.
}


# ─────────────────────────────────────────────────────────────────────
# Accessors. Every one denies on anything it does not know.
# ─────────────────────────────────────────────────────────────────────

def classification(verb: str) -> Optional[Dict[str, str]]:
    """The entry for `verb`, or None if unclassified/unknown. None is the
    honest answer, not an error — callers must treat it as denied."""
    return REGISTRY.get(verb)


def effect(verb: str) -> Optional[str]:
    """'read' | 'ui' | 'write', or None when unknown."""
    entry = REGISTRY.get(verb)
    return entry["effect"] if entry else None


def reversibility(verb: str) -> Optional[str]:
    """'A' | 'B' | 'C' for a classified write; None for reads, UI verbs,
    and anything unclassified."""
    entry = REGISTRY.get(verb)
    if not entry or entry["effect"] != WRITE:
        return None
    return entry.get("reversibility")


def is_read_only(verb: str) -> bool:
    """True only for a verb VERIFIED to change nothing. The gate for any
    read-only agent surface. Unknown → False."""
    return effect(verb) == READ


def is_sensitive(verb: str) -> bool:
    """Confidential enough that it never leaves the app, whatever its
    effect. Unknown verbs answer True — the refusing answer, consistent
    with every other accessor here."""
    entry = REGISTRY.get(verb)
    if not entry:
        return True
    return bool(entry.get("sensitive"))


def may_expose_to_agent(verb: str, allow_writes: bool = False) -> bool:
    """May an outside agent call this verb?

    Default (`allow_writes=False`) is the read-mostly posture: reads only.
    UI verbs are never exposed — an off-app caller has no UI to drive, so
    exposing them would be noise at best. With `allow_writes=True` a
    granted-scope surface may additionally reach class A and B writes;
    class C never qualifies, and neither does anything unclassified.

    A verb marked `sensitive` is refused regardless. Read-ness answers
    "can this break anything"; sensitivity answers "may a third party see
    it". Those are different questions and donor giving records are where
    they diverge."""
    if is_sensitive(verb) or (classification(verb) or {}).get("chief_only"):
        return False
    kind = effect(verb)
    if kind == READ:
        return True
    if kind == WRITE and allow_writes:
        return reversibility(verb) in ("A", "B")
    return False


def is_private(verb: str) -> bool:
    """A verb whose turn and History row are the login's alone (own_events): the ledger keeps fixed words for
    it, and its saved turn is marked private (chief_turns_by_login)."""
    return bool((REGISTRY.get(str(verb or "")) or {}).get("private"))


def is_bulk(verb: str) -> bool:
    """Does this verb act on a whole set at once? Bulk verbs are never
    autonomy-eligible whatever their class — the reversibility of one row
    says nothing about undoing forty of them."""
    entry = REGISTRY.get(verb)
    return bool(entry and entry.get("bulk"))


def is_autonomy_eligible(verb: str, granted_scope: bool = False) -> bool:
    """May Chief perform this without asking first?

    Class A yes. Class B only with an explicit granted scope. Class C never
    — that is the §2.4 rule and not a knob. Bulk verbs never, at any class.
    Reads are not 'actions' in the autonomy sense and answer False; so does
    everything unclassified.

    This is about acting UNPROMPTED. A practitioner who asked for the thing
    has already supplied the approval — see the module docstring."""
    if is_bulk(verb):
        return False
    rev = reversibility(verb)
    if rev == "A":
        return True
    if rev == "B":
        return bool(granted_scope)
    return False


def classified_verbs() -> Set[str]:
    return set(REGISTRY)


def unclassified_verbs() -> Set[str]:
    return set(UNCLASSIFIED)


def known_verbs() -> Set[str]:
    """Every verb this module accounts for, classified or explicitly pending.
    The drift test compares this against ACTION_HANDLERS."""
    return set(REGISTRY) | set(UNCLASSIFIED)


def coverage() -> Dict[str, int]:
    """Progress, for the S1.1 build-out and for Mission Control if it ever
    wants to show it."""
    by_class = {"read": 0, "ui": 0, "A": 0, "B": 0, "C": 0}
    for entry in REGISTRY.values():
        if entry["effect"] == WRITE:
            by_class[entry.get("reversibility", "?")] += 1
        else:
            by_class[entry["effect"]] += 1
    return {
        "classified": len(REGISTRY),
        "unclassified": len(UNCLASSIFIED),
        "total": len(REGISTRY) + len(UNCLASSIFIED),
        **by_class,
    }
