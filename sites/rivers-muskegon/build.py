"""Build the Rivers of Living Water Muskegon site (rivers-muskegon.mysolutionist.app).

Hand-built, like sites/love-city-church/. Installing it is NOT a step here:
site_sync.py renders these pages on every boot through render_pages() and
writes them into the business_sites row whose slug is SLUG, but only when
that row belongs to BUSINESS_ID (Rivers Of Living Water Min. Intl).

    python sites/rivers-muskegon/build.py --assets   # src/ -> assets/app.css, app.js, data.js
    python sites/rivers-muskegon/build.py --local    # dist/ for a local look (serve dist/ at /)

One difference from Love City: this site's script and styles are large
(about 380 KB), and every page view reads the whole site row, so they are
NOT inlined into each page. They ship as assets/app.css, assets/app.js and
assets/data.js, served by GET /public/site-assets/{slug}/{file} like the
photos, with a content hash in each address. Rebuild them with --assets
after editing src/; test_site_rivers_muskegon fails if they fall behind.

The site is three in one, as the church's network is: Rivers Muskegon
(home, visit, prayer, events, about, give), the Rivers Global hub (global,
stories, wells) and the five mission houses (nairobi … tharparkar). Each is
a real page; the script draws the shared header, footer, intro and widgets.

The 24-hour prayer watch shared by the houses is ON (WATCH_ON): the church
has one, and Kevin said on 2026-12-08 to keep the design's watch hours until
the church sets its own. The watch schedule is marked "Example schedule"; the
five houses' service times are marked "Example time". Muskegon's service
times are the church's real ones. WATCH_ON = False hides the script's watch
widgets and the Prayer Watch page (sending /prayer-watch to /prayer); the
watch lines written into src/pages/ (home, prayer, global) come out by hand.

Serve-time tokens left in the HTML on purpose (public_site.py fills them):
  <!--solutionist:give-form--> / give-funds   the church's giving form and funds
  <!--solutionist:events-->                    events made in Services & Events
  {{PRODUCTS_SECTION}} {{GALLERY_SECTION}} {{TESTIMONIALS_SECTION}}
                                               kept inside an HTML comment, so the
                                               platform appends nothing
Forms post to {API_BASE}/sites/{BUSINESS_ID}/contact-submit (connect card,
prayer request), as Love City's do; the recipient is chosen on the server.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
ASSETS = os.path.join(HERE, "assets")

SLUG = "rivers-muskegon"
# Rivers Of Living Water Min. Intl, the church's own business (its own login).
BUSINESS_ID = "eee37d1f-48a1-4a29-ae52-ce467dfdb505"
API_BASE = "https://kmj-intake-server-production.up.railway.app"
WATCH_ON = True

FONTS = ("https://fonts.googleapis.com/css2?family=Archivo:ital,wdth,wght@0,62..125,100..900;1,62..125,100..900"
         "&amp;family=Bodoni+Moda:ital,opsz,wght@0,6..96,400..700;1,6..96,400..700&amp;family=IBM+Plex+Mono:wght@400;500"
         "&amp;family=Noto+Nastaliq+Urdu:wght@400;600&amp;family=Montserrat:wght@300;400&amp;display=swap")
THEME_COLOR = "#041430"

HOUSES = ("nairobi", "maparasha", "malitisa", "lahore", "tharparkar")
# page id: (the script's view, title, description)
PAGES = {
    "home": ("muskegon", "Rivers of Living Water | Muskegon, Michigan",
             "A house of prayer for all people. Rivers of Living Water meets at 1550 E. Laketon Ave, Muskegon: "
             "Sundays at 11 AM and Wednesdays at 7 PM."),
    "visit": ("muskegon-visit", "Plan a visit | Rivers Muskegon",
              "Service times, where to find us, and how to let us know you're coming to Rivers of Living Water in Muskegon."),
    "prayer": ("muskegon-prayer", "Prayer | Rivers Muskegon",
               "Be still. Pray with us, send a prayer request to our pastors or prayer team, and find where the house gathers to pray."),
    "events": ("muskegon-events", "Events | Rivers Muskegon",
               "Every gathering at Rivers of Living Water in Muskegon, with a link to add it to your calendar."),
    "about": ("muskegon-about", "About | Rivers Muskegon",
              "Exalt, educate, engage: who we are, what we believe and who leads Rivers of Living Water in Muskegon."),
    "give": ("muskegon-give", "Give | Rivers Muskegon",
             "Give to Rivers of Living Water: tithes, offerings and alms, in person, by mail or online."),
    "global": ("global", "Rivers Global | Rivers of Living Water Ministries International",
               "Six houses on three continents: Rivers Muskegon, Nairobi, Maparasha, Malitisa, Lahore and Tharparkar."),
    "stories": ("global-stories", "Stories | Rivers Global",
                "What God is doing through the Rivers houses in Kenya and Pakistan."),
    "wells": ("global-wells", "The wells | Rivers Tharparkar",
              "Rivers is digging wells in Tharparkar, Pakistan, and bringing food, clothing, audio Bibles and water pumps."),
}
for _k in HOUSES:
    PAGES[_k] = (_k, None, None)  # title and description come from the house's own data
if WATCH_ON:
    PAGES["prayer-watch"] = ("global-watch", "Prayer watch | Rivers Global",
                             "The 24-hour prayer watch shared by every Rivers house.")

# The church's earlier WordPress build used these addresses; if any were
# shared, they land on the matching page once riversmuskegon.org points here.
REDIRECTS = {
    "/plan-a-visit": "/visit",
    "/contant-us": "/visit#v-plan",
    "/contact-us": "/visit#v-plan",
    "/our-leadership": "/about#a-leaders",
    "/ministries": "/about",
    "/river-worship": "/about",
    "/rivers-fellowship": "/about",
    "/outreach-ministry": "/about",
    "/donation": "/give",
    "/prayer-stragies": "/prayer",
    "/prayer-strategies": "/prayer",
    "/rivers-nairobi": "/nairobi",
    "/river-maparasha": "/maparasha",
    "/rivers-malitisa": "/malitisa",
    "/rivers-lahore-pakistan": "/lahore",
    "/rivers-tharparkar": "/tharparkar",
}
if not WATCH_ON:
    REDIRECTS["/prayer-watch"] = "/prayer"

# Where each view lives (mirrors PATHS in src/app.js).
VIEW_PATH = {v: ("/" if pid == "home" else "/" + pid) for pid, (v, _t, _d) in PAGES.items()}
VIEW_PATH.setdefault("global-watch", "/prayer-watch")

TOKENS_COMMENT = ("<!-- Products, gallery and testimonials stay off this design. Keeping the\n"
                  "     tokens here stops the platform appending them before </body>.\n"
                  "     {{PRODUCTS_SECTION}}{{GALLERY_SECTION}}{{TESTIMONIALS_SECTION}} -->")


def _read(*parts: str) -> str:
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def _digest(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:10]


def asset_url(name: str, base: str = API_BASE) -> str:
    """The served address of assets/<name>, with a content hash that busts caches."""
    return f"{base}/public/site-assets/{SLUG}/{name}?v={_digest(os.path.join(ASSETS, name))}"


def _photos(text: str, base: str) -> str:
    """img/<name>.jpg (the concept's paths) -> the served .webp asset."""
    def one(m):
        return asset_url(m.group(1) + ".webp", base)
    return re.sub(r"img/([a-z0-9-]+)\.jpg", one, text)


def _links(html: str) -> str:
    """href="#<view>" (the concept's links) -> the view's real address, with its
    data-scroll target as the fragment, so links work without the script."""
    def tag(m):
        t = m.group(0)
        h = re.search(r'href="#([a-z-]+)"', t)
        if not h or h.group(1) not in VIEW_PATH:
            return t
        sc = re.search(r'data-scroll="([a-z0-9-]+)"', t)
        to = VIEW_PATH[h.group(1)] + ("#" + sc.group(1) if sc else "")
        return t.replace(h.group(0), f'href="{to}"', 1)
    return re.sub(r"<a\b[^>]*>", tag, html)


def _houses() -> dict:
    """Name, place and one-line summary of each house, from src/data.src.js."""
    src = _read(SRC, "data.src.js")
    out = {}
    for k in ("muskegon",) + HOUSES:
        m = re.search(k + r':\s*\{\s*name:"([^"]+)".*?place:"([^"]+)".*?line:"([^"]+)"', src, re.S)
        out[k] = {"name": m.group(1), "place": m.group(2), "line": m.group(3)}
    return out


def build_assets(base: str = API_BASE, out: str = ASSETS) -> None:
    """src/ -> <out>/app.css, app.js, data.js (the photos are already in assets/)."""
    data = _read(SRC, "data.src.js").replace("__LAND__", _read(SRC, "land.json").strip())
    app = _read(SRC, "app.js")
    # the Life at Rivers strip names its photos at run time
    app = app.replace("img/${f}.jpg", f"{base}/public/site-assets/{SLUG}/${{f}}.webp")
    for name, text in (("app.css", _read(SRC, "app.css")), ("data.js", _photos(data, base)), ("app.js", _photos(app, base))):
        with open(os.path.join(out, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"{os.path.basename(out)}/{name}: {len(text):,} bytes")


def assemble(page: str, parts: dict, base: str = API_BASE) -> str:
    view, title, desc = PAGES[page]
    if view in HOUSES:
        h = parts["houses"][view]
        title = f"Rivers {h['name']} | Rivers of Living Water Ministries International"
        desc = f"Rivers {h['name']}, {h['place']}. {h['line']}"
        content = (f'<section class="wrap" style="padding:120px 0 80px"><h1>Rivers {h["name"]}</h1>'
                   f"<p>{h['place']}</p><p>{h['line']}</p></section>")
    else:
        content = parts["pages"][view]
    content = _links(_photos(content, base))
    chrome = _links(_photos(parts["chrome"], base)).replace('<main id="app"></main>', f'<main id="app">\n{content}\n</main>', 1)
    boot = ("<script>window.RIVERS_PAGE=" + _js(view) + ";window.RIVERS_API=" + _js(API_BASE if base else "")
            + ";window.RIVERS_BUSINESS=" + _js(BUSINESS_ID) + ";window.RIVERS_WATCH=" + ("true" if WATCH_ON else "false") + ";</script>")
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n"
        f"<title>{title}</title>\n"
        f"<meta name=\"description\" content=\"{desc}\">\n"
        f"<meta name=\"theme-color\" content=\"{THEME_COLOR}\">\n"
        "<link rel=\"preconnect\" href=\"https://fonts.googleapis.com\">\n"
        "<link rel=\"preconnect\" href=\"https://fonts.gstatic.com\" crossorigin>\n"
        f"<link rel=\"stylesheet\" href=\"{FONTS}\">\n"
        f"<link rel=\"stylesheet\" href=\"{asset_url('app.css', base)}\">\n"
        "</head>\n<body>\n"
        f"{parts['sprite']}\n{chrome}\n{TOKENS_COMMENT}\n{boot}\n"
        f"<script src=\"{asset_url('data.js', base)}\"></script>\n"
        f"<script src=\"{asset_url('app.js', base)}\"></script>\n"
        "</body>\n</html>\n"
    )


def _js(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_pages(base: str = API_BASE) -> dict:
    """The site_sync contract: every page, assembled, keyed by page id."""
    parts = {
        "chrome": _read(SRC, "chrome.html"),
        "sprite": _read(SRC, "sprite.html"),
        "pages": {fn[:-5]: _read(SRC, "pages", fn) for fn in os.listdir(os.path.join(SRC, "pages")) if fn.endswith(".html")},
        "houses": _houses(),
    }
    return {p: assemble(p, parts, base) for p in PAGES}


def main() -> None:
    if "--assets" in sys.argv:
        build_assets()
        return
    if "--local" in sys.argv:
        # A local look: dist/ mirrors the live paths, assets under /public/site-assets/<slug>/.
        dist = os.path.join(HERE, "dist")
        shutil.rmtree(dist, ignore_errors=True)
        shutil.copytree(ASSETS, os.path.join(dist, "public", "site-assets", SLUG))
        build_assets(base="", out=os.path.join(dist, "public", "site-assets", SLUG))
        for p, html in render_pages(base="").items():
            folder = dist if p == "home" else os.path.join(dist, p)
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
                f.write(html)
            print(f"{p}: {len(html):,} bytes")
        print("serve dist/ at / for a local look; forms post to /sites/<id>/contact-submit")
        return
    for p, html in render_pages().items():
        print(f"{p}: {len(html):,} bytes")
    print(f"install happens on deploy (site_sync.py), into the {SLUG} row")


if __name__ == "__main__":
    main()
