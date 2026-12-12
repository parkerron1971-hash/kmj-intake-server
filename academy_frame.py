"""The class pages (/academy) inside a hand-built site's own page.

Kevin 2026-12-11, on lovecityc.com/academy: "this is bad". A hand-built site
(site_config.html_source == "manual", site_sync.py) has no design record the
academy skin can read, so its Classes page was drawn from a stale composed
palette: a narrow page with no header or menu, a dark card under dark text,
and a gold link on light paper.

Here the class pages borrow the site's own stored home page and put the class
content inside its <main>: the site's header, menu, footer, fonts and colors,
with the class layout (.sol-ac) in between. Everything the class pages draw
is scoped under .sol-ac and takes its colors from the page around it
(currentColor), so it reads on a light site and a dark one. Their accent is
the CSS variable --ac-accent: the brand color unless the site's own
stylesheet sets it (Love City's site.css sets its magenta). The few base
rules a site may want to restyle (.btn) are at :where() strength and come
first in <head>, so the site's own rule for the same class wins.

Pure: public_site fetches the stored page, frames it once into a shell (with
TITLE / DESCRIPTION / INNER marks), finishes the shell as every hand-built
page is finished (_augment_html), then fill() puts each page's words in.
academy_join's answer pages ("Check your email") use the same shell.
"""
from __future__ import annotations

import html as _html
import re
from typing import Optional

# What the class pages paint with inside a frame: the variable, never a hex.
ACCENT = "var(--ac-accent)"

TITLE = "SOLAC-TITLE-7f3c"
DESCRIPTION = "SOLAC-DESCRIPTION-7f3c"
INNER = "<!--SOLAC-INNER-7f3c-->"

_MAIN = re.compile(r"(<main\b[^>]*>)(.*)(</main\s*>)", re.S | re.I)
_HEAD_OPEN = re.compile(r"<head\b[^>]*>", re.I)
_HEAD_CLOSE = re.compile(r"</head\s*>", re.I)
_CHARSET = re.compile(r"""\s*<meta\b[^>]*\bcharset\b[^>]*>""", re.I)
_TITLE_TAG = re.compile(r"<title\b[^>]*>.*?</title\s*>", re.S | re.I)
_DESC_TAG = re.compile(r"""<meta\b[^>]*\bname=["']description["'][^>]*>""", re.I)
_SOCIAL = re.compile(
    r"""\s*<meta\b[^>]*\b(?:property|name)=["'](?:og:title|og:description|twitter:title|twitter:description)["'][^>]*>""",
    re.I)
