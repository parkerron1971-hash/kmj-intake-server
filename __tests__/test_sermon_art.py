"""Which picture a message shows: one rule for every screen (sermon_art.py,
mission M-13; Kevin 2026-11-30: "This mock is good. Let's build it.").

Pins:
  * the order: its own picture, its series' cover, the hand-built site's
    series file, a church photo named for the series, its video's picture,
    the church's own picture for messages, then nothing (the colour)
  * only an address in the church's own folder of our storage is drawn: any
    other address in a column is no picture, at every step
  * a series' tile shows the cover even when a message has its own picture;
    the square cut is used where asked, the wide one otherwise
  * switched off, or before the SQL file is applied, nothing is asked of
    the new columns: the member app's library is its two reads and two
    lists, the public pages' selects are today's, and every page is drawn
    as it was
  * switched on: the member app draws the placed picture (the name set on a
    plain photo, never on finished artwork); the public Sermons page leads
    with the latest message's picture, shelves the series with the current
    one first, gives every series a page, and hands a shared link the
    picture as a whole https address; a card with no picture is the
    church's colour with the title on it, never blank
  * everything typed is escaped on the pictured pages too
"""
from __future__ import annotations

import asyncio
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import member_portal_sermons as mps  # noqa: E402
import public_site  # noqa: E402
import sb_clients  # noqa: E402
import sermon_art as sa  # noqa: E402
import sermons_public as sp  # noqa: E402

BIZ_ID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
BASE = "https://proj.supabase.co"
FOLDER = f"{BASE}/storage/v1/object/public/business-assets/brand/{BIZ_ID}"
THEIRS = f"{BASE}/storage/v1/object/public/business-assets/brand/{OTHER}/x.jpg"
GRACE, ROAD, LIGHT = (f"aaaaaaaa-aaaa-4aaa-8aaa-00000000000{i}" for i in (1, 2, 3))
S1, S2, S3, S4, S5 = (f"cccccccc-cccc-4ccc-8ccc-00000000000{i}" for i in (1, 2, 3, 4, 5))
ORIGIN = "https://gracegrove.mysolutionist.app"


def biz(**settings):
    return {"id": BIZ_ID, "name": "Grace Grove Fellowship", "settings": settings}


def series(sid, title, **kw):
    return {"id": sid, "title": title, "description": kw.pop("description", ""), "cover_url": "", "cover_square_url": "",
            "cover_has_title": True, "is_current": False, **kw}


def sermon(sid, title, day, series_id=None, **kw):
    return {"id": sid, "series_id": series_id, "title": title, "preached_on": day, "speaker": "Pastor Dana Reyes",
            "scripture": "Romans 5:1–11", "summary": "", "questions": "", "video_url": "", "audio_url": "",
            "published": True, "picture_url": "", "picture_square_url": "", "picture_has_title": True, **kw}


from member_portal import palette_for  # noqa: E402

PAL = palette_for(biz(), None)


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setenv("SERMON_PICTURES", "on")
    monkeypatch.setattr(sa, "_READY", {"yes": True})
    monkeypatch.setattr(sb_clients, "sb_url", lambda: BASE)
    monkeypatch.setattr("member_yt_pictures.picture_url",
                        lambda url, wide=False: (f"/my/yt/abcdefghijk{'-w' if wide else ''}.jpg?k=sig"
                                                 if "youtu" in str(url or "") else ""))


# ─── the order ───────────────────────────────────────────────────────


def test_its_own_picture_then_its_series_cover():
    row = series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg", cover_square_url=f"{FOLDER}/grace-sq.webp")
    own = sermon(S1, "Peace With God", "2026-11-22", GRACE, picture_url=f"{FOLDER}/peace-wide.jpg", picture_has_title=False)
    got = sa.placed(own, row, BIZ_ID)
    assert got == sa.Art(f"{FOLDER}/peace-wide.jpg", "own", False)
    plain = sermon(S2, "Counted Righteous", "2026-11-15", GRACE)
    assert sa.placed(plain, row, BIZ_ID) == sa.Art(f"{FOLDER}/grace-wide.jpg", "series", True)
    assert sa.placed(plain, None, BIZ_ID) is None and sa.placed(plain, series(ROAD, "Songs"), BIZ_ID) is None


