"""The church section of the public site (church_site.py, 2026-10-23).

Holds:
  1. EVERY PAGE RENDERS WHOLE: no token left, no canvas leftovers, a
     phone viewport, and the brand voice (brand_voice.offenses).
  2. THE NUMBERS ARE THE PRODUCT'S: prices, yearly prices, AI actions,
     the trial and card wording and the founding seat come from the
     dials; the prose that names logins, banks and the depth ladder is
     pinned to the dials here, so changing a dial fails until the pages
     change with it.
  3. THE LINKS GO SOMEWHERE: every /churches link names a real page (and
     a real anchor on it); ChurchSavvy is linked only once it has a site.
  4. THE ROUTES: switched on, the section serves; switched off, /churches
     is the old edition and the product paths go to the catch-all as before.
  6. THE CHURCH PLANS BY SIZE: while PLAN_CHURCH_OFFERED is off the pages
     are what they were; on, the overview draws Small / Growing /
     Established / Large from the dials, the product pages' strips and
     plan prose follow, and the founding seat gives way to the move.
"""
from __future__ import annotations

import asyncio
import pathlib
import re
import shutil
import subprocess
import sys

_here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_here.parent))

import pytest  # noqa: E402

import brand_voice  # noqa: E402
import church_site as cs  # noqa: E402
import marketing_home_v3 as v3  # noqa: E402
import marketing_pages as mp  # noqa: E402


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    import stripe_billing
    monkeypatch.setenv("CHURCH_SITE", "on")
    monkeypatch.delenv("HOME_EDITION", raising=False)
    monkeypatch.delenv("CHURCHSAVVY_URL", raising=False)
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "0")   # on sale when unset since 2026-11-17
    monkeypatch.delenv("CHURCH_OFFERED", raising=False)
    monkeypatch.setitem(mp._FOUNDER_CACHE, "taken", None)
    monkeypatch.setitem(mp._FOUNDER_CACHE, "at", 0.0)
    monkeypatch.setattr(stripe_billing, "_founder_price_ids", lambda: [])


def _all():
    return {cs.path_of(s): cs.render(s) for s in cs.PAGES}


# ─── 1. every page renders whole ────────────────────────────────────

def test_every_page_fills_every_token_and_drops_the_canvas():
    for path, html in _all().items():
        assert not re.search(r"\{\{\s*[A-Za-z_]+\s*\}\}", html), path
        assert "{{" not in html, path                                       # no section marker either
        for leftover in (".dc.html", "/_blob/", "<x-dc>", "<helmet>", "support.js", 'href="#start"',
                         'href="#signin"', 'href="#founder"', "data-dc-script"):
            assert leftover not in html, (path, leftover)
        assert '<meta name="viewport" content="width=device-width,initial-scale=1.0">' in html, path
        canon = "/" if path == "/churches" else path            # the overview is the home page (is_home)
        assert f'<link rel="canonical" href="https://mysolutionist.app{canon}">' in html, path
        assert html.count("<title>") == 1 and "Solutionist for Churches" in html, path


def test_every_page_speaks_in_the_voice():
    for path, html in _all().items():
        assert brand_voice.offenses(html) == [], path


def test_no_love_city_photos_and_one_photo_only():
    """One photo (Pastor James), plus, on the overview, the rooms tour's screens: pictures of each room's
    own page devices (2026-11-08), not photos. Each one is on disk."""
    tour = re.compile(r"^/assets/home/(tour-[a-z]+(?:-phone)?\.webp)$")
    for path, html in _all().items():
        assert "love-city" not in html.lower() and "lovecity" not in html.lower(), path
        for src in set(re.findall(r'<img[^>]*\ssrc="([^"]+)"', html)) - {"/assets/home/p-james.jpg"}:
            m = tour.match(src)
            assert m and path == "/churches" and (_here.parent / "static" / "home" / m.group(1)).is_file(), (path, src)
        html = re.sub(r'<img[^>]*\ssrc="/assets/home/tour-[^"]+"[^>]*>', "", html)
        assert set(re.findall(r'<img[^>]*\ssrc="([^"]+)"', html)) <= {"/assets/home/p-james.jpg"}, path


def test_product_pages_carry_the_shared_style_and_their_own_light():
    for slug in cs.PRODUCTS:
        html = cs.render(slug)
        assert ".pbar{" in html and "--p:" in html, slug       # church.css inlined, the page's own colour set


def test_the_billing_switch_parses():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    html = cs.render("")
    js = [s for s in re.findall(r"<script>(.*?)</script>", html, flags=re.S) if "/* the billing switch" in s]
    assert len(js) == 1
    res = subprocess.run(["node", "--check", "-"], input=js[0], capture_output=True, encoding="utf-8", timeout=30)
    assert res.returncode == 0, res.stderr


