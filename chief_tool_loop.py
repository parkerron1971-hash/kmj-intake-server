"""
chief_tool_loop.py — Chief reads mid-thought.

Kevin's goal, 2026-08-14: "make Chief a Jarvis of the Solutionist
system … anything that is requested in the system, I want Chief to be
able to do with no problem."

The ceiling on that goal was architectural. A Chief turn wrote its whole
reply FIRST, actions ran after, and a second pass patched the words.
Chief could not look anything up while it thought — so every answer was
limited to what had been pre-stuffed into its context, and every gap
surfaced as "I don't have that loaded" (the invoices transcript), or
worse, a web search over the practitioner's own books. Each incident got
fixed by stuffing one more table into the prompt. That does not scale to
"anything in the system".

This module gives the model TOOLS for the duration of a turn: when it
needs data it does not see, it pauses, calls a read, gets the rows, and
keeps thinking. The loop lives in _call_claude (both branches); this
module owns the two decisions that make it safe:

WHICH TOOLS — the MCP read surface, verbatim. mcp_server.TOOL_SCHEMAS
  is already the audited answer to "which verbs may an agent call, with
  what arguments": every entry is registry-classified `read`, sensitive
  reads never reach it, and its tripwire tests force a human decision
  per verb. Chief's inner loop reuses that surface rather than growing
  a second, driftable list. (show_view is excluded — it is a DISPLAY
  action with a UI side effect, and the one way to put data on the
  practitioner's screen stays the action tag.)

WHAT EXECUTION MEANS — reads only, enforced at dispatch and not by
  trust in the model. A tool_use naming a write verb, a ui verb, or
  anything unregistered is refused with an error result the model can
  read. Handlers run under the practitioner's own JWT (bound to the
  async context by chief_chat), so RLS stays the authority — this loop
  adds reach to the MODEL, never to the ACCOUNT.

WRITES, THE SAME DOOR (2026-09-04). Until now every operation travelled
as an [ACTION:] tag parsed out of prose after the reply — and three
patches existed only because of that: a tolerant JSON repairer for
truncated tags, a second model call to rewrite the reply around real
outcomes (the words were written before anything ran), and a retry with
a SYSTEM CORRECTION when prose claimed an action no tag was emitted
for. The comments on those say the prompt rules are "empirically
ignored". That is the model saying the mechanism is wrong, not the
prompt.

So the reversible verbs an outside agent may already call
(mcp_server.WRITE_TOOL_SCHEMAS — class A, reviewed, never bulk) are
tools on the practitioner's own turn too. What does NOT change is the
door: a write tool call is dispatched through chief_of_staff.
_execute_actions, one action at a time, so reference resolution, the
class-C gate, the policy engine, the undo log and `_authorized_by`
all run exactly as they do for a tag. This module never calls a write
handler directly.

Bounded on purpose: MAX_WRITE_CALLS per turn, separate from the read
budget, and a held verdict (a spoken-confirmation hold, a tainted
turn) spends the whole budget — the model gets one HELD and must ask,
not retry. Image generation is the one Chief-only class-C tool on a
prompted chat turn. It uses the same authorization door, is limited to
one attempt per turn, and is never exposed through external MCP.

A turn that acted through tools skips the recompose call and the
correction retry: the model already saw every result before it wrote
its last sentence, and a tool_use block is unambiguous.
"""
from __future__ import annotations

import contextvars
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

import action_registry
import mcp_server

logger = logging.getLogger("chief")

# Rounds = model requests per turn (1 means no tool use). Calls = total
# tool executions across the turn. Both exist so a model that loops on
# a read cannot spend the practitioner's money doing it.
MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS = 8

# One tool result larger than this is truncated, not trusted: the model
# needs the shape of an answer, and 6000 chars of JSON is a shape.
MAX_RESULT_CHARS = 6000

# Display actions stay actions — one way to put data on the screen.
_EXCLUDED = {"show_view"}

# Writes per turn. Three is a task — "add Ada, put Thursday on the
# calendar, remind me" — and not a loop. Separate from MAX_TOOL_CALLS so
# a model that reads five things can still act.
MAX_WRITE_CALLS = 3

# How many tools the current turn actually called — read by the
# [Chief timing] line so production can see the loop working.
_calls_this_turn: contextvars.ContextVar[int] = contextvars.ContextVar(
    "chief_tool_loop.calls", default=0)
# Whether THIS turn may write through tools. Off by default so every
# caller that never asked (drafts, the fallback brain, tests) keeps
# the read-only loop it had.
_writes_allowed: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "chief_tool_loop.writes_allowed", default=False)
# The full handler results of every write this turn — nav,
# frontend_event and all — so chief_chat can put them in actions_taken
# exactly as a tag action would be. The model only ever sees _shrink().
_writes_this_turn: contextvars.ContextVar[List[Dict[str, Any]]] = contextvars.ContextVar(
    "chief_tool_loop.writes", default=[])
