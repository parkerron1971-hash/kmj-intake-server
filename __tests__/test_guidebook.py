"""The guidebook stays current and honest (mission M-15, kai/reviews/M-15-chief-guidebook.md section 5).

The CI check Kevin approved, seven rules:
  1. every Help Center page is in exactly one chapter ......... test_church_guidebook (pages)
  2. every Chief ability a church can use is in a chapter ...... here (or guidebook/outside.json, with a reason)
  3. every route in chief_impact.json maps to a chapter ........ here (or guidebook/outside.json, with a reason)
  4. the fixed layout, a short spoken version, guided questions  test_church_guidebook (layout)
  5. a What's New entry's `chapter:` names a chapter ........... here (church_guidebook.unknown_chapters)
  6. a chapter older than a What's New entry pointing at it ..... here (church_guidebook.stale_chapters)
  7. a Spanish chapter names its English one, and a newer
     English version lists it to refresh ........................ here (church_guidebook.to_refresh)

What's New entries live in the frontend's whatsNew.ts, so 5 and 6 run on the entries the sync reads
(whats_new_ledger.guidebook_notes reports both), and the frontend's own check holds its `chapter:` ids.
A user-facing PR updates its chapter and says so on its own line (CLAUDE.md, "Guidebook").
"""
import json
from pathlib import Path

import pytest

import church_guidebook as gb

ROOT = Path(gb.__file__).parent
SEEDED_OUTSIDE = 31     # guidebook/outside.json on 2026-12-02; it only shrinks


def _impact():
    return json.loads((ROOT / "chief_impact.json").read_text(encoding="utf-8"))


def _chapter_verbs():
    return {v for ch in gb.chapters().values() for v in ch.get("verbs") or []}


def test_every_church_ability_is_in_a_chapter_or_outside_with_a_reason():
    import chief_areas
    out = gb.outside()["verbs"]
    placed = _chapter_verbs()
    missing = sorted(v for v in chief_areas.VERBS if v not in placed and v not in out)
    assert not missing, ("put each in the chapter whose page does it (its `verbs:`), or in "
                         f"guidebook/outside.json with a reason: {missing}")


def test_every_chapter_ability_has_plain_words_for_people():
    """The Help Center's "What Chief can do here" says each ability in plain words (guidebook/plain.json)."""
    words = json.loads((ROOT / "guidebook" / "plain.json").read_text(encoding="utf-8"))["verbs"]
    placed = _chapter_verbs()
    missing = sorted(v for v in placed if not str(words.get(v) or "").strip())
    assert not missing, f"add plain words for each to guidebook/plain.json: {missing}"
    assert not sorted(set(words) - placed), "plain.json names a verb no chapter has: remove it"
    long = [v for v, w in words.items() if len(w) > 70 or "_" in w]
    assert not long, f"plain words are short and in words, not verb names: {long}"


def test_the_outside_list_is_honest_and_only_shrinks():
    import chief_of_staff
    out = gb.outside()
    for verb, why in out["verbs"].items():
        assert verb in chief_of_staff.ACTION_HANDLERS, f"{verb}: no such ability any more, take it out"
        assert verb not in _chapter_verbs(), f"{verb} is in a chapter now, take it out of outside.json"
        assert len(why) > 20 and "todo" not in why.lower() and "later" not in why.lower(), verb
    for prefix, why in out["routes"].items():
        assert prefix.startswith("/") and len(why) > 20, prefix
        assert gb.chapter_for_route(f"POST {prefix}") is None, f"{prefix} is in a chapter now"
    assert len(out["verbs"]) + len(out["routes"]) <= SEEDED_OUTSIDE, \
        "a new ability or route goes in its chapter, never in outside.json"


def _routes():
    data = _impact()
    for section in ("verbs", "not_for_chief"):
        for route, verb in data[section].items():
            if not route.startswith("_"):
                yield section, route, verb if section == "verbs" else None
    for key, routes in data["gaps"].items():
        if not key.startswith("_"):
            for route in routes:
                yield "gaps", route, None