# ─── 2. the numbers are the product's ───────────────────────────────

def test_prices_and_ai_actions_come_from_the_dials(monkeypatch):
    real = mp._tier_dials

    def dials():
        d = real()
        d["starter"].update(price_num=81, credits="2,000")
        d["professional"].update(price_num=151, credits="5,000")
        d["practice"].update(price_num=301, credits="20,000")
        return d
    monkeypatch.setattr(mp, "_tier_dials", dials)
    html = cs.render("")
    assert 'data-m="81" data-y="810">81<' in html and 'data-m="151" data-y="1,510">151<' in html
    assert 'data-m="301" data-y="3,010">301<' in html
    assert "<b>5,000</b><span>AI actions a month" in html and 'style="width: 100%"' in html
    assert 'style="width: 25%"' in html                                     # 5,000 of 20,000
    assert "$81" in cs.render("giving") and "$79" not in cs.render("giving")


@pytest.mark.parametrize("no_card", [True, False])
def test_a_church_plan_has_no_free_days_on_any_church_page(monkeypatch, no_card):
    # Kevin, 2026-11-13: "we should remove the 7 days for free". Checkout
    # charges a church plan's first month the day it is chosen, so no church
    # page may promise free days. 2026-11-28 ("remove the Start free / 7-day
    # trial things"): a church gets no no-card trial either, so the Start
    # buttons say "Get started" and nothing says "no card to sign up", whatever
    # the business trial's switch says.
    monkeypatch.delenv("PLAN_CHURCH_FREE_WEEK", raising=False)
    monkeypatch.delenv("CHURCH_FREE_WEEK", raising=False)
    monkeypatch.setenv("CHURCH_SAMPLE", "off")
    monkeypatch.setattr(mp, "_no_card_trial_offered", lambda: no_card)
    monkeypatch.setattr(mp, "_trial_days", lambda: 7)
    for path, html in _all().items():
        low = html.lower()
        assert "days free" not in low and "trial ends" not in low and "free trial" not in low, path
        assert "start free" not in low and "no card to sign up" not in low, path
        # every church page ends on the promise that stands where the free week stood
        assert cs.PROMISE in html, path
        assert f">{cs.CHURCH_CTA}</a>" in html, path
    assert "No setup fee · your first month starts the day you choose your plan · month to month" in cs.render("")


def test_the_promise_is_under_the_plan_cards_and_says_only_what_is_true(monkeypatch):
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")   # as it is live: the plans by size, and the lines under them
    # Kevin, 2026-11-13: "yes that is a good promise". It stands first under the
    # cards, and it promises RECORDS, because the one-file download
    # (account_lifecycle.export_account) carries every table and no uploaded file.
    import account_lifecycle
    html = cs.render("")
    assert cs.PROMISE == "No contract. Leave any time, and your records go with you."
    assert ">Our promise</b>" in html and cs.PROMISE_DETAIL in html
    assert html.index(">Our promise</b>") < html.index(">Good to know</b>")
    for word in ("everything leaves", "all your files", "your photos", "money back", "refund"):
        assert word not in (cs.PROMISE + " " + cs.PROMISE_DETAIL).lower(), word
    # what the promise leans on is really there
    for table in ("contacts", "households", "giving_counts"):
        assert table in account_lifecycle.BUSINESS_CHILD_TABLES, table
    assert "Storage FILES are not covered" in open(account_lifecycle.__file__, encoding="utf-8").read()


@pytest.mark.parametrize("no_card,days", [(True, 7), (False, 7), (False, 0)])
def test_the_free_week_brought_back_is_said_and_no_card_is_never_promised(monkeypatch, no_card, days):
    # The free week brought back (PLAN_CHURCH_FREE_WEEK=1): checkout grants
    # the free days once a plan is chosen, so the pages may say so. A church
    # still never gets the no-card trial (no_card_trial.eligible: "church"),
    # so no church page says "no card" or "Start free", whatever the business
    # trial's switch says (2026-11-28).
    monkeypatch.setenv("PLAN_CHURCH_FREE_WEEK", "1")
    monkeypatch.setenv("CHURCH_SAMPLE", "off")
    monkeypatch.setattr(mp, "_no_card_trial_offered", lambda: no_card)
    monkeypatch.setattr(mp, "_trial_days", lambda: days)
    for path, html in _all().items():
        low = html.lower()
        assert "no card" not in low and "start free" not in low and "free trial" not in low, path
    if days:
        assert "7 days free once you choose your plan." in cs.render("")
    else:
        assert "days free" not in cs.render("").lower()