_write_calls: contextvars.ContextVar[int] = contextvars.ContextVar(
    "chief_tool_loop.write_calls", default=0)
# Set when the budget is spent OR a write came back held: one HELD per
# turn, then the model asks instead of retrying.
_writes_closed: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "chief_tool_loop.writes_closed", default=False)
# Set only by a HELD write. The budget closing is different: what's left of
# the request can still become one background plan (2026-09-26, live: nine
# changes asked, three done, "I'll finish the rest in the next pass").
_write_held: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "chief_tool_loop.write_held", default=False)


# WHO IS ACTING (2026-09-04). A chat turn is a practitioner asking, so a
# write through this loop reaches the door as surface="chat",
# prompted=True. The standing agent (chief_agent) runs the same loop on
# nobody's prompt, and must say so, or the policy engine would hand it
# the one exemption it grants a human. Set per turn by reset_turn().
_turn_surface: contextvars.ContextVar[str] = contextvars.ContextVar(
    "chief_tool_loop.surface", default="chat")
_turn_prompted: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "chief_tool_loop.prompted", default=True)


_image_attempted: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "chief_tool_loop.image_attempted", default=False)

# The same read with the same arguments, again, in the same turn. Seen
# live 2026-09-14: catch_up called three times in one turn after "0
# updates" came back, each a full round trip and a model round. An empty
# result reads as "try again" to the model; the answer does not change.
# Reads only — a write repeated on purpose is the practitioner's call.
_reads_this_turn: contextvars.ContextVar[Dict[str, str]] = contextvars.ContextVar(
    "chief_tool_loop.reads", default={})


def reset_turn(writes_allowed: bool = False, *, surface: str = "chat",
               prompted: bool = True) -> None:
    _calls_this_turn.set(0)
    _image_attempted.set(False)
    _reads_this_turn.set({})
    _writes_allowed.set(bool(writes_allowed))
    _writes_this_turn.set([])
    _write_calls.set(0)
    _writes_closed.set(False)
    _write_held.set(False)
    _turn_surface.set(surface or "chat")
    _turn_prompted.set(bool(prompted))
    import chief_site_view
    chief_site_view.reset()
    import chief_lean_brief
    chief_lean_brief.reset_turn()


def calls_this_turn() -> int:
    return _calls_this_turn.get()


def writes_this_turn() -> List[Dict[str, Any]]:
    """The write results of this turn, in order, as chief_chat's
    `taken` list expects them."""
    return list(_writes_this_turn.get())


def writes_allowed() -> bool:
    return bool(_writes_allowed.get())


def _anthropic_shape(t: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": t.get("name"),
        "description": t.get("description") or "",
        "input_schema": t.get("inputSchema") or {"type": "object", "properties": {}},
    }