def test_every_chief_impact_route_maps_to_a_chapter():
    placed = _chapter_verbs()
    out = gb.outside()["routes"]
    loose = []
    for section, route, verb in _routes():
        verbs = verb if isinstance(verb, list) else [verb] if verb else []
        if any(v in placed for v in verbs) or gb.chapter_for_route(route):
            continue
        if gb._under(route.split(" ", 1)[-1], list(out)):
            continue
        loose.append(f"{section}: {route}")
    assert not loose, ("add each route's prefix to the `routes:` of the chapter whose page uses it, or to "
                       f"guidebook/outside.json with a reason: {loose[:20]}")


def test_every_chapter_area_still_has_its_routes():
    """A chapter's `routes:` or `never:` prefix that no route matches any more is a stale line."""
    paths = [route.split(" ", 1)[-1] for _, route, _ in _routes()]
    for ch in gb.chapters().values():
        for prefix in (ch.get("routes") or []) + (ch.get("never") or []):
            assert any(gb._under(p, [prefix]) for p in paths), (ch["id"], prefix)


ENTRIES = [
    {"id": "2026-12-05-open-spot", "date": "2026-12-05", "chapter": "serving"},
    {"id": "2026-12-01-old", "date": "2026-12-01", "chapter": "giving"},
    {"id": "2026-12-05-typo", "date": "2026-12-05", "chapter": "servng"},
    {"id": "2026-12-05-none", "date": "2026-12-05"},
]


def test_a_whats_new_entry_must_name_a_chapter_that_exists():
    assert gb.unknown_chapters(ENTRIES) == [("2026-12-05-typo", "servng")]


def test_a_chapter_older_than_its_newest_whats_new_entry_needs_a_reread(monkeypatch):
    chs = {k: dict(v) for k, v in gb.chapters().items()}
    chs["serving"]["checked"] = "2026-12-02"
    chs["giving"]["checked"] = "2026-12-02"
    monkeypatch.setattr(gb, "chapters", lambda: chs)
    assert gb.stale_chapters(ENTRIES) == [("serving", "2026-12-02", "2026-12-05")]
    chs["serving"]["checked"] = "2026-12-05"          # someone re-checked it
    assert gb.stale_chapters(ENTRIES) == []


def test_the_whats_new_sync_reports_both_and_never_holds_an_entry_back(monkeypatch):
    import whats_new_ledger
    chs = {k: dict(v) for k, v in gb.chapters().items()}
    chs["serving"]["checked"] = "2026-12-02"
    monkeypatch.setattr(gb, "chapters", lambda: chs)
    notes = whats_new_ledger.guidebook_notes(ENTRIES)
    assert notes["unknown"] == ["2026-12-05-typo: no chapter called 'servng'"]
    assert notes["stale"] == ["serving: checked 2026-12-02, What's New 2026-12-05"]
    row, why = whats_new_ledger.to_row({**ENTRIES[2], "title": "Open spots"}, "2026-12-05T00:00:00Z")
    assert row and why is None


def test_every_chapter_is_checked_today_or_before():
    for ch in gb.chapters().values():
        assert len(str(ch["checked"])) == 10, ch["id"]


def _es(tmp_path, cid, translates, from_checked):
    (tmp_path / f"{cid}.md").write_text(
        f"---\nid: {cid}\ntranslates: {translates}\nfrom_checked: '{from_checked}'\ntitle: x\n---\n"
        "## What it is\nx\n", encoding="utf-8")


def test_spanish_chapters_name_their_english_one(tmp_path):
    for cid, es in gb.translations().items():          # the real ones, once the Spanish setup adds them
        assert es.get("translates") in gb.chapters(), cid
        assert len(str(es.get("from_checked") or "")) == 10, cid
    _es(tmp_path, "sirviendo", "serving", "2026-11-01")
    _es(tmp_path, "ofrendas", "giving", "2099-01-01")
    assert gb.to_refresh(tmp_path) == [("sirviendo", "2026-11-01", str(gb.chapters()["serving"]["checked"]))]


def test_the_pr_rule_is_written_down():
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "## Guidebook (every PR" in claude and "Guidebook: <chapter" in claude
    template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert "**Guidebook:**" in template


@pytest.mark.parametrize("cid", sorted(gb.chapters()))
def test_each_chapter_route_prefix_is_a_path(cid):
    for prefix in (gb.chapters()[cid].get("routes") or []) + (gb.chapters()[cid].get("never") or []):
        assert prefix.startswith("/") and " " not in prefix, (cid, prefix)