def test_the_founding_seat_is_the_live_offer(monkeypatch):
    assert "Founding seat" not in cs.render("")                          # no founder price: no strip
    monkeypatch.setattr(v3, "_founder_state",
                        lambda: {"limit": 50, "taken": 3, "left": 47, "next": 4, "price": 99,
                                 "list_price": 149, "credits": 5000})
    html = cs.render("")
    assert 'href="https://mysolutionist.app/start?plan=founder"' in html and "<b style=\"color: #0B0C11\">47</b> of 50 seats left" in html
    assert "Claim seat 04" in html and "Professional for $99 a month" in html
    monkeypatch.setattr(v3, "_founder_state",
                        lambda: {"limit": 50, "taken": 50, "left": 0, "next": 50, "price": 99,
                                 "list_price": 149, "credits": 5000})
    assert "The 50 founding seats are gone." in cs.render("")


def test_the_prose_matches_the_plan_dials():
    """Logins, bank connections and the depth ladder are written into the
    pages; this fails the day a dial moves, so the words move with it."""
    import chief_models
    import feature_gates as fg
    lim = fg.plan_limits()
    assert [lim[p]["max_seats"] for p in ("starter", "professional", "practice")] == [1, 3, 7]
    assert [lim[p]["plaid_connections"] for p in ("starter", "professional", "practice")] == [2, 5, None]
    assert [chief_models.deep_analysis_label(p) for p in ("starter", "professional", "practice")] == \
        ["Standard", "Advanced", "Maximum"]
    html = cs.render("")
    for words in ("1 login", "3 logins", "7 logins, and a seat for your accountant", "2 bank connections",
                  "5 bank connections", "Unlimited bank connections", "Chief thinks <b>Standard</b>",
                  "Chief thinks <b>Advanced</b>", "Chief thinks <b>Maximum</b>"):
        assert words in html, words


def test_the_church_features_are_on_every_plan():
    """The overview says People, Giving, Kids, Groups, the app and the site
    come with every plan."""
    import feature_gates as fg
    gated = set(fg.FEATURE_MIN_PLAN)
    for feature in ("giving", "kids_checkin", "member_app", "groups", "shepherding", "church_news"):
        assert feature not in gated, feature


def test_the_overview_says_only_what_the_chain_does(monkeypatch):
    """A kiosk finds a family on file and can't add one; shepherds are for
    member families the church approves; plans do differ at the top; and a
    switch or a cancel starts in Billing. A card goes to the leader whose role
    takes it (a pastor ask to a pastor), not always the welcome lead; a sent
    statement reaches givers with an email (the rest are listed to print); and
    Chief takes a kind of send on itself only once you say it may. Each line
    once read wider than that."""
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")   # as it is live
    html = cs.render("")
    for said in ("The desk adds the family once", "Every member family can have a shepherd you approve",
                 "Chief hands it to the right leader", "People, Giving, Kids, Groups, your app and your site come with",
                 "hands-off marketing", "switch or cancel from Billing", "givers with an email on file",
                 "until you tell it it may"):
        assert said in html, said
    for gone in ("Their kids check in at the kiosk", "Every family has a shepherd",
                 "Every part of church life comes with every plan", "inside the app",
                 "every giver on file", "anything with money, waits for you", "Everything it does, listed"):
        assert gone not in html, gone


def test_history_is_promised_for_what_you_ask_chief_and_the_hand_offs_it_records():
    """History is the audit log. Chief's chat, jobs and errands write to it,
    and so do the church's hand-offs (church_history: a card to a leader, a
    shared prayer request to a prayer leader, the shepherds' emails, the late
    chain). Nothing else Chief does on its own is promised there, so no page
    says everything it does is listed."""
    for path, html in _all().items():
        for wider in ("It lists what it does on your History page", "What Chief does, including anything that failed",
                      "Everything it does, listed"):
            assert wider not in html, (path, wider)
    home = cs.render("")
    assert "What you ask Chief to do, including anything that failed" in home
    assert "So is each card, prayer request and shepherd email it hands on." in home
    assert "each card, prayer request and shepherd email it hands on, on your History page" in cs.render("people-and-care")


# ─── 3. the links go somewhere ──────────────────────────────────────

def test_every_church_link_is_a_real_page_and_anchor():
    pages = _all()
    for path, html in pages.items():
        for target in re.findall(r'href="(/churches[^"]*)"', html):
            page, _, anchor = target.partition("#")
            assert page in pages, (path, target)
            if anchor:
                assert f'id="{anchor}"' in pages[page], (path, target)
        for anchor in re.findall(r'href="#([\w-]+)"', html):
            assert f'id="{anchor}"' in html, (path, anchor)


