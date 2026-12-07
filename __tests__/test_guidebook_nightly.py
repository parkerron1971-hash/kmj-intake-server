"""The guidebook's nightly test church and the Monday misses list (guidebook_nightly; M-15 guidebook PR 7).

Kevin approved about $0.50 a night (kai/reviews/M-15-chief-guidebook.md §5): every question once a week, a wrong
answer to its chapter's owner desk, what it spent said in the run, and what Chief couldn't answer as one list.
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

import church_guidebook as gb
import guidebook_nightly as gn

NOW = datetime(2026, 12, 6, 6, 30, tzinfo=timezone.utc)


def test_every_how_to_and_common_question_is_asked_once_a_week():
    qs = gn.questions()
    assert len(qs) > 300
    keys = [(q["chapter"], q["id"]) for q in qs]
    assert len(keys) == len(set(keys))
    assert {q["chapter"] for q in qs} <= set(gb.chapters())
    week = [x for i in range(gn.NIGHTS) for x in gn.tonight(qs, NOW + timedelta(days=i))]
    assert sorted((q["chapter"], q["id"]) for q in week) == sorted(keys)        # each once, none twice
    assert all(len(gn.tonight(qs, NOW + timedelta(days=i))) <= gn.MAX_PER_NIGHT for i in range(gn.NIGHTS))


def test_a_night_keeps_a_chapter_together():
    qs = gn.questions()
    night = gn.tonight(qs, NOW)
    chapters = [q["chapter"] for q in night]
    assert chapters == sorted(chapters)                                         # contiguous, not interleaved


def test_what_counts_as_wrong():
    assert gn.verdict("Open Serving, then Volunteers.", {"page": "right", "cant_do": False,
                                                         "contradicts": False}) == []
    assert gn.verdict("Sorry, I couldn't confirm that.", None) == ["couldnt"]
    assert gn.verdict("Go to Giving.", {"page": "wrong"}) == ["wrong_page"]
    assert gn.verdict("I'll do it for you.", {"page": "none", "cant_do": True, "contradicts": True}) == [
        "cant_do", "contradicts"]
    # Naming no page is not a wrong page, and an ungraded answer is judged by its words alone.
    assert gn.verdict("Here's how.", {"page": "none"}) == []
    assert gn.verdict("Here's how.", None) == []


def test_one_question_is_answered_from_the_chapter_and_graded(monkeypatch):
    calls = []

    async def fake_call(client, model, system, user, max_tokens, task, business_id):
        calls.append({"model": model, "system": system, "user": user, "task": task, "bid": business_id})
        if len(calls) == 1:
            return "Open Serving, then Volunteers, and offer the spot.", 0.6
        return json.dumps({"page": "right", "cant_do": True, "contradicts": False,
                           "why": "It offered to text the team itself."}), 0.04

    monkeypatch.setattr(gn, "_call", fake_call)
    item = next(q for q in gn.questions() if q["chapter"] == "serving")
    out = asyncio.run(gn.ask_one(None, item, "b-test"))
    assert out["kinds"] == ["cant_do"] and "text the team" in out["why"]
    assert round(out["cents"], 2) == 0.64
    answer, grade = calls
    assert answer["system"] == gn.ANSWER_SYSTEM and "GUIDEBOOK" in answer["user"] and item["q"] in answer["user"]
    assert "(#serving" in answer["user"]                                        # the chapter, as the lookup reads it
    data = json.loads(grade["user"])
    assert data["guidebook_answer"] == item["a"] and data["guidebook_page"] == item["where"]
    assert "What Chief can do here" in data["may_offer"]
    assert answer["model"] != grade["model"]                                    # Chief's model answers; a small one grades
    assert {c["task"] for c in calls} == {gn.AGENT} and {c["bid"] for c in calls} == {"b-test"}


def test_a_failed_grade_still_catches_couldnt_confirm(monkeypatch):
    async def fake_call(client, model, system, user, max_tokens, task, business_id):
        if system == gn.GRADE_SYSTEM:
            raise RuntimeError("down")
        return "I couldn't confirm where that's done.", 0.5

    monkeypatch.setattr(gn, "_call", fake_call)
    out = asyncio.run(gn.ask_one(None, gn.questions()[0], "b"))
    assert out["kinds"] == ["couldnt"] and out["answer"]


def test_a_wrong_answer_goes_to_its_chapters_owner_desk():
    results = [{"chapter": "serving", "id": "how/a", "q": "How do I offer a spot?", "kinds": ["wrong_page"],
                "why": "It said Giving."},
               {"chapter": "serving", "id": "how/b", "q": "Who is on?", "kinds": []},
               {"chapter": "giving", "id": "how/c", "q": "Statements?", "kinds": []}]
    found = gn.findings(results)
    assert len(found) == 1
    ch = gb.chapters()["serving"]
    assert ch["title"] in found[0]["title"]
    assert ch["owner"] in found[0]["detail"] and "How do I offer a spot?" in found[0]["detail"]
    assert gn.KINDS["wrong_page"] in found[0]["detail"]
    assert gn.chapters_of(results) == {"serving": {"asked": 2, "failed": 1}, "giving": {"asked": 1, "failed": 0}}


def test_a_chapter_is_checked_clean_until_a_later_night_fails_it():
    runs = [{"started_at": "2026-12-01T06:30", "details": {"chapters": {"serving": {"asked": 5, "failed": 0},
                                                                         "giving": {"asked": 4, "failed": 0}}}},
            {"started_at": "2026-12-08T06:30", "details": {"chapters": {"serving": {"asked": 5, "failed": 1}}}},
            {"started_at": "2026-12-09T06:30", "details": {"chapters": {"giving": {"asked": 4, "failed": 0}}}}]
    assert gn.last_clean(list(reversed(runs))) == {"giving": "2026-12-09"}


def test_the_run_says_what_it_spent():
    s = gn.summary_of([{"chapter": "a", "kinds": []}, {"chapter": "b", "kinds": ["couldnt"]}], 31.4)
    assert "Asked 2" in s and "1 went wrong" in s and "$0.31" in s
    assert "Stopped early: the night's cap" in gn.summary_of([], 101.0, "the night's cap")


def _night(monkeypatch, *, church=True, cents=0.6, kinds=()):
    posts, asked = [], []

    async def fake_church(c, headers):
        return {"id": "b-test-church", "type": "church"} if church else None

    async def fake_ask(c, item, bid):
        asked.append(item)
        return {"chapter": item["chapter"], "id": item["id"], "q": item["q"], "routed": True, "cents": cents,
                "kinds": list(kinds), "why": "x" if kinds else ""}

    async def fake_post(c, headers, table, row):
        posts.append((table, row))

    async def fake_already(*a, **k):
        return False

    import llm_call
    import spend_guard
    monkeypatch.setattr(gn, "_test_church", fake_church)
    monkeypatch.setattr(gn, "ask_one", fake_ask)
    monkeypatch.setattr(gn, "_post", fake_post)
    monkeypatch.setattr(gn, "_already", fake_already)
    monkeypatch.setattr(gn, "_service_headers", lambda: {})
    monkeypatch.setattr(llm_call, "api_key", lambda: "k")
    monkeypatch.setattr(spend_guard, "over_budget", lambda bid=None: False)
    return posts, asked


def test_a_night_asks_its_slice_and_records_the_run(monkeypatch):
    monkeypatch.delenv("GUIDEBOOK_NIGHTLY", raising=False)
    posts, asked = _night(monkeypatch)
    out = asyncio.run(gn.night_tick(NOW))
    assert out["ok"] and len(asked) == len(gn.tonight(gn.questions(), NOW))
    runs = [r for t, r in posts if t == "platform_agent_runs"]
    assert len(runs) == 1 and runs[0]["agent"] == gn.AGENT and runs[0]["findings"] == 0
    assert runs[0]["details"]["cost_cents"] == round(0.6 * len(asked), 2) and "Spent $" in runs[0]["summary"]
    assert not [r for t, r in posts if t == "platform_changelog"]


def test_a_wrong_night_files_one_item_per_chapter(monkeypatch):
    posts, asked = _night(monkeypatch, kinds=("contradicts",))
    asyncio.run(gn.night_tick(NOW))
    items = [r for t, r in posts if t == "platform_changelog"]
    assert len(items) == len({q["chapter"] for q in asked}) and all(i["status"] == "pending" for i in items)


def test_the_night_stops_at_its_cap(monkeypatch):
    posts, asked = _night(monkeypatch, cents=40.0)
    asyncio.run(gn.night_tick(NOW))
    assert len(asked) == 3                                                      # 120 cents ≥ the $1 cap
    run = next(r for t, r in posts if t == "platform_agent_runs")
    assert run["details"]["stopped"] == "the night's cap"


def test_no_test_church_or_switched_off_asks_nothing(monkeypatch):
    posts, asked = _night(monkeypatch, church=False)
    assert asyncio.run(gn.night_tick(NOW))["skipped"] and not asked and not posts
    monkeypatch.setenv("GUIDEBOOK_NIGHTLY", "off")
    assert asyncio.run(gn.night_tick(NOW)) == {"skipped": True}
    assert asyncio.run(gn.misses_tick(NOW)) == {"skipped": True}


def test_the_misses_list_ranks_what_chief_couldnt_answer():
    import chief_quality
    wall = chief_quality.WALL_PREFIXES[0] + " ..."
    convos = [{"messages": [{"role": "user", "content": "Who handles parking?"},
                            {"role": "assistant", "content": wall}]},
              {"messages": [{"role": "user", "content": "who handles  parking"},
                            {"role": "assistant", "content": wall}]},
              {"messages": [{"role": "user", "content": "What time is service?"},
                            {"role": "assistant", "content": "10:30."}]}]
    gaps = [{"said": "Who does the weddings?"}]
    nightly = [{"details": {"failed": [{"chapter": "serving", "q": "How do I offer a spot?"}],
                            "unrouted": ["giving: Where are statements?"]}}]
    lines = gn.misses(nightly, gaps, convos)
    assert lines[0]["said"] == "Who handles parking?" and lines[0]["times"] == 2
    assert lines[0]["kind"] == "Chief couldn't verify its answer"
    kinds = {l["kind"]: l for l in lines}
    assert kinds["wrong in the nightly test"]["chapter"] == "serving"
    assert kinds["its words don't find its chapter"]["chapter"] == "giving"
    assert kinds["nobody seems to do it"]["said"] == "Who does the weddings?"
    assert not any("service" in l["said"] for l in lines)                       # an answered turn isn't a miss
    detail = gn.misses_detail(lines)
    assert "most asked first" in detail and "(asked 2 times)" in detail


def test_the_misses_list_is_one_item_and_a_run(monkeypatch):
    monkeypatch.delenv("GUIDEBOOK_NIGHTLY", raising=False)
    posts = []

    async def fake_rows(c, headers, table, params):
        if table == "church_map_asks":
            return [{"said": "Who does the weddings?"}]
        return []

    async def fake_post(c, headers, table, row):
        posts.append((table, row))

    async def fake_already(*a, **k):
        return False

    monkeypatch.setattr(gn, "_rows", fake_rows)
    monkeypatch.setattr(gn, "_post", fake_post)
    monkeypatch.setattr(gn, "_already", fake_already)
    monkeypatch.setattr(gn, "_service_headers", lambda: {})
    out = asyncio.run(gn.misses_tick(NOW))
    assert out["ok"] and out["lines"] == 1
    item = next(r for t, r in posts if t == "platform_changelog")
    assert item["agent"] == gn.MISSES_AGENT and "weddings" in item["detail"]
    assert next(r for t, r in posts if t == "platform_agent_runs")["details"]["read"]["gaps"] == 1


def test_the_test_church_is_the_one_named_test_never_a_sample(monkeypatch):
    import member_asks
    rows = [{"id": "b-old", "name": "Church", "type": "church"},
            {"id": "b-lc", "name": "Love City Church", "type": "church"},
            {"id": "b-sample", "name": "Grace Street (test)", "type": "church", "is_sample": True},
            {"id": "b-test", "name": "Grace Fellowship (test)", "type": "church"},
            {"id": "b-salon", "name": "Test Salon", "type": "salon"}]

    async def fake_rows(c, headers, table, params):
        return rows

    monkeypatch.setattr(gn, "_rows", fake_rows)
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid != "b-other")
    monkeypatch.delenv("GUIDEBOOK_TEST_CHURCH", raising=False)
    assert asyncio.run(gn._test_church(None, {}))["id"] == "b-test"
    rows[:] = rows[:2]
    assert asyncio.run(gn._test_church(None, {}))["id"] == "b-old"              # no test church: the oldest