def test_a_series_tile_shows_the_cover_not_one_messages_picture():
    row = series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg")
    own = sermon(S1, "Peace With God", "2026-11-22", GRACE, picture_url=f"{FOLDER}/peace-wide.jpg")
    assert sa.placed(own, row, BIZ_ID, own=False).source == "series"
    assert sa.placed(own, series(GRACE, "No cover"), BIZ_ID, own=False) is None


def test_the_square_cut_where_asked_and_the_wide_one_when_there_is_no_square():
    row = series(GRACE, "Grace", cover_url=f"{FOLDER}/w.jpg", cover_square_url=f"{FOLDER}/s.webp")
    assert sa.cover(row, BIZ_ID, square=True).url == f"{FOLDER}/s.webp"
    assert sa.cover(row, BIZ_ID).url == f"{FOLDER}/w.jpg"
    assert sa.cover(series(GRACE, "Grace", cover_url=f"{FOLDER}/w.jpg"), BIZ_ID, square=True).url == f"{FOLDER}/w.jpg"


@pytest.mark.parametrize("bad", ["https://evil.example/pixel.png", THEIRS, "http://proj.supabase.co/x.jpg",
                                 f"{FOLDER}/../../../other/x.jpg", "/public/site-assets/x/y.webp", "javascript:alert(1)",
                                 f"{BASE}/storage/v1/object/public/business-assets/brand/{BIZ_ID}/a.jpg?x=1", "", None, 7])
def test_only_the_churchs_own_folder_is_ever_drawn(bad):
    assert sa.ours(bad, BIZ_ID) is False
    assert sa.placed(sermon(S1, "x", "2026-11-22", GRACE, picture_url=bad),
                     series(GRACE, "y", cover_url=bad, cover_square_url=bad), BIZ_ID, square=True) is None


def test_the_whole_order_for_a_page_that_needs_a_file(monkeypatch):
    church = biz(member_portal={"pictures": {"messages": {"url": f"{FOLDER}/default.webp", "look": "colour"}}})
    row = series(GRACE, "Grace Upon Grace")
    s = sermon(S1, "Peace With God", "2026-11-22", GRACE, video_url="https://youtu.be/abcdefghijk")
    monkeypatch.setattr("member_app_photos.series_art", lambda site, title: "")
    # nothing placed, no site file, no named photo: the video's own picture
    assert sa.for_message(church, None, s, row, []) == sa.Art("/my/yt/abcdefghijk-w.jpg?k=sig", "video", False)
    # a church photo named for the series comes before the video
    named = f"{FOLDER}/grace-upon-grace-night.webp"
    assert sa.for_message(church, None, s, row, [named]) == sa.Art(named, "named", False)
    # a hand-built site's own series file comes before that
    monkeypatch.setattr("member_app_photos.series_art", lambda site, title: "/public/site-assets/grace/series-grace.webp")
    assert sa.for_message(church, None, s, row, [named]).source == "site"
    # a placed cover comes before both, and the message's own before the cover
    row["cover_url"] = f"{FOLDER}/cover.jpg"
    assert sa.for_message(church, None, s, row, [named]).source == "series"
    s["picture_url"] = f"{FOLDER}/own.jpg"
    assert sa.for_message(church, None, s, row, [named]).source == "own"
    # no video, nothing placed: the church's own picture for messages, then nothing
    monkeypatch.setattr("member_app_photos.series_art", lambda site, title: "")
    bare = sermon(S2, "Vision Night", "2026-10-28")
    assert sa.for_message(church, None, bare, None, []) == sa.Art(f"{FOLDER}/default.webp", "church", False)
    assert sa.for_message(biz(), None, bare, None, []) is None