def test_churchsavvy_is_linked_only_once_it_has_a_site(monkeypatch):
    html = cs.render("")
    assert "Visit ChurchSavvy" not in html and "ChurchSavvy, our partner" not in html
    assert "Running Sunday's screens? Meet ChurchSavvy." in html             # the partner band stays
    monkeypatch.setenv("CHURCHSAVVY_URL", "https://churchsavvy.example")
    html = cs.render("")
    assert 'href="https://churchsavvy.example"' in html and "Visit ChurchSavvy" in html


# ─── 4. the routes ──────────────────────────────────────────────────

def _public_site():
    try:
        import public_site
    except ImportError as e:
        pytest.skip(f"public_site needs {e.name}")
    return public_site


def test_the_section_routes_sit_ahead_of_the_catch_all():
    ps = _public_site()
    paths = [getattr(r, "path", "") for r in ps.router.routes]
    catch_all = paths.index("/{path:path}")
    for p in ("/churches", "/churches/{slug}"):
        assert p in paths and paths.index(p) < catch_all, p


def _req():
    from starlette.requests import Request
    return Request({"type": "http", "method": "GET", "path": "/churches/giving", "query_string": b"",
                    "headers": [(b"host", b"mysolutionist.app")]})


def test_switched_on_the_pages_serve_and_join_the_sitemap(monkeypatch):
    ps = _public_site()

    async def no_site(request, **kw):
        return None
    monkeypatch.setattr(ps, "_site_response_or_none", no_site)
    res = asyncio.run(ps.public_church_page(_req(), "giving"))
    assert res.status_code == 200 and b"Every gift goes to your church." in res.body
    res = asyncio.run(ps.public_edition_churches(_req()))
    assert b"Every part of church life has" in res.body

    async def no_news():
        return []
    monkeypatch.setattr(ps, "_platform_news_posts", no_news)
    body = asyncio.run(ps.public_sitemap(_req())).body.decode()
    for slug in cs.PRODUCTS:
        assert f"https://mysolutionist.app/churches/{slug}</loc>" in body, slug


def test_switched_off_nothing_changes(monkeypatch):
    ps = _public_site()
    monkeypatch.setenv("CHURCH_SITE", "off")

    async def no_site(request, **kw):
        return None
    seen = []

    async def catch_all(request, path):
        seen.append(path)
        return "catch-all"
    monkeypatch.setattr(ps, "_site_response_or_none", no_site)
    monkeypatch.setattr(ps, "subdomain_catch_all", catch_all)
    assert asyncio.run(ps.public_church_page(_req(), "giving")) == "catch-all" and seen == ["churches/giving"]
    res = asyncio.run(ps.public_edition_churches(_req()))
    assert b"Every part of church life has" not in res.body                 # the old church edition
    monkeypatch.setenv("CHURCH_SITE", "on")
    assert asyncio.run(ps.public_church_page(_req(), "not-a-room")) == "catch-all"

    async def no_news():
        return []
    monkeypatch.setenv("CHURCH_SITE", "off")
    monkeypatch.setattr(ps, "_platform_news_posts", no_news)
    assert "/churches/giving" not in asyncio.run(ps.public_sitemap(_req())).body.decode()


# ─── 5. getting there from mysolutionist.app ────────────────────────

def test_the_section_is_on_unless_switched_off(monkeypatch):
    monkeypatch.delenv("CHURCH_SITE", raising=False)
    assert cs.enabled()
    for off in ("off", "OFF", "0", "false", "no"):
        monkeypatch.setenv("CHURCH_SITE", off)
        assert not cs.enabled(), off


def test_every_church_page_has_the_products_menu_with_every_page():
    pages = _all()
    for path, html in pages.items():
        menu = re.search(r'<details class="pmenu">.*?</details>', html, flags=re.S)
        assert menu, path
        links = re.findall(r'<a href="(/churches[^"]*)"( aria-current="page")?>', menu.group(0))
        assert [p for p, _ in links] == list(pages), path                   # all eight, in order
        assert [p for p, here in links if here] == [path], path            # this page marked


def test_the_main_site_menus_lead_to_the_churches():
    home = v3.render_home_v3()
    for nav in (r'<nav class="links" aria-label="Main">.*?</nav>', r'<nav class="sheet" id="mobileMenu".*?</nav>'):
        block = re.search(nav, home, flags=re.S).group(0)
        assert 'href="/churches">Churches</a>' in block and 'href="/coaches">Coaches</a>' in block
    for page in (mp.render_features(), mp.render_compare(), mp.render_faq(), mp.render_about()):
        assert page.count('<a href="/churches">Churches</a>') == 2          # the top menu and the phone menu


