"""The Rivers of Living Water site (sites/rivers-muskegon/) builds clean and installs safely.

Every page renders through build.py, home included; the script, styles and
photos it names are real assets the site-asset route serves, and the
committed assets match a fresh build of src/; nothing from the design
concept leaks onto the live site (its notes panel, the borrowed Montreal
address, "Concept preview", made-up prayer requests); the prayer watch is
on (Kevin, 2026-12-08) and the houses' guessed times stay labelled as
examples; every form sends a shape the church's form door accepts; every page path and old address
reaches the church site through the real routers; and site_sync installs it
only into the church's own row.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import site_sync  # noqa: E402

SITE = os.path.join(ROOT, "sites", "rivers-muskegon")
CHURCH_BUSINESS_ID = "eee37d1f-48a1-4a29-ae52-ce467dfdb505"
ASSET_URL_RE = re.compile(r"/public/site-assets/rivers-muskegon/([a-z0-9_-]+\.(?:webp|css|js))")


def _load_build():
    spec = importlib.util.spec_from_file_location("rivers_muskegon_site_build", os.path.join(SITE, "build.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def build():
    return _load_build()


@pytest.fixture(scope="module")
def pages(build):
    return build.render_pages()


def _asset(name):
    with open(os.path.join(SITE, "assets", name), encoding="utf-8") as f:
        return f.read()


def test_render_pages_returns_every_page_and_home(build, pages):
    assert "home" in pages and set(pages) == set(build.PAGES)
    assert all(p.startswith("<!DOCTYPE html>") and "</html>" in p for p in pages.values())


def test_every_page_id_installs(build, pages):
    from site_page_helpers import RESERVED_PAGE_IDS, valid_page_id
    assert len(pages) <= site_sync.MAX_SITE_PAGES
    for pid in pages:
        assert valid_page_id(pid) and pid not in RESERVED_PAGE_IDS, pid
    # the church has a prayer watch, so its page installs
    assert "prayer-watch" in pages


def test_the_committed_assets_match_a_fresh_build(build, tmp_path):
    build.build_assets(out=str(tmp_path))
    for name in ("app.css", "app.js", "data.js"):
        assert (tmp_path / name).read_text(encoding="utf-8") == _asset(name), \
            f"assets/{name} is behind src/: run python sites/rivers-muskegon/build.py --assets"


def test_every_asset_a_page_or_script_names_is_served(pages):
    import public_site
    named = set()
    for text in list(pages.values()) + [_asset("app.js"), _asset("data.js")]:
        named |= set(ASSET_URL_RE.findall(text))
    assert {"app.css", "app.js", "data.js"} <= named
    assert len([n for n in named if n.endswith(".webp")]) >= 40
    for name in named:
        assert public_site._site_asset_path("rivers-muskegon", name) is not None, name
    # the build's own sources are never served
    for name in ("build.py", "app.src.js", "chrome.html"):
        assert public_site._site_asset_path("rivers-muskegon", name) is None, name


def test_scripts_and_styles_are_served_with_their_types():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI
    import public_site
    app = FastAPI()
    app.add_api_route("/public/site-assets/{slug}/{name}", public_site.site_asset)
    client = TestClient(app)
    js = client.get("/public/site-assets/rivers-muskegon/app.js")
    css = client.get("/public/site-assets/rivers-muskegon/app.css")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    assert client.get("/public/site-assets/rivers-muskegon/build.py").status_code == 404


def test_no_build_time_tokens_and_the_section_tokens_stay_in_a_comment(pages):
    for pid, html in pages.items():
        assert re.findall(r"\{\{([A-Z_]+)\}\}", html.split("<!-- Products, gallery")[0]) == [], pid
        assert "{{PRODUCTS_SECTION}}{{GALLERY_SECTION}}{{TESTIMONIALS_SECTION}} -->" in html, pid


CONCEPT_LEFTOVERS = ("riversglobal.org", "Concept preview", "Design notes", "dnPill",
                     "Example requests", "Example positions", "On the live site")


def test_nothing_from_the_design_concept_reaches_the_site(pages):
    for name, text in list(pages.items()) + [("app.js", _asset("app.js")), ("data.js", _asset("data.js"))]:
        for bad in CONCEPT_LEFTOVERS:
            assert bad not in text, f"{name}: {bad!r}"
    # the made-up prayer wall is gone
    assert 'data-w="wall"' not in pages["prayer"] and 'id="pr-wall"' not in pages["prayer"]


def test_the_prayer_watch_is_on_everywhere_the_design_shows_it(build, pages):
    # Kevin, 2026-12-08: the church has a watch; keep the design's hours until it sets its own.
    assert build.WATCH_ON is True
    assert "/prayer-watch" not in build.REDIRECTS
    for html in pages.values():
        assert "window.RIVERS_WATCH=true" in html
    assert 'data-w="watchline"' in pages["home"] and "hour prayer watch, shared" in pages["home"]
    for widget in ('data-w="watchline"', 'data-w="onwallcard"', 'data-w="dial"', 'data-w="watchstrip"'):
        assert widget in pages["prayer"], widget
    assert "One prayer watch" in pages["global"] and 'href="/prayer-watch"' in pages["global"]
    watch = pages["prayer-watch"]
    assert 'data-w="joinwatch"' in watch and 'data-w="watchtable"' in watch and 'id="w-join"' in watch
    assert "Example schedule" in watch          # the hours are the design's until the church sets them
    assert "const WATCH_ON = window.RIVERS_WATCH === true;" in _asset("app.js")


def test_muskegon_times_are_real_and_the_other_houses_times_say_example():
    data, js = _asset("data.js"), _asset("app.js")
    flags = dict(re.findall(r"(muskegon|nairobi|maparasha|malitisa|lahore|tharparkar):\s*\{.*?servicesExample:(true|false)", data, re.S))
    assert flags == {"muskegon": "false", "nairobi": "true", "maparasha": "true",
                     "malitisa": "true", "lahore": "true", "tharparkar": "true"}
    assert 'example:"Example time"' in data and 'h.servicesExample ? ` <span class="ex">${esc(T.example)}</span>`' in js
    assert "Other houses show example times until they share theirs." in js
    # Muskegon: Sundays 11 AM, Wednesdays 7 PM
    assert 'name:"Sunday Worship", when:"Sundays", dow:0, h:11, m:0' in data
    assert 'name:"Wednesday Worship", when:"Wednesdays", dow:3, h:19, m:0' in data
    assert "Contact us for times" not in js


def test_every_internal_link_lands_on_a_page_the_site_builds(build, pages):
    paths = {("/" if p == "home" else f"/{p}") for p in pages}
    for pid, html in pages.items():
        for href in re.findall(r'href="(/[^"]*)"', html):
            if href.startswith(("/public/", "/sites/")):
                continue
            path, _, frag = href.partition("#")
            assert path in paths, f"{pid}: {href}"
            if frag:
                target = "home" if path == "/" else path[1:]
                assert f'id="{frag}"' in pages[target], f"{pid}: {href}"


def test_forms_post_to_the_churchs_own_door_in_shapes_it_accepts(build, pages):
    import website_forms
    js = _asset("app.js")
    assert '"/sites/" + (window.RIVERS_BUSINESS || "") + "/contact-submit"' in js
    for html in pages.values():
        assert f'window.RIVERS_BUSINESS="{CHURCH_BUSINESS_ID}"' in html
        assert f'window.RIVERS_API="{build.API_BASE}"' in html
    assert 'form: "connect_card"' in js and 'form: "prayer_request"' in js
    assert js.count('form: "connect_card"') == 2   # Plan a visit and Take an hour on the wall
    # the exact shapes the planner and the prayer request build
    visit = website_forms.validate({
        "name": "Ada Lovelace", "email": "ada@example.com", "phone": "", "form": "connect_card",
        "message": "Plan a visit\nWhich service: Sun, Dec 13 · Sunday Worship · 11:00 AM\nAdults: 2\nBringing kids: no",
        "fields": {"first_name": "Ada", "visits": "Sun, Dec 13 · Sunday Worship · 11:00 AM",
                   "interests": ["Plan a visit"], "notes": "Adults: 2. Bringing kids: no."},
        "submission_id": "s-1"})
    assert visit["form"] == "connect_card"
    prayer = website_forms.validate({
        "name": "Ada Lovelace", "email": "ada@example.com", "form": "prayer_request",
        "message": "Prayer request\nAbout: Healing\nWho may see it: Pastors only\nFollow-up: yes",
        "fields": {"first_name": "Ada", "request": "Healing", "share": "Pastors only", "follow_up": True},
        "submission_id": "s-2"})
    assert prayer["form"] == "prayer_request"
    hour = website_forms.validate({
        "name": "Ada Lovelace", "email": "ada@example.com", "form": "connect_card",
        "message": "Prayer watch: took an hour on the wall\nHouse and hour: Rivers Lahore · 5 AM Lahore time · 7 PM yours",
        "fields": {"first_name": "Ada", "interests": ["Prayer watch"],
                   "notes": "Took an hour on the wall: Rivers Lahore · 5 AM Lahore time · 7 PM yours."},
        "submission_id": "s-3"})
    assert hour["fields"]["interests"] == ["Prayer watch"]
    # the forms never promise what the system can't do
    for promise in ("reminder the day before", "email you when someone has prayed", "prayer wall without your name",
                    "short prayer guide", "prayer guide for your hour"):
        assert promise not in js and all(promise not in h for h in pages.values()), promise


def test_giving_and_events_come_from_the_church_account(pages):
    for pid in ("give", "global", "wells"):
        html = pages[pid]
        assert html.count("<!--solutionist:give-form-->") == 1 and html.count("<!--/solutionist:give-form-->") == 1, pid
        assert 'data-w="give"' not in html, pid
    assert pages["events"].count("<!--solutionist:events-->") == 1


GIVING_ON = {"id": CHURCH_BUSINESS_ID, "name": "Rivers", "type": "ministry", "stripe_account_id": "acct_TEST123",
             "payment_provider": "stripe", "settings": {"giving": {"enabled": True, "funds": ["General", "Missions"]}}}


def test_the_give_areas_fill_the_way_production_fills_them(build, pages):
    import giving_router
    for pid in ("give", "global", "wells"):
        paused = giving_router.fill_give_slots(pages[pid], {"id": CHURCH_BUSINESS_ID, "settings": {}}, build.SLUG, api_origin="")
        assert "Online giving is paused right now." in paused and "<!--solutionist:give-" not in paused, pid
        assert "give-fallback" not in paused, pid
        unread = giving_router.fill_give_slots(pages[pid], None, build.SLUG, api_origin="")
        assert "give-fallback" in unread and "<!--solutionist:give-" not in unread, pid


def test_the_site_never_shares_a_class_with_the_give_form(build, monkeypatch):
    """The give form the server puts in a give area brings its own styles, and
    some are unscoped (.gv-copy, .gv-ways ...). The concept used those names
    for its Give page, and the form's rules squeezed the headline to a
    sliver. The site keeps its own prefix (rg-) and styles only the paused
    note, inside its own .give-embed card."""
    import giving_router
    import giving_ways
    monkeypatch.setattr(giving_ways, "switched_on", lambda bid: True)  # the fullest form: other ways to give too
    biz = {**GIVING_ON, "settings": {"giving": {**GIVING_ON["settings"]["giving"], "ways": [
        {"app": "cashapp", "handle": "$ExampleChurch", "show": True}]}}}
    form = giving_router.render_give_embed(biz, build.SLUG, api_origin="")
    assert "Other ways to give" in form
    theirs = {c for grp in re.findall(r'class="([^"]+)"', form) for c in grp.split()}
    for css in re.findall(r"<style>(.*?)</style>", form, re.S):
        theirs |= set(re.findall(r"\.([A-Za-z][\w-]*)", re.sub(r"\{[^{}]*\}", "{}", css)))
    theirs -= {"on"}  # every site rule on .on is scoped to its own widget
    site_css = re.sub(r"/\*.*?\*/", "", _asset("app.css"), flags=re.S)
    ours = set(re.findall(r"\.([A-Za-z][\w-]*)", re.sub(r"\{[^{}]*\}", "{}", site_css)))
    assert ours & theirs == set()
    assert re.findall(r"[^{}]*\.gv-paused[^{}]*\{", site_css) and all(
        ".give-embed .gv-paused" in rule for rule in re.findall(r"[^{}]*\.gv-paused[^{}]*\{", site_css))


# Both ways a visitor reaches the church: its platform subdomain, and (once
# connected) its own domain through the Cloudflare worker.
CHURCH_HOSTS = {
    "subdomain": {"host": "rivers-muskegon.mysolutionist.app"},
    "custom-domain": {"host": "kmj-intake-server-production.up.railway.app", "x-original-host": "riversmuskegon.com"},
}


@pytest.fixture(scope="module")
def real_app():
    import kmj_intake_automation
    return kmj_intake_automation.app


def _stub_site(monkeypatch):
    from fastapi.responses import HTMLResponse
    import public_site

    async def site(name, path="/", **kwargs):
        return HTMLResponse(f"church-site {path}")
    monkeypatch.setattr(public_site, "_serve_site_by_slug", site)
    monkeypatch.setattr(public_site, "_serve_site_by_custom_domain", site)
    monkeypatch.setattr(public_site, "_check_rate", lambda *a, **k: True)


@pytest.mark.parametrize("hosts", CHURCH_HOSTS.values(), ids=CHURCH_HOSTS.keys())
def test_every_page_path_reaches_the_church_site_through_the_real_routers(build, real_app, hosts, monkeypatch):
    """No API route registered ahead of the public-site catch-all may answer
    one of the site's page paths (the trap /live set for Love City)."""
    from fastapi.testclient import TestClient
    _stub_site(monkeypatch)
    client = TestClient(real_app)
    for page in build.PAGES:
        path = "/" if page == "home" else f"/{page}"
        r = client.get(path, headers=hosts)
        assert (r.status_code, r.text) == (200, f"church-site {path}"), f"{path} on {hosts}: {r.status_code} {r.text[:120]}"


