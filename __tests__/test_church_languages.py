"""Bilingual churches, Spanish first: the setup, switched off (church_languages; M-15 guidebook PR 8).

Kevin, 2026-12-02 (kai/reviews/M-15-chief-guidebook.md §7): "build the setup so it's ready" for the day he finds a
Spanish-speaking church. Off by default; nothing changes for any church until then.
"""
import pytest
from fastapi import HTTPException

import church_languages as cl

CHURCH = {"id": "b-1", "type": "church", "name": "Grace", "settings": {
    "languages": {"church": ["en", "es"], "services": [{"service": "11:00", "language": "es"},
                                                       {"service": "9:00", "language": "fr"}]}}}


def test_off_unless_switched_on(monkeypatch):
    monkeypatch.delenv("CHURCH_LANGUAGES", raising=False)
    assert cl.mode() == "off" and not cl.church_open("b-1")
    assert cl.turn_line(CHURCH) == ""
    monkeypatch.setenv("CHURCH_LANGUAGES", "owner")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda bid: bid == "b-lc")
    assert not cl.church_open("b-1") and cl.church_open("b-lc")
    monkeypatch.setenv("CHURCH_LANGUAGES", "nonsense")
    assert cl.mode() == "off"


def test_a_church_is_english_until_it_says_otherwise():
    assert cl.of_church({"settings": {}}) == {"church": ["en"], "services": []}
    got = cl.of_church(CHURCH)
    assert got["church"] == ["en", "es"]
    assert got["services"] == [{"service": "11:00", "language": "es"}]     # a language it doesn't speak is dropped
    assert cl.bilingual(CHURCH) and not cl.bilingual({"settings": {}})


def test_a_persons_language_is_on_their_record():
    assert cl.of_person({"metadata": {"language": "es"}}) == "es"
    assert cl.of_person({"metadata": {"language": "fr"}}) is None
    assert cl.of_person({"metadata": None}) is None and cl.of_person(None) is None


def test_chief_hears_a_bilingual_churchs_languages(monkeypatch):
    monkeypatch.setenv("CHURCH_LANGUAGES", "on")
    line = cl.turn_line(CHURCH)
    assert "LANGUAGES (on here)" in line and "English and Spanish" in line
    assert "the 11:00 service is in Spanish" in line
    assert "one version for each language" in line and "show both for approval" in line
    assert 'language: "es"' in line
    assert cl.turn_line({"id": "b-2", "settings": {}}) == ""                 # one language: nothing to say


def test_what_may_be_saved():
    assert cl.clean({"church": ["en", "es", "en"], "services": [{"service": " 11:00 ", "language": "es"},
                                                                {"service": "", "language": "en"}]}) == {
        "church": ["en", "es"], "services": [{"service": "11:00", "language": "es"}]}
    for bad in ({"church": []}, {"church": ["fr"]},
                {"church": ["en"], "services": [{"service": "11:00", "language": "es"}]}):
        with pytest.raises(ValueError):
            cl.clean(bad)


def test_the_church_saves_only_its_own_key(monkeypatch):
    import business_settings
    seen = {}

    def fake_merge(bid, set=None, drop=(), under=()):
        seen.update(bid=bid, set=set)
        return {"other": 1, **set}

    monkeypatch.setattr(business_settings, "merge", fake_merge)
    out = cl.save_church(CHURCH, {"church": ["es", "en"]})
    assert seen == {"bid": "b-1", "set": {"languages": {"church": ["es", "en"], "services": []}}}
    assert out["church"] == ["es", "en"]
    monkeypatch.setattr(business_settings, "merge", lambda *a, **k: None)
    with pytest.raises(LookupError):
        cl.save_church(CHURCH, {"church": ["en"]})


def test_a_persons_language_is_set_only_at_their_own_church(monkeypatch):
    import sb_clients
    gets, patches = [], []
    pid = "11111111-2222-3333-4444-555555555555"
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: gets.append(path) or [{"id": pid, "metadata": {"x": 1, "language": "en"}}])
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda path, body, **k: patches.append((path, body)) or [{}])
    assert cl.save_person(CHURCH, pid, "es") == {"contact_id": pid, "language": "es"}
    assert "business_id=eq.b-1" in gets[0] and "business_id=eq.b-1" in patches[0][0]
    assert patches[0][1] == {"metadata": {"x": 1, "language": "es"}}          # the rest of the record is kept
    cl.save_person(CHURCH, pid, None)
    assert patches[1][1] == {"metadata": {"x": 1}}
    with pytest.raises(ValueError):
        cl.save_person(CHURCH, pid, "fr")
    with pytest.raises(ValueError):
        cl.save_person(CHURCH, "not-an-id", "es")
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: [])
    with pytest.raises(KeyError):
        cl.save_person(CHURCH, pid, "es")


def test_the_routes_wait_on_the_switch(monkeypatch):
    monkeypatch.delenv("CHURCH_LANGUAGES", raising=False)
    assert cl.languages("b-1", session=None, biz=CHURCH) == {"on": False}
    with pytest.raises(HTTPException) as e:
        cl.languages_save("b-1", {"church": ["en"]}, session=None, biz=CHURCH)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        cl.languages("b-1", session=None, biz={"id": "b-3", "type": "salon", "settings": {}})
    assert e.value.status_code == 404
    monkeypatch.setenv("CHURCH_LANGUAGES", "on")
    got = cl.languages("b-1", session=None, biz=CHURCH)
    assert got["on"] and got["church"] == ["en", "es"] and got["choices"] == cl.LANGS
    with pytest.raises(HTTPException) as e:
        cl.languages_save("b-1", {"church": ["fr"]}, session=None, biz=CHURCH)
    assert e.value.status_code == 400


def test_the_guidebook_reads_spanish_only_where_languages_are_on(monkeypatch):
    import chief_guidebook as cg
    import church_guidebook as gb
    monkeypatch.delenv("CHURCH_LANGUAGES", raising=False)
    assert not cg._spanish(CHURCH, {"language": "es"})
    monkeypatch.setenv("CHURCH_LANGUAGES", "on")
    assert cg._spanish(CHURCH, {"language": "es"}) and not cg._spanish(CHURCH, {"language": "en"})
    ch = gb.chapters()["serving"]
    monkeypatch.setattr(gb, "translations", lambda es_dir=None: {})
    assert cg._es_of("serving") is None and cg._in_spanish(ch) is ch
    monkeypatch.setattr(gb, "translations", lambda es_dir=None: {"servir": {
        "id": "servir", "translates": "serving", "title": "Servir", "what": "Quién sirve y cuándo."}})
    es = cg._in_spanish(ch)
    assert es["title"] == "Servir" and es["what"] == "Quién sirve y cuándo."
    assert es["pages"] == ch["pages"] and es.get("verbs") == ch.get("verbs")  # one source per fact


def test_the_lookup_offers_spanish_in_its_schema():
    import chief_guidebook as cg
    assert cg.TOOL["input_schema"]["properties"]["language"]["enum"] == ["en", "es"]
