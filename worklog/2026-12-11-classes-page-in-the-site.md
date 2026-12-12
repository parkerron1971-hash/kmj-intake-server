---
title: The Classes pages sit inside a hand-built site's own page
date: 2026-12-11
agent: Claude Code (Claude Opus 5.5)
asked: "can you take a look and and fix the https://love-city-church.mysolutionist.app/academy this is bad"
status: done
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone: []
decisions:
  - "on a hand-built site the class pages borrow the site's stored home page and replace what is inside its <main>: the site's own header, menu, footer, fonts and colors"
  - "the class layout is scoped under .sol-ac and colors from the page around it (currentColor); --ac-accent is the brand color unless the site's CSS sets it; .btn base rules are :where() and come first so the site's own button wins"
  - "no prefers-color-scheme: dark inside a site: the page decides light or dark, never the visitor's phone"
  - "the standalone academy address (academy_slug) and composed sites keep their own page; a composed skin's cards now get text that reads on them"
related: [2026-12-10-class-looks.md]
---
What Kevin saw at lovecityc.com/academy: a narrow page with no header or menu, a dark purple card with dark text
(the academy skin read a stale composed DesignSystem for a hand-built site), a gold link on light paper, and
"Powered by The Solutionist System".

academy_frame.py (pure): shell() frames the site's home page once with TITLE / DESCRIPTION / INNER marks, the
class styles first in <head>, the home page's title, description and share words dropped (head only; an icon's
<svg><title> stays), and aria-current taken off the menu. fill() puts each page's words in. public_site:
_academy_shell() reads the site row and finishes the shell through _augment_html (canonical on the custom
domain, the manual-site fills, brand meta), and _serve_academy draws the catalog, each class page and the 404
(noindex) through one page() that frames when it can and falls back to the old page when the site has no
<main>. academy_join's answers (Check your email, Sign-ups are closed, try again) use the same shell.

_academy_skin: each card, lesson and price box gets readable() text on its own surface.
sites/love-city-church/site.css: .sol-ac takes the site's magenta, rule and muted colors, square corners, the
poster h1, and the header's own width.

Tests: __tests__/test_academy_site.py +12 (framed catalog, class page, private-class 404, no-<main> fallback,
standalone never framed, join answer framed, shell/fill/no_dark on their own, skin contrast). 182 passed in the
academy and site suites; 1805 passed across -k "public_site or academy or site_ or manual or canonical or
custom_domain". Looked at in Chrome with Love City's real built home page: in line with the header, white cards,
magenta buttons.