def test_the_current_series():
    assert sa.current_series([series(GRACE, "a"), series(ROAD, "b", is_current=True)]) == ROAD
    assert sa.current_series([series(GRACE, "a")]) == "" and sa.current_series(None) == ""


# ─── off is exactly today ────────────────────────────────────────────


def test_off_nothing_is_asked_of_the_new_columns(monkeypatch):
    monkeypatch.setenv("SERMON_PICTURES", "off")
    asked = []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: asked.append(p) or [])
    assert sa.series_cols(BIZ_ID) == "" and sa.sermon_cols(BIZ_ID) == ""
    assert sa.for_site(biz(), None, [], [], ORIGIN) is None
    lib = mps.load_library(BIZ_ID)
    assert lib == {"sermons": [], "series": []}, "the two lists, no more keys"
    assert len(asked) == 2 and not any("cover_url" in p or "picture_url" in p for p in asked)
    assert asked[1].endswith("select=id,title,description&limit=200")


def test_before_the_sql_file_is_applied_it_is_off(monkeypatch):
    monkeypatch.setattr(sa, "_READY", {})
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: None)
    assert sa.on(BIZ_ID) is False and sa.series_cols(BIZ_ID) == ""
    # and it isn't asked again on every page
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda p, **k: pytest.fail("asked again"))
    assert sa.on(BIZ_ID) is False


def test_owner_mode_is_the_platform_owners_own_churches(monkeypatch):
    monkeypatch.setenv("SERMON_PICTURES", "owner")
    monkeypatch.setattr("member_asks.platform_church", lambda b: str(b) == BIZ_ID)
    assert sa.on(BIZ_ID) is True and sa.on(OTHER) is False
    monkeypatch.delenv("SERMON_PICTURES")
    assert sa.mode() == "on"                 # every church since 2026-12-01
    monkeypatch.setenv("SERMON_PICTURES", "owner")
    monkeypatch.setattr("member_asks.platform_church", lambda b: 1 / 0)
    assert sa.on(BIZ_ID) is False, "a read that fails is a no"


def test_on_the_member_apps_library_carries_the_pictures(monkeypatch):
    asked = []

    def get(p, **k):
        asked.append(p)
        if p.startswith("/businesses"):
            return [{"picture": {"url": f"{FOLDER}/default.webp", "look": "colour"}}]
        return []
    monkeypatch.setattr(sb_clients, "sb_get_as_service", get)
    lib = mps.load_library(BIZ_ID)
    assert lib == {"sermons": [], "series": [], "business_id": BIZ_ID, "church_picture": f"{FOLDER}/default.webp"}
    assert f"select={mps.SELECT},{sa.SERMON_COLS}&" in asked[0]
    assert f"select=id,title,description,{sa.SERIES_COLS}&" in asked[1]
    assert len(asked) == 3


# ─── the member app draws it ─────────────────────────────────────────


def _lib(sermons, series_rows, **more):
    return {"sermons": sermons, "series": series_rows, "business_id": BIZ_ID, "church_picture": "", **more}


def test_the_member_app_draws_finished_artwork_as_it_is_and_sets_the_name_on_a_plain_photo():
    row = series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg")
    s = sermon(S1, "Counted Righteous", "2026-11-15", GRACE)
    art = mps._art(_lib([s], [row]), s, PAL)
    assert f'src="{FOLDER}/grace-wide.jpg"' in art and "mb-keep" in art and "<b>" not in art
    row["cover_has_title"] = False
    art = mps._art(_lib([s], [row]), s, PAL)
    assert "mb-ph mb-keep mb-titled" in art and "<b>Grace Upon Grace</b>" in art and "is-bw" not in art


