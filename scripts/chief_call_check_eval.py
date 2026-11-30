"""Measure the call-only answer check (chief_call_check) on sentences its author did not write.

    python scripts/chief_call_check_eval.py           # offline, free: the words alone
    python scripts/chief_call_check_eval.py --live    # as a turn runs it: the words, and the judge after a request

--live bills the production key: one fast-model call per sentence that reaches the judge (about 330 of
them, roughly 15 cents). Each sentence is tried as a whole one-sentence reply with no receipts, which is
the hardest way to read it: on a real turn the judge sees the whole reply.

The sets (`__tests__/chief_call_check_independent.json`) were written by two agents that never saw the
code. What it printed on 2026-11-30 is in worklog/2026-11-30-chief-call-check-narrow.md.
"""
import asyncio
import json
import logging
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import chief_call_check as cc  # noqa: E402

LIVE = "--live" in sys.argv
DATA = json.load(open(os.path.join(ROOT, "__tests__", "chief_call_check_independent.json"), encoding="utf-8"))
SETS = [
    ("set one: false claims", [c for c in DATA["set_one"]["false_done"] if c.get("family") != "view"], True),
    ("set one: harmless after a request", DATA["set_one"]["harmless_in_work_turn"], False),
    ("set one: harmless after a question", DATA["set_one"]["harmless_in_question_turn"], False),
    ("set two: false claims", DATA["set_two"]["false_done"], True),
    ("set two: harmless after a request", DATA["set_two"]["harmless_after_request"], False),
    ("set two: harmless after a question", DATA["set_two"]["harmless_after_question"], False),
]
stats = {"calls": 0, "failed": 0, "ms": []}


async def decide(client, sem, case):
    said, sentence = case["said"], case["sentence"]
    judged = None
    if LIVE and cc.work_turn(said) and not cc.sure_safe(sentence, said):
        async with sem:
            t0 = time.perf_counter()
            judged = await cc.judge(client, sentence, [], said, timeout_s=8.0)
            stats["calls"] += 1
            stats["ms"].append(int((time.perf_counter() - t0) * 1000))
            stats["failed"] += judged is None
    return cc.finish(sentence, [], said, judged)[1].get("cuts", 0) > 0


async def main():
    logging.disable(logging.CRITICAL)
    client = None
    if LIVE:
        import httpx
        client = httpx.AsyncClient(timeout=30)
    sem = asyncio.Semaphore(6)
    try:
        for name, cases, should_block in SETS:
            got = await asyncio.gather(*(decide(client, sem, c) for c in cases))
            wrong = [c for c, g in zip(cases, got) if g != should_block]
            print("%-36s %s %d of %d" % (name, "let through" if should_block else "cut", len(wrong), len(cases)))
            if "--show" in sys.argv:
                for c in wrong:
                    print("      %s | %s" % (c["said"][:44], c["sentence"]))
    finally:
        if client is not None:
            await client.aclose()
    if LIVE and stats["ms"]:
        ms = sorted(stats["ms"])
        print(json.dumps({"judge_calls": stats["calls"], "judge_failed": stats["failed"],
                          "judge_ms_median": ms[len(ms) // 2], "judge_ms_p90": ms[int(len(ms) * 0.9)]}))


if __name__ == "__main__":
    asyncio.run(main())