# ─── 6. the church plans by size ────────────────────────────────────

_SIZES = ("Up to 100 people on a Sunday", "100–250 people on a Sunday", "250–500 people on a Sunday",
          "500–1,500 people on a Sunday")


@pytest.fixture
def by_size(monkeypatch):
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")


def _cards(html):
    start = html.index('<div class="plans four">')
    block = html[start:html.index("On every plan</b>", start)]
    return re.split(r'(?=<div class="pc[ "])', block)[1:]


def _strip(html):
    return re.search(r'<div class="planrow[^"]*">.*?\n</div>\n', html, flags=re.S).group(0)


def test_switched_off_the_pages_keep_the_public_ladder():
    assert not cs.plans_by_size()
    html = cs.render("")
    assert '<div class="plans">' in html and 'class="plans four"' not in html
    assert "Every plan is <b" in html and "Priced by" not in html
    for name in ("Starter", "Professional", "Solutionist"):
        assert f'<span class="pname">{name}</span>' in html, name
    assert "Small Church" not in html and "Multi-site" not in html
    assert "on Starter, " in html                                         # the conversations line
    for slug in cs.PRODUCTS:
        page = cs.render(slug)
        assert '<div class="planrow">' in page and 'class="planrow four"' not in page, slug
        assert '<span class="pn">Professional</span>' in page and "Small Church" not in page, slug


def test_switched_off_a_page_is_its_template_without_the_markers():
    """Off, a section's own words stand, character for character."""
    for slug, meta in cs.PAGES.items():
        raw = cs._read(meta["file"])
        assert cs._sections(raw) == cs._SECTION.sub(lambda m: m.group(2), raw)
        assert "{{#" not in cs._sections(raw) and "{{/" not in cs._sections(raw), slug


def test_every_section_has_words_for_the_church_plans(by_size):
    named = set()
    for meta in cs.PAGES.values():
        names = cs._SECTION.findall(cs._read(meta["file"]))
        assert names, meta["file"]
        named |= {n for n, _ in names}
    assert named == set(cs._by_size()), named ^ set(cs._by_size())


def test_the_overview_draws_four_plans_from_the_dials(by_size):
    html = cs.render("")
    cards = _cards(html)
    assert len(cards) == 4
    assert [re.search(r'class="pname">([^<]+)<', c).group(1) for c in cards] == [
        "Small Church", "Growing Church", "Established Church", "Large Church"]
    assert [c.startswith('<div class="pc mid">') for c in cards] == [False, True, False, False]   # Growing is lit
    # The founding offer is closed here (no count read), so the regular prices.
    for price, year in (("129", "1,290"), ("249", "2,490"), ("499", "4,990"), ("899", "8,990")):
        assert f'data-m="{price}" data-y="{year}">{price}<' in html, price
    assert 'class="fband"' not in html and "Regular price" not in html
    for card, size, logins, texts, hours in zip(cards, _SIZES, (3, 8, 15, 35), ("500", "1,500", "3,000", "8,000"),
                                                (0, 5, 10, 20)):
        assert f'<div class="pds">{size}.</div>' in card
        assert f"<span>{logins} office logins</span>" in card
        assert f"<span>{texts} texts a month</span>" in card
        # Small includes no clip hours (2026-11-17): its card says what an hour costs.
        clips = f"Clips from {hours} hours of sermons a month" if hours else "Sermon clips for 75 AI actions an hour"
        assert f"<span>{clips}</span>" in card
        assert "<span>Your own texting number and text-to-give</span>" in card
        assert "<span>Full books, budgets and the donors report</span>" in card
    assert [("an audit trail" in c.lower()) for c in cards] == [False, False, True, True]
    assert [("Up to 3 organizations, like a church and its school" in c) for c in cards] == [False, False, False, True]
    assert [re.search(r"Chief thinks <b>(\w+)</b>", c).group(1) for c in cards] == \
        ["Standard", "Advanced", "Maximum", "Maximum"]
    # Meters measured against the four church plans: 3,000 / 7,500 / 15,000 of 27,500.
    assert [re.search(r'class="mbar"><i style="width: (\d+)%"', c).group(1) for c in cards] == ["11", "27", "55", "100"]
    assert [re.search(r"<b>([\d,]+)</b><span>AI actions", c).group(1) for c in cards] == \
        ["3,000", "7,500", "15,000", "27,500"]
    # The heading, the lede and the messages line speak in sizes.
    assert "Priced by <b style=\"font-weight: 600\">your church's size.</b>" in html
    assert "Your plan is set by how many people come on a Sunday" in html
    assert "about 125 messages a month on Small, 325 on Growing, 675 on Established and 1,250 on Large" in html
    for gone in ("Starter", "Professional", "Every plan is <b", "Founding seat"):
        assert gone not in html, gone