_CURRENT = re.compile(r"""\s+aria-current=["']page["']""", re.I)
_DARK = re.compile(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", re.I)


def no_dark(css: str) -> str:
    """A stylesheet without its prefers-color-scheme: dark blocks. Inside a
    site the page decides light or dark, never the visitor's phone: a dark
    card on a light site is the bug this module fixes."""
    return _DARK.sub("", css or "")


def css(accent: str, on_accent: str) -> str:
    """The class pages' own layout, scoped to .sol-ac. `accent` and
    `on_accent` are checked #rrggbb colors (the defaults a site may
    override)."""
    return f"""
:where(.sol-ac){{--ac-accent:{accent};--ac-on-accent:{on_accent};--ac-radius:14px;
  --ac-line:color-mix(in srgb,currentColor 16%,transparent);--ac-soft:color-mix(in srgb,currentColor 4%,transparent);
  --ac-muted:color-mix(in srgb,currentColor 74%,transparent)}}
:where(.sol-ac) .btn{{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:12px 26px;
  border:0;border-radius:var(--ac-radius);font:inherit;font-weight:700;line-height:1.2;text-align:center;
  text-decoration:none;cursor:pointer}}
.sol-ac{{display:block;padding:clamp(36px,5vw,80px) 0 clamp(64px,8vw,120px)}}
.sol-ac .ac-in{{width:100%;max-width:1160px;margin:0 auto;padding:0 clamp(18px,4vw,36px)}}
.sol-ac .ac-head{{max-width:48em;margin:0 0 clamp(28px,4vw,48px)}}
.sol-ac .eyebrow{{font-size:.8rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;margin:0 0 14px}}
.sol-ac h1{{font-size:clamp(2.2rem,1.4rem + 3.6vw,4.4rem);line-height:1.04;margin:0 0 18px;text-wrap:balance}}
.sol-ac .muted{{color:var(--ac-muted)}}
.sol-ac .ac-intro{{font-size:clamp(1.08rem,1rem + .4vw,1.3rem);line-height:1.5;max-width:38em;margin:0}}
.sol-ac .back{{display:inline-block;font-size:.95rem;font-weight:600;text-decoration:none;margin:0 0 26px}}
.sol-ac .back:hover{{text-decoration:underline}}
.sol-ac .cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:20px;margin:0}}
.sol-ac .card{{display:flex;flex-direction:column;gap:6px;color:inherit;text-decoration:none;background:var(--ac-soft);
  border:1px solid var(--ac-line);border-radius:var(--ac-radius);padding:26px 24px 20px;
  transition:border-color .2s ease,transform .2s ease}}
.sol-ac .card:hover{{border-color:var(--ac-accent);transform:translateY(-2px)}}
.sol-ac .card:focus-visible{{outline:3px solid var(--ac-accent);outline-offset:3px}}
.sol-ac .card h2{{font-size:clamp(1.3rem,1.1rem + .6vw,1.65rem);line-height:1.2;margin:0}}
.sol-ac .card p{{margin:0;font-size:1rem}}
.sol-ac .card .ac-lines{{display:flex;flex-direction:column;gap:2px;margin:10px 0 6px;font-size:.95rem}}
.sol-ac .card .ac-lines b{{font-size:1rem}}
.sol-ac .meta{{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;font-size:.9rem}}
.sol-ac .card .meta{{margin-top:auto;padding-top:14px;border-top:1px solid var(--ac-line)}}
.sol-ac .pill{{display:inline-block;font-size:.85rem;font-weight:700;padding:3px 12px;border-radius:999px}}
.sol-ac .price-box{{display:flex;flex-wrap:wrap;align-items:center;gap:18px;margin:32px 0 0;padding:24px;
  border:1px solid var(--ac-line);border-radius:var(--ac-radius);background:var(--ac-soft)}}
.sol-ac .price{{font-size:2rem;font-weight:800;line-height:1.1}}
.sol-ac .btn{{color:var(--ac-on-accent)}}
.sol-ac .next-live{{margin:14px 0 0;font-weight:600}}
.sol-ac .ac-facts,.sol-ac .ac-fact,.sol-ac .ac-week,.sol-ac .ac-tag{{border-color:var(--ac-line)}}
.sol-ac .ac-tag{{background:var(--ac-soft)}}
.sol-ac .ac-facts{{border-radius:var(--ac-radius);background:var(--ac-soft)}}
.sol-ac .join-fields input{{border-radius:min(var(--ac-radius),10px);background:var(--ac-soft);border-color:var(--ac-line)}}
.sol-ac .ac-weeks{{margin-top:40px}}
.sol-ac .ac-weeks h2,.sol-ac .ac-about h2{{font-size:clamp(1.4rem,1.2rem + .8vw,1.9rem);margin:0 0 6px}}
.sol-ac .ac-about{{margin-top:36px}}
.sol-ac .ac-about h2{{margin-bottom:12px}}
.sol-ac .ac-week h3{{font-size:1.1rem}}
.sol-ac .ac-program{{color:var(--ac-on-accent);border-radius:var(--ac-radius);margin:0 0 28px}}
.sol-ac .ac-program .btn{{background:var(--ac-on-accent) !important;color:var(--ac-accent) !important}}
.sol-ac .answer{{max-width:40em}}
.sol-ac .answer p{{font-size:1.05rem;margin:12px 0 0}}
.sol-ac .ac-missing{{text-align:center;padding:clamp(24px,6vw,72px) 0}}
.sol-ac .ac-missing .ac-head{{margin:0 auto 24px}}
"""


def shell(page: str, *, accent: str, on_accent: str, extra_css: str = "") -> Optional[str]:
    """`page` (a hand-built site's stored home page) with its <main> holding
    INNER, its title TITLE and its description DESCRIPTION, and the class
    pages' styles first in <head>. None when the page has no <head> or no
    <main>: the caller draws the class pages on their own, as before."""
    opened = _HEAD_OPEN.search(page or "")
    closed = _HEAD_CLOSE.search(page or "")
    if not opened or not closed or closed.start() < opened.end():
        return None
    head, body = page[opened.end():closed.start()], page[closed.start():]
    m = _MAIN.search(body)
    if not m:
        return None
    body = body[:m.start(2)] + f'\n<div class="sol-ac">\n<div class="ac-in">{INNER}</div>\n</div>\n' + body[m.end(2):]
    body = _CURRENT.sub("", body)    # the menu no longer says Home is the page you're on
    # The head only: an icon's <svg><title> in the menu is the icon's name, not the page's.
    head = _SOCIAL.sub("", head)     # the home page's own share words
    head = _DESC_TAG.sub("", head)
    head = _TITLE_TAG.sub("", head)
    charset = _CHARSET.search(head)  # stays first in <head>, as browsers read it
    if charset:
        head = head[:charset.start()] + head[charset.end():]
    top = ((f"\n{charset.group(0).strip()}" if charset else "") + f'\n<title>{TITLE}</title>\n<meta name="description" content="{DESCRIPTION}">\n'
           f"<style>{css(accent, on_accent)}{extra_css}</style>\n")
    return page[:opened.end()] + top + head + body


def fill(shell_html: str, *, title: str, description: str, inner: str, noindex: bool = False) -> str:
    """One class page from the finished shell. `title` and `description`
    are plain text (escaped here); `inner` is HTML already escaped.
    `noindex` keeps a page out of search (not found, a join answer)."""
    out = (shell_html.replace(TITLE, _html.escape(title or "", quote=False))
           .replace(DESCRIPTION, _html.escape((description or "")[:300], quote=True))
           .replace(INNER, inner, 1))
    if noindex:
        out = out.replace("</title>", '</title>\n<meta name="robots" content="noindex">', 1)
    return out


_OG_TYPE = re.compile(r"""<meta\b[^>]*\bproperty=["']og:type["']""", re.I)
_TW_CARD = re.compile(r"""<meta\b[^>]*\bname=["']twitter:card["']""", re.I)
_SITE_NAME = re.compile(r"""<meta\b[^>]*\bproperty=["']og:site_name["']""", re.I)


def social(page: str, *, title: str, description: str, site_name: str = "") -> str:
    """A class page's share words (Kevin, 2026-12-12: a texted class link says what
    kind of class it is). Any other title or description a shared link would show
    (the site's, the brand kit's) comes out; the page's own go in after <title>."""
    end = (page or "").find("</head>")
    if end < 0 or "</title>" not in page[:end]:
        return page
    head, rest = _SOCIAL.sub("", page[:end]), page[end:]
    t = _html.escape((title or "")[:200], quote=True)
    d = _html.escape((description or "")[:300], quote=True)
    tags = [f'<meta property="og:title" content="{t}">', f'<meta property="og:description" content="{d}">',
            f'<meta name="twitter:title" content="{t}">', f'<meta name="twitter:description" content="{d}">']
    if not _OG_TYPE.search(head):
        tags.append('<meta property="og:type" content="website">')
    if not _TW_CARD.search(head):
        tags.append('<meta name="twitter:card" content="summary">')
    if site_name and not _SITE_NAME.search(head):
        tags.append(f'<meta property="og:site_name" content="{_html.escape(site_name[:120], quote=True)}">')
    return head.replace("</title>", "</title>\n" + "\n".join(tags), 1) + rest