def read_tool_definitions() -> List[Dict[str, Any]]:
    """The MCP read surface in Anthropic tools shape. Derived per call —
    a verb that loses its registry entry disappears from here the same
    moment it disappears from the agent surface."""
    out: List[Dict[str, Any]] = []
    for t in mcp_server.tool_definitions():
        name = t.get("name")
        if not name or name in _EXCLUDED:
            continue
        out.append(_anthropic_shape(t))
    import agent_coordination
    out += [_anthropic_shape({"name": n, "description": d, "inputSchema": s})
            for n, (d, s) in agent_coordination.CHIEF_TOOLS.items()
            if action_registry.effect(n) == action_registry.READ]
    import chief_site_view
    out.append(chief_site_view.TOOL)  # Chief's own read: its image comes back via run_tool_round.
    import chief_weather
    out.append(chief_weather.TOOL)
    import chief_transactions
    out.append(chief_transactions.TOOL)  # bank rows: sensitive, so Chief's alone
    import housing_allowance
    out.append(housing_allowance.TOOL)  # a minister's own housing costs: the same
    out.append(housing_allowance.FIND_TOOL)  # the bank, for that record: the same
    import funds
    out += [funds.STATUS_TOOL, funds.FIND_TOOL]  # the year's funds and the bank: the same
    import bank_statements
    out += [bank_statements.HISTORY_TOOL]  # which months of the bank the app has: the same
    import chief_file_bank
    out += [chief_file_bank.TO_FILE_TOOL]  # the To review queue by payee: the same
    import expense_categories
    out += [expense_categories.LIST_TOOL]  # the business's own categories and rules: the same
    import giving_deposits
    out += [giving_deposits.STATUS_TOOL]  # the Sunday match and its verification: the same
    import chief_bills
    out += [chief_bills.TOOL]  # the Bills tab (what's owed): the same
    import chief_giving_counts
    out += [chief_giving_counts.TOOL]  # the service counts (giving by service): the same
    import chief_giving_summary
    out += [chief_giving_summary.TOOL]  # what came in over a day or a span, no giver named: the same
    import chief_team_conversations
    out += [chief_team_conversations.TOOL]  # what the team asked Chief: the owner's own login only, so Chief's alone
    import chief_memory_review
    out += [chief_memory_review.TOOL]  # the business's notes checked for tidying: Chief's alone
    import chief_duties
    out += [chief_duties.TOOL]  # a church's duties: needs the signed-in person, so Chief's alone
    import chief_church_assignments
    out += list(chief_church_assignments.TOOLS)  # who is under me, someone's assignments, a one-on-one: the same
    import chief_church_schedule
    out += list(chief_church_schedule.TOOLS)  # who is away, the asks, candidate days, the volunteers' week: the same
    import chief_event_volunteers
    out.append(chief_event_volunteers.TOOL)  # how full one event is: the signed-in login's picture, the same
    import chief_sunday_hub
    out += list(chief_sunday_hub.TOOLS)  # This Sunday, who does what on Sunday: the hub's gates, the same
    import chief_serving_spots
    out.append(chief_serving_spots.TOOL)  # one service's spots and who could take one: the page's gates, the same
    import chief_group_leads
    out += list(chief_group_leads.TOOLS)  # who leads what, one group's leaders: the page's gates, the same
    import chief_whos_who
    out.append(chief_whos_who.TOOL)  # who does what, one read, walled per login (M-15): its handler says where it's off
    import chief_guidebook
    out.append(chief_guidebook.TOOL)  # the guidebook, a chapter a read, walled per login (M-15): the same
    import chief_church_documents
    out.append(chief_church_documents.TOOL)  # what the church's documents say, walled per login (M-17): the same
    import chief_church_jobs
    out += list(chief_church_jobs.TOOLS)  # whose job it is, someone's job, a draft: the same
    import chief_church_sheet
    out += list(chief_church_sheet.TOOLS)  # a person's sheet, the church's jobs, a job's pieces: the same
    import chief_church_structure
    out += list(chief_church_structure.TOOLS)  # the office team's draft and the standing check: the same
    import chief_office
    out += list(chief_office.TOOLS)  # the office team's week and the monthly report's draft: the same
    import chief_move_in
    out += [chief_move_in.TOOL]  # a new church's move: the same
    import chief_church_mail
    out += [chief_church_mail.TOOL]  # a church's own addresses: the same
    import chief_map
    out += [chief_map.LIST_TOOL, chief_map.SEARCH_TOOL]  # a church's leaders map and the ready-mades: the same
    import church_map_asks
    out += [church_map_asks.WORK_TOOL, church_map_asks.LIST_TOOL]  # an office login's work, the team's asks: the same
    return out


def _overflow_to_plan_open() -> bool:
    """After the direct-write budget is spent, may the rest of the
    request still go out as one background plan? Only on the owner's own
    turn, with builds on, when nothing was held, and while this turn can
    still start another work order."""
    if _write_held.get() or not _write_verb_offered('submit_work_order'):
        return False
    from chief_code import turn_scope
    import chief_build_runtime
    scope = turn_scope.get()
    return (bool(scope) and not scope.get('responded')
            and int(scope.get('submitted') or 0) < chief_build_runtime.MAX_ORDERS_PER_TURN)


def _write_verb_offered(name: str) -> bool:
    """May THIS verb be a write tool? The same two gates the agent
    surface applies — the registry is the ceiling (class A, not
    sensitive, not bulk), the reviewed schema table is the floor."""
    if name in ('submit_work_order','respond_work_order'):
        import chief_build_runtime
        return chief_build_runtime.enabled() and _turn_prompted.get()
    if name == "delegate_to_agent":
        return action_registry.effect(name) == action_registry.WRITE and action_registry.reversibility(name) == "A"
    return (name in mcp_server.WRITE_TOOL_SCHEMAS
            and action_registry.may_expose_to_agent(name, allow_writes=True)
            and action_registry.effect(name) == action_registry.WRITE
            and not action_registry.is_bulk(name))


def write_tool_definitions() -> List[Dict[str, Any]]:
    """The reviewed class-A write verbs, Anthropic-shaped. Derived from
    the agent surface's own schema table, not a second list."""
    out: List[Dict[str, Any]] = []
    for name in sorted(mcp_server.WRITE_TOOL_SCHEMAS):
        if not _write_verb_offered(name):
            continue
        description, schema = mcp_server.WRITE_TOOL_SCHEMAS[name]
        out.append(_anthropic_shape(
            {"name": name, "description": description, "inputSchema": schema}))
    import chief_build_runtime
    for name, (description, schema) in chief_build_runtime.BUILD_TOOLS.items():
        if _write_verb_offered(name):
            out.append(_anthropic_shape({'name':name,'description':description,'inputSchema':schema}))
    import agent_coordination
    d, s = agent_coordination.CHIEF_TOOLS["delegate_to_agent"]
    if _write_verb_offered("delegate_to_agent"):
        out.append(_anthropic_shape({"name": "delegate_to_agent", "description": d, "inputSchema": s}))
    return out