@pytest.mark.parametrize("hosts", CHURCH_HOSTS.values(), ids=CHURCH_HOSTS.keys())
def test_every_old_address_reaches_the_church_site(build, real_app, hosts, monkeypatch):
    from fastapi.testclient import TestClient
    _stub_site(monkeypatch)
    client = TestClient(real_app, follow_redirects=False)
    for old in build.REDIRECTS:
        r = client.get(old, headers=hosts)
        assert (r.status_code, r.text) == (200, f"church-site {old}"), f"{old} on {hosts}: {r.status_code} {r.text[:120]}"


def test_every_old_address_has_a_home_and_installs_cleanly(build, pages):
    from site_page_helpers import clean_redirects
    kept, skipped = clean_redirects(build.REDIRECTS, pages)
    assert skipped == [] and kept == build.REDIRECTS
    for old, new in build.REDIRECTS.items():
        page = new.split("#")[0].strip("/") or "home"
        assert page in pages, f"{old} -> {new}"
        if "#" in new:
            assert f'id="{new.split("#", 1)[1]}"' in pages[page], f"{old} -> {new}"


def _church_mod():
    return next(m for m in site_sync.discover() if m.SLUG == "rivers-muskegon")


def _fake_sites_table(monkeypatch, rows):
    """site_sync against an in-memory business_sites table; returns its writes."""
    import sb_clients
    monkeypatch.setenv("SITE_CHECK", "off")
    monkeypatch.setenv("SITE_ADOPT", "off")
    patches = []

    def patch(path, body):
        patches.append((path, body))
        for row in rows:
            row.update(body)

    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path: rows)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", patch)
    return patches