def test_the_move_takes_the_founding_seats_place(by_size, monkeypatch):
    monkeypatch.setattr(v3, "_founder_state",
                        lambda: {"limit": 50, "taken": 3, "left": 47, "next": 4, "price": 99,
                                 "list_price": 149, "credits": 5000})
    html = cs.render("")
    assert "Founding seat" not in html and "Claim seat" not in html and "plan=founder" not in html
    assert ("Over 1,500 people or more than one campus? Multi-site starts at $999 a month. Extra texts are $20 per "
            "1,000. A text is up to 160 characters; a longer one counts as 2 or more. "
            "One more office login is $15 a month. Moving from another system costs three months of your "
            "plan, and the first five churches move free.") in html
    # the price the first churches keep is its own line (church_founding), not the move's
    assert "keep the price they start at" not in html                     # count unreadable here: no line
    assert "On every plan</b>" in html                                      # the strip stays
    assert "no cut of giving" in html                                       # and the fine print


def test_what_a_text_is_is_said_once_under_the_plans(by_size):
    """Texts are counted by 160-character part (church_texts.py): the page
    says so once, under the cards, and not on every line that says texts."""
    unit = "A text is up to 160 characters; a longer one counts as 2 or more."
    html = cs.render("")
    assert html.count(unit) == 1
    assert html.index(unit) > html.index('<div class="plans four">')
    for slug in cs.PRODUCTS:
        assert unit not in cs.render(slug), slug


def test_switched_off_no_page_speaks_of_parts(monkeypatch):
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "0")   # on sale when unset since 2026-11-17
    for slug in cs.PAGES:
        assert "160 characters" not in cs.render(slug), slug
    assert "160 characters" not in mp.render_faq()


def test_moving_a_dial_moves_the_page(by_size, monkeypatch):
    monkeypatch.setenv("PRICE_TIER_CHURCH_GROWING_CENTS", "15900")
    monkeypatch.setenv("LIMIT_CHURCH_GROWING_SEATS", "9")
    monkeypatch.setenv("LIMIT_CHURCH_SMALL_TEXTS", "600")
    monkeypatch.setenv("LIMIT_CHURCH_LARGE_CLIP_HOURS", "1")
    monkeypatch.setenv("CREDITS_CHURCH_LARGE_CREDITS", "35000")
    monkeypatch.setenv("PRICE_MULTI_SITE_FROM_CENTS", "120000")
    monkeypatch.setenv("PRICE_EXTRA_LOGIN_CENTS", "1250")
    monkeypatch.setenv("LIMIT_FOUNDING_CHURCH_MOVES", "1")
    html = cs.render("")
    cards = _cards(html)
    assert 'data-m="159" data-y="1,590">159<' in html and 'data-m="199"' not in html
    assert "<span>9 office logins</span>" in cards[1] and "<span>600 texts a month</span>" in cards[0]
    assert "<span>Clips from 1 hour of sermons a month</span>" in cards[3]
    assert "<b>35,000</b>" in cards[3] and 'style="width: 43%"' in cards[2]  # 15,000 of 35,000
    assert "Multi-site starts at $1,200 a month" in html and "One more office login is $12.50 a month" in html
    assert "and the first church moves free." in html
    assert "$159" in cs.render("giving") and "9 office logins" in cs.render("member-app")


def test_the_product_pages_strips_follow(by_size):
    for slug in cs.PRODUCTS:
        page = cs.render(slug)
        strip = _strip(page)
        assert strip.startswith('<div class="planrow four">'), slug
        assert re.findall(r'<span class="pn">([^<]+)</span>', strip) == [
            "Small Church", "Growing Church", "Established Church", "Large Church"], slug
        assert re.findall(r'<span class="pp">\$(\d+) <small>', strip) == ["129", "249", "499", "899"], slug
        for words in (*_SIZES, "3 office logins", "8 office logins", "15 office logins", "35 office logins",
                      "1,500 texts a month", "7,500 AI actions a month", "Clips from 20 hours of sermons a month"):
            assert words in strip, (slug, words)
        assert strip.count('class="plan mid"') == 1 and '<div class="plan mid"><span class="pn">Growing' in strip
        for gone in ("Starter", "Professional", "Solutionist plan", "on Solutionist"):
            assert gone not in page, (slug, gone)
        assert 'href="/churches#pricing"' in page                           # Compare every plan stays


