---
title: Posting straight to a church's accounts is the posts job's (POST /social/publish, cancel)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Via KAI, from account 1''s review of M-18 part 1: "A new small PR: POST /social/publish lets any Manager at a church post straight to the connected accounts, even when posts aren''t their job. Add the church_duties posts check the review writes out, with its four tests. Same for cancelling: the posts job, or the clips job for a clip. Change nothing for businesses that aren''t churches."'
status: in progress
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Send for a yes (M-18 step 4's server half) must refuse here too: this closes who may post, not whether a second person said yes."
  - "Kevin's call, not made here: at a business that isn't a church, Admins and Managers still post through this route (the desk is the owner's alone)."
decisions:
  - "publish: church_duties.does_job(..., 'posts') right after the pilot check, as the review wrote it; a Manager whose job it isn't hears whose it is (403) and nothing is sent or recorded"
  - "cancel: the posts job, or the clips job when the post is a clip (clip_posting keeps the clip's id in the post's media)"
  - "Clip posting doesn't use this route: clip_posting and image_posting call send_post() after their own clips/posts job checks, and the app calls neither route, so no clips-only login loses anything"
related: [2026-12-07-retire-old-facebook-path.md, 2026-12-07-reach-social-switch.md]
---
Account 1's review of #2301 found that `POST /social/publish` checked the
role only, so any Manager at a church could post straight to the church's
connected accounts. That is one of the paths #2301's title said were
closed. `/social/publications/{id}/cancel` had the same gap. Both now ask
church_duties, as the marketing desk, Chief's `post_image` and
`post_clip`, and clip posting already do. A business that isn't a church
is unchanged.

Tests (in `__tests__/test_post_for_me_publish.py`, section 9):
- a church Manager without the posts job is refused, and nothing is sent;
- the posts job, an Admin and the owner still post;
- a Manager at a business that isn't a church is unchanged;
- cancelling is the posts job's, or the clips job's for a clip.

Rehearsed: removing either check turns its test red.
