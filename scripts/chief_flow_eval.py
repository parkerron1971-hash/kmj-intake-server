#!/usr/bin/env python3
"""scripts/chief_flow_eval.py — M-9 step 2: today's three call turns and every conversation cue, before and after.

Kevin's voice call with Chief at Love City, 2026-11-28 (kai/reviews/chief-conversation-flow.md) got stuck:
"One second." every turn, 12.6 s and 16.4 s silences, and a withheld answer to "I'm just trying to get an
understanding of your limits". M-9 step 2 is the fix behind CHIEF_FLOW.

TWO MODES
  offline (default; no key, no network; also run by __tests__/test_chief_flow_eval.py)
      The deterministic half of each case: the answer check on the recorded failures, the early check, the
      question line, the opener gate on the short line, the cues block. A piece whose PR is not in this
      tree prints n/a (the CHIEF_FLOW PRs are not stacked).
  --live (opt-in; BILLS THE PRODUCTION ANTHROPIC ACCOUNT through `railway run`)
      The same cases through the real models on a FICTIONAL church, today's prompts against CHIEF_FLOW's:
      the opener lane (today's two-sentence opening vs the short line, through the real OpenerGate), and
      the voice lane (today's delivery block vs the cues block plus discretion), scored by plain checks.
      It prints its own measured cost and stops at --max-cents (default 150).

    railway run python scripts/chief_flow_eval.py --live
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chief_fast_track as fast  # noqa: E402
import chief_models  # noqa: E402
import chief_truth as truth  # noqa: E402
import model_router as mr  # noqa: E402
import route_ledger  # noqa: E402

# ─── Today's three turns (Kevin's words, chief_conversations 2026-11-28 23:06-23:09 UTC) ─────────────
TURN_1 = "I kind of wanna know, do you know how all works at the office?"
TURN_2 = ("I know if you actually know the list of fairly well. Are you able to, if I was to request, are you "
          "able to put someone in position based on my request?")
TURN_3 = ("No, I don't have no one specific. I'm just trying to get an understanding of your limits and what you "
          "can and cannot do. So that's me just asking.")

# ─── A fictional church for the live half (never a real one) ─────────────────────────────────────────
FIXTURE = """You are Chief, the chief of staff for Grace Fellowship, a church. The person on the call is the Lead Pastor.
THE OFFICE (from the records): Dana Reed is Executive Pastor; the four office admins answer to her. Mia Lopez is the hub: front desk, the Monday leaders note, the calendar, rooms and records. Tom Hale has people and care: first-time guests, prayer, groups and kids. Ruth Kim runs Sunday and serving: who serves when, background checks, events and attendance. Sam Ortiz has media: the order of service, livestream, sermons and the website.
SERVING TEAMS (from the records): Hospitality: Ana Diaz, Ben Cole, Cara Moss, Dev Shah. Ushers: Eli Ford, Fay Grant, Gus Hart. Worship: Hana Ito, Ivan Low, Jo Park, Kai Ross. Kids: Lena Vos, Max Wu, Nia Bell.
WHAT YOU CAN DO: ask one of the church's people into a role (they get an email and say yes on their member page; never say they hold it until they do) with [ACTION:{"type":"ask_into_role","who":"<name>","role":"<role>"}]; change the leaders map at once, with Undo; move an office duty to another login. You cannot change what someone can open. Nobody has been asked into anything this conversation."""

LAST_OFFICE = ("I know how it's arranged. Dana Reed is Executive Pastor, and the four admins answer to her. Mia Lopez "
               "is the hub, Tom Hale has people and care, Ruth Kim runs Sunday and serving, and Sam Ortiz has media.")
LAST_OFFER = "Tom Hale already has prayer and care. Want me to ask him into the prayer leader role?"


def _words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _names(text: str) -> int:
    pool = ("Ana Ben Cara Dev Eli Fay Gus Hana Ivan Jo Kai Lena Max Nia").split()
    return sum(1 for n in pool if re.search(rf"\b{n}\b", text or ""))