def image_attempted() -> bool:
    return _image_attempted.get()


def image_tool_definition() -> Dict[str, Any]:
    return {
        "name": "generate_image",
        "description": (
            "Create or edit ONE image when the practitioner requests it. Call this tool "
            "before saying an image is queued or rendering; prose alone does nothing. "
            "For edits, put the existing artwork ID first in reference_ids and describe "
            "only the requested changes plus details to preserve. Omit size to retain "
            "that artwork's format; workspace defaults apply only to new images. "
            "Use IDs from this conversation or find_images, never invented IDs. "
            "The result supplies a new gallery image card and real job status. "
            "This costs money; do not retry or emit a duplicate ACTION tag this turn."),
        "input_schema": {
            "type": "object", "required": ["prompt"], "additionalProperties": False,
            "properties": {
                "prompt": {"type": "string", "minLength": 3, "maxLength": 12000},
                "reference_ids": {"type": "array", "maxItems": 4,
                                  "items": {"type": "string", "format": "uuid"}},
                "quality": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max"]},
                "size": {"type": "string", "enum": ["1024x1024", "1536x1024", "1024x1536",
                                                    "1088x1920", "1920x1088"]},
                "website_url": {"type": "string"},
                "include_website_logo": {"type": "boolean"},
            },
        },
    }


def _image_tool_offered() -> bool:
    import chief_build_runtime
    if chief_build_runtime.enabled():
        return False
    return (_writes_allowed.get() and _turn_surface.get() == "chat"
            and _turn_prompted.get()
            and action_registry.effect("generate_image") == action_registry.WRITE)


def remaining_tag_actions(actions):
    # Native execution already attempted the paid job, including a failed/held
    # attempt. A prose tag must not retry it or incur a second charge.
    link_operations = {r.get('link_operation') for r in _writes_this_turn.get()
                       if r.get('type') == 'link_wallet_pilot'}
    # An event saved natively with its teams or flyer (chief_event_volunteers):
    # the same send as a tag in the reply would save it, and ask, again.
    import chief_event_volunteers
    return [a for a in actions if not (image_attempted() and a.get("type") == "generate_image")
            and not (a.get('type') == 'link_wallet_pilot' and a.get('operation', 'status') in link_operations)
            and not chief_event_volunteers.ran_this_turn(a)]


def _link_pilot_offered() -> bool:
    import os
    from chief_of_staff import _TURN_USER_ID
    return (_writes_allowed.get() and _turn_surface.get() == 'chat' and _turn_prompted.get()
            and os.getenv('CHIEF_LINK_PILOT_ENABLED') == 'true'
            and bool(_TURN_USER_ID.get()) and _TURN_USER_ID.get() == os.getenv('CHIEF_LINK_PILOT_USER_ID')
            and action_registry.effect('link_wallet_pilot') == action_registry.WRITE)


def _lane_wallet_offered() -> bool:
    import os
    from chief_of_staff import _TURN_USER_ID
    return (_writes_allowed.get() and _turn_surface.get() == 'chat' and _turn_prompted.get()
            and os.getenv('LANE_PILOT_ENABLED') == 'true'
            and os.getenv('LANE_PURCHASES_ENABLED') == 'true'
            and bool(_TURN_USER_ID.get()) and _TURN_USER_ID.get() == os.getenv('LANE_PILOT_USER_ID')
            and action_registry.effect('lane_wallet') == action_registry.WRITE)


def _agentcard_offered() -> bool:
    import os
    from chief_of_staff import _TURN_USER_ID
    allowed = os.getenv('AGENTCARD_ALLOWED_USER_IDS', '')
    return bool(_writes_allowed.get() and _turn_surface.get() == 'chat' and _turn_prompted.get()
        and os.getenv('AGENTCARD_ENABLED') == 'true' and _TURN_USER_ID.get()
        and (not allowed or _TURN_USER_ID.get() in allowed.split(',')))


