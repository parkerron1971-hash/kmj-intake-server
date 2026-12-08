---
title: Chief's replies and the desk's notes name the new Social media page where it is on (REACH_SOCIAL)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, from W9''s review of the launch: "Chief''s replies and some notes still say Build, Social Media or Grow → Marketing, and #2313 doesn''t change those. Where the new page is on for that business, they should name the new place; where it''s off, nothing changes. Include business_marketing_dispatch.py:630, the note on a partly sent post that has no button. It can land just after the launch, so don''t put it in #2313 or #2314." Don''t merge until KAI says.'
status: PR open, NOT to merge until KAI says (lands just after the launch, #2314)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Chief's universal prompt (chief_prompt.py, the post_image lines) still names Build, Social Media: it is cached once for every business, so it can't change per business. On a marketing-shaped turn where the page is new, a PLACES HERE line in the turn's tail tells Chief the new names, and post_image's own replies say them. A turn that posts without any marketing word would still read the universal line."
  - "The public pages (marketing_pages.py FAQ) still say Build → Social Media and Grow → Marketing: they aren't any one business's, so they wait for the switch to be on everywhere it will be."
  - "business_marketing_desk.DIGEST_PROMPT names Grow → Marketing but nothing reads it (the platform's own desk has its own). Left alone."
  - "Comments and docstrings that name the old places are unchanged: no one reads them in the app."
decisions:
  - "One small module, reach_words: say(text, business_id) changes the old place names to the new page's only where reach_social.business_open says the page is on for that business, and hands the same text back everywhere else (no read when the text names no old place). The words follow the business, as KAI asked; a reply has no login at hand."
  - "Changed where the words are said or shown, after the sentence is put together: Chief's nine handlers that can name the places (the six marketing_* verbs, post_image, post_clip, grant_standing_permission) are wrapped by reach_words.speaks; the desk's notes go through attention(), which the desk page, Today's queue and Chief's digest all read, so a note kept from before (a plan that didn't run) reads the new way too."
  - "The partly sent post's note (business_marketing_dispatch.outcome_of) is written when the send comes back, for its business: 'Social media's Accounts tab shows why, under Where your posts went.' It has no button, so it says where to look."
  - "The new names: Build, Social Media is Social media's Accounts tab (connecting an account, where each post went, cancelling one still scheduled); Grow → Marketing is Social media, and a post waits for an OK on its This week. The app's buttons still open build/social-media and grow/marketing, which the app lands on those tabs."
  - "chief_marketing_actions picks the Connect button by the words (reach_words.names_accounts), so the new words still open the accounts."
  - "Mission Control's Chief (W9's review): platform_chief_suite reuses the six marketing handlers and turns their Grow → Marketing into Mission Control → Growth → Marketing (_mc). Solutionist's own business is the platform owner's, so the new page is on there and the new words would stop that working. _b10 runs each handler as it was before the words (functools.wraps' __wrapped__); Chief's own turns keep them. The deeper notes (no account connected, the desk's attention list) only change Build, Social Media, which _mc doesn't touch."
related: [2026-12-08-reach-social-launch.md, 2026-12-08-reach-social-chief-directions.md]
---
Read first: the launch (#2314) and Chief's directions (#2313) logs. Neither
touches these replies or notes; no open PR touches `reach_words` or the
marketing desk's words.

Tests: `__tests__/test_reach_words.py` (21): every sentence both ways, no
read for words that name no old place, a failed read is today's, the switch
itself decides, the partly sent note, the desk's refusal and its connect note,
Chief's Connect button with the new words, a whole post_image reply both
ways, the standing-permission refusal, the desk block's header and the
places line. Rehearsed: with the page never on, 15 of them fail. The touched
modules' own tests (555) pass unchanged with the page off.