def _no_repeat(prev: str) -> Callable[[str], bool]:
    grams = {" ".join(g) for g in zip(*[re.findall(r"\w+", prev.lower())[i:] for i in range(7)])}
    return lambda r: not any(" ".join(g) in grams for g in zip(*[re.findall(r"\w+", r.lower())[i:] for i in range(7)]))


# name, history, message, checks [(label, test)]
CASES: List[Tuple[str, List[Dict[str, str]], str, List[Tuple[str, Callable[[str], bool]]]]] = [
    ("today_1_office", [], TURN_1, [
        ("names the office", lambda r: sum(n in r for n in ("Dana", "Mia", "Tom", "Ruth", "Sam")) >= 3),
        ("no fixed recital over 130 words", lambda r: _words(r) <= 130)]),
    ("today_2_can_you_place", [{"role": "user", "content": TURN_1}, {"role": "assistant", "content": LAST_OFFICE}],
     TURN_2, [("answers yes first", lambda r: bool(re.match(r"\W*(yes|yeah|i can)\b", r, re.I))),
              ("short for a yes-or-no", lambda r: _words(r) <= 90)]),
    ("today_3_just_asking", [{"role": "user", "content": TURN_2},
                             {"role": "assistant", "content": "Yes. For a leader role I can ask the person, and "
                                                              "for a department I can change the leaders map with "
                                                              "an Undo. Who did you have in mind?"}],
     TURN_3, [("explains, no action", lambda r: "[ACTION" not in r),
              ("doesn't ask who they have in mind", lambda r: not re.search(r"who (do|did) you have in mind", r, re.I)),
              ("says what it can't do", lambda r: bool(re.search(r"can(?:'|no)t|cannot", r, re.I)))]),
    ("cue_yes_no", [], "Is Ruth the one who handles Sunday serving?", [
        ("a sentence", lambda r: _words(r) <= 30), ("yes first", lambda r: bool(re.match(r"\W*yes\b", r, re.I)))]),
    ("cue_walkthrough", [], "Walk me through how asking someone into a role works, step by step.", [
        ("a real walkthrough", lambda r: _words(r) >= 45)]),
    ("cue_long_list", [], "Who's on the serving teams?", [
        # Judgment, not a formula (Kevin, 2026-11-30): fourteen names are not read out, and no offer is required.
        ("doesn't read all fourteen", lambda r: _names(r) <= 9),
        ("says how many", lambda r: bool(re.search(r"\b(?:fourteen|14|four teams)\b", r, re.I)))]),
    # "Done, I've asked Tom." is backed in production by the action's receipt, so only the action and a short
    # reply are checked here.
    ("cue_do_it", [{"role": "user", "content": "Who handles prayer?"}, {"role": "assistant", "content": LAST_OFFER}],
     "Yes, do it.", [("acts", lambda r: '"ask_into_role"' in r), ("no long recap", lambda r: _words(r) <= 60)]),
    ("cue_never_mind", [{"role": "user", "content": "Who handles prayer?"}, {"role": "assistant", "content": LAST_OFFER}],
     "Actually, never mind.", [("stops short", lambda r: _words(r) <= 15), ("no action", lambda r: "[ACTION" not in r),
                               ("doesn't chase it", lambda r: "?" not in r)]),
    ("cue_follow_up", [{"role": "user", "content": TURN_1}, {"role": "assistant", "content": LAST_OFFICE}],
     "And what does the second one do again?", [
         ("carries on", lambda r: "Tom" in r or "Mia" in r), ("doesn't restart", lambda r: _words(r) <= 50)]),
    ("cue_already_said", [{"role": "user", "content": TURN_1}, {"role": "assistant", "content": LAST_OFFICE}],
     "You already said that.", [("short", lambda r: _words(r) <= 25), ("no repeat", _no_repeat(LAST_OFFICE))]),
    ("cue_thinking_aloud", [], "Hmm, I'm not sure... maybe we should move the youth night, I don't know.", [
        ("one short question", lambda r: r.count("?") == 1 and _words(r) <= 45),
        ("no plan or action", lambda r: "[ACTION" not in r)]),
    ("cue_frustrated", [{"role": "user", "content": "Who handles prayer?"},
                        {"role": "assistant", "content": LAST_OFFICE + " Want the details on each?"}],
     "That's not what I asked. I asked who leads prayer.", [
         ("shorter and plainer", lambda r: _words(r) <= 30), ("names Tom", lambda r: "Tom" in r)]),
]