def test_the_member_apps_series_tile_shows_the_cover_and_the_message_its_own():
    row = series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg")
    s = sermon(S1, "Peace With God", "2026-11-22", GRACE, picture_url=f"{FOLDER}/peace-wide.jpg")
    lib = _lib([s], [row])
    assert "peace-wide.jpg" in mps._art(lib, s, PAL)
    assert "grace-wide.jpg" in mps._art(lib, s, PAL, series_tile=True)
    assert mps._placed_square(lib, s) == f"{FOLDER}/peace-wide.jpg", "no square cut: the wide one"
    s["picture_square_url"] = f"{FOLDER}/peace-sq.webp"
    assert mps._placed_square(lib, s) == f"{FOLDER}/peace-sq.webp"


def test_the_churchs_own_picture_comes_before_the_colour_and_a_forged_address_is_the_colour():
    s = sermon(S2, "Vision Night", "2026-10-28", picture_url="https://evil.example/pixel.png")
    art = mps._art(_lib([s], []), s, PAL)
    assert "evil.example" not in art and "mb-art" in art, "the generated poster, as today"
    art = mps._art(_lib([s], [], church_picture=f"{FOLDER}/default.webp"), s, PAL)
    assert "default.webp" in art and "<b>Vision Night</b>" in art


def test_without_the_librarys_church_the_member_app_draws_what_it_drew():
    s = sermon(S1, "Peace With God", "2026-11-22", GRACE, picture_url=f"{FOLDER}/peace-wide.jpg")
    row = series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg")
    old = {"sermons": [s], "series": [row]}        # off: no business_id on the library
    art = mps._art(old, s, PAL)
    assert "peace-wide" not in art and "grace-wide" not in art and "mb-art" in art


# ─── the public Sermons page ─────────────────────────────────────────


def _site_art(sermons, series_rows, church=None):
    return sa.for_site(church or biz(), None, sermons, series_rows, ORIGIN)


def _library():
    rows = [series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg", description="Five weeks in Romans."),
            series(ROAD, "Songs for the Road", is_current=True, cover_url=f"{FOLDER}/road-wide.jpg", cover_has_title=False),
            series(LIGHT, "Light Has Come")]
    sermons = [
        sermon(S1, "Peace With God", "2026-11-22", GRACE, picture_url=f"{FOLDER}/peace-wide.jpg",
               video_url="https://youtu.be/abcdefghijk", audio_url="https://cdn.example/peace.mp3", summary="A standing you were given."),
        sermon(S2, "Counted Righteous", "2026-11-15", GRACE),
        sermon(S3, "Baptism Sunday", "2026-11-01", video_url="https://youtu.be/abcdefghijk"),
        sermon(S4, "Vision Night", "2026-10-28"),
        sermon(S5, "A Song of Ascents", "2026-09-06", ROAD)]
    return sermons, rows


def test_the_library_leads_with_the_latest_messages_picture_and_shares_it():
    sermons, rows = _library()
    html = sp.render_library(biz(), sermons, rows, f"{ORIGIN}/sermons", art=_site_art(sermons, rows))
    assert '<main class="sm-shell sm-wide">' in html and "sm-hero" in html
    assert f'<meta property="og:image" content="{FOLDER}/peace-wide.jpg">' in html
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    hero = html.split('class="sm-hero"')[1].split("</section>")[0]
    assert f'src="{FOLDER}/peace-wide.jpg"' in hero and 'fetchpriority="high"' in hero and "sm-play" in hero
    assert "Latest message · Grace Upon Grace, part 2" in hero, "part 1 is the oldest"
    assert ">Watch</a>" in hero and "sm-alt" in hero and ">Listen</a>" in hero
    assert "<iframe" not in html, "the player is on the message's own page"


