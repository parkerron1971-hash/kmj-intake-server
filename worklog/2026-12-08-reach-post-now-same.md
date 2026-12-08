---
title: A Post now never sends an earlier version of the post (M-18, F7 server half)
date: 2026-12-08
agent: Claude Code (Claude Opus 5.5)
asked: 'Via KAI, for Kevin (Make a post on at his own church): W9''s F6 and F7 before the switch, "in one app PR from the latest trunk, with a small server PR only if Post now needs one". F7: "if the server saved a post but its answer never arrived, later edits can be thrown away, and Post now can send the older version. Keep the draft when what was saved differs from what was sent, and never publish a version the person isn''t looking at. One press must still mean at most one post."'
status: in review
prs: [kmj-intake-server (this PR), solutionist-studio (the app half)]
migrations: []
left_undone:
  - "The app half keeps the post and offers a choice when saved_differs is true. Either half can merge first: an app without it already gets the refusal as a sentence, and the field is only added."
decisions:
  - "POST /marketing/{business}/ideas with an id already saved compares that saved post with what this request would save (same_content): the words and link, media and accounts, as store.bound_content binds them for an approval. The time is compared only when one was asked for: a next open time moves, and a Post now's time is always now."
  - "Post now, when they differ: 409 SAVED_DIFFERS before anything is approved, moved or changed ('An earlier try saved this post before your last changes, so nothing was sent...'). Before, the earlier version was approved and the answer said the post was on its way."
  - "Save for my OK, when they differ: the first version stays as it is (as before), and the answer now says saved_differs: true, so the app can keep the person's changes. The field is sent only when already_saved is true, so a first save's answer is unchanged (Mission Control's suite test checks its keys)."
  - "The same rule covers a second tab and Chief's own retries, since all go through create_idea; a repeat of the same post is still one post (saved_differs false), and a repeated Post now of the same post still sends it once."
related: [2026-12-07-reach-social-switch.md]
---
Read first: this repo's Reach and marketing-desk logs (the switch, the desk's
open and standing logs) and the app's Make a post log. No open PR in either
repo touches create_idea.

The case (W9, F7): the signal drops after the server saved a post and before
the app heard. The app keeps the post under the same id, which is right. If
the person then changes it and presses Post now, the server found the id,
approved the first version and answered that it was on its way. Now that
Post now is refused, and nothing is approved.

Checks: __tests__/test_business_marketing_api.py (130 pass): a Post now
after an earlier save or an earlier Post now of different words is refused
and changes nothing; a save of different words, picture, accounts, link or
asked-for time says saved_differs and keeps the first; the same post saved
again is not a difference, with its open time moved; the same Post now twice
is one post. Without the fix, 9 of the new checks fail; the Post now one is
answered 200 with the first version approved. Also run: the platform suite
(77) and Chief's marketing desk (54), which save through create_idea.
