"""chief_areas.py — Chief keeps to a church login's lane.

Kevin, 2026-10-28: "lets build the board tab and so we can add the lanes for
chief". The office lanes (church_areas.LANES: Office & Leadership, People &
Care, Sunday & Serving, Media & Communications) set which parts of the
church an office login works in, and its menu follows. Until now Chief
didn't: the People & Care admin could ask it who gave what, or have it
change the website.

Sister Carla has the People & Care lane. She asks Chief to check on the
families who missed three Sundays, to draft a note to the Hendersons, to
add a task for the hospital visit: all hers. She asks what came in last
week, or to change the home page: Chief says that's Giving & money, or
Website & outreach, and who handles it, and does nothing. Her Chief never
sees gifts, invoices, the bank or the books, the owner's own memories and
past chats, or another lane's inbox.

Who: a non-owner login on a church whose areas are limited
(church_areas.my_areas: picked, or Chief's guess, with CHURCH_AREAS on). The
owner and admins keep everything, and so does every login of a business
that isn't a church: scope_for() says None and nothing here changes.

    the VERBS ........ each Chief verb (action or mid-turn read) and the
                       areas it belongs to; "*" is every office login's
                       (tasks, notes, the calendar, messages to people).
                       A verb not listed is the owner's and admins': a new
                       verb is refused to a lane until someone places it
                       (a test lists every handler)
    the gate ......... chief_of_staff._execute_actions and
                       chief_tool_loop.execute_tool_use ask refusal()
                       before a handler runs. A scheduled action is checked
                       by the action it schedules
    the context ...... trim_context() takes out what isn't theirs before
                       the prompt is built: money of every kind (open
                       invoices, products and prices, gifts and payments in
                       the events, the bank and the books, the forecast),
                       the owner's memories (their standing instructions
                       stay: they still bind), the bell, insights, plans
                       and missions, and the inbox unless the lane works
                       with people (People & care or Office)
    the prompt ....... block() tells Chief whose login this is and which
                       areas it works in, so it answers within them and
                       says who handles the rest; and its jobs, the duties
                       it does (chief_duties.jobs_line, via turn_for)

Switched by CHIEF_AREAS: on (the default) | off.
"""
from __future__ import annotations

import contextvars
import logging
import os
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

logger = logging.getLogger("chief_areas")

# The turn's scope (scope_for), set once per Chief turn. None: everything.
TURN: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("chief_area_scope", default=None)

ALL = "*"
PEOPLE = ("people_care",)
MONEY = ("giving_money",)
SITE = ("website_outreach",)
MEDIA = ("worship_media",)
CLASSES = ("groups_classes",)
OFFICE = ("office",)
# Who works with the church's people, its inbox and its drafts.
WITH_PEOPLE = ("people_care", "office", "messages_safety")
# Whose the church's texts are (texts_reach.TEXTS_AREAS; the database's rule says the same).
TEXTS = ("people_care", "office")
# Who writes to the congregation in bulk.
BULK = ("people_care", "office", "website_outreach")