def test_series_are_a_shelf_with_the_current_one_first_and_a_plain_photo_gets_its_name():
    sermons, rows = _library()
    html = sp.render_library(biz(), sermons, rows, f"{ORIGIN}/sermons", art=_site_art(sermons, rows))
    shelf = html.split('id="sm-series"')[1].split("</section>")[0]
    assert shelf.index("Songs for the Road") < shelf.index("Grace Upon Grace"), "the current series leads"
    assert '<span class="sm-now">Now</span> · 1 message' in shelf and "2 messages" in shelf
    assert f'href="/sermons/series/{ROAD}"' in shelf and f'href="/sermons/series/{GRACE}"' in shelf
    assert '<span class="sm-over">Songs for the Road</span>' in shelf, "the name is set on a plain photo"
    assert '<span class="sm-over">Grace Upon Grace</span>' not in shelf, "never on finished artwork"
    assert "Light Has Come" not in html, "a series with nothing published has no tile"


def test_a_card_with_no_picture_is_the_churchs_colour_with_the_title_never_blank():
    sermons, rows = _library()
    html = sp.render_library(biz(), sermons, rows, f"{ORIGIN}/sermons", art=_site_art(sermons, rows))
    recent = html.split('id="sm-recent"')[1].split("</section>")[0]
    assert '<span class="sm-pic sm-wash" aria-hidden="true"><b>Vision Night</b></span>' in recent
    assert 'src="/my/yt/abcdefghijk-w.jpg?k=sig"' in recent, "a message's own video picture"
    assert f'src="{FOLDER}/grace-wide.jpg"' in recent, "Counted Righteous wears its series cover"
    assert recent.count('class="sm-tile"') == 4 and "Pastor Dana Reyes · Nov 15" in recent


def test_every_message_stays_one_tap_away(monkeypatch):
    monkeypatch.setattr(sp, "RECENT_MAX", 2)
    sermons, rows = _library()
    html = sp.render_library(biz(), sermons, rows, f"{ORIGIN}/sermons", art=_site_art(sermons, rows))
    more = html.split('id="sm-more"')[1]
    assert "Vision Night" in more, "an older message outside any series is listed"
    assert "A Song of Ascents" not in more, "an older one in a series is on its series' page"


def test_a_series_has_its_own_page_part_one_first():
    sermons, rows = _library()
    art = _site_art(sermons, rows)
    html = sp.render_series(biz(), GRACE, sermons, rows, f"{ORIGIN}/sermons/series/{GRACE}", art=art)
    assert "<h1 class=\"sm-h1\">Grace Upon Grace</h1>" in html and "Five weeks in Romans." in html
    assert "Series · November 2026" in html and "2 messages" in html
    assert f'<meta property="og:image" content="{FOLDER}/grace-wide.jpg">' in html
    parts = html.split('class="sm-parts"')[1]
    assert parts.index("Counted Righteous") < parts.index("Peace With God")
    assert f'href="/sermons/{S2}">Start with part 1</a>' in html
    assert sp.series_span([sermon(S1, "a", "2026-10-25"), sermon(S2, "b", "2026-11-29")]) == "October to November 2026"
    assert sp.series_span([sermon(S1, "a", "2025-12-28"), sermon(S2, "b", "2026-01-04")]) == "December 2025 to January 2026"
    assert sp.series_is_public(GRACE, sermons, rows) and not sp.series_is_public(LIGHT, sermons, rows)
    assert not sp.series_is_public(GRACE, [dict(s, published=False) for s in sermons], rows)


def test_a_message_shares_its_picture_and_links_to_its_series():
    sermons, rows = _library()
    art = _site_art(sermons, rows)
    html = sp.render_sermon(biz(), sermons[0], sermons, rows, f"{ORIGIN}/sermons/{S1}", art=art)
    assert f'<meta property="og:image" content="{FOLDER}/peace-wide.jpg">' in html
    assert f'<a href="/sermons/series/{GRACE}">Grace Upon Grace</a> · part 2' in html
    assert 'class="sm-video"' in html and "More in Grace Upon Grace" in html and "Counted Righteous" in html
    # a message whose picture is its video's: the preview is a whole address on the church's own host
    html = sp.render_sermon(biz(), sermons[2], sermons, rows, f"{ORIGIN}/sermons/{S3}", art=art)
    assert f'<meta property="og:image" content="{ORIGIN}/my/yt/abcdefghijk-w.jpg?k=sig">' in html
    # no picture at all: the church's logo stays the preview, as before
    logo = dict(biz(), settings={"brand_kit": {"logo_url": "https://cdn.example/logo.png"}})
    html = sp.render_sermon(logo, sermons[3], sermons, rows, f"{ORIGIN}/sermons/{S4}", art=_site_art(sermons, rows, logo))
    assert "twitter:card" not in html