def test_the_site_belongs_to_the_churchs_own_business(build):
    assert (build.SLUG, build.BUSINESS_ID) == ("rivers-muskegon", CHURCH_BUSINESS_ID)
    assert _church_mod().BUSINESS_ID == CHURCH_BUSINESS_ID


def test_without_a_row_nothing_is_installed(monkeypatch):
    patches = _fake_sites_table(monkeypatch, [])
    assert site_sync.sync_site(_church_mod()) == "no-row"
    assert patches == []


def test_a_row_owned_by_another_business_is_never_touched(monkeypatch):
    patches = _fake_sites_table(monkeypatch, [
        {"id": "row-1", "business_id": "3f1c2b9e-0000-4000-8000-000000000001",
         "html_content": "<html>someone else's</html>", "site_config": {}}])
    assert site_sync.sync_site(_church_mod()) == "wrong-business"
    assert patches == []


def test_the_churchs_own_row_installs_once_then_stays_current(pages, monkeypatch):
    patches = _fake_sites_table(monkeypatch, [
        {"id": "row-1", "business_id": CHURCH_BUSINESS_ID, "html_content": None,
         "site_config": {"sections": {"contact": {"email": "office@example.org"}}}}])
    assert site_sync.sync_site(_church_mod()) == "installed"
    assert site_sync.sync_site(_church_mod()) == "current"
    assert len(patches) == 1
    path, body = patches[0]
    assert path == "/business_sites?id=eq.row-1"
    assert body["html_content"] == pages["home"]
    cfg = body["site_config"]
    assert cfg["html_source"] == "manual" and cfg["site_pages"][0] == "home"
    assert set(cfg["site_pages"]) == set(pages)
    assert cfg["manual_redirects"] == _church_mod().REDIRECTS
    # the form recipient set on the row survives the install
    assert cfg["sections"]["contact"]["email"] == "office@example.org"
