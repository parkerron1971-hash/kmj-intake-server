"""
action_inverse.py — what "undo" actually MEANS, per verb.

THE GAP THIS CLOSES
  action_registry classifies all 139 verbs by reversibility, and class A
  reads "cleanly undoable — a wrong one is an edit away from right". The
  readiness audit found that was a DESIGN JUDGMENT with nothing behind it:
  restore_previous_site was the only verb a practitioner could actually
  press to undo. Class A described a property nobody could use.

  This turns the judgment into an operation for the subset where an inverse
  is genuinely derivable, and — just as importantly — refuses to pretend for
  the subset where it is not.

THE THREE KINDS OF VERB
  1. PAIRED — the codebase already ships the opposite verb, and
     action_registry's own text says so ("add_block_range; remove_block_range
     is the exact undo"). These are the safest: the inverse is not invented
     here, it is an existing, tested handler.

  2. CREATE — the inverse is a delete or a soft-delete, and the id comes out
     of the ORIGINAL RESULT. This is why chief_undo_log stores the handler's
     return value and not just the payload: "create_module_entry" is not
     reversible from the request alone, only from what it produced.

  3. UPDATE — NOT SUPPORTED, deliberately. Reversing update_contact_status
     needs the status the row held BEFORE, and nothing captures before-images.
     Half-reversing an update (setting it to a guessed default) is worse than
     refusing, because it looks like it worked. undo_last says plainly that
     the action cannot be undone and why.

WHY THIS IS NOT DERIVED FROM THE REGISTRY
  Same reason action_registry is not derived from the code. "Class A" says a
  verb is conceptually reversible; it does not say by what. Every entry below
  is a human judgment naming a specific opposing operation, and a wrong entry
  destroys data rather than failing a lint.

SAFETY
  An inverse is only ever built for a verb listed here. Everything else —
  including every class C verb, every bulk verb, and anything unclassified —
  returns None and is reported as not undoable. There is no fallback that
  guesses, for the same reason action_registry has none.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

# How long an action stays undoable. Undo is a short-window affordance, not
# an audit trail — chief_activity is the audit trail. A day is long enough to
# catch "that wasn't what I meant" and short enough that reversing something
# from last week never surprises anybody.
UNDO_WINDOW_HOURS = 24


class Inverse:
    """How to reverse one verb.

    `build(action, result)` returns the ACTION PAYLOAD that undoes it, or
    None when this particular instance cannot be reversed (typically because
    the id it needs is absent from the result).
    """

    def __init__(self, verb: str, describe: str,
                 build: Callable[[Dict[str, Any], Dict[str, Any]],
                                 Optional[Dict[str, Any]]]):
        self.verb = verb
        self.describe = describe
        self.build = build


def _first_id(result: Dict[str, Any], *keys: str) -> Optional[str]:
    for k in keys:
        v = result.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


# ── 1. PAIRED verbs — the opposite handler already exists ────────────
# The inverse is an existing tested handler, not something invented here.

def _swap(verb: str, keys: tuple) -> Callable:
    """Reverse by calling `verb` with the same identifying arguments."""
    def build(action, result):
        out: Dict[str, Any] = {"type": verb}
        for k in keys:
            if action.get(k) is not None:
                out[k] = action[k]
        # If none of the identifying args came through, we cannot target the
        # inverse safely — better to refuse than to act on a partial payload.
        return out if len(out) > 1 else None
    return build


_VOICE_LISTS = ("voice_dos", "voice_donts")


def _voice_rule_target(action: Dict[str, Any], result: Dict[str, Any]):
    """(list, rule text) a voice-rule inverse must name, or (None, None).

    Both handlers take `list` and a rule's TEXT — the old _swap copied only
    rule/rule_id/text, so the inverse always lacked `list` and failed. The
    text wins over a position: an index recorded at undo time can point at
    a different rule by the time undo runs.
    """
    lst = (action.get("list") or result.get("list") or "").strip()
    rule = (action.get("rule") or action.get("text")
            or result.get("rule") or result.get("removed_rule") or "")
    rule = rule.strip() if isinstance(rule, str) else ""
    if lst not in _VOICE_LISTS or not rule:
        return None, None
    return lst, rule


def _undo_add_voice_rule(action, result):
    # A duplicate add changed nothing; "undoing" it would delete a rule
    # the owner already had before this action.
    if result.get("duplicate"):
        return None
    lst, rule = _voice_rule_target(action, result)
    return {"type": "remove_voice_rule", "list": lst, "rule": rule} if lst else None


def _undo_remove_voice_rule(action, result):
    lst, rule = _voice_rule_target(action, result)
    return {"type": "add_voice_rule", "list": lst, "rule": rule} if lst else None


INVERSES: Dict[str, Inverse] = {

    # Undo prepares a class-A cancellation plan; a separate approval is required
    # before anything touches the supplier. Unknown windows produce a draft only.
    "approve_errand": Inverse("plan_errand", "prepare a cancellation request for that order",
        lambda a,r: {'type':'plan_errand','kind':'cancel_order','original_errand_id':r['errand_id']}
        if r.get('status')=='done' and r.get('errand_id') else None),

    "add_block_range": Inverse(
        "remove_block_range",
        "un-block those dates",
        _swap("remove_block_range", ("start_date", "end_date", "start", "end", "reason"))),

    "remove_block_range": Inverse(
        "add_block_range",
        "re-block those dates",
        _swap("add_block_range", ("start_date", "end_date", "start", "end", "reason"))),

    "add_voice_rule": Inverse(
        "remove_voice_rule",
        "remove that voice rule again",
        _undo_add_voice_rule),

    "remove_voice_rule": Inverse(
        "add_voice_rule",
        "put that voice rule back",
        _undo_remove_voice_rule),

    # remember → forget. The registry is explicit that forget is a
    # deactivation (is_active flip), not a delete, so this is genuinely
    # reversible in both directions.
    "remember": Inverse(
        "forget",
        "un-remember that",
        lambda a, r: ({"type": "forget",
                       "memory_id": _first_id(r, "memory_id", "id")}
                      if _first_id(r, "memory_id", "id")
                      else ({"type": "forget", "content": a["content"]}
                            if a.get("content") else None))),

    # ── 2. CREATE verbs — the id comes from the RESULT ───────────────

    "create_module_entry": Inverse(
        "delete_module_entry",
        "remove that entry",
        lambda a, r: ({"type": "delete_module_entry",
                       "module_id": a.get("module_id") or r.get("module_id"),
                       "entry_id": _first_id(r, "entry_id", "id")}
                      if _first_id(r, "entry_id", "id") else None)),

    # archive_offering is itself a soft delete; the undo is un-archiving.
    "archive_offering": Inverse(
        "update_offering",
        "restore that offering",
        lambda a, r: ({"type": "update_offering",
                       "offering_id": a.get("offering_id") or _first_id(r, "offering_id", "id"),
                       "is_active": True}
                      if (a.get("offering_id") or _first_id(r, "offering_id", "id"))
                      else None)),

    # create_task carries the new row's id back; delete_task (2026-09-14)
    # removes that row while it is fresh and still open.
    "create_task": Inverse(
        "delete_task",
        "remove that task again",
        lambda a, r: ({"type": "delete_task", "task_id": _first_id(r, "task_id", "id")}
                      if _first_id(r, "task_id", "id") else None)),

    # complete_task flips a done flag the registry calls "re-openable".
    "complete_task": Inverse(
        "update_module_entry",
        "re-open that task",
        lambda a, r: ({"type": "update_module_entry",
                       "module_id": a.get("module_id") or r.get("module_id"),
                       "entry_id": _first_id(a, "task_id", "entry_id")
                                   or _first_id(r, "task_id", "entry_id", "id"),
                       "data": {"status": "open", "done": False}}
                      if (_first_id(a, "task_id", "entry_id")
                          or _first_id(r, "task_id", "entry_id", "id")) else None)),

    # The drawdown ledger is append-only, so its undo is a compensating row
    # rather than a deletion — which is exactly how a ledger should reverse.
    "grant_balance": Inverse(
        "consume_balance",
        "take that balance back off",
        lambda a, r: ({"type": "consume_balance",
                       "contact_id": a.get("contact_id"),
                       "amount": a.get("amount"),
                       "kind": a.get("kind"), "unit": a.get("unit"),
                       "reason": "Undo: " + str(a.get("reason") or "grant"),
                       "allow_overdraw": True}
                      if a.get("contact_id") and a.get("amount") else None)),

    "consume_balance": Inverse(
        "grant_balance",
        "put that balance back",
        lambda a, r: ({"type": "grant_balance",
                       "contact_id": a.get("contact_id"),
                       "amount": a.get("amount"),
                       "kind": a.get("kind"), "unit": a.get("unit"),
                       "reason": "Undo: " + str(a.get("reason") or "draw")}
                      if a.get("contact_id") and a.get("amount") else None)),

    # add_testimonial's result carries the generated id, and
    # remove_testimonial by id is an exact-match delete of one array
    # entry — the registry's own text says "re-addable".
    "add_testimonial": Inverse(
        "remove_testimonial",
        "take that testimonial back off",
        lambda a, r: ({"type": "remove_testimonial",
                       "testimonial_id": _first_id(r, "testimonial_id", "id")}
                      if _first_id(r, "testimonial_id", "id") else None)),

    # create_offering → archive_offering: the codebase's own delete for
    # offerings is the archive (is_active=false, history preserved), and
    # archive_offering is itself undoable (see its entry above) — so
    # this undo can be undone, which is the safest kind.
    "create_offering": Inverse(
        "archive_offering",
        "archive that offering again",
        lambda a, r: ({"type": "archive_offering",
                       "offering_id": _first_id(r, "offering_id", "id")}
                      if _first_id(r, "offering_id", "id") else None)),
    # ── site copy — an edit is an override row; reverting deletes it, and
    # re-applying the revert writes the same words back. The target path
    # comes from the RESULT (edit resolves `find` to it), so an undo never
    # re-runs a fuzzy match.
    "edit_site_text": Inverse(
        "revert_site_text",
        "put that site text back",
        lambda a, r: ({"type": "revert_site_text",
                       "target": _first_id(r, "target_path")}
                      if _first_id(r, "target_path") else None)),
    "revert_site_text": Inverse(
        "edit_site_text",
        "re-apply that site edit",
        lambda a, r: ({"type": "edit_site_text",
                       "target": _first_id(r, "target_path"),
                       "text": _first_id(r, "previous_text")}
                      if _first_id(r, "target_path") and _first_id(r, "previous_text")
                      else None)),
    # A bulk verb with an inverse, on purpose (Kevin, 2026-10-30: reconcile
    # on request, check after). It isn't forty separate undos: the batch
    # recorded every row's before-values, and the inverse is one class A,
    # non-bulk verb that restores exactly that batch and skips any row
    # changed since.
    "log_housing_entry": Inverse(
        "delete_housing_entry",
        "remove that housing allowance entry",
        lambda a, r: ({"type": "delete_housing_entry", "entry_id": _first_id(r, "entry_id")}
                      if _first_id(r, "entry_id") else None)),
    # The same shape: attach records what it added and what it tied, and
    # detach takes back exactly that batch.
    "attach_housing_payments": Inverse(
        "detach_housing_payments",
        "take those bank payments back off the housing allowance",
        lambda a, r: ({"type": "detach_housing_payments", "entry_ids": list(r.get("created_ids") or []),
                       "restore": list(r.get("restore") or [])}
                      if r.get("created_ids") or r.get("restore") else None)),
    "place_fund_payments": Inverse(
        "unplace_fund_payments",
        "take those bank transactions back off the fund",
        lambda a, r: ({"type": "unplace_fund_payments", "item_ids": list(r.get("created_ids") or [])}
                      if r.get("created_ids") else None)),
    # A church duty moved (chief_duties): its undo is the duties page's own,
    # and only while that move is still the last change to the duty.
    # The Sunday hub (chief_sunday_hub): a part given comes back off, a part taken goes back on, and a
    # Sunday opened for live changes closes again (or the other way), each only when the write changed it.
    "give_sunday_role": Inverse(
        "take_back_sunday_role",
        "take that Sunday part back off",
        lambda a, r: ({"type": "take_back_sunday_role", "member_id": r["member_id"], "part": r["part"]}
                      if r.get("changed") and isinstance(r.get("member_id"), str) and r["member_id"]
                      and isinstance(r.get("part"), str) and r["part"] else None)),
    "take_back_sunday_role": Inverse(
        "give_sunday_role",
        "give that Sunday part back",
        lambda a, r: ({"type": "give_sunday_role", "member_id": r["member_id"], "part": r["part"]}
                      if r.get("changed") and isinstance(r.get("member_id"), str) and r["member_id"]
                      and isinstance(r.get("part"), str) and r["part"] else None)),
    "open_sunday_live_changes": Inverse(
        "open_sunday_live_changes",
        "put that Sunday's live changes back the way they were",
        lambda a, r: ({"type": "open_sunday_live_changes", "service_id": r["service_id"], "on": not r["on"]}
                      if r.get("changed") and isinstance(r.get("service_id"), str) and r["service_id"]
                      and isinstance(r.get("on"), bool) else None)),
    # A draft Chief saved into a move-in item (chief_move_in): the item's
    # lines as they were before it. A draft either way; nothing is handed in.
    "fill_move_in": Inverse(
        "undo_move_in_fill",
        "put that move-in item back the way it was",
        lambda a, r: ({"type": "undo_move_in_fill", "item": r["item"], "answers": r["before"]}
                      if r.get("changed") and isinstance(r.get("item"), str)
                      and isinstance(r.get("before"), dict) else None)),
    # Who a group answers to (chief_group_leads): the leaders page's own save, back to the person it
    # answered to before (the result carries them), or to nobody named when it had nobody.
    "set_group_answers_to": Inverse(
        "set_group_answers_to",
        "put back who that group answered to",
        lambda a, r: (({"type": "set_group_answers_to", "group_id": r["group_id"], "contact_id": r["before"]}
                       if r.get("before") else
                       {"type": "set_group_answers_to", "group_id": r["group_id"], "clear": True})
                      if isinstance(r.get("group_id"), str) and r["group_id"] and "before" in r
                      and not r.get("failed") else None)),
    # A church's answer to a guided question (chief_guide_answer, M-15): back to the answer before, or taken
    # back when there was none.
    "guide_answer": Inverse(
        "guide_answer",
        "put back the church's answer before",
        lambda a, r: (({"type": "guide_answer", "chapter": r["chapter"], "question": r["question"],
                        "for": r.get("for_id") or "", "answer": r["before"]}
                       if r.get("before") is not None else
                       {"type": "guide_answer", "chapter": r["chapter"], "question": r["question"],
                        "for": r.get("for_id") or "", "clear": True})
                      if isinstance(r.get("chapter"), str) and isinstance(r.get("question"), str) and "before" in r
                      and not r.get("failed") else None)),
    # A person's job description (chief_church_jobs): its undo is the log's
    # own, and only while that change is still the person's last.
    "set_job_description": Inverse(
        "undo_job_description",
        "put that job description back the way it was",
        lambda a, r: ({"type": "undo_job_description", "person": r["person"], "change_id": r["change_id"]}
                      if r.get("changed") and isinstance(r.get("person"), str) and r["person"]
                      and isinstance(r.get("change_id"), str) and r["change_id"] else None)),
    # A church's own job (chief_church_sheet): a job just made comes back off
    # the list (a soft delete; nobody held it yet). A change to one isn't
    # reversed here: the receipt reads back what it was.
    "save_church_job": Inverse(
        "remove_church_job",
        "take that job back off the list",
        lambda a, r: ({"type": "remove_church_job", "job": r["job"]}
                      if r.get("created") and isinstance(r.get("job"), str) and r["job"] else None)),
    # Parts of your church (chief_church_parts): the other press, only when this one changed something.
    "set_church_part": Inverse(
        "set_church_part",
        "put that part of the church's menu back the way it was",
        lambda a, r: ({"type": "set_church_part", "part": r["part"], "on": not r["on"]}
                      if r.get("changed") and isinstance(r.get("part"), str) and isinstance(r.get("on"), bool)
                      else None)),
    # Needs a look (chief_inbound): either decision is put back from its own
    # record (inbound_decisions), and the person waits for a look again.
    **{verb: Inverse("undo_inbound_decision", "put that back so their card waits for a look again",
                     lambda a, r: ({"type": "undo_inbound_decision", "decision_id": r["decision_id"]}
                                   if isinstance(r.get("decision_id"), str) and r["decision_id"] else None))
       for verb in ("mark_real_person", "mark_not_a_guest")},
    "move_duty": Inverse(
        "undo_duty",
        "put that duty back the way it was",
        lambda a, r: ({"type": "undo_duty", "duty": r["duty"], "change_id": r["change_id"]}
                      if r.get("changed") and isinstance(r.get("duty"), str) and isinstance(r.get("change_id"), str)
                      and r["change_id"] else None)),
    # A change to a church's leaders map (chief_map): its undo is the change
    # log's own, whole or not at all, only while nothing it touched has
    # changed since. A change that only waits for a yes, one whose record
    # didn't save, and a finished undo (`undoes`) have none.
    **{verb: Inverse("undo_map_change", "put that change to the leaders map back",
                     lambda a, r: ({"type": "undo_map_change", "change_id": r["change_id"]}
                                   if r.get("changed") and isinstance(r.get("change_id"), str) and r["change_id"]
                                   and not r.get("undoes") else None))
       for verb in ("change_map", "adopt_template", "apply_map_change")},
    # Saying yes to an office login's suggestion (church_map_asks): undo_ask puts back both parts it made,
    # the map change (undo_map_change's own) and the duty move (undo_duty's, only while that move is still
    # the duty's last change), each with its own seats (#1731 review). Done and discard made nothing.
    "answer_ask": Inverse(
        "undo_ask",
        "put back what saying yes to that suggestion made",
        lambda a, r: ({"type": "undo_ask", "ask_id": r.get("ask_id"),
                       **({"change_id": r["change_id"]} if isinstance(r.get("change_id"), str) and r["change_id"]
                          else {}),
                       **({"duty": r["duty"], "duty_change_id": r["duty_change_id"]}
                          if isinstance(r.get("duty"), str) and isinstance(r.get("duty_change_id"), str)
                          and r["duty_change_id"] else {})}
                      if r.get("changed") and (r.get("change_id") or r.get("duty_change_id")) else None)),
    "add_bill": Inverse(
        "remove_bill",
        "take that bill back out",
        lambda a, r: ({"type": "remove_bill", "bill_id": r["bill_id"]} if isinstance(r.get("bill_id"), str) else None)),
    "match_bill_payment": Inverse(
        "unmatch_bill_payment",
        "take those matches back: the bills are owed again, the bank payments keep their filing",
        lambda a, r: ({"type": "unmatch_bill_payment", "matched": r["matched"]}
                      if isinstance(r.get("matched"), list) and r["matched"] else None)),
    "record_service_gifts": Inverse(
        "undo_service_gifts",
        "take those gifts back out of the service count",
        lambda a, r: ({"type": "undo_service_gifts", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) else None)),
    "match_giving_deposits": Inverse(
        "unmatch_giving_deposits",
        "take those matches back: the deposits wait for an answer again and the gifts for a deposit",
        lambda a, r: ({"type": "unmatch_giving_deposits", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("match_ids") else None)),
    "set_expense_category": Inverse(
        "undo_category_change",
        "put the categories back the way they were",
        lambda a, r: ({"type": "undo_category_change", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("changes") else None)),
    "set_expense_line": Inverse(
        "undo_category_change",
        "put the lines back the way they were",
        lambda a, r: ({"type": "undo_category_change", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("changes") else None)),
    "save_category_rule": Inverse(
        "undo_category_change",
        "forget that rule",
        lambda a, r: ({"type": "undo_category_change", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("changes") else None)),
    "file_bank_rows": Inverse(
        "undo_file_bank_rows",
        "put those bank rows back in To review, unanswered",
        lambda a, r: ({"type": "undo_file_bank_rows", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("changes") else None)),
    "reconcile_books": Inverse(
        "undo_reconcile_books",
        "put those bank rows back the way they were before I reconciled them",
        lambda a, r: ({"type": "undo_reconcile_books", "batch_id": r["batch_id"]}
                      if isinstance(r.get("batch_id"), str) and r.get("changes") else None)),
}

# S11 resolution (2026-07-31): write_off_time is GONE from INVERSES. It
# sat in both maps — a dead placeholder whose build always returned None,
# while NOT_UNDOABLE_REASON simultaneously refused it. The data model IS
# deterministic (write_off flips status 'unbilled'→'written_off' and
# nothing else), but no registered verb performs the reverse flip:
# log_time INSERTS a new row, it does not restore the old one. Until a
# restore verb exists in chief_of_staff (follow-up — that file is owned
# elsewhere this wave), the honest answer is the reason map's.

# Verbs whose class A status is real but whose inverse needs data nobody
# captures. Listed EXPLICITLY so undo_last can say WHY rather than giving the
# generic "can't undo that" — a practitioner told "I can't reverse a status
# change because I didn't keep the old value" learns something; one told
# "no" twice just stops trying.
NOT_UNDOABLE_REASON: Dict[str, str] = {
    "update_contact": "I'd need the values it held before, and I don't keep those yet.",
    "update_contact_status": "I'd need the previous status, and I don't keep those yet.",
    "update_contact_health": "I'd need the previous score, and I don't keep those yet.",
    "update_offering": "I'd need the previous values, and I don't keep those yet.",
    "update_session": "I'd need the previous values, and I don't keep those yet.",
    "update_project": "I'd need the previous values, and I don't keep those yet.",
    "update_module_entry": "I'd need the row as it was before, and I don't keep that yet.",
    "update_voice_style": "I'd need the previous style, and I don't keep those yet.",
    "update_business_profile_field": "I'd need the previous value, and I don't keep those yet.",
    "update_practitioner_profile_field": "I'd need the previous value, and I don't keep those yet.",
    "write_off_time": "Re-opening written-off time isn't wired yet — edit the entry directly.",
    "set_business_policy": "I'd need the previous policy text, and I don't keep those yet.",
    "set_housing_allowance": "I'd need the amount and date it held before; change it back on the Housing allowance screen.",
    # ── S11 audit (2026-07-31): class-A creates REVIEWED and refused. ──
    # Each of these was studied for an inverse; the refusal is a
    # documented judgment, not an oversight.
    #
    # create_contact: the only deleting verb (delete_contact) is class C
    # in action_registry — a HARD delete — and the undo containment law
    # (test_no_inverse_is_a_class_c_verb) forbids reaching class C from
    # undo. Reclassifying or adding a guarded-delete lane is an
    # action_registry ruling, owned elsewhere this wave.
    "create_contact": ("Removing a contact is a hard delete, and undo never "
                       "reaches those — open the contact and use Delete there."),
    # No delete verb exists for these creates; inventing one belongs to
    # chief_of_staff (owned elsewhere this wave), not to undo.
    "create_goal": "There's no verb that removes a goal yet — edit it in Goals directly.",
    "create_note": "Contact notes have no delete verb yet — the note stays on the record.",
    # save_note rows carry no id back, and 'forget' matches by content
    # similarity — close enough to deactivate the WRONG memory. Refused.
    "save_note": "Notes don't come back with an id I can target safely — remove it in Notes directly.",
    # log_time's result carries no entry id, and writing it off is not
    # the same as it never happening.
    "log_time": "The entry's id isn't captured, and writing it off isn't an undo — edit the entry directly.",
    # save_email_template UPSERTS by name: undoing an update needs the
    # previous subject/body, which nothing captures.
    "save_email_template": "Saving over a template loses the old version, and I don't keep those yet.",
    # Asking someone into a church role emails them, and taking an ask back
    # is take_off_role, class C (no inverse may be): Chief takes it back when
    # asked in words, with the same who and role and only_if_asked.
    "ask_into_role": ("The email asking them already went and can't be unsent. I can take the ask back while "
                      "they haven't said yes: just say so."),
    # Taking a church assignment back is take_back_assignment, class C (it
    # removes the task for good; no inverse may be): Chief takes it back when
    # asked in words, with the same who and the assignment's title.
    "give_assignment": ("Undo doesn't reach an assignment, and they may have had the email about it already. "
                        "I can take it back: just say so."),
    # Taking an ask for time away back is take_back_time_off, and a thing that repeats comes off with
    # take_off_repeat, both class C (no inverse may be): Chief does either when asked in words.
    "ask_time_off": ("Undo doesn't reach an ask for time away, and whoever it went to may have heard about it "
                     "already. I can take it back: just say so."),
    "add_repeat": ("Undo doesn't reach a thing that repeats, and whoever is over them may have heard about it "
                   "already. I can take it off: just say so."),
}


def can_undo(verb: str) -> bool:
    """Only verbs with a named, human-judged inverse. No fallback guess."""
    return verb in INVERSES and verb not in NOT_UNDOABLE_REASON


def why_not(verb: str) -> str:
    """The most useful sentence we can offer when undo is refused."""
    if verb in NOT_UNDOABLE_REASON:
        return NOT_UNDOABLE_REASON[verb]
    try:
        import action_registry
        rev = action_registry.reversibility(verb)
        if action_registry.is_bulk(verb):
            return ("That one acted on a whole set at once — undoing forty "
                    "rows isn't one operation, so I won't try.")
        if rev == "C":
            return ("That one left the system or touched money, so there's "
                    "nothing for me to take back.")
        if action_registry.effect(verb) == action_registry.READ:
            return "That didn't change anything, so there's nothing to undo."
    except Exception:
        pass
    return "I don't have a way to reverse that one."


def build_inverse(verb: str, action: Dict[str, Any],
                  result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The action payload that reverses this one, or None."""
    if not can_undo(verb):
        return None
    inv = INVERSES[verb]
    try:
        return inv.build(action or {}, result or {})
    except Exception:
        # A build that raises is a build that cannot be trusted to target the
        # right row. Refusing is the only safe answer.
        return None


def describe(verb: str) -> str:
    inv = INVERSES.get(verb)
    return inv.describe if inv else "reverse that"


def undoable_verbs() -> set:
    return {v for v in INVERSES if can_undo(v)}