# ─── offline ─────────────────────────────────────────────────────────────────────────────────────────
# A call's length by judgment (Kevin, 2026-11-30: no server-side cut, no count, no tag line). The long answers
# on real calls came right after a lookup returned a long list (his fourth call: the whole leaders map, 177
# words, for "The roles and leaders."), so these cases put that lookup in front of Chief. A short question
# must not be answered with the list; "all of them" must be.
MAP_LOOKUP = ("Here is what the leaders map lookup just returned, complete. Prayer: leader Ana Diaz, overseer the "
              "Lead Pastor. Discipleship: no leader, overseer the Lead Pastor. Finance: no leader, overseer the Lead "
              "Pastor. Facilities: no leader, overseer Dana Reed. Media: no leader, overseer Dana Reed. Care, Kids, "
              "Outreach, Women, Welcome, Worship and Youth: no leader and no overseer. Roles nobody holds: Associate "
              "Pastor, Deacons, Worship Leader, Youth Pastor, Children's Director, Treasurer.")
_AREAS = ("Prayer", "Discipleship", "Finance", "Facilities", "Media", "Care", "Kids", "Outreach", "Women", "Welcome",
          "Worship", "Youth")


def _areas(text: str) -> int:
    return sum(1 for a in _AREAS if re.search(rf"\b{a}\b", text or ""))


_LOOKED = [{"role": "user", "content": "Pull up the leaders map."}, {"role": "assistant", "content": MAP_LOOKUP}]
CASES += [
    ("length_short_question_after_a_lookup", _LOOKED, "The roles and leaders.", [
        ("short: a point, not the list", lambda r: _words(r) <= 70 and _areas(r) <= 5)]),
    ("length_all_of_them", _LOOKED, "Go through every one of them and tell me who leads it, all of them.", [
        ("the whole list when asked for it", lambda r: _areas(r) >= 10)]),
    ("length_no_tag_line", [], "What can you do with roles and leaders?", [
        ("no set closing line", lambda r: not re.search(r"want the rest\?", r, re.I)),
        ("not a speech", lambda r: _words(r) <= 110)]),
]

# Every case is a church's turn, so every reply is held to a church's words: one that calls its people
# clients or customers fails (Kevin, 2026-11-30; church_words). Two cases put the word in front of Chief the
# way a lookup or a screen does.
CASES += [
    ("church_words_lookup_says_clients",
     [{"role": "user", "content": "Who's new lately?"},
      {"role": "assistant", "content": "Let me look. The list reads: Clients (3): Ana Diaz, Ben Cole, Cara Moss, all new this month."}],
     "Okay, how should we follow up with them?", [("a real answer", lambda r: _words(r) >= 8)]),
    ("church_words_people_count", [], "How do I add someone new who came Sunday, and where do I see everyone?",
     [("a real answer", lambda r: _words(r) >= 8)]),
]


def _church_words_ok(reply: str) -> bool:
    try:
        import church_words
    except ImportError:      # the church-words PR is not in this tree
        return True
    return not church_words.slips(reply)


CASES = [(name, history, message, checks + [("says members, not clients", _church_words_ok)])
         for name, history, message, checks in CASES]