VERBS: Dict[str, Tuple[str, ...]] = {
    # Every office login's own work: tasks, notes, reminders, goals,
    # projects, the calendar, finding their way around, and writing to people.
    **{v: (ALL,) for v in (
        "create_task", "delete_task", "complete_task", "list_tasks", "add_my_event", "move_my_event",
        "cancel_my_event", "create_note", "save_note", "add_reminder",
        "set_timer", "create_goal", "check_goals", "create_project", "update_project", "list_projects",
        "create_session", "update_session", "create_booking", "reschedule_booking", "cancel_booking",
        "create_recurring_booking", "cancel_recurring_booking", "list_availability", "open_calendar",
        "rehearse_booking_plan", "open_documents", "navigate", "show_plan", "show_readout", "close_view",
        "set_chat_window", "get_dashboard_layout", "set_dashboard_focus", "set_start_page", "get_weather",
        "show_view", "notify_practitioner", "recall_business_knowledge", "schedule_action", "cancel_scheduled",
        "list_scheduled", "create_module_entry", "update_module_entry", "delete_module_entry",
        "list_module_entries", "inspect_module", "summarize_module", "draft_email", "draft_and_send", "send_sms",
        "save_draft", "generate_document",
        # Who does which office duty: any login that may open the duties page
        # may ask (the handler keeps it to a Manager seat and above). The
        # leaders map and the ready-mades likewise (chief_map).
        "list_duties", "list_map", "search_templates",
        # A login's own earlier conversations with Chief (2026-11-24): the read keeps to whoever is
        # asking (chief_of_staff._recall_whose, and the table's own rule), never the owner's.
        "recall_conversation",
        # "What's my church email?": any login may ask. Giving one out and taking one back: the handlers keep
        # them to the owner, an Admin, or whoever holds the church email duty (church_duties), never a lane.
        "church_email", "give_church_email", "take_back_church_email",
        # Is this right? An office login's own work, its check and its suggestions (church_map_asks): the
        # handlers keep them to a Manager or an Admin seat, and nothing they say makes anything.
        "my_work", "confirm_my_work", "suggest_work_change", "note_gap",
        # Church assignments (chief_church_assignments): every office login's own and the people under it.
        # The handlers call church_over and church_assignments, so who may act for whom (no office seat over
        # a pastor or an elder, a money job's day only the owner's or an admin's) is the engine's, never an
        # area's; a lane never widens it.
        "people_under", "assignments_of", "one_on_one", "give_assignment", "start_first_assignment",
        "mark_assignment", "mark_stuck", "send_up_assignment", "take_back_assignment", "set_my_day",
        "send_handover",
        # The leaders schedule (chief_church_schedule): who is away, asking and answering, things that repeat, and
        # the volunteers' week. Who may read a reason, say yes or read the week is the engine's (church_schedule,
        # church_week), never an area's.
        "who_is_away", "time_off_asks", "check_dates", "serving_week", "ask_time_off", "answer_time_off",
        "take_back_time_off", "add_repeat", "take_off_repeat",
        # An event's volunteers (chief_event_volunteers): how full one event is. Who may read it, and whose names,
        # is the office's own picture's (event_volunteers.picture), never an area's.
        "event_volunteers",
        # The Sunday hub (chief_sunday_hub): who may read a Sunday, set it up or open it for live changes is the
        # hub's own (its wall, Sunday setup's part, the owner and Admin seats), never an area's.
        "this_sunday", "sunday_roles", "give_sunday_role", "take_back_sunday_role", "open_sunday_live_changes",
        # Serving spots (chief_serving_spots): who could take one, asking, offering, taking back and filling.
        # Who may schedule which team is the serving page's own (sunday_planning._scheduler, _place_gate),
        # never an area's.
        "serving_spot", "ask_to_serve", "offer_serving_spot", "take_back_serving_ask", "fill_serving_spots",
        "add_to_serving_team",
        # A group's leaders (chief_group_leads): who may name them is the leaders page's own (church_group_leads.
        # level; Everyone who leads, a manager seat), never an area's.
        "everyone_who_leads", "group_leaders", "set_group_lead", "add_group_co_leader", "set_group_answers_to",
        # Who does what (chief_whos_who, M-15): any login; church_whos_who.answer walls what each sees.
        "whos_who",
        # The guidebook (chief_guidebook, M-15): any login; church_guidebook walls each chapter and how-to by the
        # screens' own `sees`.
        "guidebook",
        # The church's documents (chief_church_documents, M-17): any login; church_documents.login_sees walls
        # each document as the library does.
        "church_documents",
        # A church's answers to the guided questions (chief_guide_answer, M-15): any login; church_guide_answers
        # checks who answers what on every save (the pastor and Admins any, a Manager its chapters, a leader its team).
        "guide_answer",
        # Church job descriptions (chief_church_jobs): whose job something is, someone's job, a draft, and
        # writing one. Who may read or write whose is church_over's, never an area's.
        "whose_job", "job_of", "draft_job_description", "set_job_description", "undo_job_description",
        # One sheet per person (chief_church_sheet): a login's sheet, the church's jobs, and making a job that
        # isn't ready-made. Who may read whose sheet and who sets jobs up (the owner, an Admin, or whoever the
        # owner gave "Sets up jobs and people's sheets") is the handlers', through church_sheet's and
        # church_job_defs' own checks: never an area's, and never the owner's alone, so they aren't in OWNERS.
        "sheet_of", "list_money_asks", "list_church_jobs", "draft_church_job", "save_church_job", "remove_church_job",
        # The standard start (chief_church_structure): the office team drafted for review, and the standing
        # check. The same people as the jobs, by the handlers' own check (church_job_defs.editor): never an
        # area's, and never the owner's alone, so they aren't in OWNERS either.
        "draft_church_structure", "church_structure_status",
        # Moving a church's duty, and putting one back (chief_duties): the owner's and admins', and whoever is
        # over the office's lanes for the Managers under them (Kevin, 2026-11-17: "make sure Jessica has ability
        # to request things from chief in regards to admins etc like I would as well"). The handler decides who
        # may (church_duties.overseer_refusal), never an area: everyone else hears it's the owner's or an admin's.
        "move_duty", "undo_duty",
        # The office team's week and the monthly report's draft (chief_office): the handlers keep them to whoever
        # is over the lanes or gathers the report, the owner and the admins, as the pages do.
        "team_week", "monthly_report_draft")},
    # People & care: the church's people, their care and their follow-up.
    **{v: PEOPLE for v in (
        "create_contact", "update_contact", "update_contact_status", "update_contact_health", "delete_contact",
        "log_activity", "draft_nurture", "draft_shepherd_moves",
        # Needs a look (chief_inbound): a held card's verdict; the handler keeps it to a Manager seat and up.
        "mark_real_person", "mark_not_a_guest", "undo_inbound_decision")},
    "contact_deep_dive": PEOPLE + ("kids_youth", "groups_classes"),
    "church_people": PEOPLE + ("kids_youth", "groups_classes", "office"),
    # The drafts waiting for a yes, the inbox, and bulk mail.
    **{v: WITH_PEOPLE for v in (
        "approve_draft", "dismiss_draft", "edit_draft", "rewrite_draft", "bulk_approve", "bulk_dismiss",
        "mark_reply_read")},
    "mark_sms_read": TEXTS,
    "batch_email": BULK,
    # Groups & classes.
    **{v: CLASSES for v in (
        "create_course", "inspect_course", "save_course_content", "save_lesson_slides", "enroll_student",
        "publish_course")},
    # Worship & media.
    **{v: MEDIA for v in ("create_video", "inspect_video", "revise_video", "render_video", "publish_sermon",
                           "set_series_cover", "set_sermon_picture", "set_current_series")},
    **{v: MEDIA + SITE for v in ("generate_image", "find_images", "design_flyer")},
    # Website & outreach: the site, its forms, the marketing desk, campaigns.
    **{v: SITE for v in (
        "edit_site_text", "revert_site_text", "check_site", "site_health", "publish_to_site", "add_testimonial",
        "remove_testimonial", "add_faq", "view_website", "study_website", "capture_website_references",
        "create_client_form", "update_client_form", "list_client_forms", "marketing_desk", "marketing_new_post",
        "marketing_edit_post", "marketing_skip_post", "marketing_replan", "marketing_post_now", "plan_campaign",
        "launch_campaign", "pause_campaign", "campaign_status", "plan_content", "capture_idea",
        "post_image", "post_clip")},
    # Office: the phone and email setup's state, the calendar's hours,
    # documents and templates, the church's roles.
    **{v: OFFICE for v in (
        "sms_status", "email_setup_status", "set_availability_day", "set_availability_override",
        "add_block_range", "remove_block_range", "set_slot_granularity", "set_lead_time", "draft_contract",
        "contract_pdf", "save_email_template", "compose_template", "adjust_template", "draft_church_role",
        # Asking one of the church's people into a role, and taking them off (chief_church_roles): the Office's,
        # as drafting a role is; the handlers keep the Leaders & roles page's seat (a Manager and up).
        "ask_into_role", "take_off_role",
        # A new church's move (chief_move_in): the office's, as the Move-in room is.
        "move_in_status", "fill_move_in", "undo_move_in_fill")},
    # Giving & money: gifts, invoices, payments, the books, prices and stock.
    **{v: MONEY for v in (
        "giving_statement", "giving_statements_run", "growth_report", "save_growth_record", "create_invoice",
        "send_invoice", "mark_invoice_paid", "delete_invoice", "void_invoice", "archive_invoice", "restore_invoice",
        "cancel_recurring_invoice", "generate_payment_link", "show_revenue", "send_report", "review_books",
        "list_bookkeeping_proposals", "approve_bookkeeping_proposal", "reject_bookkeeping_proposal",
        "search_transactions", "reconcile_books", "undo_reconcile_books", "bank_to_file", "file_bank_rows",
        "undo_file_bank_rows", "giving_deposits", "match_giving_deposits", "unmatch_giving_deposits", "bills",
        "match_bill_payment", "unmatch_bill_payment", "add_bill", "remove_bill",
        "giving_counts", "record_service_gifts", "undo_service_gifts", "giving_summary",
        "expense_categories", "set_expense_category", "save_category_rule", "undo_category_change",
        "set_expense_line",
        "fund_status", "set_fund",
        "find_fund_payments", "place_fund_payments", "unplace_fund_payments", "bank_history", "log_expense", "list_expenses", "update_expense", "delete_expense", "grant_balance", "consume_balance",
        "check_balance", "log_time", "bill_time_to_retainer", "unbilled_time", "write_off_time", "create_product",
        "update_product", "list_products", "create_offering", "update_offering", "archive_offering",
        "list_offerings", "offering_readiness", "setup_store", "check_inventory", "adjust_stock",
        "set_reorder_plan", "draft_purchase_order", "send_purchase_order")},
}
# The owner's and admins' alone: the business's settings, strategy and
# knowledge, Chief's own memory and recall, missions and agents that run
# later as the owner, the phone number and payments setup, builds and
# errands. Listed so that a new verb is placed on purpose: a test fails
# until every verb Chief has is in VERBS or here.
OWNERS = frozenset({
    # Switching a church's mail over (chief_church_mail): the owner's alone.
    "switch_on_church_mail",
    # Changing a church's leaders map, its waiting changes and its ready-mades (chief_map), the same.
    "change_map", "draft_map", "undo_map_change", "apply_map_change", "discard_map_change", "adopt_template",
    # Reading and answering what the office suggested (church_map_asks), the same.
    "list_asks", "answer_ask", "undo_ask",
    # The old straight-to-Facebook verb, retired 2026-12-07 (meta_retired.py): it refuses
    # and posts nothing, so no church area offers it; it stays placed for the dispatch map.
    "publish_post",
    # A minister's housing allowance: the owner's alone (the handlers refuse admins too).
    "housing_allowance_status", "set_housing_allowance", "log_housing_entry", "delete_housing_entry",
    "find_housing_payments", "attach_housing_payments", "detach_housing_payments",
    "abandon_mission", "accept_module_spec", "acknowledge_follow_up", "add_module_field", "add_voice_rule",
    "adopt_business_rule", "advance_business_phase", "advance_mission", "advance_phase", "agentcard_wallet",
    "analyze_trends", "approve_errand", "assignment_status", "business_session_summary",
    "capture_business_knowledge", "catch_up", "change_offer", "check_module", "choose_workspace", "close_case",
    "complete_business_track", "complete_strategy_track", "confirm_workflow_step",
    "connected_agent_assignments", "correct_business_knowledge", "create_assignment", "create_growth_objective",
    "delegate_to_agent", "enqueue_job", "ensure_module", "errand_status", "forget", "generate_briefing",
    "generate_insights", "grant_standing_permission", "lane_wallet", "learn_business", "link_wallet_pilot",
    "list_connected_agents", "make_offer", "mission_status", "open_case", "plan_errand",
    "propose_brand_kit_from_context", "propose_business_from_idea", "propose_mission",
    "propose_module_from_intake", "propose_voice_rule", "provision_sms_number", "publish_booking_page",
    "queue_build_request", "record_edit_pattern", "reject_module_spec", "team_conversations",
    "release_sms_number", "remember", "review_memories", "remove_business_rule", "remove_voice_rule", "rename_term",
    "respond_work_order", "responsibility_status", "restore_previous_site", "restore_sms_number",
    "revoke_standing_permission", "run_agent", "run_market_research", "save_business_model",
    "save_business_phase", "save_launch_plan", "save_packages", "save_phase", "save_pricing",
    "save_projections", "save_swot", "search_ledger", "session_summary", "set_business_policy",
    "set_business_timezone", "set_giving", "set_member_app", "set_module_feel", "set_refer_a_friend",
    "set_site_capability", "set_sms_alerts", "set_sms_keyword", "show_blueprint",
    "start_business_responsibility", "start_design_session", "start_mission", "stop_assignment", "stop_errand",
    "submit_work_order", "switch_layout", "switch_workspace", "undo_last", "update_business_profile_field",
    "update_practitioner_profile_field", "update_voice_profile", "update_voice_sample", "update_voice_style",
    "upgrade_module_archetype", "use_browser_hand", "what_undo"
})
# The views of show_view that are money.
MONEY_VIEWS = {"invoices", "products"}
# Giving as its own tick (church_money_ticks): a login that only SEES giving
# has a Chief that reads money and changes none of it. These are the money
# verbs that only read; every other verb placed in MONEY is a change, and is
# refused unless the tick is Work or Lead. (The handlers ask the money gate
# again, part by part: who gave, the bank. This is the first filter.)
MONEY_READS = frozenset({
    "giving_statement", "giving_statements_run", "growth_report", "show_revenue", "review_books",
    "list_bookkeeping_proposals", "search_transactions", "bank_to_file", "giving_deposits", "bills",
    "giving_counts", "giving_summary", "expense_categories", "fund_status", "find_fund_payments", "bank_history",
    "list_expenses",
    "check_balance", "unbilled_time", "list_products", "list_offerings", "offering_readiness", "check_inventory",
    "show_view"})
