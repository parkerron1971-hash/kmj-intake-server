---
title: "No church page, church FAQ answer or church reply promises a trial: Start buttons say Get started, the FAQ answers by audience and links from the church menus, and no sideways scroll at 390"
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-11-28 (through KAI, M-10): "Keep the website as is, but remove the Start free / 7-day trial things, and do the try-before-you-buy mock church so people can get in and try it out." This is step 1, honest words with no redesign.'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Step 2, the sample church before the plan, is its own PR (CHURCH_SAMPLE on by code default). Until it merges, every church Start button says 'Get started'; after, 'See the sample church' (the same token, church_site._church_start_tokens)."
  - "The Talk to us reply's reply-time sentence ('someone from the team will reply within 24 hours, usually faster') and the form's matching thank-you line are untouched: another worker is changing that sentence. Expect a trivial merge beside it."
  - "/get-started itself is a business page (Starter, Professional, Solutionist and the trial) and the church pages still don't link it. A church 'Talk to a person' door is gap 4 of the M-10 journey review, not this PR."
  - "The business pages (/business, /features, /get-started, /compare and the home v2/v3 editions) keep their trial words: the trial is real for businesses."
  - "Checked in a local headless browser against rendered pages, not on the live site: that is step 3, after merge."
decisions:
  - "One rule for every church Start button: church_site._church_start_tokens(). CTA_START is 'See the sample church' while sample_church.open_to_all(), else 'Get started'. The static buttons in church_site/*.html now read {{CTA_START}} (about 30). The plan cards and the size picker name a plan, so they say CHURCH_PLAN_GO ('Get started') in every mode; overview.js sets the same words. The move line reads {{CTA_STEPS}} ('Sign up, pick your plan, then ask for the move', or the sample's version)."
  - "'No card to sign up' is gone from the church pages too. It was literally true, but a church gets no no-card trial (no_card_trial.eligible says 'church' since 2026-11-16), so the next screen is the plan screen and its card form. With the sample open, 'no card needed' stays, because looking around really takes no card."
  - "PLAN_CHURCH_FREE_WEEK=1 still makes every church line say '7 days free once you choose your plan', because checkout then grants it. The old fall-through, which gave a church the business 'Start free, no card' while the free week was back, is closed."
  - "The coach section's _trial_tokens(church=False) is unchanged (coaches have the trial)."
  - "FAQ (marketing_pages.render_faq): 'What about pricing?' now has a business paragraph ('Every business plan opens with 7 days free') and a church one, church_site.faq_price_answer(): the four plans by Sunday size and their prices from pricing_config, the founding price while a place is open (_founding_offer), Multi-site from church_offer(), 'A church plan has no free days: your first month starts the day you choose your plan.', and the sample line while it's open. 'When can I sign up?' adds a church sentence pointing at /start?for=church, and the bottom has a second button, 'For a church: get started' (or 'see the sample church')."
  - "FAQ link: in every church page's header menu, footer and the overview's phone menu, to the main site's /faq. At 390 it fits on the header's first row (the header's height is the same with or without it)."
  - "The 390 sideways scroll on /faq was the shared marketing footer: beside the brand block its four columns were squeezed to about 94px, and 1fr columns can't shrink below their words. On a phone the columns now take their own row, in minmax(0,1fr). Same shell, so /features stopped scrolling sideways too."
  - "Talk to us reply (handle_lead_intake): marketing_pages._lead_reply_start(role). The form's Pastor and Ministry Leader choices (LEAD_CHURCH_ROLES) get 'We got your note' and sign-up words for a church with a /start?for=church button. Every other role keeps its subject, sentence and button word for word. The form's thank-you line follows the same roles."
  - "Pinned by __tests__/test_church_pages_no_trial.py (27): no trial word on any church page across sample on/off and the business no-card switch on/off; no static 'Start free' left in church_site/; coaches keep theirs; the FAQ links; the FAQ's two price paragraphs and founding line; a pastor's reply. Rehearsed: one 'Start free' put back in giving.html turned 5 of them red."
related: [2026-11-16-churches-no-trial.md, 2026-11-13-church-plans-no-free-week.md, 2026-11-15-sample-church-be5.md, 2026-11-07-one-faq.md]
---
Overlaps: read `worklog/` in both repos first. churches-no-trial (11-16) left
"the church pages say Start free" to Kevin's call, and he made it today.
BE-5 of the sample church (11-15) wrote the sample's page line, which stays
as it was apart from the button. Nothing open touched these files. The M-10
reviews (message §4, customer journey gap 1) listed the false lines this fixes.
