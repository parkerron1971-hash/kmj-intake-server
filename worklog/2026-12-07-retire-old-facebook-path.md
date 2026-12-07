---
title: The old straight-to-Facebook path is retired (Reach redesign, M-18 step 3, PR 1)
date: 2026-12-07
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin approved the Reach design ("design is good"); via KAI: "build, following the six build steps in your review, in small PRs ... Start with the biggest risk: the old direct-to-Facebook path (/connect/meta*, POST /publish, Chief''s publish_post, and the two old screens that call it), so nothing can post around a church''s approvals. Make it its own PR."'
status: in progress
prs: [kmj-intake-server (this PR), solutionist-studio (the app half, next)]
migrations: [supabase/APPLY-2026-12-07-retire-old-facebook-pages.sql (not applied; Kevin's call)]
left_undone:
  - "The app half: ContentStrategy's Publish Now, Image Studio's Facebook/Instagram choices and the Connect Facebook card in Integrations still call the retired addresses (they get 410 and say so). Merge the app half first or together."
  - "Kevin: after deploy, run the APPLY file (deletes the 2 old Page rows and their tokens), remove the Solutionist app in Facebook's Business integrations, then META_APP_ID, META_APP_SECRET, META_REDIRECT_URI and META_OAUTH_STATE_SECRET can come out of Railway. Keep META_FRONTEND_RETURN_URL and the ads settings."
  - "Next PRs (Reach redesign, behind one new switch, default off): one place, one way to post, send for a yes enforced on the server, safety, from Sunday, the week/calendar/results. Plan in the app repo's worklog for this arc."
decisions:
  - "The addresses stay answering (meta_retired.py): 410 with one plain sentence, no token or business id read, so an old app, a bookmark or Facebook's own redirect hears why instead of a 404"
  - "publish_post stays a registered, class C verb whose handler refuses before it reads anything; it moved from chief_areas' site lane to OWNERS so no church area offers it, and Chief's prompt now sends Facebook requests to marketing_new_post, post_image, post_clip or publish_to_site"
  - "content_approval keeps only the website dial; its pending/approve/unapprove post routes only ever scheduled a Facebook Page post and nothing in the app called them"
  - "Image Studio's publish refuses facebook/instagram before it claims the request or makes a public copy; website goes to publish_to_site as before"
  - "Getting Started no longer counts an old Page row as a connected social account"
  - "post_approval.py stays: publish_to_site's unattended gate uses it"
related: [2026-10-08-marketing-open-to-all.md, 2026-10-06-chief-post-clip.md, 2026-10-07-chief-post-image.md]
---
Read first: the 10-08 marketing-open-to-all log (left B16, retiring the Meta
path, undone) and the clip/image posting logs (post_clip and post_image go
through the connected accounts, not Meta). No open PR in either repo touched
this path.

Before taking it away: on 2026-12-07 social_accounts held 2 rows, both
provider meta and status connected, on ONE business, which Kevin owns (type
saas, connected 2026-08-30, untouched since). No church had one. Counted
with numbers only; reported to KAI before the PR.

`meta_oauth.py` is deleted. `meta_retired.py` answers GET /connect/meta,
GET and DELETE /connect/meta/{anything} and POST /publish with 410 and
RETIRED_WORDS. `__tests__/test_meta_path_retired.py` walks every old
address (first match in the live app, so a {param} route can't shadow it),
proves publish_post and Image Studio refuse before touching the database or
the network, holds content_approval to the dial, and fails if any module
outside meta_ads/meta_capi talks to graph.facebook.com or reads
/social_accounts again. chief_impact.json lost the four routes that no
longer exist; the church guidebook lost publish_post and the /publish route.