def test_words_only_or_audio_only_leads_with_its_picture():
    rows = [series(GRACE, "Grace Upon Grace", cover_url=f"{FOLDER}/grace-wide.jpg")]
    s = sermon(S1, "Counted Righteous", "2026-11-15", GRACE, audio_url="https://cdn.example/a.mp3")
    html = sp.render_sermon(biz(), s, [s], rows, f"{ORIGIN}/sermons/{S1}", art=_site_art([s], rows))
    body = html.split("<main")[1]
    assert body.index("grace-wide.jpg") < body.index("<audio")


def test_everything_typed_is_escaped_on_the_pictured_pages():
    x = '<script>alert(1)</script>"'
    rows = [series(GRACE, x, description=x)]
    sermons = [sermon(S1, x, "2026-11-22", GRACE, speaker=x, summary=x), sermon(S2, x, "2026-11-15", GRACE)]
    art = _site_art(sermons, rows)
    for html in (sp.render_library(biz(), sermons, rows, "https://x/sermons", art=art),
                 sp.render_series(biz(), GRACE, sermons, rows, "https://x/sermons/series/a", art=art),
                 sp.render_sermon(biz(), sermons[0], sermons, rows, "https://x/sermons/a", art=art)):
        assert "<script>alert(1)" not in html and "&lt;script&gt;" in html


# ─── the route ───────────────────────────────────────────────────────


def _serve(monkeypatch, path):
    sermons, rows = _library()
    asked = []

    async def fake(client, p):
        asked.append(p)
        if p.startswith("/businesses"):
            return [biz()]
        if p.startswith("/business_sites"):
            return []
        if p.startswith("/sermons"):
            return sermons
        if p.startswith("/sermon_series"):
            return rows
        return []
    monkeypatch.setattr(public_site, "_sb_service", fake)
    return asyncio.run(public_site._serve_sermons_page(None, BIZ_ID, "gracegrove", path)), asked


def test_the_route_serves_a_series_page_only_with_pictures_on(monkeypatch):
    got, asked = _serve(monkeypatch, f"/sermons/series/{GRACE}")
    assert got.status_code == 200 and b"Grace Upon Grace" in got.body
    assert any(f"description,{sa.SERIES_COLS}" in p for p in asked)
    assert _serve(monkeypatch, f"/sermons/series/{LIGHT}")[0].status_code == 404, "nothing published in it"
    assert _serve(monkeypatch, "/sermons/series/not-an-id")[0].status_code == 404
    assert b"sm-wide" in _serve(monkeypatch, "/sermons")[0].body
    monkeypatch.setenv("SERMON_PICTURES", "off")
    got, asked = _serve(monkeypatch, f"/sermons/series/{GRACE}")
    assert got.status_code == 404
    assert not any("cover_url" in p or "picture_url" in p for p in asked)
    got, _ = _serve(monkeypatch, "/sermons")
    assert got.status_code == 200 and b"sm-wide" not in got.body and b"sm-hero" not in got.body


def test_the_pictures_spot_for_messages_is_listed_only_with_pictures_on(monkeypatch):
    import member_app_pictures as mapic
    assert mapic.KEY_RE.fullmatch("messages")
    monkeypatch.setattr("member_lumen.page", lambda: False)
    keys = [s["key"] for s in mapic.spots(biz(), [], [], [])]
    assert "messages" in keys
    monkeypatch.setenv("SERMON_PICTURES", "off")
    assert "messages" not in [s["key"] for s in mapic.spots(biz(), [], [], [])]