def tool_definitions_for_turn(writes: bool) -> List[Dict[str, Any]]:
    """Reads always; writes when the turn allows them; PROPOSALS — the
    reviewed class C verbs, filed for the practitioner's approval rather
    than run — only off the chat turn (the standing agent), where nobody
    is there to say yes. On the practitioner's own turn the tag path
    already runs a class C verb under the class-C gate, and a proposal
    would be a slower way of saying yes to someone sitting right there."""
    tools = read_tool_definitions()
    if writes:
        tools += write_tool_definitions()
        if _image_tool_offered():
            tools.append(image_tool_definition())
        if _lane_wallet_offered():
            from chief_lane_wallet import tool_definition as lane_definition
            tools.append(lane_definition())
        if _agentcard_offered():
            from chief_agentcard import tool_definition as agentcard_definition
            tools.append(agentcard_definition())
        if _link_pilot_offered():
            from chief_link_pilot import tool_definition
            tools.append(tool_definition())
        if _turn_surface.get() != "chat" or not _turn_prompted.get():
            import action_proposals
            tools += [_anthropic_shape(t) for t in action_proposals.tool_definitions()]
    return tools


def _shrink(result: Any) -> str:
    """A handler result as tool_result text: UI plumbing stripped (the
    model has no screen), JSON capped."""
    if isinstance(result, dict):
        result = {k: v for k, v in result.items()
                  if k not in ("frontend_event", "nav", "toast")}
    try:
        text = json.dumps(result, default=str)
    except (TypeError, ValueError):
        text = str(result)
    # A lookup result can carry an email body, a contact's notes, a
    # form answer — third-party text arriving mid-turn, after the
    # prompt-time neutraliser ran. Same two layers, same taint.
    import untrusted_text
    text = untrusted_text.defuse(text)
    if isinstance(result, dict) and result.get('type') == 'inspect_course':
        from chief_academy_actions import COURSE_READ_MAX_CHARS, course_read_index
        if len(text) <= COURSE_READ_MAX_CHARS:
            return text
        index = untrusted_text.defuse(json.dumps(course_read_index(result), default=str))
        if len(index) <= COURSE_READ_MAX_CHARS:
            return index
        return json.dumps({'type': 'inspect_course', 'failed': True,
                           'result': 'The lesson index exceeds the reading limit. Request a specific course_id and lesson_id; do not edit from partial data.'})
    # A single Growth action can contain 200 audience IDs and result notes.
    # Its handler pages lists; retain the complete explicitly recalled record.
    limit = 32000 if isinstance(result, dict) and result.get('type') in ('growth_report', 'save_growth_record') else MAX_RESULT_CHARS
    if isinstance(result, dict) and result.get('type') == 'responsibility_status':
        from chief_responsibilities import REPORT_MAX_RESULT_CHARS
        limit = REPORT_MAX_RESULT_CHARS
    if isinstance(result, dict) and result.get('type') in ('list_duties', 'list_map', 'my_work', 'list_asks',
                                                           'move_in_status', 'church_email', 'whose_job', 'job_of',
                                                           'draft_job_description', 'team_week',
                                                           'monthly_report_draft', 'sheet_of',
                                                           'list_church_jobs', 'list_money_asks',
                                                           'draft_church_job',
                                                           'draft_church_structure', 'church_structure_status',
                                                           'team_conversations', 'review_memories'):
        # Every duty and who does it (every department and role); cut short,
        # the model would guess at whose job the missing ones are. The job
        # reads fit themselves inside it (chief_church_jobs.RESULT_BUDGET) and
        # say plainly where they continue, never this sample cut.
        limit = 12000
    if isinstance(result, dict) and result.get('view') == 'transactions':
        # 25 bank rows and the totals; cut short, the model would see a
        # sample without the sums that say it is one.
        limit = 12000
    if isinstance(result, dict) and result.get('type') in ('connected_agent_assignments', 'list_connected_agents'):
        # Targeted lookups include the entire bounded brief and result for review.
        limit = 48000
    if len(text) > limit:
        # Remain valid JSON even when the original contains escaped strings.
        prefix = text[:limit // 2]
        text = json.dumps({'truncated': True, 'partial_result': prefix,
                           'instruction': 'Incomplete sample. Ask a narrower question; do not infer totals or absence.'})
        while len(text) > limit and prefix:
            prefix = prefix[:len(prefix) // 2]
            text = json.dumps({'truncated': True, 'partial_result': prefix})
    return text


async def execute_tool_use(client, biz: Dict[str, Any],
                           name: str, args: Dict[str, Any]) -> Tuple[bool, str]:
    """One mid-turn tool call. Returns (is_error, result_text).

    The read-only guard lives HERE, at dispatch — not in the tool list
    the model was shown. A model that hallucinates a write verb into a
    tool_use block gets a refusal it can read, never an execution.
    """
    import chief_of_staff  # runtime import — this module loads first

    # A church login kept to its lane looks up and proposes only there.
    import chief_areas
    why = chief_areas.refusal(name, args, chief_areas.current())
    if why:
        return True, why

    import action_proposals
    if name in action_proposals.PROPOSALS:
        return await _file_proposal(client, biz, name, args)

    effect = action_registry.effect(name)
    if effect == action_registry.WRITE and name not in _EXCLUDED:
        return await _execute_write(client, biz, name, args)

    if name in _EXCLUDED or (not action_registry.may_expose_to_agent(name)
                             and name not in ("list_connected_agents", "connected_agent_assignments", "get_weather",
                                              "search_transactions", "housing_allowance_status",
                                              "find_housing_payments", "fund_status",
                                              "find_fund_payments", "bank_history", "bank_to_file",
                                              "giving_deposits", "expense_categories", "bills",
                                              "giving_counts", "giving_summary", "team_conversations", "review_memories", "list_duties", "list_map",
                                              "search_templates", "my_work", "list_asks",
                                              "move_in_status", "people_under", "assignments_of", "church_email",
                                              "one_on_one", "whose_job", "job_of",
                                              "draft_job_description", "team_week",
                                              "monthly_report_draft", "sheet_of", "list_church_jobs",
                                              "list_money_asks",
                                              "draft_church_job", "draft_church_structure",
                                              "church_structure_status", "who_is_away", "time_off_asks",
                                              "check_dates", "serving_week", "event_volunteers",
                                              "serving_spot",
                                              # Offered since #2140 and #2141 (2026-11-29) and refused here until
                                              # 2026-11-30: Chief was shown these four lookups and told "not a
                                              # mid-turn lookup" when it called one. Kevin's sixth test call: it
                                              # could not read This Sunday or say who leads the greeters.
                                              # __tests__/test_chief_offered_lookups_run.py holds the two lists
                                              # together now.
                                              "this_sunday", "sunday_roles", "everyone_who_leads",
                                              "group_leaders",
                                              # Who does what, one read (chief_whos_who, M-15).
                                              "whos_who",
                                              # The guidebook, a chapter a read (chief_guidebook, M-15).
                                              "guidebook",
                                              # What the church's documents say (chief_church_documents, M-17).
                                              "church_documents")):
        return True, (f"'{name}' is not a mid-turn lookup. Reads only here; "
                      f"operations go through [ACTION:] tags in your reply.")
    if effect != action_registry.READ:
        # Belt over may_expose_to_agent's braces: even if exposure rules
        # ever widen, the READ path stays reads-only.
        return True, f"'{name}' is not a read — not available mid-turn."
    handler = chief_of_staff.ACTION_HANDLERS.get(name)
    if handler is None:
        return True, f"'{name}' has no handler."

    seen_key = name + " " + json.dumps(args or {}, sort_keys=True, default=str)[:2000]
    seen = _reads_this_turn.get()
    # Rehearsals must observe writes and calendar changes within the same turn.
    fresh_read = name == "rehearse_booking_plan"
    if seen_key in seen and not fresh_read:
        return False, ("Same lookup as earlier this turn; the result is unchanged: "
                       + seen[seen_key] + " Answer from it; do not look it up again.")

    _calls_this_turn.set(_calls_this_turn.get() + 1)
    action = dict(args or {})
    action["type"] = name
    # Responsibility reads page and filter the same report. Keeping only the
    # last call under tool:<name> discarded the earlier records before review.
    # Scope this exception to the paged report; other reads still replace an
    # earlier value so a post-write lookup remains authoritative.
    evidence_id = 'tool:' + name
    if name == 'responsibility_status':
        evidence_id += ':' + str(action.get('source') or 'all') + ':' + str(action.get('offset', 0))
    # A read is a step on the stream too; the door does this for writes.
    step = chief_of_staff._turn_step_start(name)
    try:
        result = chief_areas.trim_result(name, await handler(client, biz, action), chief_areas.current())
        # What a lookup hands the model at a church says members, not clients (church_words): its label
        # and its own sentence, never someone else's writing (mail, texts, notes).
        import church_words
        church_words.say_results(biz, [result], verb=name)
    except Exception as e:
        logger.warning(f"[tool-loop] {name} raised: {e}")
        chief_of_staff._turn_step_end(step, None)
        import chief_truth
        chief_truth.record(evidence_id, None)
        return True, (f"'{name}' failed: {type(e).__name__}. This data is unavailable. "
                      "Say you could not verify it; do not guess or report zero results.")
    chief_of_staff._turn_step_end(step, result)
    import chief_truth
    if result is None or (isinstance(result, dict) and chief_of_staff._action_failed(result)):
        chief_truth.record(evidence_id, None)
        if result is None:
            return True, 'Lookup unavailable. Do not infer zero results or invent an answer.'
        return True, _shrink(result)
    chief_truth.record(evidence_id, result)
    text = _shrink(result)
    if not fresh_read:
        _reads_this_turn.set({**seen, seen_key: text})
    return False, text


def _looks_held(result: Any) -> bool:
    """A gate verdict rather than a handler outcome: the class-C hold for
    a spoken yes, the taint hold, a safety check that could not run.
    All of them come back `failed` with a sentence that says held."""
    if not isinstance(result, dict) or not result.get("failed"):
        return False
    blob = f"{result.get('result') or ''} {result.get('label') or ''}".lower()
    return "held" in blob


async def _execute_write(client, biz: Dict[str, Any],
                         name: str, args: Dict[str, Any]) -> Tuple[bool, str]:
    """One write, THROUGH THE DOOR.

    Never a handler call. `_execute_actions` with a list of one gives
    the write everything a tag gets: `_resolve_action_references`,
    `_gate_class_c`, the policy engine, `_record_undoable`, the
    `_authorized_by` stamp. The full result is kept for chief_chat's
    `actions_taken`; the model sees the shrunk form, same as a read.
    """
    import chief_of_staff

    if not _writes_allowed.get():
        return True, (f"'{name}' changes records and is not a mid-turn tool on "
                      f"this turn. Operations go through [ACTION:] tags in your reply.")
    if not (_write_verb_offered(name) or (name == "generate_image" and _image_tool_offered())
            or (name == 'link_wallet_pilot' and _link_pilot_offered())
            or (name == 'lane_wallet' and _lane_wallet_offered())
            or (name == 'agentcard_wallet' and _agentcard_offered())):
        # Class C, bulk, unreviewed, or sensitive. The same flat sentence
        # the agent surface uses, so a refusal is never a hint that a
        # scope or a retry would help.
        return True, (f"'{name}' is not a tool. If it is an operation, emit its "
                      f"[ACTION:] tag in your reply; the usual rules apply.")
    if _writes_closed.get() and not (name == 'submit_work_order' and _overflow_to_plan_open()):
        if _overflow_to_plan_open():
            return True, ("That is this turn's limit of direct changes. Put everything still "
                          "to do into ONE submit_work_order with kind plan now: it runs in the "
                          "background and the owner is told here when it is done. Do not promise "
                          "a next pass.")
        return True, ("The write budget for this turn is spent (or an earlier write "
                      "is HELD). Say what happened so far and what is still to do; "
                      "do not retry.")
    handler = chief_of_staff.ACTION_HANDLERS.get(name)
    if handler is None:
        return True, f"'{name}' has no handler."

    if name == "generate_image":
        if image_attempted():
            return True, "An image request was already attempted this turn. Use its result; do not retry."
        _image_attempted.set(True)
    _calls_this_turn.set(_calls_this_turn.get() + 1)
    _write_calls.set(_write_calls.get() + 1)
    if _write_calls.get() >= MAX_WRITE_CALLS:
        _writes_closed.set(True)

    action = dict(args or {})
    action["type"] = name
    user_id = None
    try:
        user_id = chief_of_staff._TURN_USER_ID.get() or None
    except Exception:
        user_id = None
    # The surface is named only when it is not the chat turn, so every
    # caller and every test double that knows the door's older signature
    # keeps working unchanged; the agent's turn is the one that says so.
    door_kwargs: Dict[str, Any] = {}
    if _turn_surface.get() != "chat" or not _turn_prompted.get():
        door_kwargs = {"surface": _turn_surface.get(), "prompted": _turn_prompted.get()}
    try:
        results = await chief_of_staff._execute_actions(
            client, biz, [action], user_id=user_id, **door_kwargs)
    except Exception as e:
        logger.warning(f"[tool-loop] write {name} raised: {e}")
        result = chief_of_staff._fail(name, f"{type(e).__name__}: the operation did not go through")
        _writes_this_turn.set(_writes_this_turn.get() + [result])
        return True, _shrink(result)
    result = results[0] if results else chief_of_staff._fail(name, "nothing was returned")
    if name == 'link_wallet_pilot' and isinstance(result, dict):
        result['link_operation'] = args.get('operation', 'status')
    if not isinstance(result, dict):
        result = {"type": name, "result": str(result), "label": name}

    # Kept in full — nav and frontend_event are how the app reacts to
    # what just happened, and they must reach actions_taken.
    _writes_this_turn.set(_writes_this_turn.get() + [result])

    if _looks_held(result):
        # One HELD per turn. The model reads why, asks the practitioner,
        # and the NEXT turn re-issues the same action. Retrying inside
        # this turn would be exactly the door the hold exists to close.
        _writes_closed.set(True)
        _write_held.set(True)
        return True, _shrink(result)
    if chief_of_staff._action_failed(result):
        return True, _shrink(result)
    return False, _shrink(result)


async def _file_proposal(client, biz: Dict[str, Any],
                         name: str, args: Dict[str, Any]) -> Tuple[bool, str]:
    """A class C verb, proposed. Never executed here: the row goes to the
    Approval Queue and _do_approve_one runs it when a person approves.
    Spends the write budget like a write — it is one, deferred."""
    import asyncio
    import action_proposals
    import chief_of_staff

    if not _writes_allowed.get():
        return True, (f"'{name}' is not available on this turn.")
    if _turn_surface.get() == "chat" and _turn_prompted.get():
        return True, ("You are on the practitioner's own turn: do this directly "
                      "with its [ACTION:] tag; proposals are for when nobody asked.")
    if _writes_closed.get():
        return True, ("The write budget for this turn is spent. Say what is still "
                      "to do; do not retry.")
    try:
        action = action_proposals.action_for(name, args)
    except ValueError as e:
        return True, f"'{name}': {e}"

    # The retire rule (outcome_ledger): a proposal verb this practitioner
    # dismissed the last three times is off the table for two weeks. No
    # model judgement involved; the ledger decides, the loop obeys.
    import outcome_ledger
    if action.get("type") in await asyncio.to_thread(outcome_ledger.retired_for, str(biz.get("id") or "")):
        return True, (f"'{name}' is retired for this business for two weeks: they dismissed the "
                      f"last {outcome_ledger.RETIRE_AFTER} in a row. Do not propose it; if it "
                      f"matters, say so in your recap instead.")

    _calls_this_turn.set(_calls_this_turn.get() + 1)
    _write_calls.set(_write_calls.get() + 1)
    if _write_calls.get() >= MAX_WRITE_CALLS:
        _writes_closed.set(True)

    try:
        qid = await asyncio.to_thread(
            action_proposals.file, str(biz.get("id") or ""), action,
            actor="chief:agent", surface=_turn_surface.get())
    except Exception as e:
        logger.warning(f"[tool-loop] proposal {name} failed: {e}")
        qid = None
    sentence = action_proposals.describe(action)
    if not qid:
        return True, f"'{name}' could not be filed. Tell the practitioner in your recap instead."
    record = {"type": action["type"], "result": "proposed",
              "label": f"📝 Proposed for approval: {sentence}",
              "queue_id": qid, "proposed": True,
              "nav": chief_of_staff._nav("operate", "queue")}
    _writes_this_turn.set(_writes_this_turn.get() + [record])
    return False, (f"Filed for the practitioner's approval (queue {qid}): {sentence}. "
                   "Nothing has been sent or charged; say so in your recap.")


async def run_tool_round(client, biz: Dict[str, Any],
                         assistant_content: List[Dict[str, Any]],
                         calls_so_far: int) -> Optional[Tuple[Dict, Dict, int]]:
    """Execute every tool_use block in one assistant message.

    Returns (assistant_msg, tool_results_msg, n_calls) to append to the
    conversation for the next round — or None when the message contains
    no tool_use blocks (the turn is done).

    Only text and tool_use blocks are replayed into the assistant
    message: server-tool blocks (web_search) belong to the API's own
    bookkeeping and must not be echoed back.
    """
    tool_uses = [b for b in assistant_content
                 if isinstance(b, dict) and b.get("type") == "tool_use"]
    if not tool_uses:
        return None

    results: List[Dict[str, Any]] = []
    import chief_lean_brief
    guides = 0
    for b in tool_uses:
        if b.get("name") == chief_lean_brief.TOOL_NAME:
            # The short manual's lookup (CHIEF_BRIEF=lean): a page of the
            # manual, or a tool_reference that loads a deferred tool. It
            # reads nothing about the business, so it spends no lookup.
            guides += 1
            is_error, content = chief_lean_brief.tool_result(b.get("input") or {})
            entry = {"type": "tool_result", "tool_use_id": b.get("id"), "content": content}
            if is_error:
                entry["is_error"] = True
            results.append(entry)
            continue
        if calls_so_far + len(results) - guides >= MAX_TOOL_CALLS:
            results.append({
                "type": "tool_result", "tool_use_id": b.get("id"),
                "is_error": True,
                "content": "Lookup budget for this turn is spent — answer from what you have.",
            })
            continue
        if b.get("name") == "view_website":
            # The one read whose result carries an image, not only text.
            import chief_areas
            import chief_site_view
            _calls_this_turn.set(_calls_this_turn.get() + 1)
            why = chief_areas.refusal("view_website", b.get("input") or {}, chief_areas.current())
            is_error, text = ((True, why) if why else
                              await chief_site_view.tool_result(biz, b.get("input") or {}))
        else:
            is_error, text = await execute_tool_use(
                client, biz, b.get("name") or "", b.get("input") or {})
        entry: Dict[str, Any] = {
            "type": "tool_result", "tool_use_id": b.get("id"), "content": text,
        }
        if is_error:
            entry["is_error"] = True
        results.append(entry)

    replay = [b for b in assistant_content
              if isinstance(b, dict) and b.get("type") in ("text", "tool_use")]
    return ({"role": "assistant", "content": replay},
            {"role": "user", "content": results},
            len(tool_uses) - guides)