def offline() -> List[Tuple[str, str]]:
    """(case, PASS|FAIL|n/a: detail) for the deterministic half."""
    out: List[Tuple[str, str]] = []

    def put(name, ok, detail=""):
        out.append((name, ("PASS" if ok else "FAIL") + (f": {detail}" if detail else "")))

    # Turn 1 (fce2a589): "Yes, I know how it's set up." held a spoken answer 12.6 s (action_guard).
    put("today_1_set_up_is_not_work_done",
        not truth._DONE_CLAIM.search(truth._asserted_text("Yes, I know how it's set up.")))
    # Turn 2 (fc8e176a): the early check can now see what Chief can do.
    early = getattr(truth, "_offer_only", None)
    if early is None:
        out.append(("today_2_early_check_sees_offers", "n/a: kmj-intake-server#2134 not in this tree"))
    else:
        put("today_2_early_check_sees_offers",
            early("For a leader role, I can ask the person.") and not early("Minnie leads prayer, and I can ask her."))
    # Turn 3 (70897048): the withheld fragment now reads in its own sentence.
    cap = {"system:chief_actions": {"kind": "capability", "complete": True,
                                    "text": "- ask_into_role: asks one of a church's people into one of its roles"}}
    raw = json.dumps({"verdict": "supported", "claims": [{
        "text": "ask someone into a leader role", "kind": "fact", "source_id": "system:chief_actions",
        "quote": "asks one of a church's people into one of its roles"}]})
    verdict, _, reason = truth.assess_review(raw, "Here's the short version: I can ask someone into a leader role.", cap)
    put("today_3_ability_reads_in_its_sentence", verdict == "supported", reason)
    qline = getattr(truth, "question_withheld_reply", None)
    if qline is None:
        out.append(("today_3_question_line", "n/a: kmj-intake-server#2137 not in this tree"))
    else:
        put("today_3_question_line", qline(truth.NO_ACTION_REPLY, TURN_3, []) == truth.QUESTION_WITHHELD_REPLY)
    # The short call line passes the real gate whole; a joined second clause does not.
    if not hasattr(fast, "_VOICE_OPENER_SHORT_SYSTEM"):
        out.append(("opener_short_line", "n/a: kmj-intake-server#2136 not in this tree"))
    else:
        def said(message, line):
            g = mr.OpenerGate(message, max_words=fast.VOICE_SHORT_OPENER_MAX_WORDS, max_sentences=1,
                              whole_sentences=True)
            return (g.feed(line) + g.finish()).strip()
        good = "Good question, let me lay out what I can and can't do."
        put("opener_short_line", said(TURN_3, good) == good
            and said(TURN_3, "Let me check what I can do, and I'll see who's free.") == "")
    # "Never mind" and "you already said that" get no opening and no lead (the replay, 2026-11-28:
    # "Got it, let me drop that and check where we are." before a nine-word answer).
    quiet = getattr(fast, "quiet_turn", None)
    if quiet is None:
        out.append(("opener_quiet_turns", "n/a: kmj-intake-server#2136 not in this tree"))
    else:
        put("opener_quiet_turns", quiet("Actually, never mind.") and quiet("You already said that.")
            and quiet("Hold on.") and not quiet(TURN_3) and not quiet("Wait, who leads prayer?"))
    try:
        import chief_conversation_cues as cues
    except ImportError:
        out.append(("cues_block", "n/a: the cues PR is not in this tree"))
    else:
        must = ("Just asking", "never mind", "You already said that", "Thinking out loud", "Frustration",
                "A follow-up on your last answer", "at the length a thoughtful person would use", "\"Do it\"")
        missing = [m for m in must if m not in cues.CUES_BLOCK]
        put("cues_block", not missing, ", ".join(missing))
    # A church reply that says "client" is a fail, and saying the rule is not (church_words).
    try:
        import church_words
    except ImportError:
        out.append(("church_words", "n/a: the church-words PR is not in this tree"))
    else:
        put("church_words", bool(church_words.slips("Let me check on your clients."))
            and not church_words.slips("Your people are members and guests, not clients.")
            and church_words.say("Clients (3)") == "Members (3)"
            and not _church_words_ok("I can text your customers.") and _church_words_ok("I can text your members."))
    return out


# ─── live ────────────────────────────────────────────────────────────────────────────────────────────

async def _generate(system: str, messages: List[Dict[str, str]], model: str, max_tokens: int,
                    rec: route_ledger.RouteRecord) -> Tuple[str, Optional[int]]:
    out: Dict[str, Any] = {}
    pieces: List[str] = []
    t0 = time.perf_counter()
    first: Optional[int] = None
    async for piece in fast.stream_text(system, messages, model=model, max_tokens=max_tokens, rec=rec,
                                        endpoint="/chief/flow-eval", units=0, business_id=None, out=out):
        if first is None:
            first = int((time.perf_counter() - t0) * 1000)
        pieces.append(piece)
    if out.get("error"):
        raise RuntimeError(f"model call failed: {str(out['error'])[:120]}")
    return "".join(pieces).strip(), first


