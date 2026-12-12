"""The website's class list and class pages (step 4 of the Class Schedule).

People see when a class meets, how its lessons open and what each week
holds before they join; a program leads the list as one journey.
"""
import asyncio
import os
from datetime import datetime, timezone

import academy_join as aj
import academy_site as site
import public_site as ps

BIZ = "009e9a2c-3e81-4bfc-a92a-205a8806aa99"
FOUNDATION = "c480f7f0-740d-4c78-9578-12f7e0150102"
FORMATION = "65276e60-f8a4-48fe-b22b-a86a6cf78635"
NEW_MEMBERS = "11111111-2222-4333-8444-555555555555"
NOW = datetime(2026, 10, 18, 12, tzinfo=timezone.utc)

FOUNDATION_ROW = {"id": FOUNDATION, "title": "The Making: Foundation", "description": "The ground everything else stands on.",
                  "status": "published", "drip_mode": "weekly", "opens_from": "2030-10-24T23:00:00+00:00", "opens_tz": "America/Chicago",
                  "product_id": None, "self_join": True}
LESSONS = [{"id": f"l{i}", "title": t, "duration_minutes": 45, "lesson_type": "text", "drip_offset_days": 0}
           for i, t in enumerate(["New Life & Identity", "The Word", "The Holy Spirit", "The Church"])]
ITEMS = [
    {"id": "h1", "kind": "homework", "title": "Write your story in three sentences", "lesson_id": "l0", "project_id": None, "position": 0},
    {"id": "d1", "kind": "discussion", "title": "What changed?", "lesson_id": "l0", "project_id": None, "position": 1},
    {"id": "g1", "kind": "gathering", "title": "Serve day", "lesson_id": "l1", "project_id": None, "position": 2, "starts_at": "2030-11-02T14:00:00+00:00"},
    {"id": "p1", "kind": "project", "title": "My story", "lesson_id": None, "project_id": None, "position": 3},
    {"id": "s1", "kind": "homework", "title": "Pick it", "lesson_id": "l1", "project_id": "p1", "position": 4},
    {"id": "s2", "kind": "homework", "title": "Draft it", "lesson_id": "l2", "project_id": "p1", "position": 5},
    {"id": "h2", "kind": "homework", "title": "Read John 1-7", "lesson_id": "l1", "project_id": None, "position": 6},
    {"id": "h3", "kind": "homework", "title": "Pray with someone", "lesson_id": "l2", "project_id": None, "position": 7},
]
# Thursdays 6 PM in Chicago: 23:00 UTC until daylight saving ends on Nov 3, 2030, then midnight.
SESSIONS = [{"lesson_id": f"l{i}", "starts_at": at, "status": "scheduled"} for i, at in enumerate(
    ["2030-10-24T23:00:00+00:00", "2030-10-31T23:00:00+00:00", "2030-11-08T00:00:00+00:00", "2030-11-15T00:00:00+00:00"])]


def test_when_a_together_class_meets_is_said_on_its_own_clock():
    assert site.when_line(FOUNDATION_ROW, "UTC", NOW) == "Thursdays 6 PM, from Oct 24"
    assert site.when_line({**FOUNDATION_ROW, "opens_from": "2020-10-22T23:00:00+00:00"}, "UTC", NOW) == "Thursdays 6 PM, since Oct 22"
    assert site.when_line({"drip_mode": "weekly"}, "UTC", NOW) == "One lesson a week, start any time"
    assert site.when_line({"drip_mode": "none"}, "UTC", NOW) == "Start any time"


def test_the_pace_and_what_it_asks_read_plainly():
    assert site.pace_line(FOUNDATION_ROW, 4) == "One lesson a week, together · 4 weeks"
    assert site.pace_line({"drip_mode": "none"}, 7) == "All 7 lessons open when you join"
    assert site.pace_line({"drip_mode": "weekly"}, 4) == "One lesson a week from the day you join · 4 weeks"
    assert site.involves_line(ITEMS, 4) == "Weekly homework, 1 discussion, one project and one gathering"
    assert site.involves_line([], 4) == ""


