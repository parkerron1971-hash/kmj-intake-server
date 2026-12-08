"""The old straight-to-Facebook path is retired, and stays retired.

Until 2026-12-07 a business could connect a Facebook Page straight to us
(/connect/meta*, a Page token in social_accounts) and post to it through
POST /publish, Chief's publish_post or Image Studio's publish, around
every approval the marketing desk keeps. A church's approvals mean
nothing while a second door posts without asking them, so the door is
gone (M-18 step 3, the Reach redesign's first PR).

These hold it shut: every old address answers 410 in one plain sentence
and is served by nothing else; the handlers that used to post refuse
before they read or call anything; nothing outside the ads modules
talks to Facebook's API; and Chief is no longer taught the verb.
"""
from __future__ import annotations

import asyncio
import importlib.util
import pathlib
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.routing import Match

import meta_retired


# ─── The old addresses ───────────────────────────────────────────────

def _tombstone_app() -> FastAPI:
    app = FastAPI()
    app.include_router(meta_retired.router)
    return app


@pytest.mark.parametrize("method,path", meta_retired.RETIRED_PATHS)
def test_every_old_address_answers_gone_in_plain_words(method, path):
    r = TestClient(_tombstone_app()).request(
        method, path, params={"business_id": str(uuid.uuid4()), "page_id": "1", "ticket": "x"})
    assert r.status_code == 410
    assert r.json() == {"detail": meta_retired.RETIRED_WORDS, "retired": True}


def test_the_words_are_plain_and_name_no_vendor():
    w = meta_retired.RETIRED_WORDS
    assert "Social Media" in w
    for jargon in ("Meta", "OAuth", "token", "Post for Me", "API", "410"):
        assert jargon not in w, jargon


def _first_match(app, method, path):
    scope = {"type": "http", "method": method, "path": path, "root_path": "",
             "query_string": b"", "headers": []}
    for route in app.router.routes:
        match, _ = route.matches(scope)
        if match == Match.FULL:
            return route
    return None


@pytest.mark.parametrize("method,path", meta_retired.RETIRED_PATHS)
def test_the_live_app_routes_each_old_address_to_the_tombstone(method, path):
    """First full match, the way the app will really route it: a router
    mounted earlier with a {param} path would otherwise shadow it."""
    import kmj_intake_automation as kia
    route = _first_match(kia.app, method, path)
    assert route is not None, f"{method} {path} is not routed at all"
    assert route.endpoint.__module__ == "meta_retired", (
        f"{method} {path} is served by {route.endpoint.__module__}")


def test_the_old_module_is_gone():
    assert importlib.util.find_spec("meta_oauth") is None


# ─── The handlers that used to post ──────────────────────────────────

class _NoClient:
    def __getattr__(self, name):
        raise AssertionError(f"publish_post used the HTTP client ({name})")


@pytest.mark.parametrize("unattended", [False, True])
def test_publish_post_refuses_before_it_reads_anything(monkeypatch, unattended):
    import chief_of_staff as cos

    async def no_sb(*a, **k):
        raise AssertionError("publish_post read or wrote the database")
    monkeypatch.setattr(cos, "_sb", no_sb)

    action = {"type": "publish_post", "post_title": "Christmas Eve", "page_name": "Grace Grove",
              "to_instagram": True}
    if unattended:
        action["_unattended"] = True
    out = asyncio.run(cos.handle_publish_post(_NoClient(), {"id": str(uuid.uuid4())}, action))
    assert out["failed"] is True
    assert out["result"] == meta_retired.RETIRED_WORDS
    assert "facebook_url" not in out


def test_publish_post_stays_registered_and_class_c():
    """Refused by name, not by an unknown-verb branch: an old queued run
    or a hardcoded caller gets the plain sentence, and the policy engine
    still treats it as irreversible."""
    import action_registry
    import chief_of_staff as cos
    assert action_registry.classification("publish_post")["reversibility"] == "C"
    assert cos.handle_publish_post.__module__ == "chief_grow_actions"


@pytest.mark.parametrize("destination", ["facebook", "instagram"])
@pytest.mark.parametrize("publish", [True, False])
def test_image_studio_refuses_a_page_before_it_claims_or_copies(monkeypatch, destination, publish):
    import image_studio

    async def untouched(*a, **k):
        raise AssertionError("image publish reached the database or storage")
    for name in ("db", "business", "artwork", "delivery_jpeg", "store"):
        monkeypatch.setattr(image_studio, name, untouched)

    req = image_studio.PublishImage(business_id=uuid.uuid4(), request_id=uuid.uuid4(),
                                    destination=destination, title="Advent", caption="Join us",
                                    page_name="Grace Grove", publish=publish)
    with pytest.raises(HTTPException) as e:
        asyncio.run(image_studio.publish(uuid.uuid4(), req, session=None))
    assert e.value.status_code == 410
    assert e.value.detail == meta_retired.RETIRED_WORDS


def test_image_studio_still_publishes_to_the_website_through_the_site_verb():
    import inspect
    import image_studio
    src = inspect.getsource(image_studio.publish)
    assert "handle_publish_to_site" in src
    assert "handle_publish_post" not in src


def test_content_approval_keeps_only_the_website_dial():
    import content_approval
    paths = {(sorted(r.methods)[0], r.path) for r in content_approval.router.routes}
    assert paths == {("GET", "/content/{business_id}/autonomy"),
                     ("POST", "/content/{business_id}/autonomy")}


# ─── Nothing else reads the old Pages or talks to Facebook ───────────

def test_getting_started_no_longer_counts_an_old_page(monkeypatch):
    import business_track_router as btr
    seen = []
    monkeypatch.setattr(btr, "_exists", lambda path: seen.append(path) or False)
    assert btr._done_meta({"id": str(uuid.uuid4())}) is False
    assert seen and not any("social_accounts" in p for p in seen)


# The two modules that may still call Facebook's API: the platform's own
# ad measurement (pixel + conversions) and ad campaigns. Neither posts to
# a business's Page, and neither reads social_accounts.
_ADS_ONLY = {"meta_ads.py", "meta_capi.py"}


def _production_sources():
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(("__tests__/", "scripts/", ".venv/", "venv/", "node_modules/")) or "/site-packages/" in rel:
            continue
        yield rel, path.read_text(encoding="utf-8", errors="ignore")


def test_no_production_module_posts_to_a_page():
    hits = []
    for rel, src in _production_sources():
        for needle in ("media_publish", "pages_manage_posts", "page_token", "from meta_oauth", "import meta_oauth"):
            if needle in src:
                hits.append(f"{rel}: {needle}")
        if "graph.facebook.com" in src and pathlib.PurePosixPath(rel).name not in _ADS_ONLY:
            hits.append(f"{rel}: graph.facebook.com")
    assert not hits, hits


def test_nothing_reads_the_old_page_rows():
    """social_accounts stays only in the lists that delete or export a
    business's rows (account_lifecycle, platform_console)."""
    readers = sorted(rel for rel, src in _production_sources()
                     if "/social_accounts" in src)
    assert readers == [], readers


# ─── Chief is no longer taught it ────────────────────────────────────

def test_chief_is_not_taught_to_emit_it():
    src = (ROOT / "chief_prompt.py").read_text(encoding="utf-8")
    assert '"type":"publish_post"' not in src
    assert "→ use publish_post" not in src
    assert "→   publish_post" not in src
    for line in src.splitlines():
        if "publish_post" in line:
            assert "retired" in line, line


def test_the_church_reach_guide_no_longer_lists_it():
    reach = (ROOT / "guidebook" / "church" / "reach.md").read_text(encoding="utf-8")
    assert "publish_post" not in reach