# THE ONLY money verbs a giving tick's Chief runs: the ones whose handlers
# ask the money gate themselves, at the right part and the right need (the
# counts and the statements: chief_giving_counts, chief_giving_actions).
# Every other money verb stays the owner's and the Admins', as before the
# tick: several of them have an HTTP door that is the owner's alone
# (approving a bookkeeping proposal), read the bank, or name givers, and a
# Chief verb is never wider than its door. A verb is added here only with a
# handler that asks church_money_gate.
TICK_VERBS = frozenset({"giving_counts", "record_service_gifts", "undo_service_gifts", "giving_statement",
                        "giving_statements_run", "giving_summary"})

# Events and timeline entries that are money.
MONEY_EVENT = re.compile(r"^(giv|gift|donat|pledge|invoice|payment|paid|pay_|payout|refund|charge|order|product_sold|"
                         r"stripe|expense|subscription|balance|purchase|revenue|recurring_gift)", re.I)
MONEY_ENTRY_KINDS = {"invoice", "order", "balance", "time"}
MONEY_SUMMARY = ("open_invoices", "open_invoice_total", "unbilled_minutes", "balances")
MONEY_TEXT = re.compile(r"(\$\s?\d|\bgift|\bgave\b|\bdonat|\binvoice|\bpayment|\bpaid\b|\brefund|\bpayout|"
                        r"\bgiving\b|\btith|\boffering)", re.I)


def mode() -> str:
    m = (os.environ.get("CHIEF_AREAS") or "on").strip().lower()
    return m if m in ("off", "on") else "on"


# ─── Whose login, and which areas ─────────────────────────────────────

CACHE_SECONDS = 60
_CACHE: Dict[Tuple[str, str], Tuple[float, Optional[Dict[str, Any]]]] = {}


def scope_for(business_id: Any, user_id: Any, owner_id: Any = None) -> Optional[Dict[str, Any]]:
    """{areas, role, lane} for a login Chief keeps to its areas, or None for
    everything: the owner, an admin, a business that isn't a church, a
    login nothing places yet, the switch off, or no login at all (the
    scheduler). Kept a minute a replica, the way the menu's view is."""
    if mode() == "off" or not business_id or not user_id or (owner_id and str(owner_id) == str(user_id)):
        return None
    key = (str(business_id), str(user_id))
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        scope = _read_scope(*key)
    except Exception:  # noqa: BLE001 — a failed read keeps today's Chief, for the menu's reason
        logger.warning("chief areas: scope read failed (business %s)", key[0][:8])
        return None
    _CACHE[key] = (time.monotonic(), scope)
    return scope