def test_each_week_carries_its_class_night_and_what_else_happens():
    rows = site.week_rows(FOUNDATION_ROW, LESSONS, ITEMS, SESSIONS, "UTC")
    assert [r["date"] for r in rows] == ["Thu Oct 24", "Thu Oct 31", "Thu Nov 7", "Thu Nov 14"]
    assert rows[0]["tags"] == [("live", "Class Thu 6 PM"), ("homework", "Write your story in three sentences"), ("discussion", "Discussion")]
    assert ("project", "My story, step 1") in rows[1]["tags"] and ("gathering", "Serve day Sat 9 AM") in rows[1]["tags"]
    assert ("project", "My story, step 2") in rows[2]["tags"]
    assert not any(t for r in rows for t in r["tags"] if t[1] == "My story"), "the project row itself is never a week's tag"


def test_a_class_counted_from_joining_has_no_dates():
    rows = site.week_rows({"drip_mode": "weekly"}, LESSONS, [], [], "UTC")
    assert all(r["date"] == "" for r in rows)


def test_a_tracks_name_drops_its_programs():
    assert site.track_name("The Making: Foundation", "The Making") == "Foundation"
    assert site.track_name("New Members Orientation", "The Making") == "New Members Orientation"


def _fake(monkeypatch, store):
    async def fake_sb(client, path):
        for key, rows in store.items():
            if path.startswith(key):
                return rows(path) if callable(rows) else rows
        return []

    async def fake_brand(client, biz):
        return "Love City Church", "#C2125F", {}, {}

    monkeypatch.setattr(ps, "_sb_service", fake_sb)
    monkeypatch.setattr(ps, "_academy_brand", fake_brand)
    monkeypatch.setattr(ps, "_academy_skin", lambda *a: ("#C2125F", ""))
    monkeypatch.setattr(ps, "_inject_brand_meta", lambda html, biz: html)
    monkeypatch.setattr(ps, "_academy_zone", lambda biz: "America/Chicago")
    monkeypatch.setattr(aj, "next_class_line", lambda biz, cid: "Thursday, October 24 at 6 PM")


