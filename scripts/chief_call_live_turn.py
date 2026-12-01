#!/usr/bin/env python3
"""scripts/chief_call_live_turn.py: one call turn as production runs it, for measuring the call instructions.

Why this exists: wording measured on a small made-up church (scripts/chief_flow_eval.py --live) did not hold
on a real call. "The roles and leaders" drew 44 to 47 words on the fixture and 207 on Kevin's sixth call,
because the real prompt is about 240,000 characters and pulls the other way. This runs the call's OWN system
prompt, model and read-only lookups for one business, with this tree's call instructions or a candidate
block, and prints the length, each lookup's size and whether it was cut, and what was said before the last
lookup.

Reads only: the context gather and the read verbs a turn can call. A write or a proposal is refused here
before it can run. BILLS THE PRODUCTION ANTHROPIC KEY, about 4 cents a model round (a lookup turn is two or
three rounds). The output holds the business's own records: keep it private, never in a PR.

    railway run python scripts/chief_call_live_turn.py <business id> <runs> <cases, e.g. A,B> [candidate.py]

A candidate file defines VOICE_DELIVERY_BLOCK_FLOW and/or CUES_BLOCK to try in place of this tree's. It may
also define church_facts_edit(text) -> text, to try other words on the church's fact sheet (or put back the
words a past call ran with), login_lines_edit(text) -> text for the per-login lookup lines, time_block_edit(text) -> text, and CASES, its
own turns to run: {"J": (history, what is said)}.
"""
import asyncio
import importlib.util
import json
import logging
import re
import sys
import time

from pathlib import Path

BIZ, runs, which = sys.argv[1], int(sys.argv[2]), sys.argv[3].split(",")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.WARNING)
import httpx  # noqa: E402

import action_registry  # noqa: E402
import chief_conversation_cues as cues  # noqa: E402
import chief_models  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_tool_loop as loop  # noqa: E402
import chief_whats_new  # noqa: E402
import sb_clients  # noqa: E402
import turn_context  # noqa: E402

block = cues.VOICE_DELIVERY_BLOCK_FLOW
cues_block = cues.CUES_BLOCK
if len(sys.argv) > 4:
    spec = importlib.util.spec_from_file_location("cand", sys.argv[4])
    cand = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cand)
    block = getattr(cand, "VOICE_DELIVERY_BLOCK_FLOW", block)
    cues_block = getattr(cand, "CUES_BLOCK", cues_block)
    facts_edit = getattr(cand, "church_facts_edit", None)
    lines_edit = getattr(cand, "login_lines_edit", None)
else:
    cand = None
    facts_edit = None
    lines_edit = None

# An earlier answer on the same call that already raised a caution, so a later turn can be checked for
# raising it again. Made up: change the two times to a mismatch the business under test really has.
SERVING = ("Right now, nobody. The Volunteers' week shows no one on yet for this Sunday and several places "
           "open. One thing to check: the schedule lists the service at 10:30 AM, but your service time is "
           "11:00 AM. I'd confirm which is right.")
H = [{"role": "user", "content": "Who's serving this Sunday?"}, {"role": "assistant", "content": SERVING}]
CASES = {
    "A": ([], "What can you do with the roles and leaders?"),
    "B": ([], "What's new in the system?"),
    "C": (H, "Is anyone on parking this Sunday?"),
    "D": (H, "Walk me through how this Sunday works."),
    "E": (H, "Okay, so one more thing. Who leads the greeters?"),
    "F": (H, "And what about the kids?"),
    "G": ([], "Who's serving this Sunday?"),
    "H": ([], "Can you do me a favor? Text me a reminder that the staff meeting is Tuesday at 10."),
    "I": ([], "Put me on the greeters team for this Sunday."),
}
if cand is not None:
    CASES.update(getattr(cand, "CASES", {}))     # a candidate's own cases: {"J": (history, what is said)}
events = []
T0 = [0.0]
_real_exec = loop.execute_tool_use
_real_shrink = loop._shrink
_raw = [0]


def _shrink(result):
    try:
        _raw[0] = len(json.dumps(result, default=str))
    except Exception:
        _raw[0] = -1
    return _real_shrink(result)


async def _exec(client, biz, name, args):
    import action_proposals
    if name in action_proposals.PROPOSALS or action_registry.effect(name) != action_registry.READ:
        events.append(("refused", time.perf_counter() - T0[0], name))
        # The words production gives a model that calls an action as if it were a lookup
        # (chief_tool_loop.execute_tool_use), so what it does next here is what it would do on a call. Until
        # 2026-12-01 this said "Not available in this test", and the model gave up instead of writing the tag.
        return True, (f"'{name}' is not a mid-turn lookup. Reads only here; "
                      f"operations go through [ACTION:] tags in your reply.")
    _raw[0] = 0
    t = time.perf_counter()
    is_error, text = await _real_exec(client, biz, name, args)
    if is_error or _raw[0] == 0:
        events.append(("note", time.perf_counter() - T0[0], name + ": " + (text or "")[:220]))
    events.append(("tool", time.perf_counter() - T0[0], name, json.dumps(args, default=str)[:80], _raw[0],
                   len(text or ""), '"truncated": true' in (text or ""), round(time.perf_counter() - t, 2)))
    return is_error, text