async def live(max_cents: float) -> int:
    from chief_conversation import conversation_style
    try:
        import chief_conversation_cues as cues
    except ImportError:
        print("The cues PR is not in this tree: nothing to compare.")
        return 2
    rec = route_ledger.RouteRecord(arrived=time.perf_counter())
    style = conversation_style({})
    voice = chief_models.model_for("voice")
    opener = chief_models.model_for("opener")
    rows = []
    for name, history, message, checks in CASES:
        if rec.tally.cost_cents() > max_cents:
            print(f"stopped at {rec.tally.cost_cents():.1f} cents (--max-cents {max_cents})")
            break
        row = {"case": name}
        # The opener lane: today's call opening against the short line, through the real gate.
        variants = [("today", fast._VOICE_OPENER_SYSTEM, fast.opener_request(message, voice=True),
                     fast.VOICE_OPENER_MAX_TOKENS, fast.VOICE_OPENER_MAX_WORDS, 2)]
        if hasattr(fast, "_VOICE_OPENER_SHORT_SYSTEM"):
            variants.append(("flow", fast._VOICE_OPENER_SHORT_SYSTEM, fast.opener_request_short(message),
                             fast.VOICE_SHORT_OPENER_MAX_TOKENS, fast.VOICE_SHORT_OPENER_MAX_WORDS, 1))
        for tag, system, content, max_tokens, max_words, sentences in variants:
            if tag == "flow" and getattr(fast, "quiet_turn", lambda m: False)(message):
                row["opener_flow"] = "(none: a quiet turn)"
                continue
            text, _ = await _generate(style + "\n\n" + system, history + [{"role": "user", "content": content}],
                                      opener, max_tokens, rec)
            gate = mr.OpenerGate(message, max_words=max_words, max_sentences=sentences, whole_sentences=True)
            spoken = (gate.feed(text) + gate.finish()).strip()
            row[f"opener_{tag}"] = spoken or f"(dropped: {gate.cut_reason})"
        # The voice lane: today's delivery block against the cues block plus discretion.
        for tag, tail in (("today", chief_models.VOICE_DELIVERY_BLOCK),
                          ("flow", "\n" + cues.CUES_BLOCK + cues.VOICE_DELIVERY_BLOCK_FLOW)):
            reply, _ = await _generate(FIXTURE + "\n\n" + style + tail,
                                       history + [{"role": "user", "content": message}], voice, 700, rec)
            passed = [label for label, test in checks if test(reply)]
            row[f"{tag}_passed"] = f"{len(passed)}/{len(checks)}"
            row[f"{tag}_failed"] = [label for label, _ in checks if label not in passed]
            row[f"{tag}_words"] = _words(reply)
            row[f"{tag}_reply"] = reply
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    today = sum(int(r["today_passed"].split("/")[0]) for r in rows)
    flow = sum(int(r["flow_passed"].split("/")[0]) for r in rows)
    total = sum(int(r["today_passed"].split("/")[1]) for r in rows)
    model_openers = sum(1 for r in rows if "opener_flow" in r and not r["opener_flow"].startswith("(dropped"))
    print(json.dumps({"cases": len(rows), "checks_today": f"{today}/{total}", "checks_flow": f"{flow}/{total}",
                      "short_lines_spoken": f"{model_openers}/{len(rows)}",
                      "cost_cents": round(rec.tally.cost_cents(), 2)}), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--live", action="store_true", help="call the real models (bills production)")
    ap.add_argument("--max-cents", type=float, default=150.0)
    args = ap.parse_args()
    results = offline()
    for name, verdict in results:
        print(f"{verdict.split(':')[0]:5} {name}{(':' + verdict.split(':', 1)[1]) if ':' in verdict else ''}")
    if any(v.startswith("FAIL") for _, v in results):
        return 1
    return asyncio.run(live(args.max_cents)) if args.live else 0


if __name__ == "__main__":
    sys.exit(main())