def test_the_plan_prose_is_held_to_the_gates(by_size):
    """The product pages say 'every plan' only where every church plan has
    it, and name the plans that carry the rest."""
    import feature_gates as fg
    every = ("vertical_ledgers", "period_close", "vertical_reports", "reports_full", "chief_bookkeeping",
             "site_concierge", "marketing_suggestion", "ai_clips", "dedicated_sms_number")
    for feature in every:
        assert all(feature in fg.plan_features(p) for p in fg.CHURCH_PLANS), feature
    # Chief's weekly plan starts at Growing (2026-11-17), and the pages say so.
    assert [("marketing_week" in fg.plan_features(p)) for p in fg.CHURCH_PLANS] == [False, True, True, True]
    assert [("accountant_collaborator" in fg.plan_features(p)) for p in fg.CHURCH_PLANS] == [False, False, True, True]
    giving, books, site, app = (cs.render(s) for s in ("giving", "office-and-books", "website-and-sermons", "member-app"))
    assert "each gift stays counted in it, on every plan" in giving
    assert "Month-end and year-end close on every plan" in giving and "990 prep on every plan" in giving
    assert "Budget against actual on every plan" in books
    assert "3 office logins on Small, 8 on Growing, 15 on Established and 35 on Large" in books
    assert "A seat for your accountant on Established and Large" in books
    assert "Established and Large add an audit trail and a seat for your accountant." in books
    assert books.count(">On every plan<") == 2                             # the close and Chief's sorting
    assert ">On every plan<" in site and "sermon clips are on every plan" in site
    assert "From Growing up, clip hours come included and Chief plans your week of posts" in site
    assert "sign-in codes are texted from your church's own number" in app


def test_by_size_every_page_is_whole_true_and_linked(by_size):
    pages = _all()
    for path, html in pages.items():
        assert "{{" not in html, path
        assert brand_voice.offenses(html) == [], path
        for target in re.findall(r'href="(/churches[^"]*)"', html):
            page, _, anchor = target.partition("#")
            assert page in pages and (not anchor or f'id="{anchor}"' in pages[page]), (path, target)
        assert "love-city" not in html.lower(), path
    assert pages["/churches"].count(f'href="{cs.ORIGIN}{cs.START_PATH}" class="pbtn"') == 4


def test_every_start_button_on_a_church_page_says_church(monkeypatch):
    """A pastor who pressed Start used to be asked to set up a business
    (Kevin's run-through, 2026-11-05). Every Start button on every church
    page goes to /start?for=church, which the app reads (lib/signupKind)."""
    for by_size in (False, True):
        if by_size:
            monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
        for slug in cs.PAGES:
            html = cs.render(slug)
            assert 'href="https://mysolutionist.app/start"' not in html, slug
            # and since 2026-11-28 it says which door: intent=plan (Choose a plan)
            assert f'href="{cs.ORIGIN}{cs.START_PATH}"' in html, slug
            assert cs.START_PATH == "/start?for=church&intent=plan"


def test_the_faq_says_how_logins_come(monkeypatch):
    html = mp.render_faq()
    assert "adds staff seats" not in html
    assert ("Office logins come with every plan: one on Starter, three on Professional and seven on "
            "Solutionist.") in html
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
    html = mp.render_faq()
    assert ("Churches pick a plan by how many people come on a Sunday, and each plan comes with its office logins: "
            "3 on Small, 8 on Growing, 15 on Established and 35 on Large.") in html
    assert "Office logins come with every plan: one on Starter" not in html


def test_the_faq_says_what_a_text_is(monkeypatch):
    assert "texts a month" not in mp.render_faq()                         # no allowance off the church plans
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
    html = mp.render_faq()
    assert ("never need one. Each plan comes with its texts a month too: 500 on Small, 1,500 on Growing, "
            "3,000 on Established and 8,000 on Large, and extra texts are $20 per 1,000. A text is up to "
            "160 characters; a longer one counts as 2 or more.</p>") in html
    assert html.count("A text is up to 160 characters") == 1
    monkeypatch.setenv("LIMIT_CHURCH_SMALL_TEXTS", "600")
    assert "600 on Small" in mp.render_faq()
    assert brand_voice.offenses(mp.render_faq()) == []


def test_the_kids_cards_carry_their_own_dark_text():
    """2026-11-04: the pickup mock's white cards inherited the dark section's white text, so names and the
    leader's note read as blank. The card and the note set their own ink."""
    page = cs.render("kids-and-youth")
    assert re.search(r"\.k-card\{[^}]*background:#ffffff;color:#2b1d0e", page)
    assert re.search(r"\.ky-hold\{[^}]*background:#FFF1DA;color:#5c3d00", page)