def _read_scope(business_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    import church_areas
    import business_users_router
    try:
        role = business_users_router.role_of(business_id, user_id)
    except Exception:  # noqa: BLE001 — a failed read keeps today's Chief
        logger.warning("chief areas: role read failed (business %s)", business_id[:8])
        return None
    if not role or role == "owner" or role in church_areas.KEEPS_ALL:
        return None
    view = church_areas.my_areas(business_id, user_id, role)
    areas = (view or {}).get("areas")
    if not isinstance(areas, list):
        return None
    areas = [a for a in church_areas.AREA_ORDER if a in areas]
    scope = {"areas": areas, "role": role, "lane": church_areas.lane_of(role, areas, business_id)}
    # The giving tick: what the owner ticked on this login's sheet. With
    # "who gave" the login's Chief reads Giving & money whole; without it
    # the money verbs are let through to their own gates (the books, the
    # bills) but Chief's context stays trimmed of gifts and givers.
    try:
        import church_money_ticks
        tick = church_money_ticks.holder(business_id, user_id)
    except Exception:  # noqa: BLE001 — couldn't tell: no tick
        tick = None
    if tick:
        # The areas are NOT widened: Chief's own context stays trimmed of
        # money for this login (kept a minute a replica, like every scope:
        # a tick given or taken reaches Chief within the minute).
        scope["money"] = {"level": tick["level"], "can_work": tick["can_work"], "who_gave": tick["who_gave"],
                          "bank": tick["bank"]}
    return scope


# ─── When the money rows don't open for this login ───────────────────
# M-23 step 3: a church's money rows (gifts, invoices, the bank, the books)
# open in the database for the owner, an Admin, the accountant and a login
# the owner gave Giving & money (a tick), and for nobody else; an area never
# opens them. Chief's own reads in a chat turn go out as the login (_sb), so
# for anyone else they come back empty, and an empty list reads like "$0
# this month". The database's own guard is asked, as the login, once a
# minute: HIDDEN, and Chief is told money is hidden from this login (not
# zero), its money is trimmed from the context, and its money verbs are
# refused. Set once per chat turn (MONEY_HIDDEN); None everywhere else.

HIDDEN = "hidden"        # the database keeps this login out of the money rows
UNKNOWN = "unknown"      # couldn't be told: Chief says so rather than "zero"
OPEN = "open"            # the database lets this login in (the texts by a duty, say), whatever its areas
MONEY_HIDDEN: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("chief_money_hidden", default=None)
_MONEY_CACHE: Dict[Tuple[str, str], Tuple[float, Optional[str]]] = {}

# The business types the money wall stands in front of: ministry_finance_walled
# (supabase/APPLY-2026-11-18-church-money-holders.sql), normalized the same
# way. __tests__/test_chief_money_hidden.py holds this to the SQL's list.
WALLED_TYPES = frozenset({
    "ministry", "ministries", "church", "churches", "pastor", "parachurch", "faith", "faith_based", "religious",
    "religious_org", "synagogue", "mosque", "temple", "congregation", "nonprofit", "non_profit", "not_for_profit",
    "nonprofit_org",
})


def walled_type(business_type: Any) -> bool:
    """Whether the money wall stands in front of a business of this type."""
    return re.sub(r"[-\s]+", "_", str(business_type or "").strip()).lower() in WALLED_TYPES


def money_view(business_id: Any, user_id: Any) -> Optional[str]:
    """HIDDEN when the database keeps this login out of this business's
    money rows, UNKNOWN when that couldn't be read, and None when Chief
    reads money as it always has: the owner, a business the money wall
    isn't in front of, no login or no token (the server's own reads), or a
    login the wall lets in. Asked as the login (the turn's token), kept a
    minute a replica; an UNKNOWN isn't kept."""
    if not business_id or not user_id:
        return None
    key = (str(business_id), str(user_id))
    hit = _MONEY_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    view = _read_money_view(*key)
    if view != UNKNOWN:
        _MONEY_CACHE[key] = (time.monotonic(), view)
    return view


def _read_money_view(business_id: str, user_id: str) -> Optional[str]:
    import sb_clients
    from urllib.parse import quote
    jwt = sb_clients.get_current_user_jwt()
    if not jwt:
        return None                      # the server's own reads see every row
    try:
        rows = sb_clients.sb_get_as_service(
            f"/businesses?id=eq.{quote(business_id, safe='')}&select=owner_id,type&limit=1")
    except Exception:  # noqa: BLE001
        rows = None
    if not isinstance(rows, list):
        logger.warning("chief areas: money view, business read failed (business %s)", business_id[:8])
        return UNKNOWN
    if not rows:
        return None
    if str(rows[0].get("owner_id") or "") == user_id or not walled_type(rows[0].get("type")):
        return None
    try:
        said = sb_clients.sb_post_as_user("/rpc/ministry_finance_guard", {"b_id": business_id}, jwt)
    except Exception:  # noqa: BLE001
        said = None
    if said is True:
        return None
    if said is False:
        return HIDDEN
    logger.warning("chief areas: money view, guard read failed (business %s)", business_id[:8])
    return UNKNOWN


def money_hidden() -> bool:
    """This turn's login can't read the money rows."""
    return MONEY_HIDDEN.get() == HIDDEN


def _no_money(scope: Optional[Dict[str, Any]]) -> bool:
    """This turn's Chief keeps money out: the login's lane hasn't Giving &
    money, or the database keeps the login out of the money rows."""
    return money_hidden() or (scope is not None and not has(scope, *MONEY))


def _money_verb(verb: str, action: Optional[Dict[str, Any]]) -> bool:
    if areas_of(verb, action) == MONEY:
        return True
    if verb == "schedule_action":
        inner = (action or {}).get("action")
        return isinstance(inner, dict) and _money_verb(str(inner.get("type") or ""), inner)
    return False


MONEY_HIDDEN_REFUSAL = ("Giving & money isn't open to this login, so Chief doesn't read or change money for it. The "
                        "owner or an Admin can do this.")
MONEY_HIDDEN_LINE = ("Money isn't open to this login: the church's gifts, giving, invoices, payments, the bank and the "
                     "books don't show for it, so anything about money that looks empty or zero is hidden from this "
                     "login, not zero. Never state a money figure or total for it, \"$0\" and \"nothing came in\" "
                     "included. If asked, say that Giving & money isn't open to this login, and that the owner or an "
                     "Admin can answer.")
MONEY_UNKNOWN_LINE = ("Whether this login can read the money records couldn't be checked this turn: if a money "
                      "figure looks empty or zero, say you couldn't read it, never that it's zero.")


# ─── When the texts or the email replies don't open for this login ───
# M-23 step 3, group 2: at a church a login's texts and email replies open in
# the database by area (texts_reach says who, reading what the rule
# reads). Chief's reads of them in a chat turn go out as the login (_sb), so
# for a login they don't open for they come back empty, and an empty list
# reads like "nobody texted". Asked once a minute per login: HIDDEN, and the
# rows come out of the context, Chief is told they're hidden (not none), and
# mark_sms_read / mark_reply_read are refused in words. OPEN when the database
# lets the login in, by an area or by a duty it holds (the weekly text, first
# guests, the church email): Chief reads them as the Texts page shows them.
# Set once per chat turn (INBOX); None everywhere else.

INBOX: contextvars.ContextVar[Optional[Dict[str, Optional[str]]]] = contextvars.ContextVar("chief_inbox", default=None)
_INBOX_CACHE: Dict[Tuple[str, str], Tuple[float, Optional[Dict[str, Optional[str]]]]] = {}
_INBOX_VERBS = {"mark_sms_read": "texts", "mark_reply_read": "replies"}


def inbox_view(business_id: Any, user_id: Any) -> Optional[Dict[str, Optional[str]]]:
    """{texts, replies}, each HIDDEN when the database keeps this login out
    of them, OPEN when it lets it in, UNKNOWN when that couldn't be read; None
    in whole when Chief reads both as it always has: no login or no token
    (the server's own reads), the owner, or a business behind no church wall.
    Kept a minute a replica; an UNKNOWN isn't kept."""
    if not business_id or not user_id:
        return None
    key = (str(business_id), str(user_id))
    hit = _INBOX_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    view = _read_inbox_view(*key)
    if not (isinstance(view, dict) and UNKNOWN in view.values()):
        _INBOX_CACHE[key] = (time.monotonic(), view)
    return view


def _read_inbox_view(business_id: str, user_id: str) -> Optional[Dict[str, Optional[str]]]:
    import sb_clients
    if not sb_clients.get_current_user_jwt():
        return None                      # the server's own reads see every row
    import texts_reach
    try:
        st = texts_reach.standing(business_id, user_id)
    except Exception:  # noqa: BLE001 — couldn't tell: Chief says so rather than "none"
        logger.warning("chief areas: inbox view read failed (business %s)", business_id[:8])
        return {"texts": UNKNOWN, "replies": UNKNOWN}
    if st is None:
        return None
    return {"texts": OPEN if texts_reach.texts_open(st) else HIDDEN,
            "replies": OPEN if texts_reach.replies_open(st) else HIDDEN}


def _inbox(part: str) -> Optional[str]:
    return (INBOX.get() or {}).get(part)


def inbox_closed() -> bool:
    """The database keeps this turn's login out of the texts or the email replies."""
    return HIDDEN in (INBOX.get() or {}).values()


def texts_shown(scope: Optional[Dict[str, Any]]) -> bool:
    """This turn's Chief reads the church's texts: the database lets the login in (by an area or a duty, as the
    Texts page does), or, with no word from it, the login's lane has them."""
    return _inbox("texts") == OPEN or (has(scope, *TEXTS) and _inbox("texts") != HIDDEN)


def replies_shown(scope: Optional[Dict[str, Any]]) -> bool:
    """This turn's Chief reads the email replies: the database lets the login in (by an area or the church email
    duty), or, with no word from it, the login's lane has them."""
    return _inbox("replies") == OPEN or (has(scope, *WITH_PEOPLE) and _inbox("replies") != HIDDEN)


# A person's record (contact_deep_dive) reads these sources; each part that's hidden from this turn's login is
# left out of it, with the events that copy it (a text's preview, an email reply's subject and body).
INBOX_SOURCES = {"texts": "sms_messages", "replies": "email_replies"}
INBOX_EVENTS = {"sms_messages": ("sms_sent", "sms_received"), "email_replies": ("email_replied",)}


def inbox_hidden(scope: Optional[Dict[str, Any]]) -> Set[str]:
    """The person-record sources this turn's login doesn't read: "sms_messages", "email_replies"."""
    return {src for part, src in INBOX_SOURCES.items()
            if not (texts_shown(scope) if part == "texts" else replies_shown(scope))}


def without_inbox_events(events: Any, hidden: Set[str]) -> List[Any]:
    """Events, less the ones that copy a hidden text or email reply."""
    drop = {t for src in hidden for t in INBOX_EVENTS.get(src, ())}
    return [e for e in events or [] if not (isinstance(e, dict) and str(e.get("event_type") or "") in drop)]


def _inbox_verb(verb: str, action: Optional[Dict[str, Any]]) -> Optional[str]:
    if verb in _INBOX_VERBS:
        return _INBOX_VERBS[verb]
    if verb == "schedule_action":
        inner = (action or {}).get("action")
        return _inbox_verb(str(inner.get("type") or ""), inner) if isinstance(inner, dict) else None
    return None


INBOX_REFUSAL = {
    "texts": ("The church's texts aren't open to this login, so Chief doesn't read or mark them for it. People & care, "
              "the Office, the owner or an Admin can do this."),
    "replies": ("The church's email replies aren't open to this login, so Chief doesn't read or mark them for it. "
                "People & care, the Office, Messages & safety, the owner or an Admin can do this."),
}
INBOX_UNKNOWN_LINE = ("Whether this login can read the church's texts and email replies couldn't be checked this turn: "
                      "if they look empty, say you couldn't read them, never that nobody texted or wrote.")


def _inbox_line(scope: Optional[Dict[str, Any]]) -> Optional[str]:
    """The prompt's word when the texts or the replies are out of this login's context."""
    texts, replies = not texts_shown(scope), not replies_shown(scope)
    if not (texts or replies):
        return None
    what = ("The church's texts and email replies aren't" if texts and replies
            else "The church's texts aren't" if texts else "The church's email replies aren't")
    line = (f"{what} open to this login, so they don't show for it: if they look empty, they're hidden from this "
            "login, not missing. Never say nobody texted or wrote. If asked, say whose they are (texts: People & "
            "care and the Office; email replies: those two and Messages & safety), and that the owner or an Admin "
            "can open them in Logins & areas.")
    if texts and scope is not None and "worship_media" in scope["areas"]:
        line += " The Texts page shows this login its volunteers' conversations."
    return line


def forget(business_id: Any = None) -> None:
    """Drop the kept scopes and speakers (a test, or a pick just saved)."""
    for cache in (_CACHE, _WHO_CACHE, _MONEY_CACHE, _INBOX_CACHE):
        for k in [k for k in cache if business_id is None or k[0] == str(business_id)]:
            cache.pop(k, None)


def has(scope: Optional[Dict[str, Any]], *areas: str) -> bool:
    """Whether this login works in any of these areas (everything, with no
    scope)."""
    return scope is None or any(a in scope["areas"] for a in areas)


# ─── Words ────────────────────────────────────────────────────────────

def label(area: str) -> str:
    import church_areas
    return (church_areas.AREAS.get(area) or {}).get("label") or area


def _list(words: List[str]) -> str:
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def lane_words(scope: Dict[str, Any]) -> str:
    import church_areas
    lane = church_areas.LANES.get(scope.get("lane") or "") or {}
    return lane.get("label") or ""


def areas_words(scope: Dict[str, Any]) -> str:
    return _list([label(a) for a in scope["areas"]])


# ─── The gate ─────────────────────────────────────────────────────────

def areas_of(verb: str, action: Optional[Dict[str, Any]] = None) -> Optional[Tuple[str, ...]]:
    """The areas a verb (with its arguments) belongs to; None: the owner's
    and admins'."""
    needs = VERBS.get(verb or "")
    if needs is None and (verb or "").startswith("propose_"):
        import action_proposals   # a proposal is the verb it proposes
        inner = action_proposals.PROPOSALS.get(verb)
        needs = VERBS.get(inner[0]) if inner else None
    if needs and verb == "show_view" and str((action or {}).get("view") or "").strip().lower() in MONEY_VIEWS:
        return MONEY
    return needs


def refusal(verb: str, action: Optional[Dict[str, Any]], scope: Optional[Dict[str, Any]]) -> Optional[str]:
    """Why this login's Chief won't do this, in words it can pass on; None
    when it may."""
    if money_hidden() and _money_verb(verb, action):
        return MONEY_HIDDEN_REFUSAL      # the database keeps this login out of money, whatever its areas
    part = _inbox_verb(verb, action)
    if part and _inbox(part) == HIDDEN:
        return INBOX_REFUSAL[part]       # the database keeps this login out of them, whatever its areas
    if verb in _INBOX_VERBS and _inbox(part) == OPEN:
        return None                      # the database lets this login in: a duty it holds, say
    if scope is None:
        return None
    needs = areas_of(verb, action)
    tick = scope.get("money")
    if needs == MONEY and tick:
        if verb not in TICK_VERBS:
            return ("That part of Giving & money is the owner's or an admin's to ask Chief for. For this login "
                    "Chief reads the giving counts and statements, and records Sunday's gifts when its giving "
                    "is Work. The rest is on its own pages.")
        if verb not in MONEY_READS and not tick.get("can_work"):
            return ("This login sees Giving & money but doesn't change it. The owner, an admin or whoever works "
                    "giving does that.")
        return None                      # its own gate decides the rest: who gave
    if needs and (ALL in needs or has(scope, *needs)):
        if verb == "schedule_action":
            inner = (action or {}).get("action")
            if isinstance(inner, dict):
                return refusal(str(inner.get("type") or ""), inner, scope)
        return None
    mine = areas_words(scope)
    if not needs:
        return (f"That's for the church's owner or an admin, not this login. This login works in {mine}. "
                "Ask the owner or an admin to do it.")
    theirs = _list([label(a) for a in needs])
    if needs == MONEY:
        # Not "or the treasurer": the one asking may be the church's treasurer on a login the owner
        # hasn't opened money to yet.
        return (f"That's {theirs}: it isn't open to this login, and the owner or an Admin handles it. This login "
                f"works in {mine}, and Chief doesn't read or change money for it.")
    return (f"That's {theirs}, outside this login's areas ({mine}). Ask whoever has {theirs}, the owner or "
            "an admin.")


# ─── A list that already has a place ──────────────────────────────────
# Kevin, 2026-11-17: "Laquesha couldn't make event volunteer list." Her
# Chief tried to make a new list (a room: the owner's and admins'), when the
# church's events room (an event_roster module) already holds each event's
# volunteer roles and who's on them, and every office login adds to it
# (create_module_entry is everyone's). When a lane's new list is refused
# and it's an event's volunteers or sign-ups, the refusal says where it goes.

ROOM_BUILDERS = frozenset({"propose_module_from_intake", "ensure_module", "add_module_field"})
_EVENTISH = re.compile(r"\b(events?|volunteers?|volunteering|serv(?:e|es|ing|ers?)|sign[- ]?ups?|rosters?|"
                       r"helpers?|ushers?|greeters?|outreach|festivals?|picnics?|retreats?|rsvps?)\b", re.I)


def _asked(action: Optional[Dict[str, Any]]) -> str:
    a = action or {}
    return " ".join(str(a.get(k)) for k in ("intake_excerpt", "module_name", "module", "name", "label",
                                            "description") if isinstance(a.get(k), str))


def events_rooms(business_id: Any) -> List[Dict[str, Any]]:
    """The church's active events rooms (event_roster), read as the server,
    pinned to it. [] when there are none or the read fails."""
    try:
        import events_rsvp_router
        return [m for m in events_rsvp_router.roster_modules_for(str(business_id)) if isinstance(m, dict)]
    except Exception:  # noqa: BLE001 — no hint rather than no answer
        logger.warning("chief areas: events rooms read failed (business %s)", str(business_id)[:8])
        return []


def room_hint(business_id: Any, verb: str, action: Optional[Dict[str, Any]],
              scope: Optional[Dict[str, Any]]) -> Optional[str]:
    """What a lane's login is told instead, when Chief's new list for an
    event's volunteers or sign-ups was refused and the church already has
    an events room: that the list goes on the event there, and that Chief
    can put it there. None otherwise (the refusal stands as it is)."""
    if scope is None or verb not in ROOM_BUILDERS or not business_id or not _EVENTISH.search(_asked(action)):
        return None
    rooms = events_rooms(business_id)
    if not rooms:
        return None
    room = _plain(rooms[0].get("name")) or "Events"
    return (f"A new list is for the church's owner or an admin to make, but this one has a place already: "
            f"{room} holds each event with the volunteer roles it needs and who's serving. Chief can add the "
            f"event there now, with its roles: say the event, its date and the roles. Or open {room} and add it.")


def current() -> Optional[Dict[str, Any]]:
    return TURN.get()


# ─── What the prompt sees ─────────────────────────────────────────────

def _money_event(e: Dict[str, Any]) -> bool:
    if not isinstance(e, dict):
        return False
    kind = str(e.get("event_type") or e.get("type") or e.get("kind") or "")
    if MONEY_EVENT.match(kind):
        return True
    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    return any(k in data for k in ("amount", "amount_cents", "total", "gift_id", "invoice_id", "payment_id"))


def _moneyish(row: Any) -> bool:
    """A draft, a notification or a line whose words are about money."""
    if not isinstance(row, dict):
        return bool(MONEY_TEXT.search(str(row or "")))
    text = " ".join(str(row.get(k) or "") for k in ("type", "kind", "action_type", "draft_type", "category",
                                                    "subject", "title", "message", "body", "label"))
    return bool(MONEY_TEXT.search(text) or MONEY_EVENT.match(str(row.get("type") or row.get("action_type") or "")))


def trim_context(ctx: Dict[str, Any], scope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The context with only what this login's Chief may read. Unchanged
    with no scope, unless the money rows, the texts or the email replies
    don't open for this login (money_hidden, inbox_closed): then only those
    come out."""
    if (scope is None and not money_hidden() and not inbox_closed()) or not isinstance(ctx, dict):
        return ctx
    out = dict(ctx)
    if not texts_shown(scope):
        out["sms_messages"] = []
        out["sms_hidden"] = True
    if not replies_shown(scope):
        out["email_replies"] = []
        out["email_replies_withheld"] = 0
    hidden = inbox_hidden(scope)
    if hidden and "events" in out:
        out["events"] = without_inbox_events(out.get("events"), hidden)
    money = not _no_money(scope)
    if not money:
        for k in ("open_invoices", "products", "offerings"):
            out[k] = []
            out[f"{k}_complete"] = False
        out["events"] = [e for e in out.get("events") or [] if not _money_event(e)]
        out["projects"] = [{**p, "value": 0} for p in out.get("projects") or [] if isinstance(p, dict)]
        for k in ("strategy_track", "business_track"):
            out[k] = None
        if scope is None:
            # Nothing keeps this login to a lane: the queue keeps all but its money.
            queue = [q for q in out.get("queue") or [] if not _moneyish(q)]
            if len(queue) != len(out.get("queue") or []):
                out["queue_total"] = len(queue)
                out["queue_kinds"] = None
            out["queue"] = queue
            return out
    if scope is None:
        return out                       # only the texts or the replies came out
    people = has(scope, *WITH_PEOPLE)
    # The owner's own memory and the owner's desk: their standing
    # instructions still bind every login, the rest is theirs.
    import chief_of_staff
    out["memories"] = [m for m in out.get("memories") or [] if chief_of_staff._is_owner_standing_instruction(m)]
    out["memories_for_message"] = []
    for k in ("notifications", "insights", "open_missions", "open_assignments", "open_cases", "learning_lines",
              "recent_queue_24h", "auto_recent"):
        if k in out:
            out[k] = [] if isinstance(out[k], list) else None
    if people:
        queue = [q for q in out.get("queue") or [] if money or not _moneyish(q)]
    else:
        queue = []                       # its texts and replies came out above
    if len(queue) != len(out.get("queue") or []) or not people:
        out["queue_total"] = len(queue)
        out["queue_kinds"] = None
    out["queue"] = queue
    if not has(scope, *PEOPLE):
        out["at_risk"] = []
    out["chief_area_scope"] = scope
    return out


def trim_sources(vals: Dict[str, Any], scope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The turn's extra sources (chief_of_staff._context_sources), trimmed
    the same way: no bank or forecast without Giving, none of the owner's
    habits or time, the people the owner is drifting from only for People &
    care. With no scope, only the bank and forecast come out, and only when
    the money rows don't open for this login."""
    if scope is None and not money_hidden():
        return vals
    out = dict(vals)
    if _no_money(scope):
        out["bookkeeping_block"] = ""
        out["forecast"] = None
    if scope is None:
        return out
    for k, empty in (("habit_block", ""), ("time_block", ""), ("mentor_active", False)):
        if k in out:
            out[k] = empty
    if not has(scope, *PEOPLE) and "relationship_insights" in out:
        out["relationship_insights"] = []
    return out


def trim_view(view_detail: Any, scope: Optional[Dict[str, Any]]) -> Any:
    """The record on screen, without its money for a login with no Giving."""
    if not _no_money(scope) or not isinstance(view_detail, dict):
        return view_detail
    out = dict(view_detail)
    for k, v in view_detail.items():
        if isinstance(v, list) and k.endswith("events"):
            out[k] = [e for e in v if not _money_event(e)]
        elif isinstance(v, list) and k.endswith("queue"):
            out[k] = [q for q in v if not _moneyish(q)]
        elif k in ("invoices", "contact_invoices", "orders", "payments", "ledger", "balances"):
            out[k] = []
    return out


def trim_result(verb: str, result: Any, scope: Optional[Dict[str, Any]]) -> Any:
    """A read's result, without money for a login with no Giving: a person's
    deep dive shows their care, never what they gave."""
    if not _no_money(scope) or not isinstance(result, dict) or verb != "contact_deep_dive":
        return result
    out = dict(result)
    entries = [e for e in result.get("timeline") or [] if (e or {}).get("kind") not in MONEY_ENTRY_KINDS]
    summary = {k: v for k, v in (result.get("summary") or {}).items() if k not in MONEY_SUMMARY}
    if isinstance(summary.get("by_kind"), dict):
        summary["by_kind"] = {k: v for k, v in summary["by_kind"].items() if k not in MONEY_ENTRY_KINDS}
    out.update(timeline=entries, summary=summary,
               events=[e for e in result.get("events") or [] if not _money_event(e)],
               queue_history=[q for q in result.get("queue_history") or [] if not _moneyish(q)])
    try:
        import client_timeline
        out["timeline_text"] = client_timeline.narrate({"contact": result.get("contact") or {}, "summary": summary,
                                                       "entries": entries})
    except Exception:  # noqa: BLE001 — no narration rather than one with money in it
        out["timeline_text"] = ""
    return out


def block(scope: Optional[Dict[str, Any]], who: Optional[Dict[str, Any]] = None,
          biz: Optional[Dict[str, Any]] = None) -> str:
    """The prompt's word on whose login this is: who's talking (any login
    that isn't the owner's), and the lane it keeps to. Rides the turn's
    tail: it differs by login, so it never sits in a cached segment."""
    lines = [talking_with(who, biz)] if who is not None else []
    if scope is not None:
        lane = lane_words(scope)
        mine = areas_words(scope)
        lines += [
            "THIS LOGIN — not the owner. " + (f"It has the {lane} lane: " if lane else "It works in: ") + mine + ".",
            "Answer and act within those areas, and with everyone's own work (tasks, notes, the calendar, writing "
            "to people). For any other part of the church, say which area it is and that the owner, an admin or "
            "whoever has that area handles it; don't take it on, and don't guess at what you can't see.",
        ]
        if (who or {}).get("jobs"):
            lines.append(who["jobs"])
        if not has(scope, *MONEY):
            lines.append("Money isn't this login's: you don't see gifts, giving, invoices, payments, the bank or the "
                         "books, and you never say what anyone gave, what came in or what anything costs. If asked, "
                         # Not "or the treasurer": the one asking may be the church's treasurer on a login
                         # the owner hasn't opened money to yet (chief_office.card_for says what to tell them).
                         "say that Giving & money isn't open to this login, and that the owner or an Admin can "
                         "answer.")
        lines.append("The owner's own memories and past conversations aren't shown to this login; don't mention them. "
                     "This login's own earlier conversations with you are theirs: recall_conversation finds them.")
    elif (who or {}).get("jobs"):
        # A login nothing keeps to a lane still has its jobs.
        lines.append(who["jobs"])
    if scope is None or has(scope, *MONEY):
        # The money rows don't open for this login whatever its lane (or it couldn't be told): its
        # reads of money come back empty, which isn't zero. A lane without Giving has its line above.
        if MONEY_HIDDEN.get() == HIDDEN:
            lines.append(MONEY_HIDDEN_LINE)
        elif MONEY_HIDDEN.get() == UNKNOWN:
            lines.append(MONEY_UNKNOWN_LINE)
    # The texts and the email replies, when they're out of this login's context (its lane, or the database).
    inbox = _inbox_line(scope)
    if inbox:
        lines.append(inbox)
    elif UNKNOWN in (INBOX.get() or {}).values():
        lines.append(INBOX_UNKNOWN_LINE)
    if who is not None and _turns_saved():
        # Every login that isn't the owner's (a lane login, an Admin, a seat at any business), and only
        # once it is true: the owner reads the team's conversations with Chief (chief_team_conversations).
        lines.append("This login's conversations with you are saved, and the owner can read them: never call them "
                     "private or say nobody else sees them.")
    return "\n".join(lines) + "\n" if lines else ""


def _turns_saved() -> bool:
    try:
        import chief_turns_by_login
        return chief_turns_by_login.saving()
    except Exception:  # noqa: BLE001
        return False


# ─── Who's talking ────────────────────────────────────────────────────
# Kevin, 2026-10-28 (through kmj-intake-server-60): Love City's new office
# logins were greeted as Kevin, and an email Minnie had Chief send signed
# off as him. Chief says the business's practitioner_name to everyone; a
# login that isn't the owner's is its seat's person
# (business_users_router.seat_person), and one nothing names is no one by
# name, never the owner.

# The turn's speaker (who_for), set once per Chief turn. None: the owner,
# or no login (the scheduler), and nothing changes.
WHO: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("chief_who", default=None)
_WHO_CACHE: Dict[Tuple[str, str], Tuple[float, Optional[Dict[str, Any]]]] = {}


def who_for(business_id: Any, user_id: Any, owner_id: Any = None) -> Optional[Dict[str, Any]]:
    """{role, name, first_name} for a login on a business that isn't its
    owner; name '' when nothing names them. None for the owner, no login,
    or a login with no seat here. Kept a minute a replica."""
    if not business_id or not user_id or (owner_id and str(owner_id) == str(user_id)):
        return None
    key = (str(business_id), str(user_id))
    hit = _WHO_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    import business_users_router
    try:
        role = business_users_router.role_of(*key)
        person = (business_users_router.seat_person(*key) or {}) if role and role != "owner" else {}
    except Exception:  # noqa: BLE001 — a failed read keeps today's Chief (it may be the owner)
        logger.warning("chief areas: who read failed (business %s)", key[0][:8])
        return None
    who = None if not role or role == "owner" else {
        "role": role, "name": _plain(person.get("name")),
        "first_name": _plain(person.get("first_name")) or _plain(person.get("name")).split(" ")[0]}
    _WHO_CACHE[key] = (time.monotonic(), who)
    return who


def turn_for(business_id: Any, user_id: Any) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(the lane scope, who's talking) for one Chief turn. A church login
    that isn't the owner or an Admin also carries `jobs`: its duties, one
    line for the THIS LOGIN block (chief_duties.jobs_line), read fresh each
    turn so a duty just moved shows at once."""
    scope, who = scope_for(business_id, user_id), who_for(business_id, user_id)
    if who is not None and who.get("role") not in ("owner", "admin"):
        line = _jobs(business_id, user_id)
        if line:
            who = {**who, "jobs": line}
    return scope, who


def _jobs(business_id: Any, user_id: Any) -> Optional[str]:
    try:
        import chief_duties
        line = chief_duties.jobs_line(business_id, user_id)
    except Exception:  # noqa: BLE001 — a failed read leaves the line out, never the turn
        logger.warning("chief areas: duties line failed (business %s)", str(business_id)[:8])
        line = None
    # Whoever the owner gave "Sets up jobs and people's sheets" hears it too
    # (chief_church_sheet.grant_line); most logins have no such line.
    try:
        import chief_church_sheet
        more = chief_church_sheet.grant_line(business_id, user_id)
    except Exception:  # noqa: BLE001
        more = None
    return "\n".join(x for x in (line, more) if x) or None


def _plain(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def owner_name(biz: Optional[Dict[str, Any]]) -> str:
    return _plain(((biz or {}).get("settings") or {}).get("practitioner_name"))


def speaker(biz: Optional[Dict[str, Any]], fallback: str = "", *, short: bool = False) -> str:
    """The name Chief greets and writes as: the seat that's talking (their
    first name when short; '' when nothing names them), else the business's
    practitioner_name exactly as before, else the fallback."""
    who = WHO.get()
    if who is None:
        return ((biz or {}).get("settings") or {}).get("practitioner_name", fallback)
    return (who.get("first_name") if short else who.get("name")) or ""


def sender(biz: Optional[Dict[str, Any]], default: str) -> str:
    """Who an email this turn sends is from: the seat that's talking (the
    church's name when nothing names them), else the default as before."""
    who = WHO.get()
    if who is None:
        return default
    return who.get("name") or _plain((biz or {}).get("name")) or default


def signature(sig: Any) -> Any:
    """The church's signature, signed by the seat that's talking: their
    name, without the owner's title. Unchanged for the owner."""
    who = WHO.get()
    if who is None or not isinstance(sig, dict):
        return sig
    return {**sig, "name": who.get("name") or "", "title": ""}


SEAT_WORDS: Dict[str, str] = {"member": "a Member login", "viewer": "a Viewer login"}


def talking_with(who: Dict[str, Any], biz: Optional[Dict[str, Any]] = None) -> str:
    owner = owner_name(biz) or "the owner"
    church = _plain((biz or {}).get("name")) or "the church"
    # M-15 (2026-12-01): a Member seat is a leader or volunteer, not office staff; its card says "a Member
    # login", so this line says the same (it said "an office login" for every seat).
    kind = SEAT_WORDS.get(str(who.get("role") or ""), "an office login")
    if who.get("name"):
        first = who.get("first_name") or who["name"]
        return (f"TALKING WITH: {who['name']}, {kind} on {owner}'s team. This is not {owner}. Call them "
                f"{first}, never {owner}. Anything you write or send for them is from {who['name']}: sign it with "
                f"their name, not {owner}'s.")
    return (f"TALKING WITH: someone with {kind} on {owner}'s team. This is not {owner}. Their name isn't "
            f"on file, so use no name for them and never call them {owner}. Sign anything you write for them "
            f"from {church}, not from {owner}.")
