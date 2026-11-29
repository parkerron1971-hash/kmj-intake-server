---
title: "The old 'private beta' landing page (public_site.MARKETING_HTML) is removed: nothing served it"
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-11-28 (through KAI): the part of public_site.py with the old email links (the "private beta" page with "Email us to get started", the old nav with Get Started as a mailto, the old hero "Contacts, invoices, sessions…" and its FAQ) is an OLD design. Update it to the current design, or, "if it is unreachable, say so and remove it, rather than restyling it."'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Nothing. There is no 'after' screenshot because no URL ever showed this page. The 'before' (rendered from the constant, 1440 and 390) is in the session report."
decisions:
  - "Unreachable, so removed (754 lines). public_site.MARKETING_HTML was referenced by nothing in the repo (git grep: only its own definition and two comments). The root route serves church_site.render('') (or marketing_pages.render_home with HOME_EDITION=v2/v3), and its comment already said the constant was 'no longer served'. Live check 2026-11-28: /, /business, /home, /landing, /beta, /old, /index.html, /marketing, /features, /faq, /about, /get-started and /churches have no 'private beta' and no founder Gmail."
  - "The two comments that named it (the root route's, legal_content's shell note) now say what is true."
  - "__tests__/test_no_old_beta_page.py pins it gone, and that no public page module offers the founder's mailbox as a mailto."
related: [2026-11-28-church-pages-no-trial-words.md]
---
Overlaps: read `worklog/` in both repos; nothing touches this constant. The
contact-email change from the same session (info@ wherever a customer sees
an address) is its own PR and doesn't touch public_site.py.