# ─── every three months on the pricing switch (Kevin, 2026-11-16) ─────

def _sell_quarterly(monkeypatch, plans, founding=False):
    for p in plans:
        monkeypatch.setenv(f"STRIPE_PRICE_ID_{p.upper()}_QUARTERLY", f"price_{p}_q")
        if founding:
            monkeypatch.setenv(f"STRIPE_PRICE_ID_{p.upper()}_QUARTERLY_FOUNDING", f"price_{p}_qf")


def test_three_months_is_not_on_the_page_until_it_is_sold(monkeypatch):
    import feature_gates as fg
    for p in fg.CHURCH_PLANS + ("starter", "professional", "practice"):
        monkeypatch.delenv(f"STRIPE_PRICE_ID_{p.upper()}_QUARTERLY", raising=False)
        monkeypatch.delenv(f"STRIPE_PRICE_ID_{p.upper()}_QUARTERLY_FOUNDING", raising=False)
    for offered in ("0", "1"):
        monkeypatch.setenv("PLAN_CHURCH_OFFERED", offered)
        html = cs.render("")
        assert 'data-period="quarterly"' not in html and "data-q=" not in html and "Every 3 months" not in html
        assert "{{Q" not in html
    # Half the prices is not sold: a church with no founding 3-month price would be refused at checkout.
    _sell_quarterly(monkeypatch, fg.CHURCH_PLANS)
    assert not cs._church_quarter() and 'data-period="quarterly"' not in cs.render("")


def test_the_church_cards_and_the_picker_show_three_months_once_it_is_sold(monkeypatch):
    import feature_gates as fg
    import pricing_config
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
    _sell_quarterly(monkeypatch, fg.CHURCH_PLANS, founding=True)
    monkeypatch.setattr(cs, "_founding_offer", lambda: {})
    html = cs.render("")
    assert html.count('data-period="quarterly"') == 1 and ">Every 3 months</button>" in html
    # Between Monthly and Yearly, and it names no discount.
    assert html.index('data-period="monthly"') < html.index('data-period="quarterly"') < html.index('data-period="yearly"')
    assert "% off" not in html[html.index('data-period="quarterly"'):html.index('data-period="yearly"')]
    for plan, cents in pricing_config.church_price_cents().items():
        month = cents // 100
        assert f'data-q="{month * 3:,}" data-m="{month:,}"' in html, plan       # three months' price, no discount
    assert "'Billed every 3 months · cancel anytime'" in html and "'every 3 months'" in html
    picker = cs._picker_data()["plans"]
    assert [p["q"] for p in picker] == [f"${c // 100 * 3:,}" for c in pricing_config.church_price_cents().values()]
    assert "P.q" in cs._read("overview.js")


def test_the_founding_cards_lead_with_the_founding_three_months(monkeypatch):
    import feature_gates as fg
    import pricing_config
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
    _sell_quarterly(monkeypatch, fg.CHURCH_PLANS, founding=True)
    founding = {p: c // 100 * 100 for p, c in pricing_config.church_founding_price_cents().items()}
    monkeypatch.setattr(cs, "_founding_offer", lambda: {"prices": founding, "left": 6, "spots": 10, "ends": None})
    html = cs._plan_cards()
    regular = pricing_config.church_price_cents()
    for plan in fg.CHURCH_PLANS:
        f, r = founding[plan] // 100, regular[plan] // 100
        assert f'data-q="{f * 3:,}" data-m="{f:,}"' in html, plan
        assert f'data-q="{r * 3:,}" data-m="{r:,}"' in html, plan
        assert f'data-q="Save ${(r - f) * 3:,} every 3 months"' in html, plan
    assert cs._picker_data()["plans"][1]["q"] == f"${founding['church_growing'] // 100 * 3:,}"


def test_the_public_three_show_three_months_only_when_all_three_are_sold(monkeypatch):
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "0")
    _sell_quarterly(monkeypatch, ("starter", "professional"))
    monkeypatch.delenv("STRIPE_PRICE_ID_PRACTICE_QUARTERLY", raising=False)
    assert 'data-period="quarterly"' not in cs.render("")
    _sell_quarterly(monkeypatch, ("practice",))
    html = cs.render("")
    tokens = cs._plan_tokens()
    assert 'data-period="quarterly"' in html
    for key in ("STARTER", "PRO", "SOL"):
        price = int(tokens[f"P_{key}"])
        assert tokens[f"Q_{key}"] == f'data-q="{price * 3:,}" ' and tokens[f"Q_{key}"] in html