def test_the_class_page_shows_week_by_week_before_anyone_joins(monkeypatch):
    seen = []

    def items(path):
        seen.append(path)
        return ITEMS

    _fake(monkeypatch, {
        "/academy_courses": [FOUNDATION_ROW], "/academy_lessons": LESSONS, "/academy_schedule_items": items,
        "/academy_live_sessions": SESSIONS,
        "/academy_program_courses": [{"position": 0, "teacher_name": "Pastor Kevin",
                                      "academy_programs": {"title": "The Making", "academy_program_courses": [{}, {}, {}, {}]}}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert "status=eq.published" in seen[0], "drafts never reach the website"
    assert "The Making &middot; track 1 of 4" in page and "<h1>Foundation</h1>" in page
    assert "Week by week" in page and "Thu Oct 24" in page and "Class Thu 6 PM" in page and "My story, step 1" in page
    assert page.count("Class Thu 6 PM") == 4, "6 PM on the class's clock every week, across daylight saving"
    assert "Thursdays 6 PM, from Oct 24" in page and "<b>Pastor Kevin</b>" in page and "Taught by" in page
    assert 'action="/academy/' in page, "the sign-up form is still there"
    _save("class-page.html", page)


def test_the_class_list_leads_with_the_program_and_says_when_each_meets(monkeypatch):
    formation = {**FOUNDATION_ROW, "id": FORMATION, "title": "The Making: Formation", "description": "Habits that hold.",
                 "opens_from": "2030-11-22T00:00:00+00:00"}
    members = {"id": NEW_MEMBERS, "title": "New Members Orientation", "description": "Welcome home.", "status": "published",
               "drip_mode": "none", "opens_from": None, "opens_tz": None, "product_id": None, "self_join": True}
    _fake(monkeypatch, {
        "/academy_courses": [FOUNDATION_ROW, formation, members],
        "/academy_lessons": [{"course_id": FOUNDATION, "duration_minutes": 45}] * 4 + [{"course_id": NEW_MEMBERS, "duration_minutes": 20}] * 7
                            + [{"course_id": FORMATION, "duration_minutes": 45}] * 4,
        "/academy_schedule_items": [{**i, "course_id": FOUNDATION} for i in ITEMS],
        "/academy_live_sessions": [{"course_id": FOUNDATION, "starts_at": s["starts_at"]} for s in SESSIONS],
        "/academy_programs": [{"id": "pg", "title": "The Making", "finish_title": "Graduation", "finish_at": "2031-03-05T00:00:00+00:00",
                               "academy_program_courses": [{"course_id": FOUNDATION, "position": 0}, {"course_id": FORMATION, "position": 1}]}],
        "/businesses": [{"type": "ministry"}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert "<h1>Classes</h1>" in page and "Each one says when it meets" in page
    assert "A program · 2 tracks" in page and "Start with Foundation" in page and "Oct 24 – Nov 14" in page
    assert "Thursdays 6 PM, from Nov 21" in page
    assert "Thursdays 6 PM, from Oct 24" in page and "One lesson a week, together · 4 weeks" in page
    assert "All 7 lessons open when you join" in page and "Weekly homework" in page
    assert "learn at your own pace" not in page
    _save("class-list.html", page)



def test_a_church_with_nothing_published_yet_says_classes(monkeypatch):
    _fake(monkeypatch, {"/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert "New classes are on the way" in page and "New courses" not in page
    _fake(monkeypatch, {"/businesses": [{"type": "coaching"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert "New courses are on the way" in page


def _save(name, html):
    out = os.environ.get("ACADEMY_SITE_OUT")
    if out:
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, name), "w", encoding="utf-8").write(html)


# ─── A hand-built site holds its class pages in its own page (academy_frame) ──
# Kevin 2026-12-11, on lovecityc.com/academy: "this is bad". The page drew a
# stale palette (a dark card under dark text) with no header or menu.

import academy_frame as af  # noqa: E402

SITE_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Love City Church | Grand Rapids</title>
<meta name="description" content="A church in the city.">
<meta property="og:title" content="Love City Church">
<style>
.btn { border-radius: 0; }
</style>
</head>
<body>
<header class="masthead"><nav><a href="/" aria-current="page">Home</a> <a href="/events">Events</a>
<button><svg><title>Open the menu</title></svg></button></nav></header>
<main id="main">
<section class="hero"><h1>Spread love.</h1></section>
</main>
<footer class="footer">Love City Church, 123 Main St</footer>
<script>/* site.js */</script>
</body>
</html>
"""


def _framed(monkeypatch, store, page=SITE_PAGE):
    _fake(monkeypatch, {**store, "/business_sites": [{"slug": "love-city-church", "html_content": page,
                                                      "custom_domain": "lovecityc.com"}]})
    finished = []

    async def augment(client, biz, slug, html, custom_domain=None, page_path="", manual=False):
        finished.append({"slug": slug, "custom_domain": custom_domain, "page_path": page_path, "manual": manual})
        return html.replace("</head>", '<link rel="canonical" href="https://lovecityc.com' + page_path + '">\n</head>', 1)

    async def brand(client, biz):
        return "Love City Church", "#D2AD3D", {}, {"html_source": "manual"}

    def no_skin(*a):
        raise AssertionError("a hand-built site has no design record to read")
    monkeypatch.setattr(ps, "_augment_html", augment)
    monkeypatch.setattr(ps, "_academy_brand", brand)
    monkeypatch.setattr(ps, "_academy_skin", no_skin)
    return finished


def test_a_hand_built_sites_classes_sit_inside_its_own_page(monkeypatch):
    finished = _framed(monkeypatch, {
        "/academy_courses": [FOUNDATION_ROW],
        "/academy_lessons": [{"course_id": FOUNDATION, "duration_minutes": 45}] * 4,
        "/businesses": [{"type": "ministry"}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert '<header class="masthead">' in page and "Love City Church, 123 Main St" in page and "site.js" in page
    assert "Spread love." not in page, "the home page's own content is gone from <main>"
    assert page.index('<main id="main">') < page.index('class="sol-ac"') < page.index("</main>")
    assert "<h1>Classes</h1>" in page and "<h2>The Making: Foundation</h2>" in page
    assert "<title>Classes — Love City Church</title>" in page and page.count("<title>") == 1 + page.count("<svg><title>")
    assert "<svg><title>Open the menu</title></svg>" in page, "an icon's name is not the page's title"
    assert 'aria-current="page"' not in page, "the menu no longer says Home is this page"
    assert 'content="A church in the city."' not in page and 'og:title" content="Love City Church"' not in page
    assert page.index('<meta charset="utf-8">') < page.index("<title>"), "the charset stays first"
    assert page.index(":where(.sol-ac)") < page.index(".btn { border-radius: 0; }"), "the site's own rules come after"
    assert "var(--ac-accent)" in page and "--ac-accent:#d2ad3d" in page.lower()
    assert 'style="color:#D2AD3D"' not in page and "#D2AD3D1a" not in page
    assert "prefers-color-scheme" not in page, "inside a site the page decides light or dark"
    assert "Powered by The Solutionist System" not in page and "&larr; Love City Church" not in page
    assert finished == [{"slug": "love-city-church", "custom_domain": "lovecityc.com", "page_path": "/academy",
                         "manual": True}]
    assert 'href="https://lovecityc.com/academy"' in page
    _save("class-list-framed.html", page)


def test_a_class_page_on_a_hand_built_site_keeps_its_week_by_week_and_join_form(monkeypatch):
    finished = _framed(monkeypatch, {
        "/academy_courses": [FOUNDATION_ROW], "/academy_lessons": LESSONS, "/academy_schedule_items": ITEMS,
        "/academy_live_sessions": SESSIONS, "/businesses": [{"type": "ministry"}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}/", standalone=False)).body.decode()
    assert '<header class="masthead">' in page and "<h1>The Making: Foundation</h1>" in page
    assert "Week by week" in page and f'action="/academy/{FOUNDATION}/join"' in page and "Join the class" in page
    assert "&larr; All classes" in page and "Love City Church &middot; Classes" in page
    assert "<title>The Making: Foundation — Love City Church</title>" in page
    assert 'style="background:var(--ac-accent)"' in page
    assert finished[0]["page_path"] == f"/academy/{FOUNDATION}"
    _save("class-page-framed.html", page)


def test_a_private_class_is_a_not_found_page_inside_the_site(monkeypatch):
    seen = []

    def courses(path):
        seen.append(path)
        return []
    _framed(monkeypatch, {"/academy_courses": courses, "/businesses": [{"type": "ministry"}]})
    r = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{NEW_MEMBERS}", standalone=False))
    page = r.body.decode()
    assert r.status_code == 404 and "private=is.false" in seen[0]
    assert '<header class="masthead">' in page and "That page isn't here" in page and "See all classes" in page
    assert '<meta name="robots" content="noindex">' in page and "New Members" not in page


def test_a_hand_built_page_without_a_main_draws_the_classes_on_their_own(monkeypatch):
    _framed(monkeypatch, {"/businesses": [{"type": "ministry"}]},
            page="<!DOCTYPE html><html><head><title>Home</title></head><body><div>no main</div></body></html>")
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert "<h1>Classes</h1>" in page and "no main" not in page and "Powered by The Solutionist System" in page
    assert "sol-ac" not in page and 'style="color:#D2AD3D"' in page


def test_the_standalone_academy_address_is_never_framed(monkeypatch):
    finished = _framed(monkeypatch, {"/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, "/", standalone=True)).body.decode()
    assert "sol-ac" not in page and finished == []


def test_the_join_answer_sits_in_the_site_too(monkeypatch):
    shell = af.shell(SITE_PAGE, accent="#c2125f", on_accent="#ffffff")
    look = ("Love City Church", af.ACCENT, "", shell)
    r = aj._sent(look, {"title": "The Making: Foundation"}, "dana@example.com", f"/academy/{FOUNDATION}")
    page = r.body.decode()
    assert '<header class="masthead">' in page and "Check your email" in page and "dana@example.com" in page
    assert '<meta name="robots" content="noindex">' in page and "<title>Check your email — Love City Church</title>" in page
    assert 'style="color:var(--ac-accent)"' in page


# ─── academy_frame on its own ─────────────────────────────────────────

def test_the_frame_says_no_without_a_head_or_a_main():
    assert af.shell("", accent="#000000", on_accent="#ffffff") is None
    assert af.shell("<html><body><main>x</main></body></html>", accent="#000000", on_accent="#ffffff") is None
    assert af.shell("<html><head></head><body>x</body></html>", accent="#000000", on_accent="#ffffff") is None
    out = af.shell("<html><head></head><body><main>x</main><p>tail</p></body></html>", accent="#000000",
                   on_accent="#ffffff")
    assert out.count("<title>") == 1 and af.INNER in out and "<p>tail</p>" in out and ">x<" not in out


def test_fill_escapes_the_words_and_places_the_class_once():
    out = af.fill(af.shell(SITE_PAGE, accent="#c2125f", on_accent="#ffffff"),
                  title='Men & "Women" <Class>', description='Say "yes" & <come>', inner="<p>One</p>")
    assert "<title>Men &amp; \"Women\" &lt;Class&gt;</title>" in out
    assert 'content="Say &quot;yes&quot; &amp; &lt;come&gt;"' in out
    assert out.count("<p>One</p>") == 1 and af.TITLE not in out and af.DESCRIPTION not in out and af.INNER not in out
    assert "noindex" not in out


def test_no_dark_drops_only_the_dark_blocks():
    css = (".a{color:red}\n@media (prefers-color-scheme: dark) {\n .a { color: #fff !important; }\n .b{x:y}\n}\n"
           "@media (max-width: 560px) { .c{d:e} }")
    out = af.no_dark(css)
    assert ".a{color:red}" in out and "@media (max-width: 560px) { .c{d:e} }" in out and "#fff" not in out
    import academy_join
    import academy_site
    assert "prefers-color-scheme" not in af.no_dark(academy_join.JOIN_CSS + academy_site.SITE_CSS)


def test_a_skin_whose_card_and_text_dont_pair_gets_readable_text(monkeypatch):
    """The bug Kevin saw: a dark surface under the palette's dark text."""
    import smart_sites
    ds = {"palette_bg": "#fafaf6", "palette_text": "#1e1818", "palette_surface": "#2b1330", "palette_muted": "#6d6a60",
          "palette_accent": "#d2ad3d", "font_body": "Source Sans 3", "font_display": "Fraunces"}
    monkeypatch.setattr(smart_sites, "resolve_layout_and_vocabulary", lambda *a: (None, None, None, ds, None, None, None))
    accent, head = ps._academy_skin(BIZ, {}, {}, "#C2125F")
    assert ".card, .lesson, .price-box, .hw { background: #2b1330 !important; color: #ffffff !important;" in head
    ds["palette_surface"] = "#ffffff"
    accent, head = ps._academy_skin(BIZ, {}, {}, "#C2125F")
    assert "background: #ffffff !important; color: #1e1818 !important;" in head


# ─── What kind of class this is (Kevin, 2026-12-12) ──────────────────

PICKED = {"type": "Discipleship", "meets": "in_person", "where": "Fellowship Hall", "for": "New believers"}


def test_a_class_page_says_what_kind_of_class_it_is(monkeypatch):
    _fake(monkeypatch, {
        "/academy_courses": [{**FOUNDATION_ROW, "about": PICKED}], "/academy_lessons": LESSONS,
        "/academy_schedule_items": ITEMS, "/academy_live_sessions": SESSIONS,
        "/academy_program_courses": [{"position": 0, "teacher_name": "Pastor Kevin",
                                      "academy_programs": {"title": "The Making", "academy_program_courses": [{}, {}, {}, {}]}}],
        "/businesses": [{"type": "ministry"}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    tags = page[page.index('<div class="ac-tags-top">'):]
    tags = tags[:tags.index("</div>")]
    assert '<span class="ac-chip ac-chip-type" style="background:#C2125F;color:#fff">Discipleship class</span>' in tags
    assert ">In person<" in tags and ">4 lessons · 3 hr<" in tags and ">Free<" in tags
    about = page[page.index('aria-label="About this class"'):page.index("</section>", page.index('aria-label="About this class"'))]
    for words in ("Type of class", "<b>Discipleship</b>", "Part of The Making, track 1 of 4",
                  "How it meets", "<b>In person</b>", "Fellowship Hall", "Who it’s for", "<b>New believers</b>",
                  "Taught by", "<b>Pastor Kevin</b>", "When", "Thursdays 6 PM, from Oct 24",
                  "Length", "One a week, together", "Each lesson", "<b>A reading</b>",
                  "To finish", "<b>Complete all 4 lessons</b>", "Mark each one done as you go",
                  "Along the way", "Joining", "<b>Free, open to all</b>"):
        assert words in about, words
    assert about.index("Type of class") < about.index("How it meets") < about.index("Who it’s for") < about.index("Joining")
    assert 'class="ac-facts"' not in page, "the old facts strip is folded into About this class"
    assert '<meta property="og:title" content="The Making: Foundation — Discipleship class at Love City Church">' in page
    assert '<meta property="og:description" content="In person · 4 lessons · 3 hr · Free. The ground everything else stands on.">' in page
    assert '<meta name="twitter:card" content="summary">' in page and 'og:site_name" content="Love City Church"' in page
    assert "Reading · 45 min" in page
    _save("class-page-about.html", page)


def test_with_nothing_picked_a_class_still_says_how_it_runs(monkeypatch):
    quiet = {**FOUNDATION_ROW, "drip_mode": "none", "opens_from": None}
    _fake(monkeypatch, {"/academy_courses": [quiet], "/academy_lessons": LESSONS, "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert "Type of class" not in page and "Who it’s for" not in page and 'class="ac-chip ac-chip-type"' not in page
    assert "<b>Online, at your own pace</b>" in page and "On any phone or computer" in page
    assert "All open the day you join" in page and '<meta property="og:title" content="The Making: Foundation — Love City Church">' in page
    _fake(monkeypatch, {"/academy_courses": [quiet], "/academy_lessons": LESSONS, "/academy_live_sessions": SESSIONS,
                        "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert "<b>Live online</b>" in page and "Class nights in the live room" in page
    _fake(monkeypatch, {"/academy_courses": [quiet], "/academy_lessons": LESSONS, "/academy_schedule_items": ITEMS,
                        "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert "How it meets" not in page, "a class with gatherings isn't guessed: it waits for the church's pick"


def test_a_class_page_still_opens_before_the_column_exists(monkeypatch):
    def courses(path):
        return None if "about" in path else [FOUNDATION_ROW]
    _fake(monkeypatch, {"/academy_courses": courses, "/academy_lessons": LESSONS, "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False))
    assert page.status_code == 200 and "About this class" in page.body.decode()
    _fake(monkeypatch, {"/academy_courses": courses, "/academy_lessons": [{"course_id": FOUNDATION, "duration_minutes": 45}],
                        "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    assert "The Making: Foundation" in page


def test_the_class_list_cards_lead_with_the_type_and_how_it_meets(monkeypatch):
    members = {"id": NEW_MEMBERS, "title": "Membership Class", "description": "Welcome home.", "status": "published",
               "drip_mode": "none", "opens_from": None, "opens_tz": None, "product_id": None, "self_join": True,
               "about": {"type": "Membership"}}
    _fake(monkeypatch, {"/academy_courses": [members], "/academy_lessons": [{"course_id": NEW_MEMBERS, "duration_minutes": 20}] * 7,
                        "/businesses": [{"type": "ministry"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, "/academy", standalone=False)).body.decode()
    card = page[page.index('<a class="card"'):]
    assert card.index("Membership class") < card.index("Online, at your own pace") < card.index("<h2>Membership Class</h2>")
    assert '<meta property="og:title" content="Classes — Love City Church">' in page


def test_a_course_elsewhere_says_course_and_keeps_its_own_words(monkeypatch):
    row = {**FOUNDATION_ROW, "title": "Pricing Bootcamp", "about": {"type": "Workshop", "meets": "online_live"}}
    _fake(monkeypatch, {"/academy_courses": [row], "/academy_lessons": LESSONS, "/businesses": [{"type": "coaching"}]})
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert "About this course" in page and ">Workshop<" in page and "Workshop class" not in page
    assert "Type of class" not in page and "<b>Live online</b>" in page


def test_inside_a_hand_built_site_the_shared_link_carries_the_class_not_the_home_page(monkeypatch):
    _framed(monkeypatch, {
        "/academy_courses": [{**FOUNDATION_ROW, "about": PICKED}], "/academy_lessons": LESSONS,
        "/businesses": [{"type": "ministry"}],
    })
    page = asyncio.run(ps._serve_academy(None, BIZ, f"/academy/{FOUNDATION}", standalone=False)).body.decode()
    assert page.count('property="og:title"') == 1 and "Discipleship class at Love City Church" in page
    assert 'class="ac-chip ac-chip-type" style="background:var(--ac-accent);color:var(--ac-on-accent, #fff)"' in page
    assert ".ac-about-grid" in page and "About this class" in page


def test_social_swaps_any_share_words_for_the_class_and_keeps_the_rest():
    import academy_frame
    page = ('<html><head><meta charset="utf-8"><title>T</title><meta property="og:title" content="Church">'
            '<meta name="twitter:card" content="summary_large_image"><meta property="og:image" content="https://x/i.png">'
            '</head><body><svg><title>icon</title></svg></body></html>')
    out = academy_frame.social(page, title='Foundation — "A" class', description="Online · 4 lessons", site_name="Love City")
    assert 'content="Church"' not in out and out.count('property="og:title"') == 1
    assert 'og:title" content="Foundation — &quot;A&quot; class"' in out and "og:image" in out
    assert out.count("twitter:card") == 1 and "summary_large_image" in out
    assert "<svg><title>icon</title></svg>" in out
    assert academy_frame.social("<p>no head</p>", title="x", description="y") == "<p>no head</p>"


def test_the_words_for_each_part_of_a_class():
    lessons = [
        {"id": "a", "lesson_type": "lesson", "duration_minutes": 20,
         "learning_design": {"objective": "explain who the church is", "workbook": {"prompts": ["p"]}, "questions": [{"id": "q"}]}},
        {"id": "b", "lesson_type": "lesson", "duration_minutes": 115, "learning_design": {"workbook": {"prompts": ["p"]}}},
    ]
    course = {"drip_mode": "none", "about": {"type": "Membership", "meets": "online_self"}}
    assert site.each_lesson_words(lessons) == ("A reading and a workbook page", "A short check in 1 of the 2 lessons")
    assert site.length_words(course, lessons) == ("2 lessons · 2 hr 15 min", "All open the day you join")
    assert site.learns(lessons[0]) == "You’ll be able to explain who the church is"
    assert site.learns({"learning_design": {"objective": "Students pray daily"}}) == "Students pray daily"
    assert site.email_line(course, lessons, "online_self", True) == \
        "A Membership class · online, at your own pace · 2 lessons, about 2 hr 15 min"
    assert site.email_line({"about": {"type": "Outreach school"}}, [], None, True) == "An Outreach school"
    assert site.each_lesson_words([{"lesson_type": "video"}, {"lesson_type": "reading"}])[0] == "Readings and videos"
    assert site.finish_words({"grading_mode": "percentage", "passing_grade": 80}, lessons) == \
        ("Complete all 2 lessons", "Graded: 80% or better passes")
    assert site.type_tag({"about": {"type": "Bible study"}}, True) == "Bible study"
    assert site.type_tag({"about": {"type": "Leadership & ministry"}}, True) == "Leadership & ministry training"
    assert site.type_tag({"about": {"type": "Leadership & ministry"}}, False) == "Leadership & ministry"
    assert site.about_of({"about": {"type": 5, "meets": "zoom", "for": "  New   believers ", "x": 1}}) == \
        {"for": "New believers"}
    assert site.about_of({"about": "Discipleship"}) == {}
    assert site.meets_words({"about": {"where": "Room 2"}}, "hybrid") == \
        ("In person and online", "Room 2, or join from home")