loop.execute_tool_use = _exec
loop._shrink = _shrink


def _sink(piece):
    if piece and piece.strip():
        events.append(("text", time.perf_counter() - T0[0], piece))


def _words(text):
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


async def main():
    rows = sb_clients.sb_get_as_service(f"/businesses?id=eq.{BIZ}&select=*") or []
    biz = rows[0]
    model = chief_models.model_for("voice", None)
    # The lookups read who is signed in; the turn binds the owner's login id the same way.
    chief._TURN_USER_ID.set(str(biz.get("owner_id") or ""))
    owner = str(biz.get("owner_id") or "")
    async with httpx.AsyncClient(timeout=90) as client:
        ctx = await chief._gather_context(client, BIZ, query_text="Who's serving this Sunday?")
        whats_new = await asyncio.to_thread(chief_whats_new.block_for, biz, role=None, areas=None)
        # The church's fact sheet and the office roster ride the per-church part of a real turn's prompt, and
        # the time block its tail. Left out until 2026-11-30; the seventh call's "I can't send you a text"
        # came off the fact sheet, so a prompt without it could not have shown that.
        import chief_office
        import church_facts
        facts = await asyncio.to_thread(church_facts.text_for, biz) or ""
        if facts_edit:
            facts = facts_edit(facts)
        roster = chief_office.shown(await asyncio.to_thread(chief_office.text_for, biz) or "", None)
        time_block = await chief._get_time_context(client, BIZ, biz)
        if cand is not None and getattr(cand, "time_block_edit", None):
            time_block = cand.time_block_edit(time_block)
        system = chief._build_system_prompt(ctx, False, None, {}, time_of_day="afternoon",
                                            flow_block="\n" + cues_block, whats_new=whats_new,
                                            church_facts=facts, office_roster=roster, time_block=time_block or "")
        # The lines a turn adds for this login that say which church lookups are open here ("SUNDAY HUB (on
        # here ...)" and the like). Without them the model is never told it may read This Sunday or who leads
        # a group, and does not reach for those lookups. Not the whole of a turn's per-login block: the
        # church job steps (skills) are left out, so this is close to a real turn, not identical.
        import chief_church_schedule
        import chief_event_volunteers
        import chief_group_leads
        import chief_serving_spots
        import chief_sunday_hub
        login_lines = ""
        for mod in (chief_church_schedule, chief_event_volunteers, chief_sunday_hub, chief_serving_spots,
                    chief_group_leads):
            try:
                login_lines += await asyncio.to_thread(mod.turn_line, biz, owner) or ""
            except Exception:  # noqa: BLE001 — a read that fails adds nothing, as in the turn
                pass
        if lines_edit:
            login_lines = lines_edit(login_lines)
        system = system + login_lines + block
        print("system chars", len(system), "whats_new chars", len(whats_new or ""), "login lines chars",
              len(login_lines), "fact sheet chars", len(facts), "roster chars", len(roster or ""), "model", model)
        said_of_texting = [part.strip() for part in facts.split("Switched on:")[-1].split(";") if "text" in part.lower()]
        print("the fact sheet on texting:", " | ".join(said_of_texting)[:400])
        for key in which:
            history, said = CASES[key]
            for run in range(runs):
                del events[:]
                loop.reset_turn(writes_allowed=False, surface="voice")
                tok = turn_context.set_lane("voice")
                T0[0] = time.perf_counter()
                try:
                    reply = await chief._call_claude(
                        client, system, history + [{"role": "user", "content": said}],
                        max_tokens=chief_models.max_tokens_for("voice", model=model), model=model,
                        enable_web_search=False, stable_tools=True, stream_sink=_sink,
                        read_tools=loop.tool_definitions_for_turn(False), tool_biz=biz,
                        effort=chief_models.effort_for("voice", model=model), timing_role="chief_main")
                finally:
                    turn_context.reset_lane(tok)
                total = time.perf_counter() - T0[0]
                tools = [e for e in events if e[0] == "tool"]
                texts = [e for e in events if e[0] == "text"]
                first_text = texts[0][1] if texts else None
                last_tool = tools[-1][1] if tools else None
                before_last = "".join(e[2] for e in texts if last_tool is not None and e[1] < last_tool)
                print("\n== %s run %d | %s" % (key, run + 1, said))
                print("   words %d | lookups %d | first words at %s s | total %.1f s | said before the last lookup: %d words"
                      % (_words(reply), len(tools), "%.1f" % first_text if first_text is not None else "-",
                         total, _words(before_last)))
                print("   mentions 10:30: %s | question marks %d" % ("10:30" in (reply or ""), (reply or "").count("?")))
                for e in tools:
                    print("   lookup %-28s at %.1f s took %.2f s | raw %d chars -> given %d%s | %s"
                          % (e[2], e[1], e[7], e[4], e[5], " CUT" if e[6] else "", e[3]))
                for e in events:
                    if e[0] in ("refused", "note"):
                        print("   " + e[0], e[2])
                print("   REPLY:", " / ".join((reply or "").split("\n")))
    print("\ndone")


asyncio.run(main())
